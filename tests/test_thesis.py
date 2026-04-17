"""Thesis schema + persistence testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.thesis import (
    STATUSES, PremortemScenario, Thesis,
    get_active_theses, get_theses_for_ticker, get_thesis,
    save_thesis, update_thesis_status,
)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _premortem(n: int = 3) -> list[PremortemScenario]:
    return [
        PremortemScenario(f"Scenario {i}", probability=0.2, expected_loss_pct=0.45)
        for i in range(n)
    ]


def _make(**overrides) -> Thesis:
    defaults = dict(
        ticker="XYZ",
        created_date="2026-04-17",
        market_view="Market is pricing fast growth",
        own_view="Growth is already in numbers",
        divergence_reason="Market ignores margin compression risk",
        invalidation_criteria=["Margin stays above 20% for 4 quarters"],
        conviction_score=3,
        risk_score=3,
        premortem_scenarios=_premortem(),
        status="complete",
    )
    defaults.update(overrides)
    return Thesis(**defaults)


# ---- PremortemScenario validation ----

def test_premortem_empty_description_raises():
    with pytest.raises(ValueError):
        PremortemScenario("", probability=0.3, expected_loss_pct=0.5)


def test_premortem_invalid_probability_raises():
    with pytest.raises(ValueError):
        PremortemScenario("x", probability=1.5, expected_loss_pct=0.5)


def test_premortem_invalid_loss_pct_raises():
    with pytest.raises(ValueError):
        PremortemScenario("x", probability=0.3, expected_loss_pct=1.5)


def test_premortem_roundtrip():
    s = PremortemScenario("test scenario", probability=0.3, expected_loss_pct=0.45)
    d = s.to_dict()
    s2 = PremortemScenario.from_dict(d)
    assert s2.description == s.description
    assert s2.probability == s.probability


# ---- Thesis validation ----

def test_thesis_valid_complete():
    t = _make()
    assert t.ticker == "XYZ"
    assert t.status == "complete"
    assert len(t.premortem_scenarios) == 3


def test_ticker_uppercased():
    t = _make(ticker="aapl")
    assert t.ticker == "AAPL"


def test_empty_three_part_raises():
    for field in ("market_view", "own_view", "divergence_reason"):
        with pytest.raises(ValueError, match=field):
            _make(**{field: "  "})


def test_empty_invalidation_raises():
    with pytest.raises(ValueError):
        _make(invalidation_criteria=[])


def test_invalidation_with_empty_string_raises():
    with pytest.raises(ValueError):
        _make(invalidation_criteria=["valid", ""])


def test_invalid_conviction_raises():
    with pytest.raises(ValueError):
        _make(conviction_score=0)
    with pytest.raises(ValueError):
        _make(conviction_score=6)


def test_invalid_risk_raises():
    with pytest.raises(ValueError):
        _make(risk_score=10)


def test_invalid_status_raises():
    with pytest.raises(ValueError):
        _make(status="unknown")


def test_complete_without_3_premortem_raises():
    with pytest.raises(ValueError, match="pre-mortem"):
        _make(premortem_scenarios=_premortem(2))


def test_acted_on_without_3_premortem_raises():
    with pytest.raises(ValueError, match="pre-mortem"):
        _make(status="acted_on", premortem_scenarios=_premortem(2))


def test_draft_allows_fewer_premortem():
    # draft status tolerates incomplete premortem
    t = _make(status="draft", premortem_scenarios=[])
    assert t.status == "draft"


def test_passed_status_requires_notes_or_reason():
    with pytest.raises(ValueError):
        _make(status="passed", premortem_scenarios=[], notes="", closed_reason=None)
    # With notes it works
    t = _make(status="passed", premortem_scenarios=[], notes="Pass: no MoS")
    assert t.status == "passed"


def test_closed_requires_closed_date():
    with pytest.raises(ValueError):
        _make(status="closed")


def test_closed_with_date():
    t = _make(status="closed", closed_date="2026-09-01",
              closed_reason="Invalidated by Q2 miss")
    assert t.closed_date == "2026-09-01"


# ---- Computed helpers ----

def test_premortem_total_probability():
    t = _make(premortem_scenarios=[
        PremortemScenario("a", probability=0.2, expected_loss_pct=0.4),
        PremortemScenario("b", probability=0.3, expected_loss_pct=0.5),
        PremortemScenario("c", probability=0.1, expected_loss_pct=0.6),
    ])
    assert t.premortem_total_probability == pytest.approx(0.6)


def test_meets_actionability_threshold_pass():
    t = _make(conviction_score=4, status="complete")
    assert t.meets_actionability_threshold is True


def test_meets_actionability_threshold_low_conviction():
    # draft for building, then re-create as complete
    t = _make(conviction_score=2)   # complete status
    assert t.meets_actionability_threshold is False


def test_meets_actionability_threshold_wrong_status():
    t = _make(conviction_score=5, status="passed",
              premortem_scenarios=[], notes="too expensive")
    assert t.meets_actionability_threshold is False


# ---- Persistence ----

def test_save_assigns_id():
    conn = _temp_db()
    t = _make()
    assert t.thesis_id is None
    tid = save_thesis(conn, t)
    assert isinstance(tid, int)
    assert t.thesis_id == tid


def test_save_load_roundtrip():
    conn = _temp_db()
    t = _make(
        ticker="AAPL", conviction_score=4, risk_score=2,
        moat_tier="wide", management_tier="good",
        dcf_per_share=169.0, relative_per_share=156.0,
        pessimistic_floor=3.2, spot_at_creation=263.4,
        catalyst_ids=[1, 2],
        notes="Classical overvalued Mag 7",
    )
    tid = save_thesis(conn, t)
    loaded = get_thesis(conn, tid)
    assert loaded is not None
    assert loaded.ticker == "AAPL"
    assert loaded.conviction_score == 4
    assert loaded.moat_tier == "wide"
    assert loaded.dcf_per_share == 169.0
    assert loaded.catalyst_ids == [1, 2]
    assert len(loaded.premortem_scenarios) == 3
    assert loaded.invalidation_criteria == ["Margin stays above 20% for 4 quarters"]


def test_multiple_theses_per_ticker():
    conn = _temp_db()
    save_thesis(conn, _make(ticker="T", created_date="2026-01-15"))
    save_thesis(conn, _make(ticker="T", created_date="2026-04-17",
                             market_view="revised view"))
    lst = get_theses_for_ticker(conn, "T")
    assert len(lst) == 2
    # DESC order → newest first
    assert lst[0].created_date == "2026-04-17"


def test_filter_by_status():
    conn = _temp_db()
    save_thesis(conn, _make(ticker="F", status="complete"))
    save_thesis(conn, _make(ticker="F", status="passed",
                             premortem_scenarios=[], notes="pass"))
    completes = get_theses_for_ticker(conn, "F", status="complete")
    assert len(completes) == 1


def test_get_active_theses():
    conn = _temp_db()
    save_thesis(conn, _make(ticker="A", status="complete"))
    save_thesis(conn, _make(ticker="B", status="acted_on"))
    save_thesis(conn, _make(ticker="C", status="passed",
                             premortem_scenarios=[], notes="pass"))
    save_thesis(conn, _make(ticker="D", status="closed",
                             closed_date="2026-01-01",
                             closed_reason="Invalidated"))
    active = get_active_theses(conn)
    tickers = {t.ticker for t in active}
    assert tickers == {"A", "B"}


def test_update_status_to_closed():
    conn = _temp_db()
    tid = save_thesis(conn, _make(ticker="U"))
    update_thesis_status(
        conn, tid, "closed",
        closed_date="2026-12-15",
        closed_reason="Exit at fair value",
    )
    loaded = get_thesis(conn, tid)
    assert loaded.status == "closed"
    assert loaded.closed_date == "2026-12-15"


def test_update_status_closed_without_date_raises():
    conn = _temp_db()
    tid = save_thesis(conn, _make(ticker="V"))
    with pytest.raises(ValueError):
        update_thesis_status(conn, tid, "closed")


def test_save_existing_updates_not_duplicates():
    conn = _temp_db()
    t = _make(ticker="W")
    tid = save_thesis(conn, t)
    t.conviction_score = 5
    save_thesis(conn, t)
    loaded = get_thesis(conn, tid)
    assert loaded.conviction_score == 5
    rows = conn.execute(
        "SELECT COUNT(*) c FROM theses WHERE ticker='W'"
    ).fetchone()
    assert rows["c"] == 1
