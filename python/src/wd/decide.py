"""Record a decision in a vault's decisions file (~/d/prod/wd/decisions-<vault>.json).

The decisions file is the canonical record of each page's Wikidata link.
Every change is also appended to decisions-<vault>.log.jsonl beside it
(before and after), since ~/d is not under git.

Usage:
  python -m wd.decide Personal "1Password subscription" relation=about about="[[1Password]]"
  python -m wd.decide Personal "Medigap Part G (Randy) subscription" relation=about about=wd:Q6806864
  python -m wd.decide Personal "X" relation=about about="[[A]]" about=wd:Q1   (two values)
  python -m wd.decide Tech "Haystack" wd=Q123 method=hand-corrected
  python -m wd.decide Tech "Haystack" wd=           (no match)
  python -m wd.decide Personal wiki/Party/Costco.md wd=Q715583   (new row: give the path)
  python -m wd.decide Personal "Park" reviewed=today
  python -m wd.decide Personal "Route 9" allow=L1    (accept a lint finding)

Then run `python -m wd.writeback <vault> --apply` and `python -m wd.lint <vault>`.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

PROD = Path.home() / "d" / "prod" / "wd"
VAULTS = Path.home() / "local" / "obsidian"
FIELDS = {"wd", "relation", "about", "reviewed", "method", "comment"}
RELATIONS = ("identity", "about")


def main(vault: str, page: str, sets: list[str]) -> None:
    path = PROD / f"decisions-{vault.lower()}.json"
    dec = json.loads(path.read_text())
    rows = [r for r in dec["pages"] if r["page"] == page or r.get("path") == page]
    if not rows and page.endswith(".md"):
        if not (VAULTS / vault / page).exists():
            sys.exit(f"no page at {vault}/{page}")
        r = {
            "page": Path(page).stem,
            "path": page,
            "kind": "(note)",
            "term": Path(page).stem,
            "wd": None,
            "alts": [],
            "comment": "",
            "method": "hand",
        }
        dec["pages"].append(r)  # a page the matcher never saw
        rows = [r]
    if len(rows) != 1:
        sys.exit(f"{len(rows)} rows match {page!r}; give the vault path instead")
    r = rows[0]
    before = dict(r)
    new_about: list[str] = []
    for s in sets:
        k, eq, v = s.partition("=")
        if not eq:
            sys.exit(f"expected key=value, got {s!r}")
        if k == "allow":
            dec.setdefault("allow", []).append({"check": v, "path": r["path"]})
            continue
        if k not in FIELDS:
            sys.exit(f"unknown field {k!r}; one of {sorted(FIELDS | {'allow'})}")
        if k == "relation" and v not in RELATIONS:
            sys.exit(f"relation must be one of {RELATIONS}")
        if k == "about":
            new_about.append(v)  # `about` is a list: each about= adds a value
            continue
        if k == "reviewed" and v == "today":
            v = str(date.today())
        r[k] = v or None
    if new_about:
        r["about"] = [v for v in new_about if v] or None
    if r.get("relation") == "about" and not r.get("about"):
        sys.exit('relation=about needs about="[[Page]]" or about=wd:Q…')
    path.write_text(json.dumps(dec, indent=1, ensure_ascii=False) + "\n")
    log = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "page": page,
        "set": sets,
        "before": before,
        "after": r,
    }
    with (PROD / f"decisions-{vault.lower()}.log.jsonl").open("a") as f:
        f.write(json.dumps(log, ensure_ascii=False) + "\n")
    print(json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
