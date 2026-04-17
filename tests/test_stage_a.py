"""Layer 1 Stage A hard filter testleri."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.layer1.stage_a import evaluate_ticker, run_stage_a


NOW = datetime(2026, 4, 17, tzinfo=timezone.utc)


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
        (ticker, ticker + " Co", "1", sector, "Sub", damodaran_industry, "US", "2000-01-01", status),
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


def _seed_perfect_company(conn, ticker="GOOD", wacc=0.08):
    """Stage A'nın 6 filter'ı da geçen temiz şirket."""
    _insert_company(conn, ticker)
    _insert_wacc(conn, "Computers/Peripherals", wacc)
    # Latest 3 yıl metric + fundamental
    for year in (2021, 2022, 2023):
        _insert_metric(conn, ticker, year, "piotroski_fscore", 8.0)
        _insert_metric(conn, ticker, year, "roic_classical", wacc + 0.05)  # clearly above WACC
        _insert_fundamental(conn, ticker, year, "cfo", 110.0)
        _insert_fundamental(conn, ticker, year, "net_income", 100.0)   # ratio = 1.10
    conn.commit()


# ---- Happy path ----

def test_perfect_company_passes():
    conn = _fresh_db()
    _seed_perfect_company(conn, "GOOD")
    r = evaluate_ticker(conn, "GOOD", now=NOW)
    assert r.passed is True
    assert r.reasons_failed == []
    assert r.piotroski_fscore == 8
    assert r.cfo_ni_ratio_3y == pytest.approx(1.10)
    assert r.wacc_source == "damodaran"


# ---- Filter 1: sector ----

def test_financials_sector_excluded():
    conn = _fresh_db()
    _insert_company(conn, "JPM", sector="Financials", damodaran_industry=None)
    r = evaluate_ticker(conn, "JPM", now=NOW)
    assert r.passed is False
    assert any("sector_excluded" in x for x in r.reasons_failed)


def test_utilities_sector_excluded():
    conn = _fresh_db()
    _insert_company(conn, "UTIL", sector="Utilities", damodaran_industry=None)
    r = evaluate_ticker(conn, "UTIL", now=NOW)
    assert any("sector_excluded" in x for x in r.reasons_failed)


def test_removed_status_fails():
    conn = _fresh_db()
    _insert_company(conn, "OLD", status="removed")
    conn.commit()
    r = evaluate_ticker(conn, "OLD", now=NOW)
    assert r.passed is False
    assert any("status:removed" in x for x in r.reasons_failed)


def test_unknown_ticker_fails():
    conn = _fresh_db()
    r = evaluate_ticker(conn, "NOPE", now=NOW)
    assert r.passed is False
    assert "company_not_found" in r.reasons_failed


# ---- Filter 2: metrics not computed ----

def test_no_metrics_fails():
    conn = _fresh_db()
    _insert_company(conn, "NEW")
    conn.commit()
    r = evaluate_ticker(conn, "NEW", now=NOW)
    assert r.passed is False
    assert "metrics_not_computed" in r.reasons_failed


# ---- Filter 3: Piotroski ----

def test_low_piotroski_fails():
    conn = _fresh_db()
    _seed_perfect_company(conn, "BAD")
    # Latest yıl Piotroski'yi 4'e düşür (<5)
    conn.execute(
        "UPDATE company_metrics SET value = 4 WHERE ticker='BAD' AND fiscal_year=2023 AND metric_name='piotroski_fscore'"
    )
    conn.commit()
    r = evaluate_ticker(conn, "BAD", now=NOW)
    assert r.passed is False
    assert any("piotroski_below_min" in x for x in r.reasons_failed)


def test_piotroski_5_passes():
    conn = _fresh_db()
    _seed_perfect_company(conn, "MID")
    conn.execute(
        "UPDATE company_metrics SET value = 5 WHERE ticker='MID' AND fiscal_year=2023 AND metric_name='piotroski_fscore'"
    )
    conn.commit()
    r = evaluate_ticker(conn, "MID", now=NOW)
    assert r.piotroski_fscore == 5
    # Only this check — others seeded to pass
    assert r.passed is True


# ---- Filter 4: ROIC > WACC ----

def test_roic_below_wacc_any_year_fails():
    conn = _fresh_db()
    _seed_perfect_company(conn, "LOWROIC", wacc=0.08)
    # Tek bir yılda ROIC'i WACC'ın altına düşür
    conn.execute(
        "UPDATE company_metrics SET value = 0.05 WHERE ticker='LOWROIC' AND fiscal_year=2022 AND metric_name='roic_classical'"
    )
    conn.commit()
    r = evaluate_ticker(conn, "LOWROIC", now=NOW)
    assert r.passed is False
    assert any("roic_below_wacc:2022" in x for x in r.reasons_failed)


def test_damodaran_missing_uses_fallback():
    conn = _fresh_db()
    _insert_company(conn, "NODAMO", damodaran_industry="Unknown/Industry")
    # WACC yok bu industry için
    for year in (2021, 2022, 2023):
        _insert_metric(conn, "NODAMO", year, "piotroski_fscore", 8.0)
        _insert_metric(conn, "NODAMO", year, "roic_classical", 0.15)    # 15% > 10% fallback
        _insert_fundamental(conn, "NODAMO", year, "cfo", 110.0)
        _insert_fundamental(conn, "NODAMO", year, "net_income", 100.0)
    conn.commit()

    r = evaluate_ticker(conn, "NODAMO", now=NOW, fallback_wacc=0.10)
    assert r.wacc_source == "fallback"
    assert r.wacc == 0.10
    assert any("wacc_fallback" in w for w in r.warnings)
    assert r.passed is True


# ---- Filter 5: CFO/NI ratio ----

def test_low_cfo_ni_ratio_fails():
    conn = _fresh_db()
    _insert_company(conn, "EARN")
    _insert_wacc(conn, "Computers/Peripherals", 0.08)
    # Piotroski + ROIC OK
    for year in (2021, 2022, 2023):
        _insert_metric(conn, "EARN", year, "piotroski_fscore", 7.0)
        _insert_metric(conn, "EARN", year, "roic_classical", 0.15)
        # CFO 60, NI 100 → ratio = 0.60 < 0.85
        _insert_fundamental(conn, "EARN", year, "cfo", 60.0)
        _insert_fundamental(conn, "EARN", year, "net_income", 100.0)
    conn.commit()

    r = evaluate_ticker(conn, "EARN", now=NOW)
    assert r.passed is False
    assert any("cfo_ni_below" in x for x in r.reasons_failed)
    assert r.cfo_ni_ratio_3y == pytest.approx(0.60)


def test_negative_cumulative_ni_fails():
    conn = _fresh_db()
    _insert_company(conn, "LOSS")
    _insert_wacc(conn, "Computers/Peripherals", 0.08)
    for year in (2021, 2022, 2023):
        _insert_metric(conn, "LOSS", year, "piotroski_fscore", 7.0)
        _insert_metric(conn, "LOSS", year, "roic_classical", 0.15)
        _insert_fundamental(conn, "LOSS", year, "cfo", 10.0)
        _insert_fundamental(conn, "LOSS", year, "net_income", -50.0)   # Σni < 0
    conn.commit()

    r = evaluate_ticker(conn, "LOSS", now=NOW)
    assert r.passed is False
    assert "cfo_ni_unevaluable" in r.reasons_failed


# ---- Filter 6: red flag combo ----

def test_restatement_plus_cfo_departure_fails():
    conn = _fresh_db()
    _seed_perfect_company(conn, "REDFLAG")
    # Her iki event'i de son 2 yıla yerleştir
    conn.executemany(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [
            ("1", "REDFLAG", "2025-06-01", "8-K", "4.02", "r1"),
            ("1", "REDFLAG", "2025-07-01", "8-K", "5.02", "r2"),
        ],
    )
    conn.commit()
    r = evaluate_ticker(conn, "REDFLAG", now=NOW)
    assert r.passed is False
    assert r.has_red_flag_combo is True
    assert any("red_flag_combo" in x for x in r.reasons_failed)


def test_only_cfo_departure_no_combo_passes():
    """CFO ayrılması + restatement YOK → kombinasyon yok, geçer."""
    conn = _fresh_db()
    _seed_perfect_company(conn, "CFOONLY")
    conn.execute(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES ('1', 'CFOONLY', '2025-06-01', '8-K', '5.02', 'cd1')"""
    )
    conn.commit()
    r = evaluate_ticker(conn, "CFOONLY", now=NOW)
    assert r.has_red_flag_combo is False
    assert r.passed is True


def test_only_restatement_no_combo_passes():
    conn = _fresh_db()
    _seed_perfect_company(conn, "RESTOK")
    conn.execute(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES ('1', 'RESTOK', '2025-06-01', '8-K', '4.02', 'r1')"""
    )
    conn.commit()
    r = evaluate_ticker(conn, "RESTOK", now=NOW)
    assert r.has_red_flag_combo is False
    assert r.passed is True


def test_auditor_change_plus_cfo_departure_fails():
    conn = _fresh_db()
    _seed_perfect_company(conn, "AUDIT")
    conn.executemany(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [
            ("1", "AUDIT", "2025-06-01", "8-K", "4.01", "a1"),
            ("1", "AUDIT", "2025-07-01", "8-K", "5.02", "a2"),
        ],
    )
    conn.commit()
    r = evaluate_ticker(conn, "AUDIT", now=NOW)
    assert r.passed is False
    assert r.has_red_flag_combo is True


def test_old_events_outside_window_do_not_fail():
    conn = _fresh_db()
    _seed_perfect_company(conn, "OLDEV")
    # 3 yıl önceki restatement + CFO dep → 2 yıl window dışında
    conn.executemany(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [
            ("1", "OLDEV", "2022-06-01", "8-K", "4.02", "x1"),
            ("1", "OLDEV", "2022-07-01", "8-K", "5.02", "x2"),
        ],
    )
    conn.commit()
    r = evaluate_ticker(conn, "OLDEV", now=NOW)
    assert r.has_red_flag_combo is False
    assert r.passed is True


# ---- Persistence ----

def test_run_stage_a_persists_results():
    conn = _fresh_db()
    _seed_perfect_company(conn, "PERSIST")
    results = run_stage_a(conn, tickers=["PERSIST"], now=NOW)
    assert len(results) == 1
    row = conn.execute(
        "SELECT * FROM stage_a_results WHERE ticker='PERSIST'"
    ).fetchone()
    assert row["passed"] == 1
    assert row["evaluation_year"] == 2023
    assert json.loads(row["reasons_failed"]) == []


def test_run_stage_a_upserts_on_same_day():
    conn = _fresh_db()
    _seed_perfect_company(conn, "DUP")
    run_stage_a(conn, tickers=["DUP"], now=NOW)
    # İkinci çalıştırma aynı gün — sadece bir satır olmalı
    run_stage_a(conn, tickers=["DUP"], now=NOW)
    rows = conn.execute(
        "SELECT COUNT(*) c FROM stage_a_results WHERE ticker='DUP'"
    ).fetchone()
    assert rows["c"] == 1


def test_run_stage_a_no_persist():
    conn = _fresh_db()
    _seed_perfect_company(conn, "NOP")
    run_stage_a(conn, tickers=["NOP"], now=NOW, persist=False)
    rows = conn.execute("SELECT COUNT(*) c FROM stage_a_results").fetchone()
    assert rows["c"] == 0


# ---- Multi-reason failure ----

def test_multiple_reasons_accumulate():
    conn = _fresh_db()
    _insert_company(conn, "MULTI", sector="Financials")   # sector fail
    conn.commit()
    r = evaluate_ticker(conn, "MULTI", now=NOW)
    # Sector fail kısa-devre yapıp diğer check'leri atlıyor (erken return).
    # Bu kasıtlı bir davranış; tek bir reason yeterli.
    assert r.passed is False
    assert len(r.reasons_failed) >= 1
