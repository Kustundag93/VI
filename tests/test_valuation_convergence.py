"""vi.valuation.convergence — triangle agreement metric testleri."""
from __future__ import annotations

import pytest

from vi.valuation.convergence import compute_convergence
from vi.valuation.triangle import ValuationTriangle


def _triangle(
    *,
    dcf=None, rel_pref=None, rel_med=None, ncav=None, tb=None, spot=None,
):
    return ValuationTriangle(
        ticker="X",
        spot_price=spot,
        dcf_per_share=dcf,
        relative_preferred_per_share=rel_pref,
        relative_median_per_share=rel_med,
        ncav_per_share=ncav,
        tangible_book_per_share=tb,
        pessimistic_floor=None,
        floor_source=None,
        mos_vs_dcf=None,
        mos_vs_relative_preferred=None,
        mos_vs_median_relative=None,
        mos_vs_floor=None,
    )


def test_high_convergence_tight_agreement():
    """3 metod $100 / $105 / $95 — CoV çok düşük → high."""
    tri = _triangle(dcf=100.0, rel_pref=105.0, tb=95.0)
    conv = compute_convergence(tri)
    assert conv.n_methods == 3
    assert conv.conviction_tier == "high"
    assert conv.convergence_score is not None
    assert conv.convergence_score > 0.9


def test_medium_convergence_moderate_disagreement():
    """$80 / $100 / $130 — CoV orta seviyede → medium."""
    tri = _triangle(dcf=80.0, rel_pref=100.0, tb=130.0)
    conv = compute_convergence(tri)
    assert conv.n_methods == 3
    # CoV ~ 0.25, max/min=1.625 — "high" eşiğini geçer (max/min>1.6) → medium
    assert conv.conviction_tier == "medium"


def test_low_convergence_wide_dispersion():
    """$30 / $100 / $300 — dağınık, tek metod güvenilmez."""
    tri = _triangle(dcf=30.0, rel_pref=100.0, tb=300.0)
    conv = compute_convergence(tri)
    assert conv.n_methods == 3
    assert conv.conviction_tier == "low"
    assert conv.max_over_min == pytest.approx(10.0)


def test_insufficient_single_method():
    """Tek metod → insufficient."""
    tri = _triangle(dcf=100.0)
    conv = compute_convergence(tri)
    assert conv.n_methods == 1
    assert conv.conviction_tier == "insufficient"
    assert conv.coefficient_of_variation is None
    assert conv.max_over_min is None


def test_negative_values_excluded():
    """Negatif NCAV / 0 DCF değerler dahil edilmez."""
    tri = _triangle(dcf=100.0, rel_pref=105.0, ncav=-50.0, tb=95.0)
    conv = compute_convergence(tri)
    # NCAV dahil edilmedi — 3 metod
    assert "ncav" not in conv.methods_used
    assert conv.n_methods == 3


def test_ncav_positive_included():
    """Pozitif NCAV (klasik Graham net-net) dahil edilir."""
    tri = _triangle(dcf=100.0, rel_pref=105.0, ncav=90.0, tb=95.0)
    conv = compute_convergence(tri)
    assert "ncav" in conv.methods_used
    assert conv.n_methods == 4


def test_spot_vs_median():
    """Spot median'ın altında → spot_below_median=True, MoS pozitif."""
    tri = _triangle(dcf=100.0, rel_pref=110.0, tb=90.0, spot=70.0)
    conv = compute_convergence(tri)
    assert conv.spot_below_median is True
    assert conv.mos_vs_median is not None
    assert conv.mos_vs_median > 0


def test_no_methods():
    """Hiç pozitif metod yok → insufficient, median None."""
    tri = _triangle()
    conv = compute_convergence(tri)
    assert conv.n_methods == 0
    assert conv.median_value is None
    assert conv.conviction_tier == "insufficient"


def test_convergence_score_clamped():
    """CoV > 1.0 olsa bile score 0 ile sınırlanır."""
    # Sık outlier — 1 / 100 / 1000 (CoV çok yüksek)
    tri = _triangle(dcf=1.0, rel_pref=100.0, tb=1000.0)
    conv = compute_convergence(tri)
    assert conv.convergence_score is not None
    assert 0.0 <= conv.convergence_score <= 1.0


def test_report_is_frozen():
    tri = _triangle(dcf=100.0, rel_pref=105.0)
    conv = compute_convergence(tri)
    with pytest.raises(Exception):  # FrozenInstanceError → dataclass frozen
        conv.n_methods = 99  # type: ignore[misc]
