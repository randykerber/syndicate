"""Inventory of Dataview inline fields (`key:: value`) in a vault's page bodies.

Written for the move of inline fields into frontmatter, done together with
the renames in one pass (Randy, 2026-12-08). Writes one generated page,
<Vault>/_workbench/Inline fields inventory.md. Reads only; changes no page.

Usage:
  python -m vault.inline Tech

Position of a field (Randy, 2026-12-08: a field after just a heading and a
few lines still describes the page):
  top       before the first heading below H1, with at most TOP_LINES other
            non-empty lines above it (the H1, tag lines and other fields
            don't count)
  mid       anywhere else: it may describe a section, not the page
  sentence  inside prose, written (key:: value) or [key:: value]

Skipped: dot folders, archive/, _Archive/, raw/, atoms/, _workbench/,
gen/ folders, generated pages, fenced code blocks, frontmatter.
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

VAULTS = Path.home() / "local" / "obsidian"
GEN = "syndicate: python -m vault.inline"
SKIP_TOP = {"archive", "_Archive", "raw", "atoms", "_workbench", "_claude-sandbox"}
TOP_LINES = 5
LINE = re.compile(r"^\s*(?:[-*+]\s+)?([A-Za-z][\w -]{0,40}?)::(?!:)\s*(.*)$")
INNER = re.compile(r"[\[(]([A-Za-z][\w-]{0,40})::\s*([^\])]*)[\])]")
TAGS = re.compile(r"^\s*(#[\w/-]+\s*)+$")
FENCE = re.compile(r"^\s*(```|~~~)")


def group(k: str) -> str:
    return re.sub(r"[\s_-]+", "-", k.strip().lower())


def esc(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def body_lines(s: str) -> tuple[list[str], int]:
    """Lines after the frontmatter, and the line number of the first one."""
    if s.startswith("---\n"):
        end = s.find("\n---\n", 4)
        if end >= 0:
            head = s[: end + 5]
            return s[end + 5 :].split("\n"), head.count("\n") + 1
    return s.split("\n"), 1


def scan(vault: str) -> list[dict]:
    root = VAULTS / vault
    out = []
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(root)
        if (
            any(x.startswith(".") for x in rel.parts)
            or (len(rel.parts) > 1 and rel.parts[0] in SKIP_TOP)
            or "gen" in rel.parts[:-1]
        ):
            continue
        s = p.read_text(errors="replace")
        if re.search(r"^generated-by:", s[:3000], re.M):
            continue
        lines, first = body_lines(s)
        fenced = False
        heading = ""
        content = 0  # non-empty lines that aren't H1, tags or fields
        past_top = False
        for i, line in enumerate(lines):
            n = first + i
            if FENCE.match(line):
                fenced = not fenced
                continue
            if fenced:
                continue
            st = line.strip()
            if st.startswith("#") and not TAGS.match(st):
                level = len(st) - len(st.lstrip("#"))
                if level >= 2:
                    past_top = True
                    heading = st
                continue
            m = LINE.match(line)
            if m:
                pos = "top" if not past_top and content <= TOP_LINES else "mid"
                out.append(
                    {
                        "page": p.stem,
                        "path": str(rel),
                        "line": n,
                        "key": m.group(1).strip(),
                        "value": m.group(2).strip(),
                        "pos": pos,
                        "heading": heading,
                    }
                )
                continue
            for k, v in INNER.findall(line):
                out.append(
                    {
                        "page": p.stem,
                        "path": str(rel),
                        "line": n,
                        "key": k,
                        "value": v.strip(),
                        "pos": "sentence",
                        "heading": heading,
                    }
                )
            if st and not TAGS.match(st):
                content += 1
    return out


def main(vault: str) -> None:
    rows = scan(vault)
    by_key: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_key[r["key"]].append(r)
    groups: dict[str, set[str]] = defaultdict(set)
    for k in by_key:
        groups[group(k)].add(k)
    pos = Counter(r["pos"] for r in rows)
    pages = {r["path"] for r in rows}

    def variants(k: str) -> str:
        others = sorted(groups[group(k)] - {k})
        return ", ".join(f"`{o}`" for o in others)

    def samples(rs: list[dict]) -> str:
        seen: list[str] = []
        for r in rs:
            v = r["value"][:50]
            if v and v not in seen:
                seen.append(v)
            if len(seen) == 3:
                break
        return "<br>".join(esc(v) for v in seen)

    keys = sorted(by_key, key=lambda k: (-len(by_key[k]), k.lower()))
    out = [
        "---",
        f'generated-by: "{GEN} {vault}"',
        f"generated: {date.today()}",
        "---",
        "",
        "# Inline fields inventory",
        "",
        "> [!warning] Generated page, do not edit",
        f'> Written by `{GEN} {vault}` from the page bodies of this vault. It changes nothing. Decisions about each key go in a hand-kept mapping table, not here. Plan: queue item 4 on page "Wikidata Project" (Tech vault, `_Claude/ClobProjects/wikidata-prj/`).',
        "",
        f"{len(rows)} fields on {len(pages)} pages, {len(by_key)} distinct keys.",
        f"- **top**, before the first heading below H1 and after at most {TOP_LINES} other lines; describes the page: {pos['top']}",
        f"- **mid**, further down; may describe a section, not the page: {pos['mid']}",
        f"- **sentence**, inside prose as `(key:: value)` or `[key:: value]`: {pos['sentence']}",
        "",
        "Skipped: archive, raw, atoms and workbench folders, generated pages, code blocks.",
        "",
        "## Keys",
        "",
        "Variants: other keys that differ only by case, `_`, `-` or spaces.",
        "",
        "| Key | Uses | Pages | Top | Mid | Sentence | Variants | Sample values |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for k in keys:
        rs = by_key[k]
        c = Counter(r["pos"] for r in rs)
        out.append(
            f"| `{esc(k)}` | {len(rs)} | {len({r['path'] for r in rs})} | {c['top']} | {c['mid']} "
            f"| {c['sentence']} | {variants(k)} | {samples(rs)} |"
        )
    for title, which, note in (
        (
            "Mid-page fields",
            "mid",
            "Each may describe a section rather than the page. Decide per key or per page.",
        ),
        (
            "Fields inside sentences",
            "sentence",
            "Part of the prose; normally left where they are.",
        ),
    ):
        sel = [r for r in rows if r["pos"] == which]
        out += [
            "",
            f"## {title}",
            "",
            f"{note} {len(sel)} fields on {len({r['path'] for r in sel})} pages.",
            "",
            "| Page | Line | Under heading | Field |",
            "|---|---|---|---|",
            *(
                f"| [[{r['page']}]] | {r['line']} | {esc(r['heading'])} | `{esc(r['key'])}:: {esc(r['value'][:60])}` |"
                for r in sel
            ),
        ]
    dest = VAULTS / vault / "_workbench" / "Inline fields inventory.md"
    dest.write_text("\n".join(out) + "\n")
    print(
        f"wrote {dest}: {len(rows)} fields, {len(pages)} pages, {len(by_key)} keys, {dict(pos)}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main(sys.argv[1])
