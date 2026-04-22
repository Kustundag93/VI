"""Derived helper'lar — Faz 2 hipotez testleri için gerekli türetilmiş metrikler.

Bu modül mevcut `fundamentals` tablosundan OKUMA yapar, yeni ham veri çekmez.
Her helper tek bir (ticker, fiscal_year, fiscal_period='FY') noktasında
deterministic değer döner veya None döner. None = veri eksik; caller karar verir.

Design notları:
- `src/vi/` dokunulmaz — bu helper'lar sadece research/ altında yaşar.
- FY (annual) perspektifi default; quarterly istersek ayrı helper açarız.
- Tüm helper'lar pure function: conn verilmese bile aynı girdiyle aynı çıktı.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from typing import Optional


# --- temel veri çekici -----------------------------------------------------

def _fy_value(
    conn: sqlite3.Connection,
    ticker: str,
    concept: str,
    fiscal_year: int,
) -> Optional[float]:
    """(ticker, fy, FY) için logical concept değeri. Yoksa None."""
    row = conn.execute(
        """
        SELECT value FROM fundamentals
        WHERE ticker=? AND concept=? AND fiscal_year=? AND fiscal_period='FY'
        ORDER BY filed_date DESC LIMIT 1
        """,
        (ticker, concept, fiscal_year),
    ).fetchone()
    return float(row[0]) if row and row[0] is not None else None


# --- derived: gross profit (Novy-Marx GPA için) ----------------------------

def gross_profit_fy(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
) -> Optional[float]:
    """Novy-Marx tanımı: Gross Profit = Revenue − COGS.

    Not: Pandemic / mix şirketleri (REIT, bank) için COGS proxy'si
    OperatingExpenses olabilir — bu durumda "gross profit" kavramsal
    olarak hassas değildir. Çağırıcı sektörü süzsün.
    """
    rev = _fy_value(conn, ticker, "revenue", fiscal_year)
    cogs = _fy_value(conn, ticker, "cogs", fiscal_year)
    if rev is None or cogs is None:
        return None
    return rev - cogs


def gross_profitability_asset_yield_fy(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
) -> Optional[float]:
    """GPA = Gross Profit / Total Assets (Novy-Marx 2013, Table 1)."""
    gp = gross_profit_fy(conn, ticker, fiscal_year)
    ta = _fy_value(conn, ticker, "total_assets", fiscal_year)
    if gp is None or ta is None or ta <= 0:
        return None
    return gp / ta


# --- derived: total debt (debt-trend + leverage screens için) --------------

def total_debt_fy(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
) -> Optional[float]:
    """Long-term debt + short-term debt. STD yoksa 0 farz eder (resolver default).

    LT debt resolver'da missing=0 defaulted (debt-free compounder'lar için).
    Hem LT hem ST missing olursa 0 döner — bu şirket debt-free demektir.
    """
    lt = _fy_value(conn, ticker, "long_term_debt", fiscal_year)
    st = _fy_value(conn, ticker, "short_term_debt", fiscal_year)
    if lt is None and st is None:
        return None
    return (lt or 0.0) + (st or 0.0)


# --- derived: earnings volatility (QMJ safety komponenti için) -------------

@dataclass(frozen=True)
class VolSample:
    fiscal_year: int
    net_income: float
    revenue: float


def earnings_volatility_fy(
    conn: sqlite3.Connection,
    ticker: str,
    end_fiscal_year: int,
    lookback_years: int = 10,
    min_obs: int = 5,
) -> Optional[float]:
    """NI / Revenue oranının geriye doğru `lookback_years` yıl std sapması.

    - min_obs: en az kaç yıllık veri bulunmalı (yoksa None).
    - Negatif NI bile dahil — volatilite tam da o oynaklığı ölçer.
    - Düşük = istikrarlı earnings (QMJ safety +).
    """
    start = end_fiscal_year - lookback_years + 1
    rows = conn.execute(
        """
        SELECT f.fiscal_year,
               MAX(CASE WHEN concept='net_income' THEN value END) AS ni,
               MAX(CASE WHEN concept='revenue'    THEN value END) AS rev
        FROM fundamentals f
        WHERE ticker=? AND fiscal_period='FY'
          AND concept IN ('net_income','revenue')
          AND fiscal_year BETWEEN ? AND ?
        GROUP BY fiscal_year
        """,
        (ticker, start, end_fiscal_year),
    ).fetchall()
    ratios: list[float] = []
    for r in rows:
        ni, rev = r[1], r[2]
        if ni is None or rev is None or rev <= 0:
            continue
        ratios.append(ni / rev)
    if len(ratios) < min_obs:
        return None
    return statistics.pstdev(ratios)


# --- derived: diluted share trend (payout / dilution için) -----------------

def diluted_share_change_fy(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
    years: int = 5,
) -> Optional[float]:
    """Son `years` yılda diluted share count CAGR (pozitif = dilution, negatif = buyback).

    QMJ payout: düşük (veya negatif) = +quality.
    """
    y_now = _fy_value(conn, ticker, "diluted_shares", fiscal_year)
    y_past = _fy_value(conn, ticker, "diluted_shares", fiscal_year - years)
    if y_now is None or y_past is None or y_past <= 0:
        return None
    return (y_now / y_past) ** (1.0 / years) - 1.0


# --- price-derived helpers -------------------------------------------------

def price_on_or_before(
    conn: sqlite3.Connection,
    ticker: str,
    iso_date: str,
) -> Optional[float]:
    """`iso_date` gününde veya önceki en yakın işlem gününde adj_close."""
    row = conn.execute(
        """
        SELECT adj_close FROM prices
        WHERE ticker=? AND trade_date<=?
        ORDER BY trade_date DESC LIMIT 1
        """,
        (ticker, iso_date),
    ).fetchone()
    return float(row[0]) if row and row[0] is not None else None


__all__ = [
    "gross_profit_fy",
    "gross_profitability_asset_yield_fy",
    "total_debt_fy",
    "earnings_volatility_fy",
    "diluted_share_change_fy",
    "price_on_or_before",
]
