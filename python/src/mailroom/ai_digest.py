"""Case 1, the AI-newsletter digest. Part of the Mail System (see paths.py).

A run has three steps:
  collect  read new issues from the senders on the case page into a run folder
  publish  copy the digest and story list Claude wrote in the run folder into the vault's gen/
  file     move the run's messages into the GenAI mailbox (dry run unless yes=True)

Case page (canonical, Randy's settings): Tech vault `_workbench/Mail/AI Digest.md`.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from dataclasses import asdict
from pathlib import Path

from mailroom import applemail, store
from mailroom.paths import DIGEST_RUNS, GEN, STATE, VAULT_MAIL

CASE_PAGE = VAULT_MAIL / "AI Digest.md"
STORIES = GEN / "AI Digest stories.md"
DIGESTS = GEN / "digests"
STATE_FILE = STATE / "ai-digest.json"
SKIP_BOXES = {"Trash", "Deleted Messages", "[Gmail]/Trash", "[Gmail]/Spam"}
DEST = ("iCloud", "Media/GenAI")
FILE_FROM = {"INBOX", "Junk", "[Gmail]/Spam"}


def senders() -> dict[str, tuple[str, str]]:
    """Address -> (name, file-to mailbox), from the "## Senders" rows marked yes on the case page.

    File-to is "<Account>:<Mailbox>"; blank means the default, iCloud:Media/GenAI."""
    out = {}
    lines = CASE_PAGE.read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.strip() == "## Senders")
    for l in lines[start + 1 :]:
        if l.startswith("## "):
            break
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[2].lower() == "yes" and "@" in cells[1]:
            dest = cells[3].strip("`") if len(cells) > 3 and cells[3].strip("`") else ":".join(DEST)
            out[cells[1].strip("`").lower()] = (cells[0], dest)
    return out


def last_run() -> str | None:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text()).get("last_published_through")
    return None


def collect(since: str | None = None) -> Path:
    """Gather issues received since `since` (default: through the last published run,
    else 3 days back) into a new run folder. Returns the run folder."""
    since = since or last_run() or (dt.date.today() - dt.timedelta(days=3)).isoformat()
    now = dt.datetime.now()
    run = DIGEST_RUNS / now.strftime("%Y-%m-%d_%H%M")
    (run / "texts").mkdir(parents=True, exist_ok=True)
    con = store.connect()
    known = senders()
    seen, items = set(), []
    for m in sorted(store.messages_since(con, since, set(known)), key=lambda m: m.received):
        if m.mailbox in SKIP_BOXES or (m.message_id and m.message_id in seen):
            continue
        seen.add(m.message_id)
        path = store.emlx_path(m.rowid)
        text = store.body_text(path) if path else ""
        name = f"{m.rowid}.txt"
        (run / "texts" / name).write_text(
            f"## {m.rowid} | {m.received[:10]} | {known[m.sender][0]} | {m.subject}\n{text}\n"
        )
        items.append({**asdict(m), "text": name, "chars": len(text), "has_body": bool(path),
                      "file_to": known[m.sender][1]})
    manifest = {
        "since": since,
        "collected_at": now.isoformat(timespec="seconds"),
        "through": now.strftime("%Y-%m-%d %H:%M"),
        "previous_stories": str(STORIES) if STORIES.exists() else None,
        "items": items,
    }
    (run / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return run


FRONT = """---
part-of: Mail System
kind: derived/terminal
generator: mailroom ai-digest publish
run: {run}
built_at: {built}
---

> [!derived] DERIVED — do not edit #derived
> Written by Claude from the newsletters in run `{run}` (`~/d/mail/ai-digest/runs/`); published by `mailroom ai-digest publish`. Settings: [[AI Digest]].

"""


def publish(run: Path) -> list[Path]:
    """Copy run/digest.md and run/stories.md into the vault's gen/ folder; record the run."""
    manifest = json.loads((run / "manifest.json").read_text())
    built = dt.datetime.now().isoformat(timespec="seconds")
    out = []
    digest = run / "digest.md"
    if digest.exists():
        DIGESTS.mkdir(parents=True, exist_ok=True)
        title = f"AI Digest {manifest['since'][:10]} to {manifest['through'][:10]}"
        dst = DIGESTS / f"{title}.md"
        body = re.sub(r"\A---\n.*?\n---\n", "", digest.read_text(), flags=re.S)
        dst.write_text(FRONT.format(run=run.name, built=built) + body)
        out.append(dst)
    stories = run / "stories.md"
    if stories.exists():
        GEN.mkdir(parents=True, exist_ok=True)
        STORIES.write_text(FRONT.format(run=run.name, built=built) + stories.read_text())
        out.append(STORIES)
    STATE.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({
        "last_published_through": manifest["through"], "last_run": run.name,
    }, indent=1))
    return out


def file(run: Path, yes: bool = False) -> list[str]:
    """Move the run's messages that still sit in the INBOX or Junk to each sender's
    file-to mailbox. Dry run (find only) unless yes=True."""
    manifest = json.loads((run / "manifest.json").read_text())
    out = []
    for it in manifest["items"]:
        where = f"{it['account']}:{it['mailbox']}"
        if it["mailbox"] not in FILE_FROM:
            out.append(f"filed    {where}  {it['subject'][:60]}")
            continue
        if not it["message_id"]:
            out.append(f"no id    {where}  {it['subject'][:60]}")
            continue
        acct, _, box = it["file_to"].partition(":")
        r = applemail.move(it["account"], it["mailbox"], acct, box, it["message_id"], dry_run=not yes)
        out.append(f"{r:8} {where} -> {it['file_to']}  {it['subject'][:50]}")
    return out
