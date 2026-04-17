"""Fundamentals tablosundan company_metrics tablosunu hesaplar.

Kullanım:
    python scripts/compute_metrics.py                 # hepsi
    python scripts/compute_metrics.py --ticker AAPL   # tek
    python scripts/compute_metrics.py --from 2020     # bu yıldan itibaren
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect                              # noqa: E402
from vi.metrics.runner import process_all, process_ticker         # noqa: E402

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", help="Tek ticker")
    p.add_argument("--from", dest="from_year", type=int, default=0)
    args = p.parse_args()

    conn = connect()
    try:
        if args.ticker:
            n = process_ticker(conn, args.ticker.upper(), from_year=args.from_year)
            log.info("%s → %d satır", args.ticker.upper(), n)
        else:
            results = process_all(conn, from_year=args.from_year)
            for t, n in results.items():
                log.info("%s → %d satır", t, n)
            log.info("Toplam: %d satır", sum(n for n in results.values() if n > 0))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
