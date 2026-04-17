"""Positions + portfolio state testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.portfolio import (
    DEFAULT_STARTING_CAPITAL, MAG7_TICKERS, SELL_REASONS,
    close_position, get_open_positions, get_portfolio_state,
    get_position, get_positions_for_ticker, get_starting_capital,
    open_position, set_starting_capital,
)
from vi.thesis import PremortemScenario, Thesis, save_thesis


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _make_thesis(conn, ticker="XYZ", conviction=4, risk=3, status="complete"):
    t = Thesis(
        ticker=ticker, created_date="2026-04-17",
        market_view="m", own_view="o", divergence_reason="d",
        invalidation_criteria=["c"],
        conviction_score=conviction, risk_score=risk,
        premortem_scenarios=[
            PremortemScenario("a", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("b", probability=0.2, expected_loss_pct=0.4),
            PremortemScenario("c", probability=0.2, expected_loss_pct=0.4),
        ],
        status=status,
        notes="n" if status == "passed" else "",
    )
    return save_thesis(conn, t)


def _seed_company(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, '1', ?, 'Sub', NULL, 'US', '2000-01-01', 'active')""",
        (ticker, f"{ticker} Co", sector),
    )


def _seed_price(conn, ticker, date, close):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
        (ticker, date, close, close, close, close, close),
    )


# ---- Starting capital config ----

def test_default_starting_capital():
    conn = _temp_db()
    assert get_starting_capital(conn) == DEFAULT_STARTING_CAPITAL


def test_set_starting_capital_roundtrip():
    conn = _temp_db()
    set_starting_capital(conn, 100_000)
    assert get_starting_capital(conn) == 100_000


def test_negative_starting_capital_raises():
    conn = _temp_db()
    with pytest.raises(ValueError):
        set_starting_capital(conn, -100)


# ---- open_position ----

def test_open_position_basic():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="XYZ")
    pid = open_position(
        conn, ticker="XYZ", thesis_id=tid,
        entry_date="2026-04-17", entry_price=100.0, shares=10,
    )
    assert isinstance(pid, int)
    p = get_position(conn, pid)
    assert p.ticker == "XYZ"
    assert p.status == "open"
    assert p.shares == 10
    assert p.cost_basis == 1000.0


def test_open_position_updates_thesis_status():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="XYZ")
    open_position(
        conn, ticker="XYZ", thesis_id=tid,
        entry_date="2026-04-17", entry_price=100.0, shares=10,
    )
    row = conn.execute(
        "SELECT status FROM theses WHERE thesis_id = ?", (tid,),
    ).fetchone()
    assert row["status"] == "acted_on"


def test_open_without_thesis_id_ok():
    """Manual override pathway."""
    conn = _temp_db()
    pid = open_position(
        conn, ticker="XYZ",
        entry_date="2026-04-17", entry_price=100.0, shares=10,
    )
    p = get_position(conn, pid)
    assert p.thesis_id is None


def test_open_non_complete_thesis_raises():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="X", status="passed")
    with pytest.raises(ValueError, match="complete"):
        open_position(
            conn, ticker="X", thesis_id=tid,
            entry_date="2026-04-17", entry_price=100.0, shares=10,
        )


def test_open_nonexistent_thesis_raises():
    conn = _temp_db()
    with pytest.raises(ValueError, match="bulunamadı"):
        open_position(
            conn, ticker="X", thesis_id=999,
            entry_date="2026-04-17", entry_price=100.0, shares=10,
        )


def test_zero_or_negative_price_raises():
    conn = _temp_db()
    with pytest.raises(ValueError):
        open_position(
            conn, ticker="X",
            entry_date="2026-04-17", entry_price=0, shares=10,
        )
    with pytest.raises(ValueError):
        open_position(
            conn, ticker="X",
            entry_date="2026-04-17", entry_price=-10, shares=10,
        )


def test_zero_or_negative_shares_raises():
    conn = _temp_db()
    with pytest.raises(ValueError):
        open_position(
            conn, ticker="X",
            entry_date="2026-04-17", entry_price=100, shares=0,
        )


# ---- close_position ----

def test_close_position_computes_realized_pnl():
    conn = _temp_db()
    pid = open_position(
        conn, ticker="X",
        entry_date="2026-04-17", entry_price=100.0, shares=10,
    )
    close_position(
        conn, pid,
        exit_date="2026-11-01", exit_price=120.0,
        close_reason="fair_value_reached",
    )
    p = get_position(conn, pid)
    assert p.status == "closed"
    assert p.realized_pnl == pytest.approx(200.0)    # (120-100) × 10
    assert p.exit_date == "2026-11-01"
    assert p.close_reason == "fair_value_reached"


def test_close_updates_thesis_to_closed():
    conn = _temp_db()
    tid = _make_thesis(conn, ticker="X")
    pid = open_position(
        conn, ticker="X", thesis_id=tid,
        entry_date="2026-04-17", entry_price=100.0, shares=10,
    )
    close_position(
        conn, pid, exit_date="2026-11-01", exit_price=110.0,
        close_reason="thesis_broken",
    )
    row = conn.execute(
        "SELECT status, closed_date FROM theses WHERE thesis_id = ?", (tid,),
    ).fetchone()
    assert row["status"] == "closed"
    assert row["closed_date"] == "2026-11-01"


def test_close_with_invalid_reason_raises():
    conn = _temp_db()
    pid = open_position(
        conn, ticker="X", entry_date="2026-04-17",
        entry_price=100, shares=10,
    )
    with pytest.raises(ValueError, match="close_reason"):
        close_position(
            conn, pid, exit_date="2026-11-01",
            exit_price=110, close_reason="panic",
        )


def test_close_already_closed_raises():
    conn = _temp_db()
    pid = open_position(
        conn, ticker="X", entry_date="2026-04-17",
        entry_price=100, shares=10,
    )
    close_position(
        conn, pid, exit_date="2026-11-01", exit_price=110,
        close_reason="trim",
    )
    with pytest.raises(ValueError, match="zaten kapalı"):
        close_position(
            conn, pid, exit_date="2026-12-01", exit_price=115,
            close_reason="trim",
        )


def test_close_sell_reasons_are_spec_list():
    """Spec Layer 4d sell trigger sayıları."""
    assert len(SELL_REASONS) == 7


# ---- Portfolio state ----

def test_empty_portfolio():
    conn = _temp_db()
    s = get_portfolio_state(conn)
    assert s.cash_balance == DEFAULT_STARTING_CAPITAL
    assert s.total_value == DEFAULT_STARTING_CAPITAL
    assert s.position_count == 0
    assert s.mag7_count == 0
    assert s.unrealized_pnl == 0
    assert s.realized_pnl == 0


def test_one_open_position_cash_deducted():
    conn = _temp_db()
    open_position(
        conn, ticker="X", entry_date="2026-04-17",
        entry_price=100, shares=10,
    )
    # Override price → exit at cost for clarity
    s = get_portfolio_state(conn, current_prices={"X": 100.0})
    assert s.cash_balance == DEFAULT_STARTING_CAPITAL - 1000
    assert s.total_value == DEFAULT_STARTING_CAPITAL
    assert s.position_count == 1
    assert s.unrealized_pnl == 0


def test_unrealized_pnl_with_price_appreciation():
    conn = _temp_db()
    open_position(conn, ticker="X", entry_date="2026-04-17",
                   entry_price=100, shares=10)
    # Price went to 150 → $500 unrealized
    s = get_portfolio_state(conn, current_prices={"X": 150.0})
    assert s.unrealized_pnl == pytest.approx(500.0)
    # Cash unchanged; market value 1500; total = starting - 1000 + 1500
    assert s.total_value == pytest.approx(DEFAULT_STARTING_CAPITAL + 500)


def test_realized_pnl_aggregates_closed():
    conn = _temp_db()
    pid = open_position(conn, ticker="X", entry_date="2026-04-17",
                         entry_price=100, shares=10)
    close_position(conn, pid, exit_date="2026-11-01",
                    exit_price=120, close_reason="fair_value_reached")
    s = get_portfolio_state(conn)
    assert s.realized_pnl == pytest.approx(200.0)
    # Cash: 50000 - 1000 + 1200 = 50200
    assert s.cash_balance == pytest.approx(DEFAULT_STARTING_CAPITAL + 200)


def test_sector_exposure():
    conn = _temp_db()
    _seed_company(conn, "TECH1", sector="Information Technology")
    _seed_company(conn, "TECH2", sector="Information Technology")
    _seed_company(conn, "BANK", sector="Financials")
    for t, px, sh in [("TECH1", 100, 10), ("TECH2", 200, 5), ("BANK", 50, 20)]:
        open_position(conn, ticker=t, entry_date="2026-04-17",
                       entry_price=px, shares=sh)
    conn.commit()
    s = get_portfolio_state(conn, current_prices={"TECH1": 100, "TECH2": 200, "BANK": 50})
    by_sector = {e.sector: e for e in s.sector_exposure}
    # TECH1 1000 + TECH2 1000 = 2000 IT; BANK 1000
    assert by_sector["Information Technology"].market_value == pytest.approx(2000)
    assert by_sector["Information Technology"].position_count == 2
    assert by_sector["Financials"].market_value == pytest.approx(1000)


def test_mag7_count():
    conn = _temp_db()
    for t in ("AAPL", "MSFT", "RANDOM"):
        open_position(conn, ticker=t, entry_date="2026-04-17",
                       entry_price=100, shares=1)
    s = get_portfolio_state(conn, current_prices={"AAPL": 100, "MSFT": 100, "RANDOM": 100})
    assert s.mag7_count == 2    # AAPL + MSFT
    # Spec: MAG7 listesi 8 ticker (GOOGL ve GOOG ayrı sayılır)
    assert "AAPL" in MAG7_TICKERS
    assert "RANDOM" not in MAG7_TICKERS


def test_price_falls_back_to_prices_table():
    conn = _temp_db()
    _seed_price(conn, "X", "2026-04-15", 150.0)
    open_position(conn, ticker="X", entry_date="2026-04-17",
                   entry_price=100, shares=10)
    s = get_portfolio_state(conn)
    # No override → should use $150 from prices table
    assert s.price_source["X"] == 150.0
    assert s.unrealized_pnl == pytest.approx(500)


def test_no_price_falls_back_to_entry():
    conn = _temp_db()
    open_position(conn, ticker="X", entry_date="2026-04-17",
                   entry_price=100, shares=10)
    s = get_portfolio_state(conn)
    assert s.price_source["X"] == 100
    assert s.unrealized_pnl == 0


def test_position_pct_helper():
    conn = _temp_db()
    set_starting_capital(conn, 10_000)
    open_position(conn, ticker="X", entry_date="2026-04-17",
                   entry_price=100, shares=10)
    s = get_portfolio_state(conn, current_prices={"X": 100})
    # Position value 1000 / total 10000 = 10%
    assert s.position_pct("X") == pytest.approx(0.10)


# ---- Queries ----

def test_get_positions_for_ticker_filter():
    conn = _temp_db()
    pid1 = open_position(conn, ticker="X", entry_date="2026-04-17",
                          entry_price=100, shares=10)
    close_position(conn, pid1, exit_date="2026-05-01", exit_price=110,
                    close_reason="trim")
    open_position(conn, ticker="X", entry_date="2026-06-01",
                   entry_price=105, shares=5)
    assert len(get_positions_for_ticker(conn, "X")) == 2
    assert len(get_positions_for_ticker(conn, "X", status="open")) == 1
    assert len(get_positions_for_ticker(conn, "X", status="closed")) == 1


def test_get_open_positions_all():
    conn = _temp_db()
    open_position(conn, ticker="A", entry_date="2026-04-17", entry_price=100, shares=10)
    open_position(conn, ticker="B", entry_date="2026-04-17", entry_price=50, shares=20)
    pid = open_position(conn, ticker="C", entry_date="2026-04-17", entry_price=30, shares=5)
    close_position(conn, pid, exit_date="2026-06-01", exit_price=35, close_reason="trim")
    opens = get_open_positions(conn)
    assert {p.ticker for p in opens} == {"A", "B"}
