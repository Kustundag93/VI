"""Altman Z + Interest Coverage testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.metrics import (
    ALTMAN_DISTRESS_THRESHOLD, ALTMAN_SAFE_THRESHOLD,
    INTEREST_DISTRESS_THRESHOLD, INTEREST_HEALTHY_THRESHOLD,
    compute_altman_z, compute_interest_coverage,
)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _seed_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def _seed_price(conn, ticker, close):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, '2026-04-15', ?, ?, ?, ?, ?, 0)""",
        (ticker, close, close, close, close, close),
    )


def _seed_balance(conn, ticker, year, **overrides):
    """Altman Z için gerekli balance sheet + income + revenue."""
    defaults = dict(
        total_assets=1000, current_assets=400, current_liabilities=200,
        retained_earnings=300, ebit=150, revenue=1500, total_equity=600,
        diluted_shares=100, interest_expense=10,
    )
    defaults.update(overrides)
    for concept, value in defaults.items():
        _seed_fund(conn, ticker, year, concept, value)


# ---- Altman Z ----

def test_altman_z_safe_company():
    conn = _temp_db()
    _seed_balance(conn, "SAFE", 2023)
    _seed_price(conn, "SAFE", 100.0)   # market cap = 100 × 100 = 10000
    conn.commit()
    r = compute_altman_z(conn, "SAFE")
    assert r is not None
    # A = (400-200)/1000 = 0.2
    # B = 300/1000 = 0.3
    # C = 150/1000 = 0.15
    # D = (100×100) / (1000-600) = 10000/400 = 25
    # E = 1500/1000 = 1.5
    # Z = 1.2×0.2 + 1.4×0.3 + 3.3×0.15 + 0.6×25 + 1.0×1.5
    #   = 0.24 + 0.42 + 0.495 + 15 + 1.5 = 17.655
    assert r.z_score == pytest.approx(17.655, abs=0.01)
    assert r.tier == "safe"


def test_altman_z_distress_company():
    conn = _temp_db()
    # Distressed: negative retained earnings, low EBIT, low mcap
    _seed_balance(
        conn, "DIST", 2023,
        retained_earnings=-500, ebit=10, revenue=300,
        current_assets=50, current_liabilities=300,
        total_equity=50, diluted_shares=100,
    )
    _seed_price(conn, "DIST", 2.0)   # mcap = 200, TL = 950
    conn.commit()
    r = compute_altman_z(conn, "DIST")
    assert r is not None
    assert r.tier == "distress"
    assert r.z_score < ALTMAN_DISTRESS_THRESHOLD


def test_altman_z_grey_zone():
    conn = _temp_db()
    _seed_balance(
        conn, "GREY", 2023,
        total_assets=1000, current_assets=150, current_liabilities=100,
        retained_earnings=100, ebit=120, revenue=600,
        total_equity=300, diluted_shares=100,
    )
    _seed_price(conn, "GREY", 12.0)   # mcap = 1200, TL = 700
    conn.commit()
    r = compute_altman_z(conn, "GREY")
    assert r is not None
    assert ALTMAN_DISTRESS_THRESHOLD <= r.z_score <= ALTMAN_SAFE_THRESHOLD
    assert r.tier == "grey"


def test_altman_z_missing_retained_earnings_returns_none():
    conn = _temp_db()
    _seed_balance(conn, "X", 2023, retained_earnings=None)
    conn.commit()
    # retained_earnings=None → no row
    conn.execute("DELETE FROM fundamentals WHERE ticker='X' AND concept='retained_earnings'")
    conn.commit()
    assert compute_altman_z(conn, "X") is None


def test_altman_z_negative_tl_returns_none():
    """TL = TA - TE = 1000 - 1100 = -100 → can't compute D."""
    conn = _temp_db()
    _seed_balance(conn, "X", 2023, total_equity=1100)
    _seed_price(conn, "X", 10)
    conn.commit()
    assert compute_altman_z(conn, "X") is None


def test_altman_z_components_dict():
    conn = _temp_db()
    _seed_balance(conn, "C", 2023)
    _seed_price(conn, "C", 50.0)
    conn.commit()
    r = compute_altman_z(conn, "C")
    assert r is not None
    assert set(r.components.keys()) == {"A", "B", "C", "D", "E"}


def test_altman_z_accepts_explicit_price():
    conn = _temp_db()
    _seed_balance(conn, "P", 2023)
    # No price in DB → fallback to override param
    conn.commit()
    r = compute_altman_z(conn, "P", current_price=25.0)
    assert r is not None


def test_altman_z_specific_fiscal_year():
    conn = _temp_db()
    _seed_balance(conn, "Y", 2022)
    _seed_balance(conn, "Y", 2023)
    _seed_price(conn, "Y", 50)
    conn.commit()
    r = compute_altman_z(conn, "Y", fiscal_year=2022)
    assert r is not None
    assert r.fiscal_year == 2022


# ---- Interest Coverage ----

def test_interest_coverage_healthy():
    conn = _temp_db()
    _seed_fund(conn, "H", 2023, "ebit", 500)
    _seed_fund(conn, "H", 2023, "interest_expense", 50)   # ratio = 10
    conn.commit()
    r = compute_interest_coverage(conn, "H")
    assert r is not None
    assert r.ratio == 10.0
    assert r.tier == "healthy"


def test_interest_coverage_concerning():
    conn = _temp_db()
    _seed_fund(conn, "C", 2023, "ebit", 200)
    _seed_fund(conn, "C", 2023, "interest_expense", 100)   # ratio = 2.0
    conn.commit()
    r = compute_interest_coverage(conn, "C")
    assert r.ratio == 2.0
    assert r.tier == "concerning"


def test_interest_coverage_distress():
    conn = _temp_db()
    _seed_fund(conn, "D", 2023, "ebit", 100)
    _seed_fund(conn, "D", 2023, "interest_expense", 100)   # ratio = 1.0
    conn.commit()
    r = compute_interest_coverage(conn, "D")
    assert r.ratio == 1.0
    assert r.tier == "distress"


def test_interest_coverage_zero_interest_returns_infinity():
    conn = _temp_db()
    _seed_fund(conn, "NODEBT", 2023, "ebit", 500)
    _seed_fund(conn, "NODEBT", 2023, "interest_expense", 0)
    conn.commit()
    r = compute_interest_coverage(conn, "NODEBT")
    assert r is not None
    assert r.ratio == float("inf")
    assert r.tier == "healthy"


def test_interest_coverage_missing_returns_none():
    conn = _temp_db()
    _seed_fund(conn, "M", 2023, "ebit", 100)
    # no interest_expense
    conn.commit()
    assert compute_interest_coverage(conn, "M") is None


def test_interest_coverage_negative_ebit_computes():
    """Negatif EBIT coverage negatif olur — distress sinyali."""
    conn = _temp_db()
    _seed_fund(conn, "N", 2023, "ebit", -100)
    _seed_fund(conn, "N", 2023, "interest_expense", 50)
    conn.commit()
    r = compute_interest_coverage(conn, "N")
    assert r.ratio == -2.0
    assert r.tier == "distress"


# ---- Spec thresholds ----

def test_spec_thresholds():
    assert ALTMAN_SAFE_THRESHOLD == 2.99
    assert ALTMAN_DISTRESS_THRESHOLD == 1.81
    assert INTEREST_HEALTHY_THRESHOLD == 3.0
    assert INTEREST_DISTRESS_THRESHOLD == 1.5
