"""Management Quality schema + validation (spec Philosophy Layer 2c).

**Capital Allocation (Thorndike 5 boyut, 1-5 each):**
  - buyback_quality: opportunistic alım vs piyasa zirvesinde alım
  - ma_track_record: goodwill write-down'lar, post-acquisition ROIC
  - incremental_roic_vs_wacc: marjinal sermayede alınan getiri
  - dividend_policy: sermaye fazla olduğunda yatırımcıya dağıtım disiplini
  - share_count_discipline: SBC dahil net share count trendi

Toplam 5-25.

**Earnings Quality (8 boyut, 1-5 each):**
  - cfo_ni_ratio: CFO / Net Income 3-yıl
  - dso_trend: Days sales outstanding stabil/iyileşiyor mu
  - inventory_days_trend: Inventory days stabil/iyileşiyor mu
  - capitalization_discipline: R&D cap vs sektör medyan
  - q4_surprise_pattern: Q4'ün önceki 3 çeyreğe göre "uygunluğu"
  - beneish_m_score_check: M < -1.49 rahat, üstü kırmızı
  - policy_changes: revenue recognition vs. değişiklikleri
  - auditor_stability: auditor değişikliği frekansı

Toplam 8-40.

**Red flag clustering (spec: 3+ pozisyon yok; 5+ universe'ten çıkar):**
  Event-driven + quantitative flag listesi.

Tier derivation (derive.py):
  toxic:     red_flags >= 5
  concerning: red_flags 3-4 veya score <50%
  adequate:  score 50-65%
  good:      score 65-80%
  excellent: score >=80%, red_flags <= 1
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

CAP_ALLOC_FIELDS: tuple[str, ...] = (
    "buyback_quality", "ma_track_record", "incremental_roic_vs_wacc",
    "dividend_policy", "share_count_discipline",
)

EARN_QUAL_FIELDS: tuple[str, ...] = (
    "cfo_ni_ratio", "dso_trend", "inventory_days_trend",
    "capitalization_discipline", "q4_surprise_pattern",
    "beneish_m_score_check", "policy_changes", "auditor_stability",
)

TIERS: tuple[str, ...] = ("excellent", "good", "adequate", "concerning", "toxic")


def _validate_1_to_5(name: str, value: int) -> None:
    if not isinstance(value, int) or not (1 <= value <= 5):
        raise ValueError(f"{name} must be int 1-5, got {value!r}")


@dataclass
class CapitalAllocationScore:
    buyback_quality: int
    ma_track_record: int
    incremental_roic_vs_wacc: int
    dividend_policy: int
    share_count_discipline: int
    notes: str = ""

    def __post_init__(self) -> None:
        for f in CAP_ALLOC_FIELDS:
            _validate_1_to_5(f, getattr(self, f))

    @property
    def total(self) -> int:
        return sum(getattr(self, f) for f in CAP_ALLOC_FIELDS)

    def to_dict(self) -> dict:
        d: dict = {f: getattr(self, f) for f in CAP_ALLOC_FIELDS}
        if self.notes:
            d["notes"] = self.notes
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CapitalAllocationScore":
        return cls(
            buyback_quality=int(d["buyback_quality"]),
            ma_track_record=int(d["ma_track_record"]),
            incremental_roic_vs_wacc=int(d["incremental_roic_vs_wacc"]),
            dividend_policy=int(d["dividend_policy"]),
            share_count_discipline=int(d["share_count_discipline"]),
            notes=str(d.get("notes", "")),
        )


@dataclass
class EarningsQualityScore:
    cfo_ni_ratio: int
    dso_trend: int
    inventory_days_trend: int
    capitalization_discipline: int
    q4_surprise_pattern: int
    beneish_m_score_check: int
    policy_changes: int
    auditor_stability: int
    notes: str = ""

    def __post_init__(self) -> None:
        for f in EARN_QUAL_FIELDS:
            _validate_1_to_5(f, getattr(self, f))

    @property
    def total(self) -> int:
        return sum(getattr(self, f) for f in EARN_QUAL_FIELDS)

    def to_dict(self) -> dict:
        d: dict = {f: getattr(self, f) for f in EARN_QUAL_FIELDS}
        if self.notes:
            d["notes"] = self.notes
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "EarningsQualityScore":
        return cls(
            cfo_ni_ratio=int(d["cfo_ni_ratio"]),
            dso_trend=int(d["dso_trend"]),
            inventory_days_trend=int(d["inventory_days_trend"]),
            capitalization_discipline=int(d["capitalization_discipline"]),
            q4_surprise_pattern=int(d["q4_surprise_pattern"]),
            beneish_m_score_check=int(d["beneish_m_score_check"]),
            policy_changes=int(d["policy_changes"]),
            auditor_stability=int(d["auditor_stability"]),
            notes=str(d.get("notes", "")),
        )


@dataclass
class RedFlagCluster:
    flags: list[str]

    @property
    def count(self) -> int:
        return len(self.flags)

    @property
    def severity(self) -> str:
        if self.count >= 5:
            return "toxic"
        if self.count >= 3:
            return "concerning"
        return "clean"


@dataclass
class ManagementAssessment:
    ticker: str
    assessment_date: str
    capital_allocation: CapitalAllocationScore
    earnings_quality: EarningsQualityScore
    red_flags: RedFlagCluster
    tier: str
    evidence: str = ""
    assessed_by: str = "claude_code"
    confidence: float = 0.5

    def __post_init__(self) -> None:
        if self.tier not in TIERS:
            raise ValueError(f"tier must be one of {TIERS}, got {self.tier!r}")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be 0-1, got {self.confidence}")
