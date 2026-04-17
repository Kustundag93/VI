"""Scheduled job runner.

Kullanım:
    python scripts/run_scheduled.py <job>

Job'lar (spec Bölüm 11.1):
    daily       — FRED + yfinance (her gün 09:00 UTC)
    weekly      — universe + companyfacts + sec_events + metrics (Pazartesi 06:00 UTC)
    damodaran   — 15 Ocak 06:00 UTC full refresh
    metrics     — company_metrics yeniden hesapla (manuel)

Cron örnekleri (Linux/WSL):
    0  9 * * *   cd /path/to/VI && .venv/bin/python scripts/run_scheduled.py daily
    0  6 * * 1   cd /path/to/VI && .venv/bin/python scripts/run_scheduled.py weekly
    0  6 15 1 *  cd /path/to/VI && .venv/bin/python scripts/run_scheduled.py damodaran

Windows Task Scheduler örneği (schtasks):
    schtasks /Create /TN "VI_Daily" /TR "C:\\Users\\Kaan\\Desktop\\VI\\.venv\\Scripts\\python.exe \
        C:\\Users\\Kaan\\Desktop\\VI\\scripts\\run_scheduled.py daily" \
        /SC DAILY /ST 12:00 /RU %USERNAME%
    (Windows TR'de saat UTC+3 → 09:00 UTC = 12:00 local)
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect                    # noqa: E402
from vi.scheduler import JOBS, get_data_freshness, run_job  # noqa: E402

log = logging.getLogger(__name__)


def _send_alert_email(job_name: str, results: dict, stale: list[str]) -> None:
    """Scheduler sonunda email uyarısı — sadece problem varsa.

    Email gönderimi başarısız olsa bile scheduler fail olmamalı,
    bu yüzden exception yutulur (log'a düşer).
    """
    from vi.notifications import send_email

    fails = {k: v for k, v in results.items() if v < 0}
    lines = [f"Job: {job_name}", ""]
    lines.append("Alt işler:")
    for sub, n in results.items():
        mark = "FAIL" if n < 0 else "OK"
        lines.append(f"  [{mark:<4}] {sub}: {n if n >= 0 else 'hata'}")
    if stale:
        lines.append("")
        lines.append(f"Stale datasets ({len(stale)}):")
        for s in stale:
            lines.append(f"  - {s}")
    lines.append("")
    lines.append("Detaylı kontrol: python scripts/health_check.py")

    subject_tag = "FAIL" if fails else "STALE"
    subject = f"[VI] {job_name} — {subject_tag}"

    try:
        send_email(subject=subject, body="\n".join(lines))
        log.info("Alert email gönderildi (%s)", subject_tag)
    except Exception as e:    # noqa: BLE001
        log.warning("Alert email başarısız: %s", e)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("job", choices=sorted(JOBS.keys()), help="Çalıştırılacak job")
    p.add_argument("--show-freshness", action="store_true",
                   help="Job'u çalıştırma, sadece mevcut tazelik raporunu göster")
    p.add_argument("--email-on-issues", action="store_true",
                   help="Job sonunda problem varsa (fail veya stale) email gönder")
    args = p.parse_args()

    conn = connect()
    try:
        if args.show_freshness:
            freshness = get_data_freshness(conn)
            for name, f in sorted(freshness.items()):
                age = f"{f.age_days:.1f} gün" if f.age_days is not None else "never"
                stale = " [STALE]" if f.is_stale else ""
                log.info("  %-15s %-10s age=%s%s", name, f.last_status, age, stale)
            return 0

        log.info("Job: %s", args.job)
        results = run_job(conn, args.job)
        for sub, n in results.items():
            status = "FAIL" if n < 0 else f"{n} satır"
            log.info("  %-15s %s", sub, status)
        any_failed = any(n < 0 for n in results.values())

        if args.email_on_issues:
            freshness = get_data_freshness(conn)
            stale = [n for n, f in freshness.items() if f.is_stale]
            if any_failed or stale:
                _send_alert_email(args.job, results, stale)
            else:
                log.info("email: sistem yeşil, gönderim yok.")

        return 1 if any_failed else 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
