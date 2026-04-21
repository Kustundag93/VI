"""İstatistiksel dağılım/base rate çalışmaları — threshold kalibrasyonu için.

Modüller:
  base_rates: SEC event frequency dağılımları (S&P 500 seviyesinde)
  sector_roic: Sektör bazlı ROIC-WACC spread dağılımı (Damodaran WACC ile)
"""
from vi.stats.base_rates import (
    EventBaseRate, compute_5_02_base_rate, compute_5_02_base_rate_by_sector,
    compute_5_02_base_rate_by_size, compute_auditor_change_base_rate,
    compute_restatement_base_rate,
)
from vi.stats.sector_roic import (
    SectorRoicDistribution, compute_all_sector_roic_distributions,
    compute_sector_roic_distribution, suggest_spread_thresholds,
)

__all__ = [
    "EventBaseRate",
    "SectorRoicDistribution",
    "compute_5_02_base_rate",
    "compute_5_02_base_rate_by_sector",
    "compute_5_02_base_rate_by_size",
    "compute_all_sector_roic_distributions",
    "compute_auditor_change_base_rate",
    "compute_restatement_base_rate",
    "compute_sector_roic_distribution",
    "suggest_spread_thresholds",
]
