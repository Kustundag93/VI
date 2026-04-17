"""yfinance daily fiyat refresh.

Kullanım:
    python scripts/refresh_prices.py                    # companies tablosundaki hepsi
    python scripts/refresh_prices.py --ticker AAPL
    python scripts/refresh_prices.py --ticker AAPL MSFT
    python scripts/refresh_prices.py --full             # 10 yıl backfill (incremental değil)
    python scripts/refresh_prices.py --years 5
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.collectors.yfinance_prices import DEFAULT_HISTORY_YEARS, collect_all   # noqa: E402
from vi.db.connection import connect                                           # noqa: E402

log = logging.getLogger(__name__)


def _all_active_tickers(conn):
    rows = conn.execute(
        "SELECT ticker FROM companies WHERE status = 'active' ORDER BY ticker"
    ).fetchall()
    return [r["ticker"] for r in rows]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", nargs="+", help="Belirli ticker'lar")
    p.add_argument("--full", action="store_true", help="Tam backfill (incremental değil)")
    p.add_argument("--years", type=int, default=DEFAULT_HISTORY_YEARS,
                   help=f"Kaç yıl geriye (default: {DEFAULT_HISTORY_YEARS})")
    args = p.parse_args()

    conn = connect()
    try:
        tickers = [t.upper() for t in args.ticker] if args.ticker else _all_active_tickers(conn)
        if not tickers:
            log.warning("Hedef ticker yok — önce refresh_universe.py çalıştır.")
            return 1

        log.info("%d ticker işlenecek (incremental=%s, years=%d)",
                 len(tickers), not args.full, args.years)
        results = collect_all(
            conn, tickers,
            years=args.years, incremental=not args.full,
        )
    finally:
        conn.close()

    ok = sum(1 for n in results.values() if n >= 0)
    failed = [t for t, n in results.items() if n < 0]
    total_rows = sum(n for n in results.values() if n >= 0)
    log.info("Başarılı: %d / %d | Toplam satır: %d", ok, len(results), total_rows)
    if failed:
        log.warning("Başarısız: %s", ", ".join(failed[:20]) + ("..." if len(failed) > 20 else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
