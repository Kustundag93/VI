"""SEC EDGAR fundamentals refresh.

Kullanım:
    # Tek şirket (test için)
    python scripts/refresh_fundamentals.py --ticker AAPL --cik 320193

    # companies tablosundaki tüm CIK'leri tara
    python scripts/refresh_fundamentals.py --all

Not: Faz 1'de companies tablosu step 7 (universe collector) ile doldurulacak.
Bu script o zamana dek tekil ticker ile test için kullanılır.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.collectors.sec_edgar import (                  # noqa: E402
    CompanyRef, collect_company, make_sec_session,
)
from vi.db.connection import connect                   # noqa: E402

log = logging.getLogger(__name__)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", help="Tek ticker (örn. AAPL)")
    p.add_argument("--cik", type=int, help="CIK (örn. 320193)")
    p.add_argument("--all", action="store_true", help="companies tablosundaki herkes")
    return p.parse_args()


def _companies_from_db(conn) -> list[CompanyRef]:
    rows = conn.execute(
        "SELECT ticker, cik FROM companies WHERE cik IS NOT NULL AND status != 'removed'"
    ).fetchall()
    return [CompanyRef(ticker=r["ticker"], cik=int(r["cik"])) for r in rows]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = _parse_args()

    conn = connect()
    session = make_sec_session()
    try:
        if args.all:
            targets = _companies_from_db(conn)
            if not targets:
                log.warning("companies tablosu boş — önce universe collector'ı çalıştır.")
                return 1
        elif args.ticker and args.cik:
            targets = [CompanyRef(ticker=args.ticker.upper(), cik=args.cik)]
        else:
            print("--ticker + --cik ya da --all kullan.", file=sys.stderr)
            return 2

        total_rows = 0
        for ref in targets:
            try:
                n = collect_company(ref, conn, session=session)
                conn.commit()
                log.info("%s (CIK %d) → %d satır", ref.ticker, ref.cik, n)
                total_rows += n
            except FileNotFoundError:
                log.warning("%s (CIK %d): SEC'te bulunamadı", ref.ticker, ref.cik)
            except Exception:  # noqa: BLE001
                log.exception("%s başarısız", ref.ticker)
        log.info("Toplam yazılan satır: %d", total_rows)
    finally:
        session.close()
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
