"""Portfolio state — Layer 3e (spec Philosophy Part III).

positions tablosunu yönetir, mark-to-market portfolio state hesaplar.

Agent flow:
    from vi.portfolio import (
        open_position, close_position, get_portfolio_state,
        PortfolioState, Position, SELL_REASONS,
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
