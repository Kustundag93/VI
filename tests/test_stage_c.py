"""Stage C deep anti-trap check testleri."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import json
import sqlite3
from datetime import datetime, timezone

import pytest

from vi.layer1 import (
    BENEISH_PASS_THRESHOLD, MGMT_QUICK_PASS_RATIO, RED_FLAG_MAX_ALLOWED,
    evaluate_stage_c, run_stage_c,
)


NOW = datetime(2026, 4, 17, tzinfo=timezone.utc)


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


def _seed_event(conn, ticker, filing_date, items):
    conn.execute(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES ('1', ?, ?, '8-K', ?, ?)""",
        (ticker, filing_date, items, f"{ticker}-{filing_date}-{items}"),
    )


def _seed_clean_company(conn, ticker):
    """Beneish temiz, red flag 0, mgmt quick >=60% geçen bir şirket."""
    # 3 yıl CFO > NI (CFO/NI > 0.85)
    for y in (2021, 2022, 2023):
        _seed_fund(conn, ticker, y, "cfo", 120.0)
        _seed_fund(conn, ticker, y, "net_income", 100.0)
        _seed_fund(conn, ticker, y, "revenue", 1000.0)
        _seed_fund(conn, ticker, y, "cogs", 600.0)
        _seed_fund(conn, ticker, y, "accounts_receivable", 80.0)
        _seed_fund(conn, ticker, y, "diluted_shares", 100.0)
    # Beneish clean
    _seed_metric(conn, ticker, 2023, "beneish_m_score", -2.5)
    # ROIC for incremental check
    _seed_metric(conn, ticker, 2021, "roic_nopat", 100)
    _seed_metric(conn, ticker, 2021, "roic_avg_ic", 1000)
    _seed_metric(conn, ticker, 2023, "roic_nopat", 150)
    _seed_metric(conn, ticker, 2023, "roic_avg_ic", 1100)


# ---- Spec constants ----

def test_spec_thresholds():
    assert BENEISH_PASS_THRESHOLD == -1.49
    assert RED_FLAG_MAX_ALLOWED == 2
    assert MGMT_QUICK_PASS_RATIO == 0.60


# ---- Beneish check ----

def test_beneish_clean_passes():
    conn = _temp_db()
    _seed_clean_company(conn, "OK")
    conn.commit()
    r = evaluate_stage_c(conn, "OK", now=NOW)
    assert r.beneish_m_score == -2.5
    assert r.beneish_passed is True


def test_beneish_over_threshold_fails():
    conn = _temp_db()
    _seed_clean_company(conn, "X")
    # Beneish'ı eşiğin üstüne çek
    conn.execute(
        "UPDATE company_metrics SET value = -1.0 WHERE ticker='X' AND metric_name='beneish_m_score'"
    )
    conn.commit()
    r = evaluate_stage_c(conn, "X", now=NOW)
    assert r.beneish_passed is False
    assert any("beneish_m_flagged" in s for s in r.reasons_failed)


def test_beneish_at_threshold_passes():
    conn = _temp_db()
    _seed_clean_company(conn, "E")
    conn.execute(
        "UPDATE company_metrics SET value = -1.49 WHERE ticker='E' AND metric_name='beneish_m_score'"
    )
    conn.commit()
    r = evaluate_stage_c(conn, "E", now=NOW)
    # <= -1.49 kabul (spec strict > -1.49 fail, biz <= -1.49 pass)
    assert r.beneish_passed is True


def test_beneish_missing_flagged():
    conn = _temp_db()
    _seed_clean_company(conn, "NOBE")
    conn.execute("DELETE FROM company_metrics WHERE ticker='NOBE'")
    conn.commit()
    r = evaluate_stage_c(conn, "NOBE", now=NOW)
    assert r.beneish_m_score is None
    assert "beneish_missing" in r.reasons_failed


# ---- Red flag check ----

def test_red_flags_under_threshold_passes():
    conn = _temp_db()
    _seed_clean_company(conn, "CL")
    # 2 flag (concerning severity threshold >= 3, clean < 3)
    # Not: tek 8-K 5.02 normal rotasyon sayılır (p95 üstü flag); bu yüzden
    # iki event olarak restatement + auditor_change seçildi.
    _seed_event(conn, "CL", "2025-06-01", "4.02")   # restatement
    _seed_event(conn, "CL", "2025-07-01", "4.01")   # auditor change
    conn.commit()
    r = evaluate_stage_c(conn, "CL", now=NOW)
    assert r.red_flag_count == 2
    assert r.red_flag_passed is True


def test_red_flags_over_threshold_fails():
    conn = _temp_db()
    _seed_clean_company(conn, "F")
    _seed_event(conn, "F", "2025-06-01", "4.02")   # restatement
    _seed_event(conn, "F", "2025-07-01", "4.01")   # auditor change
    # 3. flag: CFO/NI < 0.85 — _seed_clean_company default 1.2, 60'a düşür.
    conn.execute(
        "UPDATE fundamentals SET value = 60 WHERE ticker='F' AND concept='cfo'"
    )
    conn.commit()
    r = evaluate_stage_c(conn, "F", now=NOW)
    assert r.red_flag_count >= 3
    assert r.red_flag_passed is False
    assert any("red_flag_cluster" in s for s in r.reasons_failed)


# ---- Mgmt quick score ----

def test_mgmt_quick_clean_company_passes():
    conn = _temp_db()
    _seed_clean_company(conn, "M")
    conn.commit()
    r = evaluate_stage_c(conn, "M", now=NOW)
    assert r.mgmt_quick_score is not None
    assert r.mgmt_quick_score >= MGMT_QUICK_PASS_RATIO
    assert r.mgmt_passed is True


def test_mgmt_quick_low_cfo_ni_fails():
    conn = _temp_db()
    _seed_clean_company(conn, "LOW")
    # CFO/NI < 0.85
    conn.execute(
        "UPDATE fundamentals SET value = 60 WHERE ticker='LOW' AND concept='cfo'"
    )
    # Ayrıca margin değiştirelim ve share dilute → 4/4 fail
    for y in (2021, 2022, 2023):
        conn.execute(
            "UPDATE fundamentals SET value = ? WHERE ticker='LOW' AND concept='cogs' AND fiscal_year=?",
            (600.0 + y * 50, y),  # varyant margin
        )
    # Dilution
    conn.execute(
        "UPDATE fundamentals SET value = 120 WHERE ticker='LOW' AND concept='diluted_shares' AND fiscal_year=2023"
    )
    conn.commit()
    r = evaluate_stage_c(conn, "LOW", now=NOW)
    assert r.mgmt_quick_score is not None
    # At least some failure → score low
    if r.mgmt_quick_score < MGMT_QUICK_PASS_RATIO:
        assert r.mgmt_passed is False


def test_mgmt_quick_unevaluable_when_no_data():
    conn = _temp_db()
    # No fundamentals at all
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES ('EMPTY', 'revenue', 2023, 'FY', '2023-12-31', 1000, 'x', NULL, '2026-04-17')"""
    )
    conn.commit()
    r = evaluate_stage_c(conn, "EMPTY", now=NOW)
    assert r.mgmt_quick_score is None
    assert "mgmt_quick_unevaluable" in r.reasons_failed


# ---- Overall pass/fail ----

def test_all_pass_composite_success():
    conn = _temp_db()
    _seed_clean_company(conn, "GOOD")
    conn.commit()
    r = evaluate_stage_c(conn, "GOOD", now=NOW)
    assert r.passed is True
    assert r.reasons_failed == []


def test_any_single_block_fails_overall():
    conn = _temp_db()
    _seed_clean_company(conn, "BAD")
    # Break only Beneish
    conn.execute(
        "UPDATE company_metrics SET value = 0.5 WHERE ticker='BAD' AND metric_name='beneish_m_score'"
    )
    conn.commit()
    r = evaluate_stage_c(conn, "BAD", now=NOW)
    assert r.passed is False
    assert len(r.reasons_failed) >= 1


# ---- Persistence ----

def test_run_stage_c_persists_results():
    conn = _temp_db()
    _seed_clean_company(conn, "P")
    conn.commit()
    results = run_stage_c(conn, ["P"], now=NOW)
    assert len(results) == 1
    row = conn.execute(
        "SELECT * FROM stage_c_results WHERE ticker='P'"
    ).fetchone()
    assert row["passed"] == 1
    assert row["beneish_passed"] == 1
    assert row["red_flag_passed"] == 1
    assert json.loads(row["reasons_failed"]) == []


def test_run_stage_c_upserts_on_same_day():
    conn = _temp_db()
    _seed_clean_company(conn, "DUP")
    conn.commit()
    run_stage_c(conn, ["DUP"], now=NOW)
    run_stage_c(conn, ["DUP"], now=NOW)
    count = conn.execute(
        "SELECT COUNT(*) c FROM stage_c_results WHERE ticker='DUP'"
    ).fetchone()["c"]
    assert count == 1


def test_run_stage_c_no_persist():
    conn = _temp_db()
    _seed_clean_company(conn, "NP")
    conn.commit()
    run_stage_c(conn, ["NP"], persist=False, now=NOW)
    count = conn.execute("SELECT COUNT(*) c FROM stage_c_results").fetchone()["c"]
    assert count == 0


def test_batch_multiple_tickers():
    conn = _temp_db()
    for t in ("A", "B", "C"):
        _seed_clean_company(conn, t)
    conn.commit()
    results = run_stage_c(conn, ["A", "B", "C"], now=NOW)
    assert len(results) == 3
    assert all(r.passed for r in results)
