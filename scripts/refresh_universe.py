"""S&P 500 universe refresh.

Haftalık (Pazartesi 06:00 UTC). datahub.io constituents.csv'yi çeker,
companies tablosunu günceller, addition/removal'ları universe_changes'e yazar.

    python scripts/refresh_universe.py
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.collectors.universe import refresh_universe       # noqa: E402
from vi.db.connection import connect                      # noqa: E402

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = connect()
    try:
        diff = refresh_universe(conn)
        total = conn.execute(
            "SELECT COUNT(*) AS c FROM companies WHERE status = 'active'"
        ).fetchone()["c"]
        conn.commit()
    finally:
        conn.close()

    log.info("Aktif şirket: %d", total)
    log.info("Eklenen: %d, Çıkarılan: %d", len(diff.added), len(diff.removed))
    if diff.added:
        log.info("  + %s", ", ".join(diff.added[:20]) + ("..." if len(diff.added) > 20 else ""))
    if diff.removed:
        log.info("  - %s", ", ".join(diff.removed[:20]) + ("..." if len(diff.removed) > 20 else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
