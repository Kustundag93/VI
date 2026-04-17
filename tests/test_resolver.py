"""Tag resolver smoke testleri.

SEC companyfacts JSON'unu taklit eden minimal fixtures üretir ve resolve()'ın
tüm step türlerini (tek tag, add, add_or_zero, sum_if_any, default) doğrular.
"""
from __future__ import annotations

import pytest

from vi.resolver import CONCEPTS, resolve, resolve_with_source


def _facts(us_gaap: dict) -> dict:
    return {"cik": 1, "entityName": "TestCo", "facts": {"us-gaap": us_gaap}}


def _entry(val, fy=2024, fp="FY", filed="2025-02-01", accn="0000001-25-000001", unit="USD"):
    return {
        "val": val,
        "fy": fy,
        "fp": fp,
        "form": "10-K",
        "filed": filed,
        "accn": accn,
        "_unit": unit,  # marker for test helper below
    }


def _tag(entries, default_unit="USD") -> dict:
    units: dict[str, list] = {}
    for e in entries:
        u = e.pop("_unit", default_unit)
        units.setdefault(u, []).append(e)
    return {"units": units}


def test_concept_count_matches_spec():
    # 9 Piotroski + 6 Beneish + 8 Greenblatt +
    # 4 valuation/quality/health (capex, inventory, retained_earnings, interest_expense) = 27
    assert len(CONCEPTS) == 27


def test_single_tag_primary_resolves():
    facts = _facts({"Revenues": _tag([_entry(100.0)])})
    assert resolve("revenue", facts, 2024) == 100.0


def test_first_tag_in_chain_wins_over_later_tags():
    facts = _facts({
        "RevenueFromContractWithCustomerExcludingAssessedTax": _tag([_entry(150.0)]),
        "Revenues": _tag([_entry(100.0)]),
    })
    # ASC 606 tag zincirin başında — kazanmalı
    assert resolve("revenue", facts, 2024) == 150.0


def test_fallback_to_second_tag_when_first_missing():
    facts = _facts({"Revenues": _tag([_entry(42.0)])})  # ASC 606 yok
    assert resolve("revenue", facts, 2024) == 42.0


def test_latest_filed_wins_for_amendments():
    # 10-K sonra 10-K/A ile düzeltildi → latest filedAt kazanır
    facts = _facts({
        "Assets": _tag([
            _entry(1000.0, filed="2025-02-01", accn="orig"),
            _entry(1050.0, filed="2025-06-15", accn="amendment"),
        ])
    })
    r = resolve_with_source("total_assets", facts, 2024)
    assert r is not None
    assert r.value == 1050.0
    assert r.accession == "amendment"


def test_fiscal_year_mismatch_does_not_match():
    facts = _facts({"Assets": _tag([_entry(1000.0, fy=2023)])})
    assert resolve("total_assets", facts, 2024) is None


def test_period_mismatch_does_not_match():
    facts = _facts({"Assets": _tag([_entry(1000.0, fp="Q1")])})
    assert resolve("total_assets", facts, 2024, period="FY") is None


def test_add_step_requires_all_components():
    # long_term_debt #2: LongTermDebtNoncurrent + (LongTermDebtCurrent or 0)
    # LongTermDebt yok → #2'ye düşer. Noncurrent var, Current yok → 0 say.
    facts = _facts({"LongTermDebtNoncurrent": _tag([_entry(500.0)])})
    assert resolve("long_term_debt", facts, 2024) == 500.0


def test_add_or_zero_adds_when_present():
    facts = _facts({
        "LongTermDebtNoncurrent": _tag([_entry(500.0)]),
        "LongTermDebtCurrent": _tag([_entry(50.0)]),
    })
    assert resolve("long_term_debt", facts, 2024) == 550.0


def test_add_step_fails_if_required_missing():
    # sga #2: G&A + Selling (her ikisi zorunlu). Sadece biri varsa step başarısız.
    facts = _facts({"GeneralAndAdministrativeExpense": _tag([_entry(10.0)])})
    # SellingGeneralAndAdministrativeExpense de yok → sonuç None
    assert resolve("sga", facts, 2024) is None


def test_sum_if_any_step_succeeds_with_one_component():
    # long_term_securities #3: AFS or HTM (en az biri)
    facts = _facts({
        "AvailableForSaleSecuritiesNoncurrent": _tag([_entry(300.0)]),
        # HeldToMaturity yok
    })
    # Ama önce step #1 (LongTermInvestments) ve #2 (MarketableSecuritiesNoncurrent)
    # denenir, yoklar → #3'e düşer → 300 dönmeli
    assert resolve("long_term_securities", facts, 2024) == 300.0


def test_default_if_missing_for_goodwill():
    facts = _facts({})  # hiçbir şey yok
    # Goodwill yoksa 0 (Bölüm 5.5)
    r = resolve_with_source("goodwill", facts, 2024)
    assert r is not None
    assert r.value == 0.0
    assert r.source_tag == "<default>"


def test_default_if_missing_for_long_term_securities():
    facts = _facts({})
    assert resolve("long_term_securities", facts, 2024) == 0.0


def test_returns_none_when_no_fallback_and_no_default():
    facts = _facts({})
    assert resolve("revenue", facts, 2024) is None


def test_unknown_concept_raises():
    with pytest.raises(KeyError):
        resolve("not_a_concept", _facts({}), 2024)


def test_invalid_period_raises():
    with pytest.raises(ValueError):
        resolve("revenue", _facts({}), 2024, period="Q4")  # Q4 SEC fp'de yok


def test_shares_unit_is_supported():
    # Diluted shares "shares" unit'i altında raporlanır
    facts = _facts({
        "WeightedAverageNumberOfDilutedSharesOutstanding": _tag(
            [_entry(1_000_000, unit="shares")], default_unit="shares"
        )
    })
    assert resolve("diluted_shares", facts, 2024) == 1_000_000.0


def test_source_tag_recorded_for_composite_step():
    facts = _facts({
        "GeneralAndAdministrativeExpense": _tag([_entry(10.0)]),
        "SellingAndMarketingExpense": _tag([_entry(20.0)]),
    })
    r = resolve_with_source("sga", facts, 2024)
    assert r is not None
    assert r.value == 30.0
    assert "GeneralAndAdministrativeExpense" in r.source_tag
    assert "SellingAndMarketingExpense" in r.source_tag


def test_ebit_primary_operating_income():
    facts = _facts({"OperatingIncomeLoss": _tag([_entry(250.0)])})
    assert resolve("ebit", facts, 2024) == 250.0
