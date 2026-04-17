"""Weekly monitoring scanner — spec Layer 4a.

Her açık pozisyon için taranan kontroller:

  1. invalidation_review_needed (info)
     Thesis'teki invalidation criteria agent tarafından string olarak yazılmış;
     Python otomatik değerlendiremez. Runner hatırlatma olarak listeler — agent
     her hafta taramalı.

  2. red_flag_cluster (warn/critical)
     `vi.management.count_red_flags()` severity 'concerning' (3-4) → warn,
     'toxic' (5+) → critical.

  3. discontinuity_alert (critical)
     Son 90 gün içinde 4.02 (restatement) + 5.02 (exec dep) veya
     4.01 (auditor change) + 5.02 (exec dep) kombinasyonu.

  4. fair_value_reached (warn)
     Thesis'te dcf_per_share snapshot varsa ve spot >= 0.9 × DCF → trim sinyali.
     Spec Layer 4d sell trigger #2.

  5. margin_of_safety_recovered (info)
     Thesis 'passed' ama spot fair value aralığına indi — re-analiz adayı.
     (Bu AAPL'ın passed thesis'i için invalidation criterion #1'i otomatik tetikler.)

Runner'ın sorumluluğu raporlamak; action (close/add) agent'a kalır.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from vi.api.events import get_sec_events
from vi.api.prices import get_latest_price
from vi.management.evidence import count_red_flags
from vi.portfolio.persistence import get_open_positions
from vi.thesis.persistence import get_thesis


# Spec Layer 4d #2: Fiyat fair value'nin %90'ına ulaşırsa trim/exit sinyali
FAIR_VALUE_TRIM_THRESHOLD: float = 0.90

# Discontinuity combo tespiti için pencere
_DISCONTINUITY_WINDOW_DAYS: int = 90

FLAG_TYPES: tuple[str, ...] = (
    "invalidation_review_needed",
    "red_flag_cluster",
    "discontinuity_alert",
    "fair_value_reached",
    "margin_of_safety_recovered",
)


@dataclass(frozen=True)
class MonitoringFlag:
    position_id: Optional[int]
    ticker: str
    flag_type: str
    severity: str            # 'critical' | 'warn' | 'info'
    message: str
    details: dict = field(default_factory=dict)


@dataclass
class MonitoringReport:
    as_of_date: str
    positions_scanned: int
    flags: list[MonitoringFlag] = field(default_factory=list)

    @property
    def critical(self) -> list[MonitoringFlag]:
        return [f for f in self.flags if f.severity == "critical"]

    @property
    def warnings(self) -> list[MonitoringFlag]:
        return [f for f in self.flags if f.severity == "warn"]

    @property
    def infos(self) -> list[MonitoringFlag]:
        return [f for f in self.flags if f.severity == "info"]

    @property
    def has_any_action(self) -> bool:
        return any(f.severity in ("critical", "warn") for f in self.flags)

    def flags_for(self, ticker: str) -> list[MonitoringFlag]:
        t = ticker.upper()
        return [f for f in self.flags if f.ticker == t]


# --- Individual checkers --------------------------------------------------

def _check_invalidation_reminder(
    position_id: int, ticker: str, thesis,
) -> Optional[MonitoringFlag]:
    if thesis is None or not thesis.invalidation_criteria:
        return None
    return MonitoringFlag(
        position_id=position_id, ticker=ticker,
        flag_type="invalidation_review_needed",
        severity="info",
        message=(
            f"{len(thesis.invalidation_criteria)} invalidation criterion agent "
            f"yorumu bekliyor"
        ),
        details={"criteria": list(thesis.invalidation_criteria)},
    )


def _check_red_flag_cluster(
    conn: sqlite3.Connection, position_id: int, ticker: str,
    *, now: Optional[datetime] = None,
) -> Optional[MonitoringFlag]:
    r = count_red_flags(conn, ticker, now=now)
    if r["severity"] == "toxic":
        return MonitoringFlag(
            position_id=position_id, ticker=ticker,
            flag_type="red_flag_cluster",
            severity="critical",
            message=f"Red flag count {r['count']} (toxic) — spec: universe'ten çıkar",
            details={"flags": r["flags"], "count": r["count"]},
        )
    if r["severity"] == "concerning":
        return MonitoringFlag(
            position_id=position_id, ticker=ticker,
            flag_type="red_flag_cluster",
            severity="warn",
            message=f"Red flag count {r['count']} (concerning) — pozisyon açılmaz seviye",
            details={"flags": r["flags"], "count": r["count"]},
        )
    return None


def _check_discontinuity(
    conn: sqlite3.Connection, position_id: int, ticker: str,
    *, now: Optional[datetime] = None,
    window_days: int = _DISCONTINUITY_WINDOW_DAYS,
) -> Optional[MonitoringFlag]:
    """Spec Layer 4d #6: CEO+CFO ayrılma + accounting restatement kombinasyonu."""
    today = (now or datetime.now(timezone.utc)).date()
    since = (today - timedelta(days=window_days)).isoformat()
    events = get_sec_events(conn, ticker, since_date=since)

    has_restatement = any("4.02" in e.items for e in events)
    has_auditor = any("4.01" in e.items for e in events)
    has_exec_departure = any("5.02" in e.items for e in events)

    combos = []
    if has_restatement and has_exec_departure:
        combos.append("restatement+exec_departure")
    if has_auditor and has_exec_departure:
        combos.append("auditor_change+exec_departure")

    if combos:
        return MonitoringFlag(
            position_id=position_id, ticker=ticker,
            flag_type="discontinuity_alert",
            severity="critical",
            message=f"Discontinuity combo son {window_days} gün: {', '.join(combos)}",
            details={
                "window_days": window_days,
                "combos": combos,
                "events": [
                    {"date": e.filing_date, "form": e.form, "items": e.items}
                    for e in events
                ],
            },
        )
    return None


def _check_fair_value(
    conn: sqlite3.Connection, position_id: int, ticker: str, thesis,
) -> Optional[MonitoringFlag]:
    """Spec Layer 4d #2: spot >= %90 DCF → trim sinyali."""
    if thesis is None or thesis.dcf_per_share is None:
        return None

    latest = get_latest_price(conn, ticker)
    if latest is None:
        return None
    spot = latest[1]
    threshold = FAIR_VALUE_TRIM_THRESHOLD * thesis.dcf_per_share
    if spot >= threshold:
        return MonitoringFlag(
            position_id=position_id, ticker=ticker,
            flag_type="fair_value_reached",
            severity="warn",
            message=(
                f"Spot {spot:.2f} >= %{FAIR_VALUE_TRIM_THRESHOLD*100:.0f} × DCF "
                f"({thesis.dcf_per_share:.2f} → {threshold:.2f}) — trim/exit sinyali"
            ),
            details={
                "spot": spot,
                "dcf_per_share": thesis.dcf_per_share,
                "threshold": threshold,
                "fraction_of_dcf": spot / thesis.dcf_per_share,
            },
        )
    return None


# --- Runner ---------------------------------------------------------------

def run_weekly_monitoring(
    conn: sqlite3.Connection,
    *,
    now: Optional[datetime] = None,
    include_info: bool = True,
) -> MonitoringReport:
    """Tüm açık pozisyonları tarar. include_info=False → sadece warn+critical."""
    as_of = (now or datetime.now(timezone.utc)).date().isoformat()
    flags: list[MonitoringFlag] = []

    open_pos = get_open_positions(conn)
    for p in open_pos:
        thesis = get_thesis(conn, p.thesis_id) if p.thesis_id is not None else None

        checks = [
            _check_red_flag_cluster(conn, p.position_id, p.ticker, now=now),
            _check_discontinuity(conn, p.position_id, p.ticker, now=now),
            _check_fair_value(conn, p.position_id, p.ticker, thesis),
        ]
        if include_info:
            checks.append(
                _check_invalidation_reminder(p.position_id, p.ticker, thesis)
            )

        for f in checks:
            if f is not None:
                flags.append(f)

    return MonitoringReport(
        as_of_date=as_of,
        positions_scanned=len(open_pos),
        flags=flags,
    )
