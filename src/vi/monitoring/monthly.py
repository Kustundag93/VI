"""Monthly rebalance scanner — spec Layer 4b + 4d #4.

Her açık pozisyon için:
  1. Concentration check öncelikli: mevcut %20+ ise %15'e trim
     (spec Layer 4d #4 concentration_limit)
  2. Regular rebalance: güncel Kelly vs mevcut %; drift > %3 → action
     (spec Layer 4b)
  3. Conviction degraded: Kelly actionable değilse (conviction < 3) →
     full exit adayı

Actions:
  trim_concentration — %15'e hedef
  trim               — Kelly drift, mevcut > ideal
  add                — Kelly drift, mevcut < ideal
  exit_candidate     — conviction düştü, tam exit
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from vi.kelly.sizing import suggest_position_size
from vi.portfolio.state import get_portfolio_state
from vi.thesis.persistence import get_thesis


# Spec Layer 4b: mevcut vs ideal Kelly > %3 → rebalance
REBALANCE_DRIFT_THRESHOLD: float = 0.03

# Spec Layer 4d #4: pozisyon %20'yi aştı → %15'e trim
CONCENTRATION_THRESHOLD: float = 0.20
CONCENTRATION_TARGET: float = 0.15

ACTIONS: tuple[str, ...] = (
    "trim_concentration", "trim", "add", "exit_candidate",
)


@dataclass(frozen=True)
class RebalanceAction:
    position_id: Optional[int]
    ticker: str
    action: str
    current_pct: float
    ideal_pct: float
    drift_pct: float                 # ideal - current
    current_value: float
    ideal_value: float
    delta_dollars: float             # + = add, - = trim
    severity: str                    # 'concentration' | 'rebalance' | 'info'
    rationale: str


@dataclass
class RebalanceReport:
    as_of_date: str
    positions_reviewed: int
    actions: list[RebalanceAction] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)

    @property
    def concentration_actions(self) -> list[RebalanceAction]:
        return [a for a in self.actions if a.action == "trim_concentration"]

    @property
    def trims(self) -> list[RebalanceAction]:
        return [a for a in self.actions if a.action in ("trim", "trim_concentration")]

    @property
    def adds(self) -> list[RebalanceAction]:
        return [a for a in self.actions if a.action == "add"]

    @property
    def exits(self) -> list[RebalanceAction]:
        return [a for a in self.actions if a.action == "exit_candidate"]


def run_monthly_rebalance(
    conn: sqlite3.Connection,
    *,
    current_prices: Optional[dict[str, float]] = None,
    now: Optional[datetime] = None,
    strategy: str = "midpoint",
) -> RebalanceReport:
    """Aylık rebalance taraması."""
    as_of = (now or datetime.now(timezone.utc)).date().isoformat()
    state = get_portfolio_state(conn, current_prices=current_prices)

    actions: list[RebalanceAction] = []
    skipped: list[dict] = []

    if state.total_value <= 0 or state.position_count == 0:
        return RebalanceReport(
            as_of_date=as_of, positions_reviewed=0, actions=[], skipped=[],
        )

    for p in state.open_positions:
        px = state.price_source.get(p.ticker, p.entry_price)
        current_value = px * p.shares
        current_pct = current_value / state.total_value

        # 1) Concentration öncelikli
        if current_pct > CONCENTRATION_THRESHOLD:
            target_value = CONCENTRATION_TARGET * state.total_value
            actions.append(RebalanceAction(
                position_id=p.position_id, ticker=p.ticker,
                action="trim_concentration",
                current_pct=current_pct, ideal_pct=CONCENTRATION_TARGET,
                drift_pct=CONCENTRATION_TARGET - current_pct,
                current_value=current_value, ideal_value=target_value,
                delta_dollars=target_value - current_value,
                severity="concentration",
                rationale=(
                    f"{p.ticker} %{current_pct*100:.1f} > %{CONCENTRATION_THRESHOLD*100:.0f} "
                    f"tavan — %{CONCENTRATION_TARGET*100:.0f}'e trim "
                    f"(spec Layer 4d #4)"
                ),
            ))
            continue

        # 2) Thesis yoksa Kelly hesaplanamaz
        if p.thesis_id is None:
            skipped.append({
                "ticker": p.ticker, "position_id": p.position_id,
                "reason": "no_thesis_id",
            })
            continue

        thesis = get_thesis(conn, p.thesis_id)
        if thesis is None:
            skipped.append({
                "ticker": p.ticker, "position_id": p.position_id,
                "reason": "thesis_not_found",
            })
            continue

        # 3) Kelly ideal hesapla
        kelly = suggest_position_size(
            thesis.conviction_score, thesis.risk_score,
            portfolio_value=state.total_value, strategy=strategy,
        )

        # Conviction düştü (< 3) → Kelly actionable değil → exit adayı
        if not kelly.is_actionable:
            actions.append(RebalanceAction(
                position_id=p.position_id, ticker=p.ticker,
                action="exit_candidate",
                current_pct=current_pct, ideal_pct=0.0,
                drift_pct=-current_pct,
                current_value=current_value, ideal_value=0.0,
                delta_dollars=-current_value,
                severity="rebalance",
                rationale=(
                    f"Conviction {thesis.conviction_score} < 3 — Kelly pozisyon "
                    f"önermiyor → tam exit adayı"
                ),
            ))
            continue

        ideal_pct = kelly.recommended_fraction or 0.0
        drift = ideal_pct - current_pct

        if abs(drift) <= REBALANCE_DRIFT_THRESHOLD:
            continue   # sınır içinde, no action

        action_name = "add" if drift > 0 else "trim"
        ideal_value = ideal_pct * state.total_value
        actions.append(RebalanceAction(
            position_id=p.position_id, ticker=p.ticker,
            action=action_name,
            current_pct=current_pct, ideal_pct=ideal_pct,
            drift_pct=drift,
            current_value=current_value, ideal_value=ideal_value,
            delta_dollars=ideal_value - current_value,
            severity="rebalance",
            rationale=(
                f"{action_name} %{abs(drift)*100:.1f} — mevcut %{current_pct*100:.1f}, "
                f"Kelly ideal %{ideal_pct*100:.1f} (conviction={thesis.conviction_score}, "
                f"risk={thesis.risk_score})"
            ),
        ))

    return RebalanceReport(
        as_of_date=as_of,
        positions_reviewed=len(state.open_positions),
        actions=actions,
        skipped=skipped,
    )
