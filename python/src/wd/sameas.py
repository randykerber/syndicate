"""Write `same-as` hop links between pages that are the same thing in two vaults.

`same-as` (Randy, 2026-12-08) is the explicit cross-vault link: a YAML list of
`obsidian://open` hop URLs, one per page in another vault that is the same
thing. It lives in the pages and is canonical there; this module only fills in
what's missing, for pairs whose `wd` property is the same. It never removes a
value. Page "Identity and Link Keys" (Personal vault _workbench/).

Usage:
  python -m wd.sameas            dry run: list the pages that would change
  python -m wd.sameas --apply    write them
"""

from __future__ import annotations

import sys

from wd import hops
from wd.writeback import entries, key, q, split, values

KEY = "same-as"


def missing() -> dict[tuple[str, str], list[str]]:
    """(vault, page path) -> hop URLs it lacks."""
    out: dict[tuple[str, str], list[str]] = {}
    pages = {v: hops.wd_pages(v) for v in hops.VAULT_NAMES}
    for a in hops.VAULT_NAMES:
        for b in hops.VAULT_NAMES:
            if a == b:
                continue
            for wd in set(pages[a]) & set(pages[b]):
                for pa in pages[a][wd]:
                    for pb in pages[b][wd]:
                        out.setdefault((a, pa), []).append(hops.hop_url(b, pb))
    return out


def main(apply: bool) -> None:
    changed = 0
    for (v, rel), urls in sorted(missing().items()):
        path = hops.vault(v).root / rel
        s = path.read_text()
        fm, body = split(s)
        if fm is None:
            continue
        have = values(fm, KEY)
        add = [u for u in urls if u not in have]
        if not add:
            continue
        new = [f"{KEY}:", *(f"  - {q(u)}" for u in have + add)]
        es = entries(fm)
        at = next((i for i, e in enumerate(es) if key(e) == KEY), None)
        if at is None:
            es.append(new)
        else:
            es[at] = new
        out = "---\n" + "\n".join(x for e in es for x in e) + "\n---\n" + body
        changed += 1
        print(f"{v}: {rel} + {len(add)}")
        if apply:
            path.write_text(out)
    verb = "changed" if apply else "would change"
    print(f"{verb} {changed} pages", file=sys.stderr)


if __name__ == "__main__":
    main("--apply" in sys.argv)
