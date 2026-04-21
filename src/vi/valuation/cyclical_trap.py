"""Cyclical value trap detection — peak-of-cycle earnings tuzağı.

Philosophy: Döngüsel şirketler cycle tepesinde "ucuz" görünür çünkü son 12 ay
kârları, 10 yıllık ortalamanın çok üzerindedir. P/E düşük, marjlar şişkin.
Sonra cycle döner, earnings normale iner, hisse erir. Klasik value trap.

Buffett'ın "normalized earnings" yaklaşımı: trailing multi-year ortalama kullan.
Graham defensive test: son 10 yıl earnings ortalamasıyla P/E bak.

Bu modül PIT context altında trailing EBIT marjının:
  - Mevcut seviye vs trailing N yıl ortalaması
  - Mevcut seviye vs trailing N yıl peak
  - Peak-yakınlığı (current >= 85% of peak?)
  - Avg üstü sapma (current > 1.30 × avg?)
kriterlerine göre cyclical trap flag üretir.

Kullanım:
    from vi.valuation.cyclical_trap import detect_cyclical_trap
    rpt = detect_cyclical_trap(conn, "F", ctx=ctx)
    if rpt.is_peak_cycle_earnings:
        # Cyclical value trap riski — Relative multiple'ları normalize et
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Optional

from vi.backtest import PointInTimeContext, visible_concept_series


# Varsayılan eşikler — philosophy doc + Buffett normalization
DEFAULT_PEAK_FRACTION: float = 0.85       # current >= 85% of peak → "near peak"
DEFAULT_AVG_RATIO: float = 1.30           # current > 1.30 × avg → "above normal"
DEFAULT_MIN_YEARS: int = 5                # tarihsel seri için minimum FY sayısı
DEFAULT_NORMALIZE_YEARS: int = 10         # Graham/Buffett 10-year window


@dataclass(frozen=True)
class CyclicalTrapReport:
    """Peak-cycle earnings teşhisi.

    Alanlar None ise ilgili metrik hesaplanamadı (örn. yeterli veri yok).
    """
    ticker: str
    years_observed: int                   # kaç FY veri gördük

    current_ebit_margin: Optional[float]
    avg_ebit_margin: Optional[float]
    peak_ebit_margin: Optional[float]
    trough_ebit_margin: Optional[float]

    # Yorumlar
    margin_vs_avg_ratio: Optional[float]   # current/avg
    margin_vs_peak_ratio: Optional[float]  # current/peak (0-1, 1=peak)
    margin_volatility_cv: Optional[float]  # stdev(margins)/mean — cyclicality proxy

    # Normalized (defensive) earnings: latest_revenue × avg_margin
    latest_revenue: Optional[float]
    normalized_ebit: Optional[float]       # current revenue × avg margin
    reported_ebit: Optional[float]         # son FY EBIT
    normalization_haircut: Optional[float] # 1 - normalized/reported (pozitif = reported şişkin)

    # Flag'ler
    is_peak_cycle_earnings: bool
    is_cyclical_business: bool             # CoV > 0.35 eşiği
    reason: Optional[str]                  # kısa açıklama


def _safe_ratio(n: Optional[float], d: Optional[float]) -> Optional[float]:
    if n is None or d is None or d == 0:
        return None
    return n / d


def _ebit_margins(
    ebit_series: dict[int, float],
    revenue_series: dict[int, float],
) -> dict[int, float]:
    """Her FY için EBIT/revenue — ikisinin de olduğu yıllar."""
    out: dict[int, float] = {}
    for y, ebit in ebit_series.items():
        rev = revenue_series.get(y)
        if rev is None or rev <= 0:
            continue
        out[y] = ebit / rev
    return out


def detect_cyclical_trap(
    conn,
    ticker: str,
    *,
    ctx: PointInTimeContext,
    window_years: int = DEFAULT_NORMALIZE_YEARS,
    peak_fraction: float = DEFAULT_PEAK_FRACTION,
    avg_ratio: float = DEFAULT_AVG_RATIO,
    min_years: int = DEFAULT_MIN_YEARS,
) -> CyclicalTrapReport:
    """Trailing EBIT margin tarihçesinden cyclical trap teşhisi.

    Parametreler:
      window_years: bakılacak tarihsel pencere (default 10).
      peak_fraction: current margin peak'in >= %X'i ise "near peak".
      avg_ratio: current margin avg'ın >= %X'i ise "above normal".
      min_years: yeterli serisi olmayan şirketler için flag=False.
    """
    ebit_all = visible_concept_series(conn, ticker, "ebit", ctx=ctx)
    rev_all = visible_concept_series(conn, ticker, "revenue", ctx=ctx)

    margins_all = _ebit_margins(ebit_all, rev_all)
    years_sorted = sorted(margins_all.keys())
    recent_years = years_sorted[-window_years:] if years_sorted else []
    margins = [margins_all[y] for y in recent_years]

    if not margins:
        return CyclicalTrapReport(
            ticker=ticker.upper(),
            years_observed=0,
            current_ebit_margin=None,
            avg_ebit_margin=None,
            peak_ebit_margin=None,
            trough_ebit_margin=None,
            margin_vs_avg_ratio=None,
            margin_vs_peak_ratio=None,
            margin_volatility_cv=None,
            latest_revenue=None,
            normalized_ebit=None,
            reported_ebit=None,
            normalization_haircut=None,
            is_peak_cycle_earnings=False,
            is_cyclical_business=False,
            reason="no EBIT/revenue history",
        )

    current = margins[-1]
    avg = statistics.mean(margins)
    peak = max(margins)
    trough = min(margins)

    vs_avg = _safe_ratio(current, avg)
    vs_peak = _safe_ratio(current, peak)

    cov: Optional[float] = None
    if len(margins) >= 2:
        mu = statistics.mean(margins)
        if mu > 0:
            cov = statistics.stdev(margins) / mu

    latest_year = recent_years[-1]
    latest_rev = rev_all.get(latest_year)
    reported_ebit = ebit_all.get(latest_year)
    normalized_ebit: Optional[float] = None
    haircut: Optional[float] = None
    if latest_rev is not None and avg is not None:
        normalized_ebit = latest_rev * avg
        if reported_ebit is not None and reported_ebit != 0:
            haircut = 1.0 - (normalized_ebit / reported_ebit)

    is_cyclical = cov is not None and cov >= 0.35

    # Trap flag: yeterli veri + cyclical business + peak-yakını + above-normal
    is_peak: bool = False
    reason: Optional[str] = None
    if len(margins) < min_years:
        reason = f"insufficient history ({len(margins)}<{min_years})"
    elif not is_cyclical:
        reason = f"not cyclical (CoV={cov:.2f} < 0.35)" if cov is not None else "low variance"
    else:
        near_peak = (vs_peak is not None and vs_peak >= peak_fraction)
        above_avg = (vs_avg is not None and vs_avg >= avg_ratio)
        if near_peak and above_avg:
            is_peak = True
            reason = (
                f"peak-cycle: current={current:.1%}, avg={avg:.1%}, "
                f"peak={peak:.1%} (current={vs_peak:.0%} of peak, "
                f"{vs_avg:.2f}× avg)"
            )
        else:
            reason = (
                f"cyclical but not peak: current={current:.1%}, "
                f"avg={avg:.1%}, peak={peak:.1%}"
            )

    return CyclicalTrapReport(
        ticker=ticker.upper(),
        years_observed=len(margins),
        current_ebit_margin=current,
        avg_ebit_margin=avg,
        peak_ebit_margin=peak,
        trough_ebit_margin=trough,
        margin_vs_avg_ratio=vs_avg,
        margin_vs_peak_ratio=vs_peak,
        margin_volatility_cv=cov,
        latest_revenue=latest_rev,
        normalized_ebit=normalized_ebit,
        reported_ebit=reported_ebit,
        normalization_haircut=haircut,
        is_peak_cycle_earnings=is_peak,
        is_cyclical_business=is_cyclical,
        reason=reason,
    )
