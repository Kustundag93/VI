"""Thesis — Layer 3a: 3-bileşen + pre-mortem + invalidation (spec Philosophy).

Zorunlu: market_view, own_view, divergence_reason (3-bileşen),
pre-mortem >= 3 senaryo (status='complete'|'acted_on'), invalidation >= 1.

Kelly/constraints/checklist ayrı modüllerde; burası yalnızca şema + persistence.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Optional


STATUSES: tuple[str, ...] = (
    "draft", "complete", "passed", "acted_on", "closed",
)


@dataclass
class PremortemScenario:
    """Pre-mortem senaryo: 2 yılda -%40+ kayıp gerçeklendiğinde nedeni."""
    description: str
    probability: float           # 0-1
    expected_loss_pct: float     # 0-1 magnitude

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
        for attr in ("market_view", "own_view", "divergence_reason"):
            if not getattr(self, attr).strip():
                raise ValueError(f"{attr} boş olamaz (3-bileşen spec gereği)")
        if not self.invalidation_criteria:
            raise ValueError("invalidation_criteria en az 1 madde içermeli")
        cleaned = [c.strip() for c in self.invalidation_criteria if c and c.strip()]
        if len(cleaned) != len(self.invalidation_criteria):
            raise ValueError("invalidation_criteria boş string içeremez")
        if self.status in ("complete", "acted_on") and len(self.premortem_scenarios) < 3:
            raise ValueError(
                f"status={self.status!r} pre-mortem en az 3 senaryo gerektirir "
                f"(got {len(self.premortem_scenarios)})"
            )
        if self.status == "closed" and not self.closed_date:
            raise ValueError("status='closed' için closed_date gereklidir")
        if self.status == "passed" and not (self.notes.strip() or self.closed_reason):
            raise ValueError("status='passed' için notes veya closed_reason gereklidir")

    @property
    def premortem_total_probability(self) -> float:
        """Sum of premortem scenario probabilities — 'bear case' toplam olasılığı."""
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


_COLUMNS = (
    "ticker, created_date, market_view, own_view, divergence_reason, "
    "premortem_scenarios, invalidation_criteria, conviction_score, risk_score, "
    "moat_tier, management_tier, dcf_per_share, relative_per_share, "
    "pessimistic_floor, spot_at_creation, catalyst_ids, status, assessed_by, "
    "notes, closed_date, closed_reason"
)


def _thesis_values(t: Thesis) -> tuple:
    return (
        t.ticker, t.created_date, t.market_view, t.own_view, t.divergence_reason,
        json.dumps([s.to_dict() for s in t.premortem_scenarios]),
        json.dumps(t.invalidation_criteria),
        t.conviction_score, t.risk_score,
        t.moat_tier, t.management_tier,
        t.dcf_per_share, t.relative_per_share, t.pessimistic_floor,
        t.spot_at_creation, json.dumps(t.catalyst_ids),
        t.status, t.assessed_by, t.notes,
        t.closed_date, t.closed_reason,
    )


def save_thesis(conn: sqlite3.Connection, t: Thesis, *, commit: bool = True) -> int:
    """Yeni INSERT veya thesis_id varsa UPDATE. thesis_id döner."""
    values = _thesis_values(t)
    if t.thesis_id is None:
        placeholders = ",".join(["?"] * 21)
        cur = conn.execute(
            f"INSERT INTO theses ({_COLUMNS}) VALUES ({placeholders})", values,
        )
        t.thesis_id = cur.lastrowid
    else:
        set_clause = ", ".join(f"{c}=?" for c in _COLUMNS.replace(" ", "").split(","))
        conn.execute(
            f"UPDATE theses SET {set_clause} WHERE thesis_id=?",
            values + (t.thesis_id,),
        )
    if commit:
        conn.commit()
    return t.thesis_id  # type: ignore[return-value]


def _row_to_thesis(row) -> Thesis:
    return Thesis(
        thesis_id=row["thesis_id"],
        ticker=row["ticker"],
        created_date=row["created_date"],
        market_view=row["market_view"] or "",
        own_view=row["own_view"] or "",
        divergence_reason=row["divergence_reason"] or "",
        invalidation_criteria=json.loads(row["invalidation_criteria"] or "[]"),
        conviction_score=int(row["conviction_score"]),
        risk_score=int(row["risk_score"]),
        premortem_scenarios=[
            PremortemScenario.from_dict(d)
            for d in json.loads(row["premortem_scenarios"] or "[]")
        ],
        catalyst_ids=json.loads(row["catalyst_ids"] or "[]"),
        moat_tier=row["moat_tier"],
        management_tier=row["management_tier"],
        dcf_per_share=row["dcf_per_share"],
        relative_per_share=row["relative_per_share"],
        pessimistic_floor=row["pessimistic_floor"],
        spot_at_creation=row["spot_at_creation"],
        status=row["status"] or "draft",
        assessed_by=row["assessed_by"] or "",
        notes=row["notes"] or "",
        closed_date=row["closed_date"],
        closed_reason=row["closed_reason"],
    )


def get_thesis(conn: sqlite3.Connection, thesis_id: int) -> Optional[Thesis]:
    row = conn.execute(
        "SELECT * FROM theses WHERE thesis_id = ?", (thesis_id,),
    ).fetchone()
    return _row_to_thesis(row) if row else None


def get_theses_for_ticker(
    conn: sqlite3.Connection, ticker: str, *, status: Optional[str] = None,
) -> list[Thesis]:
    sql = "SELECT * FROM theses WHERE ticker = ?"
    params: list = [ticker.upper()]
    if status is not None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY created_date DESC, thesis_id DESC"
    return [_row_to_thesis(r) for r in conn.execute(sql, params).fetchall()]


def get_active_theses(
    conn: sqlite3.Connection, ticker: Optional[str] = None,
) -> list[Thesis]:
    """Pozisyon açılmış (acted_on) veya tamamlanmış-hazır (complete) thesis'ler."""
    sql = "SELECT * FROM theses WHERE status IN ('complete', 'acted_on')"
    params: list = []
    if ticker is not None:
        sql += " AND ticker = ?"
        params.append(ticker.upper())
    sql += " ORDER BY ticker, created_date DESC"
    return [_row_to_thesis(r) for r in conn.execute(sql, params).fetchall()]


def update_thesis_status(
    conn: sqlite3.Connection,
    thesis_id: int,
    new_status: str,
    *,
    closed_date: Optional[str] = None,
    closed_reason: Optional[str] = None,
    commit: bool = True,
) -> None:
    if new_status not in STATUSES:
        raise ValueError(f"new_status must be one of {STATUSES}")
    if new_status == "closed" and not closed_date:
        raise ValueError("status='closed' için closed_date gerekli")
    conn.execute(
        """UPDATE theses
           SET status = ?,
               closed_date = COALESCE(?, closed_date),
               closed_reason = COALESCE(?, closed_reason)
           WHERE thesis_id = ?""",
        (new_status, closed_date, closed_reason, thesis_id),
    )
    if commit:
        conn.commit()
