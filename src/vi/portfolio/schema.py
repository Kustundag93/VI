"""Portfolio dataclasses + constants."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

# Spec Layer 4d — meşru sell trigger'lar
SELL_REASONS: tuple[str, ...] = (
    "thesis_broken",          # Invalidation criteria'dan biri gerçekleşti
    "fair_value_reached",     # Fiyat fair value'nin %90+'ına ulaştı
    "better_opportunity",     # Yeni pozisyon IRR > mevcut × 1.5
    "concentration_limit",    # Pozisyon %20'yi aştı → %15'e trim
    "annual_review_fail",     # "Bugün açsaydım açmazdım"
    "discontinuity_alert",    # CEO+CFO + restatement + SEC investigation combo
    "trim",                   # Partial exit (fair value %90+ trim)
)

# Spec Layer 3e — Mag 7 maksimum 2 pozisyon (korelasyon riski)
MAG7_TICKERS: frozenset[str] = frozenset({
    "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "NVDA", "META", "TSLA",
})

DEFAULT_STARTING_CAPITAL: float = 50_000.0


@dataclass
class Position:
    position_id: Optional[int]
    ticker: str
    thesis_id: Optional[int]
    entry_date: str
    entry_price: float
    shares: float
    status: str                     # 'open' | 'closed'
    exit_date: Optional[str] = None
    exit_price: Optional[float] = None
    realized_pnl: Optional[float] = None
    close_reason: Optional[str] = None
    notes: str = ""

    @property
    def cost_basis(self) -> float:
        return self.entry_price * self.shares

    @property
    def is_open(self) -> bool:
        return self.status == "open"

    @property
    def proceeds(self) -> Optional[float]:
        """Kapalı pozisyon için satış tutarı."""
        if self.exit_price is None:
            return None
        return self.exit_price * self.shares


@dataclass
class SectorExposure:
    sector: str
    position_count: int
    market_value: float
    pct_of_portfolio: float          # 0-1


@dataclass
class PortfolioState:
    as_of_date: str
    starting_capital: float
    cash_balance: float
    total_value: float               # cash + market value of open positions
    total_cost_basis: float          # Σ open positions' cost
    unrealized_pnl: float
    realized_pnl: float
    position_count: int              # açık pozisyon sayısı
    mag7_count: int                  # açık Mag 7 pozisyonu sayısı (spec max 2)
    open_positions: list[Position] = field(default_factory=list)
    closed_positions: list[Position] = field(default_factory=list)
    sector_exposure: list[SectorExposure] = field(default_factory=list)
    price_source: dict[str, float] = field(default_factory=dict)   # ticker → current price

    @property
    def cash_pct(self) -> float:
        if self.total_value == 0:
            return 1.0
        return self.cash_balance / self.total_value

    def get_position(self, ticker: str) -> Optional[Position]:
        """Açık pozisyonlar arasında ticker ara."""
        t = ticker.upper()
        for p in self.open_positions:
            if p.ticker == t:
                return p
        return None

    def position_pct(self, ticker: str) -> float:
        """Belirli ticker'ın portföy % — yoksa 0."""
        p = self.get_position(ticker)
        if p is None or self.total_value == 0:
            return 0.0
        current_price = self.price_source.get(p.ticker, p.entry_price)
        return (current_price * p.shares) / self.total_value
