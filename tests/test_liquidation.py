"""Liquidation floor testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.valuation.liquidation import (
    GRAHAM_BARGAIN_FRACTION, compute_liquidation_floor,
)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _seed(conn, ticker, year, **concepts):
    for concept, value in concepts.items():
        conn.execute(
            """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                         period_end_date, value, source_tag, filing_accession, last_refreshed)
               VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
            (ticker, concept, year, f"{year}-12-31", value),
        )


def test_ncav_basic_calculation():
    conn = _temp_db()
    # CA=300, TA=500, TE=200 → TL=500-200=300, NCAV=300-300=0
    _seed(conn, "T", 2023,
          current_assets=300.0, total_assets=500.0, total_equity=200.0,
          diluted_shares=10.0, goodwill=0.0, intangibles_ex_goodwill=0.0)
    conn.commit()
    r = compute_liquidation_floor(conn, "T")
    assert r is not None
    assert r.total_liabilities == pytest.approx(300.0)
    assert r.ncav == pytest.approx(0.0)
    assert r.ncav_per_share == pytest.approx(0.0)


def test_positive_ncav_graham_bargain():
    conn = _temp_db()
    # Net-net case: CA>TL. CA=500, TA=600, TE=200 → TL=400, NCAV=100
    _seed(conn, "NETNET", 2023,
          current_assets=500.0, total_assets=600.0, total_equity=200.0,
          diluted_shares=10.0, goodwill=0.0, intangibles_ex_goodwill=0.0)
    conn.commit()
    r = compute_liquidation_floor(conn, "NETNET")
    assert r is not None
    assert r.ncav == pytest.approx(100.0)
    assert r.ncav_per_share == pytest.approx(10.0)
    assert r.graham_bargain_price == pytest.approx(10.0 * GRAHAM_BARGAIN_FRACTION)


def test_negative_ncav_graham_price_none():
    conn = _temp_db()
    # Modern capital-heavy: CA=100, TA=1000, TE=200 → TL=800, NCAV=-700
    _seed(conn, "HEAVY", 2023,
          current_assets=100.0, total_assets=1000.0, total_equity=200.0,
          diluted_shares=10.0, goodwill=0.0, intangibles_ex_goodwill=0.0)
    conn.commit()
    r = compute_liquidation_floor(conn, "HEAVY")
    assert r is not None
    assert r.ncav < 0
    assert r.graham_bargain_price is None


def test_tangible_book_excludes_goodwill_and_intangibles():
    conn = _temp_db()
    # TE=1000, Goodwill=200, Intangibles=100 → Tangible=700; shares=10 → per=70
    _seed(conn, "T", 2023,
          current_assets=400.0, total_assets=1500.0, total_equity=1000.0,
          goodwill=200.0, intangibles_ex_goodwill=100.0, diluted_shares=10.0)
    conn.commit()
    r = compute_liquidation_floor(conn, "T")
    assert r is not None
    assert r.tangible_equity == pytest.approx(700.0)
    assert r.tangible_book_per_share == pytest.approx(70.0)


def test_tangible_book_default_zero_for_goodwill_missing():
    """goodwill tag_resolver'da <default>=0; bu path'i sim et."""
    conn = _temp_db()
    # Goodwill/Intangibles row'u hiç yok → get_fundamental None döner → kod 0 olarak handle etmeli
    _seed(conn, "NOGOOD", 2023,
          current_assets=400.0, total_assets=800.0, total_equity=500.0,
          diluted_shares=10.0)
    conn.commit()
    r = compute_liquidation_floor(conn, "NOGOOD")
    assert r is not None
    assert r.goodwill == 0.0
    assert r.intangibles_ex_goodwill == 0.0
    assert r.tangible_book_per_share == pytest.approx(50.0)


def test_missing_required_concept_returns_none():
    conn = _temp_db()
    # total_equity yok
    _seed(conn, "MISSING", 2023,
          current_assets=100.0, total_assets=500.0,
          diluted_shares=10.0, goodwill=0.0, intangibles_ex_goodwill=0.0)
    conn.commit()
    assert compute_liquidation_floor(conn, "MISSING") is None


def test_zero_shares_returns_none():
    conn = _temp_db()
    _seed(conn, "NOSHARES", 2023,
          current_assets=100.0, total_assets=500.0, total_equity=200.0,
          diluted_shares=0.0, goodwill=0.0, intangibles_ex_goodwill=0.0)
    conn.commit()
    assert compute_liquidation_floor(conn, "NOSHARES") is None


def test_latest_year_autoselect():
    conn = _temp_db()
    for year in (2021, 2022, 2023):
        _seed(conn, "T", year,
              current_assets=100.0 * year,
              total_assets=500.0,
              total_equity=200.0,
              diluted_shares=10.0,
              goodwill=0.0, intangibles_ex_goodwill=0.0)
    conn.commit()
    r = compute_liquidation_floor(conn, "T")
    assert r is not None
    assert r.fiscal_year == 2023
    assert r.current_assets == pytest.approx(100.0 * 2023)


def test_explicit_fiscal_year():
    conn = _temp_db()
    for year in (2021, 2022, 2023):
        _seed(conn, "T", year,
              current_assets=100.0 * year,
              total_assets=500.0,
              total_equity=200.0,
              diluted_shares=10.0,
              goodwill=0.0, intangibles_ex_goodwill=0.0)
    conn.commit()
    r = compute_liquidation_floor(conn, "T", fiscal_year=2022)
    assert r is not None
    assert r.fiscal_year == 2022
