"""Annual review + average-down gate testleri."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.monitoring import (
    AGENT_GATES, STALENESS_THRESHOLD_DAYS,
    check_average_down_eligible, run_annual_review,
)
from vi.portfolio import open_position, set_starting_capital
from vi.thesis import PremortemScenario, Thesis, save_thesis


NOW = datetime(2026, 4, 17, tzinfo=timezone.utc)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _make_thesis(
    conn, ticker="X",
    created_date="2026-04-17",
    dcf=100.0,
    conviction=4, risk=3,
) -> int:
    t = Thesis(
        ticker=ticker, created_date=created_date,
        market_view="m", own_view="o", divergence_reason="d",
        invalidation_criteria=["c1", "c2"],
        conviction_score=conviction, risk_score=risk,
        premortem_scenarios=[
            PremortemScenario("s1", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("s2", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("s3", probability=0.2, expected_loss_pct=0.4),
        ],
        dcf_per_share=dcf,
        relative_per_share=95,
        pessimistic_floor=50,
        moat_tier="wide", management_tier="good",
        status="complete",
    )
    return save_thesis(conn, t)


def _open(conn, ticker="X", price=100, shares=10, thesis_id=None):
    return open_position(
        conn, ticker=ticker, thesis_id=thesis_id,
        entry_date="2026-04-17", entry_price=price, shares=shares,
    )


# ============== Annual review ==============

def test_annual_review_empty_portfolio():
    conn = _temp_db()
    r = run_annual_review(conn, now=NOW)
    assert r.positions_reviewed == 0
    assert r.items == []


def test_annual_review_fresh_thesis_not_stale():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="FRESH", created_date="2026-01-01")
    _open(conn, ticker="FRESH", thesis_id=tid)
    conn.commit()
    # NOW = 2026-04-17 → 106 days since thesis; below 365 threshold
    r = run_annual_review(conn, now=NOW)
    assert len(r.items) == 1
    item = r.items[0]
    assert item.thesis_age_days == 106
    assert item.is_stale is False
    assert r.stale_items == []


def test_annual_review_stale_thesis():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="OLD", created_date="2024-01-01")
    _open(conn, ticker="OLD", thesis_id=tid)
    conn.commit()
    r = run_annual_review(conn, now=NOW)
    item = r.items[0]
    assert item.is_stale is True
    assert item.thesis_age_days > STALENESS_THRESHOLD_DAYS
    # Stale → Layer 2 yenilenme prompt'u
    assert any("Layer 2" in p for p in item.agent_prompts)


def test_annual_review_spot_near_fair_value_prompts_exit():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="NEAR", dcf=100)
    _open(conn, ticker="NEAR", thesis_id=tid)
    conn.commit()
    r = run_annual_review(conn, now=NOW, current_prices={"NEAR": 95})  # 95% of DCF
    item = r.items[0]
    assert item.spot_vs_dcf_ratio == pytest.approx(0.95)
    assert any("fair value" in p.lower() for p in item.agent_prompts)


def test_annual_review_low_conviction_prompts():
    """Conviction düştü mü pozisyon hâlâ açık — soru sor."""
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="LOW", conviction=4)
    _open(conn, ticker="LOW", thesis_id=tid)
    # Post-open thesis update to conviction 2
    conn.execute(
        "UPDATE theses SET conviction_score = 2 WHERE thesis_id = ?", (tid,),
    )
    conn.commit()
    r = run_annual_review(conn, now=NOW)
    item = r.items[0]
    assert item.conviction_score == 2
    assert any("conviction" in p.lower() for p in item.agent_prompts)


def test_annual_review_always_has_three_base_prompts():
    """Fresh, normal pozisyon — minimum 3 temel prompt var."""
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="OK", created_date="2026-03-01")
    _open(conn, ticker="OK", thesis_id=tid)
    conn.commit()
    r = run_annual_review(conn, now=NOW, current_prices={"OK": 50})  # düşük spot
    item = r.items[0]
    assert len(item.agent_prompts) >= 3
    # 1. temel soru
    assert any("açsaydım" in p for p in item.agent_prompts)


def test_annual_review_no_thesis_tolerated():
    conn = _temp_db()
    _open(conn, ticker="NT", thesis_id=None)
    conn.commit()
    r = run_annual_review(conn, now=NOW)
    item = r.items[0]
    assert item.thesis_id is None
    assert item.is_stale is False
    assert item.conviction_score is None


# ============== Average-down gate ==============

def test_average_down_rejects_without_agent_input():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="D")
    pid = _open(conn, ticker="D", price=100, shares=10, thesis_id=tid)
    conn.commit()
    result = check_average_down_eligible(
        conn, pid, additional_dollar_amount=2_000,
        current_prices={"D": 100},
    )
    assert result.gate_open is False
    assert len(result.missing_agent_input) == 3


def test_average_down_all_pass_gate_open():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="D")
    pid = _open(conn, ticker="D", price=100, shares=10, thesis_id=tid)
    conn.commit()
    result = check_average_down_eligible(
        conn, pid, additional_dollar_amount=2_000,
        current_prices={"D": 100},
        agent_checks={
            "invalidation_clean": (True, "clean"),
            "reason_understood": (True, "temporary"),
            "base_rate_supports": (True, "supports"),
        },
    )
    assert result.gate_open is True
    assert result.missing_agent_input == []
    assert result.failing == []


def test_average_down_one_agent_fail_closes_gate():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="D")
    pid = _open(conn, ticker="D", price=100, shares=10, thesis_id=tid)
    conn.commit()
    result = check_average_down_eligible(
        conn, pid, additional_dollar_amount=2_000,
        current_prices={"D": 100},
        agent_checks={
            "invalidation_clean": (True, ""),
            "reason_understood": (False, "Nedeni hâlâ belirsiz"),
            "base_rate_supports": (True, ""),
        },
    )
    assert result.gate_open is False
    assert len(result.failing) == 1
    assert result.failing[0].name == "reason_understood"


def test_average_down_blocked_by_constraint():
    """Constraint violation → gate closed even if agent all PASS."""
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="D")
    pid = _open(conn, ticker="D", price=100, shares=10, thesis_id=tid)  # $1K pos
    conn.commit()
    # $1K position (2%) + $10K add = 22% → single cap blocked
    result = check_average_down_eligible(
        conn, pid, additional_dollar_amount=10_000,
        current_prices={"D": 100},
        agent_checks={
            "invalidation_clean": (True, ""),
            "reason_understood": (True, ""),
            "base_rate_supports": (True, ""),
        },
    )
    assert result.gate_open is False
    constraints_gate = next(g for g in result.gates if g.name == "constraints_clean")
    assert constraints_gate.passed is False
    assert "single_position_cap" in constraints_gate.detail


def test_average_down_on_closed_position_raises():
    conn = _temp_db()
    from vi.portfolio import close_position
    tid = _make_thesis(conn, ticker="C")
    pid = _open(conn, ticker="C", thesis_id=tid)
    close_position(
        conn, pid, exit_date="2026-05-01", exit_price=90,
        close_reason="thesis_broken",
    )
    with pytest.raises(ValueError, match="kapalı"):
        check_average_down_eligible(
            conn, pid, additional_dollar_amount=1_000,
        )


def test_average_down_invalid_position_id_raises():
    conn = _temp_db()
    with pytest.raises(ValueError, match="bulunamadı"):
        check_average_down_eligible(
            conn, 999, additional_dollar_amount=1_000,
        )


def test_average_down_negative_amount_raises():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="X")
    pid = _open(conn, ticker="X", thesis_id=tid)
    with pytest.raises(ValueError):
        check_average_down_eligible(
            conn, pid, additional_dollar_amount=-100,
        )


def test_agent_gates_spec_4():
    """Spec Layer 4f 3 agent + 1 auto = 4 toplam gate."""
    assert len(AGENT_GATES) == 3
    assert set(AGENT_GATES) == {
        "invalidation_clean", "reason_understood", "base_rate_supports",
    }


def test_all_gates_have_detail():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="D")
    pid = _open(conn, ticker="D", price=100, shares=10, thesis_id=tid)
    conn.commit()
    result = check_average_down_eligible(
        conn, pid, additional_dollar_amount=2_000,
        current_prices={"D": 100},
    )
    # 4 gates always returned
    assert len(result.gates) == 4
    # each has a detail string
    for g in result.gates:
        assert g.detail
