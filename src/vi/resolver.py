"""Tag resolver — logical concept → us-gaap tag fallback zincirleri + çözümleyici.

SEC EDGAR companyfacts JSON'ından bir logical concept için (revenue, ebit, ...) 
fallback zincirini sırayla dener; ilk başarılı değeri döner.

Chain step formatları:
  * str                               → tek us-gaap tag
  * {"add": [...]}                    → tüm tag'lar bulunmalı; sonuç = toplam
  * {"add": [...], "add_or_zero": [...]}
                                      → add zorunlu; add_or_zero bulunmazsa 0
  * {"sum_if_any": [...]}             → en az biri bulunmalı; bulunanlar toplanır

Edge cases:
  - fy + fp field'ları üzerinden eşleşme (calendar year değil)
  - 10-K/A amendments: aynı (fy, fp) için en son filed kazanır
  - Eksik tag: fallback chain'de ilerle; hepsi fail → DEFAULT_IF_MISSING veya None
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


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
        # Ex-D&A variant: CTSH, HWM, IQV, KR, LIN tipi şirketler COGS'u
        # D&A ayrılmış olarak raporlar. Gross margin için hâlâ kullanılabilir;
        # Piotroski margin-direction (Δgm) için ex-D&A bile yeterlidir.
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
        # Ders 7 Aşama 1: banking/payment networks için fallback.
        # Bu tag'lar gross cogs değil "operating expense proxy" — auto moat
        # margin stability için yeterli ama strict gross margin değil.
        "CostsAndExpenses",             # V, BRK.B (conglomerate) gibi
        # Media/entertainment: FOX, FOXA, NWS, NWSA birleşik operating costs
        "OperatingCostsAndExpenses",
        # Live events / promoter: LYV tipi "direct" operating costs ayrı tag
        "DirectOperatingCosts",
        "NoninterestExpense",           # Bankalar (JPM, BAC)
        "OperatingExpenses",            # REIT, utility (AEE fallback)
    ],
    "net_income": [
        "NetIncomeLoss",
        "ProfitLoss",
        # BKNG: common-shareholder bazlı raporluyor (preferred/NCI ayrılmış sonrası)
        "NetIncomeLossAvailableToCommonStockholdersBasic",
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
        "LongTermDebtNoncurrent",  # PLTR: sadece non-current raporluyor, Current tag'i hiç yok
        # Accenture/lease-heavy şirketler: debt ve capital lease'i tek satırda raporlar
        "LongTermDebtAndCapitalLeaseObligations",
        {"add": ["LongTermDebtAndCapitalLeaseObligations"],
         "add_or_zero": ["LongTermDebtAndCapitalLeaseObligationsCurrent"]},
        # GM: captive finance subsidiary'li; total debt tek satırda (current+noncurrent dahil)
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        # CDNS, ADBE vs: "unsecured" debt prefix'i ayrı tag olarak tutanlar
        "UnsecuredLongTermDebt",
        # EA, VRTX: senior notes ayrı tag'de (no standard LongTermDebt parent)
        "SeniorLongTermNotes",
        # ORCL: debt instrument carrying amount (fair value adj dahil net)
        "DebtInstrumentCarryingAmount",
        # AKAM gibi convertible note'larla finansman yapanlar — LongTermDebt
        # satırı yok ama convertible ayrı tag'de
        {"add": ["ConvertibleLongTermNotesPayable"],
         "add_or_zero": ["ConvertibleNotesPayableCurrent"]},
        # Senior notes ayrı tag'lerde raporlayanlar: sadece Noncurrent portion
        # long-term debt'tir (Current = 1 yıl içinde vade).
        "SeniorNotesNoncurrent",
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
        # Ders 7 Aşama 1: V, BRK.B gibi dual-class'lar weighted average
        # share bilgisini raporlamaz; yalnızca cover-page instantaneous
        # count'u var. SEC XBRL kılavuzu: dei:EntityCommonStockSharesOutstanding
        # bilanço tarihinde outstanding count (instant). Diluted olmasa da
        # tek available proxy. CommonStockSharesOutstanding balance-sheet
        # sayımıdır (us-gaap taraflı).
        "EntityCommonStockSharesOutstanding",   # dei namespace (namespace birleştirildi)
        "CommonStockSharesOutstanding",         # us-gaap balance sheet
    ],
}

# --- Beneish (6 yeni concept) ---------------------------------------------

_BENEISH: dict[str, list[Any]] = {
    "accounts_receivable": [
        "AccountsReceivableNetCurrent",
        "AccountsReceivableNet",
        "ReceivablesNetCurrent",
        # 2026-04-22 universe gap diagnostic: aşağıdaki tag varyantları 40+
        # non-excluded ticker için Beneish DSRI'yi açar (ALLE, AXON, BSX, CASY,
        # BKNG tipi; modern XBRL şirketleri "notes and loans" veya "other
        # receivables" ile birleşik kategoride raporlar).
        "AccountsNotesAndLoansReceivableNetCurrent",
        "AccountsAndOtherReceivablesNetCurrent",
        "AccountsReceivableGrossCurrent",
        "AccountsAndNotesReceivableNet",
        # 2026-04-22 gap 2. tur (NFLX/FIX/PH tipi): "trade" AR'ı ayrı
        # raporlamayan ama content/vendor/other receivables'ı olan şirketler.
        "OtherReceivablesNetCurrent",
        "NontradeReceivablesCurrent",
        # Insurance (healthcare payer): ELV tipi premiums receivable.
        "PremiumsReceivableAtCarryingValue",
    ],
    "ppe_net": [
        "PropertyPlantAndEquipmentNet",
        # Ders 7 Aşama 5: REIT fallback. REIT'ler "property, plant & equipment"
        # yerine "real estate investment property" veya "investment building"
        # tag'ıyla raporlar (business model = real estate holdings).
        "RealEstateInvestmentPropertyNet",
        "InvestmentBuildingAndBuildingImprovements",
        # 2026-04-22 universe gap diagnostic: 80+ non-excluded ticker
        # (GOOGL, ALB, AMCR, APA, T, AVY, AMZN) finance-lease ROU asset'i
        # PPE ile birleşik raporlar (ASC 842 sonrası modern tag).
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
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
        # 2026-04-22 gap diagnostic: BR, FSLR, GE, LEN, WMT tipi birleşik
        # "accretion" dahil tag — Depreciation/Amortization tek satırda.
        "DepreciationAmortizationAndAccretionNet",
    ],
    "sga": [
        "SellingGeneralAndAdministrativeExpense",
        {"add": ["GeneralAndAdministrativeExpense", "SellingAndMarketingExpense"]},
        # 2026-04-22 gap diagnostic (60+ ticker): Amazon-style G&A + Marketing
        # (ikisinden biri eksik olabilir, sum_if_any esnek alır). BA, BKNG,
        # AMZN tipi şirketler consolidated SGA tag kullanmaz.
        {"sum_if_any": [
            "GeneralAndAdministrativeExpense",
            "MarketingExpense",
            "SellingAndMarketingExpense",
            "SellingExpense",
            "AdvertisingExpense",
        ]},
        # Ders 7 Aşama 5: bankacılık fallback. Bankalar SGA yerine
        # "noninterest expense" kategorisi altında raporlar (compensation,
        # occupancy, technology, professional services, other).
        "NoninterestExpense",
        # 2026-04-22 gap 2. tur (12 ticker — railroads/logistics/defense/
        # beverages: UNP/NSC/CSX/UPS/FDX/SYY/MNST/UHS/CMCSA/CHRW/LMT/CHTR).
        # Kapital-yoğun endüstrilerde SGA ayrı satır değil; operating expenses
        # bütün SGA+COGS'u toplar. Beneish SGAI year-over-year ORAN olduğundan
        # "operating cost intensity change" proxy'si sinyal taşır (kusurlu ama
        # sıfırdan iyi — beneish_missing hard-fail olmaktan çıkıyor).
        "OperatingExpenses",
        "CostsAndExpenses",
    ],
    "income_from_continuing_operations": [
        "IncomeLossFromContinuingOperations",
        "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest",
        "NetIncomeLoss",   # discontinued ops yoksa eşdeğer — son çare
        # 2026-04-22 gap 2. tur (VRSN/ITW/VTRS): modern XBRL'de
        # "ProfitLoss" = NI including non-controlling interest. Discontinued
        # ops yoksa IFCO eşdeğeri. NetIncomeLoss bu şirketlerde sadece eski
        # yıllar için (2009-2014) raporlanıyor.
        "ProfitLoss",
        # 2026-04-22 gap diagnostic (16 ticker — CAT, CMI, F, BSX): bazı
        # şirketler NetIncomeLoss tag'ini kullanmayıp doğrudan common-basic
        # bazlı raporluyor (preferred/NCI ayrılmış sonrası net).
        "NetIncomeLossAvailableToCommonStockholdersBasic",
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
        # Ders 7: REIT/consumer şirketleri genelde sadece FiniteLivedIntangibleAssetsNet
        # raporlar (indefinite-lived yok). Eski `{add: [...]}` ikisini de zorunlu kıldığı
        # için fail oluyordu. `sum_if_any` her iki tag'i toplar, bir tanesi yoksa kalanı
        # kullanır.
        {"sum_if_any": [
            "FiniteLivedIntangibleAssetsNet",
            "IndefiniteLivedIntangibleAssetsExcludingGoodwill",
        ]},
        # Son çare: diğer özet tag'lar
        "OtherIntangibleAssetsNet",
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
    # Interest Expense — interest coverage ratio için.
    # Ders 7 Aşama 5b: bankacılık/utility fallback'leri eklendi.
    "interest_expense": [
        "InterestExpense",                    # standart
        "InterestExpenseDebt",                # corporate bond
        "InterestAndDebtExpense",             # utilities (SO, DUK) conglomerate birleşik
        "InterestExpenseBorrowings",          # bankalar (MCO, bazı investment firms)
        # `InterestIncomeExpenseNet` eklemedik çünkü bu NET (income - expense),
        # büyüklük olarak farklı semantik. Faiz coverage ratio için uygunsuz.
    ],
}

TAG_CHAINS: dict[str, list[Any]] = {**_PIOTROSKI, **_BENEISH, **_GREENBLATT, **_VALUATION}

# Tüm fallback'ler başarısız olursa kullanılacak default'lar.
# Spec: goodwill yoksa 0 (Bölüm 5.5), long_term_securities yoksa 0 (Bölüm 4.4).
DEFAULT_IF_MISSING: dict[str, float] = {
    "goodwill": 0.0,
    "long_term_securities": 0.0,
    # Şirket bilançosunda LongTermDebt-ailesi hiçbir tag yoksa → gerçekten
    # funded debt yok (ANET/GRMN/INCY/NVR/TER/WSM/ALGN/FFIV: debt-free
    # compounder'lar; ULTA/DECK/EXPD/TTD: sadece operating lease).
    # Chain 10+ tag varyantı dener; hiçbiri yoksa 0 güvenli default.
    "long_term_debt": 0.0,
}

CONCEPTS: tuple[str, ...] = tuple(TAG_CHAINS.keys())

# 23 (Piotroski 9 + Beneish 6 + Greenblatt 8) + 4 valuation/quality/health
# (capex, inventory, retained_earnings, interest_expense) = 27
assert len(CONCEPTS) == 27, f"Beklenen 27 concept, bulunan: {len(CONCEPTS)}"

_VALID_PERIODS = {"FY", "Q1", "Q2", "Q3"}


@dataclass(frozen=True)
class ResolvedValue:
    value: float
    source_tag: str           # hangi tag ile çözüldü ("Revenues", "Assets", vs.)
    filed: str                # en son filedAt (ISO date)
    accession: Optional[str]  # filing accession number (izlenebilirlik için)
    period_end: str = ""      # entry.end — fiscal period bitiş tarihi (ISO)


def resolve(
    concept: str,
    company_facts: dict,
    fiscal_year: int,
    period: str = "FY",
) -> Optional[float]:
    """Logical concept için tek float değer. Bulunamazsa None."""
    result = resolve_with_source(concept, company_facts, fiscal_year, period)
    return result.value if result is not None else None


def resolve_with_source(
    concept: str,
    company_facts: dict,
    fiscal_year: int,
    period: str = "FY",
) -> Optional[ResolvedValue]:
    """Tag zinciriyle dener; değer + hangi tag ile bulunduğu + filed/accession döner.

    Çoklu-tag composite step (add/sum_if_any) için source_tag virgülle ayrılmış
    tag listesi olarak kodlanır (ör. 'GeneralAndAdministrativeExpense+SellingAndMarketingExpense').
    filed/accession, step içinde en son filen entry'ye göre seçilir.
    """
    if period not in _VALID_PERIODS:
        raise ValueError(f"period must be one of {_VALID_PERIODS}, got {period!r}")

    chain = TAG_CHAINS.get(concept)
    if chain is None:
        raise KeyError(f"Bilinmeyen concept: {concept!r}")

    us_gaap = _extract_us_gaap(company_facts)

    for step in chain:
        resolved = _resolve_step(step, us_gaap, fiscal_year, period)
        if resolved is not None:
            return resolved

    default = DEFAULT_IF_MISSING.get(concept)
    if default is not None:
        return ResolvedValue(
            value=default, source_tag="<default>", filed="", accession=None, period_end=""
        )
    return None


def _extract_us_gaap(company_facts: dict) -> dict:
    """US-GAAP + DEI namespace'lerini birleştirilmiş tek dict olarak döner.

    KRITIK (Ders 7 Aşama 1): SEC companyfacts API facts'i iki namespace'e
    ayırıyor:
      - us-gaap: standart accounting concept'leri (Revenues, Assets, ...)
      - dei:    Document and Entity Information (EntityCommonStockShares
                Outstanding, EntityRegistrantName, ...)

    V gibi dual-class şirketler share outstanding'i YALNIZCA
    `dei:EntityCommonStockSharesOutstanding`'te raporlar — us-gaap tarafında
    ilgili tag yoktur. Namespace ayrımı bizim için işlevsiz; resolver için
    iki namespace'i birleşik dict olarak görmek yeterli (aynı concept iki
    namespace'de varsa us-gaap önceliği).
    """
    if not isinstance(company_facts, dict):
        raise TypeError("company_facts sözlük olmalı")
    facts = company_facts.get("facts") or {}
    us_gaap = facts.get("us-gaap") or {}
    dei = facts.get("dei") or {}
    # Birleştirilmiş — us-gaap önce (aynı anahtar varsa üzerine yazmaz)
    combined = dict(dei)
    combined.update(us_gaap)
    return combined


def _resolve_step(
    step: Any,
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    if isinstance(step, str):
        return _resolve_tag(step, us_gaap, fiscal_year, period)

    if isinstance(step, dict):
        if "add" in step:
            return _resolve_add(
                required=step["add"],
                optional=step.get("add_or_zero", ()),
                us_gaap=us_gaap,
                fiscal_year=fiscal_year,
                period=period,
            )
        if "sum_if_any" in step:
            return _resolve_sum_if_any(
                tags=step["sum_if_any"],
                us_gaap=us_gaap,
                fiscal_year=fiscal_year,
                period=period,
            )

    raise ValueError(f"Geçersiz chain step: {step!r}")


def _resolve_tag(
    tag: str,
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    tag_data = us_gaap.get(tag)
    if not tag_data:
        return None

    units = tag_data.get("units") or {}
    # USD'yi tercih et, sonra diğerleri (shares vs.)
    preferred_order = sorted(units.keys(), key=lambda u: (u != "USD", u))

    for unit_name in preferred_order:
        entries = units.get(unit_name) or []
        matches = [
            e for e in entries
            if e.get("fy") == fiscal_year and e.get("fp") == period
        ]
        if not matches:
            continue
        # CRITICAL: SEC companyfacts bir 10-K'nın current + 2 yıl karşılaştırma
        # entry'lerini aynı (fy, fp, filed) ile döndürür; her biri farklı `end`
        # tarihlerine sahiptir. `filed` tekil olmadığı için max tie-break yaparken
        # `end`i primary, `filed`i secondary key yapmalıyız — aksi halde SEC'in
        # natural order'ı (en eski end önce) Python max'a rast gelir ve 2 yıl
        # eski comparative değer seçilir. Doğru seçim: en güncel `end`, sonra
        # amendment'lar için en son `filed`.
        latest = max(matches, key=lambda e: (e.get("end", ""), e.get("filed", "")))
        val = latest.get("val")
        if val is None:
            continue
        return ResolvedValue(
            value=float(val),
            source_tag=tag,
            filed=str(latest.get("filed", "")),
            accession=latest.get("accn"),
            period_end=str(latest.get("end", "")),
        )
    return None


def _resolve_add(
    required: list[str],
    optional: list[str],
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    total = 0.0
    used_tags: list[str] = []
    latest_filed = ""
    latest_accn: Optional[str] = None
    latest_end = ""

    for tag in required:
        r = _resolve_tag(tag, us_gaap, fiscal_year, period)
        if r is None:
            return None   # zorunlu kalem eksik → step başarısız
        total += r.value
        used_tags.append(tag)
        if r.filed > latest_filed:
            latest_filed, latest_accn = r.filed, r.accession
        if r.period_end > latest_end:
            latest_end = r.period_end

    for tag in optional:
        r = _resolve_tag(tag, us_gaap, fiscal_year, period)
        if r is None:
            continue
        total += r.value
        used_tags.append(tag)
        if r.filed > latest_filed:
            latest_filed, latest_accn = r.filed, r.accession
        if r.period_end > latest_end:
            latest_end = r.period_end

    return ResolvedValue(
        value=total,
        source_tag="+".join(used_tags),
        filed=latest_filed,
        accession=latest_accn,
        period_end=latest_end,
    )


def _resolve_sum_if_any(
    tags: list[str],
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    r = _resolve_add(required=[], optional=tags,
                    us_gaap=us_gaap, fiscal_year=fiscal_year, period=period)
    return r if (r is not None and r.source_tag) else None
