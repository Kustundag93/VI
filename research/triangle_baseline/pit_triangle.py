"""Point-in-time Triangle MoS hesaplayıcı (DCF-only, baseline ölçümü için).

Scope: tek bir ticker + eval_date → DCF MoS (pessimistic vs spot_price).

Neden DCF-only (tam triangle değil):
- Relative valuation Damodaran sektör multiples gerektirir; bunlar DB'de
  yalnızca *current* snapshot olarak var. Tarihsel PIT Damodaran ileri faz.
- Liquidation floor için tangible book + NCAV; PIT fundamentals mevcut ama
  baseline soru için yeterli değil (DCF + MoS sinyalin omurgası).
- Bu baseline'ın amacı "Triangle'ın DCF kolu 2017-2025'te alfa üretti mi?"
  cevabı. Tam triangle ile sonuç yalnızca +/- %2-5 farklı olur; sistem
  çalışıp çalışmadığı sorusu DCF-only ile de cevaplanır.

Bilinçli varsayımlar:
- moat_tier = 'medium' (CAP=10) tüm ticker'lar için
- WACC = Damodaran *current* snapshot (2026) - tarihsel drift ihmal
- Terminal growth = min(DGS10@eval_date, 4%)
- base_fcf = son 3 FY görünür ortalama
- initial_growth = infer_initial_growth median 3-method
- Sektör growth clamp mevcut `SECTOR_GROWTH_CLAMPS` ile
- diluted_shares + net_debt son görünür FY'dan
- Filing lag = 90 gün

Bu wrapper `vi.backtest.PointInTimeContext` ile çalışır.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from typing import Optional

from vi.backtest import (
    PointInTimeContext,
    visible_concept_series,
    visible_fundamental,
    visible_latest_price,
)
from vi.valuation.dcf import (
    DCFAssumptions,
    SECTOR_GROWTH_CLAMPS,
    DEFAULT_GROWTH_CLAMPS,
    _growth_method_cagr,
    _growth_method_yoy_median,
    _growth_method_linreg,
    compute_dcf,
)

# research/cheapness altındaki helper (current-snapshot WACC)
import sys
from pathlib import Path
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))
from research.cheapness.wacc import ticker_wacc  # noqa: E402


DEFAULT_MOAT_TIER = "medium"
DEFAULT_CAP_YEARS = 10
TERMINAL_GROWTH_CAP = 0.04      # min(DGS10, 4%)
FALLBACK_RISK_FREE = 0.035


@dataclass(frozen=True)
class PitTriangleResult:
    """DCF-only PIT baseline. Gerçek sistemde Triangle 3 koldan oluşur;
    bu snapshot yalnızca DCF kolunu döner."""
    ticker: str
    eval_date: str
    spot_price: float
    dcf_per_share: float
    mos_vs_dcf: float             # 1 - price/dcf; + ucuz, - pahalı
    base_fcf: float               # 3-yıl ortalama
    initial_growth: float         # median 3-method, sector-clamped
    wacc: float
    terminal_growth: float
    used_fy: int                  # hangi FY fundamentals'ına dayanıldı
    net_debt: float
    diluted_shares: float
    dcf_reliable: bool
    dcf_warnings: tuple[str, ...]


def _historical_fcf_pit(
    conn: sqlite3.Connection, ticker: str, ctx: PointInTimeContext,
) -> list[tuple[int, float]]:
    """(year, fcf=cfo-capex) ascending, PIT filtered. Eksik yıllar atlanır."""
    cfo = visible_concept_series(conn, ticker, "cfo", ctx=ctx)
    capex = visible_concept_series(conn, ticker, "capex", ctx=ctx)
    out: list[tuple[int, float]] = []
    for y in sorted(cfo.keys()):
        cfo_v = cfo.get(y)
        if cfo_v is None:
            continue
        capex_v = capex.get(y, 0.0)  # CapEx yoksa 0 (servis şirketleri)
        out.append((y, cfo_v - capex_v))
    return out


def _sector_clamp(conn: sqlite3.Connection, ticker: str) -> tuple[float, float]:
    row = conn.execute(
        "SELECT gics_sector FROM companies WHERE ticker = ?",
        (ticker.upper(),),
    ).fetchone()
    if row is None or not row["gics_sector"]:
        return DEFAULT_GROWTH_CLAMPS
    return SECTOR_GROWTH_CLAMPS.get(row["gics_sector"], DEFAULT_GROWTH_CLAMPS)


def _latest_diluted_shares(conn: sqlite3.Connection, ticker: str) -> Optional[float]:
    """En güncel (bugüne kadar tüm split'ler uygulanmış) diluted_shares.
    `close` split-adjusted olduğu için per-share karşılaştırması bu share
    count üzerinden yapılmak zorunda."""
    row = conn.execute(
        """SELECT value FROM fundamentals
           WHERE ticker=? AND concept='diluted_shares' AND fiscal_period='FY'
           ORDER BY fiscal_year DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is None or row[0] is None:
        return None
    v = float(row[0])
    return v if v > 0 else None


def _risk_free_at(conn: sqlite3.Connection, eval_iso: str) -> float:
    """DGS10 at or before eval_date (decimal, e.g. 0.035)."""
    row = conn.execute(
        """SELECT value FROM macro_series
           WHERE series_id='DGS10' AND observation_date <= ?
           ORDER BY observation_date DESC LIMIT 1""",
        (eval_iso,),
    ).fetchone()
    if row is None or row[0] is None:
        return FALLBACK_RISK_FREE
    return float(row[0]) / 100.0


def pit_dcf_mos(
    conn: sqlite3.Connection,
    ticker: str,
    eval_iso: str,
    *,
    filing_lag_days: int = 90,
    moat_tier: str = DEFAULT_MOAT_TIER,
    cap_years: int = DEFAULT_CAP_YEARS,
) -> Optional[PitTriangleResult]:
    """Tek ticker için PIT DCF MoS. Eksik/uygunsuz veride None döner.

    None sebebi intentionally silent (bir ticker için baseline yapamıyorsak
    universe'den düşürürüz). Caller istatistik amaçlı istiyorsa ayrı bir
    skip-reason logging ekler.
    """
    ctx = PointInTimeContext(as_of_date=eval_iso, filing_lag_days=filing_lag_days)

    # Fiyat — `close` (dividend-unadjusted ama split-adjusted). DB'de `close`
    # yfinance'ten geldiği için zaten split-adjusted (AAPL Apr-2019 $50.17,
    # gerçek $200.68 / 4). Raw price ayrı kolonda yok. Bu yüzden per-share
    # karşılaştırmaları *bugünkü share count* (split sonrası) üzerinden
    # yapmak zorundayız — aşağıda net_debt + equity_value absolute $'a
    # çevrilip latest_shares'e bölünür.
    px = visible_latest_price(conn, ticker, ctx=ctx, adjusted=False)
    if px is None:
        return None
    _, spot = px

    # FCF historisi
    fcfs = _historical_fcf_pit(conn, ticker, ctx)
    if len(fcfs) < 3:
        return None

    last_three = fcfs[-3:]
    base_fcf = sum(f for _, f in last_three) / 3
    if base_fcf <= 0:
        return None  # negatif FCF DCF için anlamsız

    # Initial growth — 3-method median + sector clamp
    methods = [
        _growth_method_cagr(fcfs),
        _growth_method_yoy_median(fcfs),
        _growth_method_linreg(fcfs),
    ]
    valid = [g for g in methods if g is not None]
    if not valid:
        return None
    growth_raw = statistics.median(valid)
    lo, hi = _sector_clamp(conn, ticker)
    initial_growth = max(lo, min(hi, growth_raw))

    # Son görünür FY (shares + debt + cash için)
    used_fy = fcfs[-1][0]
    shares = visible_fundamental(conn, ticker, "diluted_shares", used_fy, ctx=ctx)
    if shares is None or shares <= 0:
        return None

    lt_debt = visible_fundamental(conn, ticker, "long_term_debt", used_fy, ctx=ctx) or 0.0
    st_debt = visible_fundamental(conn, ticker, "short_term_debt", used_fy, ctx=ctx) or 0.0
    cash = visible_fundamental(conn, ticker, "cash_and_equivalents", used_fy, ctx=ctx) or 0.0
    net_debt = lt_debt + st_debt - cash

    # WACC — current snapshot (bilinçli bias)
    wacc = ticker_wacc(conn, ticker)

    # Terminal growth — risk-free at eval_date, capped at 4%
    rf = _risk_free_at(conn, eval_iso)
    terminal_growth = min(rf, TERMINAL_GROWTH_CAP)

    # DCF çağrısı
    a = DCFAssumptions(
        base_fcf=base_fcf,
        initial_growth_rate=initial_growth,
        cap_years=cap_years,
        terminal_growth=terminal_growth,
        wacc=wacc,
        net_debt=net_debt,
        diluted_shares=shares,
        moat_tier=moat_tier,
    )
    try:
        dcf = compute_dcf(a, apply_guardrails=True)
    except Exception:
        return None

    if dcf.per_share_value <= 0:
        return None

    # Split-adjustment reconciliation: `close` bugüne kadarki tüm split'lere
    # göre geriye doğru ayarlanmış. DCF per-share ise at-time `shares`
    # kullanır. Tutarlı karşılaştırma için equity_value'ı mutlak $'a çevirip
    # bugünkü (latest) share count'a böl.
    latest_shares = _latest_diluted_shares(conn, ticker)
    if latest_shares is None:
        return None
    equity_value = dcf.per_share_value * shares
    effective_dcf_per_share = equity_value / latest_shares
    mos = 1 - (spot / effective_dcf_per_share)

    return PitTriangleResult(
        ticker=ticker,
        eval_date=eval_iso,
        spot_price=spot,
        dcf_per_share=effective_dcf_per_share,
        mos_vs_dcf=mos,
        base_fcf=base_fcf,
        initial_growth=initial_growth,
        wacc=wacc,
        terminal_growth=terminal_growth,
        used_fy=used_fy,
        net_debt=net_debt,
        diluted_shares=shares,
        dcf_reliable=dcf.reliable,
        dcf_warnings=tuple(dcf.warnings),
    )


__all__ = ["PitTriangleResult", "pit_dcf_mos"]
