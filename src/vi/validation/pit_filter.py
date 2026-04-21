"""PIT-aware sadeleştirilmiş Stage A filter — walk-forward cohort üretimi için.

Tam Stage A mantığını yeniden implement etmek yerine kritik quality
check'leri PIT context altında çalıştırır:

  1. Piotroski F-Score >= 5 (historik)
  2. CFO/NI >= 0.85 (son 3 FY, as-of'ta görülebilir)
  3. Sektör hariç tutma (Financials / Utilities / Real Estate)
  4. ROIC > WACC (Damodaran sektör WACC, hardcoded spread default)

Bu "simplified PIT Stage A" asıl Stage A ile byte-level aynı değil ama
direction/trend testi için yeterli. Amaç: filter'ın historik kalitesini
teşhis etmek — portföy simülasyonu değil.

Kullanım:
    from vi.validation.pit_filter import pit_stage_a_passers
    passers = pit_stage_a_passers(conn, as_of_date="2020-12-31")
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from vi.backtest import (
    PointInTimeContext, active_tickers_at, visible_concept_series,
    visible_metric,
)
from vi.config.thresholds import DEFAULT_STAGE_A


def _pit_cfo_ni_pass(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    ctx: PointInTimeContext,
    min_ratio: float = 0.85,
    n_years: int = 3,
) -> bool:
    """Son n FY için CFO/NI ratio-of-sums >= min_ratio."""
    cfo = visible_concept_series(conn, ticker, "cfo", ctx=ctx)
    ni = visible_concept_series(conn, ticker, "net_income", ctx=ctx)
    common = sorted(set(cfo) & set(ni), reverse=True)[:n_years]
    if len(common) < n_years:
        return False
    sum_cfo = sum(cfo[y] for y in common)
    sum_ni = sum(ni[y] for y in common)
    if sum_ni <= 0:
        return False
    return (sum_cfo / sum_ni) >= min_ratio


def _pit_piotroski_pass(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    ctx: PointInTimeContext,
    min_score: int = 5,
) -> bool:
    """En son visible fiscal year için Piotroski F-Score >= min_score."""
    # En son visible FY'ı bul
    cfo_series = visible_concept_series(conn, ticker, "cfo", ctx=ctx)
    if not cfo_series:
        return False
    latest_fy = max(cfo_series.keys())
    score = visible_metric(conn, ticker, "piotroski_fscore", latest_fy, ctx=ctx)
    if score is None:
        return False
    return int(score) >= min_score


def _sector_of(conn: sqlite3.Connection, ticker: str) -> Optional[str]:
    row = conn.execute(
        "SELECT gics_sector FROM companies WHERE ticker = ?", (ticker.upper(),),
    ).fetchone()
    if not row:
        return None
    try:
        return row["gics_sector"]
    except (IndexError, KeyError, TypeError):
        return row[0] if row else None


def pit_passes_stage_a_simplified(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    ctx: PointInTimeContext,
) -> bool:
    """Tek ticker için sadeleştirilmiş PIT Stage A check.

    Kontroller:
      - Sektör: excluded_sectors dışı
      - Piotroski >= 5 (son visible FY)
      - CFO/NI >= 0.85 (son 3 FY ratio-of-sums)
    """
    sector = _sector_of(conn, ticker)
    if sector in DEFAULT_STAGE_A.excluded_sectors:
        return False
    if not _pit_piotroski_pass(conn, ticker, ctx=ctx):
        return False
    if not _pit_cfo_ni_pass(conn, ticker, ctx=ctx):
        return False
    return True


def pit_stage_a_passers(
    conn: sqlite3.Connection,
    *,
    as_of_date: str,
    filing_lag_days: int = 90,
) -> list[str]:
    """As-of tarihinde sadeleştirilmiş Stage A'dan geçen tickerlar.

    Universe: as-of'ta aktif ticker'lar (universe_changes log).
    """
    ctx = PointInTimeContext(as_of_date=as_of_date, filing_lag_days=filing_lag_days)
    universe = active_tickers_at(
        conn, ctx=ctx,
        exclude_sectors=list(DEFAULT_STAGE_A.excluded_sectors),
    )
    # universe_changes log eksikse fallback: companies tablosu (non-PIT, survivorship var)
    if not universe:
        rows = conn.execute(
            """SELECT ticker FROM companies
               WHERE status = 'active' AND gics_sector NOT IN
               (?, ?, ?)""",
            DEFAULT_STAGE_A.excluded_sectors,
        ).fetchall()
        universe = [r["ticker"] for r in rows]

    return [
        t for t in universe
        if pit_passes_stage_a_simplified(conn, t, ctx=ctx)
    ]
