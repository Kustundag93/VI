"""Beneish M-Score (Bölüm 4).

8 değişkenli earnings manipulation endeksi. Threshold M > -1.49 (spec).

M = -4.84
    + 0.92 · DSRI
    + 0.528 · GMI
    + 0.404 · AQI
    + 0.892 · SGI
    + 0.115 · DEPI
    - 0.172 · SGAI
    + 4.679 · TATA          (V2, cash flow approach)
    - 0.327 · LVGI

TATA V2 seçimi (Bölüm 4.2): 3 field vs V1'in 7 field'ı; current maturities of
LT debt XBRL'de tutarsız raporlanıyor.

Edge case (4.5):
  - GMI paydası negatifse (current year gross margin < 0) hesaplanamaz → None.
  - AQI için long_term_securities tag resolver'da 0'a fallback eder.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# Beneish katsayıları
_INTERCEPT = -4.84
_COEF = {
    "dsri": 0.92,
    "gmi": 0.528,
    "aqi": 0.404,
    "sgi": 0.892,
    "depi": 0.115,
    "sgai": -0.172,
    "tata": 4.679,
    "lvgi": -0.327,
}

INDEX_NAMES: tuple[str, ...] = tuple(_COEF.keys())


@dataclass(frozen=True)
class BeneishResult:
    fiscal_year: int
    m_score: float
    indices: dict[str, float]       # 8 endeks değeri


def compute_beneish_m_score(
    data_t: dict[str, float],
    data_tm1: dict[str, float],
    fiscal_year: int,
) -> Optional[BeneishResult]:
    """İki yıllık fundamental dict'ten Beneish M-Score üretir."""
    required_t = (
        "revenue", "cogs", "accounts_receivable", "total_assets",
        "current_assets", "ppe_net", "long_term_securities",
        "depreciation_amortization", "sga", "long_term_debt",
        "current_liabilities", "cfo", "income_from_continuing_operations",
    )
    required_tm1 = (
        "revenue", "cogs", "accounts_receivable", "total_assets",
        "current_assets", "ppe_net", "long_term_securities",
        "depreciation_amortization", "sga", "long_term_debt",
        "current_liabilities",
    )
    if not all(k in data_t for k in required_t):
        return None
    if not all(k in data_tm1 for k in required_tm1):
        return None

    sales_t, sales_tm1 = data_t["revenue"], data_tm1["revenue"]
    cogs_t, cogs_tm1 = data_t["cogs"], data_tm1["cogs"]
    ta_t, ta_tm1 = data_t["total_assets"], data_tm1["total_assets"]

    if sales_t <= 0 or sales_tm1 <= 0 or ta_t <= 0 or ta_tm1 <= 0:
        return None

    # Current year gross margin — GMI paydası için
    gm_t = (sales_t - cogs_t) / sales_t
    gm_tm1 = (sales_tm1 - cogs_tm1) / sales_tm1
    if gm_t <= 0:
        return None   # Beneish formülü bu şirkette anlamsız

    # --- Endeksler ---
    dsri = (data_t["accounts_receivable"] / sales_t) / max(
        (data_tm1["accounts_receivable"] / sales_tm1), 1e-12
    )
    gmi = gm_tm1 / gm_t

    aqi_num = 1 - (data_t["current_assets"] + data_t["ppe_net"] + data_t["long_term_securities"]) / ta_t
    aqi_den = 1 - (data_tm1["current_assets"] + data_tm1["ppe_net"] + data_tm1["long_term_securities"]) / ta_tm1
    if aqi_den == 0:
        return None
    aqi = aqi_num / aqi_den

    sgi = sales_t / sales_tm1

    da_t = data_t["depreciation_amortization"]
    da_tm1 = data_tm1["depreciation_amortization"]
    ppe_t = data_t["ppe_net"]
    ppe_tm1 = data_tm1["ppe_net"]
    denom_t = ppe_t + da_t
    denom_tm1 = ppe_tm1 + da_tm1
    if denom_t == 0 or denom_tm1 == 0:
        return None
    depi = (da_tm1 / denom_tm1) / (da_t / denom_t)

    sgai = (data_t["sga"] / sales_t) / max(data_tm1["sga"] / sales_tm1, 1e-12)

    lvgi_t = (data_t["current_liabilities"] + data_t["long_term_debt"]) / ta_t
    lvgi_tm1 = (data_tm1["current_liabilities"] + data_tm1["long_term_debt"]) / ta_tm1
    if lvgi_tm1 == 0:
        return None
    lvgi = lvgi_t / lvgi_tm1

    # TATA V2 (cash flow approach): (IncomeContOps_t - CFO_t) / TA_t
    tata = (data_t["income_from_continuing_operations"] - data_t["cfo"]) / ta_t

    indices = {
        "dsri": dsri, "gmi": gmi, "aqi": aqi, "sgi": sgi,
        "depi": depi, "sgai": sgai, "tata": tata, "lvgi": lvgi,
    }
    m = _INTERCEPT + sum(_COEF[k] * v for k, v in indices.items())

    return BeneishResult(fiscal_year=fiscal_year, m_score=m, indices=indices)
