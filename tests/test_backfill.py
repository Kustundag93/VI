"""Backfill orchestrator testleri — collectors mocklanır."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import sqlite3
from unittest.mock import patch

import pytest

from vi.pipeline import BackfillConfig, run_full_backfill


def _seed_company(conn, ticker="AAPL", cik="320193"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, ?, 'Information Technology', 'HW', NULL, 'US', '2000-01-01', 'active')""",
        (ticker, f"{ticker}.Co", cik),
    )


def _all_mock_steps_disabled():
    """Returns a config with all network-requiring steps skipped."""
    return BackfillConfig(
        skip_universe=True,
        skip_companyfacts=True,
        skip_prices=True,
    )


# ---- Skip logic ----

def test_all_skip_returns_skipped_steps():
    conn = _temp_db()
    config = BackfillConfig(
        skip_universe=True, skip_companyfacts=True, skip_prices=True,
        skip_splits=True, skip_betas=True, skip_metrics=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )
    report = run_full_backfill(conn, config)
    assert len(report.steps) == 9
    assert all(s.status == "skipped" for s in report.steps)
    assert report.all_successful


def test_skipped_step_has_zero_duration():
    conn = _temp_db()
    config = BackfillConfig(skip_universe=True, skip_companyfacts=True,
                             skip_prices=True, skip_splits=True, skip_betas=True, skip_metrics=True,
                             skip_stage_a=True, skip_stage_b=True, skip_stage_c=True)
    report = run_full_backfill(conn, config)
    for s in report.steps:
        assert s.duration_sec == 0


# ---- Metrics + Stage runs on existing data ----

def test_metrics_step_runs_on_existing_data():
    """fundamentals seeded → metrics step should run (no network)."""
    conn = _temp_db()
    _seed_company(conn)
    # Seed 3 yıllık minimum fundamentals
    for y in (2021, 2022, 2023):
        for concept, val in [
            ("revenue", 1000), ("cogs", 600), ("net_income", 100),
            ("cfo", 120), ("total_assets", 2000), ("diluted_shares", 100),
            ("long_term_debt", 200), ("current_assets", 500),
            ("current_liabilities", 300), ("ebit", 200),
            ("cash_and_equivalents", 100), ("short_term_debt", 50),
            ("total_equity", 800), ("goodwill", 0),
            ("intangibles_ex_goodwill", 0), ("tax_expense", 36),
            ("pretax_income", 180),
            ("accounts_receivable", 100), ("ppe_net", 500),
            ("long_term_securities", 0), ("depreciation_amortization", 30),
            ("sga", 150), ("income_from_continuing_operations", 100),
        ]:
            conn.execute(
                """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                             period_end_date, value, source_tag, filing_accession, last_refreshed)
                   VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
                ("AAPL", concept, y, f"{y}-12-31", val),
            )
    conn.commit()

    config = BackfillConfig(
        tickers=["AAPL"],
        skip_universe=True, skip_companyfacts=True, skip_prices=True,
        skip_splits=True, skip_betas=True,   # network call; test ortamı izole
        # Stage A/B/C ran but may have no data to evaluate
    )
    report = run_full_backfill(conn, config)

    metrics_step = report.get("metrics")
    assert metrics_step.status == "success"
    assert metrics_step.records > 0

    stage_a_step = report.get("stage_a")
    assert stage_a_step.status == "success"


# ---- Freshness guard ----

def test_fresh_step_is_skipped():
    conn = _temp_db()
    # Seed a recent successful refresh_log entry for 'universe'
    from datetime import datetime, timezone
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        """INSERT INTO refresh_log (dataset, started_at, finished_at, status, records_updated)
           VALUES ('universe', ?, ?, 'success', 500)""",
        (now_iso, now_iso),
    )
    conn.commit()

    config = BackfillConfig(
        skip_companyfacts=True, skip_prices=True, skip_metrics=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )
    report = run_full_backfill(conn, config)
    universe_step = report.get("universe")
    assert universe_step.status == "skipped"
    assert universe_step.extra.get("reason") == "fresh"


def test_force_refresh_bypasses_freshness():
    """Force bayrağıyla fresh olsa bile run edilir (ama burada mock ederiz)."""
    conn = _temp_db()
    from datetime import datetime, timezone
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        """INSERT INTO refresh_log (dataset, started_at, finished_at, status, records_updated)
           VALUES ('universe', ?, ?, 'success', 500)""",
        (now_iso, now_iso),
    )
    conn.commit()

    config = BackfillConfig(
        force_refresh=True,
        skip_companyfacts=True, skip_prices=True, skip_metrics=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )

    # Mock refresh_universe to avoid network
    with patch("vi.collectors.universe.refresh_universe") as mock_refresh:
        from vi.collectors.universe import UniverseDiff
        mock_refresh.return_value = UniverseDiff(added=[], removed=[])
        report = run_full_backfill(conn, config)

    # With force, even fresh, universe step should run (not 'fresh' skip)
    uni = report.get("universe")
    assert uni.status == "success"
    assert mock_refresh.called


# ---- Per-step mocking (network isolation) ----

def test_companyfacts_step_gracefully_handles_no_tickers():
    conn = _temp_db()
    config = BackfillConfig(
        skip_universe=True, skip_prices=True, skip_metrics=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )
    report = run_full_backfill(conn, config)
    cf = report.get("companyfacts")
    assert cf.status == "failed"   # no tickers
    assert "No target tickers" in (cf.error or "")


def test_progress_callback_invoked_for_each_step():
    conn = _temp_db()
    config = BackfillConfig(
        skip_universe=True, skip_companyfacts=True, skip_prices=True,
        skip_splits=True, skip_betas=True, skip_metrics=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )
    calls = []
    def progress(result):
        calls.append(result.name)
    run_full_backfill(conn, config, progress=progress)
    assert calls == [
        "universe", "companyfacts", "prices", "splits", "betas", "metrics",
        "stage_a", "stage_b", "stage_c",
    ]


def test_report_structure():
    conn = _temp_db()
    config = BackfillConfig(
        skip_universe=True, skip_companyfacts=True, skip_prices=True,
        skip_splits=True, skip_betas=True, skip_metrics=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )
    report = run_full_backfill(conn, config)
    assert report.started_at
    assert report.finished_at
    assert report.total_duration_sec >= 0
    assert len(report.steps) == 9
    assert report.all_successful
    assert report.failed_steps == []


def test_tickers_subset_respected_in_metrics_step():
    """Metrics step tickers parametresini görüyor mu."""
    conn = _temp_db()
    _seed_company(conn, "AAPL")
    _seed_company(conn, "MSFT", cik="789019")
    conn.commit()

    # Mock process_ticker to see which tickers are called
    config = BackfillConfig(
        tickers=["AAPL"],   # only AAPL
        skip_universe=True, skip_companyfacts=True, skip_prices=True,
        skip_splits=True, skip_betas=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )
    called = []
    def fake_process_ticker(conn, ticker, *args, **kwargs):
        called.append(ticker)
        return 0

    with patch("vi.metrics.runner.process_ticker", side_effect=fake_process_ticker):
        run_full_backfill(conn, config)

    assert called == ["AAPL"]


# ---- Failure tolerance ----

def test_universe_failure_does_not_stop_pipeline():
    conn = _temp_db()
    config = BackfillConfig(
        force_refresh=True,
        skip_companyfacts=True, skip_prices=True,
        skip_splits=True, skip_betas=True, skip_metrics=True,
        skip_stage_a=True, skip_stage_b=True, skip_stage_c=True,
    )
    with patch(
        "vi.collectors.universe.refresh_universe",
        side_effect=RuntimeError("network down"),
    ):
        report = run_full_backfill(conn, config)

    uni = report.get("universe")
    assert uni.status == "failed"
    assert "network down" in (uni.error or "")
    # Remaining steps still executed (all skipped per config)
    assert len(report.steps) == 9
