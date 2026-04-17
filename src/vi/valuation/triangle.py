"""Valuation triangle — DCF + Relative + Liquidation özet.

Philosophy doc Layer 2a: üç ayrı yöntem, en düşüğü pessimistic floor.

Bu modül katma değer olarak:
  - Üç hesabı tek bir özet nesne içinde toplar
  - `pessimistic_floor` = applicable method'ların min'i
    (NCAV negatifse onu dahil etmez — asset-light şirketler için yanıltıcı olur)
  - Spot fiyata karşı MoS hesapları
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from vi.valuation.dcf import DCFResult
from vi.valuation.liquidation import LiquidationResult
from vi.valuation.relative import RelativeValuationResult


@dataclass
class ValuationTriangle:
    ticker: str
    spot_price: Optional[float]

    # Bireysel method çıktıları — None ise o method hesaplanmamış/failed
    dcf_per_share: Optional[float]
    relative_preferred_per_share: Optional[float]
    relative_median_per_share: Optional[float]
    ncav_per_share: Optional[float]
    tangible_book_per_share: Optional[float]

    # Pessimistic floor: DCF, Relative preferred, tangible book'un min'i.
    # NCAV negatifse (çoğu modern şirket) dahil edilmez.
    pessimistic_floor: Optional[float]
    floor_source: Optional[str]           # hangi method üretti

    # MoS (margin of safety) = 1 - spot/fair_value (pozitif = fiyat altında)
    mos_vs_dcf: Optional[float]
    mos_vs_relative_preferred: Optional[float]
    mos_vs_median_relative: Optional[float]
    mos_vs_floor: Optional[float]


def _mos(spot: Optional[float], value: Optional[float]) -> Optional[float]:
    if spot is None or value is None or value <= 0:
        return None
    return 1 - (spot / value)


def build_valuation_triangle(
    ticker: str,
    *,
    spot_price: Optional[float] = None,
    dcf: Optional[DCFResult] = None,
    relative: Optional[RelativeValuationResult] = None,
    liquidation: Optional[LiquidationResult] = None,
) -> ValuationTriangle:
    """Üç ayrı value hesabını birleştirir; MoS + pessimistic floor üretir."""
    dcf_ps = dcf.per_share_value if dcf else None
    rel_pref = relative.preferred_per_share if relative else None
    rel_med = relative.median_per_share if relative else None
    ncav_ps = liquidation.ncav_per_share if liquidation else None
    tb_ps = liquidation.tangible_book_per_share if liquidation else None

    # Floor adayları — yalnızca pozitif olanlar ve applicable method'lar
    floor_candidates: list[tuple[float, str]] = []
    if dcf_ps is not None and dcf_ps > 0:
        floor_candidates.append((dcf_ps, "dcf"))
    if rel_pref is not None and rel_pref > 0:
        floor_candidates.append((rel_pref, "relative_preferred"))
    if tb_ps is not None and tb_ps > 0:
        floor_candidates.append((tb_ps, "tangible_book"))
    # NCAV negatif olduğunda dahil etme; sadece pozitifse (klasik Graham net-net)
    if ncav_ps is not None and ncav_ps > 0:
        floor_candidates.append((ncav_ps, "ncav"))

    pessimistic: Optional[float] = None
    floor_source: Optional[str] = None
    if floor_candidates:
        pessimistic, floor_source = min(floor_candidates, key=lambda t: t[0])

    return ValuationTriangle(
        ticker=ticker.upper(),
        spot_price=spot_price,
        dcf_per_share=dcf_ps,
        relative_preferred_per_share=rel_pref,
        relative_median_per_share=rel_med,
        ncav_per_share=ncav_ps,
        tangible_book_per_share=tb_ps,
        pessimistic_floor=pessimistic,
        floor_source=floor_source,
        mos_vs_dcf=_mos(spot_price, dcf_ps),
        mos_vs_relative_preferred=_mos(spot_price, rel_pref),
        mos_vs_median_relative=_mos(spot_price, rel_med),
        mos_vs_floor=_mos(spot_price, pessimistic),
    )
