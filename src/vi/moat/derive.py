"""Moat tier derivation — Helmer-driven (philosophy doc Layer 2b).

Tier rules (spec):
  wide:   2+ strong powers → CAP 15 yıl
  medium: 1 strong veya 3+ moderate → CAP 8 yıl
  narrow: 1-2 moderate veya en az bir power >= 3 signal → CAP 4 yıl
  none:   hiçbir güç >= 3 → CAP 0 yıl

Porter bilgisel kalır — tier'ı doğrudan etkilemez. Zor sektör (Porter >= 18)
agent yorumunda "extra disiplin" sinyali olabilir.
"""
from __future__ import annotations

from vi.moat.schema import HelmerAssessment
from vi.valuation.dcf import MOAT_CAP_YEARS


def derive_moat_tier(helmer: HelmerAssessment) -> tuple[str, int]:
    """Helmer 7 Powers → (tier_label, cap_years)."""
    strong = len(helmer.strong_powers())
    moderate = len(helmer.moderate_powers())

    if strong >= 2:
        tier = "wide"
    elif strong == 1 or moderate >= 3:
        tier = "medium"
    elif moderate >= 1:
        tier = "narrow"
    else:
        # Hiçbir güç 3+ değil — herhangi bir benefit/barrier >= 3 varsa zayıf narrow
        has_any_signal = any(
            max(p.benefit, p.barrier) >= 3
            for p in helmer.powers().values()
        )
        tier = "narrow" if has_any_signal else "none"

    return tier, MOAT_CAP_YEARS[tier]
