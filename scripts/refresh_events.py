"""SEC 8-K / NT event refresh.

companies tablosundaki tüm aktif şirketlerin submissions'ını inceler;
kritik item'lı (4.01/4.02/5.02) 8-K'lar ve NT 10-K/10-Q'lar sec_events'e yazılır.

    python scripts/refresh_events.py               # hepsi, incremental
    python scripts/refresh_events.py --ticker AAPL --cik 320193
    python scripts/refresh_events.py --full        # tüm 'recent' bloğu
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.collectors.sec_events import collect_events, make_sec_session  # noqa: E402
from vi.db.connection import connect                                    # noqa: E402

log = logging.getLogger(__name__)


def _active_companies(conn):
    rows = conn.execute(
        "SELECT ticker, cik FROM companies WHERE cik IS NOT NULL AND status = 'active'"
    ).fetchall()
    return [(r["ticker"], int(r["cik"])) for r in rows]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--ticker")
    p.add_argument("--cik", type=int)
    p.add_argument("--full", action="store_true", help="Incremental değil, tüm 'recent' bloğu")
    args = p.parse_args()

    conn = connect()
    session = make_sec_session()
    try:
        if args.ticker and args.cik:
            targets = [(args.ticker.upper(), args.cik)]
        else:
            targets = _active_companies(conn)
            if not targets:
                log.warning("companies tablosu boş — önce refresh_universe.py çalıştır.")
                return 1

        total = 0
        for ticker, cik in targets:
            try:
                n = collect_events(
                    ticker, cik, conn,
                    session=session, incremental=not args.full,
                )
                conn.commit()
                if n:
                    log.info("%s (CIK %d): %d yeni event", ticker, cik, n)
                total += n
            except FileNotFoundError:
                log.warning("%s (CIK %d): submissions bulunamadı", ticker, cik)
            except Exception:
                log.exception("%s başarısız", ticker)
        log.info("Toplam yazılan event: %d", total)
    finally:
        session.close()
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
