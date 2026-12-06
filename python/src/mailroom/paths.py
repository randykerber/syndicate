"""Mailroom: where everything lives. Part of the Mail System.

Inventory of everything the Mail System creates: Tech vault page "Mail System"
(`_workbench/Mail/Mail System.md`), section "Inventory".
"""

from pathlib import Path

HOME = Path.home()

# Apple Mail's own store (read-only for us; never written)
MAILROOT = HOME / "Library/Mail/V10"
ENVELOPE_INDEX = MAILROOT / "MailData/Envelope Index"

# Our data and state (machine-facing)
DATA = HOME / "d/mail"
CACHE = DATA / "cache"
STATE = DATA / "state"
LOG = DATA / "log"
ARCHIVE = DATA / "archive"
DIGEST_RUNS = DATA / "ai-digest/runs"

# Vault side (human-facing), Tech vault
VAULT_MAIL = HOME / "local/obsidian/Tech/_workbench/Mail"
HUB_PAGE = VAULT_MAIL / "Mail System.md"
GEN = VAULT_MAIL / "gen"

# The Claude skill that runs it
SKILL_DIR = HOME / ".claude/skills/mail"

# The code itself
CODE_DIR = Path(__file__).resolve().parent

# Apple Mail account UUIDs (from mailbox URLs) -> account names Mail's AppleScript uses
ACCOUNTS = {
    "973820B1-7D31-467A-B45D-36C5CBD59703": "iCloud",
    "203337BF-521A-4E72-BD9B-AD0969FA0506": "Google",
}
