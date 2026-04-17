"""sec_events tablosu erişimi — Stage A red flag kontrolleri için."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional


@dataclass(frozen=True)
class SecEventRecord:
    ticker: str
    cik: str
    filing_date: str
    form: str
    items: str
    accession_number: str


def get_sec_events(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    since_date: Optional[str] = None,
    item_contains: Optional[str] = None,
    form: Optional[str] = None,
) -> list[SecEventRecord]:
    """Ticker için kritik SEC event'leri (filing_date DESC).

    since_date: bu tarihten sonraki (inclusive) eventler. 'yyyy-mm-dd'.
    item_contains: items field'ında bu kodu içerenler (örn '4.02').
    form: belirli form ('8-K', 'NT 10-K', 'NT 10-Q').
    """
    sql = "SELECT * FROM sec_events WHERE ticker = ?"
    params: list = [ticker.upper()]
    if since_date:
        sql += " AND filing_date >= ?"
        params.append(since_date)
    if form:
        sql += " AND form = ?"
        params.append(form)
    if item_contains:
        sql += " AND items LIKE ?"
        params.append(f"%{item_contains}%")
    sql += " ORDER BY filing_date DESC"
    rows = conn.execute(sql, params).fetchall()
    return [
        SecEventRecord(
            ticker=r["ticker"], cik=r["cik"],
            filing_date=r["filing_date"], form=r["form"],
            items=r["items"] or "", accession_number=r["accession_number"] or "",
        )
        for r in rows
    ]


def _date_n_years_ago(n: int, *, now: Optional[datetime] = None) -> str:
    today = (now or datetime.now(timezone.utc)).date()
    return (today - timedelta(days=int(365.25 * n))).isoformat()


def has_restatement_since(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    years: int = 2,
    now: Optional[datetime] = None,
) -> bool:
    """Son N yılda 8-K item 4.02 (accounting restatement) var mı.

    Stage A hard filter (spec Bölüm 3.x'teki red flag listesinin parçası).
    """
    events = get_sec_events(
        conn, ticker,
        since_date=_date_n_years_ago(years, now=now),
        item_contains="4.02", form="8-K",
    )
    return len(events) > 0


def has_auditor_change_since(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    years: int = 2,
    now: Optional[datetime] = None,
) -> bool:
    """Son N yılda 8-K item 4.01 (auditor change) var mı."""
    events = get_sec_events(
        conn, ticker,
        since_date=_date_n_years_ago(years, now=now),
        item_contains="4.01", form="8-K",
    )
    return len(events) > 0


def has_cfo_departure_since(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    years: int = 2,
    now: Optional[datetime] = None,
) -> bool:
    """Son N yılda 8-K item 5.02 (exec departure) var mı.

    Not: 5.02 sadece CFO değil, tüm officer'ları kapsar; "CFO+restatement"
    kombinasyonu Stage A hard filter'ın gerçek target'ı (spec Bölüm 3.x).
    """
    events = get_sec_events(
        conn, ticker,
        since_date=_date_n_years_ago(years, now=now),
        item_contains="5.02", form="8-K",
    )
    return len(events) > 0
