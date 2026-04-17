"""Portfolio constraints testleri."""
from __future__ import annotations

import pytest

from vi.portfolio.constraints import (
    MAG7_MAX_POSITIONS, MAX_POSITIONS, MIN_POSITIONS,
    SECTOR_MAX, SINGLE_POSITION_MAX,
    check_portfolio_constraints, check_proposed_position,
)
from vi.portfolio.schema import (
    Position, PortfolioState, SectorExposure,
)


# ---- Helpers ----

def _pos(ticker: str, entry_price: float, shares: float) -> Position:
    return Position(
        position_id=None, ticker=ticker, thesis_id=None,
        entry_date="2026-04-17", entry_price=entry_price, shares=shares,
        status="open",
    )


def _state(
    *,
    cash: float = 10_000,
    positions: list[tuple[str, float, float, str]] | None = None,
    # list of (ticker, price, shares, sector)
    current_prices: dict[str, float] | None = None,
) -> PortfolioState:
    positions = positions or []
    current_prices = current_prices or {}

    open_pos = [_pos(t, px, sh) for t, px, sh, _ in positions]
    # Sector aggregation
    sector_values: dict[str, list] = {}
    total_mv = 0.0
    price_src: dict[str, float] = {}
    for t, px, sh, sector in positions:
        cur_px = current_prices.get(t, px)
        price_src[t] = cur_px
        mv = cur_px * sh
        total_mv += mv
        sector_values.setdefault(sector, []).append(mv)

    total_value = cash + total_mv
    sector_exposure = [
        SectorExposure(
            sector=s, position_count=len(vals),
            market_value=sum(vals),
            pct_of_portfolio=sum(vals) / total_value if total_value > 0 else 0,
        )
        for s, vals in sector_values.items()
    ]

    mag7 = {"AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "NVDA", "META", "TSLA"}
    mag7_count = sum(1 for p in open_pos if p.ticker in mag7)

    return PortfolioState(
        as_of_date="2026-04-17",
        starting_capital=50_000,
        cash_balance=cash,
        total_value=total_value,
        total_cost_basis=sum(p.cost_basis for p in open_pos),
        unrealized_pnl=0,
        realized_pnl=0,
        position_count=len(open_pos),
        mag7_count=mag7_count,
        open_positions=open_pos,
        closed_positions=[],
        sector_exposure=sector_exposure,
        price_source=price_src,
    )


# ---- check_portfolio_constraints (existing state) ----

def test_empty_portfolio_passes():
    s = _state(cash=50_000, positions=[])
    r = check_portfolio_constraints(s)
    assert r.passes
    assert r.blocks == []


def test_single_position_over_cap_blocked():
    # $50K portfolio, single position $10K → 20% (over 15%)
    s = _state(cash=40_000, positions=[("X", 100, 100, "IT")])   # mv=10k, total=50k
    r = check_portfolio_constraints(s)
    assert not r.passes
    assert any(b.code == "single_position_cap" for b in r.blocks)


def test_sector_over_cap_blocked():
    # Two IT positions totaling 40% of portfolio
    positions = [
        ("A", 100, 100, "IT"),   # $10K
        ("B", 100, 100, "IT"),   # $10K
    ]
    s = _state(cash=30_000, positions=positions)
    # Total $50K, IT $20K = 40% (over 30%)
    r = check_portfolio_constraints(s)
    assert not r.passes
    assert any(b.code == "sector_cap" for b in r.blocks)


def test_mag7_count_over_cap_blocked():
    positions = [
        ("AAPL", 100, 5, "IT"),   # Mag 7
        ("MSFT", 100, 5, "IT"),   # Mag 7
        ("NVDA", 100, 5, "IT"),   # Mag 7 — 3rd, over cap
    ]
    s = _state(cash=40_000, positions=positions)
    r = check_portfolio_constraints(s)
    assert any(b.code == "mag7_cap" for b in r.blocks)


def test_too_many_positions_blocked():
    # 16 positions → over MAX_POSITIONS (15)
    positions = [(f"T{i}", 100, 1, "IT") for i in range(16)]
    s = _state(cash=40_000, positions=positions)
    r = check_portfolio_constraints(s)
    assert any(b.code == "max_position_count" for b in r.blocks)


def test_too_few_positions_warns():
    # 3 positions → under MIN_POSITIONS (10)
    positions = [(f"T{i}", 100, 1, "IT") for i in range(3)]
    s = _state(cash=40_000, positions=positions)
    r = check_portfolio_constraints(s)
    assert r.passes     # warning, not block
    assert any(w.code == "min_position_count" for w in r.warnings)


def test_cash_high_info():
    # Positions worth only $500, cash ~99% — extreme high
    s = _state(cash=49_500, positions=[("X", 50, 10, "IT")])
    r = check_portfolio_constraints(s)
    assert any(i.code == "cash_extreme_high" for i in r.infos)


def test_cash_low_info():
    # $49k in positions (single huge one), cash $1k = 2%
    positions = [("X", 100, 70, "IT")]   # $7K position — avoid single cap
    # Adjust: 10 positions at $4.9K each, cash $1K = ~2%
    positions = [(f"T{i}", 100, 49, "IT" if i < 3 else f"Sector{i%6}") for i in range(10)]
    # Each $4900, total mv $49K, cash $1K, total $50K = 2% cash
    s = _state(cash=1_000, positions=positions)
    r = check_portfolio_constraints(s)
    assert any(i.code == "cash_low" for i in r.infos)


# ---- check_proposed_position (dry-run) ----

def test_proposed_insufficient_cash_blocked():
    s = _state(cash=1_000, positions=[])
    r = check_proposed_position(s, ticker="X", dollar_amount=2_000)
    assert not r.passes
    assert any(b.code == "insufficient_cash" for b in r.blocks)


def test_proposed_single_position_cap_blocked():
    # $50K total, propose $10K new position = 20% (over 15%)
    s = _state(cash=50_000, positions=[])
    r = check_proposed_position(s, ticker="NEW", dollar_amount=10_000)
    assert not r.passes
    assert any(b.code == "single_position_cap" for b in r.blocks)


def test_proposed_single_position_just_under_cap_passes():
    s = _state(cash=50_000, positions=[])
    # $7500 = 15% exactly → not over, passes
    r = check_proposed_position(s, ticker="NEW", dollar_amount=7_500)
    assert r.passes


def test_proposed_addon_hits_single_cap():
    """Existing position + addon exceeds 15%."""
    # Current: 10K position, total 50K = 20% ... wait that's already over. Let me rebuild.
    # Start: cash $45K, position $5K, total $50K. 1 position at 10%.
    s = _state(cash=45_000, positions=[("X", 100, 50, "IT")])   # $5K pos, total $50K
    # Add another $3K to X → X becomes $8K = 16% over 15%
    r = check_proposed_position(s, ticker="X", dollar_amount=3_000)
    assert not r.passes
    assert any(b.code == "single_position_cap" for b in r.blocks)


def test_proposed_sector_cap_blocked():
    # Current IT: $12K (24% of $50K). Add $5K IT → 34% over 30%
    s = _state(
        cash=38_000,
        positions=[("A", 100, 120, "IT")],   # $12K position — 24%
        current_prices={"A": 100},
    )
    # But wait, single position cap: 24% > 15% already — existing violation exists.
    # For proposed test, use positions that don't trigger single cap.
    positions = [
        ("A", 100, 60, "IT"),   # $6K, 12%
        ("B", 100, 60, "IT"),   # $6K, 12%
    ]                            # IT total $12K = 24%
    s = _state(cash=38_000, positions=positions)
    # Add $5K IT → IT becomes $17K = 34% over 30%
    r = check_proposed_position(
        s, ticker="C", dollar_amount=5_000, sector="IT",
    )
    assert any(b.code == "sector_cap" for b in r.blocks)


def test_proposed_mag7_cap_blocked():
    s = _state(cash=40_000, positions=[
        ("AAPL", 100, 50, "IT"),
        ("MSFT", 100, 50, "IT"),
    ])
    # 3rd new Mag 7 ticker
    r = check_proposed_position(s, ticker="NVDA", dollar_amount=5_000, sector="IT")
    assert any(b.code == "mag7_cap" for b in r.blocks)


def test_proposed_mag7_addon_to_existing_ok():
    """Mevcut Mag 7'ye ekleme count artırmaz."""
    s = _state(cash=40_000, positions=[
        ("AAPL", 100, 50, "IT"),
        ("MSFT", 100, 50, "IT"),
    ])
    # AAPL'a ekleme — mag7_count değişmez (hala 2)
    r = check_proposed_position(s, ticker="AAPL", dollar_amount=2_000, sector="IT")
    assert not any(b.code == "mag7_cap" for b in r.blocks)


def test_proposed_max_positions_blocked():
    positions = [(f"T{i}", 100, 10, f"S{i}") for i in range(MAX_POSITIONS)]
    s = _state(cash=35_000, positions=positions)   # 15 positions
    # Propose new ticker — 16th
    r = check_proposed_position(s, ticker="NEW", dollar_amount=1_000)
    assert any(b.code == "max_position_count" for b in r.blocks)


def test_proposed_addon_doesnt_increment_count():
    positions = [(f"T{i}", 100, 10, f"S{i}") for i in range(MAX_POSITIONS)]
    s = _state(cash=35_000, positions=positions)
    # Add to existing T0 — count stays 15
    r = check_proposed_position(s, ticker="T0", dollar_amount=500)
    assert not any(b.code == "max_position_count" for b in r.blocks)


def test_proposed_zero_amount_raises():
    s = _state(cash=50_000, positions=[])
    with pytest.raises(ValueError):
        check_proposed_position(s, ticker="X", dollar_amount=0)


def test_proposed_happy_path_passes():
    """Küçük tek pozisyon, yeterli cash — clean pass."""
    s = _state(cash=50_000, positions=[])
    r = check_proposed_position(s, ticker="NEW", dollar_amount=3_500, sector="IT")
    assert r.passes
    assert r.blocks == []


# ---- Spec constants sanity ----

def test_spec_limits_match_philosophy():
    assert SINGLE_POSITION_MAX == 0.15
    assert SECTOR_MAX == 0.30
    assert MAG7_MAX_POSITIONS == 2
    assert MIN_POSITIONS == 10
    assert MAX_POSITIONS == 15
