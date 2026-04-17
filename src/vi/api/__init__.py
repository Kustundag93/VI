"""Agent erişim API — Claude Code bu katman üzerinden SQL yazmadan veri çeker.

Kullanım:
    from vi.api import vi_db, get_piotroski_fscore, get_sector_wacc

    with vi_db() as db:
        score = get_piotroski_fscore(db, "AAPL", 2024)
        wacc = get_sector_wacc(db, "AAPL")

Her fonksiyon bir sqlite3.Connection alır; None dönen değerler "veri yok" demek.
"""
from contextlib import contextmanager
from typing import Iterator

from vi.api.companies import (
    CompanyInfo, get_active_tickers, get_cik, get_company_info,
)
from vi.api.events import (
    SecEventRecord, get_sec_events, has_auditor_change_since,
    has_cfo_departure_since, has_restatement_since,
)
from vi.api.fundamentals import (
    get_annual_fundamentals, get_concept_series, get_fundamental,
)
from vi.api.macro import (
    get_macro, get_macro_latest, get_macro_series,
)
from vi.api.metrics import (
    get_beneish_m_score, get_metric, get_metric_series, get_piotroski_fscore,
    get_roc_greenblatt, get_roic_classical,
)
from vi.api.prices import (
    get_latest_price, get_price, get_price_series,
)
from vi.api.sector import (
    get_damodaran_industry, get_sector_metric, get_sector_wacc,
)
from vi.db.connection import connect
from vi.scheduler.freshness import get_data_freshness

# Not: vi.moat.* circular import nedeniyle bu modülden re-export edilmez.
# Agent doğrudan `from vi.moat import ...` kullanmalı.

__all__ = [
    "CompanyInfo",
    "SecEventRecord",
    "connect",
    "get_active_tickers",
    "get_annual_fundamentals",
    "get_beneish_m_score",
    "get_cik",
    "get_company_info",
    "get_concept_series",
    "get_damodaran_industry",
    "get_data_freshness",
    "get_fundamental",
    "get_latest_price",
    "get_macro",
    "get_macro_latest",
    "get_macro_series",
    "get_metric",
    "get_metric_series",
    "get_piotroski_fscore",
    "get_price",
    "get_price_series",
    "get_roc_greenblatt",
    "get_roic_classical",
    "get_sec_events",
    "get_sector_metric",
    "get_sector_wacc",
    "has_auditor_change_since",
    "has_cfo_departure_since",
    "has_restatement_since",
    "vi_db",
]


@contextmanager
def vi_db() -> Iterator:
    """Default DB path ile bağlantı açar, bitince kapatır.

    Usage:
        with vi_db() as db:
            score = get_piotroski_fscore(db, "AAPL", 2024)
    """
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
