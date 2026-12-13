"""Generate a vault's "Wikidata mapping" page from local data only.

Inputs (no network):
  ~/d/prod/wd/decisions-<vault>.json   canonical: chosen id, alternates, comment
  ~/d/downloads/wd/entities/*.json     cached Wikidata entities (wd.cache)
  ~/d/downloads/wd/searches/*.json     cached search hits

Output: <vault>/_workbench/Wikidata mapping.md  (whole file, generated)

Usage: python -m wd.mapping Personal
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

D = Path.home() / "d"
CACHE = D / "downloads" / "wd"
PROD = D / "prod" / "wd"
VAULTS = Path.home() / "local" / "obsidian"
GEN = "syndicate: python -m wd.mapping"

_ent: dict[str, dict | None] = {}


def ent(eid: str | None) -> dict | None:
    if not eid:
        return None
    if eid not in _ent:
        p = CACHE / "entities" / f"{eid}.json"
        _ent[eid] = json.loads(p.read_text())["entity"] if p.exists() else None
    return _ent[eid]


def text(e: dict | None, field: str) -> str:
    if not e:
        return ""
    v = e.get(field, {})
    return (v.get("en") or v.get("mul") or {}).get("value", "")


def label(eid: str) -> str:
    return text(ent(eid), "labels") or "(no English label)"


def desc(eid: str) -> str:
    return text(ent(eid), "descriptions")


def claim_ids(eid: str, prop: str) -> list[str]:
    e = ent(eid) or {}
    out = []
    for c in e.get("claims", {}).get(prop, []):
        if c.get("rank") == "deprecated":
            continue
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(v, dict) and "id" in v:
            out.append(v["id"])
    return out


def reaches(start: list[str], target: str, depth: int = 6) -> bool | None:
    """True if a P279 chain from start reaches target; None if the cache ran out."""
    frontier, seen, unknown = list(start), set(), False
    for _ in range(depth + 1):
        nxt = []
        for c in frontier:
            if c == target:
                return True
            if c in seen:
                continue
            seen.add(c)
            if ent(c) is None:
                unknown = True
                continue
            nxt += claim_ids(c, "P279")
        frontier = nxt
    return None if unknown else False


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def search_hits(term: str) -> list[dict] | None:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", term).strip("-").lower()[:120] or "_"
    p = CACHE / "searches" / f"{slug}.json"
    return json.loads(p.read_text())["hits"] if p.exists() else None


def confidence(r: dict) -> str:
    q, m = r["wd"], r["method"]
    if not q:
        return "unsure"
    if m == "existing":
        names = {norm(r["page"]), norm(r["term"])}
        return "verified" if norm(label(q)) in names else "verified (label differs)"
    if m in ("auto-corrected", "hand-corrected"):
        return "corrected"
    lab = norm(label(q))
    if lab not in {norm(r["page"]), norm(r["term"])}:
        return "picked"
    hits = search_hits(r["term"]) or []
    same = [h for h in hits if norm(h["label"]) == lab]
    return "exact" if len(same) <= 1 else "picked"


def esc(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def link(q: str) -> str:
    return f"[{q}](https://www.wikidata.org/wiki/{q})"


def main(vault: str) -> None:
    dec = json.loads((PROD / f"decisions-{vault.lower()}.json").read_text())
    rows = dec["pages"]
    # kind page name -> its class id, from the vocab pages' own decisions.
    # The metaclass page was "Kind" until 2026-12-13, then "Class".
    meta = {"Class", "Kind"}
    kind_q = {r["page"]: r["wd"] for r in rows if r["kind"] in meta and r["wd"]}

    def inst(r: dict) -> str:
        q = r["wd"]
        if not q:
            return ""
        cls = claim_ids(q, "P31")
        if not cls:
            cls = claim_ids(q, "P279")  # a class: show what it is a subclass of
            pre = "subclass of "
        else:
            pre = ""
        names = ", ".join(label(c) for c in cls[:4]) + (" …" if len(cls) > 4 else "")
        flag = ""
        k = r["kind"]
        if k in kind_q and k not in meta and not pre and cls:
            hit = reaches(cls, kind_q[k])
            if hit is False:
                flag = f" ⚠ not under kind {k}"
            elif hit is None:
                flag = f" ? {k}"
        return esc(pre + names) + flag

    def alts(r: dict) -> str:
        out = []
        for a in r["alts"][:3]:
            d = desc(a)
            out.append(
                f"{link(a)} {esc(label(a))}" + (f" — {esc(d[:70])}" if d else "")
            )
        if len(r["alts"]) > 3:
            out.append(f"+{len(r['alts']) - 3} more")
        return "<br>".join(out)

    def row(r: dict) -> str:
        q = r["wd"]
        best = f"{link(q)} {esc(label(q))}" if q else "—"
        rel = r.get("relation", "identity")
        if rel == "about":
            best = (
                "about "
                + ", ".join(esc(x) for x in r["about"])
                + (f" ({link(q)})" if q else "")
            )
        page = r["page"]
        return (
            f"| [[{page}]] | {best} | {esc(desc(q)) if q else ''} | {inst(r)} "
            f"| {r['conf']} | {alts(r)} | {esc(r['comment'])} |"
        )

    for r in rows:
        r["conf"] = confidence(r)
    missing = sorted(
        {q for r in rows for q in [r["wd"], *r["alts"]] if q and ent(q) is None}
    )
    new = [r for r in rows if r["method"] != "existing"]
    old = [r for r in rows if r["method"] == "existing"]
    cnt = Counter(r["conf"] for r in rows)
    flags = sum(1 for r in rows if "⚠" in inst(r))
    H = (
        "| Page | Best match | Description | Instance of | Confidence | Alternates | Comment |\n"
        "|---|---|---|---|---|---|---|"
    )
    conf_line = "\n".join(f"  - {k}: {v}" for k, v in sorted(cnt.items()))
    out = (
        f"""---
status: draft
created: 2026-12-06
generated-by: "{GEN} {vault}"
---
# Wikidata mapping

> [!warning] Generated — do not edit
> Written by `{GEN} {vault}` from local data only. To change a match, edit the canonical decisions file `~/d/prod/wd/decisions-{vault.lower()}.json`, then rerun. Labels, descriptions and classes come from the cache in `~/d/downloads/wd/` (refresh with `python -m wd.cache fetch --refresh`).

> [!info] Two uses of "wd"
> - **the `wd` property** (`wd: Q123`): this page *is* that Wikidata item.
> - **a `wd:` value** (`about: [wd:Q123]`): a Wikidata id written inside another property's value, with `wd:` as its prefix. It says nothing about the page's own identity.

Pages in this vault matched to Wikidata items. `python -m wd.writeback {vault}` copies the best matches into page frontmatter: the `wd` property, with `wd-label` and `wd-desc`, or, for a page about an item rather than the item, a `wd:` value in `about` (`about: [wd:Q…]`); see page "Wikidata_Details" (Tech vault `_details/`) for what has been written.
- **Pages with a match or alternates:** {len(rows)} ({len(old)} already had the `wd` property, formerly `qid`)
- **Confidence:**
{conf_line}
- **Instance-of flags:** {flags} rows marked ⚠ — the match's class is not under the page's `kind:` class in Wikidata. "?" means the class chain left the cache, so it was not checked.

Confidence values:
- **verified:** the id was already in the page's frontmatter, and Wikidata's label matches the page name.
- **exact:** Wikidata's label equals the page name, and no other search hit has that label.
- **picked:** chosen from several candidates or under a different name; worth a glance.
- **corrected:** the first automatic pick was wrong and was replaced by hand.
- **unsure:** no single best match; only alternates are listed.

## New matches

{H}
"""
        + "\n".join(row(r) for r in new)
        + f"""

## Already in frontmatter

{H}
"""
        + "\n".join(row(r) for r in old)
        + """

## Searched, no confident match

"""
        + "\n".join(f"- [[{p}]]" for p in dec["nomatch"])
        + f"""

## Not searched

{dec['skipped']}.
"""
    )
    dest = VAULTS / vault / "_workbench" / "Wikidata mapping.md"
    dest.write_text(out)
    print(
        f"wrote {dest}: {len(rows)} rows, {dict(cnt)}, flags {flags}, uncached ids {missing[:10]}"
    )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Personal")
