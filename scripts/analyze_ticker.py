"""Tek ticker deep dive — Layer 1 eligibility + Layer 2 evidence bundle.

Agent session'da çağrılır; çıktıyı okur, sonra Layer 2/3 karar verir.
Tek komutla:
  - Stage A durumu (+ neden elenmiş/geçmişse)
  - Valuation triangle (DCF + Relative + Liquidation)
  - Moat evidence (ROIC durability, margin stability, buyback)
  - Management quick (CFO/NI, DSO, inventory, red flags)
  - Active catalysts
  - Recent SEC events (son 180 gün)
  - Agent prompts (karar için)

    python scripts/analyze_ticker.py AAPL
    python scripts/analyze_ticker.py AAPL --moat wide   # DCF moat tier override
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.api.companies import get_company_info                           # noqa: E402
from vi.api.events import get_sec_events                                # noqa: E402
from vi.api.metrics import get_metric_series                            # noqa: E402
from vi.api.prices import get_latest_price                              # noqa: E402
from vi.api.sector import get_sector_wacc                               # noqa: E402
from vi.catalyst import get_active_catalysts                            # noqa: E402
from vi.db.connection import connect                                    # noqa: E402
from vi.format import fmt_money, fmt_pct                                # noqa: E402
from vi.management.evidence import (                                    # noqa: E402
    count_red_flags, get_cfo_ni_ratio_3y, get_dso_trend,
    get_incremental_roic, get_inventory_days_trend,
)
from vi.moat.evidence import (                                          # noqa: E402
    get_gross_margin_stability, get_roic_durability, get_share_count_change,
)
from vi.valuation import (                                              # noqa: E402
    DCFAssumptions, MOAT_CAP_YEARS,
    build_valuation_triangle, compute_dcf, compute_liquidation_floor,
    compute_relative_valuation, get_risk_free_rate,
    infer_base_fcf, infer_initial_growth, infer_net_debt,
    latest_diluted_shares,
)

log = logging.getLogger(__name__)


def _fmt_money(v):
    return fmt_money(v, scale=True, na="n/a")


def _fmt_pct(v, decimals=1):
    return fmt_pct(v, decimals=decimals, na="n/a")


def _latest_stage_a(conn, ticker):
    row = conn.execute(
        """SELECT * FROM stage_a_results
           WHERE ticker = ? ORDER BY evaluation_date DESC LIMIT 1""",
        (ticker,),
    ).fetchone()
    return dict(row) if row else None


def _print_section(title):
    log.info("")
    log.info("=" * 70)
    log.info(title)
    log.info("=" * 70)


def _build_triangle(
    conn, ticker: str, *, spot: float | None, moat_tier: str,
):
    """DCF + Relative + Liquidation → (dcf, triangle). spot=None ise MoS hesaplanmaz."""
    base_fcf = infer_base_fcf(conn, ticker, method="avg_3y")
    net_debt = infer_net_debt(conn, ticker)
    shares = latest_diluted_shares(conn, ticker)
    sector_wacc = get_sector_wacc(conn, ticker)
    inferred_growth = infer_initial_growth(conn, ticker)
    rf = get_risk_free_rate(conn)

    dcf = None
    if all(v is not None for v in (base_fcf, net_debt, shares)):
        growth = inferred_growth if inferred_growth is not None else 0.05
        terminal = min(rf, 0.025) if rf else 0.025
        wacc = sector_wacc if sector_wacc is not None else 0.10
        if terminal >= wacc:
            terminal = max(0.01, wacc - 0.02)
        try:
            dcf = compute_dcf(DCFAssumptions(
                base_fcf=base_fcf, initial_growth_rate=growth,
                cap_years=MOAT_CAP_YEARS[moat_tier],
                terminal_growth=terminal, wacc=wacc,
                net_debt=net_debt, diluted_shares=shares,
            ))
        except Exception as e:
            log.warning("  DCF error: %s", e)

    rel = compute_relative_valuation(conn, ticker)
    if not rel.methods:
        rel = None
    liq = compute_liquidation_floor(conn, ticker)

    triangle = build_valuation_triangle(
        ticker, spot_price=spot, dcf=dcf, relative=rel, liquidation=liq,
    )
    return dcf, triangle


def analyze(conn, ticker: str, *, moat_tier: str = "medium") -> int:
    ticker = ticker.upper()

    # --- Company meta ---
    info = get_company_info(conn, ticker)
    if info is None:
        log.error("Ticker %s companies tablosunda yok.", ticker)
        log.error("Önce `scripts/refresh_universe.py` çalıştır.")
        return 1

    _print_section(f"{ticker} Deep Dive")
    log.info("  %s", info.name)
    log.info("  Sector:    %s / %s", info.gics_sector, info.gics_sub_industry)
    log.info("  Damodaran: %s", info.damodaran_industry or "(missing)")
    log.info("  CIK:       %s", info.cik or "(missing)")
    log.info("  Status:    %s", info.status)

    spot_row = get_latest_price(conn, ticker)
    if spot_row:
        log.info("  Spot:      %s (as of %s)", _fmt_money(spot_row[1]), spot_row[0])

    # --- Stage A ---
    _print_section("LAYER 1 STAGE A")
    stage_a = _latest_stage_a(conn, ticker)
    if stage_a:
        log.info("  Evaluation: %s (FY %d)",
                 stage_a["evaluation_date"], stage_a["evaluation_year"])
        log.info("  Status: %s", "PASSED" if stage_a["passed"] else "FAILED")
        log.info("  Piotroski: %s/9", stage_a["piotroski_fscore"])
        for k in ("roic_t", "roic_tm1", "roic_tm2"):
            if stage_a.get(k) is not None:
                log.info("  %s: %s", k, _fmt_pct(stage_a[k]))
        if stage_a.get("wacc") is not None:
            log.info("  WACC: %s (%s)",
                     _fmt_pct(stage_a["wacc"]), stage_a["wacc_source"])
        if stage_a.get("cfo_ni_ratio_3y") is not None:
            log.info("  CFO/NI 3y: %.2f", stage_a["cfo_ni_ratio_3y"])
        log.info("  Red flag combo: %s",
                 "YES" if stage_a["has_red_flag_combo"] else "No")
        reasons = json.loads(stage_a["reasons_failed"] or "[]")
        if reasons:
            log.info("  Failed reasons:")
            for r in reasons:
                log.info("    - %s", r)
    else:
        log.info("  Henüz değerlendirilmedi. `scripts/run_stage_a.py --ticker %s` çalıştır.", ticker)

    # --- Valuation triangle ---
    _print_section("LAYER 2a VALUATION TRIANGLE")
    spot = spot_row[1] if spot_row else None
    dcf, triangle = _build_triangle(conn, ticker, spot=spot, moat_tier=moat_tier)

    log.info("  %-30s %s", "DCF (moat=%s):" % moat_tier, _fmt_money(triangle.dcf_per_share))
    if dcf:
        log.info("      (WACC %s, growth %s, terminal %s)",
                 _fmt_pct(dcf.assumptions.wacc, 2),
                 _fmt_pct(dcf.assumptions.initial_growth_rate, 2),
                 _fmt_pct(dcf.assumptions.terminal_growth, 2))
    log.info("  %-30s %s", "Relative preferred:", _fmt_money(triangle.relative_preferred_per_share))
    log.info("  %-30s %s", "Relative median:", _fmt_money(triangle.relative_median_per_share))
    log.info("  %-30s %s", "NCAV (Graham):", _fmt_money(triangle.ncav_per_share))
    log.info("  %-30s %s", "Tangible book:", _fmt_money(triangle.tangible_book_per_share))
    log.info("  %-30s %s (%s)", "Pessimistic floor:",
             _fmt_money(triangle.pessimistic_floor), triangle.floor_source or "n/a")
    log.info("")
    log.info("  MoS vs DCF:          %s", _fmt_pct(triangle.mos_vs_dcf))
    log.info("  MoS vs Relative:     %s", _fmt_pct(triangle.mos_vs_relative_preferred))
    log.info("  MoS vs Median:       %s", _fmt_pct(triangle.mos_vs_median_relative))

    # --- Moat evidence ---
    _print_section("LAYER 2b MOAT EVIDENCE")
    roic_dur = get_roic_durability(conn, ticker, n_years=5)
    log.info("  ROIC durability (5y): %d/%d years > WACC",
             roic_dur.get("years_above_wacc", 0), roic_dur.get("years_analyzed", 0))
    if roic_dur.get("mean_roic") is not None:
        log.info("  Mean ROIC: %s (WACC %s, source: %s)",
                 _fmt_pct(roic_dur["mean_roic"]),
                 _fmt_pct(roic_dur.get("wacc_used")),
                 roic_dur.get("wacc_source"))
    margin = get_gross_margin_stability(conn, ticker, n_years=5)
    if margin.get("cv") is not None:
        log.info("  Gross margin CV: %.2f%% (mean %.1f%%, lower=stable)",
                 margin["cv"] * 100, margin["mean_margin"] * 100)
    share = get_share_count_change(conn, ticker, n_years=5)
    if share.get("pct_change") is not None:
        log.info("  Share count change (5y): %s (annualized %s)",
                 _fmt_pct(share["pct_change"]),
                 _fmt_pct(share.get("annualized_pct")))

    # --- Management quick ---
    _print_section("LAYER 2c MANAGEMENT QUICK")
    cfo_ni = get_cfo_ni_ratio_3y(conn, ticker)
    if cfo_ni.get("ratio") is not None:
        log.info("  CFO/NI 3y: %.2f (spec >= 0.85)", cfo_ni["ratio"])
    dso = get_dso_trend(conn, ticker, n_years=5)
    if dso.get("pct_change") is not None:
        log.info("  DSO trend (5y): %.1f -> %.1f days (%s)",
                 dso["earliest_dso"], dso["latest_dso"],
                 _fmt_pct(dso["pct_change"]))
    inv = get_inventory_days_trend(conn, ticker, n_years=5)
    if inv.get("pct_change") is not None:
        log.info("  Inventory days (5y): %.1f -> %.1f (%s)",
                 inv["earliest_days"], inv["latest_days"],
                 _fmt_pct(inv["pct_change"]))
    ir = get_incremental_roic(conn, ticker, n_years=5)
    if ir.get("incremental_roic") is not None:
        log.info("  Incremental ROIC (%s): %s",
                 ir.get("period"), _fmt_pct(ir["incremental_roic"]))
    elif ir.get("reason"):
        log.info("  Incremental ROIC: N/A (%s)", ir["reason"])
    rf_flags = count_red_flags(conn, ticker)
    log.info("  Red flags: %d (%s)", rf_flags["count"], rf_flags["severity"])
    for f in rf_flags["flags"]:
        log.info("    - %s", f)

    # --- Catalysts ---
    _print_section("LAYER 2d CATALYSTS")
    active = get_active_catalysts(conn, ticker=ticker)
    if active:
        for c in active:
            log.info(
                "  #%d %s  (timeline %dmo, p=%.0f%%)",
                c.catalyst_id, c.catalyst_type,
                c.expected_timeline_months, c.probability * 100,
            )
            log.info("       %s", c.description[:120])
    else:
        log.info("  Active: 0  ← SPEC: catalyst yoksa pozisyon açılmaz")

    # --- Recent SEC events ---
    _print_section("RECENT SEC EVENTS (180d)")
    since = (datetime.now(timezone.utc).date() - timedelta(days=180)).isoformat()
    events = get_sec_events(conn, ticker, since_date=since)
    if events:
        for e in events[:10]:
            log.info("  %s  %-10s  items=%s", e.filing_date, e.form, e.items)
    else:
        log.info("  (son 180 gün içinde kritik event yok)")

    # --- Agent prompts ---
    _print_section("AGENT PROMPTS (Layer 3 karar için)")
    log.info("%s", _AGENT_PROMPTS_TEXT)
    return 0


_AGENT_PROMPTS_TEXT = """  Thesis 3-bileşen:
    - Piyasa bu ticker hakkında ne düşünüyor?
    - Ben ne düşünüyorum (intrinsic value tahmin)?
    - Farkımın nedeni ne (spesifik factor)?

  DCF kalibrasyonu:
    - Moat tier? (wide/medium/narrow/none)
    - Initial growth base rate'de makul mi?
    - Terminal growth ≤ risk-free rate?

  Catalyst: 12-36 ayda değer realizasyonu sağlayacak mekanizma?
  Pre-mortem: 3 senaryo −%40+ kayıp nedenleri?
  Invalidation criteria: thesis hangi şartlarda geçersiz?
  Portfolio constraints: %15 tek poz, %30 sektör, Mag 7 ≤ 2?

Kullanılacak API'lar (agent session'da):
  save_moat_assessment(conn, MoatAssessment(...))
  save_management_assessment(conn, ManagementAssessment(...))
  save_catalyst(conn, Catalyst(...))
  save_thesis(conn, Thesis(...))
  run_decision_checklist(conn, thesis, ...)"""


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("ticker")
    p.add_argument("--moat", choices=list(MOAT_CAP_YEARS), default="medium",
                   help="DCF moat tier (default medium, CAP 8y)")
    args = p.parse_args()

    conn = connect()
    try:
        return analyze(conn, args.ticker, moat_tier=args.moat)
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
