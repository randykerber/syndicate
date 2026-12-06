"""The Mail System's inventory: check for strays, and tear everything down.

The inventory is the table under "## Inventory" on the hub page (see paths.HUB_PAGE).
Each row is one thing the Mail System created. Columns:
    | Item | Kind | Location | What uses it | Safe to delete | Created |
Location is a path (~ allowed; a folder covers everything under it) or, for kind
"mailbox", "<Account>:<Mailbox path>". Kind "root" marks one of the four top folders:
it is removed at teardown (last) but does not cover its contents, so strays inside it show.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from mailroom.paths import CODE_DIR, DATA, HUB_PAGE, SKILL_DIR, VAULT_MAIL

# The four places the Mail System keeps things. Anything in them not covered by the
# inventory is a stray.
ROOTS = [CODE_DIR, SKILL_DIR, VAULT_MAIL, DATA]
IGNORE = {"__pycache__", ".DS_Store"}


@dataclass
class Row:
    item: str
    kind: str
    location: str
    used_by: str
    safe: str
    created: str

    @property
    def path(self) -> Path | None:
        if self.kind == "mailbox":
            return None
        return Path(self.location.strip("`")).expanduser()


def rows(page: Path = HUB_PAGE) -> list[Row]:
    lines = page.read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.strip() == "## Inventory")
    out = []
    for l in lines[start + 1 :]:
        if l.startswith("## "):
            break
        if not l.startswith("|") or l.startswith("|---") or l.startswith("| Item"):
            continue
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if len(cells) >= 6:
            out.append(Row(*cells[:6]))
    return out


def check() -> list[str]:
    """Return problems: strays in the roots, and inventory rows whose thing is gone."""
    inv = rows()
    covered = [r.path.resolve() for r in inv if r.path and r.kind != "root"]
    problems = []
    for r in inv:
        if r.path and not r.path.exists():
            problems.append(f"MISSING  {r.item}: {r.location}")
    for root in ROOTS:
        if not root.exists():
            problems.append(f"NO ROOT  {root}")
            continue
        for p in sorted(root.rglob("*")):
            if any(part in IGNORE for part in p.parts):
                continue
            rp = p.resolve()
            if any(rp == c or c in rp.parents for c in covered):
                continue
            # a folder is fine if something inside it is covered
            if p.is_dir() and any(rp in c.parents for c in covered):
                continue
            problems.append(f"STRAY    {p}")
    return problems


def teardown(yes: bool = False) -> list[str]:
    """List (or, with yes=True, remove) everything in the inventory.

    Files and folders go to the macOS Trash. Mailboxes are listed but never deleted here:
    removing a Mail mailbox is done by hand in Mail. Messages that were filed stay filed;
    the move log in ~/d/mail/log records them.
    """
    out = []
    inv = rows()
    for r in [r for r in inv if r.kind != "root"] + [r for r in inv if r.kind == "root"]:
        if r.kind == "mailbox":
            out.append(f"BY HAND  mailbox {r.location} ({r.item})")
            continue
        p = r.path
        if p is None or not p.exists():
            out.append(f"GONE     {r.location}")
            continue
        if yes:
            subprocess.run(["trash", str(p)], check=True)
            out.append(f"TRASHED  {p}")
        else:
            out.append(f"WOULD TRASH  {p}  ({r.item})")
    return out
