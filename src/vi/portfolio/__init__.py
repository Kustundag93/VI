"""Portfolio state — Layer 3e (spec Philosophy Part III).

positions tablosunu yönetir, mark-to-market portfolio state hesaplar.

Agent flow:
    from vi.portfolio import (
        open_position, close_position, get_portfolio_state,
        PortfolioState, Position, SELL_REASONS,
    )

    pid = open_position(
        conn, ticker="XYZ", thesis_id=42,
        entry_date="2026-04-17", entry_price=42.5, shares=100,
    )
    # thesis.status → 'acted_on' otomatik

    state = get_portfolio_state(conn)
    # state.cash_balance, state.total_value, state.sector_exposure, state.mag7_count

    close_position(
        conn, position_id=pid,
        exit_date="2026-11-01", exit_price=55.0,
        close_reason="fair_value_reached",
    )
"""
from vi.portfolio.constraints import (
    ConstraintCheckResult, ConstraintViolation,
    MAG7_MAX_POSITIONS, MAX_POSITIONS, MIN_POSITIONS,
    SECTOR_MAX, SINGLE_POSITION_MAX,
    check_portfolio_constraints, check_proposed_position,
)
from vi.portfolio.persistence import (
    close_position, get_open_positions, get_position,
    get_positions_for_ticker, open_position,
)
from vi.portfolio.schema import (
    DEFAULT_STARTING_CAPITAL, MAG7_TICKERS, SELL_REASONS,
    Position, PortfolioState, SectorExposure,
)
from vi.portfolio.state import (
    get_portfolio_state, get_starting_capital, set_starting_capital,
)

__all__ = [
    "ConstraintCheckResult",
    "ConstraintViolation",
    "DEFAULT_STARTING_CAPITAL",
    "MAG7_MAX_POSITIONS",
    "MAG7_TICKERS",
    "MAX_POSITIONS",
    "MIN_POSITIONS",
    "Position",
    "PortfolioState",
    "SECTOR_MAX",
    "SINGLE_POSITION_MAX",
    "SectorExposure",
    "SELL_REASONS",
    "check_portfolio_constraints",
    "check_proposed_position",
    "close_position",
    "get_open_positions",
    "get_portfolio_state",
    "get_position",
    "get_positions_for_ticker",
    "get_starting_capital",
    "open_position",
    "set_starting_capital",
]
