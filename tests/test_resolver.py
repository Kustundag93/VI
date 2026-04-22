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
    # Add step semantiği: `add` listesindeki her tag zorunlu; sadece biri varsa
    # step başarısız olur. `long_term_debt` chain'inin 2. adımı bunu test eder:
    #   {"add": ["LongTermDebtNoncurrent"], "add_or_zero": ["LongTermDebtCurrent"]}
    # Burada `LongTermDebtNoncurrent` eksik → add step fail. Chain'deki diğer
    # adımlar (LongTermDebt tag, vs.) da yok → None dönmeli.
    facts = _facts({
        # Sadece optional tag var, required yok → step başarısız
        "LongTermDebtCurrent": _tag([_entry(50.0)]),
    })
    # Hiçbir chain adımı resolve edemiyor → default 0 dönmemeli mi? Hayır:
    # long_term_debt için DEFAULT_IF_MISSING=0 tanımlı, dolayısıyla resolve=0.
    # Add step fail mekaniğini test etmek için ham step fonksiyonunu çağırırız.
    from vi.resolver import _extract_us_gaap, _resolve_step
    us_gaap = _extract_us_gaap(facts)
    step = {"add": ["LongTermDebtNoncurrent"], "add_or_zero": ["LongTermDebtCurrent"]}
    assert _resolve_step(step, us_gaap, 2024, "FY") is None


def test_sga_partial_via_sum_if_any():
    # 2026-04-22 universe gap fix: sga chain artık sum_if_any fallback içerir.
    # Şirket yalnızca G&A raporluyor, Selling ayrı tag'de yoksa → sum_if_any
    # adımı G&A değerini alır (partial SGA proxy). Amazon-style coverage.
    facts = _facts({"GeneralAndAdministrativeExpense": _tag([_entry(10.0)])})
    assert resolve("sga", facts, 2024) == 10.0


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


def test_long_term_debt_falls_back_to_unsecured():
    # ADI 2010-2022: sadece UnsecuredLongTermDebt raporlanır
    facts = _facts({"UnsecuredLongTermDebt": _tag([_entry(6_253_212_000.0)])})
    r = resolve_with_source("long_term_debt", facts, 2024)
    assert r is not None
    assert r.value == 6_253_212_000.0
    assert r.source_tag == "UnsecuredLongTermDebt"


def test_long_term_debt_primary_tag_wins_over_unsecured():
    # Önceki fallback zincirleri varsa UnsecuredLongTermDebt son çare olarak kalır
    facts = _facts({
        "LongTermDebt": _tag([_entry(5_000_000_000.0)]),
        "UnsecuredLongTermDebt": _tag([_entry(6_000_000_000.0)]),
    })
    assert resolve("long_term_debt", facts, 2024) == 5_000_000_000.0


def test_net_income_falls_back_to_common_stockholders_basic():
    # BKNG 2013+ sadece NetIncomeLossAvailableToCommonStockholdersBasic raporlar
    facts = _facts({
        "NetIncomeLossAvailableToCommonStockholdersBasic": _tag([_entry(1_390_422_000.0)]),
    })
    r = resolve_with_source("net_income", facts, 2024)
    assert r is not None
    assert r.value == 1_390_422_000.0
    assert r.source_tag == "NetIncomeLossAvailableToCommonStockholdersBasic"


def test_net_income_primary_tag_wins_over_common_stockholders():
    facts = _facts({
        "NetIncomeLoss": _tag([_entry(1_000.0)]),
        "NetIncomeLossAvailableToCommonStockholdersBasic": _tag([_entry(900.0)]),
    })
    assert resolve("net_income", facts, 2024) == 1_000.0


def test_long_term_debt_falls_back_to_convertible_long_term_notes():
    # AKAM/DDOG: finansman tamamen convertible notes ile
    facts = _facts({"ConvertibleLongTermNotesPayable": _tag([_entry(4_105_355_000.0)])})
    r = resolve_with_source("long_term_debt", facts, 2024)
    assert r is not None
    assert r.value == 4_105_355_000.0
    assert r.source_tag == "ConvertibleLongTermNotesPayable"


def test_long_term_debt_falls_back_to_senior_notes_noncurrent():
    # Senior notes raporlayan firma: sadece Noncurrent portion LT debt'tir.
    facts = _facts({
        "SeniorNotesNoncurrent": _tag([_entry(800.0)]),
        "SeniorNotesCurrent": _tag([_entry(200.0)]),
    })
    r = resolve_with_source("long_term_debt", facts, 2024)
    assert r is not None
    assert r.value == 800.0
    assert r.source_tag == "SeniorNotesNoncurrent"


def test_long_term_debt_default_zero_for_debt_free_firm():
    # ANET/ALGN/DECK: tamamen debt-free (sadece operating lease); 11 fallback
    # de başarısız olunca default 0.
    facts = _facts({})
    r = resolve_with_source("long_term_debt", facts, 2024)
    assert r is not None
    assert r.value == 0.0
    assert r.source_tag == "<default>"


def test_long_term_debt_primary_tag_wins_over_convertible_default():
    facts = _facts({
        "LongTermDebt": _tag([_entry(3_000_000_000.0)]),
        "ConvertibleLongTermNotesPayable": _tag([_entry(4_000_000_000.0)]),
    })
    assert resolve("long_term_debt", facts, 2024) == 3_000_000_000.0


def test_cogs_falls_back_to_excluding_dda():
    # BALL/CASY: CogS D&A hariç raporlan\u0131r
    facts = _facts({
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization":
            _tag([_entry(9_354_000_000.0)]),
    })
    r = resolve_with_source("cogs", facts, 2024)
    assert r is not None
    assert r.value == 9_354_000_000.0


def test_cogs_falls_back_to_costs_and_expenses():
    # CHRW/CDNS: hizmet firmas\u0131, toplam operating cost
    facts = _facts({"CostsAndExpenses": _tag([_entry(17_055_815_000.0)])})
    r = resolve_with_source("cogs", facts, 2024)
    assert r is not None
    assert r.value == 17_055_815_000.0
    assert r.source_tag == "CostsAndExpenses"


def test_cogs_falls_back_to_operating_expenses_last():
    # BKNG: OperatingExpenses son \u00e7are
    facts = _facts({"OperatingExpenses": _tag([_entry(16_184_000_000.0)])})
    r = resolve_with_source("cogs", facts, 2024)
    assert r is not None
    assert r.value == 16_184_000_000.0


def test_cogs_primary_tag_wins_over_services_fallback():
    # CostOfGoodsAndServicesSold varsa CostsAndExpenses'e d\u00fc\u015fmez
    facts = _facts({
        "CostOfGoodsAndServicesSold": _tag([_entry(1000.0)]),
        "CostsAndExpenses": _tag([_entry(9999.0)]),
        "OperatingExpenses": _tag([_entry(8888.0)]),
    })
    assert resolve("cogs", facts, 2024) == 1000.0


# ---- Ders 7 Aşama 5: banking/REIT fallback + dei namespace ----

def test_sga_falls_back_to_noninterest_expense_for_banks():
    """JPM/BAC gibi bankalar SGA yerine NoninterestExpense raporlar."""
    facts = _facts({"NoninterestExpense": _tag([_entry(54_951_000_000.0)])})
    r = resolve_with_source("sga", facts, 2024)
    assert r is not None
    assert r.value == 54_951_000_000.0
    assert r.source_tag == "NoninterestExpense"


def test_sga_primary_still_wins_over_noninterest():
    """Industrial için primary SGA tag'ı noninterest fallback'e tercih edilir."""
    facts = _facts({
        "SellingGeneralAndAdministrativeExpense": _tag([_entry(1_000_000.0)]),
        "NoninterestExpense": _tag([_entry(5_000_000.0)]),
    })
    r = resolve_with_source("sga", facts, 2024)
    assert r.source_tag == "SellingGeneralAndAdministrativeExpense"


def test_ppe_net_falls_back_to_real_estate_for_reit():
    """DLR/O gibi REIT'ler PPE yerine RealEstateInvestmentPropertyNet raporlar."""
    facts = _facts({"RealEstateInvestmentPropertyNet": _tag([_entry(20_000_000_000.0)])})
    r = resolve_with_source("ppe_net", facts, 2024)
    assert r is not None
    assert r.value == 20_000_000_000.0
    assert r.source_tag == "RealEstateInvestmentPropertyNet"


def test_ppe_net_primary_wins_for_industrial():
    facts = _facts({
        "PropertyPlantAndEquipmentNet": _tag([_entry(500_000_000.0)]),
        "RealEstateInvestmentPropertyNet": _tag([_entry(9_999_999_999.0)]),
    })
    r = resolve_with_source("ppe_net", facts, 2024)
    assert r.source_tag == "PropertyPlantAndEquipmentNet"


def test_resolver_reads_dei_namespace():
    """V gibi dual-class şirketler share outstanding'i dei namespace'inde raporlar."""
    # dei namespace'de tag
    facts = {
        "facts": {
            "us-gaap": {},   # us-gaap boş
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {
                        "shares": [{
                            "fy": 2024, "fp": "FY", "end": "2024-12-31",
                            "val": 1_000_000_000.0, "filed": "2025-02-01",
                        }],
                    },
                },
            },
        },
    }
    r = resolve_with_source("diluted_shares", facts, 2024)
    assert r is not None
    assert r.value == 1_000_000_000.0
    assert r.source_tag == "EntityCommonStockSharesOutstanding"
