"""Annual review runner — spec Layer 4c.

Her açık pozisyon için "bugün yeni açsaydım açar mıydım?" sorgusunu hazırlar.

Runner otomatik bilgi toplar:
  - Thesis yaşı (staleness threshold default 365 gün)
  - Spot vs thesis.dcf_per_share snapshot (tekrar değerlendirme fiyat değişti mi)
  - Monitoring weekly flags özeti
  - Conviction/risk mevcut durumu

Agent her pozisyon için `yes/no + rationale` karar verir; 'no' → exit adayı.

Bu modül yalnızca rapor üretir — karar ve persist agent'a kalır (thesis.status
update + close_position).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Optional

from vi.api.prices import get_latest_price
from vi.monitoring.weekly import run_weekly_monitoring
from vi.portfolio.persistence import get_open_positions
from vi.thesis.persistence import get_thesis


STALENESS_THRESHOLD_DAYS: int = 365


@dataclass(frozen=True)
class AnnualReviewItem:
    position_id: Optional[int]
    ticker: str
    thesis_id: Optional[int]
    thesis_created: Optional[str]
    thesis_age_days: Optional[int]
    is_stale: bool                          # > STALENESS_THRESHOLD_DAYS
    conviction_score: Optional[int]
    risk_score: Optional[int]
    spot: Optional[float]
    thesis_dcf_per_share: Optional[float]
    spot_vs_dcf_ratio: Optional[float]      # spot / DCF (1.0 = fair, >1 overvalued)
    monitoring_flag_summary: dict           # {'critical': N, 'warning': M, 'info': K}
    agent_prompts: list[str] = field(default_factory=list)


@dataclass
class AnnualReviewReport:
    as_of_date: str
    positions_reviewed: int
    items: list[AnnualReviewItem] = field(default_factory=list)

    @property
    def stale_items(self) -> list[AnnualReviewItem]:
        return [i for i in self.items if i.is_stale]


def _days_between(today: date, iso_date: Optional[str]) -> Optional[int]:
    if not iso_date:
        return None
    try:
        d = date.fromisoformat(iso_date)
    except ValueError:
        return None
    return (today - d).days


def _build_prompts(
    thesis_dcf: Optional[float],
    spot: Optional[float],
    ratio: Optional[float],
    is_stale: bool,
    conviction: Optional[int],
    flag_summary: dict,
) -> list[str]:
    prompts = [
        "Bugün yeni açsaydım bu pozisyonu açar mıydım? (evet/hayır + gerekçe)",
        "Thesis'teki 3-bileşen (piyasa/ben/fark) hâlâ geçerli mi?",
        "Invalidation criteria güncel durumu — herhangi biri tetiklendi mi?",
    ]
    if is_stale:
        prompts.append(
            "Thesis 1 yıldan eski — Layer 2 (valuation/moat/mgmt) sıfırdan yenilensin mi?"
        )
    if ratio is not None and ratio > 0.9:
        prompts.append(
            f"Spot DCF'nin %{ratio*100:.0f}'ı; fair value'ya çok yaklaşıldı — "
            f"tam exit mi, partial trim mi?"
        )
    if conviction is not None and conviction <= 2:
        prompts.append(
            f"Thesis conviction {conviction} (spec ≤2 pozisyon açılmaz) — "
            f"neden hâlâ açık?"
        )
    if flag_summary.get("critical", 0) > 0:
        prompts.append(
            "Monitoring weekly 'critical' flag var — yıllık review'da spesifik ele al."
        )
    return prompts


def run_annual_review(
    conn: sqlite3.Connection,
    *,
    now: Optional[datetime] = None,
    current_prices: Optional[dict[str, float]] = None,
    staleness_threshold_days: int = STALENESS_THRESHOLD_DAYS,
) -> AnnualReviewReport:
    today = (now or datetime.now(timezone.utc)).date()
    items: list[AnnualReviewItem] = []

    # Weekly flag'leri pozisyon bazında lookupla
    weekly = run_weekly_monitoring(conn, now=now, include_info=False)
    flags_by_ticker: dict[str, dict] = {}
    for f in weekly.flags:
        bucket = flags_by_ticker.setdefault(
            f.ticker, {"critical": 0, "warning": 0, "info": 0}
        )
        key = {"critical": "critical", "warn": "warning", "info": "info"}.get(f.severity, "info")
        bucket[key] += 1

    for p in get_open_positions(conn):
        thesis = get_thesis(conn, p.thesis_id) if p.thesis_id is not None else None
        thesis_created = thesis.created_date if thesis else None
        age = _days_between(today, thesis_created)
        is_stale = age is not None and age > staleness_threshold_days

        # Spot fiyat
        spot: Optional[float] = None
        if current_prices and p.ticker in current_prices:
            spot = current_prices[p.ticker]
        else:
            latest = get_latest_price(conn, p.ticker)
            if latest is not None:
                spot = latest[1]

        dcf = thesis.dcf_per_share if thesis else None
        ratio = (spot / dcf) if (spot is not None and dcf is not None and dcf > 0) else None

        flag_summary = flags_by_ticker.get(p.ticker, {"critical": 0, "warning": 0, "info": 0})

        prompts = _build_prompts(
            dcf, spot, ratio, is_stale,
            thesis.conviction_score if thesis else None,
            flag_summary,
        )

        items.append(AnnualReviewItem(
            position_id=p.position_id, ticker=p.ticker,
            thesis_id=p.thesis_id, thesis_created=thesis_created,
            thesis_age_days=age, is_stale=is_stale,
            conviction_score=thesis.conviction_score if thesis else None,
            risk_score=thesis.risk_score if thesis else None,
            spot=spot, thesis_dcf_per_share=dcf,
            spot_vs_dcf_ratio=ratio,
            monitoring_flag_summary=flag_summary,
            agent_prompts=prompts,
        ))

    return AnnualReviewReport(
        as_of_date=today.isoformat(),
        positions_reviewed=len(items),
        items=items,
    )
