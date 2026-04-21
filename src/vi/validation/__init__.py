"""Walk-forward validation — historical cohort performance analysis.

Mevcut `vi.backtest` portföy simülasyonu yapar; bu modül filter **kalite**
analizini yapar: "Belirli bir yıl Y'de filter'dan geçenler 1/2/3 yıl sonra
benchmark'ı yendi mi?"

Modüller:
  walk_forward: Forward return hesabı, cohort builder, özet istatistikler
"""
from vi.validation.pit_filter import (
    pit_passes_stage_a_simplified, pit_stage_a_passers,
)
from vi.validation.walk_forward import (
    CohortReturn, CohortSummary, build_cohort_returns,
    compute_forward_return, summarize_cohort,
)

__all__ = [
    "CohortReturn",
    "CohortSummary",
    "build_cohort_returns",
    "compute_forward_return",
    "pit_passes_stage_a_simplified",
    "pit_stage_a_passers",
    "summarize_cohort",
]
