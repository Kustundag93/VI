"""Management tier derivation (spec: red flag 3+ pozisyon yok; 5+ universe out)."""
from __future__ import annotations

from vi.management.schema import (
    CapitalAllocationScore, EarningsQualityScore, RedFlagCluster,
)


# Tier eşikleri — toplam score normalize = (cap_alloc + earn_qual) / 65
# (max 25 + 40 = 65)
EXCELLENT_MIN: float = 0.80
GOOD_MIN: float = 0.65
ADEQUATE_MIN: float = 0.50


def derive_management_tier(
    cap_alloc: CapitalAllocationScore,
    earn_qual: EarningsQualityScore,
    red_flags: RedFlagCluster,
) -> str:
    """Red flag öncelikli, sonra normalize edilmiş quantitative skor.

    Spec kuralları:
      red_flags >= 5 → 'toxic' (universe'ten çıkarılır)
      red_flags >= 3 → 'concerning' (Layer 3'te pozisyon açılmaz)
      else → score tabanlı tier
    """
    if red_flags.severity == "toxic":
        return "toxic"
    if red_flags.severity == "concerning":
        return "concerning"

    score = (cap_alloc.total + earn_qual.total) / 65.0
    if score >= EXCELLENT_MIN and red_flags.count <= 1:
        return "excellent"
    if score >= GOOD_MIN:
        return "good"
    if score >= ADEQUATE_MIN:
        return "adequate"
    return "concerning"
