"""Sistem sağlık kontrolü — scheduler durumu + veri tazeliği.

Tek komut cevaplayacağı sorular:
    - Zamanlayıcı task'ları kuruldu mu, ne zaman son çalıştı?
    - Hangi dataset bayat (stale)? Kaç gün geride?
    - Acil müdahale gerekli mi?

Exit codes:
    0 → her şey yolunda
    1 → en az bir dataset stale veya scheduler task eksik (dikkat)
    2 → kritik (FRED/SEC bağlantı yok gibi — henüz implement değil)

Kullanım:
    python scripts/health_check.py
    python scripts/health_check.py --quiet   # sadece problem varsa yazar
"""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect                      # noqa: E402
from vi.scheduler.freshness import get_data_freshness     # noqa: E402


_SCHED_TASK_NAMES = ("VI_Weekly", "VI_Daily", "VI_Damodaran")


def _check_scheduler() -> list[dict]:
    """Windows schtasks üzerinden her task'ın durumunu alır."""
    results: list[dict] = []
    for name in _SCHED_TASK_NAMES:
        try:
            out = subprocess.run(
                ["schtasks", "/Query", "/TN", name, "/FO", "LIST"],
                capture_output=True, text=True, timeout=10,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            results.append({"name": name, "registered": False,
                            "status": "schtasks not available", "next_run": None, "last_run": None})
            continue

        if out.returncode != 0:
            results.append({"name": name, "registered": False,
                            "status": "NOT REGISTERED", "next_run": None, "last_run": None})
            continue

        info = {"name": name, "registered": True}
        for line in out.stdout.splitlines():
            line = line.strip()
            if line.startswith("Status:"):
                info["status"] = line.split(":", 1)[1].strip()
            elif line.startswith("Next Run Time:"):
                info["next_run"] = line.split(":", 1)[1].strip()
            elif line.startswith("Last Run Time:"):
                info["last_run"] = line.split(":", 1)[1].strip()
        results.append(info)
    return results


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--quiet", action="store_true",
                   help="Sadece problem varsa çıktı üret")
    args = p.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    issues: list[str] = []

    # 1) Scheduler
    sched = _check_scheduler()
    if not args.quiet:
        print("=== Zamanlayıcı ===")
    for t in sched:
        if not t["registered"]:
            issues.append(f"{t['name']} NOT REGISTERED")
            print(f"  [HATA] {t['name']} kayıtlı değil — setup_schedule.ps1 çalıştır")
            continue
        if not args.quiet:
            nr = t.get("next_run") or "?"
            lr = t.get("last_run") or "never"
            print(f"  [OK  ] {t['name']:<15} status={t['status']:<8}  next={nr}  last={lr}")

    # 2) Veri tazeliği
    conn = connect()
    try:
        freshness = get_data_freshness(conn)
    finally:
        conn.close()

    if not args.quiet:
        print()
        print("=== Veri tazeliği ===")
    for name in sorted(freshness.keys()):
        f = freshness[name]
        age = f"{f.age_days:.1f}g" if f.age_days is not None else "never"
        tag = "STALE" if f.is_stale else "ok"
        if f.is_stale:
            issues.append(f"{name} stale ({age}, last={f.last_status})")
            print(f"  [STALE] {name:<15} age={age:<8} last_status={f.last_status}")
        elif not args.quiet:
            print(f"  [{tag:<5}] {name:<15} age={age:<8} last_status={f.last_status}")

    # 3) Özet
    if issues:
        print()
        print(f"=== {len(issues)} problem ===")
        for i in issues:
            print(f"  - {i}")
        return 1

    if not args.quiet:
        print()
        print("=== Tüm sistem yeşil ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
