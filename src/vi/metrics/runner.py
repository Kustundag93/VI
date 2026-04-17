"""Fundamentals → company_metrics pipeline orchestrator."""
from __future__ import annotations

import logging
import sqlite3

from vi.metrics.beneish import compute_beneish_m_score
from vi.metrics.greenblatt import compute_classical_roic, compute_greenblatt_roc
from vi.metrics.persistence import upsert_company_metrics
from vi.metrics.piotroski import compute_piotroski
from vi.metrics.view import available_fiscal_years, get_annual_fundamentals

log = logging.getLogger(__name__)


def process_ticker(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    from_year: int = 0,
) -> int:
    """Tek ticker için mevcut fiscal yıllar üzerinde metric hesaplar.

    İlk 2 yıl Piotroski/ROIC için t-2 eksik olduğundan atlanır.
    Yazılan toplam satır sayısını döner (her metric → bir veya daha fazla satır).
    """
    years = [y for y in available_fiscal_years(conn, ticker) if y >= from_year]
    if len(years) < 3:
        log.info("%s: %d yıl veri var, Piotroski için yetersiz", ticker, len(years))
        return 0

    total = 0
    for i, year in enumerate(years):
        if i < 2:
            continue
        data_t = get_annual_fundamentals(conn, ticker, year) or {}
        data_tm1 = get_annual_fundamentals(conn, ticker, years[i - 1]) or {}
        data_tm2 = get_annual_fundamentals(conn, ticker, years[i - 2]) or {}

        piotroski = compute_piotroski(data_t, data_tm1, data_tm2, year)
        beneish = compute_beneish_m_score(data_t, data_tm1, year)
        greenblatt = compute_greenblatt_roc(data_t, year)
        roic = compute_classical_roic(data_t, data_tm1, data_tm2, year)

        total += upsert_company_metrics(
            conn, ticker,
            piotroski=piotroski, beneish=beneish,
            greenblatt=greenblatt, roic=roic,
        )
    conn.commit()
    return total


def process_all(conn: sqlite3.Connection, *, from_year: int = 0) -> dict[str, int]:
    rows = conn.execute("SELECT DISTINCT ticker FROM fundamentals ORDER BY ticker").fetchall()
    out: dict[str, int] = {}
    for r in rows:
        try:
            out[r["ticker"]] = process_ticker(conn, r["ticker"], from_year=from_year)
        except Exception:
            log.exception("%s metrics başarısız", r["ticker"])
            out[r["ticker"]] = -1
    return out
