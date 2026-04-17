"""Local HTTP server — data/reports/ dizinini tarayıcıdan erişilebilir yapar.

Kullanım:
    python scripts/serve_reports.py                  # port 8080 (default)
    python scripts/serve_reports.py --port 9000

Tarayıcıdan:
    http://localhost:8080/                          — dizin listesi
    http://localhost:8080/dashboard_latest.html     — güncel portföy dashboard
    http://localhost:8080/weekly_latest.html        — güncel Layer 1 tarama raporu

Ctrl+C ile durdur. Arka planda sürekli açık kalsın istiyorsan:
    1) Bu terminali açık tut (görev çubuğunda minimize)
    2) Veya Windows Task Scheduler'a boot-at-startup task ekle (--autostart flag):
       schtasks /Create /TN "VI_Server" /TR "pythonw.exe scripts\serve_reports.py" \
           /SC ONSTART /RU %USERNAME% /F

Güvenlik: Sadece 127.0.0.1 dinler (yalnızca bu makineden erişilebilir).
"""
from __future__ import annotations

import argparse
import http.server
import logging
import socketserver
import sys
from functools import partial
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_REPORTS_DIR = _PROJECT_ROOT / "data" / "reports"

log = logging.getLogger(__name__)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Standard handler + daha sessiz log format."""
    def log_message(self, fmt, *args):
        # 404/500'leri at, GET OK'leri log basma
        status = args[1] if len(args) > 1 else ""
        if not str(status).startswith("2"):
            sys.stderr.write(f"[serve] {self.address_string()} {fmt % args}\n")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--host", default="127.0.0.1",
                   help="Dinleme adresi (default 127.0.0.1 — yalnız local)")
    args = p.parse_args()

    if not _REPORTS_DIR.exists():
        _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        log.warning("data/reports oluşturuldu (boş).")

    handler = partial(_QuietHandler, directory=str(_REPORTS_DIR))

    # Port açık mı
    try:
        with socketserver.TCPServer((args.host, args.port), handler) as httpd:
            log.info("VI reports server: http://%s:%d/", args.host, args.port)
            log.info("  Dashboard: http://%s:%d/dashboard_latest.html", args.host, args.port)
            log.info("  Weekly   : http://%s:%d/weekly_latest.html", args.host, args.port)
            log.info("Durdurmak için Ctrl+C")
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                log.info("\nSunucu durduruldu.")
    except OSError as e:
        if "10048" in str(e) or "Address already in use" in str(e):
            log.error("Port %d zaten kullanımda. Başka bir port dene: --port 8081", args.port)
            return 1
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
