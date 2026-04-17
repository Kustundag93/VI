"""S&P 500 universe tracker.

Kaynak (Bölüm 8.1): datahub.io "core/s-and-p-500-companies" — Wikipedia'dan
otomatik güncellenen CSV. CIK field dahil (SEC EDGAR için şart).

Haftalık Pazartesi refresh. Önceki snapshot ile diff → universe_changes log
(survivorship bias).
"""
from __future__ import annotations

import io
import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Optional

import pandas as pd
import requests

log = logging.getLogger(__name__)

CONSTITUENTS_URL = (
    "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/"
    "main/data/constituents.csv"
)


@dataclass(frozen=True)
class UniverseDiff:
    added: list[str]
    removed: list[str]


def fetch_constituents(
    *,
    session: Optional[requests.Session] = None,
    timeout: float = 30.0,
) -> pd.DataFrame:
    owns = session is None
    if owns:
        session = requests.Session()
    try:
        r = session.get(CONSTITUENTS_URL, timeout=timeout)
        r.raise_for_status()
        content = r.content
    finally:
        if owns:
            session.close()
    return pd.read_csv(io.BytesIO(content))


def _current_active_tickers(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT ticker FROM companies WHERE status = 'active'"
    ).fetchall()
    return {r["ticker"] for r in rows}


def _normalize(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def _normalize_cik(value) -> Optional[str]:
    s = _normalize(value)
    if not s:
        return None
    # datahub CSV CIK'i integer olarak verebilir; 10 haneye zero-pad
    try:
        return f"{int(float(s)):010d}"
    except (TypeError, ValueError):
        return s


def upsert_universe(
    conn: sqlite3.Connection,
    df: pd.DataFrame,
    *,
    event_date: Optional[date] = None,
) -> UniverseDiff:
    """df → companies; diff → universe_changes. Her iki tablo aynı işlemde yazılır."""
    if event_date is None:
        event_date = datetime.now(timezone.utc).date()

    # datahub CSV kolon adları zaman zaman değişir; esnek eşleme
    cols = {c.lower().strip(): c for c in df.columns}
    required = {"symbol", "security", "gics sector", "gics sub-industry"}
    missing = required - cols.keys()
    if missing:
        raise ValueError(f"Constituents CSV'de beklenen kolonlar eksik: {missing}")

    ticker_col = cols["symbol"]
    name_col = cols["security"]
    sector_col = cols["gics sector"]
    sub_col = cols["gics sub-industry"]
    cik_col = cols.get("cik")
    hq_col = cols.get("headquarters location")
    date_added_col = cols.get("date added") or cols.get("date first added")

    previous_active = _current_active_tickers(conn)
    new_active: set[str] = set()

    upserts: list[tuple] = []
    for rec in df.to_dict(orient="records"):
        ticker = _normalize(rec.get(ticker_col)).upper()
        if not ticker:
            continue
        new_active.add(ticker)
        upserts.append((
            ticker,
            _normalize(rec.get(name_col)),
            _normalize_cik(rec.get(cik_col)) if cik_col else None,
            _normalize(rec.get(sector_col)),
            _normalize(rec.get(sub_col)),
            _normalize(rec.get(hq_col)) if hq_col else "",
            _normalize(rec.get(date_added_col)) if date_added_col else "",
            "active",
        ))

    conn.executemany(
        """
        INSERT INTO companies
            (ticker, name, cik, gics_sector, gics_sub_industry,
             country, date_added_sp500, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET
            name = excluded.name,
            cik = COALESCE(excluded.cik, companies.cik),
            gics_sector = excluded.gics_sector,
            gics_sub_industry = excluded.gics_sub_industry,
            country = excluded.country,
            date_added_sp500 = CASE WHEN excluded.date_added_sp500 != ''
                                     THEN excluded.date_added_sp500
                                     ELSE companies.date_added_sp500 END,
            status = 'active'
        """,
        upserts,
    )

    added = sorted(new_active - previous_active)
    removed = sorted(previous_active - new_active)

    if removed:
        conn.executemany(
            "UPDATE companies SET status = 'removed' WHERE ticker = ?",
            [(t,) for t in removed],
        )

    changes = (
        [(event_date.isoformat(), t, "added") for t in added]
        + [(event_date.isoformat(), t, "removed") for t in removed]
    )
    if changes:
        conn.executemany(
            """
            INSERT OR IGNORE INTO universe_changes (event_date, ticker, action)
            VALUES (?, ?, ?)
            """,
            changes,
        )

    return UniverseDiff(added=added, removed=removed)


def refresh_universe(
    conn: sqlite3.Connection,
    *,
    session: Optional[requests.Session] = None,
    event_date: Optional[date] = None,
) -> UniverseDiff:
    df = fetch_constituents(session=session)
    return upsert_universe(conn, df, event_date=event_date)
