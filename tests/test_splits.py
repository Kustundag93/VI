"""Stock splits tracking + share count adjustment testleri.

vi.splits: adjustment logic (cumulative factor, adjust_shares_series)
vi.collectors.yfinance_splits: fetcher-injected collector (ağ çağrısı yok)
"""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import sqlite3

import pandas as pd
import pytest

from vi.collectors.rate_limit import RateLimiter
from vi.collectors import yfinance_splits
from vi.splits import (
    adjust_shares_series,
    adjust_shares_value,
    cumulative_split_factor,
    get_adjusted_shares_series,
    get_splits,
    upsert_splits,
)


def _no_wait() -> RateLimiter:
    return RateLimiter(10.0, clock=lambda: 9e9, sleep=lambda _: None)


def _seed_fundamental(
    conn: sqlite3.Connection,
    ticker: str,
    fy: int,
    concept: str,
    value: float,
    period_end_date: str,
) -> None:
    conn.execute(
        """
        INSERT INTO fundamentals
            (ticker, concept, fiscal_year, fiscal_period, period_end_date,
             value, source_tag)
        VALUES (?, ?, ?, 'FY', ?, ?, 'test')
        """,
        (ticker, concept, fy, period_end_date, value),
    )
    conn.commit()


# ─────────────────────── upsert_splits ───────────────────────

def test_upsert_splits_writes_and_normalizes_ex_date():
    conn = _temp_db()
    n = upsert_splits(conn, "NVDA", [("2024-06-10", 10.0), ("2021-07-20", 4.0)])
    assert n == 2
    rows = get_splits(conn, "NVDA")
    # ex_date asc sıralı
    assert rows == [("2021-07-20", 4.0), ("2024-06-10", 10.0)]


def test_upsert_splits_skips_invalid_and_noop():
    conn = _temp_db()
    n = upsert_splits(conn, "XYZ", [
        ("2024-01-01", 1.0),      # no-op
        ("2024-02-01", 0.0),      # invalid
        ("2024-03-01", -2.0),     # invalid (reverse olsa bile ≤0 kabul edilmez)
        ("2024-04-01", 2.0),      # valid 2:1 split
    ])
    assert n == 1
    rows = get_splits(conn, "XYZ")
    assert rows == [("2024-04-01", 2.0)]


def test_upsert_splits_duplicate_updates():
    """Aynı (ticker, ex_date) INSERT OR REPLACE ile güncellenir."""
    conn = _temp_db()
    upsert_splits(conn, "FOO", [("2024-06-10", 10.0)])
    # ratio düzeltme simülasyonu
    upsert_splits(conn, "FOO", [("2024-06-10", 5.0)])
    rows = get_splits(conn, "FOO")
    assert rows == [("2024-06-10", 5.0)]


# ─────────────────────── cumulative_split_factor ───────────────────────

def test_cumulative_factor_no_splits_is_one():
    conn = _temp_db()
    assert cumulative_split_factor(conn, "UNKNOWN", "2020-12-31") == 1.0


def test_cumulative_factor_single_split_after_date():
    """NVDA 2024-06-10 10:1. 2023-12-31'deki ham sayı × 10 = bugünkü birim."""
    conn = _temp_db()
    upsert_splits(conn, "NVDA", [("2024-06-10", 10.0)])
    assert cumulative_split_factor(conn, "NVDA", "2023-12-31") == 10.0
    assert cumulative_split_factor(conn, "NVDA", "2024-12-31") == 1.0


def test_cumulative_factor_multiple_splits_compound():
    """NVDA 2021 4:1 + 2024 10:1 → 2020 öncesi factor 40x."""
    conn = _temp_db()
    upsert_splits(conn, "NVDA", [("2021-07-20", 4.0), ("2024-06-10", 10.0)])
    assert cumulative_split_factor(conn, "NVDA", "2020-12-31") == 40.0
    assert cumulative_split_factor(conn, "NVDA", "2022-12-31") == 10.0
    assert cumulative_split_factor(conn, "NVDA", "2025-12-31") == 1.0


def test_cumulative_factor_none_as_of():
    conn = _temp_db()
    upsert_splits(conn, "NVDA", [("2024-06-10", 10.0)])
    assert cumulative_split_factor(conn, "NVDA", None) == 1.0


def test_cumulative_factor_no_table_returns_one():
    """Migration uygulanmamış eski DB için defensive fallback."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    # stock_splits tablosu YOK
    assert cumulative_split_factor(conn, "NVDA", "2023-12-31") == 1.0


# ─────────────────────── adjust_shares_series ───────────────────────

def test_adjust_shares_series_no_splits_returns_raw():
    conn = _temp_db()
    _seed_fundamental(conn, "KO", 2020, "diluted_shares", 4_300_000_000, "2020-12-31")
    _seed_fundamental(conn, "KO", 2024, "diluted_shares", 4_300_000_000, "2024-12-31")
    raw = {2020: 4.3e9, 2024: 4.3e9}
    assert adjust_shares_series(conn, "KO", raw) == raw


def test_adjust_shares_series_nvda_style_10_to_1():
    """NVDA senaryosu: 2020: 620M ham → 2024 10:1 split sonrası 6.2B "bugünkü birim"."""
    conn = _temp_db()
    _seed_fundamental(conn, "NVDA", 2020, "diluted_shares", 620_000_000, "2021-01-31")
    _seed_fundamental(conn, "NVDA", 2024, "diluted_shares", 24_800_000_000, "2025-01-31")
    upsert_splits(conn, "NVDA", [("2024-06-10", 10.0)])

    raw = {2020: 620_000_000, 2024: 24_800_000_000}
    adjusted = adjust_shares_series(conn, "NVDA", raw)
    # 2020: period_end 2021-01-31 < 2024-06-10 → factor 10 → 6.2B
    assert adjusted[2020] == pytest.approx(6_200_000_000)
    # 2024: period_end 2025-01-31 > 2024-06-10 → factor 1.0
    assert adjusted[2024] == pytest.approx(24_800_000_000)


def test_adjust_shares_series_empty():
    conn = _temp_db()
    assert adjust_shares_series(conn, "X", {}) == {}


def test_adjust_shares_series_prefers_filed_date_over_period_end():
    """TSLA-style bug fix: SEC values already split-adjusted at filing time.

    Senaryo: TSLA FY2020 (period 2018-12-31) filed 2021-02-08. Value 853M
    post-2020-8:31 split'te (170M×5). Eğer period_end kullanırsak:
      2018-12-31 → hem 2020 hem 2022 split uygulanır → factor=15 → 12,795M (YANLIŞ)
    filed_date kullanırsak:
      2021-02-08 → sadece 2022 split → factor=3 → 2,559M (DOĞRU, real TSLA dilution)
    """
    conn = _temp_db()
    # FY2020: period 2018-12-31 filed 2021-02-08 (post 5:1, pre 3:1)
    conn.execute(
        """
        INSERT INTO fundamentals
            (ticker, concept, fiscal_year, fiscal_period, period_end_date,
             filed_date, value, source_tag)
        VALUES ('TSLA', 'diluted_shares', 2020, 'FY', '2018-12-31',
                '2021-02-08', 853000000, 'test')
        """
    )
    conn.commit()
    upsert_splits(conn, "TSLA", [
        ("2020-08-31", 5.0),
        ("2022-08-25", 3.0),
    ])

    adj = adjust_shares_series(conn, "TSLA", {2020: 853_000_000})
    # filed_date 2021-02-08 → splits after: only 2022-08-25 → factor 3
    assert adj[2020] == pytest.approx(2_559_000_000)


def test_adjust_shares_series_falls_back_to_period_end_when_no_filed_date():
    """filed_date NULL ise period_end_date kullanılır (backward compat)."""
    conn = _temp_db()
    _seed_fundamental(conn, "NVDA", 2020, "diluted_shares", 620_000_000, "2021-01-31")
    # filed_date intentionally NULL
    upsert_splits(conn, "NVDA", [("2024-06-10", 10.0)])

    adj = adjust_shares_series(conn, "NVDA", {2020: 620_000_000})
    # period_end 2021-01-31 < 2024-06-10 → factor 10
    assert adj[2020] == pytest.approx(6_200_000_000)


def test_adjust_shares_value_single_year():
    conn = _temp_db()
    _seed_fundamental(conn, "NVDA", 2020, "diluted_shares", 620_000_000, "2021-01-31")
    upsert_splits(conn, "NVDA", [("2024-06-10", 10.0)])
    assert adjust_shares_value(conn, "NVDA", 2020, 620_000_000) == pytest.approx(6.2e9)


def test_get_adjusted_shares_series_end_to_end():
    """Ham seri DB'de + splits DB'de → adjusted seri beklenen şekilde döner."""
    conn = _temp_db()
    _seed_fundamental(conn, "NVDA", 2019, "diluted_shares", 620_000_000, "2020-01-31")
    _seed_fundamental(conn, "NVDA", 2024, "diluted_shares", 24_800_000_000, "2025-01-31")
    upsert_splits(conn, "NVDA", [("2024-06-10", 10.0)])

    adj = get_adjusted_shares_series(conn, "NVDA")
    # YoY karşılaştırma doğru olmalı — her ikisi de ~6.2B mertebesinde
    assert adj[2019] == pytest.approx(6_200_000_000)
    assert adj[2024] == pytest.approx(24_800_000_000)
    # Pct change: (24.8 - 6.2) / 6.2 = +300% → NVDA gerçekten 5 yılda 4x hisse ekledi ama
    # +908% ham bug'ından çok daha makul gerçek dilüsyon.


# ─────────────────────── yfinance_splits collector ───────────────────────

def test_series_to_rows_from_pandas_series():
    idx = pd.DatetimeIndex(["2021-07-20", "2024-06-10"])
    series = pd.Series([4.0, 10.0], index=idx)
    rows = yfinance_splits._series_to_rows(series)
    assert rows == [("2021-07-20", 4.0), ("2024-06-10", 10.0)]


def test_series_to_rows_empty_series():
    assert yfinance_splits._series_to_rows(pd.Series(dtype=float)) == []
    assert yfinance_splits._series_to_rows(None) == []


def test_series_to_rows_filters_invalid():
    idx = pd.DatetimeIndex(["2020-01-01", "2021-01-01", "2022-01-01"])
    series = pd.Series([1.0, 0.0, 2.0], index=idx)  # no-op, invalid, valid
    rows = yfinance_splits._series_to_rows(series)
    assert rows == [("2022-01-01", 2.0)]


def test_collect_ticker_writes_to_db():
    conn = _temp_db()

    def fake_fetcher(ticker: str) -> pd.Series:
        assert ticker == "NVDA"
        return pd.Series(
            [4.0, 10.0],
            index=pd.DatetimeIndex(["2021-07-20", "2024-06-10"]),
        )

    n = yfinance_splits.collect_ticker(
        "NVDA", conn, fetcher=fake_fetcher, rate_limiter=_no_wait(),
    )
    assert n == 2
    assert get_splits(conn, "NVDA") == [("2021-07-20", 4.0), ("2024-06-10", 10.0)]


def test_collect_ticker_no_splits_returns_zero():
    conn = _temp_db()

    def fake_fetcher(ticker: str) -> pd.Series:
        return pd.Series(dtype=float)

    n = yfinance_splits.collect_ticker(
        "KO", conn, fetcher=fake_fetcher, rate_limiter=_no_wait(),
    )
    assert n == 0
    assert get_splits(conn, "KO") == []


def test_collect_all_continues_on_error():
    conn = _temp_db()
    call_count = {"n": 0}

    def flaky_fetcher(ticker: str) -> pd.Series:
        call_count["n"] += 1
        if ticker == "BAD":
            raise RuntimeError("yfinance hiccup")
        return pd.Series(
            [2.0], index=pd.DatetimeIndex(["2024-01-01"]),
        )

    results = yfinance_splits.collect_all(
        conn, ["AAPL", "BAD", "TSLA"],
        fetcher=flaky_fetcher, rate_limiter=_no_wait(),
    )
    assert results["AAPL"] == 1
    assert results["BAD"] == -1
    assert results["TSLA"] == 1
    assert call_count["n"] == 3


# ─────────────────────── moat.get_share_count_change integration ──────

def test_get_share_count_change_uses_split_adjusted():
    """Integration: NVDA-stili split → get_share_count_change sağlıklı dönmeli."""
    from vi.moat import get_share_count_change

    conn = _temp_db()
    # 2019: 620M ham, 2024: 24.8B ham (10:1 split olduktan sonra filed)
    _seed_fundamental(conn, "NVDA", 2019, "diluted_shares", 620_000_000, "2020-01-31")
    _seed_fundamental(conn, "NVDA", 2020, "diluted_shares", 620_000_000, "2021-01-31")
    _seed_fundamental(conn, "NVDA", 2021, "diluted_shares", 620_000_000, "2022-01-31")
    _seed_fundamental(conn, "NVDA", 2022, "diluted_shares", 620_000_000, "2023-01-31")
    _seed_fundamental(conn, "NVDA", 2023, "diluted_shares", 620_000_000, "2024-01-31")
    _seed_fundamental(conn, "NVDA", 2024, "diluted_shares", 6_200_000_000, "2025-01-31")
    upsert_splits(conn, "NVDA", [("2024-06-10", 10.0)])

    r = get_share_count_change(conn, "NVDA", n_years=6)
    # Tüm yıllar adjusted birimle 6.2B → pct_change ≈ 0 (no dilution)
    assert r["pct_change"] == pytest.approx(0.0, abs=1e-9)
    assert r["annualized_pct"] == pytest.approx(0.0, abs=1e-9)


def test_get_share_count_change_without_splits_unchanged():
    """Splits tablosu boşsa davranış eski raw davranışla aynı — regresyon yok."""
    from vi.moat import get_share_count_change

    conn = _temp_db()
    _seed_fundamental(conn, "KO", 2020, "diluted_shares", 4_300_000_000, "2020-12-31")
    _seed_fundamental(conn, "KO", 2024, "diluted_shares", 4_305_000_000, "2024-12-31")

    r = get_share_count_change(conn, "KO", n_years=5)
    # ~0.12% dilution
    assert r["pct_change"] == pytest.approx(0.001162, rel=1e-3)
