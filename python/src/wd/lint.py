"""Lint the Wikidata ids written into a vault's page frontmatter.

Offline: reads page frontmatter, the canonical decisions file in ~/d/prod/wd/
and the entity cache in ~/d/downloads/wd/. Writes one generated page,
<Vault>/_workbench/Wikidata lint.md. Plan: page "Wikidata Lint Plan"
(Tech vault _workbench/).

Usage:
  python -m wd.lint Personal

Checks:
  L1  page name and Wikidata label (or any English alias, or English
      P1843 taxon common name) share no word
      and aren't spelling variants of each other
  L2  page name has an aspect word (subscription, trip, ...) the label lacks
  L3  the same wd on two or more pages of one vault
  D   frontmatter wd differs from the decisions file, or isn't in it
  A   `about` values break the value rule (page "Identity and Link Keys",
      Personal vault _workbench/): not a list; wd:Q… where this vault has a
      page with that wd (use the link); a link to no page; an unknown
      prefix; the retired key wd-about
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

from wd import hops
from wd.writeback import split, values

PREFIXES = {"wd"}  # registered id prefixes for relation values
WD_NOTE = """> [!info] Two uses of "wd"
> - **the `wd` property** (`wd: Q123`): this page *is* that Wikidata item.
> - **a `wd:` value** (`about: [wd:Q123]`): a Wikidata id written inside another property's value, with `wd:` as its prefix. It says nothing about the page's own identity."""
LINK = re.compile(r"^\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]$")

D = Path.home() / "d"
CACHE = D / "downloads" / "wd" / "entities"
PROD = D / "prod" / "wd"
VAULTS = Path.home() / "local" / "obsidian"
GEN = "syndicate: python -m wd.lint"
OUT = "_workbench/Wikidata lint.md"

STOP = {
    "the",
    "of",
    "and",
    "a",
    "an",
    "in",
    "on",
    "for",
    "to",
    "inc",
    "co",
    "llc",
    "ltd",
}
ASPECT = (
    "subscription subscriptions membership trip trips rafting shopping setup "
    "config configuration settings install installation plan plans review "
    "reviews notes tips guide tutorial howto pricing renewal account accounts "
    "history migration issues problems comparison vs"
).split()


def norm_words(s: str) -> set[str]:
    return {
        w
        for w in re.sub(r"[^a-z0-9]+", " ", s.lower()).split()
        if len(w) > 1 and w not in STOP
    }


def close(a: str, b: str) -> bool:
    """Same name up to spacing, punctuation, a plural or a small misspelling."""
    x, y = (re.sub(r"[^a-z0-9]+", "", t.lower()) for t in (a, b))
    if not x or not y:
        return False
    return x in y or y in x or SequenceMatcher(None, x, y).ratio() >= 0.8


def entity(eid: str) -> dict | None:
    p = CACHE / f"{eid}.json"
    return json.loads(p.read_text())["entity"] if p.exists() else None


def en(e: dict | None, field: str) -> str:
    v = (e or {}).get(field, {})
    return (v.get("en") or v.get("mul") or {}).get("value", "")


def common_names(e: dict | None) -> list[str]:
    """English values of P1843 "taxon common name" (a species' label is often
    its scientific name)."""
    out = []
    for c in (e or {}).get("claims", {}).get("P1843", []):
        v = (c.get("mainsnak", {}).get("datavalue") or {}).get("value") or {}
        if str(v.get("language", "")).startswith("en"):
            out.append(v["text"])
    return out


def aliases(e: dict | None) -> list[str]:
    a = (e or {}).get("aliases", {})
    return [x["value"] for x in a.get("en", []) + a.get("mul", [])]


def fm_value(fm: list[str], key: str) -> str | None:
    for line in fm:
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip().strip("\"'") or None
    return None


def scan(root: Path, abouts: list[dict] | None = None) -> list[dict]:
    pages = []
    for p in root.rglob("*.md"):
        rel = p.relative_to(root)
        if any(part.startswith(".") for part in rel.parts) or "gen" in rel.parts[:-1]:
            continue
        fm, _ = split(p.read_text(errors="replace"))
        if not fm or any(line.startswith("generated-by:") for line in fm):
            continue
        if abouts is not None and any(
            line.startswith(("about:", "wd-about:")) for line in fm
        ):
            abouts.append(
                {
                    "name": p.stem,
                    "path": str(rel),
                    "values": values(fm, "about"),
                    "single": any(
                        line.startswith("about:") and line[6:].strip() for line in fm
                    ),
                    "wd-about": fm_value(fm, "wd-about"),
                }
            )
        wd = fm_value(fm, "wd")
        if wd and re.fullmatch(r"[QP]\d+", wd):
            pages.append({"name": p.stem, "path": str(rel), "wd": wd})
    return sorted(pages, key=lambda r: r["name"].lower())


def sameas(path: Path) -> list[str]:
    fm, _ = split(path.read_text(errors="replace"))
    return values(fm or [], "same-as")


def esc(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def page(r: dict) -> str:
    return f"[[{r['name']}]]"


def wdlink(q: str) -> str:
    return f"[{q}](https://www.wikidata.org/wiki/{q})"


def main(vault: str) -> None:
    root = VAULTS / vault
    abouts: list[dict] = []
    pages = scan(root, abouts)
    dec = json.loads((PROD / f"decisions-{vault.lower()}.json").read_text())
    by_path = {r["path"]: r for r in dec["pages"] if r.get("path")}
    allow = {(a["check"], a["path"]) for a in dec.get("allow", [])}
    reviewed = {r["path"] for r in dec["pages"] if r.get("reviewed")}

    def quiet(check: str, r: dict) -> bool:
        return (check, r["path"]) in allow or (check != "D" and r["path"] in reviewed)

    l1, l2, drift = [], [], []
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in pages:
        e = entity(r["wd"])
        r["label"], r["desc"] = en(e, "labels"), en(e, "descriptions")
        names = [r["label"], *aliases(e), *common_names(e)]
        pw = norm_words(r["name"])
        if (
            pw
            and not any(pw & norm_words(n) or close(r["name"], n) for n in names if n)
            and not quiet("L1", r)
        ):
            l1.append(r)
        lw = set().union(*(norm_words(n) for n in names)) if names else set()
        hit = sorted(w for w in pw if w in ASPECT and w not in lw)
        if hit and not quiet("L2", r):
            l2.append({**r, "words": ", ".join(hit)})
        groups[r["wd"]].append(r)
        d = by_path.get(r["path"])
        if not quiet("D", r):
            if d is None:
                drift.append({**r, "why": "not in decisions file"})
            elif d.get("wd") != r["wd"]:
                drift.append(
                    {**r, "why": f"decisions file says {d.get('wd') or 'no match'}"}
                )
    l3 = {
        q: rs
        for q, rs in groups.items()
        if len(rs) > 1 and not all(quiet("L3", r) for r in rs)
    }

    by_wd = defaultdict(list)
    for r in pages:
        by_wd[r["wd"]].append(r["name"])
    v = hops.vault(vault)
    av = []
    for r in abouts:
        if ("A", r["path"]) in allow:
            continue
        why = []
        if r["wd-about"]:
            why.append(
                f"retired key `wd-about: {r['wd-about']}`: use `about: [wd:{r['wd-about']}]`"
            )
        if r["single"] and r["values"]:
            why.append("`about` is a single value: write it as a list")
        for x in r["values"]:
            if x.startswith("[") and not LINK.match(x):
                why.append(
                    f"`{esc(x)}`: an unquoted `[[…]]` reads as a nested list; quote it"
                )
                continue
            m = LINK.match(x)
            if m:
                if not v.resolve(m.group(1).strip()):
                    why.append(f"`{esc(x)}` links to no page")
                continue
            pre, colon, ident = x.partition(":")
            if (
                colon
                and re.fullmatch(r"[a-z][a-z0-9-]*", pre)
                and ident
                and " " not in ident
            ):
                if pre not in PREFIXES:
                    why.append(f"`{esc(x)}`: unknown prefix `{pre}`")
                elif ident in by_wd:
                    why.append(
                        f"`{x}`: use the link "
                        + " or ".join(f"`[[{n}]]`" for n in by_wd[ident])
                    )
        if why:
            av.append({**r, "why": "<br>".join(why)})

    h = {
        k: [r for r in rows if (k, r["path"]) not in allow]
        for k, rows in hops.check(vault).items()
    }
    out = [
        "---",
        f'generated-by: "{GEN} {vault}"',
        f"generated: {date.today()}",
        "---",
        "",
        "# Wikidata lint",
        "",
        "> [!warning] Generated page, do not edit",
        f"> Written by `{GEN} {vault}` from page frontmatter, the decisions file "
        f"`~/d/prod/wd/decisions-{vault.lower()}.json` and the cache in `~/d/downloads/wd/`. "
        "Repairs go in the decisions file, then `python -m wd.writeback`; then rerun this. "
        'Plan and repair rules: page "Wikidata Lint Plan" (Tech vault `_workbench/`).',
        "",
        WD_NOTE,
        "",
        f"{len(pages)} pages have the `wd` property. Findings:",
        f"- L1, name vs label: {len(l1)}",
        f"- L2, aspect words: {len(l2)}",
        f"- L3, shared id in this vault: {len(l3)} ids, {sum(len(v) for v in l3.values())} pages",
        f"- D, frontmatter vs decisions file: {len(drift)}",
        f"- A, `about` values ({len(abouts)} pages have one): {len(av)}",
        f"- S, twins without `same-as`: {sum(1 for q, a, ov, b in hops.twins(vault) if hops.hop_url(ov, b) not in sameas(root / a))}",
        f"- H1–H4, hop and Bear links: {len(h['H1'])}, {len(h['H2'])}, {len(h['H3'])}, {len(h['H4'])}",
        "",
        "Pages with the same `wd` property value in another vault: [[Cross-vault twins]].",
        "",
        "## L1 — page name and Wikidata label share no word",
        "",
        "Suspect: wrong entity, or an aspect page. English aliases and English taxon common names (P1843) count as a match, and so do spelling variants (spacing, plurals, small typos).",
        "",
        "| Page | `wd` property | Label | Description |",
        "|---|---|---|---|",
        *(
            f"| {page(r)} | {wdlink(r['wd'])} | {esc(r['label'])} | {esc(r['desc'])} |"
            for r in l1
        ),
        "",
        "## L2 — aspect words in the page name",
        "",
        'Suspect: the page is about an aspect of the entity. Repair: replace the `wd` property with `about: ["[[X]]"]` if the vault has a page for X, else with a `wd:` value, `about: [wd:Q…]`.',
        "",
        "| Page | Words | `wd` property | Label |",
        "|---|---|---|---|",
        *(
            f"| {page(r)} | {r['words']} | {wdlink(r['wd'])} | {esc(r['label'])} |"
            for r in l2
        ),
        "",
        "## L3 — the same id on several pages",
        "",
        "Several pages have the same `wd` property value. Suspect: duplicate pages (merge, or `distinct-from` on both) or aspect pages.",
        "",
        "| `wd` property | Label | Pages |",
        "|---|---|---|",
        *(
            f"| {wdlink(q)} | {esc(rs[0]['label'])} | {'<br>'.join(page(r) + ' `' + esc(r['path']) + '`' for r in rs)} |"
            for q, rs in sorted(l3.items(), key=lambda kv: kv[1][0]["label"].lower())
        ),
        "",
        "## D — frontmatter differs from the decisions file",
        "",
        "Someone edited the page, or the decisions file changed without a writeback. Decide which one wins.",
        "",
        "| Page | `wd` property | Why |",
        "|---|---|---|",
        *(f"| {page(r)} | {wdlink(r['wd'])} | {esc(r['why'])} |" for r in drift),
        "",
        "## A — `about` values",
        "",
        "Rule: `about` is always a list; each value is a link when the vault has the page, else a `wd:` value (`wd:Q…`), else text.",
        "",
        "| Page | Values | Finding |",
        "|---|---|---|",
        *(f"| {page(r)} | {esc(', '.join(r['values']))} | {r['why']} |" for r in av),
        "",
    ]
    hdr = {
        "H1": ("hop link into its own vault", "Use a wikilink."),
        "H2": (
            "hop link to a missing page",
            "Fix the target, or allowlist an example written in prose.",
        ),
        "H3": (
            "Bear link",
            "Replace with a wikilink to the page holding that bear id.",
        ),
        "H4": (
            "hop link where this vault has its own page of that name",
            "Point to the local page, or keep the hop if the other vault's page is the right one.",
        ),
    }
    for k, (title, how) in hdr.items():
        out += [
            f"## {k} — {title}",
            "",
            how,
            "",
            "| Page | Line | Target | Fix |",
            "|---|---|---|---|",
            *(
                f"| [[{r['page']}]] | {r['line']} | {esc(r['target'])} | {esc(r.get('fix') or r.get('why', ''))} |"
                for r in h[k]
            ),
            "",
        ]
    tw_all = hops.twins(vault)

    # Class pages in both vaults' vocab/ share a wd on purpose: the vaults keep
    # their class models in step (Randy, 2026-12-14). Listed apart, not as twins.
    def is_class_pair(a: str, b: str) -> bool:
        return a.startswith("vocab/") and b.startswith("vocab/")

    cls = [t for t in tw_all if is_class_pair(t[1], t[3])]
    tw = [t for t in tw_all if not is_class_pair(t[1], t[3])]
    ap = hops.about_pairs(vault)
    sn = hops.same_names(vault)
    twin_page = [
        "---",
        f'generated-by: "{GEN} {vault}"',
        f"generated: {date.today()}",
        "---",
        "",
        "# Cross-vault twins",
        "",
        "Four tables: twins (the same thing in two vaults, by the `wd` property, whatever the names), shared classes (class pages kept in step in both vaults), pages here about a page there, and pages with the same name in another vault.",
        "",
        "> [!warning] Generated page, do not edit",
        f"> Written by `{GEN} {vault}` from page frontmatter in all vaults. A twin is a page in another vault with the same `wd` property value.",
        "",
        WD_NOTE,
        "",
        f"{len(tw)} twins. The hop links open the other vault's page.",
        "",
        "## Twins",
        "",
        "A twin's page here should list the page there in `same-as` (Randy, 2026-12-08). Missing ones: `python -m wd.sameas --apply`.",
        "",
        "| Page here | `wd` property | Vault | Page there | `same-as` |",
        "|---|---|---|---|---|",
        *(
            f"| [[{Path(a).stem}]] | {wdlink(q)} | {ov} | [{esc(Path(b).stem)}]({hops.hop_url(ov, b)}) "
            f"| {'✓' if hops.hop_url(ov, b) in sameas(root / a) else '**missing**'} |"
            for q, a, ov, b in tw
        ),
        "",
        "## Shared classes",
        "",
        "Class pages in `vocab/` here and there with the same `wd` property. Kept in step on purpose, not merged (Randy, 2026-12-14).",
        "",
        "| Class here | `wd` property | Vault | Class there |",
        "|---|---|---|---|",
        *(
            f"| [[{Path(a).stem}]] | {wdlink(q)} | {ov} | [{esc(Path(b).stem)}]({hops.hop_url(ov, b)}) |"
            for q, a, ov, b in cls
        ),
        "",
        "## Pages here about a page there",
        "",
        "A page here has a `wd:` value in `about` (`about: [wd:Q123]`), and a page in another vault has that id as its `wd` property: the page there is the thing this page is about. A link can't cross vaults, so the hop link stands in.",
        "",
        f"{len(ap)} pairs.",
        "",
        "| Page here | `about` value | Vault | Page there |",
        "|---|---|---|---|",
        *(
            f"| [[{Path(a).stem}]] | {wdlink(q)} | {ov} | [{esc(Path(b).stem)}]({hops.hop_url(ov, b)}) |"
            for q, a, ov, b in ap
        ),
        "",
        "## Same name in another vault",
        "",
        "Page names (ignoring case) that also exist in another vault, outside archive, raw, atoms and workbench folders: what would collide if the vaults were merged. **twin**: the same `wd` property on both, the same thing. **different**: both have a `wd` property, with different ids, so two things share a name. **undecided**: one side or both have no `wd` property (Fin has none yet).",
        "",
        f"{len(sn)} pairs: "
        + ", ".join(
            f"{k} {v}" for k, v in sorted(Counter(r["status"] for r in sn).items())
        ),
        "",
        "| Status | Page here | `wd` here | Vault | Page there | `wd` there |",
        "|---|---|---|---|---|---|",
        *(
            f"| {r['status']} | [[{Path(r['here']).stem}]] | {wdlink(r['wd_here']) if r['wd_here'] else ''} "
            f"| {r['other']} | [{esc(Path(r['there']).stem)}]({hops.hop_url(r['other'], r['there'])}) "
            f"| {wdlink(r['wd_there']) if r['wd_there'] else ''} |"
            for r in sn
        ),
        "",
    ]
    (root / "_workbench" / "Cross-vault twins.md").write_text("\n".join(twin_page))
    dest = root / OUT
    dest.write_text("\n".join(out))
    print(
        f"wrote {dest}: L1 {len(l1)}, L2 {len(l2)}, L3 {len(l3)} ids, D {len(drift)}, A {len(av)}, "
        f"H {[len(v) for v in h.values()]}, twins {len(tw)}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main(sys.argv[1])
