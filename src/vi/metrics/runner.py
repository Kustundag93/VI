"""Fundamentals → company_metrics pipeline orchestrator."""
from __future__ import annotations

import logging
import sqlite3

from vi.metrics.beneish import compute_beneish_m_score
from vi.metrics.greenblatt import compute_classical_roic, compute_greenblatt_roc
from vi.metrics.persistence import upsert_company_metrics
from vi.metrics.piotroski import compute_piotroski
from vi.metrics.view import available_fiscal_years, get_annual_fundamentals
from vi.splits import adjust_shares_value

log = logging.getLogger(__name__)


# Compounder signal encoding → numeric (company_metrics.value REAL sütunu için).
# Stage B kalite bonusu ve weekly report etiketi bu koda göre okunur.
COMPOUNDER_SIGNAL_CODES: dict[str, float] = {
    "capital_returning_compounder": 2.0,
    "reinvestment_compounder":      1.5,   # Ders 7/7.3: MSFT/AMZN tipi
    "capital_light_compounder":     1.0,
    "normal":                       0.0,
    "shrinking_unprofitable":      -1.0,
}


def _persist_incremental_roic_signal(
    conn: sqlite3.Connection, ticker: str, latest_fy: int,
) -> int:
    """Ticker bazlı incremental ROIC sinyali company_metrics'e yazar.

    - incremental_roic_signal: encoded [-1, 0, 1, 2] — categorical sinyal
    - incremental_roic_value: float — sadece signal=normal iken numeric IROIC
    Returns: yazılan satır sayısı (0, 1 veya 2).
    """
    from vi.management import get_incremental_roic

    ir = get_incremental_roic(conn, ticker, n_years=5)
    signal = ir.get("signal", "unknown")
    code = COMPOUNDER_SIGNAL_CODES.get(signal)
    if code is None:
        return 0  # insufficient_years veya unknown → skip

    written = 0
    conn.execute(
        """INSERT OR REPLACE INTO company_metrics
           (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, 'incremental_roic_signal', ?, CURRENT_TIMESTAMP)""",
        (ticker, latest_fy, code),
    )
    written += 1
    ir_val = ir.get("incremental_roic")
    if ir_val is not None:
        conn.execute(
            """INSERT OR REPLACE INTO company_metrics
               (ticker, fiscal_year, metric_name, value, computed_at)
               VALUES (?, ?, 'incremental_roic_value', ?, CURRENT_TIMESTAMP)""",
            (ticker, latest_fy, ir_val),
        )
        written += 1
    return written


def _persist_auto_moat_tier(
    conn: sqlite3.Connection, ticker: str, latest_fy: int,
) -> int:
    """Otomatik moat tier skorunu company_metrics'e yazar.

    Metrik adı: 'auto_moat_tier_score' (0-7 numeric).
    Tier string'i `vi.moat.get_moat_tier` üzerinden skordan türetilir.
    ÖNEMLI: incremental_roic_signal SONRASI çağrılmalı — auto-tier onu
    4 sinyalden biri olarak kullanır.
    """
    from vi.moat import derive_auto_moat_tier

    result = derive_auto_moat_tier(conn, ticker)
    if result is None:
        return 0  # insufficient signals
    _tier, score = result

    conn.execute(
        """INSERT OR REPLACE INTO company_metrics
           (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, 'auto_moat_tier_score', ?, CURRENT_TIMESTAMP)""",
        (ticker, latest_fy, float(score)),
    )
    return 1


def _with_split_adjusted_shares(
    conn: sqlite3.Connection,
    ticker: str,
    year: int,
    data: dict,
) -> dict:
    """data["diluted_shares"] değerini split-adjusted hâle getir (YoY karşılaştırma için).

    Piotroski eq_offer (shares_t <= shares_{t-1}) ham seriyle yanlış hesaplanır:
    10:1 split olduğu yıl "büyük dilution" gibi görünür. Her iki dict de
    "bugünkü birim"e normalize edilirse karşılaştırma doğru olur.
    """
    if not data or "diluted_shares" not in data:
        return data
    raw = data["diluted_shares"]
    adjusted = adjust_shares_value(conn, ticker, year, raw)
    if adjusted == raw:
        return data
    return {**data, "diluted_shares": adjusted}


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

        # Piotroski eq_offer için diluted_shares'ı split-adjusted versiyona çevir
        data_t = _with_split_adjusted_shares(conn, ticker, year, data_t)
        data_tm1 = _with_split_adjusted_shares(conn, ticker, years[i - 1], data_tm1)
        # t-2 Piotroski'de share count kullanmaz ama tutarlılık için adjust edelim
        data_tm2 = _with_split_adjusted_shares(conn, ticker, years[i - 2], data_tm2)

        piotroski = compute_piotroski(data_t, data_tm1, data_tm2, year)
        beneish = compute_beneish_m_score(data_t, data_tm1, year)
        greenblatt = compute_greenblatt_roc(data_t, year)
        roic = compute_classical_roic(data_t, data_tm1, data_tm2, year)

        total += upsert_company_metrics(
            conn, ticker,
            piotroski=piotroski, beneish=beneish,
            greenblatt=greenblatt, roic=roic,
        )

    # Ticker-level (yıl-bağımsız) compounder signal — tüm per-year ROIC'ler
    # yazıldıktan sonra hesaplanmalı çünkü `get_incremental_roic` roic_nopat
    # ve roic_avg_ic serilerini company_metrics'ten okur.
    latest_fy = years[-1]
    total += _persist_incremental_roic_signal(conn, ticker, latest_fy)

    # Auto moat tier — incremental_roic_signal'dan SONRA çalışmalı çünkü o
    # sinyali 4 boyuttan biri olarak kullanır.
    total += _persist_auto_moat_tier(conn, ticker, latest_fy)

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
