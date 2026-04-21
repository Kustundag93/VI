"""Valuation triangle convergence — üç methodun ne kadar anlaştığı.

Philosophy: 3 bağımsız metod (DCF + Relative + Asset-based) aynı aralıkta
değere işaret ediyorsa conviction yüksek. Birbirinden kopuksa — örn. DCF $100,
Relative $300, Tangible $20 — tez zayıftır. Tek metoda yaslanmak sakat.

Bu modül mevcut `ValuationTriangle`'dan türetme bir ölçüm katmanıdır:
    - dispersion: max/min oranı (ne kadar geniş aralık?)
    - coefficient of variation: stdev / mean
    - convergence_score: 1.0 = mükemmel anlaşma, → 0 = dağılım
    - conviction_tier: "high" / "medium" / "low" / "insufficient"

Kullanım:
    from vi.valuation.triangle import build_valuation_triangle
    from vi.valuation.convergence import compute_convergence
    tri = build_valuation_triangle(...)
    conv = compute_convergence(tri)
    if conv.conviction_tier == "insufficient":
        # filter out — tek bir metodun sinyaline güvenmiyoruz
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Optional

from vi.valuation.triangle import ValuationTriangle


@dataclass(frozen=True)
class ConvergenceReport:
    """Üç metod arasındaki anlaşma metriği."""
    ticker: str

    # Hangi metodlar pozitif değer üretti?
    methods_used: tuple[str, ...]
    values: tuple[float, ...]            # sırasıyla methods_used'a paralel

    n_methods: int                        # pozitif değer üreten metod sayısı
    median_value: Optional[float]
    mean_value: Optional[float]

    # Dispersion ölçüleri
    max_over_min: Optional[float]         # > 1; 1.0 = mükemmel, 3.0 = geniş
    stdev: Optional[float]
    coefficient_of_variation: Optional[float]   # stdev/mean

    # Anlaşma skoru: 1 - CoV, clamp [0, 1]. Yüksek = daha fazla anlaşma.
    convergence_score: Optional[float]

    # Yorumlanmış tier — Kelly size ve thesis conviction için input
    conviction_tier: str                  # "high" | "medium" | "low" | "insufficient"

    # Spot ile karşılaştırma: spot floor'dan yüksek, median'dan altta mı?
    spot_price: Optional[float]
    spot_below_median: Optional[bool]     # spot < median fair value
    mos_vs_median: Optional[float]        # 1 - spot/median


def _safe_cov(values: list[float]) -> Optional[float]:
    """Coefficient of variation (stdev/mean). Tek eleman varsa None."""
    if len(values) < 2:
        return None
    mu = statistics.mean(values)
    if mu <= 0:
        return None
    sd = statistics.stdev(values)
    return sd / mu


def _classify(n_methods: int, cov: Optional[float], max_min: Optional[float]) -> str:
    """Conviction tier'ı CoV ve method sayısına göre belirle.

    Heuristikler (philosophy'den kaynaklı):
      - n<2: insufficient (tek kaynağa güven yok)
      - CoV <= 0.20 ve n>=3 ve max/min <= 1.6: high
      - CoV <= 0.35 ve n>=2 ve max/min <= 2.0: medium
      - Aksi: low
    """
    if n_methods < 2:
        return "insufficient"
    if cov is None or max_min is None:
        return "low"
    if n_methods >= 3 and cov <= 0.20 and max_min <= 1.6:
        return "high"
    if n_methods >= 2 and cov <= 0.35 and max_min <= 2.0:
        return "medium"
    return "low"


def compute_convergence(triangle: ValuationTriangle) -> ConvergenceReport:
    """ValuationTriangle'dan convergence raporu üretir.

    Metodlar: DCF, Relative preferred, Tangible book, (NCAV pozitifse dahil).
    Relative median'ı DCF ile çift saymamak için dahil etmiyoruz —
    preferred yeterince temsili.
    """
    pairs: list[tuple[str, float]] = []
    if triangle.dcf_per_share is not None and triangle.dcf_per_share > 0:
        pairs.append(("dcf", triangle.dcf_per_share))
    if (triangle.relative_preferred_per_share is not None
            and triangle.relative_preferred_per_share > 0):
        pairs.append(("relative_preferred", triangle.relative_preferred_per_share))
    if (triangle.tangible_book_per_share is not None
            and triangle.tangible_book_per_share > 0):
        pairs.append(("tangible_book", triangle.tangible_book_per_share))
    if triangle.ncav_per_share is not None and triangle.ncav_per_share > 0:
        pairs.append(("ncav", triangle.ncav_per_share))

    methods = tuple(p[0] for p in pairs)
    vals = [p[1] for p in pairs]

    median_v: Optional[float] = statistics.median(vals) if vals else None
    mean_v: Optional[float] = statistics.mean(vals) if vals else None

    max_min: Optional[float] = None
    if len(vals) >= 2 and min(vals) > 0:
        max_min = max(vals) / min(vals)

    sd: Optional[float] = statistics.stdev(vals) if len(vals) >= 2 else None
    cov = _safe_cov(vals)

    convergence_score: Optional[float] = None
    if cov is not None:
        convergence_score = max(0.0, min(1.0, 1.0 - cov))

    tier = _classify(len(vals), cov, max_min)

    spot_below: Optional[bool] = None
    mos_median: Optional[float] = None
    if triangle.spot_price is not None and median_v is not None and median_v > 0:
        spot_below = triangle.spot_price < median_v
        mos_median = 1.0 - (triangle.spot_price / median_v)

    return ConvergenceReport(
        ticker=triangle.ticker,
        methods_used=methods,
        values=tuple(vals),
        n_methods=len(vals),
        median_value=median_v,
        mean_value=mean_v,
        max_over_min=max_min,
        stdev=sd,
        coefficient_of_variation=cov,
        convergence_score=convergence_score,
        conviction_tier=tier,
        spot_price=triangle.spot_price,
        spot_below_median=spot_below,
        mos_vs_median=mos_median,
    )
