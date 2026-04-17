"""Audit — decision logs + monitoring event persistence.

Philosophy doc Part VI "düzenli kayıt":
  - Her karar için: hangi Layer'da, hangi filtrelerden geçti
  - Her pas geçme için: neden pas geçildi, hangi filtre tetiklendi
  - Periyodik (aylık): mevcut pozisyonların review özeti

Kullanım:
    from vi.audit import log_decision, persist_weekly_report, persist_monthly_report

    log_decision(
        conn, ticker="AAPL", decision="passed",
        layer_reached="layer3", rationale="No MoS, no catalyst",
        thesis_id=1, summary={"blocks": ["catalyst_missing"]},
    )
"""
from vi.audit.decision_log import (
    DECISIONS, LAYERS,
    DecisionLog, get_decision_logs, log_decision,
)
from vi.audit.monitoring_log import (
    MonitoringEvent,
    get_monitoring_events, persist_annual_report,
    persist_monthly_report, persist_weekly_report,
)

__all__ = [
    "DECISIONS",
    "DecisionLog",
    "LAYERS",
    "MonitoringEvent",
    "get_decision_logs",
    "get_monitoring_events",
    "log_decision",
    "persist_annual_report",
    "persist_monthly_report",
    "persist_weekly_report",
]
