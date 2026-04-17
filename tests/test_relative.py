"""Relative valuation testleri — seeded in-memory DB."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.valuation.relative import (
    SECTOR_PREFERRED_METHOD, compute_relative_valuation,
)


@pytest.fixture
def db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)

    # companies
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES ('TECHCO', 'TechCo', '1', 'Information Technology', 'HW',
                   'Computers/Peripherals', 'US', '2000-01-01', 'active')"""
    )
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES ('FINCO', 'FinCo', '2', 'Financials', 'Banks',
                   'Banks (Money Center)', 'US', '2000-01-01', 'active')"""
    )
    conn.execute(
        """INSERT INTO damodaran_company_mapping
            (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES ('TECHCO', 'TechCo', 'Computers/Peripherals', 'United States', '2026-01-09')"""
    )
    conn.execute(
        """INSERT INTO damodaran_company_mapping
            (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES ('FINCO', 'FinCo', 'Banks (Money Center)', 'United States', '2026-01-09')"""
    )

    # Damodaran sector multiples (Computers/Peripherals)
    damodaran = [
        ("pedata", "Computers/Peripherals", "Current PE", 30.0),
        ("vebitda", "Computers/Peripherals", "EV/EBITDA", 20.0),
        ("vebitda", "Computers/Peripherals", "EV/EBIT", 25.0),
        ("psdata", "Computers/Peripherals", "Price/Sales", 5.0),
        ("psdata", "Computers/Peripherals", "EV/Sales", 5.5),
        ("pbvdata", "Computers/Peripherals", "PBV", 10.0),
        ("pbvdata", "Banks (Money Center)", "PBV", 1.2),
        ("pedata", "Banks (Money Center)", "Current PE", 12.0),
    ]
    conn.executemany(
        """INSERT INTO damodaran_datasets
            (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES (?, ?, ?, ?, '2026-01-09', 'x.xls')""",
        damodaran,
    )

    # Fundamentals for TECHCO (FY 2023) — 1000 revenue, 100 NI, 150 EBIT, 50 D&A,
    # 500 equity, 200 debt total, 100 cash, 10 shares
    fy = 2023
    funds = [
        ("revenue", 1000.0),
        ("net_income", 100.0),
        ("ebit", 150.0),
        ("depreciation_amortization", 50.0),
        ("total_equity", 500.0),
        ("long_term_debt", 150.0),
        ("short_term_debt", 50.0),
        ("cash_and_equivalents", 100.0),
        ("diluted_shares", 10.0),
    ]
    for concept, val in funds:
        conn.execute(
            """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                         period_end_date, value, source_tag, filing_accession, last_refreshed)
               VALUES ('TECHCO', ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
            (concept, fy, f"{fy}-12-31", val),
        )
    # FinCo — sadece P/BV için equity; negatif driver testi için NI negatif
    for concept, val in [
        ("revenue", 2000.0), ("net_income", -50.0), ("ebit", -30.0),
        ("depreciation_amortization", 0.0), ("total_equity", 1000.0),
        ("long_term_debt", 500.0), ("short_term_debt", 100.0),
        ("cash_and_equivalents", 300.0), ("diluted_shares", 20.0),
    ]:
        conn.execute(
            """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                         period_end_date, value, source_tag, filing_accession, last_refreshed)
               VALUES ('FINCO', ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
            (concept, fy, f"{fy}-12-31", val),
        )

    conn.commit()
    yield conn
    conn.close()


# ---- Core method arithmetic ----

def test_p_e_implied_per_share(db):
    """P/E × EPS: 30 × (100/10) = 300"""
    r = compute_relative_valuation(db, "TECHCO")
    pe = r.methods["p_e"]
    assert pe.sector_multiple == 30.0
    assert pe.driver_value == 100.0
    assert pe.implied_per_share == pytest.approx(300.0)


def test_ev_ebitda_implied_per_share(db):
    """EV/EBITDA × EBITDA - net_debt / shares
    EBITDA = EBIT + D&A = 200. EV = 20×200 = 4000.
    net_debt = 150+50-100 = 100.
    equity = 4000 - 100 = 3900. per_share = 390
    """
    r = compute_relative_valuation(db, "TECHCO")
    ev_ebitda = r.methods["ev_ebitda"]
    assert ev_ebitda.driver_value == pytest.approx(200.0)
    assert ev_ebitda.implied_ev == pytest.approx(4000.0)
    assert ev_ebitda.implied_per_share == pytest.approx(390.0)


def test_ev_ebit_implied_per_share(db):
    """EV/EBIT × EBIT - net_debt / shares = (25×150 - 100)/10 = 365"""
    r = compute_relative_valuation(db, "TECHCO")
    ev_ebit = r.methods["ev_ebit"]
    assert ev_ebit.implied_per_share == pytest.approx(365.0)


def test_p_s_implied_per_share(db):
    """P/S × (revenue/shares) = 5 × 100 = 500"""
    r = compute_relative_valuation(db, "TECHCO")
    ps = r.methods["p_s"]
    assert ps.implied_per_share == pytest.approx(500.0)


def test_ev_sales_implied_per_share(db):
    """EV/Sales × sales - net_debt = 5.5×1000 - 100 = 5400; /10 = 540"""
    r = compute_relative_valuation(db, "TECHCO")
    evs = r.methods["ev_sales"]
    assert evs.implied_per_share == pytest.approx(540.0)


def test_p_bv_implied_per_share(db):
    """P/BV × (equity/shares) = 10 × 50 = 500"""
    r = compute_relative_valuation(db, "TECHCO")
    pbv = r.methods["p_bv"]
    assert pbv.implied_per_share == pytest.approx(500.0)


# ---- Summary statistics ----

def test_preferred_method_matches_sector(db):
    """Tech → p_s (spec philosophy)"""
    r = compute_relative_valuation(db, "TECHCO")
    assert r.preferred_method == "p_s"
    assert r.preferred_per_share == pytest.approx(500.0)


def test_median_and_extremes_computed(db):
    r = compute_relative_valuation(db, "TECHCO")
    # Methods: p_e=300, ev_ebitda=390, ev_ebit=365, p_s=500, ev_sales=540, p_bv=500
    assert r.min_per_share == pytest.approx(300.0)
    assert r.max_per_share == pytest.approx(540.0)
    # median of [300, 390, 365, 500, 540, 500] sorted: [300,365,390,500,500,540] → (390+500)/2
    assert r.median_per_share == pytest.approx(445.0)


# ---- Failure modes ----

def test_negative_earnings_fails_p_e_method(db):
    """FinCo: negatif NI → P/E hesaplanamaz, ama P/BV çalışır."""
    r = compute_relative_valuation(db, "FINCO")
    assert "p_e" in r.failed_methods
    assert "driver_non_positive" in r.failed_methods["p_e"]
    # P/BV mevcut
    assert "p_bv" in r.methods


def test_preferred_falls_back_when_pref_not_available(db):
    """FinCo preferred = p_bv, mevcut → passthrough."""
    r = compute_relative_valuation(db, "FINCO")
    assert r.preferred_method == "p_bv"


def test_missing_industry_fails_all_methods():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES ('NODAMO', 'NoDamo', '9', 'Industrials', 'Machinery',
                   NULL, 'US', '2000-01-01', 'active')"""
    )
    conn.commit()
    r = compute_relative_valuation(conn, "NODAMO")
    assert r.methods == {}
    assert "_all_" in r.failed_methods


def test_missing_sector_multiple_is_logged(db):
    """Eğer bir method için Damodaran'da kolon yoksa, failed_methods'a düşer."""
    # forward_p_e fixture'da yok — eklemedik
    r = compute_relative_valuation(db, "TECHCO", methods=("forward_p_e", "p_e"))
    assert "forward_p_e" in r.failed_methods
    assert "p_e" in r.methods


def test_sector_preferred_method_coverage():
    """Tüm 11 GICS sector mapping'i kapsıyor."""
    expected_sectors = {
        "Information Technology", "Communication Services", "Consumer Discretionary",
        "Consumer Staples", "Health Care", "Industrials", "Materials",
        "Energy", "Utilities", "Financials", "Real Estate",
    }
    assert expected_sectors.issubset(SECTOR_PREFERRED_METHOD.keys())
