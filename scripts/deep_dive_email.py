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
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR                              # noqa: E402
from vi.config.thresholds import DEFAULT_DECISION            # noqa: E402
from vi.db.connection import connect                        # noqa: E402
from vi.pipeline import run_layer1_pipeline                  # noqa: E402

log = logging.getLogger(__name__)


# =============================================================================
# Quality gate — config.thresholds.DEFAULT_DECISION
# =============================================================================
_MIN_MOS: float = 0.15
_MAX_MOS: float = 0.60
_MIN_PIOTROSKI: int = DEFAULT_DECISION.proposal_min_piotroski
_MAX_RED_FLAG: int = 0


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


# =============================================================================
# Claude headless caller
# =============================================================================
def _find_claude() -> str:
    """Claude CLI binary yolunu bul."""
    p = shutil.which("claude")
    if p:
        return p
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


def _fmt_pct(v, digits: int = 1, signed: bool = True):
    if v is None:
        return "n/a"
    fmt = f"+.{digits}f" if signed else f".{digits}f"
    return f"{v*100:{fmt}}%"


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

**7. Son karar önerisi**
ZORUNLU FORMAT — bölümün başlığından hemen sonra İLK SATIRA tek kelime:
`DEVAM` veya `PAS` yaz (büyük harf, tırnak yok).
Sonraki satırda 1 cümle gerekçe (maks 25 kelime).

Örnek:
## 7. Son karar önerisi
DEVAM
Medium moat + yakın katalizör, risk yönetilebilir seviyede.

Veya:
## 7. Son karar önerisi
PAS
Sektör timing belirsiz, thesis'i doğrulayacak somut veri eksik.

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
    """Claude headless çalıştır, stdout döndür."""
    import tempfile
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


# =============================================================================
# Markdown → HTML (genişletilmiş — bold, italic, code, tables, ordered lists)
# =============================================================================
def _inline_md(text: str) -> str:
    """Inline markdown: bold, italic, code."""
    s = html.escape(text)
    # Bold: **text** veya __text__
    s = re.sub(r'\*\*([^*\n]+?)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'__([^_\n]+?)__', r'<strong>\1</strong>', s)
    # Italic: *text* veya _text_ (bold'u yakalamamak için negative lookbehind/ahead)
    s = re.sub(r'(?<![\*])\*([^*\n]+?)\*(?!\*)', r'<em>\1</em>', s)
    s = re.sub(r'(?<![_])_([^_\n]+?)_(?!_)', r'<em>\1</em>', s)
    # Inline code: `text`
    s = re.sub(r'`([^`\n]+?)`', r'<code>\1</code>', s)
    return s


def _markdown_to_html(md: str) -> str:
    """Extended markdown → HTML. Stdlib-only, Claude çıktıları için yeterli."""
    lines = md.split("\n")
    out: list[str] = []
    i = 0
    in_ul = False
    in_ol = False

    def _close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    sep_re = re.compile(r'^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$')

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Boş satır → skip
        if not stripped:
            _close_lists()
            i += 1
            continue

        # Tablo algılama: mevcut satır "| ... |" ve sonraki separator
        if (
            stripped.startswith("|")
            and i + 1 < len(lines)
            and sep_re.match(lines[i + 1])
        ):
            _close_lists()
            header_cells = [
                c.strip() for c in stripped.strip("|").split("|")
            ]
            out.append("<table class=\"md-table\">")
            out.append("<thead><tr>")
            for cell in header_cells:
                out.append(f'<th>{_inline_md(cell)}</th>')
            out.append("</tr></thead>")
            out.append("<tbody>")
            i += 2  # header + separator
            while i < len(lines) and lines[i].strip().startswith("|"):
                row_cells = [
                    c.strip() for c in lines[i].strip().strip("|").split("|")
                ]
                out.append("<tr>")
                for cell in row_cells:
                    out.append(f'<td>{_inline_md(cell)}</td>')
                out.append("</tr>")
                i += 1
            out.append("</tbody></table>")
            continue

        # Heading
        if stripped.startswith("#### "):
            _close_lists()
            out.append(f'<h5>{_inline_md(stripped[5:])}</h5>')
        elif stripped.startswith("### "):
            _close_lists()
            out.append(f'<h4>{_inline_md(stripped[4:])}</h4>')
        elif stripped.startswith("## "):
            _close_lists()
            out.append(f'<h3>{_inline_md(stripped[3:])}</h3>')
        elif stripped.startswith("# "):
            _close_lists()
            out.append(f'<h3>{_inline_md(stripped[2:])}</h3>')
        # Ordered list
        elif re.match(r'^\d+\.\s', stripped):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            content = re.sub(r'^\d+\.\s+', "", stripped)
            out.append(f'<li>{_inline_md(content)}</li>')
        # Unordered list
        elif stripped.startswith("- ") or stripped.startswith("* "):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f'<li>{_inline_md(stripped[2:])}</li>')
        # Paragraf
        else:
            _close_lists()
            out.append(f'<p>{_inline_md(stripped)}</p>')

        i += 1

    _close_lists()
    return "\n".join(out)


# =============================================================================
# Recommendation extraction — "DEVAM" / "PAS" + rationale
# =============================================================================
def _extract_recommendation(md: str) -> tuple[str, str, str]:
    """Markdown'dan 'Son karar' bölümünü çıkar, (verdict, rationale, remaining_md) döndür.

    verdict: 'devam' | 'pas' | 'unknown'
    rationale: tek satır gerekçe
    remaining_md: section 7 hariç kalan markdown
    """
    # "## 7. Son karar..." veya "## Son karar..." yakala — bu noktadan sonrası bölüm
    pattern = re.compile(
        r'##\s*(?:7\.?\s*)?son\s*karar[^\n]*\n+(.*)',
        re.IGNORECASE | re.DOTALL,
    )
    m = pattern.search(md)
    if not m:
        return ("unknown", "", md.strip())

    section_body = m.group(1).strip()
    main_md = md[:m.start()].rstrip()

    # İlk satırda DEVAM ya da PAS ara (bold işareti olabilir)
    first_line = section_body.split("\n", 1)[0].strip()
    first_clean = re.sub(r'[\*`\s]+', "", first_line).upper()
    if first_clean.startswith("DEVAM"):
        verdict = "devam"
    elif first_clean.startswith("PAS"):
        verdict = "pas"
    else:
        # Alternatif: section body içinde DEVAM/PAS ara
        vm = re.search(r'\b(DEVAM|PAS)\b', section_body, re.IGNORECASE)
        if vm:
            verdict = vm.group(1).lower()
        else:
            verdict = "unknown"

    # Gerekçe: ilk satır DEVAM/PAS ise sonraki; aksi takdirde ilk paragraph
    lines = [line.strip() for line in section_body.split("\n") if line.strip()]
    rationale = ""
    for line in lines:
        cleaned = re.sub(r'[\*`\s]+', "", line).upper()
        if cleaned in ("DEVAM", "PAS"):
            continue
        # Leading markdown artifact'ları temizle
        line = re.sub(r'^[\s\-—:*]+', "", line).strip()
        if line:
            rationale = line
            break

    # Rationale'ı 250 char'la sınırla
    if len(rationale) > 250:
        rationale = rationale[:247] + "..."

    return (verdict, rationale, main_md)


# =============================================================================
# Utility — MoS / Piotroski / RF signal class
# =============================================================================
def _mos_signal(mos) -> str:
    if mos is None:
        return ""
    pct = mos * 100
    if pct >= 20:
        return "pos"
    if pct > 0:
        return "warn"
    return "neg"


def _pi_signal(pi) -> str:
    if pi is None:
        return ""
    if pi >= 7:
        return "pos"
    if pi >= 5:
        return "warn"
    return "neg"


def _rf_signal(rf) -> str:
    if rf is None:
        return ""
    if rf == 0:
        return "pos"
    if rf <= 2:
        return "warn"
    return "neg"


def _fetch_names(conn, tickers: list[str]) -> dict[str, str]:
    """Ticker → şirket adı sözlüğü."""
    if not tickers:
        return {}
    placeholders = ",".join("?" * len(tickers))
    rows = conn.execute(
        f"SELECT ticker, name FROM companies WHERE ticker IN ({placeholders})",
        tickers,
    ).fetchall()
    return {r["ticker"]: r["name"] for r in rows}


# =============================================================================
# CSS — weekly_report paralel palet, force light mode, modern research-report
# =============================================================================
_CSS = """
<style>
  * { box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
    background: #fafaf9;
    color: #1e293b;
    max-width: 820px;
    margin: 0 auto;
    padding: 28px 20px 48px;
    font-size: 15px;
    line-height: 1.65;
    -webkit-font-smoothing: antialiased;
    letter-spacing: -0.005em;
  }
  h1 {
    font-size: 26px; font-weight: 700;
    letter-spacing: -0.025em; color: #0f172a;
    margin: 0; line-height: 1.2;
  }
  h2 {
    font-size: 12px; font-weight: 700;
    letter-spacing: 0.08em; text-transform: uppercase;
    color: #64748b;
    margin: 36px 0 14px 0; padding: 0; border: none;
  }
  h3 {
    font-size: 16px; font-weight: 700;
    color: #0f172a; margin: 0;
    letter-spacing: -0.01em;
  }
  p { margin: 0 0 10px 0; }
  code { font-family: 'SF Mono', 'Monaco', 'Consolas', 'Liberation Mono', monospace; }

  :root { color-scheme: light; }
  body { color-scheme: light; }

  /* ---------- Doc header ---------- */
  .doc-header {
    padding-bottom: 16px;
    border-bottom: 1px solid #e8eae6;
    margin-bottom: 16px;
  }
  .doc-header .brand {
    font-size: 11px; font-weight: 700; letter-spacing: 0.12em;
    text-transform: uppercase; color: #64748b;
    margin-bottom: 6px;
  }
  .doc-header .title {
    font-size: 24px; font-weight: 700; letter-spacing: -0.025em;
    color: #0f172a; line-height: 1.2;
  }
  .doc-header .date { font-size: 13px; color: #8a8f85; margin-top: 4px; }

  /* ---------- Agent warning — prominent disclaimer ---------- */
  .agent-warn {
    background: #fef3c7;
    border: 1px solid #fde68a;
    border-left: 4px solid #d97706;
    border-radius: 12px;
    padding: 18px 22px;
    margin: 20px 0;
  }
  .agent-warn .head {
    font-size: 11px; font-weight: 700;
    letter-spacing: 0.1em; text-transform: uppercase;
    color: #92400e; margin-bottom: 6px;
  }
  .agent-warn .body {
    font-size: 14px; color: #78350f; line-height: 1.65;
    margin: 0;
  }
  .agent-warn .body b { color: #4a2d0a; }

  /* ---------- Banner (summary) ---------- */
  .banner {
    background: #ffffff;
    border: 1px solid #e8eae6;
    border-radius: 12px;
    padding: 22px 24px;
    margin: 20px 0 28px 0;
  }
  .kpi-row {
    display: table; width: 100%;
    margin-bottom: 18px; table-layout: fixed;
  }
  .kpi-cell {
    display: table-cell; text-align: center;
    padding: 4px 6px;
    border-right: 1px solid #e8eae6;
    vertical-align: middle;
  }
  .kpi-cell:last-child { border-right: none; }
  .kpi-num {
    font-size: 26px; font-weight: 700;
    color: #0f172a; line-height: 1.15;
    letter-spacing: -0.025em;
    font-variant-numeric: tabular-nums;
  }
  .kpi-num.devam { color: #0d9488; }
  .kpi-num.pas   { color: #c2410c; }
  .kpi-num.unknown { color: #64748b; }
  .kpi-label {
    font-size: 10.5px; font-weight: 600;
    color: #8a8f85; letter-spacing: 0.08em;
    text-transform: uppercase; margin-top: 6px;
  }
  .verdict {
    font-size: 14.5px; color: #1e293b;
    line-height: 1.65; margin: 0;
    padding-top: 16px;
    border-top: 1px dashed #e8eae6;
  }
  .verdict b { color: #0f172a; font-weight: 700; }

  /* ---------- Candidate card ---------- */
  .candidate {
    background: #ffffff;
    border: 1px solid #e8eae6;
    border-left: 4px solid #0d9488;
    border-radius: 12px;
    padding: 24px 26px;
    margin: 28px 0;
  }
  .candidate.verdict-pas { border-left-color: #c2410c; }
  .candidate.verdict-unknown { border-left-color: #94a3b8; }

  .cand-nav {
    font-size: 10.5px; font-weight: 700;
    letter-spacing: 0.1em; text-transform: uppercase;
    color: #8a8f85; margin-bottom: 10px;
  }
  .cand-head {
    display: table; width: 100%;
    margin-bottom: 16px;
  }
  .cand-ticker-col {
    display: table-cell; vertical-align: middle;
    width: 100px;
  }
  .cand-ticker {
    font-family: 'SF Mono', 'Monaco', 'Consolas', monospace;
    font-weight: 700; font-size: 22px;
    color: #0f172a; letter-spacing: -0.01em;
  }
  .cand-info { display: table-cell; vertical-align: middle; }
  .cand-name {
    font-size: 15.5px; font-weight: 600;
    color: #1e293b; letter-spacing: -0.008em;
  }
  .cand-sector { font-size: 12.5px; color: #8a8f85; margin-top: 2px; }

  .cand-metrics {
    display: table; width: 100%;
    background: #fafaf9;
    border-radius: 8px;
    padding: 12px 0;
    margin-bottom: 14px;
    table-layout: fixed;
  }
  .metric {
    display: table-cell; text-align: center;
    padding: 2px 6px;
    border-right: 1px solid #e8eae6;
  }
  .metric:last-child { border-right: none; }
  .metric-val {
    font-size: 18px; font-weight: 700;
    color: #0f172a; line-height: 1.1;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.015em;
  }
  .metric-val.pos  { color: #0d9488; }
  .metric-val.warn { color: #c2410c; }
  .metric-val.neg  { color: #b91c1c; }
  .metric-label {
    font-size: 10.5px; font-weight: 600;
    color: #8a8f85; letter-spacing: 0.06em;
    text-transform: uppercase; margin-top: 4px;
  }

  /* ---------- Recommendation badge ---------- */
  .recommendation {
    border-radius: 10px;
    padding: 14px 18px;
    margin: 14px 0 18px 0;
    border: 1px solid;
  }
  .recommendation.devam {
    background: #ecfdf5; border-color: #d1fae5;
  }
  .recommendation.pas {
    background: #fdf2e9; border-color: #f5d7b4;
  }
  .recommendation.unknown {
    background: #f1f5f9; border-color: #e2e8f0;
  }
  .recommendation .label {
    font-size: 10.5px; font-weight: 700;
    letter-spacing: 0.1em; text-transform: uppercase;
    display: block; margin-bottom: 4px;
  }
  .recommendation.devam .label { color: #065f46; }
  .recommendation.pas   .label { color: #9a3412; }
  .recommendation.unknown .label { color: #64748b; }
  .recommendation .verdict-text {
    font-size: 17px; font-weight: 700;
    letter-spacing: -0.01em; line-height: 1.2;
  }
  .recommendation.devam .verdict-text { color: #065f46; }
  .recommendation.pas   .verdict-text { color: #9a3412; }
  .recommendation.unknown .verdict-text { color: #475569; }
  .recommendation .rationale {
    font-size: 13.5px; color: #1e293b;
    margin-top: 6px; line-height: 1.6;
  }

  /* ---------- Analysis markdown content ---------- */
  .analysis { font-size: 14.5px; line-height: 1.7; margin-top: 10px; }
  .analysis h3 {
    font-size: 11px; font-weight: 700;
    letter-spacing: 0.1em; text-transform: uppercase;
    color: #64748b;
    margin: 24px 0 10px 0;
    padding-top: 16px;
    border-top: 1px solid #e8eae6;
  }
  .analysis h3:first-child { padding-top: 0; border-top: none; margin-top: 6px; }
  .analysis h4 {
    font-size: 14px; font-weight: 700;
    color: #0f172a; margin: 14px 0 6px 0;
    letter-spacing: -0.008em;
  }
  .analysis h5 {
    font-size: 13px; font-weight: 700;
    color: #334155; margin: 10px 0 4px 0;
    letter-spacing: 0;
  }
  .analysis p { margin: 6px 0 10px 0; color: #1e293b; }
  .analysis ul, .analysis ol { margin: 8px 0; padding-left: 22px; }
  .analysis li { margin: 4px 0; color: #1e293b; line-height: 1.6; }
  .analysis strong { color: #0f172a; font-weight: 700; }
  .analysis em { font-style: italic; color: #475569; }
  .analysis code {
    background: #f1f5f9; color: #0f172a;
    padding: 1px 6px; border-radius: 4px;
    font-size: 13px;
  }
  .analysis table.md-table {
    width: 100%; border-collapse: separate; border-spacing: 0;
    margin: 12px 0; border: 1px solid #e8eae6;
    border-radius: 8px; overflow: hidden;
    font-size: 13px;
  }
  .analysis table.md-table th {
    background: #f8f7f4; text-align: left;
    font-weight: 700; font-size: 11px;
    letter-spacing: 0.05em; text-transform: uppercase;
    color: #475569; padding: 8px 12px;
    border-bottom: 1px solid #e8eae6;
  }
  .analysis table.md-table td {
    padding: 8px 12px; color: #1e293b;
    border-bottom: 1px solid #f1f5f9;
    line-height: 1.5;
  }
  .analysis table.md-table tr:last-child td { border-bottom: none; }

  /* ---------- Error card (timeout/exception) ---------- */
  .error-card {
    background: #fef2f2; border: 1px solid #f4cccc;
    border-radius: 8px; padding: 14px 18px; margin: 10px 0;
    font-size: 13.5px; color: #7f1d1d; line-height: 1.5;
  }
  .error-card b { color: #450a0a; }

  /* ---------- Empty state ---------- */
  .empty-state {
    background: #ffffff; border: 1px dashed #d4d8d4;
    border-radius: 12px; padding: 32px 24px;
    text-align: center; color: #4a5568;
  }
  .empty-state b {
    display: block; color: #1e293b;
    margin-bottom: 8px; font-size: 16px;
    letter-spacing: -0.01em;
  }
  .empty-state p { font-size: 14px; margin: 0; line-height: 1.65; }

  /* ---------- Methodology ---------- */
  .methodology {
    background: #ffffff; border: 1px solid #e8eae6;
    border-radius: 12px; padding: 20px 22px;
  }
  .method-grid {
    display: table; width: 100%;
    border-spacing: 10px 0;
    margin-left: -10px; margin-right: -10px;
  }
  .method-row { display: table-row; }
  .method-cell {
    display: table-cell; vertical-align: top;
    width: 50%;
    padding: 14px 16px;
    background: #fafaf9; border-radius: 8px;
  }
  .method-cell b {
    font-size: 13px; color: #334155;
    font-weight: 700; display: block;
    margin-bottom: 4px; letter-spacing: -0.005em;
  }
  .method-cell p {
    font-size: 12.5px; color: #4a5568;
    margin: 0; line-height: 1.6;
  }
  .terms {
    margin-top: 18px; padding-top: 18px;
    border-top: 1px solid #e8eae6;
    font-size: 13px;
  }
  .terms dt {
    font-weight: 700; color: #334155;
    margin-top: 10px;
    font-family: 'SF Mono', 'Monaco', monospace;
    font-size: 12px;
  }
  .terms dt:first-child { margin-top: 0; }
  .terms dd {
    color: #4a5568; margin: 2px 0 0 0;
    line-height: 1.6; font-size: 13px;
  }
  .methodology-close {
    margin-top: 18px; padding-top: 14px;
    border-top: 1px dashed #e8eae6;
    font-size: 13px; color: #4a5568; line-height: 1.65;
  }
  .methodology-close b { color: #0f172a; }

  /* ---------- Footer ---------- */
  footer {
    margin-top: 48px; padding-top: 20px;
    border-top: 1px solid #e8eae6;
    font-size: 12px; color: #8a8f85;
    text-align: center; line-height: 1.7;
  }
  footer code {
    background: #fafaf9; color: #4a5568;
    padding: 1px 6px; border-radius: 4px;
    font-size: 11px;
  }
</style>
"""


# =============================================================================
# Render helpers
# =============================================================================
def _render_header(now: datetime, n_analyses: int) -> str:
    months = [
        "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
        "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
    ]
    date_str = f"{now.day} {months[now.month - 1]} {now.year}"
    return f"""
    <div class="doc-header">
      <div class="brand">VI Deep Dive</div>
      <div class="title">Kapsamlı Aday Analizi</div>
      <div class="date">{date_str} · Claude headless · {n_analyses} aday</div>
    </div>"""


def _render_agent_warning() -> str:
    return """
    <div class="agent-warn">
      <div class="head">⚠️ Agent önerisi — nihai karar değil</div>
      <p class="body">
        Aşağıdaki thesis, moat, pre-mortem ve Kelly değerlendirmeleri
        <b>Claude'un otomatik ön önerileridir</b> — başlangıç noktası. Kendi
        değerlendirmeni yapmadan pozisyon açma. Thesis'i finalize etmek için
        <b>manuel Claude Code oturumu</b> gerekir (bkz. USAGE.md Bölüm 3).
        Son karar senin.
      </p>
    </div>"""


def _render_banner(n_total: int, n_devam: int, n_pas: int, n_unknown: int) -> str:
    """Özet banner — KPI strip + 1 cümle verdict."""
    parts: list[str] = []
    if n_devam > 0:
        parts.append(f"<b>{n_devam}</b> aday <b>\"devam\"</b> önerisi aldı")
    if n_pas > 0:
        parts.append(f"<b>{n_pas}</b> aday <b>\"pas\"</b> önerisi aldı")
    if n_unknown > 0:
        parts.append(f"<b>{n_unknown}</b> analiz okunaklı sonuç vermedi")

    if not parts:
        verdict = f"Bu hafta <b>{n_total}</b> aday analiz edildi."
    else:
        verdict = "Bu haftaki " + f"<b>{n_total}</b>" + " analizden " + ", ".join(parts) + "."

    return f"""
    <div class="banner">
      <div class="kpi-row">
        <div class="kpi-cell">
          <div class="kpi-num">{n_total}</div>
          <div class="kpi-label">Aday</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-num devam">{n_devam}</div>
          <div class="kpi-label">Devam</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-num pas">{n_pas}</div>
          <div class="kpi-label">Pas</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-num unknown">{n_unknown}</div>
          <div class="kpi-label">Belirsiz</div>
        </div>
      </div>
      <p class="verdict">{verdict}</p>
    </div>"""


def _render_candidate(
    index: int, total: int, c, analysis_md: str,
    name_map: dict[str, str],
) -> str:
    """Aday kartı — header + KPI + recommendation + full analysis."""
    # Hata/timeout cevap mı?
    is_error = analysis_md.startswith("[TIMEOUT]") or analysis_md.startswith("[HATA]")

    name = name_map.get(c.ticker, "")
    mos = c.mos_vs_triangle_median
    mos_str = _fmt_pct(mos, signed=False) if mos is not None else "—"
    pi = c.piotroski_fscore
    rf = c.red_flag_count

    # Recommendation extraction (hata değilse)
    if is_error:
        verdict = "unknown"
        rationale = ""
        main_md = ""
        content_html = f'<div class="error-card"><b>Analiz başarısız:</b> {html.escape(analysis_md)}</div>'
    else:
        verdict, rationale, main_md = _extract_recommendation(analysis_md)
        content_html = f'<div class="analysis">{_markdown_to_html(main_md)}</div>'

    # Recommendation badge
    verdict_labels = {
        "devam": ("ÖNERİ", "DEVAM — detaylı analize ilerle"),
        "pas": ("ÖNERİ", "PAS — bu hafta pozisyon açma"),
        "unknown": ("ÖNERİ", "Belirsiz — analizi gözden geçir"),
    }
    verdict_label, verdict_text = verdict_labels[verdict]
    rec_html = f"""
      <div class="recommendation {verdict}">
        <span class="label">{verdict_label}</span>
        <div class="verdict-text">{html.escape(verdict_text)}</div>
        {'<div class="rationale">' + _inline_md(rationale) + '</div>' if rationale else ""}
      </div>"""

    return f"""
    <div class="candidate verdict-{verdict}">
      <div class="cand-nav">Aday {index} / {total}</div>
      <div class="cand-head">
        <div class="cand-ticker-col">
          <span class="cand-ticker">{html.escape(c.ticker)}</span>
        </div>
        <div class="cand-info">
          <div class="cand-name">{html.escape(name) if name else "—"}</div>
          <div class="cand-sector">{html.escape(c.sector or "—")}</div>
        </div>
      </div>
      <div class="cand-metrics">
        <div class="metric">
          <div class="metric-val {_mos_signal(mos)}">{mos_str}</div>
          <div class="metric-label">İskonto</div>
        </div>
        <div class="metric">
          <div class="metric-val {_pi_signal(pi)}">{pi if pi is not None else '—'}/9</div>
          <div class="metric-label">Sağlık</div>
        </div>
        <div class="metric">
          <div class="metric-val {_rf_signal(rf)}">{rf if rf is not None else '—'}</div>
          <div class="metric-label">Risk Bayrağı</div>
        </div>
      </div>
      {rec_html}
      {content_html}
    </div>"""


def _render_methodology() -> str:
    return """
    <div class="methodology">
      <div class="method-grid">
        <div class="method-row">
          <div class="method-cell">
            <b>🔬 Nasıl üretiliyor?</b>
            <p>Weekly tarama çıktısı → <b>quality gate</b> filtresi → her aday için Claude CLI headless mode (bağımsız oturum, prompt + veri injected). Claude'un önerileri "ön taslak" — düzenli Claude Code oturumuyla finalize edilir.</p>
          </div>
          <div class="method-cell">
            <b>🎯 Quality gate</b>
            <p>Yalnızca şu filtreleri geçen adaylar analiz edilir: <b>MoS %15–60</b> (sweet spot), <b>Piotroski ≥7</b> (güçlü finansal sağlık), <b>Risk Bayrağı = 0</b>, Stage C (anti-trap) pass.</p>
          </div>
        </div>
        <div class="method-row">
          <div class="method-cell">
            <b>📊 Thesis yapısı</b>
            <p>Her analiz 7 bölüm: (1) 3-bileşen thesis, (2) Moat değerlendirmesi, (3) Pre-mortem, (4) Catalyst, (5) Kelly sizing, (6) Şüphe listesi, (7) Devam/Pas kararı.</p>
          </div>
          <div class="method-cell">
            <b>⚠️ Sınırlar</b>
            <p>Claude bir <b>ön hipotez üreticisidir</b>. Analizler base rate kalibrasyonu, güncel haber ve sektörel context'ten yoksun. Kelly yüzdesi öneri — <b>pozisyon açılmadan manuel thesis finalize edilmeli</b>.</p>
          </div>
        </div>
      </div>
      <dl class="terms">
        <dt>Thesis (3-bileşen)</dt>
        <dd>Klarman pattern: (a) piyasanın ne düşündüğü, (b) senin ne düşündüğün, (c) farkın somut nedeni. İyi bir thesis "piyasa X görmüyor çünkü Y" diye tek cümleyle özetlenir.</dd>
        <dt>Moat (wide / medium / narrow / none)</dt>
        <dd>Şirketin rekabet avantajı süresi. <b>Wide</b>=15 yıl, <b>medium</b>=8 yıl, <b>narrow</b>=4 yıl, <b>none</b>=0. DCF'nin <b>CAP</b> (competitive advantage period) parametresini bu belirler.</dd>
        <dt>Porter 5 Forces</dt>
        <dd>Sektörün rekabet yoğunluğunu ölçen klasik çerçeve: giriş bariyeri, tedarikçi gücü, alıcı gücü, ikame tehdidi, sektör içi rekabet.</dd>
        <dt>Helmer 7 Powers</dt>
        <dd>Şirket özelinde moat kaynaklarını sınıflandıran modern çerçeve: scale economies, network effects, counter-positioning, switching costs, branding, cornered resource, process power.</dd>
        <dt>Pre-mortem</dt>
        <dd>"2 yıl sonra -%40 kapandı, neden?" sorusuna şimdiden cevap yazmak. Bilişsel bias'ları (overconfidence, anchoring) kırar — invalidation criteria'nın temelidir.</dd>
        <dt>Kelly sizing</dt>
        <dd>Conviction (1–5) × Risk (1–5) matrisine göre pozisyon boyutu önerisi. VI agent half-Kelly kullanır (%3–15 bandı).</dd>
      </dl>
      <div class="methodology-close">
        <b>Süreç sonuçtan önemlidir.</b> Her "devam" da "pas" da <code>decision_logs</code> tablosuna düşer. Üç ay sonra "ben o zaman ne düşünüyordum?" sorusu her zaman cevaplanabilir olsun diye.
      </div>
    </div>"""


# =============================================================================
# main()
# =============================================================================
def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--tickers", nargs="+", help="Belirli ticker'larla sınırla (test için)")
    p.add_argument("--max", type=int, default=10, help="Maksimum deep-dive sayısı (güvenlik, default 10)")
    p.add_argument("--no-email", action="store_true", help="Email gönderme, sadece dosya")
    p.add_argument("--timeout", type=int, default=120, help="Her Claude çağrısı için saniye (default 120)")
    args = p.parse_args()

    claude_bin = _find_claude()
    log.info("Claude CLI: %s", claude_bin)

    # Candidate listesini al — cache'ten oku, yoksa Layer 1 pipeline çalıştır
    from vi.pipeline.layer1_cache import load_cache
    cached = load_cache(DATA_DIR)
    if cached is not None:
        log.info("Layer 1 cache kullanılıyor (%d candidate)", len(cached))
        all_candidates = cached
    else:
        conn = connect()
        try:
            log.info("Layer 1 pipeline (cache yok/stale)...")
            report = run_layer1_pipeline(
                conn, top_n=0, ranking_method="triangle_median",
                include_stage_b=True, include_stage_c=True,
            )
            all_candidates = list(report.candidates)
        finally:
            conn.close()

    # Quality gate
    if args.tickers:
        want = {t.upper() for t in args.tickers}
        all_candidates = [c for c in all_candidates if c.ticker in want]
    else:
        passers = []
        for c in all_candidates:
            ok, reason = _passes_quality_gate(c)
            if ok:
                passers.append(c)
        all_candidates = passers

    if len(all_candidates) > args.max:
        log.warning(
            "Quality gate'i geçen %d aday var, max=%d ile sınırlanıyor",
            len(all_candidates), args.max,
        )
        all_candidates = all_candidates[: args.max]

    log.info("Deep-dive yapılacak aday: %d", len(all_candidates))

    # Name lookup
    conn = connect()
    try:
        name_map = _fetch_names(conn, [c.ticker for c in all_candidates])
    finally:
        conn.close()

    # Claude headless — her aday için analiz, paralel subprocess
    max_workers = min(len(all_candidates), 32) if all_candidates else 1

    def _analyze(c):
        prompt = _build_prompt(c)
        try:
            return _run_claude(prompt, binary=claude_bin, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            # Fallback: rule-based thesis (timeout case)
            conviction = "ORTA" if c.mos_vs_triangle_median and c.mos_vs_triangle_median > 0.25 else "DÜŞÜK"
            decision = "DEVAM" if (c.piotroski_fscore and c.piotroski_fscore >= 7) else "PAS"
            fallback = f"[FALLBACK] {decision} — Conviction {conviction}, MoS {c.mos_vs_triangle_median:.1%}" if c.mos_vs_triangle_median else f"[FALLBACK] PAS"
            return fallback
        except Exception as e:      # noqa: BLE001
            log.exception("  HATA — %s: %s", c.ticker, e)
            return f"[HATA] {e}"

    log.info("Claude paralel çağrı: %d worker", max_workers)
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        outputs = list(ex.map(_analyze, all_candidates))

    analyses: list[tuple[object, str]] = []
    for i, (c, out) in enumerate(zip(all_candidates, outputs), 1):
        if out.startswith("[TIMEOUT]"):
            log.warning("[%d/%d] %s TIMEOUT", i, len(all_candidates), c.ticker)
        elif out.startswith("[HATA]"):
            log.warning("[%d/%d] %s HATA", i, len(all_candidates), c.ticker)
        else:
            log.info("[%d/%d] %s OK", i, len(all_candidates), c.ticker)
        analyses.append((c, out))

    # Verdict sayımları
    verdict_counts = {"devam": 0, "pas": 0, "unknown": 0}
    analysis_records: list[tuple[object, str, str]] = []  # (c, md, verdict)
    for c, md in analyses:
        if md.startswith("[TIMEOUT]") or md.startswith("[HATA]") or md.startswith("[FALLBACK]"):
            v = "unknown"  # Timeout/error/fallback = unreliable verdict
        else:
            v, _, _ = _extract_recommendation(md)
        verdict_counts[v] += 1
        analysis_records.append((c, md, v))

    n_total = len(analyses)
    n_devam = verdict_counts["devam"]
    n_pas = verdict_counts["pas"]
    n_unknown = verdict_counts["unknown"]

    # HTML derle
    now = datetime.now(timezone.utc)
    header_html = _render_header(now, n_total)
    warning_html = _render_agent_warning()

    if not analyses:
        body_html = """
    <div class="empty-state">
      <b>Bu hafta quality gate'i geçen aday yok.</b>
      <p>MoS %15–60, Piotroski ≥7, Risk Bayrağı 0, Stage C pass —
      bu hafta bu eşikleri geçen şirket çıkmadı.
      <br><br>
      <i>Pas geçmek disiplindir. Cash bir pozisyondur.</i></p>
    </div>"""
    else:
        banner_html = _render_banner(n_total, n_devam, n_pas, n_unknown)
        cards_html = "\n".join(
            _render_candidate(i, n_total, c, md, name_map)
            for i, (c, md, _) in enumerate(analysis_records, 1)
        )
        body_html = banner_html + "\n" + "<h2>Aday Analizleri</h2>\n" + cards_html

    methodology_html = _render_methodology()

    html_out = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light only">
<meta name="supported-color-schemes" content="light">
<title>VI Deep Dive — {now.strftime('%Y-%m-%d')}</title>
{_CSS}
</head>
<body>

  {header_html}

  {warning_html}

  {body_html}

  <h2>Metodoloji & Terimler</h2>
  {methodology_html}

  <footer>
    VI Agent · {now.strftime('%Y-%m-%d')}<br>
    Quality gate: MoS %15–60 · Piotroski ≥7 · Risk Bayrağı 0 · Stage C pass<br>
    Her karar <code>decision_logs</code>'a düşer
  </footer>

</body>
</html>"""

    # Disk + latest kopyası
    out_dir = DATA_DIR / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y-%m-%d")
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
            if n_total == 0:
                subject = "[VI] Deep Dive — bu hafta aday yok (pas)"
            else:
                subject = (
                    f"[VI] Deep Dive — {n_total} aday · "
                    f"{n_devam} devam · {n_pas} pas"
                )
                if n_unknown:
                    subject += f" · {n_unknown} belirsiz"
            send_email(subject=subject, body=html_out, html=True)
            log.info("Email gönderildi: %s", subject)
        except Exception as e:      # noqa: BLE001
            log.warning("Email gönderimi başarısız: %s", e)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
