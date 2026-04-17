"""Valuation triangle testleri — 3 method'u birleştiren summary."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from vi.valuation.dcf import DCFAssumptions, DCFResult
from vi.valuation.liquidation import LiquidationResult
from vi.valuation.relative import RelativeValuationResult
from vi.valuation.triangle import build_valuation_triangle


def _make_dcf(per_share: float) -> DCFResult:
    a = DCFAssumptions(base_fcf=100.0, initial_growth_rate=0.05, cap_years=5,
                       terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=10.0)
    return DCFResult(
        enterprise_value=per_share * 10, equity_value=per_share * 10,
        per_share_value=per_share, projected_fcf=[], growth_rates=[],
        terminal_value=0.0, pv_explicit=0.0, pv_terminal=0.0, assumptions=a,
    )


def _make_relative(preferred: float, median: float) -> RelativeValuationResult:
    return RelativeValuationResult(
        ticker="T", fiscal_year=2023, industry="X",
        preferred_method="p_s", preferred_per_share=preferred,
        median_per_share=median, min_per_share=median, max_per_share=median,
    )


def _make_liquidation(ncav_ps: float | None, tb_ps: float) -> LiquidationResult:
    return LiquidationResult(
        ticker="T", fiscal_year=2023,
        current_assets=0.0, total_assets=0.0, total_equity=0.0,
        total_liabilities=0.0, ncav=0.0,
        ncav_per_share=ncav_ps,
        graham_bargain_price=None,
        goodwill=0.0, intangibles_ex_goodwill=0.0,
        tangible_equity=0.0, tangible_book_per_share=tb_ps,
        diluted_shares=1.0,
    )


def test_pessimistic_floor_is_min_of_applicable():
    t = build_valuation_triangle(
        "T", spot_price=100.0,
        dcf=_make_dcf(150.0),
        relative=_make_relative(120.0, 140.0),
        liquidation=_make_liquidation(ncav_ps=-50.0, tb_ps=80.0),
    )
    # NCAV negative → ignored. Floor = min(dcf=150, rel_pref=120, tangible=80) = 80
    assert t.pessimistic_floor == pytest.approx(80.0)
    assert t.floor_source == "tangible_book"


def test_positive_ncav_included_in_floor():
    t = build_valuation_triangle(
        "NETNET", spot_price=10.0,
        dcf=_make_dcf(50.0),
        relative=_make_relative(40.0, 45.0),
        liquidation=_make_liquidation(ncav_ps=20.0, tb_ps=60.0),
    )
    # Floor candidates: 50, 40, 60, 20 → min = 20 (NCAV)
    assert t.pessimistic_floor == pytest.approx(20.0)
    assert t.floor_source == "ncav"


def test_negative_dcf_and_relative_excluded_from_floor():
    t = build_valuation_triangle(
        "BAD", spot_price=5.0,
        dcf=_make_dcf(-20.0),
        relative=_make_relative(-10.0, -8.0),
        liquidation=_make_liquidation(ncav_ps=None, tb_ps=15.0),
    )
    # Sadece tangible_book positive → floor = 15
    assert t.pessimistic_floor == pytest.approx(15.0)
    assert t.floor_source == "tangible_book"


def test_no_applicable_floor_returns_none():
    t = build_valuation_triangle(
        "T", spot_price=5.0,
        dcf=_make_dcf(-10.0),
        relative=_make_relative(-5.0, -5.0),
        liquidation=_make_liquidation(ncav_ps=-100.0, tb_ps=-1.0),
    )
    assert t.pessimistic_floor is None
    assert t.floor_source is None


def test_mos_computation():
    t = build_valuation_triangle(
        "T", spot_price=100.0,
        dcf=_make_dcf(200.0),
        relative=_make_relative(150.0, 175.0),
        liquidation=_make_liquidation(ncav_ps=-10.0, tb_ps=120.0),
    )
    # Floor = min(200, 150, 120) = 120 (tangible_book)
    assert t.mos_vs_dcf == pytest.approx(0.5)        # 1 - 100/200
    assert t.mos_vs_relative_preferred == pytest.approx(1 - 100 / 150)
    assert t.mos_vs_floor == pytest.approx(1 - 100 / 120)


def test_missing_components_skip_mos():
    t = build_valuation_triangle("T", spot_price=100.0, dcf=None, relative=None, liquidation=None)
    assert t.mos_vs_dcf is None
    assert t.mos_vs_relative_preferred is None
    assert t.mos_vs_floor is None
    assert t.pessimistic_floor is None


def test_no_spot_all_mos_are_none():
    t = build_valuation_triangle(
        "T", spot_price=None,
        dcf=_make_dcf(150.0),
        relative=None, liquidation=None,
    )
    assert t.dcf_per_share == 150.0
    assert t.mos_vs_dcf is None
