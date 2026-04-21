"""Company-specific WACC — CAPM-based (Ders 4 / 4.1).

Mevcut sistem Damodaran sektör WACC'i kullanıyor — tüm sektör üyelerine aynı
iskonto oranı. Ama MSFT (düşük beta, az borç) ve küçük SaaS (yüksek beta,
yüksek borç) aynı sektörde olsa da risk profilleri çok farklı. Aynı WACC'i
uygulamak MSFT'i haksız cezalandırır.

Bu modül **şirket-bazlı WACC** hesabı yapar (CAPM + weighted average):

    cost_of_equity = risk_free_rate + beta × equity_risk_premium
    cost_of_debt_after_tax = cost_of_debt × (1 − tax_rate)
    WACC = (E / V) × cost_of_equity + (D / V) × cost_of_debt_after_tax

    E = market_cap          (latest price × diluted_shares)
    D = total_debt          (long_term_debt + short_term_debt)
    V = E + D

Fallback hiyerarşisi:
  1. CAPM (gerekli bileşenlerin hepsi varsa)
  2. Damodaran sektör WACC (mevcut davranış)
  3. %10 sabit fallback (DEFAULT_WACC_FALLBACK)

get_company_wacc() bu hiyerarşiyi uygular; tüm caller'lar için tek giriş.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger(__name__)


# Varsayımlar — literature/industry standards.
# Tax rate: ABD federal corporate %21 (2018 TCJA). State-level değişir ama
# ortalama %5 daha, toplam effective rate ~%24-26. Muhafazakar %25 aldık.
DEFAULT_TAX_RATE: float = 0.25

# Cost of debt: investment-grade spread over risk-free.
# Moody's Baa corporate yield historical ~200bps over 10Y Treasury.
# High-grade (Aaa/Aa) ~100bps. Ortalama %200 bps aldık — S&P 500 tipik.
DEFAULT_CREDIT_SPREAD: float = 0.02

# Fallback WACC — sektör WACC de yoksa son çare.
DEFAULT_WACC_FALLBACK: float = 0.10

# Default Equity Risk Premium — Damodaran DAMO_ERP_SP500_TBOND dataset yoksa.
# Son 10 yıl implied ERP ortalaması ~%5.0 (Damodaran quarterly update).
# DB'de dataset mevcutsa o kullanılır, yoksa bu sabit.
DEFAULT_EQUITY_RISK_PREMIUM: float = 0.05


@dataclass
class WaccBreakdown:
    """CAPM WACC hesabının şeffaf breakdown'u (audit/debug için)."""
    ticker: str
    wacc: float
    method: str                  # 'capm' | 'sector_damodaran' | 'fallback'
    # CAPM breakdown (method='capm' ise doldu):
    beta: Optional[float] = None
    risk_free_rate: Optional[float] = None
    equity_risk_premium: Optional[float] = None
    cost_of_equity: Optional[float] = None
    cost_of_debt: Optional[float] = None
    tax_rate: Optional[float] = None
    market_cap: Optional[float] = None
    total_debt: Optional[float] = None
    equity_weight: Optional[float] = None
    debt_weight: Optional[float] = None


def _latest_metric_value(
    conn: sqlite3.Connection, ticker: str, metric_name: str,
) -> Optional[float]:
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = ?
           ORDER BY fiscal_year DESC LIMIT 1""",
        (ticker.upper(), metric_name),
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return float(row[0])


def _latest_market_cap(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[float]:
    """Market cap = en son close × en son diluted_shares.

    Diluted shares split-adjusted olmalı (Ders 1/1.1). En son fundamentals
    kaydı zaten post-split (filed).
    """
    from vi.api import get_concept_series, get_latest_price

    # En son diluted_shares
    shares_series = get_concept_series(conn, ticker, "diluted_shares")
    if not shares_series:
        return None
    latest_fy = max(shares_series.keys())
    shares = shares_series[latest_fy]
    if shares <= 0:
        return None

    # En son close — get_latest_price (trade_date, price) tuple döner
    price_row = get_latest_price(conn, ticker)
    if price_row is None:
        return None
    price = price_row[1]
    if price is None or price <= 0:
        return None

    return price * shares


def _latest_total_debt(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[float]:
    """Total debt = long_term_debt + short_term_debt, en son FY."""
    from vi.api import get_concept_series

    lt_series = get_concept_series(conn, ticker, "long_term_debt")
    st_series = get_concept_series(conn, ticker, "short_term_debt")
    if not lt_series and not st_series:
        return None
    latest_fy = max(set(lt_series.keys()) | set(st_series.keys()))
    lt = lt_series.get(latest_fy, 0.0)
    st = st_series.get(latest_fy, 0.0)
    total = lt + st
    return max(0.0, total)   # negatif borç mantıksız


def _effective_tax_rate(
    conn: sqlite3.Connection, ticker: str,
) -> float:
    """tax_expense / pretax_income son FY. Patolojiye karşı default'a düş."""
    from vi.api import get_concept_series

    tax_series = get_concept_series(conn, ticker, "tax_expense")
    pretax_series = get_concept_series(conn, ticker, "pretax_income")
    if not tax_series or not pretax_series:
        return DEFAULT_TAX_RATE
    common = sorted(set(tax_series.keys()) & set(pretax_series.keys()), reverse=True)
    if not common:
        return DEFAULT_TAX_RATE
    latest_fy = common[0]
    tax = tax_series[latest_fy]
    pretax = pretax_series[latest_fy]
    if pretax <= 0:
        return DEFAULT_TAX_RATE
    rate = tax / pretax
    # Negatif vergi (refund) veya >%50 saçma → default
    if rate < 0 or rate > 0.50:
        return DEFAULT_TAX_RATE
    return rate


def _damodaran_erp(conn: sqlite3.Connection) -> Optional[float]:
    """En son Damodaran implied ERP (DAMO_ERP_SP500_TBOND).

    Dataset DB'de yoksa DEFAULT_EQUITY_RISK_PREMIUM (%5) döner — Damodaran'ın
    son 10 yıl implied ERP ortalaması. Bu sayede DAMO dataset henüz çekilmemiş
    olsa bile CAPM çalışabilir (sabit fallback).
    """
    row = conn.execute(
        """SELECT metric_value FROM damodaran_datasets
           WHERE dataset_name='DAMO_ERP_SP500_TBOND'
             AND metric_name='implied_erp'
           ORDER BY as_of_date DESC LIMIT 1"""
    ).fetchone()
    if row is None or row["metric_value"] is None:
        return DEFAULT_EQUITY_RISK_PREMIUM
    return float(row["metric_value"])


def compute_capm_wacc(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[WaccBreakdown]:
    """CAPM-based company WACC. Gerekli bileşen eksikse None."""
    from vi.valuation.dcf import get_risk_free_rate

    ticker = ticker.upper()
    beta = _latest_metric_value(conn, ticker, "beta_5y")
    rf = get_risk_free_rate(conn)
    erp = _damodaran_erp(conn)
    market_cap = _latest_market_cap(conn, ticker)
    total_debt = _latest_total_debt(conn, ticker)

    if beta is None or rf is None or erp is None or market_cap is None or total_debt is None:
        return None

    # Cost of equity (CAPM)
    cost_of_equity = rf + beta * erp
    if cost_of_equity <= 0:
        return None

    # Cost of debt (risk-free + credit spread)
    cost_of_debt_pretax = rf + DEFAULT_CREDIT_SPREAD
    tax_rate = _effective_tax_rate(conn, ticker)
    cost_of_debt_after_tax = cost_of_debt_pretax * (1 - tax_rate)

    # Weighted average
    total_value = market_cap + total_debt
    if total_value <= 0:
        return None
    e_weight = market_cap / total_value
    d_weight = total_debt / total_value
    wacc = e_weight * cost_of_equity + d_weight * cost_of_debt_after_tax

    # Sanity: WACC muhtemel aralıkta olmalı (%2-20)
    if wacc < 0.02 or wacc > 0.25:
        log.warning("%s: CAPM WACC out of range (%s), falling back", ticker, wacc)
        return None

    return WaccBreakdown(
        ticker=ticker,
        wacc=wacc,
        method="capm",
        beta=beta,
        risk_free_rate=rf,
        equity_risk_premium=erp,
        cost_of_equity=cost_of_equity,
        cost_of_debt=cost_of_debt_pretax,
        tax_rate=tax_rate,
        market_cap=market_cap,
        total_debt=total_debt,
        equity_weight=e_weight,
        debt_weight=d_weight,
    )


def get_company_wacc(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    fallback: float = DEFAULT_WACC_FALLBACK,
) -> WaccBreakdown:
    """Şirket-bazlı WACC — hiyerarşik fallback.

    Sıra:
      1. CAPM (beta + rf + ERP + market_cap + debt hepsi mevcutsa)
      2. Damodaran sektör WACC
      3. fallback sabit

    Hep bir değer döner — caller None case'i handle etmez.
    """
    from vi.api import get_sector_wacc

    ticker = ticker.upper()

    # 1. CAPM
    capm = compute_capm_wacc(conn, ticker)
    if capm is not None:
        return capm

    # 2. Sektör
    sector = get_sector_wacc(conn, ticker)
    if sector is not None:
        return WaccBreakdown(ticker=ticker, wacc=sector, method="sector_damodaran")

    # 3. Fallback
    return WaccBreakdown(ticker=ticker, wacc=fallback, method="fallback")
