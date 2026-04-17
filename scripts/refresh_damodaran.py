"""Damodaran sektör dataset refresh.

Yıllık çalıştırılır (spec: 15 Ocak hedefi). Manuel:
    python scripts/refresh_damodaran.py [--dest data/cache/damodaran]
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.collectors.damodaran import refresh_all        # noqa: E402
from vi.config import DATA_DIR                         # noqa: E402
from vi.db.connection import connect                   # noqa: E402

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dest",
        type=Path,
        default=DATA_DIR / "cache" / "damodaran",
        help="İndirilen XLS dosyalarının tutulacağı dizin",
    )
    args = parser.parse_args()

    conn = connect()
    try:
        results = refresh_all(args.dest, conn)
        conn.commit()
    finally:
        conn.close()

    for name, n in results.items():
        status = "FAIL" if n < 0 else f"{n} satır"
        log.info("  %s: %s", name, status)
    failed = [k for k, v in results.items() if v < 0]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
