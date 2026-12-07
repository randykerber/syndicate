"""Write wd / wd-label / wd-desc into vault pages' YAML frontmatter.

Reads the canonical decisions file and the local entity cache; no network.
Only rows with a best match (`wd`) are written. Idempotent: rerun after any
decision change or cache refresh and only pages whose values differ change.

Usage:
  python -m wd.writeback Tech            dry run: report what would change
  python -m wd.writeback Tech --apply    write the files

Rules:
- Frontmatter is created at the top of the page when the page has none.
- Existing wd/wd-label/wd-desc (and legacy qid) lines are replaced in place.
- A page whose frontmatter already holds a different wd is reported and
  skipped, unless its decision row has method "existing".
- Generated pages (generated-by in frontmatter, or under a gen/ folder) are
  never touched.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

D = Path.home() / "d"
CACHE = D / "downloads" / "wd" / "entities"
PROD = D / "prod" / "wd"
VAULTS = Path.home() / "local" / "obsidian"
KEYS = ("wd", "wd-label", "wd-desc", "qid")
KEY_RE = re.compile(r"^(wd|wd-label|wd-desc|qid):.*$")


def text(eid: str, field: str) -> str:
    e = json.loads((CACHE / f"{eid}.json").read_text())["entity"]
    v = e.get(field, {})
    return (v.get("en") or v.get("mul") or {}).get("value", "")


def q(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # JSON string = valid YAML scalar


def split(s: str) -> tuple[list[str] | None, str]:
    if s.startswith("---\n"):
        end = s.find("\n---\n", 4)
        if end < 0 and s.endswith("\n---"):
            end = len(s) - 4
        if end >= 0:
            return s[4:end].split("\n") if end > 4 else [], s[end + 5 :]
    return None, s


def main(vault: str, apply: bool) -> None:
    dec = json.loads((PROD / f"decisions-{vault.lower()}.json").read_text())
    root = VAULTS / vault
    changed = same = 0
    conflicts, missing, generated = [], [], []
    for r in dec["pages"]:
        if not r["wd"]:
            continue
        path = root / r["path"] if r.get("path") else None
        if not path or not path.exists():
            missing.append(r["page"])
            continue
        s = path.read_text()
        fm, body = split(s)
        if "/gen/" in f"/{r['path']}" or (
            fm and any(x.startswith("generated-by:") for x in fm)
        ):
            generated.append(r["page"])
            continue
        lab, desc = text(r["wd"], "labels"), text(r["wd"], "descriptions")
        new = [f"wd: {r['wd']}"]
        if lab:
            new.append(f"wd-label: {q(lab)}")
        if desc:
            new.append(f"wd-desc: {q(desc)}")
        if fm is None:
            out = "---\n" + "\n".join(new) + "\n---\n" + s
        else:
            old = [x for x in fm if x.startswith(("wd:", "qid:"))]
            cur = old[0].split(":", 1)[1].strip().strip("\"'") if old else None
            if cur and cur != r["wd"] and r["method"] != "existing":
                conflicts.append(
                    f"{r['page']}: page has {cur}, decision says {r['wd']}"
                )
                continue
            at = next((i for i, x in enumerate(fm) if KEY_RE.match(x)), None)
            keep = [x for x in fm if not KEY_RE.match(x)]
            if at is None:
                lines = keep + new
            else:
                at -= sum(1 for x in fm[:at] if KEY_RE.match(x))
                lines = keep[:at] + new + keep[at:]
            out = "---\n" + "\n".join(lines) + "\n---\n" + body
        if out == s:
            same += 1
            continue
        changed += 1
        if apply:
            path.write_text(out)
            print(r["path"])
    verb = "changed" if apply else "would change"
    print(f"{vault}: {verb} {changed}, unchanged {same}", file=sys.stderr)
    for name, xs in (
        ("conflicts", conflicts),
        ("missing pages", missing),
        ("generated, skipped", generated),
    ):
        if xs:
            print(f"{name} ({len(xs)}):", *xs[:20], sep="\n  ", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], "--apply" in sys.argv)
