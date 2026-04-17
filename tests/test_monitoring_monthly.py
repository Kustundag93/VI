"""Monthly rebalance testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.monitoring import (
    CONCENTRATION_TARGET, CONCENTRATION_THRESHOLD, REBALANCE_DRIFT_THRESHOLD,
    run_monthly_rebalance,
)
from vi.portfolio import open_position, set_starting_capital
from vi.thesis import PremortemScenario, Thesis, save_thesis


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _make_thesis(
    conn, ticker="X",
    conviction=4, risk=3,
    status="complete",
) -> int:
    t = Thesis(
        ticker=ticker, created_date="2026-04-17",
        market_view="m", own_view="o", divergence_reason="d",
        invalidation_criteria=["c"],
        conviction_score=conviction, risk_score=risk,
        premortem_scenarios=[
            PremortemScenario("s1", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("s2", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("s3", probability=0.2, expected_loss_pct=0.4),
        ],
        status=status,
    )
    return save_thesis(conn, t)


def _open(
    conn, ticker="X", price=100.0, shares=10.0,
    thesis_id=None,
):
    return open_position(
        conn, ticker=ticker, thesis_id=thesis_id,
        entry_date="2026-04-17", entry_price=price, shares=shares,
    )


# ---- Empty ----

def test_no_positions_empty_report():
    conn = _temp_db()
    r = run_monthly_rebalance(conn)
    assert r.positions_reviewed == 0
    assert r.actions == []


# ---- Concentration trim ----

def test_concentration_over_20pct_triggers_trim():
    """$50K portfolio, position $15K = 30% → trim to $7.5K (%15)."""
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="B")
    _open(conn, ticker="B", price=100, shares=150, thesis_id=tid)  # $15K
    # Total = $35K cash + $15K position = $50K ... but $15K/$50K = 30%
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"B": 100})
    conc = r.concentration_actions
    assert len(conc) == 1
    assert conc[0].action == "trim_concentration"
    assert conc[0].ideal_pct == CONCENTRATION_TARGET
    # Target $7.5K, current $15K → delta = -$7.5K
    assert conc[0].delta_dollars == pytest.approx(-7_500)


def test_concentration_at_exactly_20pct_not_triggered():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="B")
    _open(conn, ticker="B", price=100, shares=100, thesis_id=tid)   # $10K = 20% exactly
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"B": 100})
    # 20% not strictly > 20% → no concentration trim
    conc = r.concentration_actions
    assert len(conc) == 0


# ---- Kelly rebalance ----

def test_drift_within_threshold_no_action():
    """Current ~ideal, drift %0.5 → no action."""
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    # Conviction 4, risk 3 midpoint = 7% of $50K = $3500
    tid = _make_thesis(conn, ticker="K", conviction=4, risk=3)
    _open(conn, ticker="K", price=100, shares=35, thesis_id=tid)   # $3500
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"K": 100})
    # Current = $3500/$50K = 7% exactly, drift 0 → no action
    assert r.actions == []


def test_drift_over_threshold_triggers_add_or_trim():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    # Kelly ideal: conv 4 × risk 3 = 7%
    tid = _make_thesis(conn, ticker="K", conviction=4, risk=3)
    # Current position = $1000 (2%) — under-weight by 5%
    _open(conn, ticker="K", price=100, shares=10, thesis_id=tid)
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"K": 100})
    assert len(r.adds) == 1
    a = r.adds[0]
    assert a.action == "add"
    # Current 2%, ideal 7%, drift +5%; delta = (7% × $50K) - $1000 = $2500
    assert a.current_pct == pytest.approx(0.02)
    assert a.ideal_pct == pytest.approx(0.07)
    assert a.delta_dollars == pytest.approx(2500)


def test_drift_trim_direction():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    # Kelly ideal 7%, current 12% → trim 5%
    tid = _make_thesis(conn, ticker="K", conviction=4, risk=3)
    _open(conn, ticker="K", price=100, shares=60, thesis_id=tid)   # $6K = 12%
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"K": 100})
    # But wait — 12% is under 20% concentration threshold, so this is pure Kelly trim
    trims = [a for a in r.actions if a.action == "trim"]
    assert len(trims) == 1
    assert trims[0].current_pct == pytest.approx(0.12)
    assert trims[0].ideal_pct == pytest.approx(0.07)
    assert trims[0].delta_dollars < 0


# ---- Conviction degraded ----

def test_low_conviction_marks_exit_candidate():
    """Scenario: pozisyon açıldı (conviction 4), sonra thesis update ile
    conviction 2'ye düştü. Kelly pozisyon önermiyor → tam exit adayı."""
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="L", conviction=4, risk=3, status="complete")
    _open(conn, ticker="L", price=100, shares=10, thesis_id=tid)
    # Pozisyon açık, thesis acted_on. Şimdi agent conviction'ı düşürdü.
    conn.execute(
        "UPDATE theses SET conviction_score = 2 WHERE thesis_id = ?", (tid,),
    )
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"L": 100})
    exits = r.exits
    assert len(exits) == 1
    assert exits[0].action == "exit_candidate"
    assert exits[0].ideal_pct == 0.0
    assert exits[0].delta_dollars < 0


# ---- Thesis missing ----

def test_missing_thesis_skipped():
    conn = _temp_db()
    _open(conn, ticker="NO_THESIS", price=100, shares=10, thesis_id=None)
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"NO_THESIS": 100})
    assert r.actions == []
    assert len(r.skipped) == 1
    assert r.skipped[0]["reason"] == "no_thesis_id"


# ---- Concentration overrides regular rebalance ----

def test_concentration_overrides_kelly_drift():
    """Position 25% + thesis conviction 5 (wants 9%). Concentration wins."""
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    tid = _make_thesis(conn, ticker="C", conviction=5, risk=3)
    _open(conn, ticker="C", price=100, shares=125, thesis_id=tid)   # $12.5K = 25%
    conn.commit()
    r = run_monthly_rebalance(conn, current_prices={"C": 100})
    conc = r.concentration_actions
    assert len(conc) == 1
    # Not a regular trim — concentration mode
    regular_trims = [a for a in r.actions if a.action == "trim"]
    assert regular_trims == []


# ---- Multi-position aggregation ----

def test_mixed_portfolio():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    # Position A: fine (ideal 7%, current 7%)
    tid_a = _make_thesis(conn, ticker="A", conviction=4, risk=3)
    _open(conn, ticker="A", price=100, shares=35, thesis_id=tid_a)
    # Position B: needs add
    tid_b = _make_thesis(conn, ticker="B", conviction=5, risk=3)   # ideal 9%
    _open(conn, ticker="B", price=100, shares=10, thesis_id=tid_b)  # 2% current
    # Position C: concentration
    tid_c = _make_thesis(conn, ticker="C", conviction=3, risk=3)
    _open(conn, ticker="C", price=100, shares=130, thesis_id=tid_c)  # 26%
    conn.commit()

    r = run_monthly_rebalance(
        conn, current_prices={"A": 100, "B": 100, "C": 100},
    )
    tickers_by_action = {a.ticker: a.action for a in r.actions}
    assert tickers_by_action.get("B") == "add"
    assert tickers_by_action.get("C") == "trim_concentration"
    # A should be within threshold
    assert "A" not in tickers_by_action


# ---- Spec constants ----

def test_spec_thresholds():
    assert REBALANCE_DRIFT_THRESHOLD == 0.03
    assert CONCENTRATION_THRESHOLD == 0.20
    assert CONCENTRATION_TARGET == 0.15
