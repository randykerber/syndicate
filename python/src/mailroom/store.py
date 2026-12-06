"""Read-only access to Apple Mail's store. Part of the Mail System (see paths.py).

Mail's SQLite index is copied to the cache and opened read-only; message bodies
are read from the .emlx files. Nothing here writes to Mail.
"""

from __future__ import annotations

import email
import email.policy
import html
import re
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from mailroom.paths import ACCOUNTS, CACHE, ENVELOPE_INDEX, MAILROOT


@dataclass
class Msg:
    rowid: int
    received: str  # local time, "YYYY-MM-DD HH:MM:SS"
    sender: str  # address
    name: str  # display name
    subject: str
    message_id: str
    account: str  # Mail account name, e.g. "iCloud"
    mailbox: str  # path within the account, e.g. "Media/GenAI"


def snapshot() -> Path:
    """Copy Mail's index (with -wal/-shm) into the cache; return the copy's path."""
    CACHE.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        src = Path(str(ENVELOPE_INDEX) + suffix)
        if src.exists():
            shutil.copy2(src, CACHE / (src.name))
    return CACHE / ENVELOPE_INDEX.name


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or snapshot()
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def split_url(url: str) -> tuple[str, str]:
    """imap://<UUID>/Media/GenAI -> ("iCloud", "Media/GenAI")."""
    rest = url.split("://", 1)[1]
    uuid, _, box = rest.partition("/")
    return ACCOUNTS.get(uuid, uuid), unquote(box)


QUERY = """
select m.ROWID, datetime(m.date_received,'unixepoch','localtime'), a.address,
       coalesce(a.comment,''), s.subject, coalesce(mg.message_id_header, ''), mb.url
from messages m
join addresses a on m.sender = a.ROWID
join subjects s on m.subject = s.ROWID
join mailboxes mb on m.mailbox = mb.ROWID
left join message_global_data mg on m.global_message_id = mg.ROWID
where m.deleted = 0 and m.date_received >= strftime('%s', ?, 'utc')
"""


def messages_since(con: sqlite3.Connection, since: str, senders: set[str]) -> list[Msg]:
    """Messages received since `since` (local "YYYY-MM-DD[ HH:MM]") from any of `senders`."""
    out = []
    for rid, rec, addr, name, subj, mid, url in con.execute(QUERY, (since,)):
        if addr.lower() not in senders:
            continue
        acct, box = split_url(url)
        out.append(Msg(rid, rec, addr.lower(), name, subj, mid, acct, box))
    return out


def emlx_path(rowid: int) -> Path | None:
    """Find a message's .emlx file; prefer the full file over a .partial one."""
    full, partial = None, None
    for p in MAILROOT.glob(f"*/*/**/Messages/{rowid}.*emlx"):
        if p.name == f"{rowid}.emlx":
            full = p
            break
        partial = p
    return full or partial


def body_text(path: Path) -> str:
    """Plain text of an .emlx message; HTML is stripped of tags when there is no text part."""
    raw = path.read_bytes()
    nl = raw.index(b"\n")
    length = int(raw[:nl])
    msg = email.message_from_bytes(raw[nl + 1 : nl + 1 + length], policy=email.policy.default)
    plain, htm = None, None
    for part in msg.walk():
        ct = part.get_content_type()
        try:
            if ct == "text/plain" and plain is None:
                plain = part.get_content()
            elif ct == "text/html" and htm is None:
                htm = part.get_content()
        except Exception:
            pass
    if htm and (not plain or len(plain) < 200):
        t = re.sub(r"(?is)<(style|script)[^>]*>.*?</\1>", " ", htm)
        t = re.sub(r"<[^>]+>", " ", t)
        plain = html.unescape(t)
    text = plain or ""
    text = re.sub(r"https?://\S+", "", text)
    return re.sub(r"\s+", " ", text).strip()
