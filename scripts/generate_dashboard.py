"""Dashboard HTML üretici CLI.

    python scripts/generate_dashboard.py
    python scripts/generate_dashboard.py --out data/reports/custom.html
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR                         # noqa: E402
from vi.dashboard import render_dashboard              # noqa: E402
from vi.db.connection import connect                   # noqa: E402
from vi.scheduler.freshness import get_data_freshness  # noqa: E402

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=None,
                   help="HTML dosya yolu (default data/reports/dashboard_YYYY-MM-DD.html)")
    args = p.parse_args()

    out_path = args.out or (
        DATA_DIR / "reports" /
        f"dashboard_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.html"
    )

    conn = connect()
    try:
        freshness = get_data_freshness(conn)
        stale = [n for n, f in freshness.items() if f.is_stale]
        if stale:
            log.warning("UYARI: %d dataset bayat: %s", len(stale), ", ".join(stale))
            log.warning("Veriyi tazele: python scripts/run_scheduled.py weekly")

        render_dashboard(conn, output_path=out_path)
    finally:
        conn.close()

    # Sabit URL için "latest" kopyası (http server üzerinden her zaman güncel)
    latest_path = out_path.parent / "dashboard_latest.html"
    latest_path.write_bytes(out_path.read_bytes())

    log.info("Dashboard: %s", out_path)
    log.info("Latest   : %s", latest_path)
    log.info("Browser : http://localhost:8080/dashboard_latest.html  (server açıksa)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
