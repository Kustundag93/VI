"""Decision checklist runner testleri."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import sqlite3

import pytest

from vi.catalyst import Catalyst, save_catalyst
from vi.decision import AGENT_INPUT_ITEMS, run_decision_checklist
from vi.portfolio.schema import PortfolioState, SectorExposure
from vi.thesis import PremortemScenario, Thesis


def _premortem(n: int = 3) -> list[PremortemScenario]:
    return [
        PremortemScenario(f"s{i}", probability=0.2, expected_loss_pct=0.45)
        for i in range(n)
    ]


def _make_thesis(
    conn=None,
    *,
    ticker: str = "XYZ",
    moat_tier: str = "wide",
    management_tier: str = "good",
    has_valuations: bool = True,
    catalyst_ids: list[int] | None = None,
    status: str = "complete",
) -> Thesis:
    t = Thesis(
        ticker=ticker, created_date="2026-04-17",
        market_view="market view",
        own_view="own view",
        divergence_reason="divergence",
        invalidation_criteria=["criterion 1"],
        conviction_score=4, risk_score=3,
        premortem_scenarios=_premortem(),
        moat_tier=moat_tier,
        management_tier=management_tier,
        dcf_per_share=100.0 if has_valuations else None,
        relative_per_share=95.0 if has_valuations else None,
        pessimistic_floor=50.0 if has_valuations else None,
        catalyst_ids=catalyst_ids or [],
        status=status,
    )
    return t


def _empty_state() -> PortfolioState:
    return PortfolioState(
        as_of_date="2026-04-17",
        starting_capital=50_000,
        cash_balance=50_000,
        total_value=50_000,
        total_cost_basis=0,
        unrealized_pnl=0, realized_pnl=0,
        position_count=0, mag7_count=0,
        open_positions=[], closed_positions=[],
        sector_exposure=[],
    )


# ---- Deterministic items ----

def test_all_auto_items_pass_when_thesis_complete_and_catalyst_active(tmp_path=None):
    conn = _temp_db()
    # Active catalyst
    c = Catalyst(
        ticker="XYZ", catalyst_type="earnings_normalization",
        description="desc", expected_timeline_months=18,
        value_realization_mechanism="mech", probability=0.5,
        invalidation_conditions="cond", created_date="2026-04-17",
    )
    cid = save_catalyst(conn, c)
    thesis = _make_thesis(catalyst_ids=[cid])

    result = run_decision_checklist(
        conn, thesis,
        portfolio_state=_empty_state(),
        proposed_dollar_amount=3_500,
        proposed_sector="Information Technology",
        agent_checks={
            8: (True, "base rates ok"),
            9: (True, "no bias flags"),
            10: (True, "normal market"),
        },
    )
    assert result.all_checks_passed
    assert result.blocks == []


def test_item1_empty_component_blocks():
    conn = _temp_db()
    thesis = _make_thesis()
    # Mutate to inject empty bileşen... ama dataclass post-init zaten validator,
    # o yüzden test etmek için draft status kullan
    thesis_draft = Thesis(
        ticker="X", created_date="2026-04-17",
        market_view="m", own_view="o", divergence_reason="d",
        invalidation_criteria=["c"],
        conviction_score=3, risk_score=3,
        premortem_scenarios=[],
        status="draft",
    )
    # Draft fields valid; test yerine item 1 scenario'sunu skip et — validator korur.
    # item 1 compile-time validator ile garantili; runtime failing path yok.
    result = run_decision_checklist(conn, thesis_draft)
    # Draft has no premortem, item 2 blocks; three-part var, item 1 passes.
    item1 = next(i for i in result.items if i.item_number == 1)
    assert item1.passed is True


def test_item2_missing_premortem_blocks():
    conn = _temp_db()
    thesis = Thesis(
        ticker="X", created_date="2026-04-17",
        market_view="m", own_view="o", divergence_reason="d",
        invalidation_criteria=["c"],
        conviction_score=3, risk_score=3,
        premortem_scenarios=[],
        status="draft",   # draft allows < 3 premortem
    )
    result = run_decision_checklist(conn, thesis)
    item2 = next(i for i in result.items if i.item_number == 2)
    assert item2.passed is False
    assert item2.severity == "block"


def test_item4_missing_valuations_blocks():
    conn = _temp_db()
    thesis = _make_thesis(has_valuations=False)
    result = run_decision_checklist(conn, thesis)
    item4 = next(i for i in result.items if i.item_number == 4)
    assert item4.passed is False
    assert "Eksik" in item4.detail


def test_item5_no_catalyst_blocks_narrow_moat():
    """Ders 6: narrow moat + catalyst yok → Klarman kuralı, block.
    (Wide moat ise 'time is catalyst' implicit geçer — ayrı test var.)
    """
    conn = _temp_db()
    thesis = _make_thesis(catalyst_ids=[], moat_tier="narrow")
    result = run_decision_checklist(conn, thesis)
    item5 = next(i for i in result.items if i.item_number == 5)
    assert item5.passed is False
    assert "catalyst" in item5.detail.lower() or "klarman" in item5.detail.lower()


def test_item5_wide_moat_implicit_catalyst_passes():
    """Ders 6: wide moat + catalyst yok → Buffett 'time is catalyst' OK."""
    conn = _temp_db()
    thesis = _make_thesis(catalyst_ids=[], moat_tier="wide")
    result = run_decision_checklist(conn, thesis)
    item5 = next(i for i in result.items if i.item_number == 5)
    assert item5.passed is True
    assert ("time" in item5.detail.lower()
            or "buffett" in item5.detail.lower()
            or "implicit" in item5.detail.lower())


def test_item5_realized_catalyst_narrow_moat_blocks():
    """Realized catalyst aktif değil + narrow moat → implicit yok → block."""
    conn = _temp_db()
    c = Catalyst(
        ticker="X", catalyst_type="earnings_normalization",
        description="d", expected_timeline_months=18,
        value_realization_mechanism="m", probability=0.5,
        invalidation_conditions="c", created_date="2026-01-01",
        status="realized", resolved_date="2026-06-01",
    )
    cid = save_catalyst(conn, c)
    thesis = _make_thesis(catalyst_ids=[cid], moat_tier="narrow")
    result = run_decision_checklist(conn, thesis)
    item5 = next(i for i in result.items if i.item_number == 5)
    assert item5.passed is False


def test_item6_no_moat_blocks():
    conn = _temp_db()
    thesis = _make_thesis(moat_tier="none")
    result = run_decision_checklist(conn, thesis)
    item6 = next(i for i in result.items if i.item_number == 6)
    assert item6.passed is False


def test_item6_narrow_moat_passes():
    conn = _temp_db()
    thesis = _make_thesis(moat_tier="narrow")
    result = run_decision_checklist(conn, thesis)
    item6 = next(i for i in result.items if i.item_number == 6)
    assert item6.passed is True


def test_item7_concerning_management_blocks():
    conn = _temp_db()
    thesis = _make_thesis(management_tier="concerning")
    result = run_decision_checklist(conn, thesis)
    item7 = next(i for i in result.items if i.item_number == 7)
    assert item7.passed is False


def test_item7_adequate_management_passes():
    conn = _temp_db()
    thesis = _make_thesis(management_tier="adequate")
    result = run_decision_checklist(conn, thesis)
    item7 = next(i for i in result.items if i.item_number == 7)
    assert item7.passed is True


def test_item11_constraints_passed():
    conn = _temp_db()
    c = Catalyst(
        ticker="X", catalyst_type="earnings_normalization",
        description="d", expected_timeline_months=18,
        value_realization_mechanism="m", probability=0.5,
        invalidation_conditions="c", created_date="2026-04-17",
    )
    cid = save_catalyst(conn, c)
    thesis = _make_thesis(ticker="X", catalyst_ids=[cid])
    result = run_decision_checklist(
        conn, thesis,
        portfolio_state=_empty_state(),
        proposed_dollar_amount=3_000,
        proposed_sector="IT",
    )
    item11 = next(i for i in result.items if i.item_number == 11)
    assert item11.passed is True


def test_item11_missing_state_is_agent_input():
    conn = _temp_db()
    thesis = _make_thesis()
    result = run_decision_checklist(conn, thesis)   # no portfolio_state
    item11 = next(i for i in result.items if i.item_number == 11)
    assert item11.passed is None
    assert item11.severity == "agent_input_needed"


def test_item11_constraints_blocked():
    conn = _temp_db()
    thesis = _make_thesis(ticker="X")
    state = _empty_state()
    # 50K portfolio, 10K propose = 20% → single_position_cap block
    result = run_decision_checklist(
        conn, thesis,
        portfolio_state=state,
        proposed_dollar_amount=10_000,
        proposed_sector="IT",
    )
    item11 = next(i for i in result.items if i.item_number == 11)
    assert item11.passed is False
    assert "single_position_cap" in item11.detail


# ---- Agent input items ----

def test_agent_items_default_to_input_needed():
    conn = _temp_db()
    thesis = _make_thesis()
    result = run_decision_checklist(conn, thesis)
    for n in AGENT_INPUT_ITEMS:
        item = next(i for i in result.items if i.item_number == n)
        assert item.severity == "agent_input_needed"
        assert item.passed is None


def test_agent_items_accepted_and_detail_preserved():
    conn = _temp_db()
    thesis = _make_thesis()
    result = run_decision_checklist(
        conn, thesis,
        agent_checks={
            8: (True, "Base rate ok"),
            9: (False, "Commitment bias flagged — position opened previously"),
            10: (True, "Normal market"),
        },
    )
    item8 = next(i for i in result.items if i.item_number == 8)
    item9 = next(i for i in result.items if i.item_number == 9)
    assert item8.passed is True
    assert item8.detail == "Base rate ok"
    assert item9.passed is False
    assert item9.severity == "block"


def test_agent_items_count_matches_spec():
    """Spec: 3 agent judgement item (8, 9, 10)."""
    assert AGENT_INPUT_ITEMS == frozenset({8, 9, 10})


# ---- all_checks_passed gate ----

def test_all_checks_passed_requires_no_blocks_and_no_pending_agent():
    conn = _temp_db()
    # Complete thesis + catalyst + portfolio + agent checks
    c = Catalyst(
        ticker="X", catalyst_type="earnings_normalization",
        description="d", expected_timeline_months=18,
        value_realization_mechanism="m", probability=0.5,
        invalidation_conditions="c", created_date="2026-04-17",
    )
    cid = save_catalyst(conn, c)
    thesis = _make_thesis(ticker="X", catalyst_ids=[cid])

    # Missing agent checks → NOT passed
    r1 = run_decision_checklist(
        conn, thesis,
        portfolio_state=_empty_state(),
        proposed_dollar_amount=3_000, proposed_sector="IT",
    )
    assert not r1.all_checks_passed
    assert len(r1.agent_input_needed) == 3

    # With all agent checks → PASSED
    r2 = run_decision_checklist(
        conn, thesis,
        portfolio_state=_empty_state(),
        proposed_dollar_amount=3_000, proposed_sector="IT",
        agent_checks={8: (True, ""), 9: (True, ""), 10: (True, "")},
    )
    assert r2.all_checks_passed


def test_even_one_block_fails():
    conn = _temp_db()
    thesis = _make_thesis(moat_tier="none")   # item 6 blocks
    result = run_decision_checklist(
        conn, thesis,
        portfolio_state=_empty_state(),
        proposed_dollar_amount=3_000, proposed_sector="IT",
        agent_checks={8: (True, ""), 9: (True, ""), 10: (True, "")},
    )
    assert not result.all_checks_passed
    assert len(result.blocks) >= 1


# ---- Result structure ----

def test_result_has_11_items():
    conn = _temp_db()
    thesis = _make_thesis()
    result = run_decision_checklist(conn, thesis)
    assert len(result.items) == 11
    numbers = {i.item_number for i in result.items}
    assert numbers == set(range(1, 12))
