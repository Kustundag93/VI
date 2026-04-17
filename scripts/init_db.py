"""SQLite şemasını oluşturur (idempotent).

Kullanım:
    uv run python scripts/init_db.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# src/ layout — kurulu olmasa bile doğrudan çalışabilsin
_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR, DB_PATH            # noqa: E402
from vi.db.connection import connect               # noqa: E402
from vi.db.schema import apply_migrations, apply_schema   # noqa: E402


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = connect()
    try:
        apply_schema(conn)
        applied = apply_migrations(conn)
        tables = [
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
        ]
    finally:
        conn.close()
    print(f"SQLite şema hazır: {DB_PATH}")
    print(f"Tablo sayısı: {len(tables)}")
    for t in tables:
        print(f"  - {t}")
    if applied:
        print(f"Migrasyon uygulandı: {', '.join(applied)}")


if __name__ == "__main__":
    main()
