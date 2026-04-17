"""Thesis schema — Layer 3a (spec Philosophy Part III).

Bir thesis'i oluşturan 3 zorunlu yapı:
  1. 3-bileşen düşünme: piyasa ne düşünüyor, ben ne düşünüyorum, fark nedeni
  2. Pre-mortem: 2 yılda -%40+ kayıpla kapanan 3+ senaryo, her birinin olasılığı
  3. Invalidation criteria: thesis'i geçersiz kılacak spesifik şartlar

Bu modül yalnızca şema + persistence; skorları ve decision'ı Kelly/Constraints/
Checklist modülleri üretir.

Agent flow:
    from vi.thesis import Thesis, PremortemScenario, save_thesis

    t = Thesis(
        ticker="XYZ", created_date="2026-04-17",
        market_view="piyasa X bekliyor...",
        own_view="ben Y düşünüyorum çünkü...",
        divergence_reason="piyasa Z'yi fiyatlıyor, ben Z olmayacağını düşünüyorum",
        premortem_scenarios=[
            PremortemScenario("thesis yanlışsa ...", probability=0.3, expected_loss_pct=0.45),
            ...
        ],
        invalidation_criteria=["condition A", "condition B"],
        conviction_score=4, risk_score=3,
        status="complete",
    )
    tid = save_thesis(conn, t)
"""
from vi.thesis.persistence import (
    get_active_theses, get_theses_for_ticker, get_thesis,
    save_thesis, update_thesis_status,
)
from vi.thesis.schema import (
    STATUSES, PremortemScenario, Thesis,
)

__all__ = [
    "PremortemScenario",
    "STATUSES",
    "Thesis",
    "get_active_theses",
    "get_theses_for_ticker",
    "get_thesis",
    "save_thesis",
    "update_thesis_status",
]
