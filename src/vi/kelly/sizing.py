"""Kelly position sizing — spec Philosophy Layer 3d.

Spec matrisi (Conviction × Risk, Half-Kelly base):

  Conviction | Risk 1-2  | Risk 3    | Risk 4-5
  -----------+-----------+-----------+-----------
  5          | 12-15%    | 8-10%     | 5-7%
  4          | 8-10%     | 6-8%      | 4-5%
  3          | 5-6%      | 4-5%      | 3-4%
  <= 2       | Pozisyon açılmaz (3 ortak satır)

Bu modül tamamen deterministik ve bağımsız — thesis nesnesi opsiyonel
convenience wrapper için kullanılır.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# Spec: tek pozisyon maksimum %15 (Kelly matematik daha yüksek önerse bile)
PORTFOLIO_CAP: float = 0.15

# Spec: conviction ≤ 2 → pozisyon açılmaz
MIN_CONVICTION: int = 3

# (conviction, risk) → (min_fraction, max_fraction)
# Risk 1-2 aynı hücre, 4-5 aynı hücre (spec)
KELLY_MATRIX: dict[tuple[int, int], tuple[float, float]] = {
    # Conviction 5
    (5, 1): (0.12, 0.15), (5, 2): (0.12, 0.15),
    (5, 3): (0.08, 0.10),
    (5, 4): (0.05, 0.07), (5, 5): (0.05, 0.07),
    # Conviction 4
    (4, 1): (0.08, 0.10), (4, 2): (0.08, 0.10),
    (4, 3): (0.06, 0.08),
    (4, 4): (0.04, 0.05), (4, 5): (0.04, 0.05),
    # Conviction 3
    (3, 1): (0.05, 0.06), (3, 2): (0.05, 0.06),
    (3, 3): (0.04, 0.05),
    (3, 4): (0.03, 0.04), (3, 5): (0.03, 0.04),
}

_VALID_STRATEGIES: frozenset[str] = frozenset({"conservative", "midpoint", "aggressive"})


@dataclass(frozen=True)
class KellySizeSuggestion:
    conviction: int
    risk: int
    is_actionable: bool
    size_range_min: Optional[float]      # decimal (0.05 = %5)
    size_range_max: Optional[float]
    recommended_fraction: Optional[float]  # final suggestion, capped at PORTFOLIO_CAP
    dollar_amount: Optional[float]       # portfolio_value × recommended (None if portfolio_value None)
    was_capped: bool                     # True if PORTFOLIO_CAP kicked in
    strategy: str
    rationale: str                       # insan okunur açıklama


def _validate_score(name: str, value: int) -> None:
    if not isinstance(value, int) or not (1 <= value <= 5):
        raise ValueError(f"{name} must be int 1-5, got {value!r}")


def suggest_position_size(
    conviction: int,
    risk: int,
    *,
    portfolio_value: Optional[float] = None,
    strategy: str = "midpoint",
) -> KellySizeSuggestion:
    """Conviction × Risk → position size önerisi.

    strategy:
      - 'conservative': range.min kullan
      - 'midpoint': (min+max)/2  (default)
      - 'aggressive': range.max
    """
    _validate_score("conviction", conviction)
    _validate_score("risk", risk)
    if strategy not in _VALID_STRATEGIES:
        raise ValueError(f"strategy must be one of {_VALID_STRATEGIES}, got {strategy!r}")
    if portfolio_value is not None and portfolio_value < 0:
        raise ValueError(f"portfolio_value >= 0, got {portfolio_value}")

    # Conviction gate
    if conviction < MIN_CONVICTION:
        return KellySizeSuggestion(
            conviction=conviction, risk=risk,
            is_actionable=False,
            size_range_min=None, size_range_max=None,
            recommended_fraction=None, dollar_amount=None,
            was_capped=False, strategy=strategy,
            rationale=(
                f"Conviction {conviction} < {MIN_CONVICTION} (spec). "
                f"Pozisyon açılmaz."
            ),
        )

    range_min, range_max = KELLY_MATRIX[(conviction, risk)]

    if strategy == "conservative":
        raw = range_min
    elif strategy == "aggressive":
        raw = range_max
    else:  # midpoint
        raw = (range_min + range_max) / 2

    # %15 tavan (spec)
    capped = min(raw, PORTFOLIO_CAP)
    was_capped = capped < raw

    dollar = None
    if portfolio_value is not None:
        dollar = capped * portfolio_value

    rationale = (
        f"conviction={conviction}, risk={risk}: "
        f"matrix {range_min*100:.0f}-{range_max*100:.0f}%, "
        f"{strategy} = {raw*100:.1f}%"
    )
    if was_capped:
        rationale += f" → capped at {PORTFOLIO_CAP*100:.0f}% (spec tek pozisyon tavanı)"

    return KellySizeSuggestion(
        conviction=conviction, risk=risk,
        is_actionable=True,
        size_range_min=range_min, size_range_max=range_max,
        recommended_fraction=capped, dollar_amount=dollar,
        was_capped=was_capped, strategy=strategy,
        rationale=rationale,
    )


def suggest_size_from_thesis(
    thesis,
    *,
    portfolio_value: Optional[float] = None,
    strategy: str = "midpoint",
) -> KellySizeSuggestion:
    """Thesis → Kelly suggestion.

    Spec: yalnızca status='complete' thesis'ler actionable.
    """
    # Circular import'u önlemek için lazy check
    if thesis.status != "complete":
        return KellySizeSuggestion(
            conviction=thesis.conviction_score,
            risk=thesis.risk_score,
            is_actionable=False,
            size_range_min=None, size_range_max=None,
            recommended_fraction=None, dollar_amount=None,
            was_capped=False, strategy=strategy,
            rationale=(
                f"Thesis status={thesis.status!r} (not 'complete'). "
                f"Pozisyon açılmaz."
            ),
        )
    return suggest_position_size(
        thesis.conviction_score, thesis.risk_score,
        portfolio_value=portfolio_value, strategy=strategy,
    )
