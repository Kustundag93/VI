"""DCF testleri — hand-calculated fixtures."""
from __future__ import annotations

import sqlite3
from math import isclose

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.valuation.dcf import (
    DCFAssumptions, MOAT_CAP_YEARS,
    compute_dcf, get_risk_free_rate,
    infer_base_fcf, infer_initial_growth, infer_net_debt,
    latest_diluted_shares, project_fcf, sensitivity_grid,
)


# ---- project_fcf ----

def test_project_fcf_cap_zero_immediate_terminal():
    fcfs, growths = project_fcf(
        base_fcf=100.0, initial_growth=0.10,
        cap_years=0, terminal_growth=0.02, projection_years=3,
    )
    # Tüm yıllar terminal büyüme
    assert growths == [0.02, 0.02, 0.02]
    assert fcfs == pytest.approx([102.0, 104.04, 106.1208])


def test_project_fcf_linear_fade():
    """CAP=4: year 1=0.10, year 4=0.02, orta yıllar lineer."""
    fcfs, growths = project_fcf(
        base_fcf=100.0, initial_growth=0.10,
        cap_years=4, terminal_growth=0.02, projection_years=6,
    )
    # Year 1: 0.10
    # Year 2: 0.10 + (0.02-0.10)*1/3 = 0.10 - 0.02667 ≈ 0.07333
    # Year 3: 0.10 + (0.02-0.10)*2/3 = 0.10 - 0.05333 ≈ 0.04667
    # Year 4: 0.02 (tam terminal)
    # Year 5-6: 0.02
    assert growths[0] == pytest.approx(0.10)
    assert growths[1] == pytest.approx(0.0733333, abs=1e-6)
    assert growths[2] == pytest.approx(0.0466667, abs=1e-6)
    assert growths[3] == pytest.approx(0.02)
    assert growths[4] == pytest.approx(0.02)
    assert growths[5] == pytest.approx(0.02)


def test_project_fcf_cap_one_is_terminal():
    fcfs, growths = project_fcf(
        base_fcf=100.0, initial_growth=0.10,
        cap_years=1, terminal_growth=0.03, projection_years=3,
    )
    # cap_years=1 → year 1 zaten terminal
    assert growths == [0.03, 0.03, 0.03]


# ---- compute_dcf ----

def test_compute_dcf_hand_calc_no_moat():
    """No moat: growth = terminal from year 1. Gordon formülü basit."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02,
        cap_years=0, terminal_growth=0.02,
        wacc=0.10, net_debt=0.0, diluted_shares=10.0,
        projection_years=3,
    )
    r = compute_dcf(a)
    # FCF year 1=102, year 2=104.04, year 3=106.1208
    # PV: 102/1.1 + 104.04/1.21 + 106.1208/1.331
    #   = 92.7273 + 85.9835 + 79.7303 ≈ 258.441
    # TV at year 3: 106.1208 * 1.02 / (0.10-0.02) = 108.2432 / 0.08 = 1353.040
    # PV of TV: 1353.040 / 1.331 = 1016.558
    # EV = 258.441 + 1016.558 = 1274.999
    assert r.pv_explicit == pytest.approx(258.441, abs=0.1)
    assert r.pv_terminal == pytest.approx(1016.558, abs=0.5)
    assert r.enterprise_value == pytest.approx(1275.0, abs=1.0)
    assert r.per_share_value == pytest.approx(127.50, abs=0.1)


def test_compute_dcf_net_debt_reduces_equity():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02,
        cap_years=0, terminal_growth=0.02,
        wacc=0.10, net_debt=200.0, diluted_shares=10.0,
        projection_years=3,
    )
    r = compute_dcf(a)
    assert r.equity_value == pytest.approx(r.enterprise_value - 200.0)


def test_compute_dcf_wide_moat_longer_projection():
    """projection_years default None → max(10, cap_years)."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.08,
        cap_years=15, terminal_growth=0.02,
        wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    r = compute_dcf(a)
    assert len(r.projected_fcf) == 15
    # Year 1 growth = 0.08, year 15 growth = 0.02
    assert r.growth_rates[0] == pytest.approx(0.08)
    assert r.growth_rates[-1] == pytest.approx(0.02, abs=1e-6)


def test_compute_dcf_wacc_le_terminal_raises():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02, cap_years=0,
        terminal_growth=0.10, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    with pytest.raises(ValueError):
        compute_dcf(a)


def test_compute_dcf_zero_shares_raises():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02, cap_years=0,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=0.0,
    )
    with pytest.raises(ValueError):
        compute_dcf(a)


def test_higher_moat_produces_higher_value():
    """Wide moat per-share value > narrow moat (aynı diğer koşullar)."""
    base = dict(
        base_fcf=100.0, initial_growth_rate=0.10,
        terminal_growth=0.02, wacc=0.10,
        net_debt=0.0, diluted_shares=10.0,
    )
    narrow = compute_dcf(DCFAssumptions(cap_years=MOAT_CAP_YEARS["narrow"], **base))
    wide = compute_dcf(DCFAssumptions(cap_years=MOAT_CAP_YEARS["wide"], **base))
    assert wide.per_share_value > narrow.per_share_value


# ---- sensitivity ----

def test_sensitivity_grid_covers_all_combinations():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=0,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    grid = sensitivity_grid(
        a, wacc_range=[0.08, 0.10, 0.12], terminal_range=[0.01, 0.02, 0.03],
    )
    assert len(grid) == 9
    # Daha düşük WACC → daha yüksek value
    v_low = grid[(0.08, 0.02)]
    v_high = grid[(0.12, 0.02)]
    assert v_low > v_high


def test_sensitivity_grid_returns_none_when_wacc_le_terminal():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=0,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    grid = sensitivity_grid(a, wacc_range=[0.03], terminal_range=[0.05])
    assert grid[(0.03, 0.05)] is None


# ---- Data helpers ----

def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def test_infer_base_fcf_avg_3y():
    conn = _temp_db()
    # Son 3 yıl FCF: (100-10), (110-15), (120-20) = 90, 95, 100 → avg = 95
    for y, cfo, capex in [(2021, 100, 10), (2022, 110, 15), (2023, 120, 20)]:
        _insert_fund(conn, "T", y, "cfo", cfo)
        _insert_fund(conn, "T", y, "capex", capex)
    conn.commit()
    assert infer_base_fcf(conn, "T", method="avg_3y") == pytest.approx(95.0)


def test_infer_base_fcf_latest():
    conn = _temp_db()
    _insert_fund(conn, "T", 2023, "cfo", 120)
    _insert_fund(conn, "T", 2023, "capex", 20)
    conn.commit()
    assert infer_base_fcf(conn, "T", method="latest") == pytest.approx(100.0)


def test_infer_base_fcf_capex_missing_treated_as_zero():
    """Bazı servis şirketlerinde capex yoksa 0 varsayalım."""
    conn = _temp_db()
    _insert_fund(conn, "T", 2023, "cfo", 50)
    # capex yok
    conn.commit()
    assert infer_base_fcf(conn, "T", method="latest") == pytest.approx(50.0)


def test_infer_base_fcf_no_data_returns_none():
    conn = _temp_db()
    assert infer_base_fcf(conn, "T") is None


def test_infer_initial_growth_cagr():
    conn = _temp_db()
    # 2019 FCF 100, 2023 FCF 161.05 → 4 yıllık CAGR ≈ 0.125 (12.5%)
    for y, fcf in [(2019, 100), (2020, 112.5), (2021, 126.6), (2022, 142.4), (2023, 161.05)]:
        _insert_fund(conn, "T", y, "cfo", fcf)
        _insert_fund(conn, "T", y, "capex", 0.0)
    conn.commit()
    g = infer_initial_growth(conn, "T", n_years=5)
    assert g == pytest.approx(0.125, abs=0.01)


def test_infer_initial_growth_clamp():
    conn = _temp_db()
    # 1 → 100 over 4 years = ~216% CAGR — clamp to 30%
    for y, fcf in [(2019, 1), (2023, 100)]:
        _insert_fund(conn, "T", y, "cfo", fcf)
        _insert_fund(conn, "T", y, "capex", 0.0)
    conn.commit()
    assert infer_initial_growth(conn, "T") == pytest.approx(0.30)


def test_infer_net_debt():
    conn = _temp_db()
    _insert_fund(conn, "T", 2023, "long_term_debt", 500.0)
    _insert_fund(conn, "T", 2023, "short_term_debt", 50.0)
    _insert_fund(conn, "T", 2023, "cash_and_equivalents", 200.0)
    _insert_fund(conn, "T", 2023, "total_equity", 1000.0)
    conn.commit()
    assert infer_net_debt(conn, "T") == pytest.approx(350.0)


def test_latest_diluted_shares():
    conn = _temp_db()
    _insert_fund(conn, "T", 2022, "diluted_shares", 100.0)
    _insert_fund(conn, "T", 2023, "diluted_shares", 95.0)
    conn.commit()
    assert latest_diluted_shares(conn, "T") == 95.0


def test_get_risk_free_rate_converts_percent_to_decimal():
    conn = _temp_db()
    conn.execute(
        "INSERT INTO macro_series (series_id, observation_date, value) VALUES ('DGS10', '2026-04-15', 4.29)"
    )
    conn.commit()
    # FRED 4.29 → 0.0429
    assert get_risk_free_rate(conn) == pytest.approx(0.0429)
