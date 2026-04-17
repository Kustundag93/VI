"""Catalyst — Layer 2d: değer realizasyon mekanizması (spec Philosophy).

Her long thesis 12-36 ay içinde fiyat-değer gap'ini kapatacak somut bir
katalist içerir. Catalyst yoksa agent pozisyon AÇMAZ (Graham-only "bekle ve
görürüz" kabul edilmez).

Agent flow:
    from vi.catalyst import Catalyst, save_catalyst, get_active_catalysts

    c = Catalyst(
        ticker="XYZ", catalyst_type="earnings_normalization",
        description="Döngüsel dip sonrası...", expected_timeline_months=18,
        value_realization_mechanism="Revenue 2024'te normalize olunca...",
        probability=0.6, invalidation_conditions="Q2 2026'da hala revenue X altında",
        status="active", created_date="2026-04-17",
    )
    cid = save_catalyst(conn, c)
    # sonra:
    update_catalyst_status(conn, cid, "realized", resolved_date="2026-11-01",
                           outcome_notes="EPS normalized as expected")
"""
from vi.catalyst.persistence import (
    get_active_catalysts, get_catalyst, get_catalysts_for_ticker,
    save_catalyst, update_catalyst_status,
)
from vi.catalyst.schema import (
    CATALYST_TYPES, STATUSES, Catalyst,
)

__all__ = [
    "CATALYST_TYPES",
    "Catalyst",
    "STATUSES",
    "get_active_catalysts",
    "get_catalyst",
    "get_catalysts_for_ticker",
    "save_catalyst",
    "update_catalyst_status",
]
