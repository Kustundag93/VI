"""Catalyst schema + persistence testleri."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import sqlite3

import pytest

from vi.catalyst import (
    CATALYST_TYPES, STATUSES, Catalyst,
    get_active_catalysts, get_catalyst, get_catalysts_for_ticker,
    save_catalyst, update_catalyst_status,
)


def _make(**overrides) -> Catalyst:
    defaults = dict(
        ticker="XYZ",
        catalyst_type="earnings_normalization",
        description="Cyclical recovery from trough",
        expected_timeline_months=18,
        value_realization_mechanism="Revenue normalizes as end markets recover",
        probability=0.55,
        invalidation_conditions="Q2 2026'da revenue hâlâ X altında",
        created_date="2026-04-17",
    )
    defaults.update(overrides)
    return Catalyst(**defaults)


# ---- Schema validation ----

def test_seven_catalyst_types_match_spec():
    assert len(CATALYST_TYPES) == 7
    for expected in ("earnings_normalization", "spinoff_restructuring",
                     "capital_allocation_change", "regulation_change",
                     "management_change", "asset_monetization",
                     "secular_trend_shift"):
        assert expected in CATALYST_TYPES


def test_ticker_uppercased():
    c = _make(ticker="aapl")
    assert c.ticker == "AAPL"


def test_invalid_type_raises():
    with pytest.raises(ValueError):
        _make(catalyst_type="fake_catalyst")


def test_invalid_status_raises():
    with pytest.raises(ValueError):
        _make(status="pending")


def test_timeline_out_of_range_raises():
    with pytest.raises(ValueError):
        _make(expected_timeline_months=0)
    with pytest.raises(ValueError):
        _make(expected_timeline_months=120)


def test_probability_out_of_range_raises():
    with pytest.raises(ValueError):
        _make(probability=-0.1)
    with pytest.raises(ValueError):
        _make(probability=1.1)


def test_empty_description_raises():
    with pytest.raises(ValueError):
        _make(description="")


def test_empty_invalidation_conditions_raises():
    with pytest.raises(ValueError):
        _make(invalidation_conditions="")


def test_resolved_status_requires_resolved_date():
    with pytest.raises(ValueError):
        _make(status="realized")
    with pytest.raises(ValueError):
        _make(status="invalidated")
    # With resolved_date it works
    _make(status="realized", resolved_date="2026-11-01")


def test_extended_status_does_not_require_resolved_date():
    c = _make(status="extended")
    assert c.status == "extended"


# ---- Save / retrieve ----

def test_save_assigns_catalyst_id():
    conn = _temp_db()
    c = _make()
    assert c.catalyst_id is None
    cid = save_catalyst(conn, c)
    assert isinstance(cid, int)
    assert c.catalyst_id == cid


def test_save_roundtrip():
    conn = _temp_db()
    c = _make(ticker="AAPL", probability=0.65, expected_timeline_months=24)
    cid = save_catalyst(conn, c)
    loaded = get_catalyst(conn, cid)
    assert loaded is not None
    assert loaded.ticker == "AAPL"
    assert loaded.probability == pytest.approx(0.65)
    assert loaded.expected_timeline_months == 24
    assert loaded.status == "active"


def test_multiple_catalysts_per_ticker():
    conn = _temp_db()
    c1 = _make(ticker="TWO", catalyst_type="earnings_normalization")
    c2 = _make(ticker="TWO", catalyst_type="capital_allocation_change",
               description="New buyback $10B authorized",
               value_realization_mechanism="share count reduction",
               invalidation_conditions="program paused or reduced")
    save_catalyst(conn, c1)
    save_catalyst(conn, c2)
    all_cat = get_catalysts_for_ticker(conn, "TWO")
    assert len(all_cat) == 2


def test_get_by_status_filter():
    conn = _temp_db()
    save_catalyst(conn, _make(ticker="F", status="active"))
    save_catalyst(conn, _make(ticker="F", status="extended"))
    save_catalyst(conn, _make(ticker="F", status="realized",
                              resolved_date="2026-10-01"))
    active = get_catalysts_for_ticker(conn, "F", status="active")
    assert len(active) == 1


def test_get_by_invalid_status_raises():
    conn = _temp_db()
    with pytest.raises(ValueError):
        get_catalysts_for_ticker(conn, "X", status="bogus")


# ---- Active catalysts ----

def test_get_active_catalysts_all_tickers():
    conn = _temp_db()
    save_catalyst(conn, _make(ticker="A", status="active"))
    save_catalyst(conn, _make(ticker="B", status="extended"))
    save_catalyst(conn, _make(ticker="C", status="realized",
                              resolved_date="2026-01-01"))
    active = get_active_catalysts(conn)
    tickers = {c.ticker for c in active}
    assert tickers == {"A", "B"}   # C realized → not active


def test_get_active_catalysts_single_ticker():
    conn = _temp_db()
    save_catalyst(conn, _make(ticker="T", status="active"))
    save_catalyst(conn, _make(ticker="T", status="realized",
                              resolved_date="2026-01-01"))
    save_catalyst(conn, _make(ticker="OTHER", status="active"))
    only_t = get_active_catalysts(conn, ticker="T")
    assert len(only_t) == 1
    assert only_t[0].ticker == "T"


# ---- Update status ----

def test_update_to_realized():
    conn = _temp_db()
    cid = save_catalyst(conn, _make(ticker="S"))
    update_catalyst_status(
        conn, cid, "realized",
        resolved_date="2026-12-01",
        outcome_notes="Earnings normalized as projected",
    )
    loaded = get_catalyst(conn, cid)
    assert loaded.status == "realized"
    assert loaded.resolved_date == "2026-12-01"
    assert loaded.outcome_notes == "Earnings normalized as projected"


def test_update_to_invalidated():
    conn = _temp_db()
    cid = save_catalyst(conn, _make(ticker="I"))
    update_catalyst_status(
        conn, cid, "invalidated",
        resolved_date="2026-06-15",
        outcome_notes="Regulatory approval denied",
    )
    loaded = get_catalyst(conn, cid)
    assert loaded.status == "invalidated"


def test_update_to_realized_without_resolved_date_raises():
    conn = _temp_db()
    cid = save_catalyst(conn, _make(ticker="X"))
    with pytest.raises(ValueError):
        update_catalyst_status(conn, cid, "realized")


def test_update_to_extended_without_date_ok():
    conn = _temp_db()
    cid = save_catalyst(conn, _make(ticker="E"))
    update_catalyst_status(conn, cid, "extended")
    loaded = get_catalyst(conn, cid)
    assert loaded.status == "extended"


def test_save_existing_catalyst_preserves_id():
    conn = _temp_db()
    c = _make(ticker="U")
    cid = save_catalyst(conn, c)
    # Edit probability and re-save
    c.probability = 0.80
    save_catalyst(conn, c)
    loaded = get_catalyst(conn, cid)
    assert loaded.probability == pytest.approx(0.80)
    # Only one row
    rows = conn.execute(
        "SELECT COUNT(*) c FROM catalysts WHERE ticker = 'U'"
    ).fetchone()
    assert rows["c"] == 1


# ---- Ders 6: hiyerarşik catalyst (Klarman + Buffett sentezi) -------------

from vi.catalyst import has_implicit_compounder_catalyst, has_valid_catalyst


def _seed_signal(conn, ticker: str, signal_code: float, fy: int = 2025):
    """Compounder signal'i company_metrics'e yaz."""
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, 'incremental_roic_signal', ?, '2026-04-17')""",
        (ticker, fy, signal_code),
    )


def test_implicit_catalyst_wide_moat_capital_returning():
    """Wide + capital-returning → AAPL sınıfı, en güçlü implicit catalyst."""
    conn = _temp_db()
    _seed_signal(conn, "AAPL", 2.0)
    conn.commit()
    ok, reason = has_implicit_compounder_catalyst(conn, "AAPL", "wide")
    assert ok is True
    assert "capital-returning" in reason.lower() or "buffett" in reason.lower()


def test_implicit_catalyst_wide_moat_capital_light():
    """Wide + capital-light → See's Candies sınıfı."""
    conn = _temp_db()
    _seed_signal(conn, "V", 1.0)
    conn.commit()
    ok, reason = has_implicit_compounder_catalyst(conn, "V", "wide")
    assert ok is True
    assert "capital-light" in reason.lower()


def test_implicit_catalyst_wide_moat_no_signal_time_is_catalyst():
    """Wide moat tek başına — signal yok ama Buffett'a göre OK."""
    conn = _temp_db()
    conn.commit()
    ok, reason = has_implicit_compounder_catalyst(conn, "KO", "wide")
    assert ok is True
    assert "time" in reason.lower() or "buffett" in reason.lower()


def test_implicit_catalyst_wide_moat_shrinking_rejected():
    """Wide moat ama shrinking_unprofitable → REDDEDİLİR (bozuk compounder)."""
    conn = _temp_db()
    _seed_signal(conn, "BROKEN", -1.0)
    conn.commit()
    ok, reason = has_implicit_compounder_catalyst(conn, "BROKEN", "wide")
    assert ok is False
    assert "shrinking" in reason.lower() or "bozuk" in reason.lower()


def test_implicit_catalyst_medium_moat_requires_capital_returning():
    """Medium moat tek başına YETMEZ — capital-returning signal gerekli."""
    conn = _temp_db()
    _seed_signal(conn, "NORMAL", 0.0)
    conn.commit()
    ok, _ = has_implicit_compounder_catalyst(conn, "NORMAL", "medium")
    assert ok is False   # signal 0 (normal) yetersiz

    # Ama capital-returning olursa OK
    _seed_signal(conn, "STRONG", 2.0)
    conn.commit()
    ok2, reason = has_implicit_compounder_catalyst(conn, "STRONG", "medium")
    assert ok2 is True
    assert "capital-returning" in reason.lower() or "aapl" in reason.lower()


def test_implicit_catalyst_narrow_moat_denied():
    """Narrow moat → implicit YOK, Klarman'ın explicit catalyst'i şart."""
    conn = _temp_db()
    _seed_signal(conn, "OXY", 2.0)  # signal yüksek bile olsa
    conn.commit()
    ok, _ = has_implicit_compounder_catalyst(conn, "OXY", "narrow")
    assert ok is False


def test_implicit_catalyst_none_moat_denied():
    """None moat → her zaman explicit gerekli."""
    conn = _temp_db()
    ok, _ = has_implicit_compounder_catalyst(conn, "X", "none")
    assert ok is False


def test_has_valid_catalyst_explicit_wins():
    """Explicit catalyst varsa her moat tier'da geçer."""
    conn = _temp_db()
    save_catalyst(conn, _make(ticker="OXY"))   # narrow moat bile olsa explicit yeter
    ok, cat_type, _ = has_valid_catalyst(conn, "OXY", "narrow")
    assert ok is True
    assert cat_type == "explicit"


def test_has_valid_catalyst_implicit_fallback():
    """Explicit yok, implicit var (wide moat) → compounder_implicit."""
    conn = _temp_db()
    _seed_signal(conn, "MSFT", 2.0)
    conn.commit()
    ok, cat_type, _ = has_valid_catalyst(conn, "MSFT", "wide")
    assert ok is True
    assert cat_type == "compounder_implicit"


def test_has_valid_catalyst_none():
    """Explicit yok + implicit yok (narrow moat) → catalyst yok."""
    conn = _temp_db()
    ok, cat_type, _ = has_valid_catalyst(conn, "OXY", "narrow")
    assert ok is False
    assert cat_type == "none"
