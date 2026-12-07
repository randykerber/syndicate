"""Batch Wikidata entity search for many terms; results go to the shared cache.

Usage: python -m wd.search terms.txt   (one term per line)
Terms already in ~/d/downloads/wd/searches/ are skipped. 40 terms per SPARQL
query via the mwapi EntitySearch service; honors Retry-After.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from wd.cache import SRCH, save_search, slug

UA = "vault-mapper/0.4 (personal research script; batched, low volume)"
LIMIT = 7


def sparql(q: str) -> list | None:
    for _ in range(6):
        req = urllib.request.Request(
            "https://query.wikidata.org/sparql",
            data=urllib.parse.urlencode({"query": q}).encode(),
            headers={"User-Agent": UA, "Accept": "application/sparql-results+json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["results"]["bindings"]
        except urllib.error.HTTPError as e:
            wait = (
                int(e.headers.get("Retry-After") or 30) if e.code in (429, 503) else 0
            )
            if not wait:
                print("  HTTP", e.code, flush=True)
                return None
            print(f"  {e.code}, waiting {wait}s", flush=True)
            time.sleep(wait)
    return None


def esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace('"', '\\"')


def main(path: str) -> None:
    terms = sorted(
        {t.strip() for t in Path(path).read_text().splitlines() if t.strip()}
    )
    todo = [t for t in terms if not (SRCH / f"{slug(t)}.json").exists()]
    print(f"{len(terms)} terms, {len(todo)} to search", flush=True)
    for i in range(0, len(todo), 40):
        chunk = todo[i : i + 40]
        vals = " ".join(f'"{esc(t)}"' for t in chunk)
        q = f"""SELECT ?t ?item ?ord ?l ?d WHERE {{ VALUES ?t {{ {vals} }}
 SERVICE wikibase:mwapi {{ bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "EntitySearch"; mwapi:search ?t; mwapi:language "en"; mwapi:limit "{LIMIT}". ?item wikibase:apiOutputItem mwapi:item. ?ord wikibase:apiOrdinal true. }}
 OPTIONAL {{?item rdfs:label ?l FILTER(lang(?l)="en")}} OPTIONAL {{?item schema:description ?d FILTER(lang(?d)="en")}} }}"""
        b = sparql(q)
        if b is None:
            print("  batch failed", i, flush=True)
            continue
        hits: dict[str, list] = {t: [] for t in chunk}
        for r in b:
            t = r["t"]["value"]
            if t in hits:
                hits[t].append(
                    (
                        int(r["ord"]["value"]),
                        r["item"]["value"].rsplit("/", 1)[1],
                        r.get("l", {}).get("value", ""),
                        r.get("d", {}).get("value", ""),
                    )
                )
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for t, h in hits.items():
            save_search(
                t,
                [x[1:] for x in sorted(set(h))],
                "wikidata EntitySearch via SPARQL mwapi",
                stamp,
                LIMIT,
            )
        print(f"  {i + len(chunk)}/{len(todo)}", flush=True)
        time.sleep(5)


if __name__ == "__main__":
    main(sys.argv[1])
