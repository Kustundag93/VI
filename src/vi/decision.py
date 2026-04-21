"""Decision checklist — spec Layer 3f (final gate before pozisyon açma).

11 madde: 7 deterministic (thesis + snapshot'tan), 3 agent judgement (8/9/10),
1 portfolio constraints (state verilmezse agent_input_needed).

Kullanım:
    from vi.decision import run_decision_checklist
    result = run_decision_checklist(
        conn, thesis,
        portfolio_state=state,
        proposed_dollar_amount=3500,
        proposed_sector="Information Technology",
        agent_checks={8: (True, "..."), 9: (True, "..."), 10: (True, "...")},
    )
    # result.all_checks_passed, result.agent_input_needed, result.blocks
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from vi.portfolio.constraints import check_proposed_position
from vi.portfolio.schema import PortfolioState
from vi.thesis import Thesis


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
        return not self.blocks and not self.agent_input_needed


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
    """Ders 6: hiyerarşik catalyst kuralı (Klarman + Buffett sentezi).

    Narrow/none moat → explicit Klarman catalyst zorunlu (thesis.catalyst_ids).
    Wide moat → "time is catalyst" (Buffett) — implicit compounder catalyst OK.
    Medium moat → explicit tercih; capital-returning signal varsa implicit OK.

    thesis.catalyst_ids explicit catalyst varlığını gösterir; implicit ise
    vi.catalyst.has_valid_catalyst moat_tier üzerinden çözümler.
    """
    from vi.catalyst import get_catalyst, has_valid_catalyst

    # Explicit catalyst yolu — thesis'te catalyst_ids varsa
    if thesis.catalyst_ids:
        active_catalysts = []
        for cid in thesis.catalyst_ids:
            c = get_catalyst(conn, cid)
            if c is not None and c.status in ("active", "extended"):
                active_catalysts.append(c)
        if active_catalysts:
            descriptions = ", ".join(
                f"{c.catalyst_type}({c.expected_timeline_months}mo, p={c.probability:.0%})"
                for c in active_catalysts
            )
            return True, f"{len(active_catalysts)} aktif catalyst: {descriptions}"
        # catalyst_ids var ama hiçbiri aktif değil → implicit fallback'e bak

    # Implicit compounder catalyst yolu — moat tier'a göre
    ok, cat_type, reason = has_valid_catalyst(conn, thesis.ticker, thesis.moat_tier)
    if ok:
        if cat_type == "compounder_implicit":
            return True, f"Implicit compounder catalyst (Buffett 'time is catalyst'): {reason}"
        return True, reason

    # Catalyst yok + moat tier Klarman katalisti şart kılıyor
    return False, reason


def _check_6_moat(thesis: Thesis) -> tuple[bool, str]:
    if thesis.moat_tier in {"wide", "medium", "narrow"}:
        return True, f"Moat tier: {thesis.moat_tier} (>= narrow)"
    return False, f"Moat tier: {thesis.moat_tier!r} (spec: narrow veya üstü gerekli)"


def _check_7_management(thesis: Thesis) -> tuple[bool, str]:
    if thesis.management_tier in {"excellent", "good", "adequate"}:
        return True, f"Management tier: {thesis.management_tier} (>= adequate)"
    return False, f"Management tier: {thesis.management_tier!r} (spec: adequate veya üstü)"


def _check_11_portfolio(
    state: Optional[PortfolioState], ticker: str,
    amount: Optional[float], sector: Optional[str],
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

    agent_checks: {item_num: (passed, detail)} — items 8/9/10 için.
    Verilmeyenler 'agent_input_needed' işaretli (karar taslak kalır).
    """
    checked_at = (now or datetime.now(timezone.utc)).date().isoformat()
    agent_checks = agent_checks or {}
    items: list[ChecklistItem] = []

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

    for n in (8, 9, 10):
        if n in agent_checks:
            passed, detail = agent_checks[n]
            items.append(ChecklistItem(
                item_number=n, title=CHECKLIST_ITEM_TITLES[n],
                passed=passed, automatic=False, detail=detail,
                severity="info" if passed else "block",
            ))
        else:
            items.append(ChecklistItem(
                item_number=n, title=CHECKLIST_ITEM_TITLES[n],
                passed=None, automatic=False,
                detail="Agent input bekleniyor.",
                severity="agent_input_needed",
            ))

    p_passed, p_detail = _check_11_portfolio(
        portfolio_state, thesis.ticker, proposed_dollar_amount, proposed_sector,
    )
    severity = (
        "agent_input_needed" if p_passed is None
        else ("info" if p_passed else "block")
    )
    items.append(ChecklistItem(
        item_number=11, title=CHECKLIST_ITEM_TITLES[11],
        passed=p_passed, automatic=True, detail=p_detail, severity=severity,
    ))

    return DecisionChecklistResult(
        ticker=thesis.ticker, thesis_id=thesis.thesis_id,
        checked_at=checked_at, items=items,
    )
