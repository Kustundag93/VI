#!/usr/bin/env python3
"""Execute batch market orders for 25 tickers, $1000 each.

Kullanım:
    python scripts/execute_batch_orders.py
"""
from __future__ import annotations

import logging
import math
import sys
import time
from pathlib import Path

import _bootstrap  # noqa: F401

from vi.api import vi_db
from vi.broker import IBKRClient, IBKRConfig

log = logging.getLogger(__name__)

TICKERS = [
    "BN", "META", "ICE", "FISV", "NFLX",
    "CB", "LLYVK", "DASH", "MDLN", "NOW",
    "AMAT", "UNP", "CRM", "TRU", "GEHC",
    "BLK", "ELV", "ZBH", "RKT", "CDW",
    "DE", "AJG", "ISRG", "CI", "PGR",
]

TARGET_SIZE = 1000.0  # $1000 per position


def get_latest_prices(db_conn) -> dict[str, float]:
    """DB'den en son kapanış fiyatlarını çek."""
    cursor = db_conn.cursor()
    prices = {}
    for ticker in TICKERS:
        try:
            cursor.execute(
                "SELECT close FROM prices WHERE ticker=? ORDER BY trade_date DESC LIMIT 1",
                (ticker,)
            )
            row = cursor.fetchone()
            if row:
                prices[ticker] = row[0]
        except Exception as e:
            log.warning("Failed to fetch price for %s: %s", ticker, e)
    return prices


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    # Fetch prices
    log.info("Fetching latest prices from database...")
    with vi_db() as conn:
        prices = get_latest_prices(conn)

    if not prices:
        log.error("No prices found in database. Run backfill first.")
        return 1

    log.info("Got prices for %d tickers", len(prices))

    # Calculate shares
    orders = []
    for ticker in TICKERS:
        if ticker not in prices:
            log.warning("  %s: no price, skipping", ticker)
            continue
        price = prices[ticker]
        shares = max(1, math.floor(TARGET_SIZE / price))
        orders.append((ticker, shares, price))
        log.info("  %s: $%.2f × %d shares = $%.2f", ticker, price, shares, shares * price)

    log.info("")
    log.info("Total: %d orders, ~$%.2f", len(orders), len(orders) * TARGET_SIZE)

    # Connect & place orders
    config = IBKRConfig(host="127.0.0.1", port=7497, client_id=1)
    try:
        with IBKRClient(config) as client:
            log.info("Connected to IBKR (%s)", client.config.is_paper() and "PAPER" or "LIVE")

            account = client.get_account_summary()
            log.info("Account: %s | Cash: $%.2f", account.account_id, account.cash_balance or 0)
            log.info("")

            results = []
            for ticker, shares, price in orders:
                result = client.place_market_order(
                    ticker, shares=shares, action="BUY", dry_run=False
                )
                results.append(result)
                status_mark = "OK" if result.status == "submitted" else "FAIL"
                log.info(
                    "  %s %s: %d shares @ $%.2f → %s (order_id=%s)",
                    status_mark, ticker, shares, price, result.status, result.order_id
                )

            # Orderların gerçekten submit edilmesini bekle (async placeOrder)
            log.info("")
            log.info("Waiting for orders to be submitted to exchange...")
            client._ib.sleep(5)

            # Order status'larını kontrol et
            log.info("")
            log.info("=== Final Order Status ===")
            trades = client._ib.trades()
            for t in trades:
                log.info(
                    "  %s: %s %s → %s (filled=%s)",
                    t.contract.symbol, t.order.action, t.order.totalQuantity,
                    t.orderStatus.status, t.orderStatus.filled
                )

            log.info("")
            log.info("Summary: %d submitted, %d errors",
                     sum(1 for r in results if r.status == "submitted"),
                     sum(1 for r in results if r.status == "error"))

    except ConnectionError as e:
        log.error("FAIL: %s", e)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
