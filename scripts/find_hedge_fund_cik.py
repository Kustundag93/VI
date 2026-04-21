"""SEC EDGAR full-text search → hedge fund CIK lookup.

Usage:
  python scripts/find_hedge_fund_cik.py "viking global"
  python scripts/find_hedge_fund_cik.py "baupost group" --since 2024-01-01

Output: top 10 hits — CIK, entity name, latest 13F-HR filing date.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict

import _bootstrap  # noqa: F401

import requests

from vi.collectors.sec_shared import SEC_RATE_LIMITER, make_sec_session

SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"


def find(query: str, since: str = "2024-01-01", limit: int = 10) -> list[dict]:
    """Query SEC full-text search for 13F-HR filings."""
    session = make_sec_session()
    try:
        SEC_RATE_LIMITER.wait()
        r = session.get(
            SEARCH_URL,
            params={
                "q": f'"{query}"',
                "forms": "13F-HR",
                "dateRange": "custom",
                "startdt": since,
                "enddt": "2030-12-31",
            },
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
    finally:
        session.close()

    # Aggregate by CIK: latest filing, entity display name
    by_cik: dict[str, dict] = defaultdict(lambda: {"count": 0, "latest": ""})
    for h in data.get("hits", {}).get("hits", []):
        src = h.get("_source", {})
        ciks = src.get("ciks", [])
        if not ciks:
            continue
        cik = ciks[0].lstrip("0") or "0"
        name = (src.get("display_names", [""])[0]).split("(")[0].strip()
        date = src.get("file_date", "")
        entry = by_cik[cik]
        entry["name"] = entry.get("name") or name
        entry["count"] += 1
        if date > entry["latest"]:
            entry["latest"] = date

    results = [
        {"cik": int(c), "name": v["name"], "latest_filing": v["latest"], "filings_count": v["count"]}
        for c, v in by_cik.items()
    ]
    results.sort(key=lambda x: x["latest_filing"], reverse=True)
    return results[:limit]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("query", help="Fund name search string (e.g. 'viking global')")
    ap.add_argument("--since", default="2024-01-01",
                    help="Filter to filings after this date (YYYY-MM-DD)")
    ap.add_argument("--limit", type=int, default=10)
    args = ap.parse_args()

    hits = find(args.query, since=args.since, limit=args.limit)
    if not hits:
        print(f"No 13F-HR filings found for query: {args.query!r}")
        return 1

    print(f"\n=== {args.query!r} — {len(hits)} distinct 13F filer(s) since {args.since} ===\n")
    print(f"{'CIK':>10}  {'Latest':10}  {'#':>3}  Entity")
    print("-" * 80)
    for h in hits:
        print(f"{h['cik']:>10}  {h['latest_filing']:10}  {h['filings_count']:>3}  {h['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
