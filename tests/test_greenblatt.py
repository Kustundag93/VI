"""Greenblatt ROC + klasik ROIC testleri."""
from __future__ import annotations

import pytest

from vi.metrics.greenblatt import (
    US_FEDERAL_CORPORATE_TAX_FALLBACK,
    compute_classical_roic, compute_greenblatt_roc,
    effective_tax_rate, trailing_effective_tax_rate,
)


HEALTHY_T = dict(
    ebit=200.0, current_assets=500.0, cash_and_equivalents=100.0,
    current_liabilities=250.0, short_term_debt=50.0, ppe_net=900.0,
    total_equity=800.0, long_term_debt=300.0,
    pretax_income=180.0, tax_expense=36.0,        # eff. tax ≈ 20%
    goodwill=50.0,
)
HEALTHY_TM1 = dict(
    ebit=180.0, current_assets=480.0, cash_and_equivalents=90.0,
    current_liabilities=240.0, short_term_debt=45.0, ppe_net=880.0,
    total_equity=780.0, long_term_debt=310.0,
    pretax_income=170.0, tax_expense=34.0,
    goodwill=50.0,
)
HEALTHY_TM2 = dict(
    pretax_income=160.0, tax_expense=32.0,        # eff. tax ≈ 20%
    total_equity=760.0, long_term_debt=320.0, short_term_debt=40.0,
    cash_and_equivalents=85.0,
)


# ---------- Greenblatt ROC ----

def test_greenblatt_roc_matches_manual_calc():
    r = compute_greenblatt_roc(HEALTHY_T, 2023)
    assert r is not None
    # NWC = (500-100) - (250-50) = 400 - 200 = 200
    # Net Fixed = 900; denom = 1100; ROC = 200/1100 ≈ 0.1818
    assert r.nwc == pytest.approx(200.0)
    assert r.net_fixed_assets == pytest.approx(900.0)
    assert r.roc == pytest.approx(200.0 / 1100.0)


def test_greenblatt_missing_field_returns_none():
    data = {k: v for k, v in HEALTHY_T.items() if k != "ppe_net"}
    assert compute_greenblatt_roc(data, 2023) is None


def test_greenblatt_zero_denominator_returns_none():
    # NWC + PPE = 0 olacak kombinasyon
    data = dict(
        ebit=100.0, current_assets=0.0, cash_and_equivalents=0.0,
        current_liabilities=0.0, short_term_debt=0.0, ppe_net=0.0,
    )
    assert compute_greenblatt_roc(data, 2023) is None


def test_greenblatt_negative_ebit_still_computes():
    """Negatif EBIT → negatif ROC döner; caller Stage A'da elemeli."""
    data = {**HEALTHY_T, "ebit": -50.0}
    r = compute_greenblatt_roc(data, 2023)
    assert r is not None
    assert r.roc < 0


# ---------- Effective tax rate ----

def test_effective_tax_rate_basic():
    assert effective_tax_rate({"pretax_income": 100.0, "tax_expense": 21.0}) == pytest.approx(0.21)


def test_effective_tax_rate_negative_pretax_returns_none():
    assert effective_tax_rate({"pretax_income": -10.0, "tax_expense": 0.0}) is None


def test_effective_tax_rate_missing_returns_none():
    assert effective_tax_rate({"pretax_income": 100.0}) is None


def test_trailing_tax_rate_averages_valid_years():
    d1 = {"pretax_income": 100.0, "tax_expense": 20.0}   # 20%
    d2 = {"pretax_income": 100.0, "tax_expense": 22.0}   # 22%
    d3 = {"pretax_income": 100.0, "tax_expense": 24.0}   # 24%
    assert trailing_effective_tax_rate(d1, d2, d3) == pytest.approx(0.22)


def test_trailing_tax_rate_fallback_when_all_invalid():
    d = {"pretax_income": -1.0, "tax_expense": 0.0}
    rate = trailing_effective_tax_rate(d, d, d)
    assert rate == US_FEDERAL_CORPORATE_TAX_FALLBACK


def test_trailing_tax_rate_partial_valid():
    # Bir yıl pretax negatif, iki yıl geçerli
    invalid = {"pretax_income": -5.0, "tax_expense": 0.0}
    valid1 = {"pretax_income": 100.0, "tax_expense": 20.0}
    valid2 = {"pretax_income": 100.0, "tax_expense": 22.0}
    assert trailing_effective_tax_rate(invalid, valid1, valid2) == pytest.approx(0.21)


# ---------- Klasik ROIC ----

def test_classical_roic_matches_manual():
    r = compute_classical_roic(HEALTHY_T, HEALTHY_TM1, HEALTHY_TM2, 2023)
    assert r is not None
    # 3-yıl ortalama eff. tax = (20+20+20)/3 = 20% (all ~%20)
    assert r.effective_tax_rate == pytest.approx(0.20, abs=0.01)
    # NOPAT = 200 * (1 - 0.20) = 160
    assert r.nopat == pytest.approx(160.0, abs=1.0)
    # IC_t = 800 + 300 + 50 - 100 = 1050
    assert r.invested_capital_t == pytest.approx(1050.0)
    # IC_tm1 = 780 + 310 + 45 - 90 = 1045
    assert r.invested_capital_tm1 == pytest.approx(1045.0)
    # Avg = 1047.5; ROIC ≈ 160/1047.5 ≈ 0.1527
    assert r.roic == pytest.approx(160.0 / 1047.5, abs=0.01)


def test_classical_roic_uses_fallback_when_tax_invalid():
    t = {**HEALTHY_T, "pretax_income": -1.0, "tax_expense": 0.0}
    tm1 = {**HEALTHY_TM1, "pretax_income": -1.0, "tax_expense": 0.0}
    tm2 = {**HEALTHY_TM2, "pretax_income": -1.0, "tax_expense": 0.0}
    r = compute_classical_roic(t, tm1, tm2, 2023)
    assert r is not None
    assert r.effective_tax_rate == US_FEDERAL_CORPORATE_TAX_FALLBACK


def test_classical_roic_missing_equity_returns_none():
    t = {k: v for k, v in HEALTHY_T.items() if k != "total_equity"}
    r = compute_classical_roic(t, HEALTHY_TM1, HEALTHY_TM2, 2023)
    assert r is None


def test_classical_roic_missing_ebit_returns_none():
    t = {k: v for k, v in HEALTHY_T.items() if k != "ebit"}
    r = compute_classical_roic(t, HEALTHY_TM1, HEALTHY_TM2, 2023)
    assert r is None


def test_classical_roic_negative_ebit_produces_negative_roic():
    t = {**HEALTHY_T, "ebit": -100.0}
    r = compute_classical_roic(t, HEALTHY_TM1, HEALTHY_TM2, 2023)
    assert r is not None
    assert r.roic < 0


def test_classical_roic_missing_short_term_debt_treated_as_zero():
    # ABNB 2022-2024: tag resolver short_term_debt bulamaz; sıfır kabul edilmeli
    t = {k: v for k, v in HEALTHY_T.items() if k != "short_term_debt"}
    tm1 = {k: v for k, v in HEALTHY_TM1.items() if k != "short_term_debt"}
    tm2 = {k: v for k, v in HEALTHY_TM2.items() if k != "short_term_debt"}
    r = compute_classical_roic(t, tm1, tm2, 2023)
    assert r is not None
    # IC_t = 800 + 300 + 0 - 100 = 1000 (STD=0 varsayımı)
    assert r.invested_capital_t == pytest.approx(1000.0)


def test_greenblatt_missing_short_term_debt_treated_as_zero():
    data = {k: v for k, v in HEALTHY_T.items() if k != "short_term_debt"}
    r = compute_greenblatt_roc(data, 2023)
    assert r is not None
    # NWC = (500-100) - (250-0) = 400 - 250 = 150
    assert r.nwc == pytest.approx(150.0)
