"""Sistem sağlığını email olarak gönder.

Kullanım:
    # Sadece problem varsa gönder (günlük/haftalık scheduler için önerilen)
    python scripts/send_health_email.py --only-if-issues

    # Her durumda gönder (test için)
    python scripts/send_health_email.py

    # Sadece SMTP bağlantısı testi (subject/body dummy)
    python scripts/send_health_email.py --smoke-test

Scheduler ile entegrasyon (Windows schtasks):
    schtasks /Create /TN "VI_HealthEmail" /TR "<python> <script> --only-if-issues" ...
    (VI_Daily sonunda tetiklenecek biçimde ayrı task; veya daily job'a chain).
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

from vi.config import PROJECT_ROOT                        # noqa: E402
from vi.notifications import send_email                    # noqa: E402


def _run_health_check() -> tuple[int, str]:
    """health_check.py'ı subprocess olarak çalıştır, exit code + output döner."""
    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "health_check.py")],
        capture_output=True, text=True, timeout=60,
    )
    return result.returncode, (result.stdout or "") + (result.stderr or "")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log = logging.getLogger(__name__)

    p = argparse.ArgumentParser()
    p.add_argument("--only-if-issues", action="store_true",
                   help="Yalnızca problem varsa email gönder (exit!=0 durumu)")
    p.add_argument("--smoke-test", action="store_true",
                   help="Health check'i atla, dummy email ile SMTP bağlantısını test et")
    args = p.parse_args()

    if args.smoke_test:
        send_email(
            subject="[VI] SMTP smoke test",
            body="Bu bir bağlantı testidir. Aldıysan, email pipeline çalışıyor demektir.",
        )
        log.info("Smoke test email gönderildi.")
        return 0

    code, output = _run_health_check()
    has_issues = code != 0

    if args.only_if_issues and not has_issues:
        log.info("Sistem yeşil, email gönderilmedi (--only-if-issues).")
        return 0

    status = "PROBLEM" if has_issues else "OK"
    subject = f"[VI] Sağlık {status}"
    body = (
        f"VI sistem sağlık raporu\n"
        f"{'=' * 40}\n\n"
        f"{output}\n"
    )

    try:
        send_email(subject=subject, body=body)
        log.info("Email gönderildi (status=%s).", status)
    except Exception as e:       # noqa: BLE001
        log.exception("Email gönderimi başarısız: %s", e)
        return 2

    return code


if __name__ == "__main__":
    raise SystemExit(main())
