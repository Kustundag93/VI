"""Kelly position sizing testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.kelly import (
    KELLY_MATRIX, MIN_CONVICTION, PORTFOLIO_CAP,
    suggest_position_size, suggest_size_from_thesis,
)
from vi.thesis import PremortemScenario, Thesis


# ---- Spec matrix coverage ----

def test_matrix_covers_all_actionable_cells():
    """3-5 conviction × 1-5 risk = 15 kombinasyon."""
    for conviction in (3, 4, 5):
        for risk in (1, 2, 3, 4, 5):
            assert (conviction, risk) in KELLY_MATRIX


def test_risk_1_and_2_are_equal():
    """Spec: Risk 1-2 aynı bucket."""
    for c in (3, 4, 5):
        assert KELLY_MATRIX[(c, 1)] == KELLY_MATRIX[(c, 2)]


def test_risk_4_and_5_are_equal():
    for c in (3, 4, 5):
        assert KELLY_MATRIX[(c, 4)] == KELLY_MATRIX[(c, 5)]


def test_higher_conviction_gives_higher_size():
    for risk in (1, 3, 5):
        sizes = [KELLY_MATRIX[(c, risk)][1] for c in (3, 4, 5)]
        assert sizes[0] < sizes[1] < sizes[2]


def test_higher_risk_gives_lower_size():
    for conviction in (3, 4, 5):
        s_low = KELLY_MATRIX[(conviction, 1)][1]
        s_mid = KELLY_MATRIX[(conviction, 3)][1]
        s_high = KELLY_MATRIX[(conviction, 5)][1]
        assert s_low > s_mid > s_high


def test_max_size_caps_at_portfolio_cap():
    """Spec: conviction 5 × risk 1-2 = 12-15% — üst sınır tavana değiyor."""
    _, max_ = KELLY_MATRIX[(5, 1)]
    assert max_ <= PORTFOLIO_CAP


# ---- Conviction gate ----

def test_conviction_too_low_not_actionable():
    for c in (1, 2):
        for r in (1, 3, 5):
            s = suggest_position_size(c, r)
            assert s.is_actionable is False
            assert s.recommended_fraction is None
            assert "Pozisyon açılmaz" in s.rationale


def test_conviction_3_minimum_actionable():
    s = suggest_position_size(3, 3)
    assert s.is_actionable is True
    assert s.recommended_fraction is not None


# ---- Size computation ----

def test_midpoint_strategy():
    """Conviction 4, Risk 3 → 6-8%, midpoint = 7%."""
    s = suggest_position_size(4, 3, strategy="midpoint")
    assert s.recommended_fraction == pytest.approx(0.07)


def test_conservative_strategy():
    """Conservative = range.min."""
    s = suggest_position_size(4, 3, strategy="conservative")
    assert s.recommended_fraction == pytest.approx(0.06)


def test_aggressive_strategy():
    """Aggressive = range.max."""
    s = suggest_position_size(4, 3, strategy="aggressive")
    assert s.recommended_fraction == pytest.approx(0.08)


def test_invalid_strategy_raises():
    with pytest.raises(ValueError):
        suggest_position_size(4, 3, strategy="yolo")


# ---- Portfolio cap ----

def test_recommendation_capped_at_15pct():
    """Conviction 5, Risk 1, aggressive → matrix max 15%, equals cap."""
    s = suggest_position_size(5, 1, strategy="aggressive")
    assert s.recommended_fraction == pytest.approx(PORTFOLIO_CAP)
    # Matrix max is 0.15, cap is 0.15 → not capped (equal)
    assert s.was_capped is False


def test_aggressive_in_highest_cell_at_cap_but_not_above():
    """Highest matrix value == PORTFOLIO_CAP, so was_capped False."""
    s = suggest_position_size(5, 2, strategy="aggressive")
    assert s.recommended_fraction == pytest.approx(PORTFOLIO_CAP)
    assert s.was_capped is False


# ---- Dollar amounts ----

def test_dollar_amount_computed_when_portfolio_given():
    s = suggest_position_size(4, 3, portfolio_value=50_000, strategy="midpoint")
    # 7% of 50k = 3500
    assert s.dollar_amount == pytest.approx(3_500)


def test_dollar_amount_none_without_portfolio():
    s = suggest_position_size(4, 3, strategy="midpoint")
    assert s.dollar_amount is None


def test_dollar_zero_portfolio():
    s = suggest_position_size(4, 3, portfolio_value=0)
    assert s.dollar_amount == 0


def test_negative_portfolio_raises():
    with pytest.raises(ValueError):
        suggest_position_size(4, 3, portfolio_value=-1000)


# ---- Input validation ----

def test_invalid_conviction_raises():
    with pytest.raises(ValueError):
        suggest_position_size(0, 3)
    with pytest.raises(ValueError):
        suggest_position_size(6, 3)


def test_invalid_risk_raises():
    with pytest.raises(ValueError):
        suggest_position_size(3, 0)
    with pytest.raises(ValueError):
        suggest_position_size(3, 6)


# ---- Rationale strings ----

def test_rationale_includes_matrix_range():
    s = suggest_position_size(4, 3, strategy="midpoint")
    assert "6-8%" in s.rationale
    assert "midpoint" in s.rationale


def test_rationale_explains_low_conviction():
    s = suggest_position_size(2, 3)
    assert "Conviction 2" in s.rationale
    assert "Pozisyon açılmaz" in s.rationale


# ---- Thesis integration ----

def _valid_thesis(conviction=4, risk=3, status="complete") -> Thesis:
    return Thesis(
        ticker="TEST",
        created_date="2026-04-17",
        market_view="market view",
        own_view="own view",
        divergence_reason="divergence",
        invalidation_criteria=["criterion 1"],
        conviction_score=conviction, risk_score=risk,
        premortem_scenarios=[
            PremortemScenario("a", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("b", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("c", probability=0.2, expected_loss_pct=0.4),
        ],
        status=status,
        notes="note" if status == "passed" else "",
    )


def test_thesis_complete_produces_actionable_size():
    t = _valid_thesis(conviction=4, risk=3)
    s = suggest_size_from_thesis(t, portfolio_value=50_000)
    assert s.is_actionable is True
    assert s.recommended_fraction == pytest.approx(0.07)


def test_thesis_passed_not_actionable():
    t = _valid_thesis(conviction=5, risk=2, status="passed")
    s = suggest_size_from_thesis(t, portfolio_value=50_000)
    assert s.is_actionable is False
    assert "status='passed'" in s.rationale


def test_thesis_draft_not_actionable():
    # draft status allows fewer premortem
    t = Thesis(
        ticker="T", created_date="2026-04-17",
        market_view="m", own_view="o", divergence_reason="d",
        invalidation_criteria=["c"],
        conviction_score=5, risk_score=1,
        premortem_scenarios=[],
        status="draft",
    )
    s = suggest_size_from_thesis(t)
    assert s.is_actionable is False
    assert "status='draft'" in s.rationale


def test_thesis_low_conviction_still_gated():
    t = _valid_thesis(conviction=2, risk=1)
    s = suggest_size_from_thesis(t, portfolio_value=50_000)
    assert s.is_actionable is False
    # Conviction gate kicks in, not status gate
    assert "Conviction 2" in s.rationale


# ---- Realistic demo check ----

def test_realistic_50k_portfolio_position_size():
    """$50K portfolio, conviction 4, risk 3 → $3500 position (7%)."""
    s = suggest_position_size(4, 3, portfolio_value=50_000)
    assert s.dollar_amount == pytest.approx(3_500)
    assert 0.04 <= s.recommended_fraction <= 0.15
