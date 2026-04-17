"""Portfolio constraints — spec Layer 3e.

Kontroller:
  - SINGLE_POSITION_MAX %15: tek pozisyon portföyün %15'ini aşamaz
  - SECTOR_MAX %30:           tek GICS sektörü portföyün %30'unu aşamaz
  - MAG7_MAX_POSITIONS 2:     max 2 Mag 7 pozisyonu (korelasyon riski)
  - MAX_POSITIONS 15:         toplam pozisyon sayısı üst sınırı (block)
  - MIN_POSITIONS 10:         altına düşerse "under-diversified" warning

Cash oranı organik (target değil) — sarkaç bilgisel warning.

İki mod:
  - `check_portfolio_constraints(state)`: MEVCUT state'i tarar
  - `check_proposed_position(state, ticker, amount, sector)`: DRY-RUN what-if
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from vi.portfolio.schema import MAG7_TICKERS, PortfolioState

# Spec sabit limit'ler
SINGLE_POSITION_MAX: float = 0.15
SECTOR_MAX: float = 0.30
MAG7_MAX_POSITIONS: int = 2
MIN_POSITIONS: int = 10
MAX_POSITIONS: int = 15

# Cash tolerans aralıkları (philosophy doc, sarkaç bilgisel)
CASH_NORMAL_RANGE: tuple[float, float] = (0.05, 0.15)
CASH_EXTREME_HIGH: float = 0.40


@dataclass(frozen=True)
class ConstraintViolation:
    code: str                    # makine-okunur: 'single_position_cap', vs.
    severity: str                # 'block' | 'warn' | 'info'
    message: str
    current_value: Optional[float] = None
    limit_value: Optional[float] = None


@dataclass(frozen=True)
class ConstraintCheckResult:
    passes: bool                 # True iff blocks yok
    violations: list[ConstraintViolation] = field(default_factory=list)

    @property
    def blocks(self) -> list[ConstraintViolation]:
        return [v for v in self.violations if v.severity == "block"]

    @property
    def warnings(self) -> list[ConstraintViolation]:
        return [v for v in self.violations if v.severity == "warn"]

    @property
    def infos(self) -> list[ConstraintViolation]:
        return [v for v in self.violations if v.severity == "info"]


def _check_position_count(count: int) -> list[ConstraintViolation]:
    out: list[ConstraintViolation] = []
    if count > MAX_POSITIONS:
        out.append(ConstraintViolation(
            code="max_position_count",
            severity="block",
            message=f"Pozisyon sayısı {count} > {MAX_POSITIONS} (spec Faz 1 üst sınır)",
            current_value=count, limit_value=MAX_POSITIONS,
        ))
    elif count < MIN_POSITIONS and count > 0:
        out.append(ConstraintViolation(
            code="min_position_count",
            severity="warn",
            message=(
                f"Pozisyon sayısı {count} < {MIN_POSITIONS} (spec alt sınır) — "
                f"yeterince çeşitlendirilmemiş"
            ),
            current_value=count, limit_value=MIN_POSITIONS,
        ))
    return out


def _check_single_positions(state: PortfolioState) -> list[ConstraintViolation]:
    out: list[ConstraintViolation] = []
    if state.total_value <= 0:
        return out
    for p in state.open_positions:
        px = state.price_source.get(p.ticker, p.entry_price)
        mv = px * p.shares
        pct = mv / state.total_value
        if pct > SINGLE_POSITION_MAX:
            out.append(ConstraintViolation(
                code="single_position_cap",
                severity="block",
                message=(
                    f"{p.ticker} portföyün %{pct*100:.1f}'i — "
                    f"%{SINGLE_POSITION_MAX*100:.0f} tavanı aşıldı"
                ),
                current_value=pct, limit_value=SINGLE_POSITION_MAX,
            ))
    return out


def _check_sectors(state: PortfolioState) -> list[ConstraintViolation]:
    out: list[ConstraintViolation] = []
    for exp in state.sector_exposure:
        if exp.pct_of_portfolio > SECTOR_MAX:
            out.append(ConstraintViolation(
                code="sector_cap",
                severity="block",
                message=(
                    f"{exp.sector} sektörü %{exp.pct_of_portfolio*100:.1f} — "
                    f"%{SECTOR_MAX*100:.0f} tavanı aşıldı"
                ),
                current_value=exp.pct_of_portfolio, limit_value=SECTOR_MAX,
            ))
    return out


def _check_mag7(state: PortfolioState) -> list[ConstraintViolation]:
    out: list[ConstraintViolation] = []
    if state.mag7_count > MAG7_MAX_POSITIONS:
        out.append(ConstraintViolation(
            code="mag7_cap",
            severity="block",
            message=(
                f"Mag 7 pozisyonu {state.mag7_count} > {MAG7_MAX_POSITIONS} "
                f"(korelasyon riski, spec Layer 3e)"
            ),
            current_value=state.mag7_count, limit_value=MAG7_MAX_POSITIONS,
        ))
    return out


def _check_cash_level(state: PortfolioState) -> list[ConstraintViolation]:
    """Cash bilgisel warning (block değil — spec organik)."""
    out: list[ConstraintViolation] = []
    if state.total_value <= 0:
        return out
    pct = state.cash_pct
    if pct > CASH_EXTREME_HIGH:
        out.append(ConstraintViolation(
            code="cash_extreme_high",
            severity="info",
            message=(
                f"Cash %{pct*100:.0f} > %{CASH_EXTREME_HIGH*100:.0f} — "
                f"Lollapalooza alert bölgesi (spec sarkaç)"
            ),
            current_value=pct, limit_value=CASH_EXTREME_HIGH,
        ))
    elif pct < CASH_NORMAL_RANGE[0] and state.position_count > 0:
        out.append(ConstraintViolation(
            code="cash_low",
            severity="info",
            message=(
                f"Cash %{pct*100:.0f} < %{CASH_NORMAL_RANGE[0]*100:.0f} — "
                f"düşük, korku sarkaç bölgesi olabilir"
            ),
            current_value=pct, limit_value=CASH_NORMAL_RANGE[0],
        ))
    return out


def check_portfolio_constraints(state: PortfolioState) -> ConstraintCheckResult:
    """Mevcut portfolio state'ini tüm constraint'lere karşı tarar."""
    violations: list[ConstraintViolation] = []
    violations.extend(_check_position_count(state.position_count))
    violations.extend(_check_single_positions(state))
    violations.extend(_check_sectors(state))
    violations.extend(_check_mag7(state))
    violations.extend(_check_cash_level(state))

    blocks = [v for v in violations if v.severity == "block"]
    return ConstraintCheckResult(passes=len(blocks) == 0, violations=violations)


def check_proposed_position(
    state: PortfolioState,
    *,
    ticker: str,
    dollar_amount: float,
    sector: Optional[str] = None,
) -> ConstraintCheckResult:
    """Belirli bir pozisyon teklifi için dry-run constraint kontrolü.

    Cash hareketi: -dollar_amount → +dollar_amount pozisyona; total_value sabit.
    """
    ticker = ticker.upper()
    if dollar_amount <= 0:
        raise ValueError(f"dollar_amount > 0 olmalı, got {dollar_amount}")
    if state.total_value <= 0:
        raise ValueError("total_value <= 0; state bozuk olabilir")
    if dollar_amount > state.cash_balance:
        return ConstraintCheckResult(
            passes=False,
            violations=[ConstraintViolation(
                code="insufficient_cash",
                severity="block",
                message=(
                    f"İstenen ${dollar_amount:,.0f} > nakit ${state.cash_balance:,.0f}"
                ),
                current_value=state.cash_balance, limit_value=dollar_amount,
            )],
        )

    violations: list[ConstraintViolation] = []
    total = state.total_value   # open sonrası değişmez

    # --- Single position cap ---
    existing = state.get_position(ticker)
    existing_mv = 0.0
    if existing is not None:
        px = state.price_source.get(ticker, existing.entry_price)
        existing_mv = px * existing.shares
    projected_pos_value = existing_mv + dollar_amount
    projected_pct = projected_pos_value / total
    if projected_pct > SINGLE_POSITION_MAX:
        violations.append(ConstraintViolation(
            code="single_position_cap",
            severity="block",
            message=(
                f"{ticker} pozisyon %{projected_pct*100:.1f} olacak — "
                f"%{SINGLE_POSITION_MAX*100:.0f} tavanı aşıyor"
            ),
            current_value=projected_pct, limit_value=SINGLE_POSITION_MAX,
        ))

    # --- Sector cap ---
    if sector:
        existing_sector_value = 0.0
        for exp in state.sector_exposure:
            if exp.sector == sector:
                existing_sector_value = exp.market_value
                break
        projected_sector_value = existing_sector_value + dollar_amount
        projected_sector_pct = projected_sector_value / total
        if projected_sector_pct > SECTOR_MAX:
            violations.append(ConstraintViolation(
                code="sector_cap",
                severity="block",
                message=(
                    f"{sector} sektörü %{projected_sector_pct*100:.1f} olacak — "
                    f"%{SECTOR_MAX*100:.0f} tavanı aşıyor"
                ),
                current_value=projected_sector_pct, limit_value=SECTOR_MAX,
            ))

    # --- Mag 7 cap (sadece yeni ticker ise count artar) ---
    if ticker in MAG7_TICKERS and existing is None:
        projected_mag7 = state.mag7_count + 1
        if projected_mag7 > MAG7_MAX_POSITIONS:
            violations.append(ConstraintViolation(
                code="mag7_cap",
                severity="block",
                message=(
                    f"Yeni {ticker} Mag 7 pozisyonu toplamı {projected_mag7}'ye çıkarır — "
                    f"max {MAG7_MAX_POSITIONS} (korelasyon)"
                ),
                current_value=projected_mag7, limit_value=MAG7_MAX_POSITIONS,
            ))

    # --- Position count cap (sadece yeni ticker ise count artar) ---
    if existing is None:
        projected_count = state.position_count + 1
        if projected_count > MAX_POSITIONS:
            violations.append(ConstraintViolation(
                code="max_position_count",
                severity="block",
                message=(
                    f"Yeni {ticker} pozisyonu toplamı {projected_count}'e çıkarır — "
                    f"max {MAX_POSITIONS}"
                ),
                current_value=projected_count, limit_value=MAX_POSITIONS,
            ))

    blocks = [v for v in violations if v.severity == "block"]
    return ConstraintCheckResult(passes=len(blocks) == 0, violations=violations)
