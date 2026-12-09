"""Cross-vault link checks (H1-H4) and the cross-vault twins list.

Used by wd.lint. Offline; reads the vaults only.

  H1  obsidian://open hop link into its own vault: use a wikilink instead
  H2  hop link whose target page doesn't exist
  H3  bear:// link that resolves to a vault page through bear_id(_retired)
  H4  hop link to another vault where this vault has its own page of that name

Twins: pages in two vaults that carry the same wd.
"""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

VAULTS = Path.home() / "local" / "obsidian"
VAULT_NAMES = ("Tech", "Personal", "Fin")
HOP = re.compile(r"obsidian://open\?[^\s)\]>\"'`]+")
BEAR = re.compile(r"bear://x-callback-url/open-note\?id=([A-F0-9-]+)")
BEAR_ID = re.compile(r'^bear_id(?:_retired)?: "?([A-F0-9-]+)', re.M)


def md_files(root: Path) -> list[Path]:
    return [
        p
        for p in root.rglob("*.md")
        if not any(part.startswith(".") for part in p.relative_to(root).parts)
    ]


class Vault:
    def __init__(self, name: str) -> None:
        self.name, self.root = name, VAULTS / name
        self.files = md_files(self.root)
        self.paths = {str(p.relative_to(self.root))[:-3] for p in self.files}
        self.names: dict[str, list[str]] = {}
        for p in self.files:
            self.names.setdefault(p.stem, []).append(str(p.relative_to(self.root)))

    def resolve(self, target: str) -> str | None:
        t = target.removesuffix(".md")
        if t in self.paths:
            return t + ".md"
        hits = self.names.get(Path(t).name, [])
        return hits[0] if len(hits) == 1 else None


_vaults: dict[str, Vault] = {}


def vault(name: str) -> Vault:
    if name not in _vaults:
        _vaults[name] = Vault(name)
    return _vaults[name]


def hop_target(url: str) -> tuple[str, str]:
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    return q.get("vault", [""])[0], q.get("file", q.get("path", [""]))[0]


def hop_url(vault_name: str, path: str) -> str:
    return "obsidian://open?" + urllib.parse.urlencode(
        {"vault": vault_name, "file": path.removesuffix(".md")},
        quote_via=urllib.parse.quote,
    )


def check(name: str) -> dict[str, list[dict]]:
    v = vault(name)
    bear_ids: dict[str, str] = {}
    texts = {}
    for p in v.files:
        s = p.read_text(errors="replace")
        texts[p] = s
        m = BEAR_ID.search(s[:3000])
        if m:
            bear_ids[m.group(1)] = p.stem
    out: dict[str, list[dict]] = {"H1": [], "H2": [], "H3": [], "H4": []}
    for p, s in texts.items():
        if "obsidian://open" not in s and "bear://" not in s:
            continue
        if re.search(r"^generated-by:", s[:2000], re.M):
            continue  # generated pages are fixed by rerunning their generator
        rel = str(p.relative_to(v.root))
        for n, line in enumerate(s.splitlines(), 1):
            for url in HOP.findall(line):
                tv, tf = hop_target(url)
                row = {
                    "page": p.stem,
                    "path": rel,
                    "line": n,
                    "url": url,
                    "target": f"{tv}: {tf}",
                }
                if tv not in VAULT_NAMES:
                    out["H2"].append({**row, "why": f"unknown vault {tv or '(none)'}"})
                    continue
                hit = vault(tv).resolve(tf)
                if hit is None:
                    out["H2"].append({**row, "why": "target page not found"})
                elif tv == name:
                    out["H1"].append({**row, "fix": f"[[{Path(hit).stem}]]"})
                elif (
                    v.names.get(Path(hit).stem, []) not in ([], [rel])
                    and len(v.names[Path(hit).stem]) == 1
                ):
                    out["H4"].append(
                        {**row, "fix": f"[[{Path(hit).stem}]] in this vault?"}
                    )
            for bid in BEAR.findall(line):
                t = bear_ids.get(bid)
                out["H3"].append(
                    {
                        "page": p.stem,
                        "path": rel,
                        "line": n,
                        "url": f"bear://…{bid[:8]}",
                        "target": t or "",
                        "fix": f"[[{t}]]" if t else "no page has this bear id",
                    }
                )
    return out


def wd_pages(name: str) -> dict[str, list[str]]:
    """wd -> page paths, from frontmatter."""
    from wd.lint import fm_value
    from wd.writeback import split

    out: dict[str, list[str]] = {}
    for p in vault(name).files:
        fm, _ = split(p.read_text(errors="replace"))
        if not fm or any(line.startswith("generated-by:") for line in fm):
            continue
        q = fm_value(fm, "wd")
        if q and re.fullmatch(r"[QP]\d+", q):
            out.setdefault(q, []).append(str(p.relative_to(vault(name).root)))
    return out


def twins(name: str) -> list[tuple[str, str, str, str]]:
    """(wd, page here, other vault, page there) for every shared wd."""
    here = wd_pages(name)
    rows = []
    for other in VAULT_NAMES:
        if other == name:
            continue
        there = wd_pages(other)
        for q in sorted(set(here) & set(there)):
            for a in here[q]:
                for b in there[q]:
                    rows.append((q, a, other, b))
    return sorted(rows, key=lambda r: Path(r[1]).stem.lower())


SKIP_TOP = {"archive", "_Archive", "raw", "atoms", "_workbench", "_claude-sandbox"}


def about_pages(name: str) -> dict[str, list[str]]:
    """wd -> paths of pages whose `about` holds a wd: value for it."""
    from wd.writeback import split, values

    out: dict[str, list[str]] = {}
    for p in vault(name).files:
        fm, _ = split(p.read_text(errors="replace"))
        if not fm or any(line.startswith("generated-by:") for line in fm):
            continue
        for v in values(fm, "about"):
            if re.fullmatch(r"wd:[QP]\d+", v):
                out.setdefault(v[3:], []).append(str(p.relative_to(vault(name).root)))
    return out


def about_pairs(name: str) -> list[tuple[str, str, str, str]]:
    """(wd, page here whose about has wd:Q, other vault, page there with wd: Q)."""
    here = about_pages(name)
    rows = []
    for other in VAULT_NAMES:
        if other == name:
            continue
        there = wd_pages(other)
        for q in sorted(set(here) & set(there)):
            for a in here[q]:
                for b in there[q]:
                    rows.append((q, a, other, b))
    return sorted(rows, key=lambda r: Path(r[1]).stem.lower())


def same_names(name: str) -> list[dict]:
    """Page names found in this vault and another, outside archive, raw,
    atoms and workbench folders: what would collide if the vaults merged.
    status: twin (same wd), different (both have a wd, not the same) or
    undecided (one side or both have no wd)."""

    def index(v: str) -> tuple[dict[str, list[str]], dict[str, str]]:
        ids = {p: q for q, ps in wd_pages(v).items() for p in ps}
        names: dict[str, list[str]] = {}
        for p in vault(v).files:
            rel = p.relative_to(vault(v).root)
            if rel.parts[0] in SKIP_TOP or "gen" in rel.parts[:-1]:
                continue
            names.setdefault(p.stem.lower(), []).append(str(rel))
        return names, ids

    here, here_ids = index(name)
    rows = []
    for other in VAULT_NAMES:
        if other == name:
            continue
        there, there_ids = index(other)
        for k in sorted(set(here) & set(there)):
            for a in here[k]:
                for b in there[k]:
                    qa, qb = here_ids.get(a), there_ids.get(b)
                    status = (
                        "twin"
                        if qa and qa == qb
                        else "different" if qa and qb else "undecided"
                    )
                    rows.append(
                        {
                            "here": a,
                            "wd_here": qa,
                            "other": other,
                            "there": b,
                            "wd_there": qb,
                            "status": status,
                        }
                    )
    order = {"different": 0, "undecided": 1, "twin": 2}
    return sorted(
        rows, key=lambda r: (order[r["status"]], Path(r["here"]).stem.lower())
    )
