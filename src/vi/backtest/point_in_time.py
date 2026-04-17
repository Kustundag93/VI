"""Point-in-time data access — look-ahead bias engelleyicisi.

Backtest için temel: verilen tarih D'de agent "ne biliyordu?" sorusu.
Sonrasında gelen veri kullanılmamalı.

Kurallar:
  - Fiyatlar: `trade_date <= D` (temiz, gerçek zaman)
  - Fundamentals: filed_date varsa `filed_date <= D` (gerçek), yoksa
    `period_end_date + filing_lag_days <= D` (yaklaşım — eski kayıtlar için)
  - Metrics: `fiscal_year_end + lag <= D` (yaklaşım; metrics tablosunda filed yok)
  - SEC events: `filing_date <= D` (temiz)
  - Universe: universe_changes log'undan as-of member'lar

Default `filing_lag_days=90`: 10-K'lar genelde fiscal year-end'den 60-90 gün
sonra filelanır. 90 gün muhafazakar üst sınır.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional


DEFAULT_FILING_LAG_DAYS: int = 90


@dataclass(frozen=True)
class PointInTimeContext:
    as_of_date: str                          # ISO yyyy-mm-dd
    filing_lag_days: int = DEFAULT_FILING_LAG_DAYS

    def as_date(self) -> date:
        return date.fromisoformat(self.as_of_date)

    def lag_cutoff_iso(self) -> str:
        """period_end_date <= cutoff → fundamental 'visible' kabul."""
        return (self.as_date() - timedelta(days=self.filing_lag_days)).isoformat()

    def is_fiscal_year_visible(self, fiscal_year: int) -> bool:
        """FY YYYY verisinin as_of'ta görülebilir olup olmadığı.

        Takvim yılı şirketleri için: FY2023 → 2023-12-31 + 90 gün ≈ 2024-03-31.
        """
        fy_end = date(fiscal_year, 12, 31)
        visible_on = fy_end + timedelta(days=self.filing_lag_days)
        return visible_on <= self.as_date()


# --- Fundamentals point-in-time -------------------------------------------

# filed_date varsa gerçek tarih, yoksa period_end_date + lag fallback.
# COALESCE(filed_date, date(period_end_date, '+N days')) <= as_of
_PIT_VISIBILITY_CLAUSE: str = (
    "COALESCE(filed_date, date(period_end_date, ? || ' days')) <= ?"
)


def visible_fundamental(
    conn: sqlite3.Connection,
    ticker: str,
    concept: str,
    fiscal_year: int,
    *,
    ctx: PointInTimeContext,
    period: str = "FY",
) -> Optional[float]:
    """Fundamental değer IFF filed_date <= as_of (yoksa period_end+lag)."""
    row = conn.execute(
        f"""SELECT value FROM fundamentals
            WHERE ticker = ? AND concept = ?
              AND fiscal_year = ? AND fiscal_period = ?
              AND period_end_date IS NOT NULL
              AND {_PIT_VISIBILITY_CLAUSE}""",
        (
            ticker.upper(), concept, fiscal_year, period,
            f"+{ctx.filing_lag_days}", ctx.as_of_date,
        ),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def visible_concept_series(
    conn: sqlite3.Connection,
    ticker: str,
    concept: str,
    *,
    ctx: PointInTimeContext,
    period: str = "FY",
) -> dict[int, float]:
    """Yıllık seri filtered to point-in-time."""
    rows = conn.execute(
        f"""SELECT fiscal_year, value FROM fundamentals
            WHERE ticker = ? AND concept = ? AND fiscal_period = ?
              AND period_end_date IS NOT NULL
              AND {_PIT_VISIBILITY_CLAUSE}
            ORDER BY fiscal_year""",
        (
            ticker.upper(), concept, period,
            f"+{ctx.filing_lag_days}", ctx.as_of_date,
        ),
    ).fetchall()
    return {int(r["fiscal_year"]): float(r["value"]) for r in rows if r["value"] is not None}


# --- Prices point-in-time -------------------------------------------------

def visible_latest_price(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    ctx: PointInTimeContext,
    adjusted: bool = True,
) -> Optional[tuple[str, float]]:
    """En son (trade_date, close) where trade_date <= as_of."""
    col = "adj_close" if adjusted else "close"
    row = conn.execute(
        f"""SELECT trade_date, {col} AS price FROM prices
            WHERE ticker = ? AND {col} IS NOT NULL AND trade_date <= ?
            ORDER BY trade_date DESC LIMIT 1""",
        (ticker.upper(), ctx.as_of_date),
    ).fetchone()
    if row is None:
        return None
    return (row["trade_date"], float(row["price"]))


# --- Metrics point-in-time -----------------------------------------------

def visible_metric(
    conn: sqlite3.Connection,
    ticker: str,
    metric_name: str,
    fiscal_year: int,
    *,
    ctx: PointInTimeContext,
) -> Optional[float]:
    """Metric IFF fiscal_year data as_of'ta görülebilir (approx: FY-end + lag)."""
    if not ctx.is_fiscal_year_visible(fiscal_year):
        return None
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = ? AND fiscal_year = ?""",
        (ticker.upper(), metric_name, fiscal_year),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def visible_metric_series(
    conn: sqlite3.Connection,
    ticker: str,
    metric_name: str,
    *,
    ctx: PointInTimeContext,
) -> dict[int, float]:
    rows = conn.execute(
        """SELECT fiscal_year, value FROM company_metrics
           WHERE ticker = ? AND metric_name = ?
           ORDER BY fiscal_year""",
        (ticker.upper(), metric_name),
    ).fetchall()
    return {
        int(r["fiscal_year"]): float(r["value"])
        for r in rows
        if r["value"] is not None and ctx.is_fiscal_year_visible(int(r["fiscal_year"]))
    }


# --- SEC events point-in-time --------------------------------------------

def visible_sec_events_since(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    since_date: Optional[str] = None,
    ctx: PointInTimeContext,
    item_contains: Optional[str] = None,
    form: Optional[str] = None,
) -> list[dict]:
    """filing_date temiz; both alt ve üst sınır uygulanır (since_date ≤ x ≤ as_of)."""
    sql = "SELECT * FROM sec_events WHERE ticker = ? AND filing_date <= ?"
    params: list = [ticker.upper(), ctx.as_of_date]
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
    return [dict(r) for r in rows]


# --- Universe point-in-time ----------------------------------------------

def active_tickers_at(
    conn: sqlite3.Connection,
    *,
    ctx: PointInTimeContext,
    exclude_sectors: Optional[list[str]] = None,
) -> list[str]:
    """universe_changes log'undan as-of aktif ticker'lar.

    Her ticker için en son event (<= as_of) 'added' ise aktif, 'removed' ise değil.
    universe_changes log'u ne kadar eskiye giderse, backtest window'u o kadar
    geniş olur (survivorship bias az).
    """
    rows = conn.execute(
        """WITH latest AS (
            SELECT ticker, action,
                   ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY event_date DESC) AS rn
            FROM universe_changes
            WHERE event_date <= ?
        )
        SELECT ticker FROM latest WHERE rn = 1 AND action = 'added'
        ORDER BY ticker""",
        (ctx.as_of_date,),
    ).fetchall()
    active = [r["ticker"] for r in rows]

    if not exclude_sectors:
        return active

    # Sektör exclusion için companies tablosunu konsült
    # (companies tablosu point-in-time değil — current sektör mapping kullanılıyor,
    # Phase 2'de sektör değişimi tarihçesi de izlenebilir)
    if not active:
        return []
    placeholders = ",".join(["?"] * len(active))
    excl_placeholders = ",".join(["?"] * len(exclude_sectors))
    rows = conn.execute(
        f"""SELECT ticker FROM companies
            WHERE ticker IN ({placeholders})
              AND gics_sector NOT IN ({excl_placeholders})""",
        active + list(exclude_sectors),
    ).fetchall()
    return [r["ticker"] for r in rows]
