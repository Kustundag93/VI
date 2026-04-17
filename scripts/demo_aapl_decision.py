"""Demo: AAPL için Layer 3 end-to-end — thesis + Kelly + constraints + checklist."""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect
from vi.decision import run_decision_checklist
from vi.kelly import suggest_size_from_thesis
from vi.portfolio import get_portfolio_state
from vi.thesis import get_thesis


def main() -> int:
    conn = connect()
    try:
        # AAPL thesis (daha önce demo_aapl_thesis.py tarafından kaydedildi)
        thesis = get_thesis(conn, 1)
        if thesis is None:
            print("Thesis bulunamadı — önce scripts/demo_aapl_thesis.py çalıştır.")
            return 1

        state = get_portfolio_state(conn)
        print(f"=== AAPL — {thesis.status.upper()} thesis end-to-end ===")
        print(f"Portfolio: starting=${state.starting_capital:,.0f}, "
              f"cash=${state.cash_balance:,.0f}, positions={state.position_count}")
        print()

        # Kelly sizing
        print("--- Kelly Sizing ---")
        kelly = suggest_size_from_thesis(thesis, portfolio_value=state.total_value)
        print(f"  Actionable: {kelly.is_actionable}")
        print(f"  Rationale: {kelly.rationale}")
        print()

        # Decision checklist
        print("--- Decision Checklist (11 items) ---")
        result = run_decision_checklist(
            conn, thesis,
            portfolio_state=state,
            proposed_dollar_amount=kelly.dollar_amount,
            proposed_sector="Information Technology",
            agent_checks={
                8: (True, "Base rate Damodaran sector growth median'dan kalibre"),
                9: (True, "Commitment bias var (AAPL daha önce izlendi), anchoring risk — thesis'te not alındı"),
                10: (False, "Sarkaç greed tarafında, Mag 7 %33 concentration, Lollapalooza 2+ signal"),
            },
        )

        for item in result.items:
            status_char = {
                True: "PASS", False: "FAIL", None: "--- ",
            }[item.passed]
            tag = f"[{item.severity.upper():12s}]" if item.severity != "info" else ""
            print(f"  {status_char} #{item.item_number:2d}. {item.title}")
            print(f"         {item.detail[:100]}")
            if tag:
                print(f"         {tag}")

        print()
        print(f"Blocks: {len(result.blocks)}")
        print(f"Agent input needed: {result.agent_input_needed}")
        print(f"all_checks_passed: {result.all_checks_passed}")
        print()
        if not result.all_checks_passed:
            print("SONUC: Pozisyon acilmiyor. Blokeler:")
            for b in result.blocks:
                print(f"  - #{b.item_number}: {b.detail[:80]}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
