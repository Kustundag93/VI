"""Kelly position sizing — Layer 3d (spec Philosophy Part III).

Spec konvansiyonu: Half-Kelly baz, Conviction × Risk matrisi ile kalibre.
Tek pozisyon mutlak tavan %15 (Kelly yüksek önerse bile).
Conviction ≤ 2 → pozisyon açılmaz.

Kullanım:
    from vi.kelly import suggest_position_size, suggest_size_from_thesis

    s = suggest_position_size(conviction=4, risk=3, portfolio_value=50_000)
    # s.recommended_fraction = 0.07 (midpoint of 6-8% matrix cell)
    # s.dollar_amount = 3_500

    # Thesis'ten direkt:
    from vi.thesis import get_thesis
    thesis = get_thesis(conn, thesis_id=1)
    sug = suggest_size_from_thesis(thesis, portfolio_value=50_000)
"""
from vi.kelly.sizing import (
    KELLY_MATRIX, MIN_CONVICTION, PORTFOLIO_CAP,
    KellySizeSuggestion, suggest_position_size, suggest_size_from_thesis,
)

__all__ = [
    "KELLY_MATRIX",
    "KellySizeSuggestion",
    "MIN_CONVICTION",
    "PORTFOLIO_CAP",
    "suggest_position_size",
    "suggest_size_from_thesis",
]
