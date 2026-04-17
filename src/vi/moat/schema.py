"""Moat assessment schema + validation.

Porter 5 Forces (sektör analizi): her biri 1-5, HIGHER = more threat.
  Toplam:
    >= 18 → hard industry (zor)
    12-17 → moderate
    <= 11 → easy

Helmer 7 Powers (şirket moat — Hamilton Helmer "7 Powers"):
  Her güç için:
    benefit: 1-5 (bu gücün şirkete sağladığı değer)
    barrier: 1-5 (rakiplerin bu gücü replicate etmesinin zorluğu)
  Strong power: benefit >= 4 AND barrier >= 4
  Moderate power: benefit >= 3 AND barrier >= 3

Tier derivation (vi.moat.derive):
  wide: 2+ strong (CAP 15)
  medium: 1 strong veya 3+ moderate (CAP 8)
  narrow: 1-2 moderate veya herhangi bir power >= 3 (CAP 4)
  none: hiçbir meaningful power (CAP 0)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

# Canonical names — JSON serialization key'leri
PORTER_FORCES: tuple[str, ...] = (
    "new_entrants", "supplier_power", "buyer_power", "substitute_threat", "rivalry",
)

HELMER_POWERS: tuple[str, ...] = (
    "scale_economies", "network_economies", "counter_positioning",
    "switching_costs", "branding", "cornered_resource", "process_power",
)

TIERS: tuple[str, ...] = ("wide", "medium", "narrow", "none")


def _validate_1_to_5(name: str, value: int) -> None:
    if not isinstance(value, int) or not (1 <= value <= 5):
        raise ValueError(f"{name} must be int 1-5, got {value!r}")


@dataclass
class PowerScore:
    """Helmer power için benefit + barrier çifti."""
    benefit: int
    barrier: int
    notes: str = ""

    def __post_init__(self) -> None:
        _validate_1_to_5("benefit", self.benefit)
        _validate_1_to_5("barrier", self.barrier)

    @property
    def is_strong(self) -> bool:
        return self.benefit >= 4 and self.barrier >= 4

    @property
    def is_moderate(self) -> bool:
        return self.benefit >= 3 and self.barrier >= 3


@dataclass
class PorterAssessment:
    new_entrants: int
    supplier_power: int
    buyer_power: int
    substitute_threat: int
    rivalry: int
    notes: str = ""

    def __post_init__(self) -> None:
        for name in PORTER_FORCES:
            _validate_1_to_5(name, getattr(self, name))

    @property
    def total(self) -> int:
        return sum(getattr(self, f) for f in PORTER_FORCES)

    @property
    def industry_difficulty(self) -> str:
        t = self.total
        if t >= 18:
            return "hard"
        if t >= 12:
            return "moderate"
        return "easy"

    def to_dict(self) -> dict[str, int | str]:
        d: dict[str, int | str] = {name: getattr(self, name) for name in PORTER_FORCES}
        if self.notes:
            d["notes"] = self.notes
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "PorterAssessment":
        return cls(
            new_entrants=int(d["new_entrants"]),
            supplier_power=int(d["supplier_power"]),
            buyer_power=int(d["buyer_power"]),
            substitute_threat=int(d["substitute_threat"]),
            rivalry=int(d["rivalry"]),
            notes=str(d.get("notes", "")),
        )


@dataclass
class HelmerAssessment:
    scale_economies: PowerScore
    network_economies: PowerScore
    counter_positioning: PowerScore
    switching_costs: PowerScore
    branding: PowerScore
    cornered_resource: PowerScore
    process_power: PowerScore

    def powers(self) -> dict[str, PowerScore]:
        return {name: getattr(self, name) for name in HELMER_POWERS}

    def strong_powers(self) -> list[str]:
        return [name for name, p in self.powers().items() if p.is_strong]

    def moderate_powers(self) -> list[str]:
        # Strong olanlar da moderate sayılır (benefit>=4 and barrier>=4 ⇒ >=3)
        return [name for name, p in self.powers().items() if p.is_moderate]

    def to_dict(self) -> dict[str, dict]:
        return {
            name: {
                "benefit": p.benefit,
                "barrier": p.barrier,
                "notes": p.notes,
            }
            for name, p in self.powers().items()
        }

    @classmethod
    def from_dict(cls, d: dict) -> "HelmerAssessment":
        kwargs = {}
        for name in HELMER_POWERS:
            raw = d.get(name, {})
            kwargs[name] = PowerScore(
                benefit=int(raw.get("benefit", 1)),
                barrier=int(raw.get("barrier", 1)),
                notes=str(raw.get("notes", "")),
            )
        return cls(**kwargs)


@dataclass
class MoatAssessment:
    ticker: str
    assessment_date: str         # ISO yyyy-mm-dd
    porter: PorterAssessment
    helmer: HelmerAssessment
    tier: str                    # wide | medium | narrow | none
    cap_years: int               # DCF fade için
    evidence: str = ""
    assessed_by: str = "claude_code"
    confidence: float = 0.5      # 0-1 subjective

    def __post_init__(self) -> None:
        if self.tier not in TIERS:
            raise ValueError(f"tier must be one of {TIERS}, got {self.tier!r}")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be 0-1, got {self.confidence}")
