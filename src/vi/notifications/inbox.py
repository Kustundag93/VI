"""Gmail IMAP — 'EVET <TICKER>' / 'HAYIR <TICKER>' reply yakalama.

Env vars (.env):
    GMAIL_USER, GMAIL_APP_PASSWORD  — propose_positions email gönderimi ile aynı

Kullanım:
    from vi.notifications.inbox import scan_approval_replies
    approvals = scan_approval_replies(hours_back=168)
    # [{'ticker': 'MAS', 'decision': 'EVET', 'uid': b'42', 'subject': '...'}, ...]
"""
from __future__ import annotations

import email
import imaplib
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterator, Optional

log = logging.getLogger(__name__)

_IMAP_HOST: str = "imap.gmail.com"
_IMAP_PORT: int = 993

# "EVET MAS" veya "HAYIR AAPL" — subject VEYA body
_APPROVAL_RE = re.compile(
    r"\b(EVET|HAYIR)\s+([A-Z][A-Z0-9.\-]{0,6})\b",
    flags=re.IGNORECASE,
)

# Sadece önerdiğimiz mail'lere cevap alacak; subject "Pozisyon önerisi" içermeli
_PROPOSAL_SUBJECT_MARKER: str = "Pozisyon önerisi"


@dataclass(frozen=True)
class ApprovalReply:
    uid: bytes
    decision: str         # 'EVET' | 'HAYIR'
    ticker: str
    subject: str
    date: Optional[str]
    message_id: Optional[str]


def _env_or_raise() -> tuple[str, str]:
    user = os.environ.get("GMAIL_USER", "").strip()
    pw = os.environ.get("GMAIL_APP_PASSWORD", "").strip().replace(" ", "")
    if not user or not pw:
        raise RuntimeError("GMAIL_USER / GMAIL_APP_PASSWORD tanımlı değil (.env)")
    return user, pw


def _decode_part(msg) -> str:
    """Email body'yi text olarak topla (plain text öncelikli)."""
    if msg.is_multipart():
        parts = []
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype == "text/plain":
                try:
                    parts.append(part.get_payload(decode=True).decode(
                        part.get_content_charset() or "utf-8", errors="replace"))
                except Exception:
                    pass
        if parts:
            return "\n".join(parts)
        # Fallback html
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                try:
                    return part.get_payload(decode=True).decode(
                        part.get_content_charset() or "utf-8", errors="replace")
                except Exception:
                    return ""
    else:
        try:
            return msg.get_payload(decode=True).decode(
                msg.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            return str(msg.get_payload())
    return ""


def _parse_approval(subject: str, body: str) -> Optional[tuple[str, str]]:
    """Subject ve body içinde 'EVET/HAYIR TICKER' ara. Bulursa (decision, ticker) dön."""
    for text in (subject, body):
        if not text:
            continue
        m = _APPROVAL_RE.search(text)
        if m:
            return m.group(1).upper(), m.group(2).upper()
    return None


def scan_approval_replies(
    *,
    hours_back: int = 168,        # 7 gün default
    mark_seen: bool = False,
) -> list[ApprovalReply]:
    """Inbox'ı tara, 'EVET/HAYIR TICKER' cevaplarını yakala.

    hours_back: kaç saat öncesine kadar bakılsın.
    mark_seen: True → işlenen mailleri \\Seen flag ile işaretle (ikinci taramada skip).
               Polling setup'ta önerilir.
    """
    user, pw = _env_or_raise()
    replies: list[ApprovalReply] = []

    since = (datetime.now(timezone.utc) - timedelta(hours=hours_back)).date()
    since_str = since.strftime("%d-%b-%Y")

    m = imaplib.IMAP4_SSL(_IMAP_HOST, _IMAP_PORT)
    try:
        m.login(user, pw)
        m.select("INBOX")
        # Sadece VI proposal reply'ları: SUBJECT "Pozisyon önerisi" + SINCE
        typ, data = m.uid("SEARCH", None, f'(SINCE "{since_str}")')
        if typ != "OK" or not data or not data[0]:
            return replies

        uids = data[0].split()
        for uid in uids:
            typ, msg_data = m.uid("FETCH", uid, "(RFC822)")
            if typ != "OK" or not msg_data or not msg_data[0]:
                continue
            raw = msg_data[0][1]
            if not isinstance(raw, (bytes, bytearray)):
                continue
            msg = email.message_from_bytes(raw)

            subject = _header(msg, "Subject")
            # Sadece VI proposal reply'ı olanlar
            if _PROPOSAL_SUBJECT_MARKER not in subject:
                continue

            body = _decode_part(msg)
            parsed = _parse_approval(subject, body)
            if parsed is None:
                continue
            decision, ticker = parsed
            replies.append(ApprovalReply(
                uid=uid,
                decision=decision,
                ticker=ticker,
                subject=subject,
                date=_header(msg, "Date") or None,
                message_id=_header(msg, "Message-ID") or None,
            ))
            if mark_seen:
                m.uid("STORE", uid, "+FLAGS", "(\\Seen)")
    finally:
        try:
            m.close()
        except Exception:
            pass
        m.logout()

    return replies


def _header(msg, name: str) -> str:
    raw = msg.get(name, "")
    if not raw:
        return ""
    try:
        decoded = email.header.decode_header(raw)
        parts: list[str] = []
        for text, enc in decoded:
            if isinstance(text, bytes):
                parts.append(text.decode(enc or "utf-8", errors="replace"))
            else:
                parts.append(text)
        return "".join(parts)
    except Exception:
        return str(raw)
