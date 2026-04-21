"""Catalyst — Layer 2d: değer realizasyon mekanizması (spec Philosophy).

Her long thesis 12-36 ay içinde fiyat-değer gap'ini kapatacak somut bir
katalist içerir. Catalyst yoksa agent pozisyon AÇMAZ.

Kabul edilen 7 catalyst türü:
  earnings_normalization, spinoff_restructuring, capital_allocation_change,
  regulation_change, management_change, asset_monetization, secular_trend_shift

Status geçişleri: active → realized | invalidated | extended
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

CATALYST_TYPES: tuple[str, ...] = (
    "earnings_normalization",
    "spinoff_restructuring",
    "capital_allocation_change",
    "regulation_change",
    "management_change",
    "asset_monetization",
    "secular_trend_shift",
)

STATUSES: tuple[str, ...] = ("active", "realized", "invalidated", "extended")

_MIN_TIMELINE_MONTHS: int = 1
_MAX_TIMELINE_MONTHS: int = 60  # spec 12-36 önerisi, esnek sınır


@dataclass
class Catalyst:
    ticker: str
    catalyst_type: str
    description: str
    expected_timeline_months: int
    value_realization_mechanism: str
    probability: float                 # 0-1
    invalidation_conditions: str
    created_date: str                  # ISO yyyy-mm-dd
    status: str = "active"
    assessed_by: str = "claude_code"
    resolved_date: Optional[str] = None
    outcome_notes: Optional[str] = None
    catalyst_id: Optional[int] = None  # DB autoincrement

    def __post_init__(self) -> None:
        if not self.ticker:
            raise ValueError("ticker zorunlu")
        self.ticker = self.ticker.upper()
        if self.catalyst_type not in CATALYST_TYPES:
            raise ValueError(
                f"catalyst_type must be one of {CATALYST_TYPES}, got {self.catalyst_type!r}"
            )
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}, got {self.status!r}")
        if not (_MIN_TIMELINE_MONTHS <= self.expected_timeline_months <= _MAX_TIMELINE_MONTHS):
            raise ValueError(
                f"expected_timeline_months must be {_MIN_TIMELINE_MONTHS}-{_MAX_TIMELINE_MONTHS}, "
                f"got {self.expected_timeline_months}"
            )
        if not (0.0 <= self.probability <= 1.0):
            raise ValueError(f"probability must be 0-1, got {self.probability}")
        if not self.description.strip():
            raise ValueError("description boş olamaz")
        if not self.value_realization_mechanism.strip():
            raise ValueError("value_realization_mechanism boş olamaz")
        if not self.invalidation_conditions.strip():
            raise ValueError("invalidation_conditions boş olamaz")
        if self.status in ("realized", "invalidated") and not self.resolved_date:
            raise ValueError(f"status={self.status!r} için resolved_date gereklidir")


def save_catalyst(
    conn: sqlite3.Connection, c: Catalyst, *, commit: bool = True,
) -> int:
    """Yeni catalyst INSERT veya mevcut catalyst_id varsa UPDATE. catalyst_id döner."""
    if c.catalyst_id is None:
        cur = conn.execute(
            """INSERT INTO catalysts
                (ticker, catalyst_type, description, expected_timeline_months,
                 value_realization_mechanism, probability, invalidation_conditions,
                 status, created_date, resolved_date, outcome_notes, assessed_by)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                c.ticker, c.catalyst_type, c.description, c.expected_timeline_months,
                c.value_realization_mechanism, c.probability, c.invalidation_conditions,
                c.status, c.created_date, c.resolved_date, c.outcome_notes, c.assessed_by,
            ),
        )
        c.catalyst_id = cur.lastrowid
    else:
        conn.execute(
            """UPDATE catalysts
               SET ticker = ?, catalyst_type = ?, description = ?,
                   expected_timeline_months = ?, value_realization_mechanism = ?,
                   probability = ?, invalidation_conditions = ?,
                   status = ?, created_date = ?,
                   resolved_date = ?, outcome_notes = ?, assessed_by = ?
               WHERE catalyst_id = ?""",
            (
                c.ticker, c.catalyst_type, c.description, c.expected_timeline_months,
                c.value_realization_mechanism, c.probability, c.invalidation_conditions,
                c.status, c.created_date, c.resolved_date, c.outcome_notes, c.assessed_by,
                c.catalyst_id,
            ),
        )
    if commit:
        conn.commit()
    return c.catalyst_id  # type: ignore[return-value]


def _row_to_catalyst(row) -> Catalyst:
    return Catalyst(
        catalyst_id=row["catalyst_id"],
        ticker=row["ticker"],
        catalyst_type=row["catalyst_type"],
        description=row["description"] or "",
        expected_timeline_months=int(row["expected_timeline_months"]),
        value_realization_mechanism=row["value_realization_mechanism"] or "",
        probability=float(row["probability"]) if row["probability"] is not None else 0.0,
        invalidation_conditions=row["invalidation_conditions"] or "",
        status=row["status"] or "active",
        created_date=row["created_date"],
        resolved_date=row["resolved_date"],
        outcome_notes=row["outcome_notes"],
        assessed_by=row["assessed_by"] or "",
    )


def get_catalyst(conn: sqlite3.Connection, catalyst_id: int) -> Optional[Catalyst]:
    row = conn.execute(
        "SELECT * FROM catalysts WHERE catalyst_id = ?", (catalyst_id,),
    ).fetchone()
    return _row_to_catalyst(row) if row else None


def get_catalysts_for_ticker(
    conn: sqlite3.Connection, ticker: str, *, status: Optional[str] = None,
) -> list[Catalyst]:
    sql = "SELECT * FROM catalysts WHERE ticker = ?"
    params: list = [ticker.upper()]
    if status:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY created_date DESC, catalyst_id DESC"
    return [_row_to_catalyst(r) for r in conn.execute(sql, params).fetchall()]


def get_active_catalysts(
    conn: sqlite3.Connection, ticker: Optional[str] = None,
) -> list[Catalyst]:
    sql = "SELECT * FROM catalysts WHERE status IN ('active', 'extended')"
    params: list = []
    if ticker is not None:
        sql += " AND ticker = ?"
        params.append(ticker.upper())
    sql += " ORDER BY ticker, created_date DESC"
    return [_row_to_catalyst(r) for r in conn.execute(sql, params).fetchall()]


# ─────────── Ders 6: Hiyerarşik catalyst (Klarman + Buffett sentezi) ──────
# Klarman "catalyst gerekli" kuralı tüm universe'e uygulanırsa Buffett'ın
# wide-moat compounder'ları blok olur (MSFT, KO, AAPL). Literatür iki okul
# gösteriyor:
#   - Klarman (special situations): catalyst = değer realizasyonu olayı. Zorunlu.
#   - Buffett/Sleep (compounder): "time is catalyst" — wide moat + yüksek ROIC
#     reinvestment kendisi zaten catalyst. Explicit şart değil.
#
# Bizim kural: moat tier'a göre hiyerarşik.

# Capital allocation signal encoding (company_metrics 'incremental_roic_signal'):
#   2.0 = capital_returning_compounder   (AAPL sınıfı)
#   1.0 = capital_light_compounder       (V/MA sınıfı)
#   0.0 = normal
#  -1.0 = shrinking_unprofitable         (implicit catalyst VERILMEZ)


def _latest_compounder_signal(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[float]:
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = 'incremental_roic_signal'
           ORDER BY fiscal_year DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return float(row[0])


def has_implicit_compounder_catalyst(
    conn: sqlite3.Connection, ticker: str, moat_tier: Optional[str],
) -> tuple[bool, str]:
    """Buffett-Sleep ekolü: wide moat compounder için "time is catalyst".

    Kurallar:
      - wide moat + (capital-returning OR capital-light OR normal) → implicit OK
      - wide moat + shrinking_unprofitable → REDDEDİLİR (bozuk compounder)
      - medium moat + capital-returning (AAPL sınıfı en güçlü signal) → implicit OK
      - narrow / none → implicit YOK (explicit Klarman catalyst şart)

    Döner: (has_implicit, description)
    """
    if moat_tier == "wide":
        signal = _latest_compounder_signal(conn, ticker)
        if signal == -1.0:   # shrinking_unprofitable
            return False, "wide moat ama shrinking_unprofitable — compounder bozuk"
        if signal == 2.0:
            return True, "wide moat + capital-returning (Buffett sınıfı compounder)"
        if signal == 1.5:
            return True, "wide moat + reinvestment compounder (MSFT/AMZN tipi, high ROIC reinvestment)"
        if signal == 1.0:
            return True, "wide moat + capital-light (See's Candies sınıfı)"
        # signal None veya 0.0 → wide moat tek başına Buffett'a göre yeterli
        return True, "wide moat (Buffett: 'time is catalyst')"

    if moat_tier == "medium":
        signal = _latest_compounder_signal(conn, ticker)
        if signal in (2.0, 1.5):
            label = "capital-returning" if signal == 2.0 else "reinvestment compounder"
            return True, f"medium moat + {label} (güçlü compounder signal)"
        # Medium moat tek başına yetmiyor — güçlü compounder signal gerekli
        return False, "medium moat için explicit catalyst veya güçlü compounder signal gerekli"

    # narrow / none: Klarman logic — explicit catalyst şart
    return False, f"moat tier '{moat_tier}' için explicit catalyst gerekli (Klarman)"


def has_valid_catalyst(
    conn: sqlite3.Connection, ticker: str, moat_tier: Optional[str],
) -> tuple[bool, str, str]:
    """Catalyst hiyerarşisi — explicit (Klarman) > implicit (Buffett).

    Döner: (has_catalyst, catalyst_type, explanation)
      catalyst_type: 'explicit' | 'compounder_implicit' | 'none'
    """
    # 1. Explicit catalyst (Klarman style) — varsa her zaman geçer
    explicit = get_active_catalysts(conn, ticker)
    if explicit:
        desc = ", ".join(
            f"{c.catalyst_type}({c.expected_timeline_months}mo, p={c.probability:.0%})"
            for c in explicit
        )
        return True, "explicit", f"{len(explicit)} aktif catalyst: {desc}"

    # 2. Implicit compounder catalyst (Buffett style) — moat tier'a göre
    has_implicit, reason = has_implicit_compounder_catalyst(conn, ticker, moat_tier)
    if has_implicit:
        return True, "compounder_implicit", reason

    # 3. Catalyst yok — explicit gerekli ama yok
    return False, "none", reason


def update_catalyst_status(
    conn: sqlite3.Connection,
    catalyst_id: int,
    new_status: str,
    *,
    resolved_date: Optional[str] = None,
    outcome_notes: Optional[str] = None,
    commit: bool = True,
) -> None:
    if new_status not in STATUSES:
        raise ValueError(f"new_status must be one of {STATUSES}")
    if new_status in ("realized", "invalidated") and not resolved_date:
        raise ValueError(f"status={new_status!r} için resolved_date gerekli")
    conn.execute(
        """UPDATE catalysts
           SET status = ?, resolved_date = ?, outcome_notes = COALESCE(?, outcome_notes)
           WHERE catalyst_id = ?""",
        (new_status, resolved_date, outcome_notes, catalyst_id),
    )
    if commit:
        conn.commit()
