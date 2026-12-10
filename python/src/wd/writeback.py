"""Write a page's Wikidata link into its YAML frontmatter, from the decisions file.

Reads the canonical decisions file and the local entity cache; no network.
Idempotent: rerun after any decision change or cache refresh and only pages
whose values differ change.

Usage:
  python -m wd.writeback Tech            dry run: report what would change
  python -m wd.writeback Tech --apply    write the files

A decisions row's `relation` says which keys the page gets:
  identity  (default) wd, wd-label, wd-desc: the page is the entity
            (was "is" until 2026-12-10; `is` is now the page property for
            non-rigid class membership)
  about  `about`, always a YAML list, from the row's `about` list, and no wd
         keys: the page describes no thing, it is about X. Each value is a
         wikilink "[[Page]]" when the vault has a page for X, else a
         prefixed id (wd:Q123), else plain text. The row's `wd` field is
         kept as a note of the entity; it is not written.
A reviewed row with no wd (a confirmed "no match") removes the wd keys.
The value rule (Randy, 2026-12-07): one key per relation, values a link, a
prefix:ID or text, always a list. Page "Identity and Link Keys" (Personal
vault _workbench/).

Rules:
- Frontmatter is created at the top of the page when the page has none.
- wd, wd-label, wd-desc (and legacy wd-about, qid) entries are replaced in
  place; `about` only on rows with relation "about". An entry is its key
  line plus any indented or "- " lines under it.
- A page whose frontmatter holds a different wd, or a different set of
  `about` values, is reported and skipped, unless the row's method is
  "existing".
- Generated pages (generated-by in frontmatter, or under a gen/ folder) are
  never touched.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

D = Path.home() / "d"
CACHE = D / "downloads" / "wd" / "entities"
PROD = D / "prod" / "wd"
VAULTS = Path.home() / "local" / "obsidian"
KEY_RE = re.compile(r"^(wd|wd-label|wd-desc|wd-about|qid):.*$")
ABOUT_RE = re.compile(r"^about:.*$")
RELATIONS = ("identity", "about")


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


def entries(fm: list[str]) -> list[list[str]]:
    """Group frontmatter lines: a key line plus its indented or "- " lines."""
    out: list[list[str]] = []
    for x in fm:
        if out and (x[:1] in (" ", "\t", "-") or not x.strip()):
            out[-1].append(x)
        else:
            out.append([x])
    return out


def key(entry: list[str]) -> str:
    return entry[0].partition(":")[0]


def value(fm: list[str], *keys: str) -> str | None:
    for x in fm:
        k, _, v = x.partition(":")
        if k in keys:
            return v.strip().strip("\"'") or None
    return None


def values(fm: list[str], name: str) -> list[str]:
    """A key's value(s) as a list of strings, whether written single or list."""
    for e in entries(fm):
        if key(e) == name:
            try:
                v = yaml.safe_load("\n".join(e)).get(name)
            except yaml.YAMLError:
                return ["<unparsable>"]
            if v is None:
                return []
            return [str(x) for x in (v if isinstance(v, list) else [v])]
    return []


_ids: dict[str, dict[str, str]] = {}


def denotes(vals: list[str], vault: str) -> set[str]:
    """`about` values reduced to what they denote: a wd:Q value and a link to
    a page whose wd property is Q both become Q, so swapping one for the
    other (the expected upgrade) is not a conflict."""
    from wd import hops

    if vault not in _ids:
        _ids[vault] = {
            Path(p).stem: q for q, ps in hops.wd_pages(vault).items() for p in ps
        }
    out = set()
    for v in vals:
        if v.startswith("wd:"):
            out.add(v[3:])
        elif v.startswith("[[") and v.endswith("]]"):
            name = v[2:-2].split("|")[0].split("#")[0]
            out.add(_ids[vault].get(name, v))
        else:
            out.add(v)
    return out


def item(v: str) -> str:
    return (
        f"  - {q(v) if v.startswith('[[') or ': ' in v or v[:1] in '#&*!|>%@`' else v}"
    )


def new_lines(r: dict) -> list[str]:
    rel = r.get("relation", "identity")
    if rel == "about":
        return ["about:", *(item(v) for v in r["about"])]
    lab, desc = text(r["wd"], "labels"), text(r["wd"], "descriptions")
    out = [f"wd: {r['wd']}"]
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
        rel = r.get("relation", "identity")
        about = r.get("about")
        if rel not in RELATIONS or (
            rel == "about" and not (isinstance(about, list) and about)
        ):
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
            (lambda e: KEY_RE.match(e[0]) or ABOUT_RE.match(e[0]))
            if rel == "about"
            else (lambda e: KEY_RE.match(e[0]))
        )
        if fm is None and drop:
            same += 1
            continue
        if fm is None:
            out = "---\n" + "\n".join(new) + "\n---\n" + s
        else:
            if r["method"] != "existing" and not drop:
                cur = value(fm, "wd", "wd-about", "qid")
                if rel == "identity" and cur and r["wd"] and cur != r["wd"]:
                    conflicts.append(
                        f"{r['page']}: page has {cur}, decision says {r['wd']}"
                    )
                    continue
                cur_about = values(fm, "about")
                if (
                    rel == "about"
                    and cur_about
                    and denotes(cur_about, vault) != denotes(r["about"], vault)
                ):
                    conflicts.append(
                        f"{r['page']}: page has about {cur_about}, decision says {r['about']}"
                    )
                    continue
            es = entries(fm)
            at = next((i for i, e in enumerate(es) if managed(e)), None)
            keep = [e for e in es if not managed(e)]
            if at is None:
                kept = keep + [new]
            else:
                at -= sum(1 for e in es[:at] if managed(e))
                kept = keep[:at] + [new] + keep[at:]
            lines = [x for e in kept for x in e]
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
