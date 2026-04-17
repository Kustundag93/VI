"""Dashboard HTML renderer testleri."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from vi.audit import log_decision, persist_weekly_report
from vi.dashboard import render_dashboard
from vi.db.schema import SCHEMA_SQL
from vi.monitoring.weekly import MonitoringFlag, MonitoringReport
from vi.portfolio import open_position, set_starting_capital


NOW = datetime(2026, 4, 17, tzinfo=timezone.utc)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _seed_company(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, '1', ?, 'Sub', NULL, 'US', '2000-01-01', 'active')""",
        (ticker, f"{ticker}.Co", sector),
    )


# ---- Empty portfolio ----

def test_empty_portfolio_produces_valid_html():
    conn = _temp_db()
    html = render_dashboard(conn, now=NOW)
    assert "<!DOCTYPE html>" in html
    assert "VI Dashboard" in html
    assert "Portfolio Summary" in html
    assert "No open positions" in html


def test_empty_portfolio_shows_starting_capital():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    html = render_dashboard(conn, now=NOW)
    assert "$50,000" in html


# ---- Open positions rendering ----

def test_open_positions_in_html():
    conn = _temp_db()
    set_starting_capital(conn, 50_000)
    _seed_company(conn, "AAPL")
    open_position(conn, ticker="AAPL", entry_date="2026-01-15",
                   entry_price=150, shares=10)
    conn.commit()
    html = render_dashboard(conn, now=NOW, current_prices={"AAPL": 200})
    assert "AAPL" in html
    assert "Information Technology" in html


def test_profitable_position_shows_green_pnl():
    conn = _temp_db()
    _seed_company(conn, "X")
    open_position(conn, ticker="X", entry_date="2026-01-15",
                   entry_price=100, shares=10)
    conn.commit()
    html = render_dashboard(conn, now=NOW, current_prices={"X": 150})
    # Pozitif P&L sınıfı
    assert "pnl-pos" in html


def test_losing_position_shows_red_pnl():
    conn = _temp_db()
    _seed_company(conn, "Y")
    open_position(conn, ticker="Y", entry_date="2026-01-15",
                   entry_price=100, shares=10)
    conn.commit()
    html = render_dashboard(conn, now=NOW, current_prices={"Y": 80})
    assert "pnl-neg" in html


# ---- Sector exposure ----

def test_sector_exposure_over_30pct_flagged():
    conn = _temp_db()
    set_starting_capital(conn, 10_000)
    _seed_company(conn, "A", sector="Information Technology")
    _seed_company(conn, "B", sector="Information Technology")
    # IT = $8K out of $10K = 80% (way over 30%)
    open_position(conn, ticker="A", entry_date="2026-01-15",
                   entry_price=100, shares=40)   # $4K
    open_position(conn, ticker="B", entry_date="2026-01-15",
                   entry_price=100, shares=40)   # $4K
    conn.commit()
    html = render_dashboard(conn, now=NOW, current_prices={"A": 100, "B": 100})
    assert "Over 30%" in html


# ---- Monitoring flags ----

def test_monitoring_flags_in_html():
    conn = _temp_db()
    report = MonitoringReport(
        as_of_date="2026-04-15", positions_scanned=1,
        flags=[
            MonitoringFlag(
                position_id=1, ticker="AAPL",
                flag_type="fair_value_reached",
                severity="warn",
                message="Spot 95% of DCF",
                details={},
            ),
        ],
    )
    persist_weekly_report(conn, report)
    html = render_dashboard(conn, now=NOW)
    assert "fair_value_reached" in html
    assert "sev-warn" in html


def test_critical_flag_shown_as_critical():
    conn = _temp_db()
    report = MonitoringReport(
        as_of_date="2026-04-15", positions_scanned=1,
        flags=[
            MonitoringFlag(
                position_id=1, ticker="X",
                flag_type="discontinuity_alert",
                severity="critical", message="combo", details={},
            ),
        ],
    )
    persist_weekly_report(conn, report)
    html = render_dashboard(conn, now=NOW)
    assert "sev-critical" in html


# ---- Decision log ----

def test_decision_log_shown():
    conn = _temp_db()
    log_decision(
        conn, ticker="AAPL", decision="passed",
        layer_reached="layer3",
        rationale="No MoS + no catalyst",
    )
    html = render_dashboard(conn, now=NOW)
    assert "passed" in html
    assert "AAPL" in html
    assert "No MoS" in html


def test_opened_decision_green_badge():
    conn = _temp_db()
    log_decision(conn, ticker="X", decision="opened", layer_reached="checklist")
    html = render_dashboard(conn, now=NOW)
    # 'opened' maps to sev-good class
    assert "sev-good" in html


# ---- HTML escape safety ----

def test_html_escape_in_rationale():
    conn = _temp_db()
    log_decision(
        conn, ticker="X", decision="passed",
        rationale="<script>alert('xss')</script>",
    )
    html = render_dashboard(conn, now=NOW)
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html


# ---- Output to file ----

def test_writes_to_output_path(tmp_path: Path):
    conn = _temp_db()
    out = tmp_path / "dashboard.html"
    html = render_dashboard(conn, output_path=out, now=NOW)
    assert out.exists()
    content = out.read_text(encoding="utf-8")
    assert content == html
    assert "<!DOCTYPE html>" in content


def test_creates_parent_dir(tmp_path: Path):
    conn = _temp_db()
    out = tmp_path / "reports" / "sub" / "dashboard.html"
    render_dashboard(conn, output_path=out)
    assert out.exists()


# ---- Data freshness ----

def test_freshness_section_with_refresh_log():
    conn = _temp_db()
    # Seed a refresh_log entry
    conn.execute(
        """INSERT INTO refresh_log (dataset, started_at, finished_at, status, records_updated)
           VALUES ('fred', '2026-04-17T09:00:00+00:00', '2026-04-17T09:00:01+00:00', 'success', 100)"""
    )
    conn.commit()
    html = render_dashboard(conn, now=NOW)
    assert "Data Freshness" in html
    assert "fred" in html
    assert "success" in html


def test_freshness_empty_shows_placeholder():
    conn = _temp_db()
    html = render_dashboard(conn, now=NOW)
    assert "No refresh_log" in html
