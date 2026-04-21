"""End-to-end agent lifecycle integration test.

Bir pozisyonun tam yaşam döngüsünü (thesis → Kelly → checklist → open
→ broker order → close) tek test içinde doğrular. Her bir Layer 3/4 modülü
ayrı testlerde kapsanıyor; bu test modüller arası bağlantının kopmadığını
garanti eder (thesis status propagation, decision_logs düşüşü, portfolio
realized PnL, vb.).

IBKR için lightweight fake client (ib_insync gerektirmez, dry_run=True davranışı).
"""
from __future__ import annotations

import sqlite3

import pytest

from vi.audit import get_decision_logs, log_decision
from vi.broker import OrderResult, place_market_order_audited
from vi.catalyst import Catalyst, save_catalyst
from vi.db import SCHEMA_SQL
from vi.decision import run_decision_checklist
from vi.kelly import suggest_size_from_thesis
from vi.portfolio import (
    check_proposed_position, close_position, get_portfolio_state,
    open_position,
)
from vi.thesis import PremortemScenario, Thesis, get_thesis, save_thesis


# ---- Fake IBKR client (dry_run path only) --------------------------------

class _FakeIBKRConfig:
    port = 7497

    def is_paper(self) -> bool:
        return True


class _FakeIBKRClient:
    """place_market_order_audited'in ihtiyaç duyduğu minimal sözleşme.

    dry_run=True modunda gerçek client da sadece OrderResult döner; ib_insync
    importu gerekmez. Lifecycle test için yeterli.
    """

    def __init__(self) -> None:
        self.config = _FakeIBKRConfig()
        self.calls: list[tuple] = []

    def place_market_order(
        self,
        ticker: str,
        shares: float,
        action: str,
        *,
        dry_run: bool = True,
        exchange: str = "SMART",
        currency: str = "USD",
    ) -> OrderResult:
        self.calls.append((ticker, shares, action, dry_run))
        if action not in ("BUY", "SELL"):
            raise ValueError(f"action must be BUY or SELL, got {action!r}")
        if shares <= 0:
            raise ValueError(f"shares > 0 olmalı")
        return OrderResult(
            dry_run=True, ticker=ticker.upper(), action=action,
            shares=shares, order_id=None, status="dry_run",
        )


# ---- Fixtures ------------------------------------------------------------

def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _seed_company(conn: sqlite3.Connection, ticker: str, sector: str = "Consumer Staples") -> None:
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, '1', ?, 'Sub', NULL, 'US', '2020-01-01', 'active')""",
        (ticker, f"{ticker}.Co", sector),
    )


def _strong_thesis(catalyst_id: int) -> Thesis:
    """Spec-kompatible, tüm gates geçecek thesis."""
    return Thesis(
        ticker="XYZ",
        created_date="2026-04-17",
        market_view="Piyasa şirketin tüketici segmentinde yavaşlama bekliyor, çok pesimist.",
        own_view="Operasyonel dönüşüm tamamlandı, margin expansion göstergeleri var.",
        divergence_reason="Piyasa kısa vadeli FX headwind'ini trend sanıyor; aslında tek seferlik.",
        invalidation_criteria=[
            "EBITDA margin 2026 Q3'te %28 altında kalırsa",
            "Core brand revenue growth <%3 2 consecutive quarters",
        ],
        premortem_scenarios=[
            PremortemScenario(
                description="Tüketici harcaması daralır, operasyonel leverage ters döner",
                probability=0.25, expected_loss_pct=0.42,
            ),
            PremortemScenario(
                description="Buyback temposu yavaşlar, çoğu sermaye M&A'ya akar",
                probability=0.15, expected_loss_pct=0.35,
            ),
            PremortemScenario(
                description="Regülasyon + currency çift darbe",
                probability=0.10, expected_loss_pct=0.48,
            ),
        ],
        conviction_score=4,
        risk_score=2,
        catalyst_ids=[catalyst_id],
        moat_tier="wide",
        management_tier="good",
        dcf_per_share=140.0,
        relative_per_share=130.0,
        pessimistic_floor=95.0,
        spot_at_creation=88.0,
        status="complete",
    )


def _seed_catalyst(conn: sqlite3.Connection) -> int:
    c = Catalyst(
        ticker="XYZ",
        catalyst_type="earnings_normalization",
        description="FY2026 Q2'de margin normalize olacak, analyst estimate beat beklentisi.",
        expected_timeline_months=18,
        value_realization_mechanism="Margin expansion + buyback compound → EPS growth %15+",
        probability=0.65,
        invalidation_conditions="Q2 raporunda guidance düşürülürse",
        status="active",
        created_date="2026-04-17",
    )
    return save_catalyst(conn, c)


# ---- Lifecycle --------------------------------------------------------

def test_full_lifecycle_analyze_to_close():
    """Agent açma-kapama döngüsü: thesis → Kelly → checklist → open → order → close."""
    conn = _temp_db()
    _seed_company(conn, "XYZ", sector="Consumer Staples")

    # 1) Catalyst ekle (pozisyon açılabilmesi için spec gereği şart)
    cid = _seed_catalyst(conn)
    assert cid > 0

    # 2) Thesis kaydet (status=complete, tüm Layer 2 snapshot'ları dolu)
    thesis = _strong_thesis(catalyst_id=cid)
    tid = save_thesis(conn, thesis)
    assert tid > 0

    # 3) Kelly size öner — actionable olmalı
    thesis_saved = get_thesis(conn, tid)
    assert thesis_saved is not None
    k = suggest_size_from_thesis(thesis_saved, portfolio_value=50_000)
    assert k.is_actionable, f"Kelly not actionable: {k.rationale}"
    proposed_dollar = k.dollar_amount
    assert 0 < proposed_dollar <= 50_000 * 0.15

    # 4) Portfolio state + proposed position constraint check
    state = get_portfolio_state(conn)
    prop_check = check_proposed_position(
        state, ticker="XYZ", dollar_amount=proposed_dollar, sector="Consumer Staples",
    )
    assert prop_check.passes, f"Proposed blocked: {[b.code for b in prop_check.blocks]}"

    # 5) Checklist çalıştır — agent items 8/9/10 açıkça passed
    result = run_decision_checklist(
        conn, thesis_saved,
        portfolio_state=state,
        proposed_dollar_amount=proposed_dollar,
        proposed_sector="Consumer Staples",
        agent_checks={
            8: (True, "Base rate: consumer staples median revenue growth %4 (Damodaran), thesis %5 → 70th percentile."),
            9: (True, "Commitment/anchoring/overconfidence/social proof taranıdı, flag yok."),
            10: (True, "Sarkaç nötr-korku (VIX 22), Lollapalooza sinyali yok."),
        },
    )
    assert result.all_checks_passed, (
        f"Checklist başarısız. Blocks={[b.item_number for b in result.blocks]}, "
        f"agent_input_needed={result.agent_input_needed}"
    )

    # 6) Pozisyon aç → thesis 'acted_on'
    shares = int(proposed_dollar / 88.0)
    pid = open_position(
        conn, ticker="XYZ", thesis_id=tid,
        entry_date="2026-04-18", entry_price=88.0, shares=shares,
    )
    assert pid > 0
    t_after_open = get_thesis(conn, tid)
    assert t_after_open.status == "acted_on"

    # 7) Broker order (fake client, dry_run) + audit kaydı
    fake_client = _FakeIBKRClient()
    order_res = place_market_order_audited(
        conn, fake_client,
        ticker="XYZ", shares=shares, action="BUY",
        rationale="Thesis complete, Kelly actionable, checklist passed.",
        thesis_id=tid, dry_run=True,
    )
    assert order_res.dry_run is True
    assert order_res.status == "dry_run"
    assert fake_client.calls == [("XYZ", shares, "BUY", True)]

    # 8) Decision log'a 'opened' düştü mü
    opened_logs = get_decision_logs(conn, ticker="XYZ", decision="opened")
    assert len(opened_logs) == 1
    assert opened_logs[0].thesis_id == tid

    # 9) Pozisyon kapat (fair_value_reached @ DCF %90 = 126)
    close_position(
        conn, pid,
        exit_date="2027-04-18", exit_price=126.0,
        close_reason="fair_value_reached",
    )
    t_closed = get_thesis(conn, tid)
    assert t_closed.status == "closed"
    assert t_closed.closed_reason == "fair_value_reached"

    # 10) Realized PnL doğru — (126 - 88) × shares
    pos_row = conn.execute(
        "SELECT realized_pnl, exit_price, status FROM positions WHERE position_id = ?",
        (pid,),
    ).fetchone()
    assert pos_row["status"] == "closed"
    assert pos_row["exit_price"] == 126.0
    assert pos_row["realized_pnl"] == pytest.approx((126.0 - 88.0) * shares)

    # 11) SELL order'ı da audit'e düşür → decision_logs 'closed' kaydı
    sell_res = place_market_order_audited(
        conn, fake_client,
        ticker="XYZ", shares=shares, action="SELL",
        rationale="Fair value reached, trim to zero.",
        thesis_id=tid, dry_run=True,
    )
    assert sell_res.status == "dry_run"
    closed_logs = get_decision_logs(conn, ticker="XYZ", decision="closed")
    assert len(closed_logs) == 1
    assert closed_logs[0].thesis_id == tid


def test_lifecycle_refuses_open_without_catalyst():
    """Narrow moat + catalyst yoksa checklist #5 block (Klarman kuralı).
    Ders 6 sonrası: wide moat ise 'time is catalyst' implicit geçer; narrow/none ise şart.
    """
    conn = _temp_db()
    _seed_company(conn, "NOCAT", sector="Consumer Staples")

    thesis = _strong_thesis(catalyst_id=999)   # var olmayan catalyst
    thesis.ticker = "NOCAT"
    thesis.catalyst_ids = []                    # hiç catalyst yok
    thesis.moat_tier = "narrow"                 # Klarman kuralı: explicit şart
    tid = save_thesis(conn, thesis)

    state = get_portfolio_state(conn)
    saved = get_thesis(conn, tid)
    result = run_decision_checklist(
        conn, saved,
        portfolio_state=state,
        proposed_dollar_amount=3_500,
        proposed_sector="Consumer Staples",
        agent_checks={
            8: (True, "base rate ok"),
            9: (True, "bias clean"),
            10: (True, "market context ok"),
        },
    )
    assert result.all_checks_passed is False
    block_items = {b.item_number for b in result.blocks}
    assert 5 in block_items   # catalyst item


def test_lifecycle_low_conviction_not_actionable():
    """Conviction ≤ 2 → Kelly not actionable (spec)."""
    conn = _temp_db()
    cid = _seed_catalyst(conn)
    thesis = _strong_thesis(catalyst_id=cid)
    thesis.conviction_score = 2
    thesis.status = "draft"   # draft'tan construct
    # Complete yapmak için save → complete değiş
    thesis.status = "complete"
    tid = save_thesis(conn, thesis)
    saved = get_thesis(conn, tid)

    k = suggest_size_from_thesis(saved, portfolio_value=50_000)
    assert k.is_actionable is False
    assert "conviction" in k.rationale.lower()


def test_lifecycle_decision_log_audit_trail():
    """Manual log_decision + place_market_order_audited birlikte audit trail."""
    conn = _temp_db()

    log_decision(
        conn, ticker="ABC", decision="passed",
        layer_reached="stage_a",
        rationale="Piotroski 3, elendi.",
    )

    fake = _FakeIBKRClient()
    place_market_order_audited(
        conn, fake, ticker="DEF", shares=10, action="BUY",
        rationale="demo", dry_run=True,
    )

    all_logs = get_decision_logs(conn)
    decisions = {L.decision for L in all_logs}
    tickers = {L.ticker for L in all_logs}
    assert "passed" in decisions
    assert "opened" in decisions
    assert tickers == {"ABC", "DEF"}
