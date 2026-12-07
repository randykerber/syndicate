"""Wikidata tools for the Obsidian vaults: cache, search, mapping, writeback, lint.

Code lives here; data stays in the warehouse:
  ~/d/downloads/wd/   cache of Wikidata entities and searches (canonical/observed)
  ~/d/prod/wd/        decisions-<vault>.json (canonical/asserted)

Run from syndicate/python:  uv run python -m wd.<module> ...
"""
