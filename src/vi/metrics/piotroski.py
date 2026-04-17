"""Piotroski F-Score (Bölüm 3).

9 binary kriter, toplam 0-9. Stage A hard filter: ≥ 5.

Üç yıl ham veri gerekir (t, t-1, t-2). Nedeni:
  - ROA_t = NI_t / Assets_{t-1}  (beginning-of-year assets)
  - ROA_{t-1} = NI_{t-1} / Assets_{t-2}  → t-2 bilançosu gerekir

Eksik veri → ilgili component None, toplam skorda sayılmaz. Herhangi zorunlu
kalem yoksa fonksiyon None döner (Stage A: "hesaplanamaz" ⇒ elenir).

Spec edge case (3.4):
  - `> 0` strict: sıfır puan almaz.
  - Eşitlik EQ_OFFER'da <= kabul (yeni hisse ihraç "edilmedi" sayılır).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


# Dokuz component ismi — company_metrics tablosuna yazılacak suffix'ler
COMPONENT_NAMES: tuple[str, ...] = (
    "f_roa", "f_cfo", "f_droa", "f_accrual",
    "f_dlever", "f_dliquid", "eq_offer",
    "f_dmargin", "f_dturn",
)


@dataclass(frozen=True)
class PiotroskiResult:
    fiscal_year: int
    total: int                       # 0-9
    components: dict[str, int]       # her component 0 veya 1


def compute_piotroski(
    data_t: dict[str, float],
    data_tm1: dict[str, float],
    data_tm2: dict[str, float],
    fiscal_year: int,
) -> Optional[PiotroskiResult]:
    """Üç yıllık fundamental dict'ten Piotroski skoru üretir.

    Girdi dict'leri `vi.metrics.view.get_annual_fundamentals` çıktısıdır.
    Zorunlu kalemlerden herhangi biri yoksa None döner.
    """
    # Zorunlu alanlar (17 ham; net income t-1 de gerekir → 18)
    required_t = (
        "revenue", "cogs", "net_income", "total_assets", "cfo",
        "long_term_debt", "current_assets", "current_liabilities",
        "diluted_shares",
    )
    required_tm1 = (
        "revenue", "cogs", "net_income", "total_assets",
        "long_term_debt", "current_assets", "current_liabilities",
        "diluted_shares",
    )
    required_tm2 = ("total_assets",)

    if not all(k in data_t for k in required_t):
        return None
    if not all(k in data_tm1 for k in required_tm1):
        return None
    if not all(k in data_tm2 for k in required_tm2):
        return None

    assets_tm1 = data_tm1["total_assets"]
    assets_tm2 = data_tm2["total_assets"]
    if assets_tm1 <= 0 or assets_tm2 <= 0:
        return None   # negatif/sıfır asset → ROA hesaplanamaz

    revenue_t = data_t["revenue"]
    revenue_tm1 = data_tm1["revenue"]
    if revenue_t <= 0 or revenue_tm1 <= 0:
        return None

    ni_t = data_t["net_income"]
    ni_tm1 = data_tm1["net_income"]
    cfo_t = data_t["cfo"]

    # ROA (begin-of-year assets)
    roa_t = ni_t / assets_tm1
    roa_tm1 = ni_tm1 / assets_tm2

    # Components (1 if pozitif/iyileşen, else 0)
    f_roa = 1 if roa_t > 0 else 0
    f_cfo = 1 if cfo_t > 0 else 0
    f_droa = 1 if roa_t > roa_tm1 else 0
    f_accrual = 1 if (cfo_t / assets_tm1) > roa_t else 0

    # Leverage: LT debt oranı düştü mü
    lever_t = data_t["long_term_debt"] / data_t["total_assets"]
    lever_tm1 = data_tm1["long_term_debt"] / data_tm1["total_assets"]
    f_dlever = 1 if lever_t < lever_tm1 else 0

    # Liquidity: current ratio arttı mı
    cl_t = data_t["current_liabilities"]
    cl_tm1 = data_tm1["current_liabilities"]
    if cl_t <= 0 or cl_tm1 <= 0:
        return None
    cr_t = data_t["current_assets"] / cl_t
    cr_tm1 = data_tm1["current_assets"] / cl_tm1
    f_dliquid = 1 if cr_t > cr_tm1 else 0

    # EQ_OFFER: yeni hisse ihraç edilmedi mi (shares_t <= shares_{t-1})
    eq_offer = 1 if data_t["diluted_shares"] <= data_tm1["diluted_shares"] else 0

    # Gross margin
    gm_t = (revenue_t - data_t["cogs"]) / revenue_t
    gm_tm1 = (revenue_tm1 - data_tm1["cogs"]) / revenue_tm1
    f_dmargin = 1 if gm_t > gm_tm1 else 0

    # Asset turnover (begin-of-year assets)
    turn_t = revenue_t / assets_tm1
    turn_tm1 = revenue_tm1 / assets_tm2
    f_dturn = 1 if turn_t > turn_tm1 else 0

    components = {
        "f_roa": f_roa, "f_cfo": f_cfo, "f_droa": f_droa, "f_accrual": f_accrual,
        "f_dlever": f_dlever, "f_dliquid": f_dliquid, "eq_offer": eq_offer,
        "f_dmargin": f_dmargin, "f_dturn": f_dturn,
    }
    total = sum(components.values())
    return PiotroskiResult(fiscal_year=fiscal_year, total=total, components=components)
