"""Decision checklist — spec Layer 3f (final gate before açma kararı).

Spec'in 11 maddesini otomatik tarar. Maddelerin çoğu deterministik (Thesis +
Layer 2 snapshot + portfolio state'den çıkarılır); 3 madde agent judgement
gerektirir (base rate calibration, bias check, market context).

Kullanım:
    from vi.decision import run_decision_checklist

    result = run_decision_checklist(
        conn, thesis,
        portfolio_state=state,
        proposed_dollar_amount=3500,
        proposed_sector="Information Technology",
        agent_checks={
            8: (True, "Base rates için Damodaran sector growth median'ı kullanıldı..."),
            9: (True, "Anchoring ve commitment bias taranıdı, flag yok"),
            10: (True, "Sarkaç greed tarafında, Lollapalooza 2 signal — cash bar yüksek"),
        },
    )
    # result.items, result.all_checks_passed, result.agent_input_needed
"""
from vi.decision.checklist import (
    AGENT_INPUT_ITEMS, CHECKLIST_ITEM_TITLES,
    ChecklistItem, DecisionChecklistResult, run_decision_checklist,
)

__all__ = [
    "AGENT_INPUT_ITEMS",
    "CHECKLIST_ITEM_TITLES",
    "ChecklistItem",
    "DecisionChecklistResult",
    "run_decision_checklist",
]
