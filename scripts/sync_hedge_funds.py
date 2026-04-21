"""Hedge fund 13F holdings → Obsidian vault sync.

Usage:
  python scripts/sync_hedge_funds.py                    # tüm fonlar, son quarter
  python scripts/sync_hedge_funds.py --quarters 2       # 2 quarter (diff için)
  python scripts/sync_hedge_funds.py --funds Berkshire_Hathaway,Scion
  python scripts/sync_hedge_funds.py --dry-run          # yazmadan önizle

Vault: VI_OBSIDIAN_VAULT env var → yoksa Obsidian config'den.
CIK listesi: data/hedge_funds.json
Output (tek root, dosya duplikasyonu yok):
  <vault>/HedgeFunds/
    _Dashboard.md         # giriş + fon listesi + cross-fund cluster sinyalleri
    _Consensus.md         # VIEW: 2+ fon konsensüsü tier-sorted index
    Funds/<Slug>.md       # her fonun tam portföyü + quarter hareketleri
    Tickers/<Ticker>.md   # her hisse için TEK sayfa (consensus tier metadata)
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
from pathlib import Path

import _bootstrap  # noqa: F401 — src path setup

from vi.collectors.sec_13f import fetch_parsed_filings
from vi.collectors.sec_shared import make_sec_session
from vi.config import DATA_DIR
from vi.db import connect
from vi.obsidian.hedge_funds import (
    FundSnapshot, compute_changes, resolve_holdings,
    render_dashboard, render_fund_page,
)
from vi.obsidian.resolver import CusipResolver
from vi.obsidian.smart_money import (
    compute_ticker_views, render_consensus_index, render_ticker_page,
)
from vi.obsidian.vault import resolve_vault_path, write_markdown

log = logging.getLogger("sync_hedge_funds")
HEDGE_FUND_ROOT = "HedgeFunds"


def load_funds() -> list[dict]:
    path = DATA_DIR / "hedge_funds.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["funds"]


def build_snapshots(
    funds: list[dict],
    quarters: int,
    resolver: CusipResolver,
) -> list[FundSnapshot]:
    session = make_sec_session()
    # 1) Tüm filings + holdings çek (resolve olmadan)
    raw: list[tuple[dict, list]] = []
    try:
        for fund in funds:
            slug = fund["slug"]
            cik = fund["cik"]
            log.info("→ %s (CIK %d) fetching %d quarters…", slug, cik, quarters)
            parsed = fetch_parsed_filings(cik, quarters=quarters, session=session)
            if not parsed:
                log.warning("  no 13F filings: %s", slug)
                continue
            raw.append((fund, parsed))
            time.sleep(0.1)
    finally:
        session.close()

    # 2) Tüm CUSIP'leri topla, batch prefetch (OpenFIGI)
    all_cusips = set()
    for _, parsed in raw:
        for pf in parsed:
            for h in pf.holdings:
                all_cusips.add(h.cusip)
    log.info("Resolving %d unique CUSIPs…", len(all_cusips))
    resolver.prefetch(sorted(all_cusips))

    # 3) Snapshots'ı oluştur (resolve cache'den hızlı çözer)
    snaps: list[FundSnapshot] = []
    for fund, parsed in raw:
        curr = parsed[0]
        prev = parsed[1] if len(parsed) > 1 else None
        resolved = resolve_holdings(curr.holdings, resolver)
        changes = compute_changes(resolved, prev.holdings) if prev else []
        snaps.append(FundSnapshot(
            fund_slug=fund["slug"],
            fund_name=fund["name"],
            manager=fund["manager"],
            style=fund.get("style", ""),
            filing=curr.filing,
            holdings=resolved,
            changes=changes,
            prev_filing=prev.filing if prev else None,
        ))
    return snaps


def cleanup_legacy_folders(vault: Path) -> None:
    """Eski mimariden kalan klasörleri sil (Companies/, SmartMoney/).

    Tek-root mimaride Tickers/ tek kaynak. Duplikasyonu temizle.
    """
    legacy = [
        vault / HEDGE_FUND_ROOT / "Companies",
        vault / HEDGE_FUND_ROOT / "Moves",
        vault / "SmartMoney",
    ]
    for path in legacy:
        if path.exists():
            shutil.rmtree(path)
            log.info("Removed legacy folder: %s", path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quarters", type=int, default=2,
                    help="Fetch N quarters (diff için en az 2)")
    ap.add_argument("--funds", type=str, default="",
                    help="Virgül ile ayrılmış fund slug listesi (boş=hepsi)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Dosyaları yazma, sadece özet yazdır")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    funds_all = load_funds()
    if args.funds:
        wanted = {s.strip() for s in args.funds.split(",") if s.strip()}
        funds_all = [f for f in funds_all if f["slug"] in wanted]
        if not funds_all:
            log.error("No matching funds. Available: %s",
                      [f["slug"] for f in load_funds()])
            return 1

    log.info("Syncing %d fund(s), %d quarter(s) each.", len(funds_all), args.quarters)

    vault = None
    if not args.dry_run:
        try:
            vault = resolve_vault_path()
        except RuntimeError as e:
            log.error("%s", e)
            return 1
        log.info("Vault: %s", vault)

    conn = connect()
    resolver = CusipResolver(conn)
    try:
        snaps = build_snapshots(funds_all, args.quarters, resolver)
    finally:
        resolver.flush()
        conn.close()

    if not snaps:
        log.error("No snapshots produced.")
        return 1

    # Summary
    print("\n=== SNAPSHOT SUMMARY ===")
    for s in snaps:
        moves = len(s.changes)
        print(f"  {s.fund_slug:28s} | {s.filing.quarter_label} | "
              f"{len(s.holdings):3d} holdings | "
              f"${s.total_value/1e9:6.1f}B AUM | {moves} moves")

    if args.dry_run:
        print("\n(dry-run) markdown yazılmadı.")
        return 0

    # Write files
    assert vault is not None
    cleanup_legacy_folders(vault)
    written = 0

    # Funds/
    for s in snaps:
        md = render_fund_page(s)
        write_markdown(vault, f"{HEDGE_FUND_ROOT}/Funds/{s.fund_slug}.md", md)
        written += 1

    # Tickers/ — tek dosya per hisse (tek-holder dahil tümü)
    views = compute_ticker_views(snaps, min_funds=1)
    for tv in views:
        md = render_ticker_page(tv)
        write_markdown(vault, f"{HEDGE_FUND_ROOT}/Tickers/{tv.key}.md", md)
        written += 1

    # _Consensus.md — VIEW, 2+ fon konsensüsü indeksi
    md = render_consensus_index(views)
    write_markdown(vault, f"{HEDGE_FUND_ROOT}/_Consensus.md", md)
    written += 1

    # _Dashboard.md — giriş noktası
    md = render_dashboard(snaps)
    write_markdown(vault, f"{HEDGE_FUND_ROOT}/_Dashboard.md", md)
    written += 1

    # Tier özet (stdout)
    tier_counts = {"Deep": 0, "Strong": 0, "Moderate": 0, "Single": 0}
    for tv in views:
        tier_counts[tv.tier] += 1
    total = len(views)
    consensus_total = tier_counts["Deep"] + tier_counts["Strong"] + tier_counts["Moderate"]
    print(f"\nTickers: {total}  |  Consensus (3+ fon): {consensus_total}  "
          f"[🔥 Deep={tier_counts['Deep']}  ⭐ Strong={tier_counts['Strong']}  "
          f"• Moderate={tier_counts['Moderate']}]  |  · Single={tier_counts['Single']}")

    print(f"\nWrote {written} markdown file(s) → {vault / HEDGE_FUND_ROOT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
