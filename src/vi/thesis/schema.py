"""Thesis dataclasses + validation.

Spec Layer 3 kuralları:
  - 3-bileşen (market/own/divergence) üçü de dolu olmalı
  - Status 'complete' veya 'acted_on' → pre-mortem >= 3 senaryo zorunlu
  - Invalidation criteria >= 1 bullet zorunlu
  - Conviction/risk 1-5
  - Spec Kelly matrix: conviction <= 2 → pozisyon açılmaz (gate Kelly modülünde)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


STATUSES: tuple[str, ...] = (
    "draft",       # Henüz tamamlanmamış, üstünde çalışılıyor
    "complete",    # Tüm bileşenler dolu, pozisyon sizing için hazır
    "passed",      # İncelendi, pozisyon açılmayacak (pas kararı)
    "acted_on",    # Thesis'e dayanarak pozisyon açıldı
    "closed",      # Pozisyon kapandı (exit veya invalidation)
)


@dataclass
class PremortemScenario:
    """Pre-mortem senaryo: 2 yılda -%40+ kayıp gerçeklendiğinde nedeni."""
    description: str
    probability: float           # 0-1
    expected_loss_pct: float     # 0-1 magnitude (0.4 = %40 kayıp)

    def __post_init__(self) -> None:
        if not self.description.strip():
            raise ValueError("PremortemScenario.description boş olamaz")
        if not (0.0 <= self.probability <= 1.0):
            raise ValueError(f"probability 0-1, got {self.probability}")
        if not (0.0 <= self.expected_loss_pct <= 1.0):
            raise ValueError(f"expected_loss_pct 0-1 magnitude, got {self.expected_loss_pct}")

    def to_dict(self) -> dict:
        return {
            "description": self.description,
            "probability": self.probability,
            "expected_loss_pct": self.expected_loss_pct,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PremortemScenario":
        return cls(
            description=str(d["description"]),
            probability=float(d["probability"]),
            expected_loss_pct=float(d["expected_loss_pct"]),
        )


@dataclass
class Thesis:
    ticker: str
    created_date: str
    market_view: str
    own_view: str
    divergence_reason: str
    invalidation_criteria: list[str]
    conviction_score: int
    risk_score: int
    premortem_scenarios: list[PremortemScenario] = field(default_factory=list)
    catalyst_ids: list[int] = field(default_factory=list)
    moat_tier: Optional[str] = None
    management_tier: Optional[str] = None
    dcf_per_share: Optional[float] = None
    relative_per_share: Optional[float] = None
    pessimistic_floor: Optional[float] = None
    spot_at_creation: Optional[float] = None
    status: str = "draft"
    assessed_by: str = "claude_code"
    notes: str = ""
    closed_date: Optional[str] = None
    closed_reason: Optional[str] = None
    thesis_id: Optional[int] = None

    def __post_init__(self) -> None:
        if not self.ticker:
            raise ValueError("ticker zorunlu")
        self.ticker = self.ticker.upper()

        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}, got {self.status!r}")

        if self.conviction_score not in range(1, 6):
            raise ValueError(f"conviction_score 1-5, got {self.conviction_score}")
        if self.risk_score not in range(1, 6):
            raise ValueError(f"risk_score 1-5, got {self.risk_score}")

        # 3-bileşen zorunlu
        for attr in ("market_view", "own_view", "divergence_reason"):
            if not getattr(self, attr).strip():
                raise ValueError(f"{attr} boş olamaz (3-bileşen spec gereği)")

        # En az 1 invalidation criterion
        if not self.invalidation_criteria:
            raise ValueError("invalidation_criteria en az 1 madde içermeli")
        # Criterion'lar non-empty string olmalı
        cleaned = [c.strip() for c in self.invalidation_criteria if c and c.strip()]
        if len(cleaned) != len(self.invalidation_criteria):
            raise ValueError("invalidation_criteria boş string içeremez")

        # Status 'complete' veya 'acted_on' → pre-mortem >= 3 zorunlu
        if self.status in ("complete", "acted_on"):
            if len(self.premortem_scenarios) < 3:
                raise ValueError(
                    f"status={self.status!r} pre-mortem en az 3 senaryo gerektirir "
                    f"(got {len(self.premortem_scenarios)})"
                )

        # closed status → closed_date zorunlu
        if self.status == "closed" and not self.closed_date:
            raise ValueError("status='closed' için closed_date gereklidir")

        if self.status == "passed" and not (self.notes.strip() or self.closed_reason):
            # pas kararının neden'i bir yerde olmalı (notes veya closed_reason)
            raise ValueError("status='passed' için notes veya closed_reason gereklidir")

    # ---- Computed helpers ----

    @property
    def premortem_total_probability(self) -> float:
        """Sum of premortem scenario probabilities — agent'a 'bear case' toplam olasılığı."""
        return sum(s.probability for s in self.premortem_scenarios)

    @property
    def meets_actionability_threshold(self) -> bool:
        """Spec: conviction >= 3 + complete status + 3+ premortem + 1+ invalidation."""
        return (
            self.status == "complete"
            and self.conviction_score >= 3
            and len(self.premortem_scenarios) >= 3
            and len(self.invalidation_criteria) >= 1
        )
