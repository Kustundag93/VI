"""11-madde decision checklist runner — spec Philosophy Layer 3f.

Spec kuralları (numaralar spec'teki sıraya bağlı):
  1. Thesis üç-bileşen tam mı?                    [auto, thesis]
  2. Pre-mortem yazıldı mı?                       [auto, thesis]
  3. Invalidation criteria net mi?                [auto, thesis]
  4. Üç valuation yöntemi hesaplandı mı?          [auto, thesis snapshot]
  5. Catalyst tanımlandı, timeline net mi?        [auto, thesis + catalysts tablosu]
  6. Moat skoru ≥ narrow?                         [auto, thesis snapshot]
  7. Management quality ≥ adequate?               [auto, thesis snapshot]
  8. Base rate kalibrasyonu yapıldı mı?           [agent]
  9. Bias check (commitment/anchoring/vb.)?       [agent]
  10. Market context (sarkaç, Lollapalooza)?      [agent]
  11. Portfolio constraints ihlal etmiyor mu?     [auto, portfolio state + proposed]

auto items: deterministic, çağıran hiçbir şey vermese bile çalışır.
agent items: `agent_checks` param ile (bool, detail) verilir; verilmezse
             'agent_input_needed' işaretli, decision taslak kalır.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from vi.portfolio.constraints import check_proposed_position
from vi.portfolio.schema import PortfolioState
from vi.thesis.schema import Thesis


# Agent judgement gerektiren madde numaraları
AGENT_INPUT_ITEMS: frozenset[int] = frozenset({8, 9, 10})

CHECKLIST_ITEM_TITLES: dict[int, str] = {
    1: "Thesis üç-bileşen tam mı? (piyasa / ben / fark nedeni)",
    2: "Pre-mortem yazıldı mı? (>=3 senaryo)",
    3: "Invalidation criteria net mi? (>=1 spesifik madde)",
    4: "Üç valuation yöntemi (DCF + Relative + Floor) hesaplandı mı?",
    5: "Catalyst tanımlandı, timeline net mi?",
    6: "Moat skoru ≥ narrow?",
    7: "Management quality ≥ adequate?",
    8: "Base rate kalibrasyonu yapıldı mı?",
    9: "Bias check (commitment/anchoring/overconfidence/social proof)?",
    10: "Market context: sarkaç nerede, Lollapalooza sinyali var mı?",
    11: "Portfolio-level constraints ihlal etmiyor mu?",
}


@dataclass(frozen=True)
class ChecklistItem:
    item_number: int
    title: str
    passed: Optional[bool]            # None → agent_input_needed
    automatic: bool
    detail: str
    severity: str                      # 'block' | 'warn' | 'info' | 'agent_input_needed'


@dataclass
class DecisionChecklistResult:
    ticker: str
    thesis_id: Optional[int]
    checked_at: str
    items: list[ChecklistItem] = field(default_factory=list)

    @property
    def blocks(self) -> list[ChecklistItem]:
        return [i for i in self.items if i.severity == "block"]

    @property
    def warnings(self) -> list[ChecklistItem]:
        return [i for i in self.items if i.severity == "warn"]

    @property
    def agent_input_needed(self) -> list[int]:
        return [i.item_number for i in self.items if i.severity == "agent_input_needed"]

    @property
    def all_checks_passed(self) -> bool:
        """Pozisyon açılabilir mi? Her item pass + hiç agent input eksik değil."""
        if self.blocks:
            return False
        if self.agent_input_needed:
            return False
        return True


# --- Individual checkers --------------------------------------------------

def _check_1_three_part_view(thesis: Thesis) -> tuple[bool, str]:
    parts = (thesis.market_view, thesis.own_view, thesis.divergence_reason)
    filled = [p for p in parts if p and p.strip()]
    if len(filled) == 3:
        return True, "Üç bileşen (piyasa/ben/fark) dolu."
    return False, f"{len(filled)}/3 bileşen dolu."


def _check_2_premortem(thesis: Thesis) -> tuple[bool, str]:
    n = len(thesis.premortem_scenarios)
    if n >= 3:
        tot = thesis.premortem_total_probability
        return True, f"{n} pre-mortem senaryo, toplam bear olasılık %{tot*100:.0f}."
    return False, f"{n} senaryo (spec en az 3 gerektirir)."


def _check_3_invalidation(thesis: Thesis) -> tuple[bool, str]:
    n = len(thesis.invalidation_criteria)
    if n >= 1:
        return True, f"{n} invalidation criterion tanımlı."
    return False, "Hiç invalidation criterion yok."


def _check_4_three_valuations(thesis: Thesis) -> tuple[bool, str]:
    vals = {
        "DCF": thesis.dcf_per_share,
        "Relative": thesis.relative_per_share,
        "Floor": thesis.pessimistic_floor,
    }
    present = {k: v for k, v in vals.items() if v is not None}
    if len(present) == 3:
        return True, (
            f"DCF {present['DCF']:.2f}, "
            f"Relative {present['Relative']:.2f}, "
            f"Floor {present['Floor']:.2f}"
        )
    missing = [k for k, v in vals.items() if v is None]
    return False, f"Eksik method snapshot'ı: {missing}"


def _check_5_catalyst(conn: sqlite3.Connection, thesis: Thesis) -> tuple[bool, str]:
    if not thesis.catalyst_ids:
        return False, "Thesis'te catalyst_ids boş (spec: catalyst yoksa pozisyon açılmaz)."

    # Lazy import to avoid circular concerns
    from vi.catalyst import get_catalyst

    active_catalysts = []
    for cid in thesis.catalyst_ids:
        c = get_catalyst(conn, cid)
        if c is None:
            continue
        if c.status in ("active", "extended"):
            active_catalysts.append(c)

    if active_catalysts:
        descriptions = ", ".join(
            f"{c.catalyst_type}({c.expected_timeline_months}mo, p={c.probability:.0%})"
            for c in active_catalysts
        )
        return True, f"{len(active_catalysts)} aktif catalyst: {descriptions}"
    return False, "Hiçbir linkli catalyst aktif değil (realized/invalidated hepsi)."


def _check_6_moat(thesis: Thesis) -> tuple[bool, str]:
    valid_tiers = {"wide", "medium", "narrow"}
    if thesis.moat_tier in valid_tiers:
        return True, f"Moat tier: {thesis.moat_tier} (>= narrow)"
    return False, f"Moat tier: {thesis.moat_tier!r} (spec: narrow veya üstü gerekli)"


def _check_7_management(thesis: Thesis) -> tuple[bool, str]:
    valid_tiers = {"excellent", "good", "adequate"}
    if thesis.management_tier in valid_tiers:
        return True, f"Management tier: {thesis.management_tier} (>= adequate)"
    return False, f"Management tier: {thesis.management_tier!r} (spec: adequate veya üstü)"


def _check_11_portfolio(
    state: Optional[PortfolioState],
    ticker: str,
    amount: Optional[float],
    sector: Optional[str],
) -> tuple[Optional[bool], str]:
    if state is None or amount is None:
        return None, "portfolio_state veya proposed_dollar_amount verilmedi."
    result = check_proposed_position(
        state, ticker=ticker, dollar_amount=amount, sector=sector,
    )
    if result.passes:
        return True, "Constraints passed (block yok)."
    codes = "; ".join(b.code for b in result.blocks)
    return False, f"Block: {codes}"


# --- Runner ---------------------------------------------------------------

def run_decision_checklist(
    conn: sqlite3.Connection,
    thesis: Thesis,
    *,
    portfolio_state: Optional[PortfolioState] = None,
    proposed_dollar_amount: Optional[float] = None,
    proposed_sector: Optional[str] = None,
    agent_checks: Optional[dict[int, tuple[bool, str]]] = None,
    now: Optional[datetime] = None,
) -> DecisionChecklistResult:
    """11-madde checklist'i çalıştırır.

    agent_checks: {item_num: (passed_bool, detail_str)} — items 8, 9, 10 için.
    Verilmeyen agent item'lar 'agent_input_needed' severity ile işaretlenir.
    """
    checked_at = (now or datetime.now(timezone.utc)).date().isoformat()
    agent_checks = agent_checks or {}
    items: list[ChecklistItem] = []

    # Deterministic items
    auto_checks: dict[int, tuple[bool, str]] = {
        1: _check_1_three_part_view(thesis),
        2: _check_2_premortem(thesis),
        3: _check_3_invalidation(thesis),
        4: _check_4_three_valuations(thesis),
        5: _check_5_catalyst(conn, thesis),
        6: _check_6_moat(thesis),
        7: _check_7_management(thesis),
    }
    for n in (1, 2, 3, 4, 5, 6, 7):
        passed, detail = auto_checks[n]
        items.append(ChecklistItem(
            item_number=n, title=CHECKLIST_ITEM_TITLES[n],
            passed=passed, automatic=True, detail=detail,
            severity="info" if passed else "block",
        ))

    # Agent items (8, 9, 10)
    for n in (8, 9, 10):
        if n in agent_checks:
            passed, detail = agent_checks[n]
            severity = "info" if passed else "block"
            items.append(ChecklistItem(
                item_number=n, title=CHECKLIST_ITEM_TITLES[n],
                passed=passed, automatic=False,
                detail=detail, severity=severity,
            ))
        else:
            items.append(ChecklistItem(
                item_number=n, title=CHECKLIST_ITEM_TITLES[n],
                passed=None, automatic=False,
                detail="Agent input bekleniyor.",
                severity="agent_input_needed",
            ))

    # Item 11 — portfolio constraints
    p_passed, p_detail = _check_11_portfolio(
        portfolio_state, thesis.ticker, proposed_dollar_amount, proposed_sector,
    )
    if p_passed is None:
        severity = "agent_input_needed"
    else:
        severity = "info" if p_passed else "block"
    items.append(ChecklistItem(
        item_number=11, title=CHECKLIST_ITEM_TITLES[11],
        passed=p_passed, automatic=True,
        detail=p_detail, severity=severity,
    ))

    return DecisionChecklistResult(
        ticker=thesis.ticker,
        thesis_id=thesis.thesis_id,
        checked_at=checked_at,
        items=items,
    )
