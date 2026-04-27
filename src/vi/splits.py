"""Stock split tracking ve share count adjustment.

SEC EDGAR companyfacts API'sinden gelen historical diluted share counts
split-adjusted DEĞİLDİR. Örnek: NVIDIA 10-for-1 bölünmesi (2024-06-10)
öncesi 2.5B hisse vardı, sonrası 25B. SEC "2023: 2.5B, 2024: 25B" döner.
Bu ham seriyle yapılan YoY karşılaştırması "+%900 dilution" der — yanlış.

Bu modül splits tablosundaki ex_date + ratio verisini kullanarak raw
share count'ları "bugünkü birim"e normalize eder. Prensip:

    period_end_date sonrası her split'in cumulative çarpımı = factor
    adjusted_shares = raw_shares × factor

Bu sayede:
  • 2019-FY NVDA 2.5B × 10 (2024 split'i) = 25B "bugünün birimi"
  • 2024-FY NVDA 25B × 1 (sonra split yok) = 25B
  • YoY karşılaştırma: 25B vs 25B → dilution yok (doğru)

Split'leri olmayan ticker için factor = 1.0 (no-op). Splits tablosu boşsa
tüm sistem eski davranışa eşdeğer kalır.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timezone
from typing import Iterable, Optional

log = logging.getLogger(__name__)


# ─────────────────────────── persistence ──────────────────────────

def upsert_splits(
    conn: sqlite3.Connection,
    ticker: str,
    rows: Iterable[tuple[str, float]],
    *,
    source: str = "yfinance",
) -> int:
    """(ex_date, ratio) tuple'ları stock_splits tablosuna yaz.

    ex_date: 'YYYY-MM-DD' ISO string.
    ratio: pozitif float. 1.0 veya ≤0 değerler skip edilir (defensive).
    Duplicate (ticker, ex_date) INSERT OR REPLACE ile güncellenir.
    """
    ticker = ticker.upper()
    valid: list[tuple[str, str, float]] = []
    for ex_date, ratio in rows:
        try:
            r = float(ratio)
        except (TypeError, ValueError):
            continue
        if r <= 0.0 or r == 1.0:
            continue  # no-op split skip
        # ex_date'i ISO'ya normalize et
        if isinstance(ex_date, (datetime, date)):
            d = ex_date.strftime("%Y-%m-%d") if hasattr(ex_date, "strftime") else str(ex_date)[:10]
        else:
            d = str(ex_date)[:10]
        valid.append((ticker, d, r))

    if not valid:
        return 0

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.executemany(
        """
        INSERT OR REPLACE INTO stock_splits
            (ticker, ex_date, ratio, source, fetched_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        [(t, d, r, source, now) for (t, d, r) in valid],
    )
    return len(valid)


def get_splits(
    conn: sqlite3.Connection, ticker: str,
) -> list[tuple[str, float]]:
    """Ticker için [(ex_date, ratio), ...] sıralı liste (ex_date asc)."""
    rows = conn.execute(
        "SELECT ex_date, ratio FROM stock_splits WHERE ticker = ? ORDER BY ex_date",
        (ticker.upper(),),
    ).fetchall()
    return [(r["ex_date"], float(r["ratio"])) for r in rows]


# ─────────────────────────── adjustment ──────────────────────────

def cumulative_split_factor(
    conn: sqlite3.Connection,
    ticker: str,
    as_of: Optional[str],
) -> float:
    """Verilen tarihte raw olan share count'u bugünkü birime çevirmek için çarpan.

    Args:
        as_of: 'YYYY-MM-DD' tarihi. O tarihten SONRA yapılan split'lerin ratio
               çarpımını döndürür. None → 1.0 (no-op).

    Örnek (NVDA 10:1 split 2024-06-10):
      - as_of='2023-12-31' → factor=10.0 (o tarihten sonra 1 split var, 10.0)
      - as_of='2024-12-31' → factor=1.0  (o tarihten sonra split yok)
      - ticker split'i yoksa → factor=1.0
    """
    if not as_of:
        return 1.0
    try:
        rows = conn.execute(
            """
            SELECT ratio FROM stock_splits
            WHERE ticker = ? AND ex_date > ?
            """,
            (ticker.upper(), as_of),
        ).fetchall()
    except sqlite3.OperationalError:
        # Tablo yok (eski DB migrate edilmemiş) → no-op.
        return 1.0
    factor = 1.0
    for r in rows:
        factor *= float(r["ratio"])
    return factor


def _anchor_date_by_fy(
    conn: sqlite3.Connection, ticker: str, concept: str = "diluted_shares",
) -> dict[int, str]:
    """{fiscal_year: anchor_date_iso} — split adjustment için referans tarih.

    Anchor date önceliği:
      1) filed_date (10-K/10-Q dosyalama tarihi) — en doğrusu. SEC'e filed
         değer o tarihte geçerli split-basis'indedir; sonraki split'ler
         adjust edilmelidir.
      2) period_end_date — filed_date yoksa fallback.
      3) '{fiscal_year}-12-31' — hiçbiri yoksa son çare.

    NEDEN filed_date: SEC companyfacts API aynı (fy, period)'i birden fazla
    filing'de farklı unit basis'iyle döndürür. Resolver genelde en son
    filing'i seçer; o filing filed_date'te geçerli split-basis'indedir.
    Örn. TSLA FY2020 period=2018-12-31 filed=2021-02-08: value 853M (post
    2020-08-31 5:1 split; original 170M×5). Split adjustment için SADECE
    filed_date sonrası split'ler uygulanmalı → 2022-08-25 3:1 → factor=3.
    Period_end_date kullanırsak (2018-12-31) → 2020+2022 split ikisi de
    uygulanır → factor=15 → over-adjust.
    """
    rows = conn.execute(
        """
        SELECT fiscal_year, period_end_date, filed_date FROM fundamentals
        WHERE ticker = ? AND concept = ? AND fiscal_period = 'FY'
        """,
        (ticker.upper(), concept),
    ).fetchall()
    out: dict[int, str] = {}
    for r in rows:
        fy = int(r["fiscal_year"])
        fd = r["filed_date"] if "filed_date" in r.keys() else None
        ped = r["period_end_date"]
        if fd:
            out[fy] = str(fd)[:10]
        elif ped:
            out[fy] = str(ped)[:10]
        else:
            out[fy] = f"{fy}-12-31"
    return out


def adjust_shares_series(
    conn: sqlite3.Connection,
    ticker: str,
    raw_series: dict[int, float],
) -> dict[int, float]:
    """Raw {fiscal_year: shares} dict'ini split-adjusted dict'e çevirir.

    Her FY için anchor = filed_date (varsa) / period_end_date / fallback.
    Factor = anchor'dan SONRA yapılan split'lerin ratio çarpımı. Latest
    yılın anchor'ı genelde "son 1-2 ay" olduğu için factor=1.0.

    Args:
        raw_series: get_concept_series(conn, ticker, "diluted_shares") çıktısı.
    """
    if not raw_series:
        return {}
    anchor_map = _anchor_date_by_fy(conn, ticker, "diluted_shares")
    adjusted: dict[int, float] = {}
    for fy, val in raw_series.items():
        as_of = anchor_map.get(fy, f"{fy}-12-31")
        f = cumulative_split_factor(conn, ticker, as_of)
        adjusted[fy] = val * f
    return adjusted


def adjust_shares_value(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
    raw_value: float,
) -> float:
    """Tek bir (fy, raw_shares) değerini split-adjusted olarak döndür."""
    anchor_map = _anchor_date_by_fy(conn, ticker, "diluted_shares")
    as_of = anchor_map.get(fiscal_year, f"{fiscal_year}-12-31")
    f = cumulative_split_factor(conn, ticker, as_of)
    return raw_value * f


def get_adjusted_shares_series(
    conn: sqlite3.Connection,
    ticker: str,
) -> dict[int, float]:
    """Ticker için split-adjusted diluted_shares serisi.

    fundamentals tablosundan ham diluted_shares serisini çeker, splits
    geçmişine göre adjust eder.
    """
    rows = conn.execute(
        """SELECT fiscal_year, value FROM fundamentals
           WHERE ticker = ? AND concept = 'diluted_shares' AND fiscal_period = 'FY'
           ORDER BY fiscal_year""",
        (ticker.upper(),),
    ).fetchall()
    raw = {int(r[0]): float(r[1]) for r in rows if r[1] is not None}
    return adjust_shares_series(conn, ticker, raw)
