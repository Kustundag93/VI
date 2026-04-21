"""Sektör-aware expected concepts (Ders 7 Aşama 2).

Tüm ticker'lardan 27 concept'in her birini beklemek yanlış: bankalar `cogs`
raporlamaz (business model "goods" içermez), REIT'ler `inventory` tutmaz
(gayrimenkul stok değil), payment networks `capex` düşük (asset-light).
Bu "eksiklik" gerçek bug değil, sektör accounting özelliği.

Bu modül her GICS sektörü için BEKLENEN concept kümesini tanımlar.
DQI hesabında "gerçek gap" vs "expected gap" ayrımı buradan türetilir.

Kullanım:
    from vi.data_quality.sector_expectations import get_expected_concepts
    expected = get_expected_concepts("Financials")
    # bankalar için cogs, inventory, capex beklenmez

Referans:
    - GAAP accounting mali tablolarda sektör özelliği:
      bankalar/sigorta: interest income based, no cogs
      REIT: FFO/AFFO, NOI; no traditional cogs, low capex ratio
      utilities: regulatory accounting, large capex, stable margins
      payment networks: asset-light, minimal inventory/capex
"""
from __future__ import annotations

from typing import Iterable


# Tüm ticker'lar için beklenen minimum çekirdek (asgari):
# Her işletme raporlar (iflasa yakın olsa bile).
# NOT: `long_term_debt` bu listede DEĞİL — bankalar (JPM 2013+) "long-term
# debt" yerine "deposits + borrowings + long-term subordinated notes" kırılımı
# raporlar. Sektör-özel expected list'e eklendi (Financials hariç).
_UNIVERSAL_CORE: frozenset[str] = frozenset({
    "revenue",              # Her şirketin geliri vardır (ya da 0)
    "net_income",           # Her şirketin kârı/zararı vardır
    "total_assets",         # Bilanço şartı
    "total_equity",         # Bilanço şartı
    "cfo",                  # Cash flow statement her yerde var
    "diluted_shares",       # Publicly traded şirket için şart
    "retained_earnings",    # Equity component
    "pretax_income",        # Income statement
    "tax_expense",          # Tax reporting
    "interest_expense",     # Finansman maliyeti (0 olsa bile)
})

# Sektör-özel ADDITIONAL beklenen concept'ler.
# "Industrials" için traditional SG&A/COGS/inventory → beklenir.
# "Financials" için bunlar beklenmez (net interest margin modeli).
_SECTOR_ADDITIONAL: dict[str, frozenset[str]] = {
    "Information Technology": frozenset({
        "cogs", "sga", "capex", "ppe_net", "goodwill", "long_term_debt",
        "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization",
    }),
    "Communication Services": frozenset({
        "cogs", "sga", "capex", "ppe_net", "goodwill", "long_term_debt",
        "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization",
    }),
    "Consumer Discretionary": frozenset({
        "cogs", "sga", "capex", "inventory", "ppe_net", "long_term_debt",
        "goodwill", "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization", "current_assets", "current_liabilities",
    }),
    "Consumer Staples": frozenset({
        "cogs", "sga", "capex", "inventory", "ppe_net", "long_term_debt",
        "goodwill", "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization", "current_assets", "current_liabilities",
    }),
    "Health Care": frozenset({
        "cogs", "sga", "capex", "inventory", "ppe_net", "long_term_debt",
        "goodwill", "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization", "current_assets", "current_liabilities",
    }),
    "Industrials": frozenset({
        "cogs", "sga", "capex", "inventory", "ppe_net", "long_term_debt",
        "goodwill", "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization", "current_assets", "current_liabilities",
    }),
    "Materials": frozenset({
        "cogs", "sga", "capex", "inventory", "ppe_net", "long_term_debt",
        "goodwill", "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization", "current_assets", "current_liabilities",
    }),
    "Energy": frozenset({
        "cogs", "sga", "capex", "inventory", "ppe_net", "long_term_debt",
        "goodwill", "intangibles_ex_goodwill", "accounts_receivable",
        "depreciation_amortization", "current_assets", "current_liabilities",
    }),
    "Utilities": frozenset({
        # Utilities regulate accounting: cogs yerine operating_expenses,
        # inventory genelde düşük ama bazı utilities'de var. Conservative:
        "capex", "ppe_net", "long_term_debt",   # utility = huge capex + PP&E + debt
        "depreciation_amortization", "goodwill",
        "current_assets", "current_liabilities",
    }),
    "Financials": frozenset({
        # Bankalar/sigorta: interest income model.
        # cogs, inventory, capex, long_term_debt beklenmez; sga ve intangibles var.
        # long_term_debt: bankalar "deposits + borrowings" kırılımı raporlar,
        # JPM 2014+ LongTermDebt tag'i kullanmıyor. Expected gap.
        "goodwill",   # bankalar M&A yapıyor
        "intangibles_ex_goodwill",
        "sga",        # NoninterestExpense fallback (Ders 7 Aşama 5)
    }),
    "Real Estate": frozenset({
        # REIT: FFO/AFFO, no traditional cogs, low capex ratio
        "ppe_net",    # investment properties (RealEstateInvestmentPropertyNet)
        "long_term_debt",
        "depreciation_amortization",
        "goodwill",
    }),
}


def get_expected_concepts(sector: str | None) -> frozenset[str]:
    """Sektör için beklenen concept kümesi (universal core + sector additional).

    None veya bilinmeyen sektör → tüm 27 concept beklenir (konservatif).
    """
    if sector is None:
        # Bilinmeyen sektör → geniş varsayım
        return _UNIVERSAL_CORE | _ALL_CORE_EXTRAS
    extras = _SECTOR_ADDITIONAL.get(sector, _ALL_CORE_EXTRAS)
    return _UNIVERSAL_CORE | extras


def classify_gap(concept: str, sector: str | None) -> str:
    """Bir eksikliğin 'gerçek gap' mı 'expected gap' mi olduğunu söyler.

    Returns:
      'real_gap' — bu sektörde beklenir ama yok (resolver genişletilmeli)
      'expected_gap' — bu sektör accounting'inde zaten raporlanmaz (normal)
    """
    expected = get_expected_concepts(sector)
    return "real_gap" if concept in expected else "expected_gap"


# Yardımcı: tüm ekstra concept'lerin birleşimi (unknown sektör fallback için)
_ALL_CORE_EXTRAS: frozenset[str] = frozenset().union(*_SECTOR_ADDITIONAL.values())
