"""Write a page's Wikidata link into its YAML frontmatter, from the decisions file.

Reads the canonical decisions file and the local entity cache; no network.
Idempotent: rerun after any decision change or cache refresh and only pages
whose values differ change.

Usage:
  python -m wd.writeback Tech            dry run: report what would change
  python -m wd.writeback Tech --apply    write the files

A decisions row's `relation` says which keys the page gets:
  is        (default) wd, wd-label, wd-desc: the page is the entity
  wd-about  wd-about, wd-label, wd-desc: the page is about an aspect of the
            entity and the vault has no page for it
  about     about: "[[Page]]" from the row's `about` field, and no wd keys:
            the vault has a page for the entity, whose own wd carries the id
A reviewed row with no wd (a confirmed "no match") removes the wd keys.

Rules:
- Frontmatter is created at the top of the page when the page has none.
- wd, wd-label, wd-desc, wd-about (and legacy qid) lines are replaced in
  place; `about` only on rows with relation "about".
- A page whose frontmatter holds a different id (in wd or wd-about), or a
  different `about`, is reported and skipped, unless the row's method is
  "existing".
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
KEY_RE = re.compile(r"^(wd|wd-label|wd-desc|wd-about|qid):.*$")
ABOUT_RE = re.compile(r"^about:.*$")
RELATIONS = ("is", "wd-about", "about")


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


def value(fm: list[str], *keys: str) -> str | None:
    for x in fm:
        k, _, v = x.partition(":")
        if k in keys:
            return v.strip().strip("\"'") or None
    return None


def new_lines(r: dict) -> list[str]:
    rel = r.get("relation", "is")
    if rel == "about":
        return [f"about: {q(r['about'])}"]
    lab, desc = text(r["wd"], "labels"), text(r["wd"], "descriptions")
    out = [f"{'wd' if rel == 'is' else 'wd-about'}: {r['wd']}"]
    if lab:
        out.append(f"wd-label: {q(lab)}")
    if desc:
        out.append(f"wd-desc: {q(desc)}")
    return out


def main(vault: str, apply: bool) -> None:
    dec = json.loads((PROD / f"decisions-{vault.lower()}.json").read_text())
    root = VAULTS / vault
    changed = same = 0
    conflicts, missing, generated, bad = [], [], [], []
    for r in dec["pages"]:
        rel = r.get("relation", "is")
        if rel not in RELATIONS or (rel == "about" and not r.get("about")):
            bad.append(f"{r['page']}: relation {rel!r}, about {r.get('about')!r}")
            continue
        drop = rel != "about" and not r["wd"]
        if drop and not r.get("reviewed"):
            continue  # never matched; only a reviewed "no match" removes keys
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
        new = [] if drop else new_lines(r)
        managed = (
            (lambda x: KEY_RE.match(x) or ABOUT_RE.match(x))
            if rel == "about"
            else KEY_RE.match
        )
        if fm is None and drop:
            same += 1
            continue
        if fm is None:
            out = "---\n" + "\n".join(new) + "\n---\n" + s
        else:
            if r["method"] != "existing" and not drop:
                cur = value(fm, "wd", "wd-about", "qid")
                if cur and r["wd"] and cur != r["wd"]:
                    conflicts.append(
                        f"{r['page']}: page has {cur}, decision says {r['wd']}"
                    )
                    continue
                cur_about = value(fm, "about")
                if rel == "about" and cur_about and cur_about != r["about"]:
                    conflicts.append(
                        f"{r['page']}: page has about {cur_about}, decision says {r['about']}"
                    )
                    continue
            at = next((i for i, x in enumerate(fm) if managed(x)), None)
            keep = [x for x in fm if not managed(x)]
            if at is None:
                lines = keep + new
            else:
                at -= sum(1 for x in fm[:at] if managed(x))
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
        ("bad rows", bad),
    ):
        if xs:
            print(f"{name} ({len(xs)}):", *xs[:20], sep="\n  ", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], "--apply" in sys.argv)
