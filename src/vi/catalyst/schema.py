"""Catalyst schema + validation (spec Philosophy Layer 2d).

Kabul edilen 7 catalyst türü:
  earnings_normalization    — döngüsel dip sonrası EPS normalize
  spinoff_restructuring     — spin-off, split, büyük yeniden yapılanma
  capital_allocation_change — yeni buyback, debt paydown, dividend init
  regulation_change         — mevzuat değişikliği pozitif pitch
  management_change         — yönetim değişimi + kanıtlı iyileşme göstergesi
  asset_monetization        — hidden asset unlock (real estate, IP, stake)
  secular_trend_shift       — fundamentale yansıyan sektörel dönüş

Status geçişleri:
  active (başlangıç) → realized | invalidated | extended
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

CATALYST_TYPES: tuple[str, ...] = (
    "earnings_normalization",
    "spinoff_restructuring",
    "capital_allocation_change",
    "regulation_change",
    "management_change",
    "asset_monetization",
    "secular_trend_shift",
)

STATUSES: tuple[str, ...] = (
    "active",
    "realized",
    "invalidated",
    "extended",
)

_MIN_TIMELINE_MONTHS: int = 1
_MAX_TIMELINE_MONTHS: int = 60   # spec 12-36 önerisi, esnek sınır


@dataclass
class Catalyst:
    ticker: str
    catalyst_type: str
    description: str
    expected_timeline_months: int
    value_realization_mechanism: str
    probability: float               # 0-1
    invalidation_conditions: str
    created_date: str                # ISO yyyy-mm-dd
    status: str = "active"
    assessed_by: str = "claude_code"
    resolved_date: Optional[str] = None
    outcome_notes: Optional[str] = None
    catalyst_id: Optional[int] = None  # DB autoincrement, save sonrası dolar

    def __post_init__(self) -> None:
        if not self.ticker:
            raise ValueError("ticker zorunlu")
        self.ticker = self.ticker.upper()
        if self.catalyst_type not in CATALYST_TYPES:
            raise ValueError(
                f"catalyst_type must be one of {CATALYST_TYPES}, got {self.catalyst_type!r}"
            )
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}, got {self.status!r}")
        if not (_MIN_TIMELINE_MONTHS <= self.expected_timeline_months <= _MAX_TIMELINE_MONTHS):
            raise ValueError(
                f"expected_timeline_months must be {_MIN_TIMELINE_MONTHS}-{_MAX_TIMELINE_MONTHS}, "
                f"got {self.expected_timeline_months}"
            )
        if not (0.0 <= self.probability <= 1.0):
            raise ValueError(f"probability must be 0-1, got {self.probability}")
        if not self.description.strip():
            raise ValueError("description boş olamaz")
        if not self.value_realization_mechanism.strip():
            raise ValueError("value_realization_mechanism boş olamaz")
        if not self.invalidation_conditions.strip():
            raise ValueError("invalidation_conditions boş olamaz")

        # Resolved status'te resolved_date gerekli
        if self.status in ("realized", "invalidated") and not self.resolved_date:
            raise ValueError(
                f"status={self.status!r} için resolved_date gereklidir"
            )
