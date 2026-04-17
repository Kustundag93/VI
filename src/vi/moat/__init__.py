"""Moat assessment — Porter 5 + Helmer 7 Powers (spec Philosophy Layer 2b).

Bu modül agent-Python bölünmesini yansıtır:
  - Python: schema + validasyon + persistence + deterministik evidence helper'ları
  - Agent (Claude): qualitative değerlendirme + tier tayini + evidence narrative

Flow:
    from vi.moat import (
        PorterAssessment, HelmerAssessment, PowerScore, MoatAssessment,
        derive_moat_tier, save_moat_assessment, get_moat_assessment,
        get_roic_durability, get_gross_margin_stability, get_share_count_change,
    )
"""
from vi.moat.derive import derive_moat_tier
from vi.moat.evidence import (
    get_gross_margin_stability, get_roic_durability, get_share_count_change,
)
from vi.moat.persistence import (
    get_latest_moat_assessment, get_moat_assessment, save_moat_assessment,
)
from vi.moat.schema import (
    HELMER_POWERS, PORTER_FORCES, TIERS,
    HelmerAssessment, MoatAssessment, PorterAssessment, PowerScore,
)

__all__ = [
    "HELMER_POWERS",
    "HelmerAssessment",
    "MoatAssessment",
    "PORTER_FORCES",
    "PorterAssessment",
    "PowerScore",
    "TIERS",
    "derive_moat_tier",
    "get_gross_margin_stability",
    "get_latest_moat_assessment",
    "get_moat_assessment",
    "get_roic_durability",
    "get_share_count_change",
    "save_moat_assessment",
]
