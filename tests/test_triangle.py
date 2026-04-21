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


# ---- Moat-aware pessimistic floor (Ders 2 / 2.3) -------------------------

def test_wide_moat_uses_franchise_floor_not_tangible_book():
    """V/MA/AAPL senaryosu: tangible book negatif/çok düşük, Relative median yüksek.
    Wide moat → franchise floor = relative_median × 0.60, tangible book ignore.
    """
    t = build_valuation_triangle(
        "V", spot_price=300.0,
        dcf=_make_dcf(180.0),
        relative=_make_relative(200.0, 250.0),
        liquidation=_make_liquidation(ncav_ps=-50.0, tb_ps=-7.0),  # asset-light
        moat_tier="wide",
    )
    # Franchise floor: 250 × 0.60 = 150
    assert t.pessimistic_floor == pytest.approx(150.0)
    assert t.floor_source == "franchise_value"
    # Tangible book negatif ama ignore edildi
    assert t.tangible_book_per_share == -7.0


def test_medium_moat_also_uses_franchise_floor():
    """Medium moat (KO tipi) da franchise floor kullanır."""
    t = build_valuation_triangle(
        "KO", spot_price=70.0,
        dcf=_make_dcf(60.0),
        relative=_make_relative(80.0, 90.0),
        liquidation=_make_liquidation(ncav_ps=None, tb_ps=1.5),
        moat_tier="medium",
    )
    # Franchise floor: 90 × 0.60 = 54
    assert t.pessimistic_floor == pytest.approx(54.0)
    assert t.floor_source == "franchise_value"


def test_narrow_moat_falls_back_to_graham_min():
    """Narrow moat → klasik Graham min (eski davranış)."""
    t = build_valuation_triangle(
        "OXY", spot_price=50.0,
        dcf=_make_dcf(98.0),
        relative=_make_relative(60.0, 70.0),
        liquidation=_make_liquidation(ncav_ps=-40.0, tb_ps=35.0),  # asset-heavy
        moat_tier="narrow",
    )
    # Graham: min(98, 60, 35) = 35
    assert t.pessimistic_floor == pytest.approx(35.0)
    assert t.floor_source == "tangible_book"


def test_none_moat_uses_graham_min():
    """None moat (cyclical commodity) → Graham min."""
    t = build_valuation_triangle(
        "XOM", spot_price=100.0,
        dcf=_make_dcf(150.0),
        relative=_make_relative(120.0, 130.0),
        liquidation=_make_liquidation(ncav_ps=None, tb_ps=60.0),
        moat_tier="none",
    )
    assert t.pessimistic_floor == pytest.approx(60.0)
    assert t.floor_source == "tangible_book"


def test_no_moat_tier_defaults_to_graham_min_backward_compat():
    """moat_tier=None → eski davranış (geriye uyumlu)."""
    t = build_valuation_triangle(
        "X", spot_price=100.0,
        dcf=_make_dcf(150.0),
        relative=_make_relative(120.0, 140.0),
        liquidation=_make_liquidation(ncav_ps=-50.0, tb_ps=80.0),
        # moat_tier= yok → None
    )
    assert t.pessimistic_floor == pytest.approx(80.0)
    assert t.floor_source == "tangible_book"


def test_wide_moat_no_relative_fallback_to_graham():
    """Wide moat ama relative median yok → franchise hesaplanmaz, Graham fallback."""
    t = build_valuation_triangle(
        "X", spot_price=50.0,
        dcf=_make_dcf(100.0),
        relative=None,   # relative yok
        liquidation=_make_liquidation(ncav_ps=None, tb_ps=30.0),
        moat_tier="wide",
    )
    # Franchise hesaplanamadı → Graham: min(100, 30) = 30
    assert t.pessimistic_floor == pytest.approx(30.0)
    assert t.floor_source == "tangible_book"


# ---- Ders 5: Divergence diagnostic --------------------------------------

def test_divergence_aligned_when_dcf_and_relative_close():
    """DCF=100, Rel=105 → %5 fark → aligned, hiçbir cue yok."""
    t = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(95.0, 105.0),  # median 105
        liquidation=None,
        sector="Industrials",
    )
    assert t.divergence is not None
    assert t.divergence.level == "aligned"
    assert t.divergence.ratio == pytest.approx(0.05, abs=0.01)
    assert t.divergence.investigation_cues == []


def test_divergence_moderate_for_industrial():
    """DCF=100, Rel=130 → %30 fark → moderate (industrial threshold %20-50)."""
    t = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(120.0, 130.0),
        liquidation=None,
        sector="Industrials",
    )
    assert t.divergence.level == "moderate"
    assert t.divergence.ratio == pytest.approx(0.30, abs=0.01)


def test_divergence_high_for_industrial():
    """DCF=100, Rel=180 → %80 → high (industrial %50-100)."""
    t = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(170.0, 180.0),
        liquidation=None,
        sector="Industrials",
    )
    assert t.divergence.level == "high"
    # DCF lower → piyasa premium varsayımı cue'ları
    assert t.divergence.dcf_lower is True
    assert len(t.divergence.investigation_cues) >= 2


def test_divergence_extreme_for_industrial():
    """DCF=100, Rel=250 → %150 → extreme (industrial >%100)."""
    t = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(230.0, 250.0),
        liquidation=None,
        sector="Industrials",
    )
    assert t.divergence.level == "extreme"


def test_divergence_tech_sector_more_tolerant():
    """Tech için %80 high DEĞİL moderate (threshold %30/%70/%150)."""
    t_industrial = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(170.0, 180.0),
        liquidation=None,
        sector="Industrials",
    )
    t_tech = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(170.0, 180.0),
        liquidation=None,
        sector="Information Technology",
    )
    # Industrial'de %80 high; tech'te %80 hala high (>%70)
    assert t_industrial.divergence.level == "high"
    assert t_tech.divergence.level == "high"

    # %120 fark: industrial extreme, tech hala high
    t_ind_120 = build_valuation_triangle(
        "X", spot_price=90.0, dcf=_make_dcf(100.0),
        relative=_make_relative(210.0, 220.0),    # %120 fark
        liquidation=None, sector="Industrials",
    )
    t_tech_120 = build_valuation_triangle(
        "X", spot_price=90.0, dcf=_make_dcf(100.0),
        relative=_make_relative(210.0, 220.0),
        liquidation=None, sector="Information Technology",
    )
    assert t_ind_120.divergence.level == "extreme"   # industrial >%100 = extreme
    assert t_tech_120.divergence.level == "high"     # tech %120 < %150 threshold


def test_divergence_staples_strict_thresholds():
    """Consumer Staples için %50 fark zaten extreme (stable sector)."""
    t = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(140.0, 150.0),  # %50 fark
        liquidation=None,
        sector="Consumer Staples",
    )
    # Staples threshold: (0.15, 0.35, 0.70) → %50 → high
    assert t.divergence.level == "high"
    # Stable sector cue'sunda "investigate" var
    assert any("Stable" in c or "investigate" in c.lower()
               for c in t.divergence.investigation_cues)


def test_divergence_none_when_missing_components():
    """DCF veya Relative yoksa divergence None."""
    t = build_valuation_triangle(
        "X", spot_price=50.0,
        dcf=None, relative=_make_relative(100, 100),
        liquidation=None, sector="Industrials",
    )
    assert t.divergence is None


def test_divergence_dcf_higher_flags_aggressive_assumption():
    """DCF > Rel → dcf_lower=False, cue'lar 'agresif varsayım' yönünde."""
    t = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(300.0),
        relative=_make_relative(100.0, 100.0),   # %200 fark, DCF üstte
        liquidation=None,
        sector="Industrials",
    )
    d = t.divergence
    assert d.level == "extreme"
    assert d.dcf_lower is False
    assert any("agresif" in cue.lower() or "aşırı" in cue.lower()
               for cue in d.investigation_cues)


def test_divergence_interpretation_string_includes_percent():
    """Interpretation insan-okur bir cümle, yüzde + değerler görünür."""
    t = build_valuation_triangle(
        "X", spot_price=90.0,
        dcf=_make_dcf(100.0),
        relative=_make_relative(150.0, 160.0),
        liquidation=None,
        sector="Industrials",
    )
    assert "%60" in t.divergence.interpretation
    assert "100" in t.divergence.interpretation
    assert "160" in t.divergence.interpretation
