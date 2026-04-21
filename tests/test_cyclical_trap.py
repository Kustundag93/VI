"""vi.valuation.cyclical_trap — peak-cycle earnings teşhis testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.backtest import PointInTimeContext
from vi.db import SCHEMA_SQL
from vi.valuation.cyclical_trap import detect_cyclical_trap


def _fresh_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_company(conn, ticker):
    conn.execute(
        """INSERT INTO companies (ticker, cik, gics_sector, status)
           VALUES (?, ?, ?, 'active')""",
        (ticker, f"CIK_{ticker}", "Energy"),
    )


def _insert_fund(conn, ticker, concept, year, value, filed_date=None):
    if filed_date is None:
        filed_date = f"{year + 1}-03-31"
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag,
                                     filing_accession, last_refreshed, filed_date)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17', ?)""",
        (ticker, concept, year, f"{year}-12-31", value, filed_date),
    )


def _ctx(as_of="2026-04-17") -> PointInTimeContext:
    return PointInTimeContext(as_of_date=as_of, filing_lag_days=0)


# --- Happy path -------------------------------------------------------------

def test_no_data_returns_empty_report():
    conn = _fresh_db()
    _insert_company(conn, "X")
    conn.commit()
    rpt = detect_cyclical_trap(conn, "X", ctx=_ctx())
    assert rpt.years_observed == 0
    assert rpt.current_ebit_margin is None
    assert rpt.is_peak_cycle_earnings is False
    assert rpt.reason == "no EBIT/revenue history"


def test_stable_margin_not_flagged():
    """Tutarlı %15 marj → cyclical değil, flag yok."""
    conn = _fresh_db()
    _insert_company(conn, "A")
    for i, y in enumerate(range(2016, 2026)):
        _insert_fund(conn, "A", "revenue", y, 1000.0 + i * 10)
        _insert_fund(conn, "A", "ebit", y, (1000.0 + i * 10) * 0.15)
    conn.commit()
    rpt = detect_cyclical_trap(conn, "A", ctx=_ctx())
    assert rpt.years_observed == 10
    assert rpt.is_cyclical_business is False
    assert rpt.is_peak_cycle_earnings is False
    assert rpt.avg_ebit_margin == pytest.approx(0.15, abs=0.001)


def test_peak_cycle_flagged():
    """Enerji şirketi: geçmiş %5-20 arası zikzaklı, son yıl %22 → peak-cycle."""
    conn = _fresh_db()
    _insert_company(conn, "OIL")
    # 9 yıl dalgalı: 5, 18, 8, 20, 6, 15, 9, 4, 10
    margins = [0.05, 0.18, 0.08, 0.20, 0.06, 0.15, 0.09, 0.04, 0.10]
    # 10. yıl (son): 0.22 — peak'in üstü, avg'ın ~2.1 katı
    margins.append(0.22)
    for i, y in enumerate(range(2016, 2026)):
        rev = 1000.0
        _insert_fund(conn, "OIL", "revenue", y, rev)
        _insert_fund(conn, "OIL", "ebit", y, rev * margins[i])
    conn.commit()

    rpt = detect_cyclical_trap(conn, "OIL", ctx=_ctx())
    assert rpt.years_observed == 10
    assert rpt.is_cyclical_business is True
    assert rpt.is_peak_cycle_earnings is True
    assert rpt.current_ebit_margin == pytest.approx(0.22)
    assert rpt.peak_ebit_margin == pytest.approx(0.22)
    assert rpt.margin_vs_peak_ratio == pytest.approx(1.0)
    assert rpt.margin_vs_avg_ratio is not None and rpt.margin_vs_avg_ratio > 1.30
    assert rpt.normalization_haircut is not None
    assert rpt.normalization_haircut > 0  # reported > normalized


def test_cyclical_but_at_trough_not_flagged():
    """Cyclical business ama şu an trough'ta → flag yok (peak-cycle değil)."""
    conn = _fresh_db()
    _insert_company(conn, "OIL")
    margins = [0.05, 0.18, 0.08, 0.20, 0.06, 0.15, 0.09, 0.04, 0.10, 0.04]
    for i, y in enumerate(range(2016, 2026)):
        rev = 1000.0
        _insert_fund(conn, "OIL", "revenue", y, rev)
        _insert_fund(conn, "OIL", "ebit", y, rev * margins[i])
    conn.commit()

    rpt = detect_cyclical_trap(conn, "OIL", ctx=_ctx())
    assert rpt.is_cyclical_business is True
    assert rpt.is_peak_cycle_earnings is False
    # Current 0.04 = trough
    assert rpt.current_ebit_margin == pytest.approx(0.04)
    assert rpt.margin_vs_peak_ratio == pytest.approx(0.04 / 0.20)


def test_insufficient_history_not_flagged():
    """3 yıl veri — min 5 altında → flag atılmaz."""
    conn = _fresh_db()
    _insert_company(conn, "NEW")
    for i, y in enumerate(range(2023, 2026)):
        _insert_fund(conn, "NEW", "revenue", y, 1000.0)
        _insert_fund(conn, "NEW", "ebit", y, 300.0)  # %30 marj
    conn.commit()
    rpt = detect_cyclical_trap(conn, "NEW", ctx=_ctx())
    assert rpt.years_observed == 3
    assert rpt.is_peak_cycle_earnings is False
    assert rpt.reason is not None
    assert "insufficient" in rpt.reason


def test_pit_respects_filing_lag():
    """filed_date as_of'tan sonraysa fundamental görünmez."""
    conn = _fresh_db()
    _insert_company(conn, "A")
    # 2025 FY — filed 2026-03-31
    _insert_fund(conn, "A", "revenue", 2025, 1000.0, filed_date="2026-03-31")
    _insert_fund(conn, "A", "ebit", 2025, 200.0, filed_date="2026-03-31")
    # 2016-2024 normal (filed yıl+1)
    for y in range(2016, 2025):
        _insert_fund(conn, "A", "revenue", y, 1000.0)
        _insert_fund(conn, "A", "ebit", y, 150.0)
    conn.commit()
    # As-of 2026-01-01 → 2025 filed_date henüz olmamış
    ctx = PointInTimeContext(as_of_date="2026-01-01", filing_lag_days=0)
    rpt = detect_cyclical_trap(conn, "A", ctx=ctx)
    assert rpt.years_observed == 9  # 2025 görünmez
    assert rpt.current_ebit_margin == pytest.approx(0.15)


def test_zero_revenue_skipped():
    """Revenue=0 olan yıllar dahil edilmez (division-by-zero koruma)."""
    conn = _fresh_db()
    _insert_company(conn, "A")
    for y in range(2016, 2026):
        rev = 0.0 if y == 2020 else 1000.0
        _insert_fund(conn, "A", "revenue", y, rev)
        _insert_fund(conn, "A", "ebit", y, 150.0)
    conn.commit()
    rpt = detect_cyclical_trap(conn, "A", ctx=_ctx())
    assert rpt.years_observed == 9  # 2020 atlandı


def test_report_is_frozen():
    conn = _fresh_db()
    _insert_company(conn, "A")
    conn.commit()
    rpt = detect_cyclical_trap(conn, "A", ctx=_ctx())
    with pytest.raises(Exception):  # FrozenInstanceError
        rpt.years_observed = 99  # type: ignore[misc]
