"""Average-down gate — spec Layer 4f.

4 şart hepsi PASS olmalı, aksi halde average-down YASAK:

  1. invalidation_clean      — thesis invalidation criteria tamamen temiz (agent)
  2. reason_understood       — düşüşün nedeni anlaşılmış VE geçici (agent)
  3. base_rate_supports      — benzer durumdaki şirketlerin toparlanma oranı destekliyor (agent)
  4. constraints_clean       — portfolio constraints ihlal edilmiyor (auto)

1-3 agent input; 4 deterministik (check_proposed_position).

Kullanım:
    from vi.monitoring import check_average_down_eligible

    result = check_average_down_eligible(
        conn, position_id=42, additional_dollar_amount=2000,
        proposed_sector="Information Technology",
        agent_checks={
            "invalidation_clean": (True, "3 criterion tarandı, hiçbiri tetiklenmedi"),
            "reason_understood": (True, "Temporary Q4 miss, management açıklaması net"),
            "base_rate_supports": (False, "Sektörde toparlanma oranı düşük, spec 'bar yüksek'"),
        },
    )
    # result.gate_open → False (base_rate destek yok)
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Optional

from vi.portfolio.constraints import (
    ConstraintCheckResult, check_proposed_position,
)
from vi.portfolio.persistence import get_position
from vi.portfolio.state import get_portfolio_state


AGENT_GATES: tuple[str, ...] = (
    "invalidation_clean",
    "reason_understood",
    "base_rate_supports",
)


@dataclass(frozen=True)
class AverageDownGate:
    name: str
    passed: Optional[bool]      # None → agent input missing
    automatic: bool
    detail: str


@dataclass
class AverageDownCheck:
    position_id: int
    ticker: str
    additional_dollar_amount: float
    gates: list[AverageDownGate] = field(default_factory=list)

    @property
    def gate_open(self) -> bool:
        """Tüm gate'ler explicitly PASS olmalı. None veya False → closed."""
        return all(g.passed is True for g in self.gates)

    @property
    def missing_agent_input(self) -> list[str]:
        return [g.name for g in self.gates if not g.automatic and g.passed is None]

    @property
    def failing(self) -> list[AverageDownGate]:
        return [g for g in self.gates if g.passed is False]


def check_average_down_eligible(
    conn: sqlite3.Connection,
    position_id: int,
    *,
    additional_dollar_amount: float,
    proposed_sector: Optional[str] = None,
    agent_checks: Optional[dict[str, tuple[bool, str]]] = None,
    current_prices: Optional[dict[str, float]] = None,
) -> AverageDownCheck:
    """Layer 4f — average-down yasak kapısı.

    agent_checks: {gate_name: (passed_bool, detail)} AGENT_GATES için.
                  Verilmeyenler 'pending' sayılır, gate kapalıdır.
    """
    if additional_dollar_amount <= 0:
        raise ValueError(f"additional_dollar_amount > 0 olmalı, got {additional_dollar_amount}")

    position = get_position(conn, position_id)
    if position is None:
        raise ValueError(f"position_id={position_id} bulunamadı")
    if not position.is_open:
        raise ValueError(f"position_id={position_id} kapalı — average-down anlamsız")

    agent_checks = agent_checks or {}
    gates: list[AverageDownGate] = []

    # 1-3: Agent-driven gates
    agent_descriptions = {
        "invalidation_clean":
            "Invalidation criteria tamamen temiz mi?",
        "reason_understood":
            "Düşüşün nedeni anlaşıldı ve geçici mi?",
        "base_rate_supports":
            "Base rate (benzer durumdaki şirketler) toparlanmayı destekliyor mu?",
    }
    for name in AGENT_GATES:
        if name in agent_checks:
            passed, detail = agent_checks[name]
            gates.append(AverageDownGate(
                name=name, passed=passed, automatic=False,
                detail=detail,
            ))
        else:
            gates.append(AverageDownGate(
                name=name, passed=None, automatic=False,
                detail=f"{agent_descriptions[name]} (agent input bekleniyor)",
            ))

    # 4: Constraints (auto)
    state = get_portfolio_state(conn, current_prices=current_prices)
    if state.total_value <= 0:
        constraint_result = ConstraintCheckResult(passes=False, violations=[])
        detail = "Portfolio state invalid (total_value <= 0)"
    else:
        constraint_result = check_proposed_position(
            state, ticker=position.ticker,
            dollar_amount=additional_dollar_amount,
            sector=proposed_sector,
        )
        if constraint_result.passes:
            detail = "Tüm constraint'ler PASS"
        else:
            codes = "; ".join(b.code for b in constraint_result.blocks)
            detail = f"Block: {codes}"

    gates.append(AverageDownGate(
        name="constraints_clean",
        passed=constraint_result.passes,
        automatic=True,
        detail=detail,
    ))

    return AverageDownCheck(
        position_id=position_id,
        ticker=position.ticker,
        additional_dollar_amount=additional_dollar_amount,
        gates=gates,
    )
