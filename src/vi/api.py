"""Agent erişim API — Claude Code bu katman üzerinden SQL yazmadan veri çeker.

Kullanım:
    from vi.api import vi_db, get_piotroski_fscore, get_sector_wacc

    with vi_db() as db:
        score = get_piotroski_fscore(db, "AAPL", 2024)
        wacc = get_sector_wacc(db, "AAPL")

Her fonksiyon bir sqlite3.Connection alır; None dönen değerler "veri yok" demek.

Not: vi.moat.* circular import nedeniyle bu modülden re-export edilmez.
Agent doğrudan `from vi.moat import ...` kullanmalı.
"""
from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterator, Optional

from vi.db import connect
from vi.scheduler.freshness import get_data_freshness

log = logging.getLogger(__name__)


@contextmanager
def vi_db() -> Iterator[sqlite3.Connection]:
    """Default DB path ile bağlantı açar, bitince kapatır."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


# ─────────────────────────── companies ────────────────────────────

@dataclass(frozen=True)
class CompanyInfo:
    ticker: str
    name: str
    cik: Optional[str]
    gics_sector: str
    gics_sub_industry: str
    damodaran_industry: Optional[str]
    country: str
    date_added_sp500: Optional[str]
    status: str


def get_company_info(conn: sqlite3.Connection, ticker: str) -> Optional[CompanyInfo]:
    """Ticker için metadata; bulunamazsa None."""
    row = conn.execute(
        """SELECT ticker, name, cik, gics_sector, gics_sub_industry,
                  damodaran_industry, country, date_added_sp500, status
           FROM companies WHERE ticker = ?""",
        (ticker.upper(),),
    ).fetchone()
    if row is None:
        return None
    return CompanyInfo(
        ticker=row["ticker"],
        name=row["name"] or "",
        cik=row["cik"],
        gics_sector=row["gics_sector"] or "",
        gics_sub_industry=row["gics_sub_industry"] or "",
        damodaran_industry=row["damodaran_industry"],
        country=row["country"] or "",
        date_added_sp500=row["date_added_sp500"],
        status=row["status"] or "",
    )


def get_cik(conn: sqlite3.Connection, ticker: str) -> Optional[int]:
    """Ticker için SEC EDGAR CIK (int)."""
    row = conn.execute(
        "SELECT cik FROM companies WHERE ticker = ?",
        (ticker.upper(),),
    ).fetchone()
    if row is None or row["cik"] is None:
        return None
    try:
        return int(row["cik"])
    except (TypeError, ValueError):
        return None


def get_active_tickers(
    conn: sqlite3.Connection,
    *,
    sector: Optional[str] = None,
    exclude_sectors: Optional[list[str]] = None,
) -> list[str]:
    """S&P 500'deki aktif ticker'lar.

    sector: yalnızca bu GICS sektörü.
    exclude_sectors: bu sektörler hariç (Stage A: Financials/Utilities/Real Estate).
    """
    sql = "SELECT ticker FROM companies WHERE status = 'active'"
    params: list = []
    if sector is not None:
        sql += " AND gics_sector = ?"
        params.append(sector)
    if exclude_sectors:
        placeholders = ",".join(["?"] * len(exclude_sectors))
        sql += f" AND gics_sector NOT IN ({placeholders})"
        params.extend(exclude_sectors)
    sql += " ORDER BY ticker"
    rows = conn.execute(sql, params).fetchall()
    return [r["ticker"] for r in rows]


# ─────────────────────────── sec_events ────────────────────────────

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
    """Ticker için kritik SEC event'leri (filing_date DESC)."""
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
    conn: sqlite3.Connection, ticker: str, *,
    years: int = 2, now: Optional[datetime] = None,
) -> bool:
    """Son N yılda 8-K item 4.02 (accounting restatement) var mı."""
    events = get_sec_events(
        conn, ticker,
        since_date=_date_n_years_ago(years, now=now),
        item_contains="4.02", form="8-K",
    )
    return len(events) > 0


def has_auditor_change_since(
    conn: sqlite3.Connection, ticker: str, *,
    years: int = 2, now: Optional[datetime] = None,
) -> bool:
    """Son N yılda 8-K item 4.01 (auditor change) var mı."""
    events = get_sec_events(
        conn, ticker,
        since_date=_date_n_years_ago(years, now=now),
        item_contains="4.01", form="8-K",
    )
    return len(events) > 0


def has_cfo_departure_since(
    conn: sqlite3.Connection, ticker: str, *,
    years: int = 2, now: Optional[datetime] = None,
) -> bool:
    """DEPRECATED — use count_exec_departures_since() instead.

    Backward-compatibility shim. 8-K item 5.02 tüm officer'ları kapsar.
    """
    return count_exec_departures_since(conn, ticker, years=years, now=now) > 0


def count_exec_departures_since(
    conn: sqlite3.Connection, ticker: str, *,
    years: int = 2, now: Optional[datetime] = None,
) -> int:
    """Son N yılda 8-K item 5.02 (exec departure/board change) sayısı.

    0-2: normal rotation; 3+: instability signal (red flag).
    """
    events = get_sec_events(
        conn, ticker,
        since_date=_date_n_years_ago(years, now=now),
        item_contains="5.02", form="8-K",
    )
    return len(events)


# ─────────────────────────── fundamentals ────────────────────────────

def get_fundamental(
    conn: sqlite3.Connection,
    ticker: str,
    concept: str,
    fiscal_year: int,
    *,
    period: str = "FY",
) -> Optional[float]:
    """Tek bir (ticker, concept, year) için değer; yoksa None."""
    row = conn.execute(
        """SELECT value FROM fundamentals
           WHERE ticker = ? AND concept = ?
             AND fiscal_year = ? AND fiscal_period = ?""",
        (ticker.upper(), concept, fiscal_year, period),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def get_annual_fundamentals(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> dict[str, float]:
    """Tek yıl için {concept: value} sözlüğü (FY period'ı)."""
    rows = conn.execute(
        """SELECT concept, value FROM fundamentals
           WHERE ticker = ? AND fiscal_year = ? AND fiscal_period = 'FY'""",
        (ticker.upper(), fiscal_year),
    ).fetchall()
    return {r["concept"]: float(r["value"]) for r in rows if r["value"] is not None}


def get_concept_series(
    conn: sqlite3.Connection,
    ticker: str,
    concept: str,
    *,
    period: str = "FY",
    from_year: Optional[int] = None,
    to_year: Optional[int] = None,
) -> dict[int, float]:
    """Bir concept için yıllık seri: {fiscal_year: value}."""
    sql = """SELECT fiscal_year, value FROM fundamentals
             WHERE ticker = ? AND concept = ? AND fiscal_period = ?"""
    params: list = [ticker.upper(), concept, period]
    if from_year is not None:
        sql += " AND fiscal_year >= ?"
        params.append(from_year)
    if to_year is not None:
        sql += " AND fiscal_year <= ?"
        params.append(to_year)
    sql += " ORDER BY fiscal_year"
    rows = conn.execute(sql, params).fetchall()
    return {int(r["fiscal_year"]): float(r["value"]) for r in rows if r["value"] is not None}


# ─────────────────────────── macro ────────────────────────────

def get_macro(
    conn: sqlite3.Connection, series_id: str, observation_date: str,
) -> Optional[float]:
    """Belirli tarihte seri değeri. Observation yoksa None."""
    row = conn.execute(
        """SELECT value FROM macro_series
           WHERE series_id = ? AND observation_date = ?""",
        (series_id, observation_date),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def get_macro_latest(
    conn: sqlite3.Connection, series_id: str,
) -> Optional[tuple[str, float]]:
    """En son (observation_date, value) — veya None."""
    row = conn.execute(
        """SELECT observation_date, value FROM macro_series
           WHERE series_id = ? AND value IS NOT NULL
           ORDER BY observation_date DESC LIMIT 1""",
        (series_id,),
    ).fetchone()
    if row is None:
        return None
    return (row["observation_date"], float(row["value"]))


def get_macro_series(
    conn: sqlite3.Connection, series_id: str, *,
    from_date: Optional[str] = None, to_date: Optional[str] = None,
) -> dict[str, float]:
    """Tarih aralığında {date: value}."""
    sql = """SELECT observation_date, value FROM macro_series
             WHERE series_id = ? AND value IS NOT NULL"""
    params: list = [series_id]
    if from_date:
        sql += " AND observation_date >= ?"
        params.append(from_date)
    if to_date:
        sql += " AND observation_date <= ?"
        params.append(to_date)
    sql += " ORDER BY observation_date"
    rows = conn.execute(sql, params).fetchall()
    return {r["observation_date"]: float(r["value"]) for r in rows}


# ─────────────────────────── metrics ────────────────────────────

def get_metric(
    conn: sqlite3.Connection, ticker: str, metric_name: str, fiscal_year: int,
) -> Optional[float]:
    """Tek bir (ticker, metric, year) için değer; yoksa None."""
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = ? AND fiscal_year = ?""",
        (ticker.upper(), metric_name, fiscal_year),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def get_metric_series(
    conn: sqlite3.Connection, ticker: str, metric_name: str, *,
    from_year: Optional[int] = None, to_year: Optional[int] = None,
) -> dict[int, float]:
    """Bir metrik için yıllık seri: {fiscal_year: value}."""
    sql = """SELECT fiscal_year, value FROM company_metrics
             WHERE ticker = ? AND metric_name = ?"""
    params: list = [ticker.upper(), metric_name]
    if from_year is not None:
        sql += " AND fiscal_year >= ?"
        params.append(from_year)
    if to_year is not None:
        sql += " AND fiscal_year <= ?"
        params.append(to_year)
    sql += " ORDER BY fiscal_year"
    rows = conn.execute(sql, params).fetchall()
    return {int(r["fiscal_year"]): float(r["value"]) for r in rows if r["value"] is not None}


def get_piotroski_fscore(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[int]:
    """Piotroski F-Score (0-9). Bulunamazsa None."""
    v = get_metric(conn, ticker, "piotroski_fscore", fiscal_year)
    return int(v) if v is not None else None


def get_beneish_m_score(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    """Beneish M-Score. Manipülasyon eşiği: M > -1.49."""
    return get_metric(conn, ticker, "beneish_m_score", fiscal_year)


def get_roc_greenblatt(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    """Greenblatt ROC = EBIT / (NWC + Net Fixed Assets)."""
    return get_metric(conn, ticker, "roc_greenblatt", fiscal_year)


def get_roic_classical(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    """Klasik ROIC = NOPAT / Avg Invested Capital."""
    return get_metric(conn, ticker, "roic_classical", fiscal_year)


# ─────────────────────────── prices ────────────────────────────

def get_latest_price(
    conn: sqlite3.Connection, ticker: str, *, adjusted: bool = True,
) -> Optional[tuple[str, float]]:
    """En son (trade_date, close) — adjusted=True adj_close, False raw close."""
    col = "adj_close" if adjusted else "close"
    row = conn.execute(
        f"""SELECT trade_date, {col} AS price FROM prices
            WHERE ticker = ? AND {col} IS NOT NULL
            ORDER BY trade_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is None:
        return None
    return (row["trade_date"], float(row["price"]))


def get_price(
    conn: sqlite3.Connection, ticker: str, trade_date: str, *,
    adjusted: bool = True,
) -> Optional[float]:
    """Belirli bir tarihteki close. trade_date: 'yyyy-mm-dd'."""
    col = "adj_close" if adjusted else "close"
    row = conn.execute(
        f"SELECT {col} AS price FROM prices WHERE ticker = ? AND trade_date = ?",
        (ticker.upper(), trade_date),
    ).fetchone()
    if row is None or row["price"] is None:
        return None
    return float(row["price"])


def get_price_series(
    conn: sqlite3.Connection, ticker: str, *,
    from_date: Optional[str] = None, to_date: Optional[str] = None,
    adjusted: bool = True,
) -> dict[str, float]:
    """Tarih → close. from_date / to_date inclusive."""
    col = "adj_close" if adjusted else "close"
    sql = f"SELECT trade_date, {col} AS price FROM prices WHERE ticker = ? AND {col} IS NOT NULL"
    params: list = [ticker.upper()]
    if from_date:
        sql += " AND trade_date >= ?"
        params.append(from_date)
    if to_date:
        sql += " AND trade_date <= ?"
        params.append(to_date)
    sql += " ORDER BY trade_date"
    rows = conn.execute(sql, params).fetchall()
    return {r["trade_date"]: float(r["price"]) for r in rows}


# ─────────────────────────── sector (Damodaran) ────────────────────────────

def get_damodaran_industry(conn: sqlite3.Connection, ticker: str) -> Optional[str]:
    """Ticker için Damodaran industry adı. Mapping yoksa None."""
    row = conn.execute(
        """SELECT damodaran_industry FROM damodaran_company_mapping
           WHERE ticker = ?
           ORDER BY as_of_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is not None and row["damodaran_industry"]:
        return row["damodaran_industry"]
    row = conn.execute(
        "SELECT damodaran_industry FROM companies WHERE ticker = ?",
        (ticker.upper(),),
    ).fetchone()
    return row["damodaran_industry"] if row else None


def get_sector_metric(
    conn: sqlite3.Connection, ticker: str,
    dataset_name: str, metric_name: str,
    *, as_of_date: Optional[str] = None,
) -> Optional[float]:
    """Ticker'ın sektörü için Damodaran metriği.

    dataset_name: "wacc", "pedata", "margin", "vebitda", ...
    metric_name:  "WACC", "Cost of Equity", "Gross Margin", ...
    """
    industry = get_damodaran_industry(conn, ticker)
    if industry is None:
        return None

    sql = """SELECT metric_value FROM damodaran_datasets
             WHERE dataset_name = ? AND industry_name = ? AND metric_name = ?"""
    params: list = [dataset_name, industry, metric_name]
    if as_of_date is not None:
        sql += " AND as_of_date = ?"
        params.append(as_of_date)
    sql += " ORDER BY as_of_date DESC LIMIT 1"
    row = conn.execute(sql, params).fetchone()
    if row is None or row["metric_value"] is None:
        return None
    return float(row["metric_value"])


def get_sector_wacc(
    conn: sqlite3.Connection, ticker: str, *,
    as_of_date: Optional[str] = None,
) -> Optional[float]:
    """Ticker sektörü için Damodaran WACC. Stage A filter: ROIC > WACC.

    Damodaran yıldan yıla kolon adını oynatır; olası varyantları dene.
    """
    industry = get_damodaran_industry(conn, ticker)
    if industry is None:
        return None
    for metric_variant in ("Cost of Capital", "WACC", "Cost of Capital (local $)"):
        v = get_sector_metric(
            conn, ticker, "wacc", metric_variant, as_of_date=as_of_date,
        )
        if v is not None:
            return v
    return None


__all__ = [
    "CompanyInfo", "SecEventRecord",
    "connect", "vi_db",
    "count_exec_departures_since",
    "get_active_tickers",
    "get_annual_fundamentals",
    "get_beneish_m_score",
    "get_cik",
    "get_company_info",
    "get_concept_series",
    "get_damodaran_industry",
    "get_data_freshness",
    "get_fundamental",
    "get_latest_price",
    "get_macro",
    "get_macro_latest",
    "get_macro_series",
    "get_metric",
    "get_metric_series",
    "get_piotroski_fscore",
    "get_price",
    "get_price_series",
    "get_roc_greenblatt",
    "get_roic_classical",
    "get_sec_events",
    "get_sector_metric",
    "get_sector_wacc",
    "has_auditor_change_since",
    "has_cfo_departure_since",
    "has_restatement_since",
]
