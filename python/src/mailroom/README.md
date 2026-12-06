# mailroom

The code of the **Mail System**: Claude-assisted handling of Randy's Apple Mail, built case by case (first case: the AI-newsletter digest).

- **What this is part of, and everything it created:** Tech vault page "Mail System" (`~/local/obsidian/Tech/_workbench/Mail/Mail System.md`), section "Inventory".
- **How Claude runs it:** the global skill `mail` (`~/.claude/skills/mail/SKILL.md`).
- **Data and state:** `~/d/mail/` (see its README).
- **Remove everything:** `uv run python -m mailroom teardown` (dry run), then `--yes`.

Mail is read from a copy of Apple Mail's index and its `.emlx` files, and changed only through Mail's AppleScript. Every move is logged in `~/d/mail/log/moves.jsonl`.

Not part of this: `src/hedgeye/mail/` and `scratch/mail-import/` belong to the Hedgeye pipeline.
