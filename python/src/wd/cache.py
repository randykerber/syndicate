"""Local cache of Wikidata entities and searches, shared by every vault.

Layout (under ~/d/downloads/wd/):
  entities/Q123.json  whole entity as returned by wbgetentities, plus _prov
  searches/<slug>.json  one search term's ranked hits, plus _prov

Entities are fetched once and kept verbatim (canonical/observed). Anything
derived from them (mapping tables, columns) is rebuilt from here, offline.

Usage:
  python -m wd.cache fetch Q1 Q2 ...        fetch entities not yet cached
  python -m wd.cache fetch -f ids.txt       same, ids one per line
  python -m wd.cache fetch --refresh ...    refetch even if cached
  python -m wd.cache classes [DEPTH]        fetch P31 classes of cached entities and
                                    their P279 superclasses, DEPTH levels (5)
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.home() / "d" / "downloads" / "wd"
ENT = ROOT / "entities"
SRCH = ROOT / "searches"
API = "https://www.wikidata.org/w/api.php"
UA = "vault-mapper/0.4 (personal research script; batched, low volume)"
LANGS = "en|mul"  # mul = Wikidata's language-independent default label
SITES = "enwiki"
BATCH = 50
PAUSE = 2.0


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(params: dict) -> dict:
    params = {**params, "format": "json", "maxlag": "5"}
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            if data.get("error", {}).get("code") == "maxlag":
                time.sleep(10)
                continue
            return data
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                wait = int(e.headers.get("Retry-After") or 30)
                print(f"  {e.code}, waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            raise
    raise RuntimeError("gave up after retries")


def path_for(eid: str) -> Path:
    return ENT / f"{eid}.json"


def cached(eid: str) -> dict | None:
    p = path_for(eid)
    return json.loads(p.read_text()) if p.exists() else None


def fetch(ids: list[str], refresh: bool = False) -> None:
    ENT.mkdir(parents=True, exist_ok=True)
    ids = sorted({i for i in ids if re.fullmatch(r"[QP]\d+", i)})
    todo = ids if refresh else [i for i in ids if not path_for(i).exists()]
    print(f"{len(ids)} ids, {len(todo)} to fetch", flush=True)
    for n in range(0, len(todo), BATCH):
        chunk = todo[n : n + BATCH]
        params = {
            "action": "wbgetentities",
            "ids": "|".join(chunk),
            "props": "info|labels|descriptions|aliases|claims|sitelinks/urls",
            "languages": LANGS,
            "sitefilter": SITES,
        }
        data = get(params)
        stamp = now()
        for eid, ent in data.get("entities", {}).items():
            prov = {
                "source": "wikidata wbgetentities",
                "params": {k: params[k] for k in ("props", "languages", "sitefilter")},
                "fetched": stamp,
                "lastrevid": ent.get("lastrevid"),
            }
            if "missing" in ent:
                prov["missing"] = True
            out = {"_prov": prov, "entity": ent}
            # a redirect comes back under its target id; store under both
            for key in {eid, ent.get("id", eid)}:
                path_for(key).write_text(json.dumps(out, ensure_ascii=False))
        print(f"  {n + len(chunk)}/{len(todo)}", flush=True)
        time.sleep(PAUSE)


def claim_ids(ent: dict, prop: str) -> list[str]:
    out = []
    for c in ent.get("claims", {}).get(prop, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(v, dict) and "id" in v:
            out.append(v["id"])
    return out


def fetch_classes(depth: int = 5) -> None:
    """Fetch the P31 classes of cached entities, then climb P279 `depth` levels."""
    want = set()
    for p in ENT.glob("*.json"):
        ent = json.loads(p.read_text())["entity"]
        want.update(claim_ids(ent, "P31"))
        want.update(claim_ids(ent, "P279"))
    for level in range(depth):
        fetch(sorted(want))
        nxt = set()
        for eid in want:
            p = path_for(eid)
            if p.exists():
                nxt.update(claim_ids(json.loads(p.read_text())["entity"], "P279"))
        want = {e for e in nxt if not path_for(e).exists()}
        print(f"level {level + 1}: {len(want)} new superclasses", flush=True)
        if not want:
            break


def slug(term: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", term).strip("-").lower()[:120] or "_"


def save_search(term: str, hits: list, source: str, fetched: str, limit: int) -> None:
    SRCH.mkdir(parents=True, exist_ok=True)
    out = {
        "_prov": {"source": source, "lang": "en", "limit": limit, "fetched": fetched},
        "term": term,
        "hits": [{"id": h[0], "label": h[1], "description": h[2]} for h in hits],
    }
    (SRCH / f"{slug(term)}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1)
    )


def main(argv: list[str]) -> None:
    if not argv:
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "fetch":
        refresh = "--refresh" in rest
        rest = [a for a in rest if a != "--refresh"]
        if rest[:1] == ["-f"]:
            rest = Path(rest[1]).read_text().split()
        fetch(rest, refresh)
    elif cmd == "classes":
        fetch_classes(int(rest[0]) if rest else 5)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
