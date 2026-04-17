"""Piotroski F-Score testleri — elle hesaplanmış fixture'lar."""
from __future__ import annotations

import pytest

from vi.metrics.piotroski import compute_piotroski


# "Mükemmel" şirket — 9/9 puan alması beklenir.
# 3 yıl (t-2=2021, t-1=2022, t=2023) ham veri.
PERFECT_T = dict(
    revenue=125.0, cogs=70.0, net_income=30.0, total_assets=230.0, cfo=33.0,
    long_term_debt=40.0, current_assets=90.0, current_liabilities=38.0,
    diluted_shares=10.0,
)
PERFECT_TM1 = dict(
    revenue=110.0, cogs=65.0, net_income=25.0, total_assets=220.0,
    long_term_debt=45.0, current_assets=85.0, current_liabilities=40.0,
    diluted_shares=10.0,
)
PERFECT_TM2 = dict(total_assets=200.0)


def test_perfect_company_scores_9():
    r = compute_piotroski(PERFECT_T, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.total == 9
    assert all(v == 1 for v in r.components.values())


def test_negative_net_income_fails_roa_and_droa():
    # NI negatif olursa F_ROA=0 ve F_ΔROA=0; F_ACCRUAL: CFO/TA vs negatif ROA — pozitifse 1
    data_t = {**PERFECT_T, "net_income": -5.0}
    r = compute_piotroski(data_t, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.components["f_roa"] == 0
    assert r.components["f_droa"] == 0
    # CFO/TA_{t-1} = 33/220 = 0.15 > ROA_t = -5/220 = -0.023 → F_ACCRUAL = 1
    assert r.components["f_accrual"] == 1


def test_negative_cfo_fails_f_cfo():
    data_t = {**PERFECT_T, "cfo": -1.0}
    r = compute_piotroski(data_t, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.components["f_cfo"] == 0


def test_share_issuance_fails_eq_offer():
    data_t = {**PERFECT_T, "diluted_shares": 11.0}   # artış
    r = compute_piotroski(data_t, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.components["eq_offer"] == 0


def test_share_count_equal_passes_eq_offer():
    # Spec: "yeni hisse ihraç edilmedi" → <= kabul
    data_t = {**PERFECT_T, "diluted_shares": 10.0}
    r = compute_piotroski(data_t, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.components["eq_offer"] == 1


def test_increasing_leverage_fails_f_dlever():
    # LT debt ratio'yu yükselt: t'de daha büyük LT debt
    data_t = {**PERFECT_T, "long_term_debt": 60.0}
    r = compute_piotroski(data_t, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    # t: 60/230 = 0.26; tm1: 45/220 = 0.205 → arttı → 0
    assert r.components["f_dlever"] == 0


def test_margin_decline_fails_f_dmargin():
    # COGS oranını yükseltelim → margin azalsın
    data_t = {**PERFECT_T, "cogs": 100.0}
    # GM_t = (125-100)/125 = 0.2; GM_tm1 = (110-65)/110 = 0.409 → düştü → 0
    r = compute_piotroski(data_t, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.components["f_dmargin"] == 0


def test_missing_required_field_returns_none():
    incomplete = {k: v for k, v in PERFECT_T.items() if k != "cfo"}
    r = compute_piotroski(incomplete, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is None


def test_missing_tm2_total_assets_returns_none():
    r = compute_piotroski(PERFECT_T, PERFECT_TM1, {}, 2023)
    assert r is None


def test_zero_assets_returns_none():
    tm2 = {"total_assets": 0.0}
    r = compute_piotroski(PERFECT_T, PERFECT_TM1, tm2, 2023)
    assert r is None


def test_total_is_sum_of_components():
    r = compute_piotroski(PERFECT_T, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.total == sum(r.components.values())
    assert 0 <= r.total <= 9


def test_decreasing_current_ratio_fails_f_dliquid():
    # CL'yi çok yükselt → current ratio düşsün
    data_t = {**PERFECT_T, "current_liabilities": 100.0}
    r = compute_piotroski(data_t, PERFECT_TM1, PERFECT_TM2, 2023)
    assert r is not None
    assert r.components["f_dliquid"] == 0
