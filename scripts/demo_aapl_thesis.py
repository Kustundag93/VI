"""Demo: AAPL için gerçek 'passed' thesis kaydı (philosophy doc disiplini)."""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect
from vi.thesis import (
    PremortemScenario, Thesis, get_theses_for_ticker, save_thesis,
)


def main() -> int:
    aapl_pass = Thesis(
        ticker="AAPL",
        created_date="2026-04-17",
        market_view=(
            "Piyasa AI-driven services upsell + premium valuation (fwd PE ~36, P/S 8x) "
            "ile Apple'i wide-moat gold-standard olarak fiyatliyor. "
            "Spot 263 DCF 169 Triangle 156 medianinin %50-70 ustunde. "
            "Implicit assumption: FY26-FY27 revenue growth %10+ resume."
        ),
        own_view=(
            "Apple fundamental moat gercek (wide tier, Helmer 5 strong power, "
            "ROIC 5/5 yil WACC ustu, Beneish -2.48 temiz). Ama fair value triangle "
            "156-176 net; spot %50+ premium. DSO +%40 ve inventory days +%35 son 5 yil "
            "- Services transition revenue recognition timing'ini degistirmis olabilir, "
            "fundamental momentum sanildigindan az."
        ),
        divergence_reason=(
            "Piyasa AI-revenue acceleration'i pre-price ediyor ama 2024-2025 rakamlarda "
            "gorunur degil. Bu benim icin 'Mr. Market populer sarkiyi dinliyor, tarti "
            "tartmiyor' durumu. Philosophy doc Part V 2026 kalibrasyonu: 'Mag 7 genelde "
            "pas, istisna major selloff sonrasi'."
        ),
        invalidation_criteria=[
            "Spot fiyat -%30 cekilir ve fair range (156-176) icine girerse thesis invalid (alim baslar)",
            "AI-driven revenue acceleration FY26 Q4'a kadar gerceklesir (revenue YoY +%15+) - market premium hakli",
            "DSO/inventory trend stabilize olur VE revenue growth >%10 - premium unjustified argumanim cokmus olur",
        ],
        premortem_scenarios=[
            PremortemScenario(
                description="AI services upsell hizli: FY26-27 revenue %15+ CAGR, market premium hakli, pas opportunity cost",
                probability=0.30, expected_loss_pct=0.25,
            ),
            PremortemScenario(
                description="Mag 7 correction -40%: AAPL 160 civarina iner, fair value aliminim gerceklesir",
                probability=0.35, expected_loss_pct=0.0,
            ),
            PremortemScenario(
                description="China tension escalation: supply chain disruption, AAPL -%25 re-rate",
                probability=0.15, expected_loss_pct=0.0,
            ),
            PremortemScenario(
                description="AI disappointment narrative: AAPL -%15 re-rate",
                probability=0.20, expected_loss_pct=0.0,
            ),
        ],
        conviction_score=4,
        risk_score=3,
        moat_tier="wide",
        management_tier="good",
        dcf_per_share=168.93,
        relative_per_share=155.90,
        pessimistic_floor=3.20,
        spot_at_creation=263.40,
        catalyst_ids=[],
        status="passed",
        notes=(
            "PAS KARARI. Margin of safety yok (spot DCF'nin 1.56x'i). Aktif catalyst yok. "
            "Wide moat gercek ama tek basina pas kriterini override etmez. "
            "Watchlist'e eklenecek: spot 180 altina inerse Layer 2 yeniden analiz."
        ),
        closed_reason="No margin of safety + no active catalyst",
    )

    conn = connect()
    try:
        tid = save_thesis(conn, aapl_pass)
        print(f"AAPL passed thesis saved: id={tid}")

        for t in get_theses_for_ticker(conn, "AAPL"):
            print()
            print(f"=== Thesis #{t.thesis_id} - {t.ticker} - {t.status.upper()} ===")
            print(f"  Conviction: {t.conviction_score}/5   Risk: {t.risk_score}/5")
            print(f"  Actionability gate: {t.meets_actionability_threshold}")
            print(f"  Snapshot: DCF ${t.dcf_per_share}, Rel ${t.relative_per_share}, Spot ${t.spot_at_creation}")
            premium = (t.spot_at_creation / t.dcf_per_share - 1) * 100
            print(f"  Premium to fair: {premium:+.0f}% vs DCF")
            print(f"  Invalidation criteria: {len(t.invalidation_criteria)}")
            for i, crit in enumerate(t.invalidation_criteria, 1):
                print(f"    {i}. {crit[:90]}...")
            print(f"  Pre-mortem: {len(t.premortem_scenarios)} senaryo, "
                  f"toplam bear prob {t.premortem_total_probability:.0%}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
