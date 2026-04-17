"""Audit log testleri — decision + monitoring persistence."""
from __future__ import annotations

import sqlite3

import pytest

from vi.audit import (
    DECISIONS, LAYERS,
    get_decision_logs, get_monitoring_events,
    log_decision, persist_annual_report, persist_monthly_report,
    persist_weekly_report,
)
from vi.db.schema import SCHEMA_SQL
from vi.monitoring.annual import AnnualReviewItem, AnnualReviewReport
from vi.monitoring.monthly import RebalanceAction, RebalanceReport
from vi.monitoring.weekly import MonitoringFlag, MonitoringReport


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


# ---- Decision log ----

def test_log_decision_basic():
    conn = _temp_db()
    log_id = log_decision(
        conn, ticker="AAPL", decision="passed",
        layer_reached="layer3",
        rationale="No MoS + no catalyst",
        summary={"blocks": ["catalyst_missing"]},
    )
    assert isinstance(log_id, int)
    logs = get_decision_logs(conn)
    assert len(logs) == 1
    assert logs[0].ticker == "AAPL"
    assert logs[0].decision == "passed"
    assert logs[0].summary == {"blocks": ["catalyst_missing"]}


def test_log_decision_invalid_decision():
    conn = _temp_db()
    with pytest.raises(ValueError):
        log_decision(conn, ticker="X", decision="panic")


def test_log_decision_invalid_layer():
    conn = _temp_db()
    with pytest.raises(ValueError):
        log_decision(conn, ticker="X", decision="opened", layer_reached="zz")


def test_log_decision_filter_by_ticker():
    conn = _temp_db()
    log_decision(conn, ticker="A", decision="passed")
    log_decision(conn, ticker="B", decision="opened")
    log_decision(conn, ticker="A", decision="rejected")
    a_logs = get_decision_logs(conn, ticker="A")
    assert len(a_logs) == 2
    assert all(l.ticker == "A" for l in a_logs)


def test_log_decision_filter_by_decision():
    conn = _temp_db()
    log_decision(conn, ticker="A", decision="passed")
    log_decision(conn, ticker="B", decision="opened")
    opens = get_decision_logs(conn, decision="opened")
    assert len(opens) == 1
    assert opens[0].ticker == "B"


def test_log_decision_filter_by_invalid_decision_raises():
    conn = _temp_db()
    with pytest.raises(ValueError):
        get_decision_logs(conn, decision="whatever")


def test_log_decision_limit():
    conn = _temp_db()
    for i in range(5):
        log_decision(conn, ticker=f"T{i}", decision="passed")
    logs = get_decision_logs(conn, limit=3)
    assert len(logs) == 3


def test_log_decision_since_date_filter():
    conn = _temp_db()
    log_decision(conn, ticker="A", decision="passed", log_date="2026-01-15")
    log_decision(conn, ticker="B", decision="passed", log_date="2026-06-15")
    recent = get_decision_logs(conn, since_date="2026-04-01")
    assert len(recent) == 1
    assert recent[0].ticker == "B"


def test_decisions_and_layers_constants():
    assert "opened" in DECISIONS
    assert "passed" in DECISIONS
    assert "rejected" in DECISIONS
    assert "stage_a" in LAYERS
    assert "layer3" in LAYERS


# ---- Weekly report persistence ----

def test_persist_weekly_report():
    conn = _temp_db()
    report = MonitoringReport(
        as_of_date="2026-04-17", positions_scanned=2,
        flags=[
            MonitoringFlag(
                position_id=1, ticker="AAPL",
                flag_type="fair_value_reached",
                severity="warn",
                message="Spot at 90% DCF",
                details={"spot": 95, "dcf_per_share": 100},
            ),
            MonitoringFlag(
                position_id=2, ticker="MSFT",
                flag_type="red_flag_cluster",
                severity="critical",
                message="5 flags",
                details={"count": 5},
            ),
        ],
    )
    n = persist_weekly_report(conn, report)
    assert n == 2
    events = get_monitoring_events(conn, run_type="weekly")
    assert len(events) == 2
    codes = {e.event_code for e in events}
    assert codes == {"fair_value_reached", "red_flag_cluster"}


# ---- Monthly report persistence ----

def test_persist_monthly_report():
    conn = _temp_db()
    report = RebalanceReport(
        as_of_date="2026-04-17", positions_reviewed=1,
        actions=[
            RebalanceAction(
                position_id=1, ticker="X", action="trim_concentration",
                current_pct=0.25, ideal_pct=0.15, drift_pct=-0.10,
                current_value=12500, ideal_value=7500,
                delta_dollars=-5000, severity="concentration",
                rationale="Trim to 15%",
            ),
        ],
        skipped=[{"ticker": "NT", "reason": "no_thesis_id"}],
    )
    n = persist_monthly_report(conn, report)
    assert n == 2   # 1 action + 1 skipped
    events = get_monitoring_events(conn, run_type="monthly")
    assert len(events) == 2
    categories = {e.event_category for e in events}
    assert categories == {"action", "review_item"}


# ---- Annual report persistence ----

def test_persist_annual_report():
    conn = _temp_db()
    report = AnnualReviewReport(
        as_of_date="2026-04-17", positions_reviewed=1,
        items=[
            AnnualReviewItem(
                position_id=1, ticker="AAPL", thesis_id=5,
                thesis_created="2025-01-15", thesis_age_days=457,
                is_stale=True,
                conviction_score=4, risk_score=3,
                spot=263.4, thesis_dcf_per_share=169,
                spot_vs_dcf_ratio=1.56,
                monitoring_flag_summary={"critical": 0, "warning": 1, "info": 3},
                agent_prompts=["Bugün açsaydım?", "Thesis 3-bileşen?"],
            ),
        ],
    )
    n = persist_annual_report(conn, report)
    assert n == 1
    events = get_monitoring_events(conn, run_type="annual")
    assert len(events) == 1
    assert events[0].ticker == "AAPL"
    assert events[0].event_code == "annual_review"
    assert events[0].details["is_stale"] is True


# ---- get_monitoring_events filters ----

def test_get_events_filter_by_ticker_and_run_type():
    conn = _temp_db()
    # Weekly + monthly events for multiple tickers
    w_report = MonitoringReport(
        as_of_date="2026-04-17", positions_scanned=2,
        flags=[
            MonitoringFlag(1, "A", "red_flag_cluster", "warn", "m", {}),
            MonitoringFlag(2, "B", "fair_value_reached", "warn", "m", {}),
        ],
    )
    persist_weekly_report(conn, w_report)

    m_report = RebalanceReport(
        as_of_date="2026-04-17", positions_reviewed=1,
        actions=[
            RebalanceAction(
                3, "A", "trim", current_pct=0.1, ideal_pct=0.05,
                drift_pct=-0.05, current_value=5000, ideal_value=2500,
                delta_dollars=-2500, severity="rebalance", rationale="r",
            ),
        ],
    )
    persist_monthly_report(conn, m_report)

    a_events = get_monitoring_events(conn, ticker="A")
    assert len(a_events) == 2   # 1 weekly + 1 monthly

    weekly = get_monitoring_events(conn, run_type="weekly")
    assert len(weekly) == 2

    weekly_a = get_monitoring_events(conn, run_type="weekly", ticker="A")
    assert len(weekly_a) == 1


def test_get_events_filter_by_event_code():
    conn = _temp_db()
    report = MonitoringReport(
        as_of_date="2026-04-17", positions_scanned=3,
        flags=[
            MonitoringFlag(1, "A", "fair_value_reached", "warn", "m", {}),
            MonitoringFlag(2, "B", "red_flag_cluster", "warn", "m", {}),
            MonitoringFlag(3, "C", "fair_value_reached", "warn", "m", {}),
        ],
    )
    persist_weekly_report(conn, report)
    fv = get_monitoring_events(conn, event_code="fair_value_reached")
    assert len(fv) == 2
    assert all(e.event_code == "fair_value_reached" for e in fv)


def test_get_events_since_date():
    conn = _temp_db()
    old_report = MonitoringReport(
        as_of_date="2025-01-01", positions_scanned=1,
        flags=[MonitoringFlag(1, "A", "red_flag_cluster", "warn", "m", {})],
    )
    new_report = MonitoringReport(
        as_of_date="2026-04-17", positions_scanned=1,
        flags=[MonitoringFlag(2, "B", "fair_value_reached", "warn", "m", {})],
    )
    persist_weekly_report(conn, old_report)
    persist_weekly_report(conn, new_report)
    recent = get_monitoring_events(conn, since_date="2026-01-01")
    assert len(recent) == 1
    assert recent[0].ticker == "B"


def test_empty_report_zero_events():
    conn = _temp_db()
    report = MonitoringReport(
        as_of_date="2026-04-17", positions_scanned=0, flags=[],
    )
    n = persist_weekly_report(conn, report)
    assert n == 0
