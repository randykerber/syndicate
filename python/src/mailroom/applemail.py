"""Changes to Apple Mail, only through Mail's AppleScript. Part of the Mail System (see paths.py).

Every move is appended to the move log (~/d/mail/log/moves.jsonl), so what was filed can be
traced and, if wanted, moved back.
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess

from mailroom.paths import LOG

SCRIPT = r"""
on run argv
    set {acct, srcBox, dstAcct, dstBox, mid, doMove} to argv
    tell application "Mail"
        set src to mailbox srcBox of account acct
        set ms to (messages of src whose message id is mid)
        if (count of ms) = 0 then return "missing"
        if doMove is "yes" then
            set dst to mailbox dstBox of account dstAcct
            move item 1 of ms to dst
            return "moved"
        end if
        return "found"
    end tell
end run
"""


def _bare(message_id: str) -> str:
    return message_id.strip().removeprefix("<").removesuffix(">")


def move(
    account: str, src: str, dst_account: str, dst: str, message_id: str, dry_run: bool = True
) -> str:
    """Move one message, found by Message-ID in `src` of `account`, to `dst` of `dst_account`.

    Returns "moved", "found" (dry run), "missing" or "error: ...". Logs real moves.
    """
    args = [account, src, dst_account, dst, _bare(message_id), "no" if dry_run else "yes"]
    r = subprocess.run(
        ["osascript", "-", *args], input=SCRIPT, capture_output=True, text=True, timeout=120
    )
    result = r.stdout.strip() if r.returncode == 0 else f"error: {r.stderr.strip()}"
    if result == "moved":
        LOG.mkdir(parents=True, exist_ok=True)
        with (LOG / "moves.jsonl").open("a") as f:
            f.write(json.dumps({
                "at": dt.datetime.now().isoformat(timespec="seconds"),
                "from": f"{account}:{src}", "to": f"{dst_account}:{dst}", "message_id": _bare(message_id),
            }) + "\n")
    return result
