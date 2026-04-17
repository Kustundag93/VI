"""IBKR bağlantı smoke test — TWS/Gateway çalışıyor mu?

Kullanım:
    # Default paper port 7497 (TWS)
    python scripts/ibkr_test_connection.py

    # Gateway paper
    python scripts/ibkr_test_connection.py --port 4002

    # Test bir dry-run order
    python scripts/ibkr_test_connection.py --test-order AAPL

UYARI: --submit bayrağı açıkça verilmedikçe gerçek order GÖNDERİLMEZ.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.broker import (                                      # noqa: E402
    DEFAULT_PAPER_PORT_TWS, IBKRClient, IBKRConfig,
)

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=DEFAULT_PAPER_PORT_TWS,
                   help=f"TWS paper=7497, Gateway paper=4002 (default {DEFAULT_PAPER_PORT_TWS})")
    p.add_argument("--client-id", type=int, default=1)
    p.add_argument("--test-order", metavar="TICKER",
                   help="Dry-run order test (ticker, 1 share BUY)")
    p.add_argument("--submit", action="store_true",
                   help="TEHLİKELİ: gerçek order gönder (varsayılan dry-run)")
    args = p.parse_args()

    config = IBKRConfig(host=args.host, port=args.port, client_id=args.client_id)
    log.info("Connecting to %s:%d (paper=%s)...", config.host, config.port, config.is_paper())

    try:
        with IBKRClient(config) as client:
            log.info("Connected: %s", client.is_connected)

            try:
                summary = client.get_account_summary()
                log.info("")
                log.info("=== Account Summary ===")
                log.info("  Account ID:       %s", summary.account_id)
                log.info("  Net Liquidation:  $%s", summary.net_liquidation)
                log.info("  Cash Balance:     $%s", summary.cash_balance)
                log.info("  Buying Power:     $%s", summary.buying_power)
                log.info("  Positions Value:  $%s", summary.total_positions_value)
            except Exception:
                log.exception("Account summary failed")

            try:
                positions = client.get_positions()
                log.info("")
                log.info("=== Positions (%d) ===", len(positions))
                for p in positions[:10]:
                    log.info(
                        "  %-6s  shares=%.0f  avg=$%.2f",
                        p.symbol, p.shares, p.average_cost,
                    )
            except Exception:
                log.exception("Positions query failed")

            if args.test_order:
                log.info("")
                log.info("=== Test Order ===")
                result = client.place_market_order(
                    args.test_order, shares=1, action="BUY",
                    dry_run=not args.submit,
                )
                log.info("  Action: BUY 1 %s", args.test_order)
                log.info("  Dry run: %s", result.dry_run)
                log.info("  Status: %s", result.status)
                if result.order_id:
                    log.info("  Order ID: %s", result.order_id)
                if result.error:
                    log.warning("  Error: %s", result.error)
    except ConnectionError as e:
        log.error("FAIL: %s", e)
        log.error("Troubleshooting:")
        log.error("  1. TWS/Gateway açık mı?")
        log.error("  2. Settings → API → Enable ActiveX and Socket Clients")
        log.error("  3. Port numarası doğru mu? (TWS paper=7497, Gateway paper=4002)")
        log.error("  4. Trusted IP listesine 127.0.0.1 eklenmiş mi?")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
