"""Otonom deep-dive raporu — Claude Code headless → email.

Weekly tarama biter, quality gate'i geçen adayları al, her biri için
Claude Code headless mode'da detaylı analiz yap (thesis taslağı, moat
değerlendirmesi, pre-mortem, Kelly önerisi), sonucu HTML email olarak gönder.

Kullanım:
    # Otomatik (VI_DeepDive task'ı bunu çağırır)
    python scripts/deep_dive_email.py

    # Elle test — belirli ticker listesiyle
    python scripts/deep_dive_email.py --tickers AAPL MSFT CL

    # Kaç aday olursa olsun max N ile sınırla
    python scripts/deep_dive_email.py --max 5

Environment:
    CLAUDE_CODE_OAUTH_TOKEN — .env'den yüklenir
    Claude CLI binary: auto-detect (npm global veya PATH)
"""
from __future__ import annotations

import argparse
import html
import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR                              # noqa: E402
from vi.db.connection import connect                        # noqa: E402
from vi.pipeline import run_layer1_pipeline                  # noqa: E402

log = logging.getLogger(__name__)


# --- Quality gate filtresi ------------------------------------------------

_MIN_MOS: float = 0.15                # +%15 ve üstü (realistic bant)
_MAX_MOS: float = 0.60                # üstü şüpheli (DCF assumption aggressive)
_MIN_PIOTROSKI: int = 7               # "güçlü finansal sağlık"
_MAX_RED_FLAG: int = 0                # zero tolerance


def _passes_quality_gate(c) -> tuple[bool, str]:
    if not c.stage_c_passed:
        return False, "Stage C pass yok"
    mos = c.mos_vs_triangle_median
    if mos is None:
        return False, "MoS hesaplanamadı"
    if mos < _MIN_MOS:
        return False, f"MoS %{mos*100:.1f} < {_MIN_MOS*100:.0f}%"
    if mos > _MAX_MOS:
        return False, f"MoS %{mos*100:.1f} > {_MAX_MOS*100:.0f}% (şüpheli)"
    if c.piotroski_fscore is None or c.piotroski_fscore < _MIN_PIOTROSKI:
        return False, f"Piotroski {c.piotroski_fscore} < {_MIN_PIOTROSKI}"
    if c.red_flag_count is None or c.red_flag_count > _MAX_RED_FLAG:
        return False, f"Red flag {c.red_flag_count} > {_MAX_RED_FLAG}"
    return True, "ok"


# --- Claude Code headless caller -----------------------------------------

def _find_claude() -> str:
    """Claude CLI binary yolunu bul."""
    p = shutil.which("claude")
    if p:
        return p
    # npm global fallback
    cand = Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"
    if cand.exists():
        return str(cand)
    cand = Path(os.path.expanduser("~")) / "AppData" / "Roaming" / "npm" / "claude.cmd"
    if cand.exists():
        return str(cand)
    raise RuntimeError(
        "Claude CLI bulunamadı. npm install -g @anthropic-ai/claude-code yapıldı mı?"
    )


def _fmt_money(v):
    return f"${v:.2f}" if v is not None else "n/a"


def _fmt_pct(v, digits: int = 1):
    return f"{v*100:+.{digits}f}%" if v is not None else "n/a"


def _fmt_float(v, digits: int = 3):
    return f"{v:.{digits}f}" if v is not None else "n/a"


def _build_prompt(candidate) -> str:
    """Tek ticker için analiz promptu."""
    sector = candidate.sector or "bilinmiyor"
    return f"""GÖREV: {candidate.ticker} hissesi için value investment deep-dive raporu yaz.
TICKER BELLİDİR, SORMA. VERİ AŞAĞIDA, YETERLİDİR. TÜRKÇE CEVAP VER.

# Analiz Hedefi: {candidate.ticker} ({sector})

## Layer 1 çıktıları (hazır veriler)
- Spot: {_fmt_money(candidate.spot_price)}
- DCF fair value: {_fmt_money(candidate.dcf_per_share)}
- Relative preferred: {_fmt_money(candidate.relative_preferred)}
- Triangle median: {_fmt_money(candidate.triangle_median)}
- MoS vs triangle: {_fmt_pct(candidate.mos_vs_triangle_median)}
- Piotroski F-Score: {candidate.piotroski_fscore}/9
- Red flag count: {candidate.red_flag_count}
- Latest ROIC: {_fmt_pct(candidate.roic_latest)}
- Stage B composite: {_fmt_float(candidate.stage_b_composite)}

## Görevin (sadece bu başlıkları, kısa ve öz, 400-500 kelime toplam)

**1. Thesis taslağı (3-bileşen)**
- Piyasa ne düşünüyor (current konsensüs, negatif sentiment varsa neden)?
- Sen ne düşünüyorsun (neden bu şirket mispriced)?
- Farkın nedeni (hangi spesifik faktörü piyasa görmüyor/yanlış fiyatlıyor)?

**2. Moat değerlendirmesi**
- Porter 5 Forces'ta sektörün zorluğu (hızlı gözlem)
- Helmer 7 Powers'tan hangi 1-2 güç burada baskın?
- Tier önerisi (wide / medium / narrow / none) + gerekçe

**3. Pre-mortem (3 senaryo, her biri 1 cümle)**
- "Bu pozisyon 2 yılda -%40+ kapanırsa neden kapanır?"
- Her senaryo için tahmini olasılık (düşük/orta/yüksek)

**4. Catalyst önerisi**
- 12-36 ay içinde değer realizasyonunu sağlayacak spesifik bir olay (olabilir)
- Beklenen timeline

**5. Kelly sizing önerisi**
- Conviction (1-5) tahmini + gerekçe
- Risk (1-5) tahmini + gerekçe
- Kelly matrix'te bu kombinasyon → % pozisyon

**6. Kırmızı bayrak / şüphe listesi**
- Thesis'i zayıflatan 2-3 risk

**7. Son karar önerisi** (deep dive devam mı yoksa pas mı)
- Gerekçe ile: "deep dive (Claude Code manuel oturum önerisi)" veya "pas (neden)"

Lütfen markdown formatında cevap ver. Başlıklarda ## kullan, ekstra boilerplate/giriş/selamlama YOK.
"""


_SYSTEM_PROMPT = (
    "You are a value investment analyst. The user prompt contains a fully "
    "self-contained analysis task with all necessary data. Do NOT ask for "
    "more information. Do NOT say 'this is primarily for software engineering'. "
    "Do NOT refuse. Simply perform the requested value-investment analysis "
    "directly in Turkish, following the exact section structure requested."
)


def _run_claude(prompt: str, *, binary: str, timeout: int = 180) -> str:
    """Claude headless çalıştır, stdout döndür.

    CWD olarak geçici dizin (proje CLAUDE.md'si yüklenmesin).
    --append-system-prompt ile default "software engineer" kimliğini override eder,
    agent direkt analize girer.
    """
    import tempfile
    # Prompt'u stdin pipe ile gönder — positional arg olarak uzun prompt daha
    # stabil algılanıyor ama bazen Claude CLI stdin içeriğini user message olarak
    # daha net yakalıyor. Her iki yolu dene:
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [
                binary, "-p",
                "--output-format", "text",
                "--append-system-prompt", _SYSTEM_PROMPT,
            ],
            input=prompt,
            capture_output=True, text=True, encoding="utf-8",
            timeout=timeout, errors="replace",
            cwd=tmp,
        )
    if result.returncode != 0:
        return f"[HATA] Claude exit={result.returncode}\n{result.stderr[:500]}"
    return result.stdout.strip()


# --- HTML render ----------------------------------------------------------

def _markdown_to_html(md: str) -> str:
    """Minimal markdown → HTML (stdlib only). Claude çıktısı için yeterli."""
    lines = md.split("\n")
    out: list[str] = []
    in_list = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<h3>{html.escape(stripped[3:])}</h3>")
        elif stripped.startswith("# "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<h2>{html.escape(stripped[2:])}</h2>")
        elif stripped.startswith("- ") or stripped.startswith("* "):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append(f"<li>{html.escape(stripped[2:])}</li>")
        elif stripped:
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<p>{html.escape(stripped)}</p>")
        # Boş satır skip
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


_CSS = """
<style>
  body { font-family: -apple-system, 'Segoe UI', sans-serif; margin: 20px; color: #222; max-width: 900px; }
  h1 { color: #111; border-bottom: 3px solid #3b82f6; padding-bottom: 8px; }
  h2 { color: #1a1a1a; margin-top: 30px; }
  h3 { color: #374151; margin-top: 20px; }
  .ticker-card { background: #f9fafb; border-left: 4px solid #3b82f6; padding: 16px 20px; margin: 24px 0; border-radius: 4px; }
  .ticker-card h2 { margin-top: 0; }
  .meta { font-size: 13px; color: #666; margin-bottom: 16px; }
  .note { background: #fffbeb; padding: 12px; border-radius: 4px; font-size: 13px; color: #78350f; }
  .empty { background: #f5f7fa; padding: 24px; text-align: center; color: #555; font-style: italic; }
  ul { margin: 8px 0; }
  p { margin: 8px 0; }
</style>
"""


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--tickers", nargs="+", help="Belirli ticker'larla sınırla (test için)")
    p.add_argument("--max", type=int, default=10, help="Maksimum deep-dive sayısı (güvenlik, default 10)")
    p.add_argument("--no-email", action="store_true", help="Email gönderme, sadece dosya")
    p.add_argument("--timeout", type=int, default=180, help="Her Claude çağrısı için saniye (default 180)")
    args = p.parse_args()

    claude_bin = _find_claude()
    log.info("Claude CLI: %s", claude_bin)

    # Candidate listesini al
    conn = connect()
    try:
        log.info("Layer 1 pipeline...")
        report = run_layer1_pipeline(
            conn, top_n=0, ranking_method="triangle_median",
            include_stage_b=True, include_stage_c=True,
        )
    finally:
        conn.close()

    # Quality gate uygula
    all_candidates = report.candidates
    if args.tickers:
        want = {t.upper() for t in args.tickers}
        all_candidates = [c for c in all_candidates if c.ticker in want]
    else:
        passers = []
        for c in report.candidates:
            ok, reason = _passes_quality_gate(c)
            if ok:
                passers.append(c)
        all_candidates = passers

    if len(all_candidates) > args.max:
        log.warning("Quality gate'i geçen %d aday var, max=%d ile sınırlanıyor",
                    len(all_candidates), args.max)
        all_candidates = all_candidates[: args.max]

    log.info("Deep-dive yapılacak aday: %d", len(all_candidates))

    # Claude headless ile her biri için analiz
    analyses: list[tuple[object, str]] = []
    for i, c in enumerate(all_candidates, 1):
        log.info("[%d/%d] %s — Claude analiz...", i, len(all_candidates), c.ticker)
        prompt = _build_prompt(c)
        try:
            out = _run_claude(prompt, binary=claude_bin, timeout=args.timeout)
            analyses.append((c, out))
        except subprocess.TimeoutExpired:
            log.warning("  TIMEOUT — %s atlandı", c.ticker)
            analyses.append((c, f"[TIMEOUT] Claude {args.timeout}s içinde cevaplayamadı."))
        except Exception as e:      # noqa: BLE001
            log.exception("  HATA — %s: %s", c.ticker, e)
            analyses.append((c, f"[HATA] {e}"))

    # HTML derle
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if not analyses:
        body_html = '<div class="empty">Bu hafta quality gate\'i geçen aday yok. <b>Pas geçmek disiplindir.</b></div>'
    else:
        cards: list[str] = []
        for c, out in analyses:
            mos = (c.mos_vs_triangle_median or 0) * 100
            cards.append(f"""
<div class="ticker-card">
  <h2>{html.escape(c.ticker)} — {html.escape(c.sector or '')}</h2>
  <div class="meta">
    Spot ${c.spot_price:.2f} · Triangle ${c.triangle_median or 0:.2f} · MoS {mos:+.1f}%
    · Piotroski {c.piotroski_fscore}/9 · RF {c.red_flag_count}
  </div>
  {_markdown_to_html(out)}
</div>
""")
        body_html = "\n".join(cards)

    html_out = f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><title>VI Deep Dive — {now_iso}</title>{_CSS}
</head><body>
<h1>VI Deep Dive Raporu</h1>
<div class="meta">Üretim: {now_iso}</div>
<div class="note">
<b>Agent önerileri — nihai karar DEĞİL.</b> Claude Code'un önerdiği thesis, moat
ve Kelly değerlendirmeleri "başlangıç noktası". Kendi değerlendirmeni yapmadan
pozisyon açma. Thesis'i finalize etmek için manuel Claude Code oturumu gerekir
(bkz. USAGE.md Bölüm 3).
</div>
{body_html}
<footer style="margin-top:40px;font-size:12px;color:#999;">
Quality gate: MoS %15-60, Piotroski ≥7, RF=0, Stage C passed · {len(analyses)} aday
</footer>
</body></html>
"""

    # Disk + latest kopyası
    out_dir = DATA_DIR / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out_path = out_dir / f"deepdive_{stamp}.html"
    latest_path = out_dir / "deepdive_latest.html"
    out_path.write_text(html_out, encoding="utf-8")
    latest_path.write_text(html_out, encoding="utf-8")
    log.info("Rapor: %s", out_path)
    log.info("Latest: %s", latest_path)

    # Email
    if not args.no_email:
        try:
            from vi.notifications import send_email
            n = len(analyses)
            subject = (
                f"[VI] Deep Dive — {n} aday analizi"
                if n > 0 else
                "[VI] Deep Dive — bu hafta aday yok (pas)"
            )
            send_email(subject=subject, body=html_out, html=True)
            log.info("Email gönderildi: %s", subject)
        except Exception as e:      # noqa: BLE001
            log.warning("Email gönderimi başarısız: %s", e)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
