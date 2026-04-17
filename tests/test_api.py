"""Agent erişim API testleri — tüm modüller ortak bir seeded DB üzerinde."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from vi.api import (
    get_active_tickers, get_annual_fundamentals, get_beneish_m_score,
    get_cik, get_company_info, get_concept_series, get_damodaran_industry,
    get_fundamental, get_latest_price, get_macro, get_macro_latest,
    get_macro_series, get_metric, get_metric_series, get_piotroski_fscore,
    get_price, get_price_series, get_roc_greenblatt, get_roic_classical,
    get_sec_events, get_sector_metric, get_sector_wacc,
    has_auditor_change_since, has_cfo_departure_since, has_restatement_since,
)
from vi.db.schema import SCHEMA_SQL


@pytest.fixture
def db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)

    # companies
    conn.executemany(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            ("AAPL", "Apple Inc.", "0000320193", "Information Technology",
             "Technology Hardware", "Computers/Peripherals", "US", "1982-11-30", "active"),
            ("MSFT", "Microsoft", "0000789019", "Information Technology",
             "Systems Software", "Software (System & Application)", "US", "1994-06-01", "active"),
            ("JPM", "JPMorgan", "0000019617", "Financials", "Banks", None, "US", "1975-01-01", "active"),
            ("OLD", "Delisted Co", "0000000001", "Industrials", "Machinery", None, "US", "1990-01-01", "removed"),
        ],
    )

    # fundamentals (AAPL 2022, 2023)
    conn.executemany(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                      period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, ?, NULL, '2026-04-17')""",
        [
            ("AAPL", "revenue", 2022, "2022-09-24", 394_328_000_000.0, "Revenues"),
            ("AAPL", "revenue", 2023, "2023-09-30", 383_285_000_000.0, "Revenues"),
            ("AAPL", "total_assets", 2022, "2022-09-24", 352_755_000_000.0, "Assets"),
            ("AAPL", "total_assets", 2023, "2023-09-30", 352_583_000_000.0, "Assets"),
            ("AAPL", "ebit", 2023, "2023-09-30", 114_301_000_000.0, "OperatingIncomeLoss"),
        ],
    )

    # company_metrics
    conn.executemany(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        [
            ("AAPL", 2022, "piotroski_fscore", 7.0),
            ("AAPL", 2023, "piotroski_fscore", 8.0),
            ("AAPL", 2023, "beneish_m_score", -2.479),
            ("AAPL", 2023, "roc_greenblatt", 9.88),
            ("AAPL", 2023, "roic_classical", 0.537),
        ],
    )

    # prices
    conn.executemany(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            ("AAPL", "2026-04-14", 258.0, 260.0, 257.0, 258.83, 258.83, 48_370_700),
            ("AAPL", "2026-04-15", 260.0, 267.0, 259.0, 266.43, 266.43, 49_913_500),
            ("AAPL", "2026-04-16", 265.0, 268.0, 262.0, 263.40, 263.40, 43_105_688),
        ],
    )

    # damodaran_datasets (AAPL sector = Computers/Peripherals)
    conn.executemany(
        """INSERT INTO damodaran_datasets
            (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES (?, ?, ?, ?, ?, 'wacc.xls')""",
        [
            ("wacc", "Computers/Peripherals", "Cost of Capital", 0.084, "2026-01-09"),
            ("wacc", "Computers/Peripherals", "Cost of Equity", 0.092, "2026-01-09"),
            ("wacc", "Software (System & Application)", "Cost of Capital", 0.091, "2026-01-09"),
            # Önceki yıl snapshot'ı — as_of_date filter testi
            ("wacc", "Computers/Peripherals", "Cost of Capital", 0.080, "2025-01-15"),
        ],
    )

    # macro_series
    conn.executemany(
        "INSERT INTO macro_series (series_id, observation_date, value) VALUES (?, ?, ?)",
        [
            ("DGS10", "2026-04-14", 4.25),
            ("DGS10", "2026-04-15", 4.29),
            ("DGS10", "2026-04-16", 4.27),
            ("VIXCLS", "2026-04-15", 18.17),
        ],
    )

    # sec_events (AAPL)
    conn.executemany(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [
            ("320193", "AAPL", "2025-12-05", "8-K", "5.02", "acc-1"),
            ("320193", "AAPL", "2024-08-26", "8-K", "5.02", "acc-2"),
            # Kurgusal 4.02 — restatement testi için
            ("999999", "XYZ", "2025-06-15", "8-K", "4.02,2.02", "acc-3"),
            ("999998", "ABC", "2024-03-01", "8-K", "4.01", "acc-4"),
        ],
    )

    conn.commit()
    yield conn
    conn.close()


# ---- companies ----

def test_get_company_info(db):
    info = get_company_info(db, "AAPL")
    assert info is not None
    assert info.name == "Apple Inc."
    assert info.cik == "0000320193"
    assert info.gics_sector == "Information Technology"
    assert info.damodaran_industry == "Computers/Peripherals"


def test_get_company_info_unknown_returns_none(db):
    assert get_company_info(db, "NOPE") is None


def test_get_company_info_case_insensitive(db):
    assert get_company_info(db, "aapl") is not None


def test_get_cik_returns_int(db):
    assert get_cik(db, "AAPL") == 320193


def test_get_cik_missing_returns_none(db):
    assert get_cik(db, "NOPE") is None


def test_get_active_tickers_excludes_removed(db):
    tickers = get_active_tickers(db)
    assert "AAPL" in tickers
    assert "OLD" not in tickers


def test_get_active_tickers_exclude_sectors(db):
    """Stage A: Financials/Utilities/REIT hariç."""
    tickers = get_active_tickers(db, exclude_sectors=["Financials", "Utilities", "Real Estate"])
    assert "AAPL" in tickers
    assert "JPM" not in tickers


def test_get_active_tickers_by_sector(db):
    tickers = get_active_tickers(db, sector="Information Technology")
    assert set(tickers) == {"AAPL", "MSFT"}


# ---- fundamentals ----

def test_get_fundamental_returns_value(db):
    assert get_fundamental(db, "AAPL", "revenue", 2023) == 383_285_000_000.0


def test_get_fundamental_missing_returns_none(db):
    assert get_fundamental(db, "AAPL", "revenue", 2010) is None
    assert get_fundamental(db, "AAPL", "nonsense", 2023) is None


def test_get_annual_fundamentals(db):
    data = get_annual_fundamentals(db, "AAPL", 2023)
    assert "revenue" in data
    assert "ebit" in data
    assert data["revenue"] == 383_285_000_000.0


def test_get_annual_fundamentals_empty_for_unknown(db):
    assert get_annual_fundamentals(db, "AAPL", 2010) == {}


def test_get_concept_series(db):
    series = get_concept_series(db, "AAPL", "revenue")
    assert series == {2022: 394_328_000_000.0, 2023: 383_285_000_000.0}


def test_get_concept_series_respects_year_range(db):
    series = get_concept_series(db, "AAPL", "revenue", from_year=2023)
    assert list(series.keys()) == [2023]


# ---- metrics ----

def test_get_piotroski_fscore_returns_int(db):
    assert get_piotroski_fscore(db, "AAPL", 2023) == 8
    assert isinstance(get_piotroski_fscore(db, "AAPL", 2023), int)


def test_get_beneish_m_score(db):
    assert get_beneish_m_score(db, "AAPL", 2023) == pytest.approx(-2.479)


def test_get_roc_and_roic(db):
    assert get_roc_greenblatt(db, "AAPL", 2023) == pytest.approx(9.88)
    assert get_roic_classical(db, "AAPL", 2023) == pytest.approx(0.537)


def test_get_metric_series(db):
    series = get_metric_series(db, "AAPL", "piotroski_fscore")
    assert series == {2022: 7.0, 2023: 8.0}


def test_get_metric_missing_returns_none(db):
    assert get_metric(db, "AAPL", "nonsense", 2023) is None


# ---- prices ----

def test_get_latest_price(db):
    date, price = get_latest_price(db, "AAPL")
    assert date == "2026-04-16"
    assert price == 263.40


def test_get_price_specific_date(db):
    assert get_price(db, "AAPL", "2026-04-15") == 266.43


def test_get_price_series_range(db):
    series = get_price_series(db, "AAPL", from_date="2026-04-15")
    assert list(series.keys()) == ["2026-04-15", "2026-04-16"]


def test_get_latest_price_missing_ticker(db):
    assert get_latest_price(db, "NOPE") is None


def test_get_price_raw_vs_adjusted(db):
    # Test verisinde close == adj_close, yine de parametre çalışmalı
    p_raw = get_price(db, "AAPL", "2026-04-16", adjusted=False)
    p_adj = get_price(db, "AAPL", "2026-04-16", adjusted=True)
    assert p_raw == 263.40
    assert p_adj == 263.40


# ---- sector ----

def test_get_damodaran_industry_from_companies_table(db):
    assert get_damodaran_industry(db, "AAPL") == "Computers/Peripherals"


def test_get_sector_wacc(db):
    wacc = get_sector_wacc(db, "AAPL")
    assert wacc == pytest.approx(0.084)


def test_get_sector_wacc_picks_latest_snapshot(db):
    # 2025 snapshot'ı 0.080, 2026 snapshot'ı 0.084 — default latest
    assert get_sector_wacc(db, "AAPL") == pytest.approx(0.084)
    # Eski snapshot'ı explicit iste
    assert get_sector_wacc(db, "AAPL", as_of_date="2025-01-15") == pytest.approx(0.080)


def test_get_sector_metric_generic(db):
    coe = get_sector_metric(db, "AAPL", "wacc", "Cost of Equity")
    assert coe == pytest.approx(0.092)


def test_get_sector_wacc_no_mapping_returns_none(db):
    # JPM'nin damodaran_industry'si None
    assert get_sector_wacc(db, "JPM") is None


# ---- macro ----

def test_get_macro(db):
    assert get_macro(db, "DGS10", "2026-04-15") == 4.29


def test_get_macro_latest(db):
    result = get_macro_latest(db, "DGS10")
    assert result == ("2026-04-16", 4.27)


def test_get_macro_series_range(db):
    series = get_macro_series(db, "DGS10", from_date="2026-04-15", to_date="2026-04-16")
    assert series == {"2026-04-15": 4.29, "2026-04-16": 4.27}


def test_get_macro_missing_returns_none(db):
    assert get_macro(db, "DGS10", "2020-01-01") is None


# ---- events ----

def test_get_sec_events_all(db):
    events = get_sec_events(db, "AAPL")
    assert len(events) == 2
    assert events[0].filing_date == "2025-12-05"   # DESC order


def test_get_sec_events_since_filter(db):
    events = get_sec_events(db, "AAPL", since_date="2025-01-01")
    assert len(events) == 1
    assert events[0].filing_date == "2025-12-05"


def test_get_sec_events_item_filter(db):
    events = get_sec_events(db, "XYZ", item_contains="4.02")
    assert len(events) == 1
    assert "4.02" in events[0].items


def test_has_restatement_since(db):
    now = datetime(2026, 4, 17, tzinfo=timezone.utc)
    assert has_restatement_since(db, "XYZ", years=2, now=now) is True
    assert has_restatement_since(db, "AAPL", years=2, now=now) is False


def test_has_auditor_change_since(db):
    now = datetime(2026, 4, 17, tzinfo=timezone.utc)
    assert has_auditor_change_since(db, "ABC", years=3, now=now) is True
    assert has_auditor_change_since(db, "AAPL", years=3, now=now) is False


def test_has_cfo_departure_since(db):
    now = datetime(2026, 4, 17, tzinfo=timezone.utc)
    assert has_cfo_departure_since(db, "AAPL", years=2, now=now) is True


def test_has_restatement_outside_window_is_false(db):
    # XYZ'nin 4.02'si 2025-06-15'te; years=1 ile window 2025-04-17
    # 2025-06-15 > 2025-04-17, yani hâlâ window içinde (1 yıl geriden sonra)
    # Test window'u daraltalım — 'years' param negatif olmamalı, ama 0 olursa vs.
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)   # daha sonraki bir tarih
    # years=0.5 yerine integer kullanmak zorundayız → years=1 olursa window başlangıcı
    # 2025-12-01 olur; 2025-06-15 < 2025-12-01 → False
    # Ama bizim helper int alıyor. Tam fonksiyonelliği test edelim:
    assert has_restatement_since(db, "XYZ", years=1, now=now) is False
