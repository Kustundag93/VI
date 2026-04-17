"""Beneish M-Score testleri."""
from __future__ import annotations

import pytest

from vi.metrics.beneish import compute_beneish_m_score


# Stabil, manipule edilmemiş şirket örneği — M-Score < -1.49 beklenir (sağlıklı).
CLEAN_T = dict(
    revenue=1000.0, cogs=600.0, accounts_receivable=100.0,
    total_assets=2000.0, current_assets=500.0, ppe_net=900.0,
    long_term_securities=200.0, depreciation_amortization=50.0,
    sga=150.0, long_term_debt=300.0, current_liabilities=250.0,
    cfo=180.0, income_from_continuing_operations=170.0,
)
CLEAN_TM1 = dict(
    revenue=950.0, cogs=570.0, accounts_receivable=95.0,
    total_assets=1950.0, current_assets=480.0, ppe_net=880.0,
    long_term_securities=190.0, depreciation_amortization=48.0,
    sga=143.0, long_term_debt=310.0, current_liabilities=245.0,
)


def test_clean_company_has_low_m_score():
    r = compute_beneish_m_score(CLEAN_T, CLEAN_TM1, 2023)
    assert r is not None
    # Stabil şirket eşik altı olmalı
    assert r.m_score < -1.49


def test_m_score_matches_formula():
    r = compute_beneish_m_score(CLEAN_T, CLEAN_TM1, 2023)
    assert r is not None
    expected = (
        -4.84
        + 0.92 * r.indices["dsri"]
        + 0.528 * r.indices["gmi"]
        + 0.404 * r.indices["aqi"]
        + 0.892 * r.indices["sgi"]
        + 0.115 * r.indices["depi"]
        - 0.172 * r.indices["sgai"]
        + 4.679 * r.indices["tata"]
        - 0.327 * r.indices["lvgi"]
    )
    assert r.m_score == pytest.approx(expected)


def test_sgi_equals_revenue_ratio():
    r = compute_beneish_m_score(CLEAN_T, CLEAN_TM1, 2023)
    assert r is not None
    assert r.indices["sgi"] == pytest.approx(1000.0 / 950.0)


def test_negative_current_gross_margin_returns_none():
    # Current year gross margin negatif → Beneish anlamsız
    data_t = {**CLEAN_T, "cogs": 1100.0}   # COGS > Revenue
    r = compute_beneish_m_score(data_t, CLEAN_TM1, 2023)
    assert r is None


def test_missing_field_returns_none():
    incomplete = {k: v for k, v in CLEAN_T.items() if k != "accounts_receivable"}
    r = compute_beneish_m_score(incomplete, CLEAN_TM1, 2023)
    assert r is None


def test_tata_v2_is_cash_flow_based():
    """TATA V2 = (IncomeContOps_t - CFO_t) / TA_t"""
    r = compute_beneish_m_score(CLEAN_T, CLEAN_TM1, 2023)
    assert r is not None
    expected = (170.0 - 180.0) / 2000.0
    assert r.indices["tata"] == pytest.approx(expected)


def test_all_eight_indices_present():
    r = compute_beneish_m_score(CLEAN_T, CLEAN_TM1, 2023)
    assert r is not None
    assert set(r.indices.keys()) == {
        "dsri", "gmi", "aqi", "sgi", "depi", "sgai", "tata", "lvgi"
    }


def test_zero_revenue_returns_none():
    data_t = {**CLEAN_T, "revenue": 0.0}
    r = compute_beneish_m_score(data_t, CLEAN_TM1, 2023)
    assert r is None
