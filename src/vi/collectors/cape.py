"""Shiller CAPE (Cyclically Adjusted P/E) collector.

Spec Bölüm 1.5 + 7.2: CAPE monthly series. multpl.com HTML scraper yedek,
Shiller ie_data.xls birincil. Phase 1 için multpl.com yeterli — aylık data,
SP500'ün 10-yıl reel earnings ortalamasına göre P/E.

Kaynak: https://www.multpl.com/shiller-pe/table/by-month
Format: HTML table, sütunlar `Date | Value`. Tarih formatı örn. "Apr 1, 2026".

SQLite'a `macro_series` tablosuna series_id="SHILLER_CAPE" ile yazılır
(diğer makro seriler ile aynı katmanda → `get_macro(db, 'SHILLER_CAPE')`).

Kullanım:
    from vi.collectors.cape import refresh_cape
    refresh_cape(conn)
"""
from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

CAPE_SERIES_ID: str = "SHILLER_CAPE"
MULTPL_URL: str = "https://www.multpl.com/shiller-pe/table/by-month"
_DEFAULT_UA: str = "Value Investment Agent (research)"


@dataclass(frozen=True)
class CapeObservation:
    observation_date: str      # ISO yyyy-mm-dd (ayın ilk günü)
    value: float


def _parse_date(text: str) -> Optional[str]:
    """multpl.com tarih formatı: 'Apr 1, 2026' veya 'Apr, 2026'."""
    text = text.strip()
    for fmt in ("%b %d, %Y", "%b, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_value(text: str) -> Optional[float]:
    """multpl.com değer formatı: '31.45' veya '31.45 ' veya '31.45\n'."""
    m = re.search(r"([\d]+\.[\d]+)", text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def parse_cape_html(html: str) -> list[CapeObservation]:
    """multpl.com HTML'den (date, value) tuple'ları çıkarır.

    Sayfada '<table id="datatable">' içinde satırlar var; eski tarih üstte olmaz —
    multpl'da genelde reverse-chronological (en güncel üstte). Sıralama ISO
    date'e göre yapılır, duplicate (aynı ay) çoğulsa en son kazanır.
    """
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="datatable") or soup.find("table")
    if table is None:
        return []

    seen: dict[str, float] = {}
    for row in table.find_all("tr"):
        cells = row.find_all(("td", "th"))
        if len(cells) < 2:
            continue
        d = _parse_date(cells[0].get_text())
        v = _parse_value(cells[1].get_text())
        if d is None or v is None:
            continue
        seen[d] = v

    return [CapeObservation(d, v) for d, v in sorted(seen.items())]


def fetch_cape_history(
    *,
    url: str = MULTPL_URL,
    session: Optional[requests.Session] = None,
    user_agent: str = _DEFAULT_UA,
    timeout: float = 30.0,
) -> list[CapeObservation]:
    """multpl.com'dan CAPE history çeker (tüm aylık seri)."""
    s = session or requests.Session()
    resp = s.get(
        url,
        headers={"User-Agent": user_agent, "Accept": "text/html"},
        timeout=timeout,
    )
    resp.raise_for_status()
    return parse_cape_html(resp.text)


def latest_cape_date(conn: sqlite3.Connection) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(observation_date) AS d FROM macro_series WHERE series_id = ?",
        (CAPE_SERIES_ID,),
    ).fetchone()
    return row["d"] if row and row["d"] else None


def upsert_cape(conn: sqlite3.Connection, obs: Iterable[CapeObservation]) -> int:
    payload = [(CAPE_SERIES_ID, o.observation_date, o.value) for o in obs]
    if not payload:
        return 0
    conn.executemany(
        """
        INSERT OR REPLACE INTO macro_series (series_id, observation_date, value)
        VALUES (?, ?, ?)
        """,
        payload,
    )
    return len(payload)


def refresh_cape(
    conn: sqlite3.Connection,
    *,
    session: Optional[requests.Session] = None,
    incremental: bool = True,
) -> int:
    """multpl.com'dan çek, macro_series'e yaz. Yazılan satır sayısını döner.

    incremental=True (default): mevcut latest date'in sonrasını filtrele.
    """
    history = fetch_cape_history(session=session)
    if incremental:
        cutoff = latest_cape_date(conn)
        if cutoff:
            history = [o for o in history if o.observation_date > cutoff]
    if not history:
        return 0
    n = upsert_cape(conn, history)
    conn.commit()
    log.info("CAPE: %d observation upserted", n)
    return n
