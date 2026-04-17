"""Schema migration testleri — ALTER TABLE idempotency."""
from __future__ import annotations

import sqlite3

from vi.db.schema import (
    SCHEMA_SQL, _column_exists, apply_migrations, apply_schema,
)


def _old_fundamentals_schema() -> str:
    """filed_date eklemeden önceki şema (eski DB'leri simüle eder)."""
    return """
    CREATE TABLE IF NOT EXISTS fundamentals (
        ticker TEXT,
        concept TEXT,
        fiscal_year INTEGER,
        fiscal_period TEXT,
        period_end_date DATE,
        value REAL,
        source_tag TEXT,
        filing_accession TEXT,
        last_refreshed DATETIME,
        PRIMARY KEY (ticker, concept, fiscal_year, fiscal_period)
    );
    """


def test_apply_migrations_adds_missing_column():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_old_fundamentals_schema())

    assert _column_exists(conn, "fundamentals", "filed_date") is False
    applied = apply_migrations(conn)
    assert "fundamentals.filed_date" in applied
    assert _column_exists(conn, "fundamentals", "filed_date") is True


def test_apply_migrations_idempotent():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_old_fundamentals_schema())

    first = apply_migrations(conn)
    second = apply_migrations(conn)
    # İlk koşuş ekler, ikinci koşuş idle
    assert "fundamentals.filed_date" in first
    assert second == []


def test_apply_migrations_skips_missing_table():
    """Tablo yoksa ALTER fırlatmaz."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    # Hiçbir tablo oluşturmadık
    applied = apply_migrations(conn)
    # fundamentals tablosu olmadığı için migration skip olur, hata yok
    assert applied == []


def test_apply_schema_is_superset():
    """apply_schema hem CREATE TABLE hem migration'ı uygular (fresh DB)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    apply_schema(conn)
    # Yeni DB doğrudan filed_date'li şemayı alır
    assert _column_exists(conn, "fundamentals", "filed_date")


def test_apply_schema_migrates_existing_db():
    """Eski şemalı mevcut DB + apply_schema → kolon eklenir, veri kaybolmaz."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_old_fundamentals_schema())
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES ('OLD', 'revenue', 2020, 'FY', '2020-12-31', 100, 'x', NULL, '2026-04-17')"""
    )
    conn.commit()

    apply_schema(conn)

    # Kolon eklendi
    assert _column_exists(conn, "fundamentals", "filed_date")
    # Eski veri korundu
    row = conn.execute(
        "SELECT value, filed_date FROM fundamentals WHERE ticker='OLD'"
    ).fetchone()
    assert row["value"] == 100
    assert row["filed_date"] is None   # NULL, yani fallback PIT kullanılır
