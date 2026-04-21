"""FRED makro serileri refresh.

Kullanım:
    python scripts/refresh_fred.py              # incremental (varsayılan)
    python scripts/refresh_fred.py --full       # full backfill
    python scripts/refresh_fred.py --series DGS10 VIXCLS
"""
from __future__ import annotations

import argparse
import logging

import _bootstrap  # noqa: F401

from vi.collectors.fred import SERIES, refresh_all    # noqa: E402
from vi.db import connect                  # noqa: E402

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--full", action="store_true", help="Tüm tarihçe (incremental değil)")
    p.add_argument("--series", nargs="+", help="Belirli seri ID'leri", default=None)
    args = p.parse_args()

    series = args.series if args.series else list(SERIES.keys())
    conn = connect()
    try:
        results = refresh_all(conn, series=series, incremental=not args.full)
        conn.commit()
    finally:
        conn.close()

    for sid, n in results.items():
        status = "FAIL" if n < 0 else f"{n} obs"
        log.info("  %-16s %s", sid, status)
    failed = [s for s, n in results.items() if n < 0]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
