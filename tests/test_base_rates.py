"""vi.stats.base_rates — dağılım hesabı ve edge case'ler."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from vi.db import SCHEMA_SQL
from vi.stats.base_rates import (
    EventBaseRate, compute_5_02_base_rate, compute_5_02_base_rate_by_sector,
    compute_5_02_base_rate_by_size, compute_auditor_change_base_rate,
    compute_restatement_base_rate,
)


NOW = datetime(2026, 4, 18, tzinfo=timezone.utc)


def _fresh_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_company(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, cik, gics_sector, status)
           VALUES (?, ?, ?, 'active')""",
        (ticker, f"CIK_{ticker}", sector),
    )


def _insert_event(conn, ticker, filing_date, items="5.02", form="8-K"):
    conn.execute(
        """INSERT OR IGNORE INTO sec_events
           (cik, ticker, filing_date, form, items, accession_number)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (f"CIK_{ticker}", ticker, filing_date, form, items,
         f"{ticker}-{filing_date}-{items}"),
    )


# --- Empty universe ---------------------------------------------------------

def test_base_rate_empty_universe():
    conn = _fresh_db()
    r = compute_5_02_base_rate(conn, window_years=2, now=NOW)
    assert isinstance(r, EventBaseRate)
    assert r.n_companies == 0
    assert r.distribution == {}
    assert r.median == 0.0
    assert r.p95 == 0.0


# --- Single company, no events ---------------------------------------------

def test_base_rate_all_zero():
    conn = _fresh_db()
    for t in ("A", "B", "C", "D", "E"):
        _insert_company(conn, t)
    conn.commit()
    r = compute_5_02_base_rate(conn, window_years=2, now=NOW)
    assert r.n_companies == 5
    assert r.distribution == {0: 5}
    assert r.median == 0
    assert r.total_events == 0


# --- Known distribution -----------------------------------------------------

def test_base_rate_known_distribution():
    """10 şirket: 0,0,1,2,3,4,5,6,7,10 event."""
    conn = _fresh_db()
    for i, n_events in enumerate([0, 0, 1, 2, 3, 4, 5, 6, 7, 10]):
        t = f"T{i}"
        _insert_company(conn, t)
        for k in range(n_events):
            _insert_event(conn, t, f"2025-{(k % 12) + 1:02d}-01")
    conn.commit()

    r = compute_5_02_base_rate(conn, window_years=2, now=NOW)
    assert r.n_companies == 10
    assert r.total_events == 0 + 0 + 1 + 2 + 3 + 4 + 5 + 6 + 7 + 10
    assert r.max_count == 10
    # Median of [0,0,1,2,3,4,5,6,7,10] = avg(3,4) = 3.5
    assert r.median == pytest.approx(3.5)
    # p90 linear-interp: idx=0.9*9=8.1 → between 7 (idx 8) and 10 (idx 9) → 7.3
    assert r.p90 == pytest.approx(7.3, abs=0.1)


# --- Window filter ----------------------------------------------------------

def test_base_rate_window_filter():
    """Window dışındaki event'ler sayılmaz."""
    conn = _fresh_db()
    _insert_company(conn, "A")
    _insert_event(conn, "A", "2025-06-01")  # in 2y window
    _insert_event(conn, "A", "2020-01-01")  # outside
    conn.commit()

    r = compute_5_02_base_rate(conn, window_years=2, now=NOW)
    assert r.distribution == {1: 1}
    assert r.total_events == 1


# --- Sector filter ----------------------------------------------------------

def test_base_rate_by_sector():
    conn = _fresh_db()
    # Tech: 3 şirket
    for t in ("T1", "T2", "T3"):
        _insert_company(conn, t, sector="Information Technology")
        _insert_event(conn, t, "2025-06-01")
    # HC: 4 şirket
    for t in ("H1", "H2", "H3", "H4"):
        _insert_company(conn, t, sector="Health Care")
    _insert_event(conn, "H1", "2025-06-01")
    _insert_event(conn, "H1", "2025-07-01")
    conn.commit()

    by_sec = compute_5_02_base_rate_by_sector(conn, window_years=2, now=NOW,
                                              min_sector_size=2)
    assert "Information Technology" in by_sec
    assert "Health Care" in by_sec
    tech = by_sec["Information Technology"]
    assert tech.n_companies == 3
    assert tech.total_events == 3
    hc = by_sec["Health Care"]
    assert hc.n_companies == 4
    assert hc.total_events == 2
    assert hc.max_count == 2  # H1


def test_base_rate_by_sector_filters_small():
    """min_sector_size altındakiler atlanır."""
    conn = _fresh_db()
    _insert_company(conn, "X", sector="Materials")  # N=1
    conn.commit()
    by_sec = compute_5_02_base_rate_by_sector(conn, window_years=2, now=NOW,
                                              min_sector_size=5)
    assert "Materials" not in by_sec


# --- Restatement + auditor --------------------------------------------------

def test_restatement_rare_distribution():
    """4.02 restatement nadirdir — dağılımı küçük sayılardan oluşur."""
    conn = _fresh_db()
    for t in ("A", "B", "C"):
        _insert_company(conn, t)
    _insert_event(conn, "A", "2025-06-01", items="4.02")
    conn.commit()

    r = compute_restatement_base_rate(conn, window_years=2, now=NOW)
    assert r.event_type == "4.02"
    assert r.distribution == {0: 2, 1: 1}
    assert r.max_count == 1


def test_auditor_change_distribution():
    conn = _fresh_db()
    for t in ("A", "B"):
        _insert_company(conn, t)
    _insert_event(conn, "A", "2025-06-01", items="4.01")
    conn.commit()

    r = compute_auditor_change_base_rate(conn, window_years=2, now=NOW)
    assert r.event_type == "4.01"
    assert r.distribution == {0: 1, 1: 1}


# --- Form filtering (non 8-K excluded) --------------------------------------

def test_base_rate_only_8k():
    """10-K'da 'Item 5.02' string'i geçse bile sayılmaz — form='8-K' şart."""
    conn = _fresh_db()
    _insert_company(conn, "A")
    _insert_event(conn, "A", "2025-06-01", items="5.02", form="10-K")  # not 8-K
    _insert_event(conn, "A", "2025-07-01", items="5.02", form="8-K")
    conn.commit()

    r = compute_5_02_base_rate(conn, window_years=2, now=NOW)
    assert r.distribution == {1: 1}


# --- Percentile calculation sanity ------------------------------------------

def test_percentile_linear_interpolation():
    """Linear-interp: [1,2,3,4,5] için p50=3, p90=4.6 (idx=3.6 → 3+0.6*2)."""
    from vi.stats.base_rates import _percentile
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert _percentile(vals, 0.50) == 3.0
    assert _percentile(vals, 0.25) == 2.0
    assert _percentile(vals, 0.90) == pytest.approx(4.6, abs=0.01)
    assert _percentile(vals, 0.0) == 1.0
    assert _percentile(vals, 1.0) == 5.0
    assert _percentile([], 0.50) == 0.0


# --- mcap quartile uses trade_date column ----------------------------------

def test_base_rate_by_size_no_prices_gracefully():
    """Prices tablosu boş → tüm şirketler Q0 (unknown)."""
    conn = _fresh_db()
    for t in ("A", "B", "C"):
        _insert_company(conn, t)
    conn.commit()

    by_sz = compute_5_02_base_rate_by_size(conn, window_years=2, now=NOW)
    # Prices yok → hepsi unknown
    assert "Q0_unknown" in by_sz
    assert by_sz["Q0_unknown"].n_companies == 3
