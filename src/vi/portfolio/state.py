"""Portfolio state computer — mark-to-market snapshot.

Cash flow accounting:
  cash = starting - Σ(all entries' cost) + Σ(closed exits' proceeds)

Mark-to-market değeri:
  open positions: current price × shares (prices tablosundan latest veya override)
  total_value   : cash + Σ(open mark-to-market)
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Optional

from vi.api.prices import get_latest_price
from vi.portfolio.persistence import _row_to_position
from vi.portfolio.schema import (
    DEFAULT_STARTING_CAPITAL, MAG7_TICKERS,
    PortfolioState, Position, SectorExposure,
)

_STARTING_CAPITAL_KEY: str = "starting_capital"


def get_starting_capital(conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT value FROM portfolio_config WHERE key = ?",
        (_STARTING_CAPITAL_KEY,),
    ).fetchone()
    if row is None:
        return DEFAULT_STARTING_CAPITAL
    try:
        return float(row["value"])
    except (TypeError, ValueError):
        return DEFAULT_STARTING_CAPITAL


def set_starting_capital(
    conn: sqlite3.Connection,
    amount: float,
    *,
    commit: bool = True,
) -> None:
    if amount < 0:
        raise ValueError(f"starting_capital >= 0, got {amount}")
    conn.execute(
        """INSERT INTO portfolio_config (key, value) VALUES (?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (_STARTING_CAPITAL_KEY, str(amount)),
    )
    if commit:
        conn.commit()


def _all_positions(conn: sqlite3.Connection) -> list[Position]:
    rows = conn.execute("SELECT * FROM positions ORDER BY entry_date").fetchall()
    return [_row_to_position(r) for r in rows]


def _sector_map(
    conn: sqlite3.Connection, tickers: list[str],
) -> dict[str, str]:
    if not tickers:
        return {}
    placeholders = ",".join(["?"] * len(tickers))
    rows = conn.execute(
        f"SELECT ticker, gics_sector FROM companies WHERE ticker IN ({placeholders})",
        tickers,
    ).fetchall()
    return {r["ticker"]: (r["gics_sector"] or "Unknown") for r in rows}


def _resolve_prices(
    conn: sqlite3.Connection,
    open_positions: list[Position],
    override: Optional[dict[str, float]] = None,
) -> dict[str, float]:
    """Açık pozisyonlar için mark-to-market fiyatları.

    Öncelik: override > prices tablosunda latest > entry_price (fallback).
    """
    prices: dict[str, float] = {}
    override = override or {}
    for p in open_positions:
        if p.ticker in override:
            prices[p.ticker] = override[p.ticker]
            continue
        latest = get_latest_price(conn, p.ticker)
        if latest is not None:
            prices[p.ticker] = latest[1]
        else:
            prices[p.ticker] = p.entry_price
    return prices


def get_portfolio_state(
    conn: sqlite3.Connection,
    *,
    as_of_date: Optional[str] = None,
    starting_capital: Optional[float] = None,
    current_prices: Optional[dict[str, float]] = None,
) -> PortfolioState:
    starting = starting_capital if starting_capital is not None else get_starting_capital(conn)
    effective_date = as_of_date or datetime.now(timezone.utc).date().isoformat()

    all_pos = _all_positions(conn)
    open_pos = [p for p in all_pos if p.is_open]
    closed_pos = [p for p in all_pos if not p.is_open]

    # Cash flow: starting - Σ(all entries) + Σ(closed exits)
    total_entries_cost = sum(p.cost_basis for p in all_pos)
    total_exits_proceeds = sum(p.proceeds for p in closed_pos if p.proceeds is not None)
    cash_balance = starting - total_entries_cost + total_exits_proceeds

    # Mark-to-market open positions
    prices = _resolve_prices(conn, open_pos, override=current_prices)

    open_market_value = 0.0
    unrealized_pnl = 0.0
    for p in open_pos:
        cur_px = prices.get(p.ticker, p.entry_price)
        mv = cur_px * p.shares
        open_market_value += mv
        unrealized_pnl += (cur_px - p.entry_price) * p.shares

    total_value = cash_balance + open_market_value
    realized_pnl = sum(p.realized_pnl or 0.0 for p in closed_pos)

    # Sector exposure
    sectors = _sector_map(conn, [p.ticker for p in open_pos])
    exposure_map: dict[str, dict] = {}
    for p in open_pos:
        sector = sectors.get(p.ticker, "Unknown")
        cur_px = prices.get(p.ticker, p.entry_price)
        mv = cur_px * p.shares
        bucket = exposure_map.setdefault(sector, {"count": 0, "value": 0.0})
        bucket["count"] += 1
        bucket["value"] += mv

    exposures = [
        SectorExposure(
            sector=s,
            position_count=d["count"],
            market_value=d["value"],
            pct_of_portfolio=(d["value"] / total_value) if total_value > 0 else 0.0,
        )
        for s, d in sorted(exposure_map.items(), key=lambda kv: -kv[1]["value"])
    ]

    mag7_count = sum(1 for p in open_pos if p.ticker in MAG7_TICKERS)

    return PortfolioState(
        as_of_date=effective_date,
        starting_capital=starting,
        cash_balance=cash_balance,
        total_value=total_value,
        total_cost_basis=sum(p.cost_basis for p in open_pos),
        unrealized_pnl=unrealized_pnl,
        realized_pnl=realized_pnl,
        position_count=len(open_pos),
        mag7_count=mag7_count,
        open_positions=open_pos,
        closed_positions=closed_pos,
        sector_exposure=exposures,
        price_source=prices,
    )
