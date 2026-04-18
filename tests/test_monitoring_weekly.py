"""Weekly monitoring scanner testleri."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import sqlite3
from datetime import datetime, timezone

import pytest

from vi.monitoring import (
    FAIR_VALUE_TRIM_THRESHOLD, FLAG_TYPES,
    run_weekly_monitoring,
)
from vi.portfolio import open_position
from vi.thesis import PremortemScenario, Thesis, save_thesis


NOW = datetime(2026, 4, 17, tzinfo=timezone.utc)


def _make_thesis(
    conn, ticker="X",
    dcf_per_share: float | None = 100.0,
    invalidation: list[str] | None = None,
) -> int:
    t = Thesis(
        ticker=ticker, created_date="2026-04-17",
        market_view="m", own_view="o", divergence_reason="d",
        invalidation_criteria=invalidation or ["cond"],
        conviction_score=4, risk_score=3,
        premortem_scenarios=[
            PremortemScenario("s1", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("s2", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("s3", probability=0.2, expected_loss_pct=0.4),
        ],
        dcf_per_share=dcf_per_share,
        relative_per_share=95.0,
        pessimistic_floor=50.0,
        moat_tier="wide",
        management_tier="good",
        status="complete",
    )
    return save_thesis(conn, t)


def _open(conn, ticker="X", price=100.0, shares=10.0, with_thesis=True):
    tid = _make_thesis(conn, ticker=ticker) if with_thesis else None
    return open_position(
        conn, ticker=ticker,
        entry_date="2026-04-17", entry_price=price, shares=shares,
        thesis_id=tid,
    )


def _seed_price(conn, ticker, date, close):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
        (ticker, date, close, close, close, close, close),
    )


def _seed_event(conn, ticker, filing_date, items):
    conn.execute(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES ('1', ?, ?, '8-K', ?, ?)""",
        (ticker, filing_date, items, f"{ticker}-{filing_date}-{items}"),
    )


def _seed_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def _seed_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


# ---- Empty portfolio ----

def test_no_positions_empty_report():
    conn = _temp_db()
    r = run_weekly_monitoring(conn, now=NOW)
    assert r.positions_scanned == 0
    assert r.flags == []
    assert not r.has_any_action


# ---- Invalidation reminder ----

def test_invalidation_reminder_for_each_position():
    conn = _temp_db()
    _open(conn, ticker="X")
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    reminders = [f for f in r.flags if f.flag_type == "invalidation_review_needed"]
    assert len(reminders) == 1
    assert reminders[0].ticker == "X"
    assert reminders[0].severity == "info"


def test_no_invalidation_when_thesis_missing():
    conn = _temp_db()
    _open(conn, ticker="X", with_thesis=False)
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    assert not [f for f in r.flags if f.flag_type == "invalidation_review_needed"]


def test_include_info_false_drops_reminders():
    conn = _temp_db()
    _open(conn, ticker="X")
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW, include_info=False)
    reminders = [f for f in r.flags if f.flag_type == "invalidation_review_needed"]
    assert reminders == []


# ---- Red flag cluster ----

def test_toxic_red_flag_raises_critical():
    conn = _temp_db()
    _open(conn, ticker="Z")
    # 5+ flags = toxic
    _seed_event(conn, "Z", "2025-06-01", "4.02")   # restatement
    _seed_event(conn, "Z", "2025-07-01", "4.01")   # auditor change
    _seed_event(conn, "Z", "2025-08-01", "5.02")   # exec dep
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "Z", y, "cfo", 60.0)
        _seed_fund(conn, "Z", y, "net_income", 100.0)      # cfo_ni < 0.85
    _seed_metric(conn, "Z", 2023, "beneish_m_score", 0.5)  # > -1.49
    _seed_fund(conn, "Z", 2020, "accounts_receivable", 50.0)
    _seed_fund(conn, "Z", 2020, "revenue", 365.0)
    _seed_fund(conn, "Z", 2023, "accounts_receivable", 100.0)
    _seed_fund(conn, "Z", 2023, "revenue", 365.0)
    conn.commit()

    r = run_weekly_monitoring(conn, now=NOW)
    clusters = [f for f in r.flags if f.flag_type == "red_flag_cluster"]
    assert len(clusters) == 1
    assert clusters[0].severity == "critical"
    assert clusters[0].details["count"] >= 5


def test_concerning_red_flag_raises_warn():
    conn = _temp_db()
    _open(conn, ticker="Y")
    # 3 flag → concerning. Tek 5.02 p95 altı kaldığı için flag etmiyor;
    # bu yüzden üçüncü flag olarak auditor_change seçildi.
    _seed_event(conn, "Y", "2025-06-01", "4.02")   # restatement
    _seed_event(conn, "Y", "2025-07-01", "4.01")   # auditor change
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "Y", y, "cfo", 60.0)        # cfo_ni 0.6 < 0.85
        _seed_fund(conn, "Y", y, "net_income", 100.0)
    conn.commit()

    r = run_weekly_monitoring(conn, now=NOW)
    clusters = [f for f in r.flags if f.flag_type == "red_flag_cluster"]
    assert len(clusters) == 1
    assert clusters[0].severity == "warn"


def test_clean_portfolio_no_red_cluster():
    conn = _temp_db()
    _open(conn, ticker="X")
    # No events, healthy CFO/NI
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "X", y, "cfo", 120.0)
        _seed_fund(conn, "X", y, "net_income", 100.0)
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    assert not [f for f in r.flags if f.flag_type == "red_flag_cluster"]


# ---- Discontinuity alert ----

def test_restatement_plus_exec_departure_alerts():
    conn = _temp_db()
    _open(conn, ticker="Q")
    _seed_event(conn, "Q", "2026-03-01", "4.02")
    _seed_event(conn, "Q", "2026-03-15", "5.02")
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    alerts = [f for f in r.flags if f.flag_type == "discontinuity_alert"]
    assert len(alerts) == 1
    assert alerts[0].severity == "critical"
    assert "restatement+exec_departure" in alerts[0].details["combos"]


def test_auditor_change_plus_exec_departure_alerts():
    conn = _temp_db()
    _open(conn, ticker="A")
    _seed_event(conn, "A", "2026-02-01", "4.01")
    _seed_event(conn, "A", "2026-03-01", "5.02")
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    alerts = [f for f in r.flags if f.flag_type == "discontinuity_alert"]
    assert len(alerts) == 1
    assert "auditor_change+exec_departure" in alerts[0].details["combos"]


def test_solo_events_no_discontinuity():
    conn = _temp_db()
    _open(conn, ticker="S")
    _seed_event(conn, "S", "2026-03-01", "5.02")   # only exec dep, no combo
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    alerts = [f for f in r.flags if f.flag_type == "discontinuity_alert"]
    assert alerts == []


def test_old_events_outside_window():
    conn = _temp_db()
    _open(conn, ticker="O")
    # 200 days ago — outside 90-day window
    _seed_event(conn, "O", "2025-09-01", "4.02")
    _seed_event(conn, "O", "2025-09-15", "5.02")
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    assert not [f for f in r.flags if f.flag_type == "discontinuity_alert"]


# ---- Fair value reached ----

def test_fair_value_reached_triggers_warn():
    conn = _temp_db()
    _open(conn, ticker="V", price=50.0)
    # DCF = 100, threshold = 90; spot 95 → warn
    _seed_price(conn, "V", "2026-04-16", 95.0)
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    fv = [f for f in r.flags if f.flag_type == "fair_value_reached"]
    assert len(fv) == 1
    assert fv[0].severity == "warn"
    assert fv[0].details["spot"] == 95.0
    assert fv[0].details["fraction_of_dcf"] == pytest.approx(0.95)


def test_fair_value_below_threshold_no_flag():
    conn = _temp_db()
    _open(conn, ticker="U", price=50.0)
    # DCF 100 threshold 90; spot 80 → no flag
    _seed_price(conn, "U", "2026-04-16", 80.0)
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    assert not [f for f in r.flags if f.flag_type == "fair_value_reached"]


def test_fair_value_without_dcf_snapshot_skipped():
    conn = _temp_db()
    # Thesis without DCF
    tid = _make_thesis(conn, ticker="N", dcf_per_share=None)
    open_position(conn, ticker="N", entry_date="2026-04-17",
                   entry_price=50, shares=10, thesis_id=tid)
    _seed_price(conn, "N", "2026-04-16", 95.0)
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    assert not [f for f in r.flags if f.flag_type == "fair_value_reached"]


def test_fair_value_without_price_skipped():
    conn = _temp_db()
    _open(conn, ticker="P", price=50.0)
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    assert not [f for f in r.flags if f.flag_type == "fair_value_reached"]


# ---- Report aggregation ----

def test_report_groups_critical_warn_info():
    conn = _temp_db()
    _open(conn, ticker="X", price=50.0)
    _seed_price(conn, "X", "2026-04-16", 95.0)   # fair_value warn
    _seed_event(conn, "X", "2026-03-01", "4.02")
    _seed_event(conn, "X", "2026-03-15", "5.02")  # discontinuity critical
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    assert len(r.critical) >= 1
    assert len(r.warnings) >= 1
    assert len(r.infos) >= 1
    assert r.has_any_action


def test_flags_for_ticker_helper():
    conn = _temp_db()
    _open(conn, ticker="A")
    _open(conn, ticker="B")
    conn.commit()
    r = run_weekly_monitoring(conn, now=NOW)
    a_flags = r.flags_for("A")
    b_flags = r.flags_for("B")
    assert all(f.ticker == "A" for f in a_flags)
    assert all(f.ticker == "B" for f in b_flags)


def test_flag_types_constants_all_used():
    """FLAG_TYPES listesi yazılan tüm check'leri karşılıyor."""
    expected = {
        "invalidation_review_needed", "red_flag_cluster",
        "discontinuity_alert", "fair_value_reached",
        "margin_of_safety_recovered",
    }
    assert set(FLAG_TYPES) == expected


def test_fair_value_threshold_spec():
    """Spec Layer 4d #2: %90 eşik."""
    assert FAIR_VALUE_TRIM_THRESHOLD == 0.90
