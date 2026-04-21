"""Greenblatt ROC + klasik ROIC (Bölüm 5).

Spec iki farklı metriği ister — aynı şey değil:
  * Greenblatt ROC = EBIT / (NWC + Net Fixed Assets)         → tangible capital
  * Klasik ROIC     = NOPAT / Avg Invested Capital           → capital allocation

Excess Cash (Bölüm 5.2): konservatif basit yaklaşım — tüm cash_and_equivalents
operasyonel-dışı (excess) sayılır.

Edge case (Bölüm 5.8):
  - Negatif EBIT → ROC/ROIC negatif dönebilir; caller flag'ler.
  - Negatif paydada "hesaplanamaz" döner.
  - Effective tax rate volatil → 3-yıl trailing average; yoksa %21 fallback.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

US_FEDERAL_CORPORATE_TAX_FALLBACK = 0.21


@dataclass(frozen=True)
class GreenblattResult:
    fiscal_year: int
    ebit: float
    nwc: float
    net_fixed_assets: float
    roc: float


@dataclass(frozen=True)
class RoicResult:
    fiscal_year: int
    ebit: float
    effective_tax_rate: float   # hangi rate uygulandı (trailing avg veya fallback)
    nopat: float
    invested_capital_t: float
    invested_capital_tm1: float
    avg_invested_capital: float
    roic: float


# ---------- Greenblatt ROC -------------------------------------------------

def compute_greenblatt_roc(
    data_t: dict[str, float],
    fiscal_year: int,
) -> Optional[GreenblattResult]:
    required = (
        "ebit", "current_assets", "cash_and_equivalents",
        "current_liabilities", "ppe_net",
    )
    if not all(k in data_t for k in required):
        return None

    # short_term_debt opsiyonel: tag resolver 6 fallback dener; hiçbiri yoksa
    # şirketin ST borcu yok kabul ederiz (ABNB, hasaslat tech vb. için normal).
    std = data_t.get("short_term_debt", 0.0)

    nwc_ca = data_t["current_assets"] - data_t["cash_and_equivalents"]
    nwc_cl = data_t["current_liabilities"] - std
    nwc = nwc_ca - nwc_cl
    net_fixed = data_t["ppe_net"]

    denom = nwc + net_fixed
    if denom == 0:
        return None

    ebit = data_t["ebit"]
    roc = ebit / denom
    return GreenblattResult(
        fiscal_year=fiscal_year,
        ebit=ebit,
        nwc=nwc,
        net_fixed_assets=net_fixed,
        roc=roc,
    )


# ---------- Effective tax rate (3-yıl trailing) ---------------------------

def effective_tax_rate(data_y: dict[str, float]) -> Optional[float]:
    """Tek yıl için eff. tax rate. Pretax <= 0 ise None (anlamsız)."""
    pretax = data_y.get("pretax_income")
    tax = data_y.get("tax_expense")
    if pretax is None or tax is None:
        return None
    if pretax <= 0:
        return None
    return tax / pretax


def trailing_effective_tax_rate(
    data_tm2: dict[str, float],
    data_tm1: dict[str, float],
    data_t: dict[str, float],
    *,
    fallback: float = US_FEDERAL_CORPORATE_TAX_FALLBACK,
) -> float:
    """3-yıl trailing average; geçerli hiç yıl yoksa fallback (%21 ABD federal)."""
    rates = [effective_tax_rate(d) for d in (data_tm2, data_tm1, data_t)]
    valid = [r for r in rates if r is not None]
    if not valid:
        return fallback
    return sum(valid) / len(valid)


# ---------- Klasik ROIC ---------------------------------------------------

def _invested_capital(data_y: dict[str, float]) -> Optional[float]:
    # Zorunlu: equity + LT debt + cash; short_term_debt opsiyonel (yoksa 0).
    required = ("total_equity", "long_term_debt", "cash_and_equivalents")
    if not all(k in data_y for k in required):
        return None
    std = data_y.get("short_term_debt", 0.0)
    return (
        data_y["total_equity"]
        + data_y["long_term_debt"]
        + std
        - data_y["cash_and_equivalents"]
    )


def compute_classical_roic(
    data_t: dict[str, float],
    data_tm1: dict[str, float],
    data_tm2: dict[str, float],
    fiscal_year: int,
    *,
    tax_rate_fallback: float = US_FEDERAL_CORPORATE_TAX_FALLBACK,
) -> Optional[RoicResult]:
    if "ebit" not in data_t:
        return None
    ebit = data_t["ebit"]

    tax_rate = trailing_effective_tax_rate(
        data_tm2, data_tm1, data_t, fallback=tax_rate_fallback,
    )
    nopat = ebit * (1 - tax_rate)

    ic_t = _invested_capital(data_t)
    ic_tm1 = _invested_capital(data_tm1)
    if ic_t is None or ic_tm1 is None:
        return None

    avg_ic = (ic_t + ic_tm1) / 2
    if avg_ic == 0:
        return None

    return RoicResult(
        fiscal_year=fiscal_year,
        ebit=ebit,
        effective_tax_rate=tax_rate,
        nopat=nopat,
        invested_capital_t=ic_t,
        invested_capital_tm1=ic_tm1,
        avg_invested_capital=avg_ic,
        roic=nopat / avg_ic,
    )
