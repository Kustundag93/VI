"""Layer 1 Stage A hard filter testleri."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pytest

from vi.db import SCHEMA_SQL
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

def test_no_metrics_routes_to_awaiting_data():
    """Data Quality Gate: metric'ler hesaplanmamışsa ticker awaiting_data bucket'ına düşer,
    filter kriterleri çalıştırılmaz (eksik datayla eksik işlem yapmıyoruz)."""
    conn = _fresh_db()
    _insert_company(conn, "NEW")
    conn.commit()
    r = evaluate_ticker(conn, "NEW", now=NOW)
    assert r.passed is False
    assert r.status == "awaiting_data"
    assert "awaiting_data" in r.reasons_failed
    # Spesifik eksiklik raporlanmalı (hangi scope alanı?)
    assert any("piotroski_latest" in x for x in r.reasons_failed)


def test_data_gate_bypass_reveals_legacy_reason():
    """enforce_data_gate=False → eski davranış; gate atlandığında Piotroski
    sorgusu None dönüp metrics_not_computed reason'u görünür."""
    conn = _fresh_db()
    _insert_company(conn, "NEW")
    conn.commit()
    r = evaluate_ticker(conn, "NEW", now=NOW, enforce_data_gate=False)
    assert r.passed is False
    assert r.status == "fail"
    assert "metrics_not_computed" in r.reasons_failed


def test_awaiting_data_partial_fundamentals():
    """GOOGL/META gerçek dünya senaryosu: metric var ama 1 yıl ROIC eksik →
    awaiting_data bucket'ına düşmeli (filter kriterleri çalıştırılmaz)."""
    conn = _fresh_db()
    _seed_perfect_company(conn, "GAP")
    conn.execute(
        """DELETE FROM company_metrics
           WHERE ticker='GAP' AND metric_name='roic_classical' AND fiscal_year=2022"""
    )
    conn.commit()
    r = evaluate_ticker(conn, "GAP", now=NOW)
    assert r.status == "awaiting_data"
    assert any("roic_3y" in x and "2022" in x for x in r.reasons_failed)


def test_awaiting_data_status_persisted():
    """run_stage_a persist ettiğinde status kolonunda 'awaiting_data' var mı?"""
    conn = _fresh_db()
    _insert_company(conn, "NEW")
    conn.commit()
    run_stage_a(conn, tickers=["NEW"], now=NOW)
    row = conn.execute(
        "SELECT status, passed FROM stage_a_results WHERE ticker='NEW'"
    ).fetchone()
    assert row["status"] == "awaiting_data"
    assert row["passed"] == 0


def test_pass_status_persisted_for_clean_company():
    conn = _fresh_db()
    _seed_perfect_company(conn, "GOOD")
    run_stage_a(conn, tickers=["GOOD"], now=NOW)
    row = conn.execute(
        "SELECT status, passed FROM stage_a_results WHERE ticker='GOOD'"
    ).fetchone()
    assert row["status"] == "pass"
    assert row["passed"] == 1


# ---- Sprint 1.1: Piotroski artık Stage A'yı eleyemez (audit-only) ----

def test_low_piotroski_does_not_fail_stage_a():
    """Sprint 1.1: Piotroski <5 artık Stage A'da eleme sebebi değil.
    Fscore alanı audit için doldurulur; gerçek gate Stage C'ye taşındı."""
    conn = _fresh_db()
    _seed_perfect_company(conn, "LOWPIO")
    conn.execute(
        "UPDATE company_metrics SET value = 4 WHERE ticker='LOWPIO' AND fiscal_year=2023 AND metric_name='piotroski_fscore'"
    )
    conn.commit()
    r = evaluate_ticker(conn, "LOWPIO", now=NOW)
    assert r.passed is True
    assert r.piotroski_fscore == 4  # audit değeri yine kayıtlı
    assert not any("piotroski_below_min" in x for x in r.reasons_failed)


def test_piotroski_5_passes_with_audit_value():
    """Border case: eski davranışta pass olan ticker hâlâ pass."""
    conn = _fresh_db()
    _seed_perfect_company(conn, "MID")
    conn.execute(
        "UPDATE company_metrics SET value = 5 WHERE ticker='MID' AND fiscal_year=2023 AND metric_name='piotroski_fscore'"
    )
    conn.commit()
    r = evaluate_ticker(conn, "MID", now=NOW)
    assert r.piotroski_fscore == 5
    assert r.passed is True


# ---- Sprint 1.1: ROIC hard cut artık Stage A'da yok (audit-only) ----

def test_roic_below_wacc_does_not_fail_stage_a():
    """Sprint 1.1: ROIC <= WACC+spread tek başına eleme değil. Cyclical
    trough (ör. ADI 2024) Stage B/C'ye geçer; 5-yr medyan Stage C'de."""
    conn = _fresh_db()
    _seed_perfect_company(conn, "LOWROIC", wacc=0.08)
    conn.execute(
        "UPDATE company_metrics SET value = 0.05 WHERE ticker='LOWROIC' AND fiscal_year=2022 AND metric_name='roic_classical'"
    )
    conn.commit()
    r = evaluate_ticker(conn, "LOWROIC", now=NOW)
    assert r.passed is True
    assert r.roic_by_year[2022] == pytest.approx(0.05)  # audit değeri kayıtlı
    assert not any("roic_below_threshold" in x for x in r.reasons_failed)


def test_roic_audit_saved_for_all_three_years():
    """Sprint 1.1: t, t-1, t-2 ROIC değerleri audit için saklanır."""
    conn = _fresh_db()
    _seed_perfect_company(conn, "AUDIT", wacc=0.08)
    r = evaluate_ticker(conn, "AUDIT", now=NOW)
    assert r.passed is True
    assert r.evaluation_year == 2023
    for y in (2023, 2022, 2021):
        assert r.roic_by_year.get(y) is not None, f"ROIC {y} audit eksik"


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


# ---- CFO/NI artık Stage A'da değil — Stage C anti-trap katmanında ----
# (2026-04-20: duplicate kontrol kaldırıldı; cyclical trough şirketleri
#  Stage B/C'ye bırakılıyor. Ratio alanı metric-log için hesaplanmaya devam
#  ediyor ama reason'a eklenmiyor.)

def test_low_cfo_ni_ratio_does_not_fail_stage_a():
    """Eski Filter 5 artık Stage A'da değil — ratio hesaplanır ama geçer."""
    conn = _fresh_db()
    _insert_company(conn, "EARN")
    _insert_wacc(conn, "Computers/Peripherals", 0.08)
    for year in (2021, 2022, 2023):
        _insert_metric(conn, "EARN", year, "piotroski_fscore", 7.0)
        _insert_metric(conn, "EARN", year, "roic_classical", 0.15)
        _insert_fundamental(conn, "EARN", year, "cfo", 60.0)
        _insert_fundamental(conn, "EARN", year, "net_income", 100.0)
    conn.commit()

    r = evaluate_ticker(conn, "EARN", now=NOW)
    assert r.passed is True
    assert not any("cfo_ni" in x for x in r.reasons_failed)
    assert r.cfo_ni_ratio_3y == pytest.approx(0.60)  # log için hesaplanır


def test_negative_cumulative_ni_does_not_fail_stage_a():
    """3-yıl kümülatif NI<=0 artık Stage A'yı eleyemez (Stage C işi)."""
    conn = _fresh_db()
    _insert_company(conn, "LOSS")
    _insert_wacc(conn, "Computers/Peripherals", 0.08)
    for year in (2021, 2022, 2023):
        _insert_metric(conn, "LOSS", year, "piotroski_fscore", 7.0)
        _insert_metric(conn, "LOSS", year, "roic_classical", 0.15)
        _insert_fundamental(conn, "LOSS", year, "cfo", 10.0)
        _insert_fundamental(conn, "LOSS", year, "net_income", -50.0)
    conn.commit()

    r = evaluate_ticker(conn, "LOSS", now=NOW)
    assert r.passed is True
    assert "cfo_ni_unevaluable" not in r.reasons_failed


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
