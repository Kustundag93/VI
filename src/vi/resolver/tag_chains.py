"""23 logical concept × us-gaap tag fallback zincirleri.

Kaynaklar:
- Bölüm 3.3 (Piotroski — 9 concept)
- Bölüm 4.4 (Beneish — 6 yeni concept)
- Bölüm 5.5 (Greenblatt — 8 yeni concept)

Chain elemanları:
  * str                               → tek us-gaap tag
  * {"add": [...]}                    → tüm tag'lar bulunmalı; sonuç = toplam
  * {"add": [...], "add_or_zero": [...]}
                                      → add zorunlu; add_or_zero bulunmazsa 0
  * {"sum_if_any": [...]}             → en az biri bulunmalı; bulunanlar toplanır

DEFAULT_IF_MISSING içindeki concept'ler, tüm fallback'ler başarısız olsa bile
belirtilen default değeri döner (ör. goodwill yoksa 0).
"""
from __future__ import annotations

from typing import Any

# --- Piotroski (9 concept) -------------------------------------------------

_PIOTROSKI: dict[str, list[Any]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",   # ASC 606, 2018+
        "RevenueFromContractWithCustomerIncludingAssessedTax",   # ASC 606, 2018+
        "Revenues",                                              # Jenerik
        "SalesRevenueNet",                                       # Pre-2018
        "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
    ],
    "cogs": [
        "CostOfGoodsAndServicesSold",   # Modern, birleşik
        "CostOfRevenue",                # Tech şirketleri
        "CostOfGoodsSold",              # Eski
        "CostOfServices",               # Eski, servis
    ],
    "net_income": [
        "NetIncomeLoss",
        "ProfitLoss",
    ],
    "total_assets": [
        "Assets",
    ],
    "cfo": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "long_term_debt": [
        "LongTermDebt",
        {"add": ["LongTermDebtNoncurrent"], "add_or_zero": ["LongTermDebtCurrent"]},
        # Accenture/lease-heavy şirketler: debt ve capital lease'i tek satırda raporlar
        "LongTermDebtAndCapitalLeaseObligations",
        {"add": ["LongTermDebtAndCapitalLeaseObligations"],
         "add_or_zero": ["LongTermDebtAndCapitalLeaseObligationsCurrent"]},
    ],
    "current_assets": [
        "AssetsCurrent",
    ],
    "current_liabilities": [
        "LiabilitiesCurrent",
    ],
    "diluted_shares": [
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfSharesOutstandingBasic",
    ],
}

# --- Beneish (6 yeni concept) ---------------------------------------------

_BENEISH: dict[str, list[Any]] = {
    "accounts_receivable": [
        "AccountsReceivableNetCurrent",
        "AccountsReceivableNet",
        "ReceivablesNetCurrent",
    ],
    "ppe_net": [
        "PropertyPlantAndEquipmentNet",
    ],
    # AQI için kritik (Apple/MSFT tipi şirketler). Yoksa 0 fallback.
    "long_term_securities": [
        "LongTermInvestments",
        "MarketableSecuritiesNoncurrent",
        {"sum_if_any": [
            "AvailableForSaleSecuritiesNoncurrent",
            "HeldToMaturitySecuritiesNoncurrent",
        ]},
    ],
    "depreciation_amortization": [
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        {"add": ["Depreciation"], "add_or_zero": ["AmortizationOfIntangibleAssets"]},
    ],
    "sga": [
        "SellingGeneralAndAdministrativeExpense",
        {"add": ["GeneralAndAdministrativeExpense", "SellingAndMarketingExpense"]},
    ],
    "income_from_continuing_operations": [
        "IncomeLossFromContinuingOperations",
        "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest",
        "NetIncomeLoss",   # discontinued ops yoksa eşdeğer — son çare
    ],
}

# --- Greenblatt / klasik ROIC (8 yeni concept) ----------------------------

_GREENBLATT: dict[str, list[Any]] = {
    "ebit": [
        "OperatingIncomeLoss",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        # Türev fallback: pretax + interest
        {"add": [
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
            "InterestExpense",
        ]},
    ],
    "cash_and_equivalents": [
        "CashAndCashEquivalentsAtCarryingValue",
        "Cash",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ],
    "short_term_debt": [
        "ShortTermBorrowings",
        {"add": ["CommercialPaper", "NotesPayableCurrent"]},
        "DebtCurrent",
        "LongTermDebtCurrent",          # current portion of LT debt
        # Capital-lease heavy şirketler
        "LongTermDebtAndCapitalLeaseObligationsCurrent",
        "NotesPayableCurrent",          # standalone notes
    ],
    "goodwill": [
        "Goodwill",
    ],
    "intangibles_ex_goodwill": [
        "IntangibleAssetsNetExcludingGoodwill",
        {"add": [
            "FiniteLivedIntangibleAssetsNet",
            "IndefiniteLivedIntangibleAssetsExcludingGoodwill",
        ]},
    ],
    "tax_expense": [
        "IncomeTaxExpenseBenefit",
    ],
    "pretax_income": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ],
    "total_equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ],
}

# --- Layer 2 valuation extensions -----------------------------------------

_VALUATION: dict[str, list[Any]] = {
    # CapEx — cash flow statement positive magnitude konvansiyonu
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
    ],
    # Inventory — earnings quality (DSO karşılığı inventory days trend) için
    "inventory": [
        "InventoryNet",
        "Inventory",
    ],
    # Retained Earnings — Altman Z-Score B component için
    "retained_earnings": [
        "RetainedEarningsAccumulatedDeficit",
        "RetainedEarnings",
    ],
    # Interest Expense — interest coverage ratio için
    "interest_expense": [
        "InterestExpense",
        "InterestExpenseDebt",
    ],
}

TAG_CHAINS: dict[str, list[Any]] = {**_PIOTROSKI, **_BENEISH, **_GREENBLATT, **_VALUATION}

# Tüm fallback'ler başarısız olursa kullanılacak default'lar.
# Spec: goodwill yoksa 0 (Bölüm 5.5), long_term_securities yoksa 0 (Bölüm 4.4).
DEFAULT_IF_MISSING: dict[str, float] = {
    "goodwill": 0.0,
    "long_term_securities": 0.0,
}

CONCEPTS: tuple[str, ...] = tuple(TAG_CHAINS.keys())

# 23 (Piotroski 9 + Beneish 6 + Greenblatt 8) + 4 valuation/quality/health
# (capex, inventory, retained_earnings, interest_expense) = 27
assert len(CONCEPTS) == 27, f"Beklenen 27 concept, bulunan: {len(CONCEPTS)}"
