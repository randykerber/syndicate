"""Mailroom command line. Part of the Mail System (see paths.py).

Run from ~/gh/randykerber/syndicate/python:
    uv run python -m mailroom check
    uv run python -m mailroom teardown [--yes]
    uv run python -m mailroom ai-digest collect [--since YYYY-MM-DD]
    uv run python -m mailroom ai-digest publish <run-folder>
    uv run python -m mailroom ai-digest file <run-folder> [--yes]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from mailroom import ai_digest as digest, inventory
from mailroom.paths import DIGEST_RUNS


def _run(arg: str) -> Path:
    p = Path(arg)
    return p if p.is_absolute() else DIGEST_RUNS / arg


def main() -> None:
    ap = argparse.ArgumentParser(prog="mailroom")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    td = sub.add_parser("teardown")
    td.add_argument("--yes", action="store_true")
    dg = sub.add_parser("ai-digest")
    dsub = dg.add_subparsers(dest="step", required=True)
    c = dsub.add_parser("collect")
    c.add_argument("--since")
    p = dsub.add_parser("publish")
    p.add_argument("run")
    f = dsub.add_parser("file")
    f.add_argument("run")
    f.add_argument("--yes", action="store_true")
    a = ap.parse_args()

    if a.cmd == "check":
        problems = inventory.check()
        print("\n".join(problems) if problems else "clean: every item accounted for, no strays")
    elif a.cmd == "teardown":
        print("\n".join(inventory.teardown(a.yes)))
        if not a.yes:
            print("\nDry run. Nothing removed. Run with --yes to move all of the above to the Trash.")
    elif a.step == "collect":
        run = digest.collect(a.since)
        m = json.loads((run / "manifest.json").read_text())
        print(f"run {run.name}: {len(m['items'])} issues since {m['since']}")
        print(f"previous stories: {m['previous_stories']}")
        for it in m["items"]:
            print(f"  {it['received'][:16]}  {it['name'][:22]:22}  {it['mailbox'][:14]:14}  "
                  f"{it['chars']:6}  {it['subject'][:60]}")
    elif a.step == "publish":
        for p in digest.publish(_run(a.run)):
            print("published", p)
    elif a.step == "file":
        print("\n".join(digest.file(_run(a.run), a.yes)))
        if not a.yes:
            print("\nDry run. Nothing moved. Run with --yes to move them.")


if __name__ == "__main__":
    main()
