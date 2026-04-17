"""Relative valuation — Damodaran sektör multiples × şirket driver'ları.

Philosophy doc Layer 2a uygun metrik seçimi:
  - Tech / Consumer   → P/S, EV/Sales
  - Financials        → P/BV
  - Industrial / Mat  → EV/EBIT
  - Utilities / Energy → EV/EBITDA
  - Health / Comms    → EV/EBITDA

Her method iki aileden birinde:
  - Equity-based (P/E, P/S, P/BV):
      implied_per_share = multiple × (driver / diluted_shares)
  - EV-based (EV/EBITDA, EV/EBIT, EV/Sales):
      implied_equity = multiple × driver − net_debt
      implied_per_share = implied_equity / diluted_shares

Agent kullanımı:
  from vi.valuation.relative import compute_relative_valuation
  result = compute_relative_valuation(db, "AAPL")
  # result.methods[<method>] → MultipleResult
  # result.preferred_per_share → sektöre uygun method sonucu
  # result.median_per_share   → tüm geçerli methodların medyanı (pessimistic floor adayı)
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from statistics import median
from typing import Optional

from vi.api.companies import get_company_info
from vi.api.fundamentals import get_concept_series, get_fundamental
from vi.api.sector import get_damodaran_industry

log = logging.getLogger(__name__)


# Method registry: Damodaran dataset/column adları + driver + equity/EV flag
# Damodaran kolon adları 2026 snapshot'ından (canlı doğrulandı)
_METHODS: dict[str, dict] = {
    "p_e": {
        "dataset": "pedata",
        "multiple_names": ("Current PE", "Trailing PE", "PE", "Current P/E"),
        "driver": "net_income",
        "ev_based": False,
    },
    "forward_p_e": {
        "dataset": "pedata",
        "multiple_names": ("Forward PE",),
        "driver": "net_income",
        "ev_based": False,
    },
    "ev_ebitda": {
        "dataset": "vebitda",
        "multiple_names": ("EV/EBITDA", "Current EV/EBITDA"),
        "driver": "ebitda",
        "ev_based": True,
    },
    "ev_ebit": {
        "dataset": "vebitda",
        "multiple_names": ("EV/EBIT", "Current EV/EBIT"),
        "driver": "ebit",
        "ev_based": True,
    },
    "p_s": {
        "dataset": "psdata",
        "multiple_names": ("Price/Sales", "PS", "P/S"),
        "driver": "revenue",
        "ev_based": False,
    },
    "ev_sales": {
        "dataset": "psdata",
        "multiple_names": ("EV/Sales",),
        "driver": "revenue",
        "ev_based": True,
    },
    "p_bv": {
        "dataset": "pbvdata",
        "multiple_names": ("PBV", "Price/BV", "P/BV", "P/Book"),
        "driver": "total_equity",
        "ev_based": False,
    },
}

# GICS sektörü → tercih edilen method (philosophy doc)
SECTOR_PREFERRED_METHOD: dict[str, str] = {
    "Information Technology": "p_s",
    "Communication Services": "ev_ebitda",
    "Consumer Discretionary": "ev_ebitda",
    "Consumer Staples": "p_e",
    "Health Care": "ev_ebitda",
    "Industrials": "ev_ebit",
    "Materials": "ev_ebit",
    "Energy": "ev_ebitda",
    "Utilities": "ev_ebitda",
    "Financials": "p_bv",
    "Real Estate": "p_bv",
}

DEFAULT_METHODS: tuple[str, ...] = (
    "p_e", "ev_ebitda", "ev_ebit", "p_s", "ev_sales", "p_bv",
)


@dataclass(frozen=True)
class MultipleResult:
    method: str
    sector_multiple: float
    multiple_column: str        # Damodaran'da hangi kolon eşleşti
    driver_name: str
    driver_value: float
    implied_ev: Optional[float]   # EV-based method'lar için
    implied_equity: float
    implied_per_share: float


@dataclass
class RelativeValuationResult:
    ticker: str
    fiscal_year: int
    industry: str
    preferred_method: Optional[str]
    preferred_per_share: Optional[float]
    median_per_share: Optional[float]
    min_per_share: Optional[float]
    max_per_share: Optional[float]
    methods: dict[str, MultipleResult] = field(default_factory=dict)
    failed_methods: dict[str, str] = field(default_factory=dict)


def _get_sector_multiple(
    conn: sqlite3.Connection,
    industry: str,
    dataset: str,
    candidate_names: tuple[str, ...],
) -> Optional[tuple[str, float]]:
    """İlk eşleşen (column_name, value)."""
    for name in candidate_names:
        row = conn.execute(
            """SELECT metric_value FROM damodaran_datasets
               WHERE dataset_name = ? AND industry_name = ? AND metric_name = ?
               ORDER BY as_of_date DESC LIMIT 1""",
            (dataset, industry, name),
        ).fetchone()
        if row is not None and row["metric_value"] is not None:
            return name, float(row["metric_value"])
    return None


def _get_driver_value(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
    driver: str,
) -> Optional[float]:
    if driver == "ebitda":
        ebit = get_fundamental(conn, ticker, "ebit", fiscal_year)
        da = get_fundamental(conn, ticker, "depreciation_amortization", fiscal_year)
        if ebit is None or da is None:
            return None
        return ebit + da
    # Doğrudan bir concept: net_income, revenue, ebit, total_equity
    return get_fundamental(conn, ticker, driver, fiscal_year)


def _latest_complete_year(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[int]:
    """Gerekli tüm driver'ların mevcut olduğu en son FY."""
    required = ("revenue", "net_income", "ebit", "total_equity")
    year_sets = []
    for concept in required:
        s = get_concept_series(conn, ticker, concept)
        if not s:
            return None
        year_sets.append(set(s.keys()))
    common = set.intersection(*year_sets)
    return max(common) if common else None


def _infer_net_debt(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    ltd = get_fundamental(conn, ticker, "long_term_debt", fiscal_year)
    std = get_fundamental(conn, ticker, "short_term_debt", fiscal_year)
    cash = get_fundamental(conn, ticker, "cash_and_equivalents", fiscal_year)
    if ltd is None or std is None or cash is None:
        return None
    return ltd + std - cash


def _latest_diluted_shares(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    return get_fundamental(conn, ticker, "diluted_shares", fiscal_year)


def _apply_method(
    method: str,
    *,
    sector_multiple: float,
    multiple_column: str,
    driver_name: str,
    driver_value: float,
    diluted_shares: float,
    net_debt: float,
    ev_based: bool,
) -> MultipleResult:
    if ev_based:
        implied_ev = sector_multiple * driver_value
        implied_equity = implied_ev - net_debt
        per_share = implied_equity / diluted_shares
    else:
        # Equity multiple × (driver / shares) = per-share value
        implied_ev = None
        per_share = sector_multiple * (driver_value / diluted_shares)
        implied_equity = per_share * diluted_shares
    return MultipleResult(
        method=method,
        sector_multiple=sector_multiple,
        multiple_column=multiple_column,
        driver_name=driver_name,
        driver_value=driver_value,
        implied_ev=implied_ev,
        implied_equity=implied_equity,
        implied_per_share=per_share,
    )


def compute_relative_valuation(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    fiscal_year: Optional[int] = None,
    methods: tuple[str, ...] = DEFAULT_METHODS,
) -> RelativeValuationResult:
    """Ticker için applicable tüm method'ları uygular; implied per-share matrisi döner."""
    ticker = ticker.upper()
    info = get_company_info(conn, ticker)
    industry = get_damodaran_industry(conn, ticker)
    fy = fiscal_year if fiscal_year is not None else _latest_complete_year(conn, ticker)

    result = RelativeValuationResult(
        ticker=ticker,
        fiscal_year=fy or 0,
        industry=industry or "",
        preferred_method=None,
        preferred_per_share=None,
        median_per_share=None,
        min_per_share=None,
        max_per_share=None,
    )

    if industry is None:
        result.failed_methods["_all_"] = "no_damodaran_industry_mapping"
        return result
    if fy is None:
        result.failed_methods["_all_"] = "no_complete_fiscal_year"
        return result

    shares = _latest_diluted_shares(conn, ticker, fy)
    net_debt = _infer_net_debt(conn, ticker, fy)
    if shares is None or shares <= 0:
        result.failed_methods["_all_"] = "no_diluted_shares"
        return result
    if net_debt is None:
        net_debt = 0.0   # EV-based method'lar için; warn caller

    for method in methods:
        spec = _METHODS.get(method)
        if spec is None:
            result.failed_methods[method] = f"unknown_method"
            continue

        pair = _get_sector_multiple(conn, industry, spec["dataset"], spec["multiple_names"])
        if pair is None:
            result.failed_methods[method] = "sector_multiple_missing"
            continue
        mult_col, mult_val = pair

        driver_val = _get_driver_value(conn, ticker, fy, spec["driver"])
        if driver_val is None:
            result.failed_methods[method] = f"driver_missing:{spec['driver']}"
            continue

        # Equity-based method'lar için driver negatifse anlamsız (negative P/E, P/B vs.)
        if not spec["ev_based"] and driver_val <= 0:
            result.failed_methods[method] = f"driver_non_positive:{driver_val}"
            continue

        mr = _apply_method(
            method,
            sector_multiple=mult_val,
            multiple_column=mult_col,
            driver_name=spec["driver"],
            driver_value=driver_val,
            diluted_shares=shares,
            net_debt=net_debt,
            ev_based=spec["ev_based"],
        )
        result.methods[method] = mr

    # Summary istatistikleri
    per_shares = [m.implied_per_share for m in result.methods.values()]
    if per_shares:
        result.median_per_share = median(per_shares)
        result.min_per_share = min(per_shares)
        result.max_per_share = max(per_shares)

    # Sektöre uygun tercih
    if info is not None:
        pref_method = SECTOR_PREFERRED_METHOD.get(info.gics_sector)
        if pref_method and pref_method in result.methods:
            result.preferred_method = pref_method
            result.preferred_per_share = result.methods[pref_method].implied_per_share

    return result
