"""Management Quality — Thorndike capital allocation + Earnings forensics
(spec Philosophy Layer 2c).

Moat modülüyle aynı agent-Python bölünmesi:
  Python: schema + validation + persistence + deterministik evidence helper'ları
  Agent:  qualitative skor + tier tayini + narrative

Kullanım:
    from vi.management import (
        CapitalAllocationScore, EarningsQualityScore, ManagementAssessment,
        RedFlagCluster, derive_management_tier, save_management_assessment,
        count_red_flags, get_cfo_ni_ratio_3y, get_dso_trend,
        get_inventory_days_trend, get_incremental_roic,
    )
"""
from vi.management.derive import derive_management_tier
from vi.management.evidence import (
    count_red_flags, get_cfo_ni_ratio_3y, get_dso_trend,
    get_incremental_roic, get_inventory_days_trend,
)
from vi.management.persistence import (
    get_latest_management_assessment, get_management_assessment,
    save_management_assessment,
)
from vi.management.schema import (
    CAP_ALLOC_FIELDS, EARN_QUAL_FIELDS, TIERS,
    CapitalAllocationScore, EarningsQualityScore,
    ManagementAssessment, RedFlagCluster,
)

__all__ = [
    "CAP_ALLOC_FIELDS",
    "CapitalAllocationScore",
    "EARN_QUAL_FIELDS",
    "EarningsQualityScore",
    "ManagementAssessment",
    "RedFlagCluster",
    "TIERS",
    "count_red_flags",
    "derive_management_tier",
    "get_cfo_ni_ratio_3y",
    "get_dso_trend",
    "get_incremental_roic",
    "get_inventory_days_trend",
    "get_latest_management_assessment",
    "get_management_assessment",
    "save_management_assessment",
]
