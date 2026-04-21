"""Data Quality Gate testleri — compute_completeness + collector observability."""
from __future__ import annotations

import sqlite3

import pytest

from vi.data_quality import (
    collector_run, compute_completeness, get_completeness, is_ready,
    record_collector_run,
)
from vi.db import SCHEMA_SQL


# ---- Fixtures (test_stage_a ile paralel pattern) --------------------------

def _fresh_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_company(conn, ticker, sector="Information Technology", status="active",
                    damodaran_industry="Computers/Peripherals"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (ticker, ticker + " Co", "1", sector, "Sub", damodaran_industry, "US",
         "2000-01-01", status),
    )


def _insert_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


def _insert_fundamental(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def _insert_wacc(conn, industry, value, as_of="2026-01-09"):
    conn.execute(
        """INSERT INTO damodaran_datasets
           (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('wacc', ?, 'Cost of Capital', ?, ?, 'wacc.xls')""",
        (industry, value, as_of),
    )


def _seed_ready(conn, ticker="RDY"):
    _insert_company(conn, ticker)
    _insert_wacc(conn, "Computers/Peripherals", 0.08)
    for year in (2021, 2022, 2023):
        _insert_metric(conn, ticker, year, "piotroski_fscore", 8.0)
        _insert_metric(conn, ticker, year, "roic_classical", 0.15)
        _insert_fundamental(conn, ticker, year, "cfo", 110.0)
        _insert_fundamental(conn, ticker, year, "net_income", 100.0)
    conn.commit()


# ---- compute_completeness -------------------------------------------------

def test_ready_when_all_data_present():
    conn = _fresh_db()
    _seed_ready(conn, "AAA")
    r = compute_completeness(conn, "AAA", "stage_a")
    assert r.status == "ready"
    assert r.present_count == r.required_count == 6
    assert r.missing_fields == []


def test_incomplete_when_roic_missing_middle_year():
    """Gerçek dünya: GOOGL gibi 2023 ROIC yok."""
    conn = _fresh_db()
    _seed_ready(conn, "GAP")
    conn.execute(
        """DELETE FROM company_metrics
           WHERE ticker='GAP' AND metric_name='roic_classical' AND fiscal_year=2022"""
    )
    r = compute_completeness(conn, "GAP", "stage_a")
    assert r.status == "incomplete"
    assert any("roic_3y" in m and "2022" in m for m in r.missing_fields)


def test_incomplete_when_roic_fully_missing():
    """Gerçek dünya: META gibi hiç ROIC hesaplanmamış."""
    conn = _fresh_db()
    _seed_ready(conn, "NOR")
    conn.execute("DELETE FROM company_metrics WHERE ticker='NOR' AND metric_name='roic_classical'")
    r = compute_completeness(conn, "NOR", "stage_a")
    assert r.status == "incomplete"
    assert any("roic_3y" in m for m in r.missing_fields)


def test_incomplete_when_fundamentals_missing():
    conn = _fresh_db()
    _seed_ready(conn, "NOF")
    conn.execute("DELETE FROM fundamentals WHERE ticker='NOF' AND concept='cfo'")
    r = compute_completeness(conn, "NOF", "stage_a")
    assert r.status == "incomplete"
    assert any("cfo_3y" in m for m in r.missing_fields)


def test_sector_wacc_missing_is_soft_warning_not_hard():
    """Damodaran yoksa fallback var → soft warning, ready kalır."""
    conn = _fresh_db()
    _seed_ready(conn, "NOW")
    conn.execute("DELETE FROM damodaran_datasets WHERE industry_name='Computers/Peripherals'")
    r = compute_completeness(conn, "NOW", "stage_a")
    assert r.status == "ready"  # hard değil
    assert any("sector_wacc" in w for w in r.warnings)


def test_company_not_found_incomplete():
    conn = _fresh_db()
    r = compute_completeness(conn, "GHOST", "stage_a")
    assert r.status == "incomplete"
    assert any("company_record" in m for m in r.missing_fields)


def test_inactive_company_incomplete():
    conn = _fresh_db()
    _insert_company(conn, "DEAD", status="removed")
    conn.commit()
    r = compute_completeness(conn, "DEAD", "stage_a")
    assert r.status == "incomplete"


def test_unknown_scope_raises():
    conn = _fresh_db()
    with pytest.raises(ValueError):
        compute_completeness(conn, "AAA", "not_a_scope")


# ---- is_ready / get_completeness persistence ------------------------------

def test_is_ready_computes_on_miss_and_caches():
    conn = _fresh_db()
    _seed_ready(conn, "CCH")
    # İlk çağrı hesaplayıp yazmalı
    assert is_ready(conn, "CCH", "stage_a") is True
    cached = get_completeness(conn, "CCH", "stage_a")
    assert cached is not None
    assert cached.status == "ready"


def test_get_completeness_none_if_never_computed():
    conn = _fresh_db()
    assert get_completeness(conn, "XXX", "stage_a") is None


# ---- collector observability ---------------------------------------------

def test_record_collector_run_inserts_row():
    conn = _fresh_db()
    run_id = record_collector_run(
        conn, "sec_edgar_companyfacts", "success",
        ticker="AAA", records_written=42,
    )
    assert run_id > 0
    row = conn.execute("SELECT * FROM collector_runs WHERE run_id=?", (run_id,)).fetchone()
    assert row["status"] == "success"
    assert row["records_written"] == 42
    assert row["ticker"] == "AAA"


def test_collector_run_context_success():
    conn = _fresh_db()
    with collector_run(conn, "sec_edgar", ticker="AAA") as h:
        h.set_records(10)
        h.add_context(endpoint="companyfacts")
    row = conn.execute(
        "SELECT status, records_written, context FROM collector_runs WHERE ticker='AAA'"
    ).fetchone()
    assert row["status"] == "success"
    assert row["records_written"] == 10
    assert "companyfacts" in row["context"]


def test_collector_run_context_failure_reraises_and_logs():
    conn = _fresh_db()
    with pytest.raises(RuntimeError):
        with collector_run(conn, "sec_edgar", ticker="BBB") as h:
            h.set_records(3)
            raise RuntimeError("http 429")
    row = conn.execute(
        "SELECT status, error_message, records_written FROM collector_runs WHERE ticker='BBB'"
    ).fetchone()
    assert row["status"] == "failed"
    assert "http 429" in row["error_message"]
    assert row["records_written"] == 3  # partial records still recorded


def test_collector_run_mark_partial():
    conn = _fresh_db()
    with collector_run(conn, "sec_edgar", ticker="CCC") as h:
        h.set_records(5)
        h.mark_partial("2 years missing")
    row = conn.execute(
        "SELECT status, context FROM collector_runs WHERE ticker='CCC'"
    ).fetchone()
    assert row["status"] == "partial"
    assert "2 years missing" in row["context"]


def test_collector_run_mark_skipped():
    conn = _fresh_db()
    with collector_run(conn, "sec_edgar", ticker="DDD") as h:
        h.mark_skipped("cache hit")
    row = conn.execute("SELECT status FROM collector_runs WHERE ticker='DDD'").fetchone()
    assert row["status"] == "skipped"
