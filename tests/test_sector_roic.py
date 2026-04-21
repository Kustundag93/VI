"""vi.stats.sector_roic — sektör ROIC-WACC spread dağılımı testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db import SCHEMA_SQL
from vi.stats.sector_roic import (
    SectorRoicDistribution, compute_all_sector_roic_distributions,
    compute_sector_roic_distribution, suggest_spread_thresholds,
)


def _fresh_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_company(conn, ticker, sector, industry="Software"):
    conn.execute(
        """INSERT INTO companies (ticker, cik, gics_sector, damodaran_industry, status)
           VALUES (?, ?, ?, ?, 'active')""",
        (ticker, f"CIK_{ticker}", sector, industry),
    )


def _seed_roic(conn, ticker, year, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, 'roic_classical', ?, '2026-04-17')""",
        (ticker, year, value),
    )


def _seed_wacc(conn, industry, wacc, as_of="2026-01-01"):
    conn.execute(
        """INSERT INTO damodaran_datasets
           (as_of_date, dataset_name, industry_name, metric_name, metric_value)
           VALUES (?, 'wacc', ?, 'Cost of Capital', ?)""",
        (as_of, industry, wacc),
    )


# --- Empty / no data --------------------------------------------------------

def test_empty_sector():
    conn = _fresh_db()
    d = compute_sector_roic_distribution(conn, "Information Technology")
    assert isinstance(d, SectorRoicDistribution)
    assert d.n_companies == 0
    assert d.raw_spreads == []
    assert d.median_spread == 0.0
    assert d.pct_positive == 0.0


def test_missing_wacc_skipped():
    """WACC verisi yoksa şirket düşer."""
    conn = _fresh_db()
    _insert_company(conn, "A", "Information Technology", industry="Software")
    _seed_roic(conn, "A", 2023, 0.15)
    # WACC yok
    conn.commit()
    d = compute_sector_roic_distribution(conn, "Information Technology")
    assert d.n_companies == 0


def test_missing_roic_skipped():
    """ROIC verisi yoksa şirket düşer."""
    conn = _fresh_db()
    _insert_company(conn, "A", "Information Technology", industry="Software")
    _seed_wacc(conn, "Software", 0.08)
    # ROIC yok
    conn.commit()
    d = compute_sector_roic_distribution(conn, "Information Technology")
    assert d.n_companies == 0


# --- Single sector happy path -----------------------------------------------

def test_single_sector_basic():
    """3 şirket, spreads: +5%, +10%, -2%. Median = +5%, mean = +4.33%, p_positive = 66.7%."""
    conn = _fresh_db()
    _insert_company(conn, "A", "Information Technology")
    _insert_company(conn, "B", "Information Technology")
    _insert_company(conn, "C", "Information Technology")
    _seed_wacc(conn, "Software", 0.10)
    _seed_roic(conn, "A", 2023, 0.15)  # spread +5%
    _seed_roic(conn, "B", 2023, 0.20)  # spread +10%
    _seed_roic(conn, "C", 2023, 0.08)  # spread -2%
    conn.commit()

    d = compute_sector_roic_distribution(conn, "Information Technology")
    assert d.n_companies == 3
    assert d.median_spread == pytest.approx(0.05)
    assert d.mean_spread == pytest.approx(0.0433, abs=0.001)
    assert d.n_positive == 2
    assert d.pct_positive == pytest.approx(2 / 3)


def test_latest_year_picked():
    """Birden fazla fiscal year varsa en sonrası kullanılmalı."""
    conn = _fresh_db()
    _insert_company(conn, "A", "Information Technology")
    _seed_wacc(conn, "Software", 0.10)
    _seed_roic(conn, "A", 2021, 0.05)  # eski düşük
    _seed_roic(conn, "A", 2023, 0.20)  # en son
    conn.commit()

    d = compute_sector_roic_distribution(conn, "Information Technology")
    # Latest = 0.20 → spread = 0.10
    assert d.raw_spreads[0] == ("A", pytest.approx(0.10))


# --- All sectors ------------------------------------------------------------

def test_all_sectors_filters_small():
    conn = _fresh_db()
    # Tech: 5 şirket
    for i in range(5):
        t = f"T{i}"
        _insert_company(conn, t, "Information Technology")
        _seed_roic(conn, t, 2023, 0.15)
    _seed_wacc(conn, "Software", 0.10)
    # Energy: 2 şirket (min 5'in altında)
    for i in range(2):
        t = f"E{i}"
        _insert_company(conn, t, "Energy", industry="Oil")
        _seed_roic(conn, t, 2023, 0.08)
    _seed_wacc(conn, "Oil", 0.09)
    conn.commit()

    out = compute_all_sector_roic_distributions(conn, min_sector_size=5)
    assert "Information Technology" in out
    assert "Energy" not in out
    assert out["Information Technology"].n_companies == 5


# --- Threshold suggestion ---------------------------------------------------

def test_suggest_spread_thresholds_p25():
    conn = _fresh_db()
    # Spreads: -0.02, 0.0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.14, 0.16
    _seed_wacc(conn, "Software", 0.10)
    spreads_roic = [0.08, 0.10, 0.12, 0.14, 0.16, 0.18, 0.20, 0.22, 0.24, 0.26]
    for i, roic in enumerate(spreads_roic):
        t = f"T{i}"
        _insert_company(conn, t, "Information Technology")
        _seed_roic(conn, t, 2023, roic)
    conn.commit()

    dists = compute_all_sector_roic_distributions(conn, min_sector_size=5)
    thresholds = suggest_spread_thresholds(dists, percentile=0.25)
    # p25 of 10 evenly-spaced values [-0.02..0.16] = ~0.025
    assert thresholds["Information Technology"] == pytest.approx(0.025, abs=0.01)


def test_suggest_threshold_clamps_negative_to_zero():
    """Negatif spread threshold 0'a yuvarlanmalı."""
    conn = _fresh_db()
    # Tüm şirketler ROIC < WACC
    _seed_wacc(conn, "Oil", 0.10)
    for i in range(5):
        t = f"E{i}"
        _insert_company(conn, t, "Energy", industry="Oil")
        _seed_roic(conn, t, 2023, 0.05)  # spread = -5%
    conn.commit()

    dists = compute_all_sector_roic_distributions(conn, min_sector_size=5)
    thresholds = suggest_spread_thresholds(dists, percentile=0.25)
    # Raw p25 would be -5% but clamped to 0
    assert thresholds["Energy"] == 0.0


# --- Dataclass immutability --------------------------------------------------

def test_distribution_is_frozen():
    d = SectorRoicDistribution(
        sector="X", n_companies=0, raw_spreads=[],
        median_spread=0.0, mean_spread=0.0, std_spread=0.0,
        p10=0.0, p25=0.0, p50=0.0, p75=0.0, p90=0.0, n_positive=0,
    )
    with pytest.raises(Exception):
        d.n_companies = 99  # type: ignore[misc]
