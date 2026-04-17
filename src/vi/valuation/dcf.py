"""DCF valuation — spec Philosophy Layer 2a.

Yaklaşım (spec):
  - 10-yıl explicit projeksiyon (moat wide ise 15-yıl otomatik uzatılır)
  - Fade: yıllık growth initial → terminal, Competitive Advantage Period (CAP)
    boyunca lineer. CAP sonrası growth = terminal.
  - Terminal value: Gordon growth modeli, FCF_N × (1+g) / (WACC - g).
  - Terminal growth ≤ risk-free rate (spec sabit kısıt).
  - Discount rate: sektör WACC (Damodaran, fallback %10).

Moat tier → CAP (spec Layer 2b):
  wide (2+ strong powers) → 15 yıl, yavaş fade
  medium                   → 8 yıl
  narrow                   → 4 yıl
  none                     → 0 yıl (immediate terminal growth, no excess return)

Agent iş akışı:
  1. `infer_base_fcf(conn, ticker, method='avg_3y')` — normalize edilmiş başlangıç
  2. `infer_initial_growth(conn, ticker)` — geçmiş CAGR (öneri; agent override eder)
  3. `get_risk_free_rate(conn)` — DGS10'dan terminal_growth tavanı
  4. moat tier → CAP (agent moat analizinden verir)
  5. `compute_dcf(assumptions)` — EV, equity, per-share
  6. `sensitivity_grid(...)` — WACC × g_terminal → per-share matrisi
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger(__name__)


MOAT_CAP_YEARS: dict[str, int] = {
    "wide": 15,
    "medium": 8,
    "narrow": 4,
    "none": 0,
}

DEFAULT_PROJECTION_YEARS: int = 10
DEFAULT_WACC_FALLBACK: float = 0.10


@dataclass
class DCFAssumptions:
    base_fcf: float                   # başlangıç FCF (normalize edilmiş öneri)
    initial_growth_rate: float        # yıl 1 büyüme oranı
    cap_years: int                    # competitive advantage period
    terminal_growth: float            # g_∞ (≤ risk-free rate)
    wacc: float                       # discount rate
    net_debt: float                   # total debt - excess cash
    diluted_shares: float             # latest FY
    projection_years: Optional[int] = None  # None → max(10, cap_years)

    @property
    def effective_projection_years(self) -> int:
        if self.projection_years is not None:
            return self.projection_years
        return max(DEFAULT_PROJECTION_YEARS, self.cap_years)


@dataclass
class DCFResult:
    enterprise_value: float
    equity_value: float
    per_share_value: float
    projected_fcf: list[float]        # yıl 1..N
    growth_rates: list[float]         # uygulanan growth rate
    terminal_value: float
    pv_explicit: float
    pv_terminal: float
    assumptions: DCFAssumptions


def project_fcf(
    base_fcf: float,
    initial_growth: float,
    cap_years: int,
    terminal_growth: float,
    projection_years: int = DEFAULT_PROJECTION_YEARS,
) -> tuple[list[float], list[float]]:
    """Yıl yıl FCF ve growth rate döndürür. Lineer fade: initial → terminal.

    Formül: year 1 → initial; year CAP → terminal; year>CAP → terminal.
    cap_years=0 ise tüm yıllar terminal growth kullanır (no-moat).
    cap_years=1 ise year 1 zaten terminal.
    """
    if projection_years <= 0:
        raise ValueError("projection_years > 0 olmalı")

    fcfs: list[float] = []
    growths: list[float] = []
    prev = base_fcf
    for year in range(1, projection_years + 1):
        if cap_years > 0 and year <= cap_years:
            if cap_years > 1:
                g = initial_growth + (terminal_growth - initial_growth) * (year - 1) / (cap_years - 1)
            else:
                g = terminal_growth
        else:
            g = terminal_growth
        fcf = prev * (1 + g)
        fcfs.append(fcf)
        growths.append(g)
        prev = fcf
    return fcfs, growths


def compute_dcf(a: DCFAssumptions) -> DCFResult:
    """Tam DCF hesabı. Gordon growth terminal value."""
    if a.wacc <= a.terminal_growth:
        raise ValueError(
            f"WACC ({a.wacc}) terminal growth'tan ({a.terminal_growth}) büyük olmalı"
        )
    if a.diluted_shares <= 0:
        raise ValueError("diluted_shares > 0 olmalı")

    n = a.effective_projection_years
    fcfs, growths = project_fcf(
        a.base_fcf, a.initial_growth_rate, a.cap_years,
        a.terminal_growth, n,
    )

    pv_explicit = sum(
        fcf / ((1 + a.wacc) ** year)
        for year, fcf in enumerate(fcfs, start=1)
    )

    # Gordon growth terminal value (year N's FCF × growth / spread)
    fcf_terminal = fcfs[-1] * (1 + a.terminal_growth)
    tv = fcf_terminal / (a.wacc - a.terminal_growth)
    pv_tv = tv / ((1 + a.wacc) ** n)

    ev = pv_explicit + pv_tv
    equity = ev - a.net_debt
    per_share = equity / a.diluted_shares

    return DCFResult(
        enterprise_value=ev,
        equity_value=equity,
        per_share_value=per_share,
        projected_fcf=fcfs,
        growth_rates=growths,
        terminal_value=tv,
        pv_explicit=pv_explicit,
        pv_terminal=pv_tv,
        assumptions=a,
    )


def sensitivity_grid(
    a: DCFAssumptions,
    *,
    wacc_range: list[float],
    terminal_range: list[float],
) -> dict[tuple[float, float], Optional[float]]:
    """WACC × terminal_growth → per-share value matrisi.

    WACC <= terminal için None (Gordon kısıtı).
    """
    grid: dict[tuple[float, float], Optional[float]] = {}
    for w in wacc_range:
        for g in terminal_range:
            if w <= g:
                grid[(round(w, 4), round(g, 4))] = None
                continue
            r = compute_dcf(DCFAssumptions(
                base_fcf=a.base_fcf,
                initial_growth_rate=a.initial_growth_rate,
                cap_years=a.cap_years,
                terminal_growth=g,
                wacc=w,
                net_debt=a.net_debt,
                diluted_shares=a.diluted_shares,
                projection_years=a.projection_years,
            ))
            grid[(round(w, 4), round(g, 4))] = r.per_share_value
    return grid


# --- Data helpers (SQLite side) -------------------------------------------

def _historical_fcf(
    conn: sqlite3.Connection, ticker: str,
) -> list[tuple[int, float]]:
    """[(year, fcf=cfo-capex), ...] ascending. Eksik yıllar atlanır."""
    from vi.api.fundamentals import get_concept_series
    cfo_series = get_concept_series(conn, ticker, "cfo")
    capex_series = get_concept_series(conn, ticker, "capex")
    years = sorted(cfo_series.keys())
    out: list[tuple[int, float]] = []
    for y in years:
        cfo = cfo_series.get(y)
        if cfo is None:
            continue
        # CapEx yoksa 0 — bazı servis şirketlerinde makul
        capex = capex_series.get(y, 0.0)
        out.append((y, cfo - capex))
    return out


def infer_base_fcf(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    method: str = "avg_3y",
) -> Optional[float]:
    """Tarihsel FCF'den başlangıç noktası.

    method:
      - "latest": en son FY
      - "avg_3y": son 3 FY ortalama (volatiliteyi azaltır)
      - "avg_5y": son 5 FY ortalama
    """
    fcfs = _historical_fcf(conn, ticker)
    if not fcfs:
        return None

    if method == "latest":
        return fcfs[-1][1]
    if method == "avg_3y":
        take = [f for _, f in fcfs[-3:]]
    elif method == "avg_5y":
        take = [f for _, f in fcfs[-5:]]
    else:
        raise ValueError(f"Unknown method: {method}")
    if not take:
        return None
    return sum(take) / len(take)


def infer_initial_growth(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 5,
    clamp_min: float = -0.10,
    clamp_max: float = 0.30,
) -> Optional[float]:
    """Historical FCF CAGR, base-rate reality için clamp'li.

    n_years'lik window'da FCF CAGR'ı hesaplar. İlk veya son yıl ≤ 0 ise None.
    """
    fcfs = _historical_fcf(conn, ticker)
    take = fcfs[-n_years:]
    if len(take) < 2:
        return None
    first_year, first_fcf = take[0]
    last_year, last_fcf = take[-1]
    if first_fcf <= 0 or last_fcf <= 0:
        return None
    span = last_year - first_year
    if span <= 0:
        return None
    cagr = (last_fcf / first_fcf) ** (1 / span) - 1
    return max(clamp_min, min(clamp_max, cagr))


def infer_net_debt(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: Optional[int] = None,
) -> Optional[float]:
    """Net Debt = LT debt + ST debt - cash_and_equivalents.

    fiscal_year None → total_equity'nin mevcut olduğu son FY.
    """
    from vi.api.fundamentals import get_concept_series, get_fundamental
    if fiscal_year is None:
        series = get_concept_series(conn, ticker, "total_equity")
        if not series:
            return None
        fiscal_year = max(series.keys())

    ltd = get_fundamental(conn, ticker, "long_term_debt", fiscal_year)
    std = get_fundamental(conn, ticker, "short_term_debt", fiscal_year)
    cash = get_fundamental(conn, ticker, "cash_and_equivalents", fiscal_year)
    if ltd is None or std is None or cash is None:
        return None
    return ltd + std - cash


def latest_diluted_shares(
    conn: sqlite3.Connection,
    ticker: str,
) -> Optional[float]:
    from vi.api.fundamentals import get_concept_series
    series = get_concept_series(conn, ticker, "diluted_shares")
    if not series:
        return None
    return series[max(series.keys())]


def get_risk_free_rate(
    conn: sqlite3.Connection,
    observation_date: Optional[str] = None,
) -> Optional[float]:
    """10Y Treasury yield → decimal (FRED %'yi decimal'e çevirir).

    None → latest available.
    """
    from vi.api.macro import get_macro, get_macro_latest
    if observation_date:
        val = get_macro(conn, "DGS10", observation_date)
    else:
        latest = get_macro_latest(conn, "DGS10")
        val = latest[1] if latest else None
    return val / 100 if val is not None else None
