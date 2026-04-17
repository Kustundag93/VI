"""Otonom pozisyon önerisi üretici.

Her quality-gate candidate için Claude headless'tan yapılandırılmış JSON karar
alır: thesis taslağı, conviction, risk, Kelly önerisi, checklist değerlendirmesi,
AÇ/PAS kararı, standart yatırımcı diliyle Türkçe rationale.

Sonuçlar `pending_approvals` tablosuna yazılır. Her AÇ önerisi için ayrı email
gönderir ("Reply EVET <TICKER>"). Kullanıcı reply ile onaylayınca ayrı bir script
(check_inbox_approvals.py) order submit eder.

Kullanım:
    python scripts/propose_positions.py                    # tüm quality-gate'lileri
    python scripts/propose_positions.py --tickers ADP MAS  # spesifik
    python scripts/propose_positions.py --no-email         # test: email gönderme
    python scripts/propose_positions.py --dry-run          # DB'ye yazma, sadece print
"""
from __future__ import annotations

import argparse
import html
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR                                    # noqa: E402
from vi.db.connection import connect                              # noqa: E402
from vi.pipeline import run_layer1_pipeline                        # noqa: E402
from vi.portfolio import get_portfolio_state                       # noqa: E402

log = logging.getLogger(__name__)


# ---- Quality gate (deep_dive_email ile aynı) -----------------------------

_MIN_MOS: float = 0.15
_MAX_MOS: float = 0.60
_MIN_PIOTROSKI: int = 7
_MAX_RED_FLAG: int = 0
_MIN_CONVICTION_FOR_AUTO_PROPOSE: int = 4   # Spec: <2 hiç açılmaz; 3 düşük


def _passes_quality_gate(c) -> bool:
    if not c.stage_c_passed:
        return False
    mos = c.mos_vs_triangle_median
    if mos is None or mos < _MIN_MOS or mos > _MAX_MOS:
        return False
    if c.piotroski_fscore is None or c.piotroski_fscore < _MIN_PIOTROSKI:
        return False
    if c.red_flag_count is None or c.red_flag_count > _MAX_RED_FLAG:
        return False
    return True


# ---- Claude headless prompt (JSON karar) ---------------------------------

_SYSTEM_PROMPT = (
    "You are a value investment decision engine. The user prompt contains a "
    "fully self-contained analysis task with all necessary data. Do NOT ask "
    "for input. Output EXACTLY the requested JSON structure, nothing else. "
    "Decision rationale must be in Turkish, plain language understandable to "
    "a non-technical investor."
)


def _build_prompt(c, portfolio_value: float) -> str:
    sector = c.sector or "bilinmiyor"
    mos_pct = (c.mos_vs_triangle_median or 0) * 100
    roic_pct = (c.roic_latest or 0) * 100
    dcf = f"${c.dcf_per_share:.2f}" if c.dcf_per_share else "n/a"
    rel = f"${c.relative_preferred:.2f}" if c.relative_preferred else "n/a"
    tri = f"${c.triangle_median:.2f}" if c.triangle_median else "n/a"
    stage_b = f"{c.stage_b_composite:.3f}" if c.stage_b_composite is not None else "n/a"
    return f"""GÖREV: {c.ticker} için otonom pozisyon önerisi üret.

# Veri
- Ticker: {c.ticker} ({sector})
- Spot: ${c.spot_price:.2f}
- DCF: {dcf}
- Relative preferred: {rel}
- Triangle median: {tri}
- MoS: {mos_pct:+.1f}%
- Piotroski: {c.piotroski_fscore}/9
- Red flag: {c.red_flag_count}
- Son ROIC: {roic_pct:.1f}%
- Stage B composite: {stage_b}
- Portföy toplam değer: ${portfolio_value:,.0f}

# Kısıtlar (spec'ten, kesin)
- Conviction {_MIN_CONVICTION_FOR_AUTO_PROPOSE}+ altı → otomatik ÖNERİLMEZ (PAS)
- Kelly tek pozisyon tavanı %15
- Half-Kelly matris (conviction × risk → matris):
  C5×R1-2: 12-15%, C5×R3: 8-10%, C5×R4-5: 5-7%
  C4×R1-2:  8-10%, C4×R3: 6-8%,  C4×R4-5: 4-5%
  C3×R1-2:  5-6%,  C3×R3: 4-5%,  C3×R4-5: 3-4%
- Catalyst ZORUNLU: 12-36 ay içinde somut bir değer realizasyonu mekanizması
- Invalidation criteria: en az 1 spesifik, ölçülebilir koşul
- Pre-mortem: en az 3 senaryo

# Talimat
Sadece aşağıdaki JSON'u döndür, başka metin YOK. Markdown code fence de YOK.
Plain JSON. Türkçe değerler.

{{
  "ticker": "{c.ticker}",
  "karar": "AC" veya "PAS",
  "conviction": 1-5 arası tam sayı,
  "risk": 1-5 arası tam sayı,
  "kelly_pct": float (0.00-0.15),
  "shares": int (spot fiyatına göre hesapla),
  "dolar_miktar": float,
  "thesis": {{
    "piyasa": "piyasanın mevcut konsensüs görüşü, 2-3 cümle",
    "kendi_gorusum": "senin değerlendirmen, 2-3 cümle",
    "fark_nedeni": "piyasanın göremediği spesifik şey, 1-2 cümle"
  }},
  "catalyst": {{
    "tip": "earnings_normalization|spinoff_restructuring|capital_allocation_change|regulation_change|management_change|asset_monetization|secular_trend_shift",
    "aciklama": "somut mekanizma, 1-2 cümle",
    "timeline_ay": 12-36 arası tam sayı,
    "olasilik": 0.0-1.0
  }},
  "moat_tier": "wide|medium|narrow|none",
  "moat_gerekce": "hangi Helmer power(lar) baskın, 1-2 cümle",
  "invalidation": [
    "1. spesifik ölçülebilir koşul",
    "2. spesifik ölçülebilir koşul"
  ],
  "pre_mortem": [
    {{"senaryo": "açıklama", "olasilik": 0.0-1.0, "kayip_pct": 0.0-1.0}},
    {{"senaryo": "...", "olasilik": 0.0-1.0, "kayip_pct": 0.0-1.0}},
    {{"senaryo": "...", "olasilik": 0.0-1.0, "kayip_pct": 0.0-1.0}}
  ],
  "checklist_ozet": {{
    "base_rate_kabul": true/false,
    "bias_taramasi_temiz": true/false,
    "market_context_uygun": true/false,
    "block_var_mi": true/false
  }},
  "rationale_tr": "Standart bir yatırımcının anlayabileceği dilde, JARGON KULLANMADAN, neden bu kararı aldığını 100-150 kelimeyle açıkla. Sayıları sadece hisse fiyatı ve Kelly % olarak kullan, diğer skor/metrikleri çevir (örn: 'finansal sağlığı güçlü' de, 'Piotroski 8/9' değil). AÇ kararı aldıysan niye güvendiğini, PAS kararıysa neden uzak durduğunu anlat."
}}

ÖNEMLİ:
- Conviction < {_MIN_CONVICTION_FOR_AUTO_PROPOSE} → karar MUTLAKA PAS
- Catalyst somut olmazsa → karar PAS
- invalidation en az 1 madde içermeli
- pre_mortem en az 3 madde içermeli
- rationale_tr boş bırakılamaz
"""


def _find_claude() -> str:
    p = shutil.which("claude")
    if p:
        return p
    cand = Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"
    if cand.exists():
        return str(cand)
    cand = Path(os.path.expanduser("~")) / "AppData" / "Roaming" / "npm" / "claude.cmd"
    if cand.exists():
        return str(cand)
    raise RuntimeError("Claude CLI bulunamadı.")


def _strip_code_fence(text: str) -> str:
    """Claude bazen JSON'u ```json ... ``` içinde dönebilir."""
    t = text.strip()
    if t.startswith("```"):
        # ilk newline'a kadar olan ```json satırını sil
        first_nl = t.find("\n")
        if first_nl > 0:
            t = t[first_nl + 1:]
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()


def _run_claude_json(prompt: str, *, binary: str, timeout: int = 240) -> Optional[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [binary, "-p",
             "--output-format", "text",
             "--append-system-prompt", _SYSTEM_PROMPT],
            input=prompt,
            capture_output=True, text=True, encoding="utf-8",
            timeout=timeout, errors="replace",
            cwd=tmp,
        )
    if result.returncode != 0:
        log.warning("Claude exit=%d: %s", result.returncode, result.stderr[:300])
        return None
    raw = _strip_code_fence(result.stdout)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        log.warning("JSON parse başarısız: %s\n  raw[:300]=%s", e, raw[:300])
        return None


# ---- DB: pending_approvals tablosu --------------------------------------

_APPROVAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS pending_approvals (
    approval_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    created_at DATETIME NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',    -- 'pending' | 'approved' | 'rejected' | 'expired' | 'executed'
    proposed_shares INTEGER,
    proposed_price REAL,
    proposed_dollar REAL,
    conviction INTEGER,
    risk INTEGER,
    kelly_pct REAL,
    proposal_json TEXT,                         -- tam JSON (thesis + catalyst + moat + ...)
    rationale_tr TEXT,
    expires_at DATETIME,
    responded_at DATETIME,
    response_source TEXT,                       -- 'gmail' | 'manual'
    executed_position_id INTEGER
);

CREATE INDEX IF NOT EXISTS idx_pending_approvals_status
    ON pending_approvals(status, created_at DESC);
"""


def _ensure_approval_table(conn):
    conn.executescript(_APPROVAL_SCHEMA)
    conn.commit()


def _save_proposal(conn, proposal: dict) -> int:
    """Pending approval kaydı ekle, approval_id dön."""
    from datetime import timedelta
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    expires = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(timespec="seconds")
    cur = conn.execute(
        """INSERT INTO pending_approvals
           (ticker, created_at, status, proposed_shares, proposed_price,
            proposed_dollar, conviction, risk, kelly_pct,
            proposal_json, rationale_tr, expires_at)
           VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            proposal["ticker"], now,
            proposal.get("shares"),
            proposal.get("spot_price"),
            proposal.get("dolar_miktar"),
            proposal.get("conviction"),
            proposal.get("risk"),
            proposal.get("kelly_pct"),
            json.dumps(proposal, ensure_ascii=False),
            proposal.get("rationale_tr", ""),
            expires,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


# ---- Email ---------------------------------------------------------------

_EMAIL_CSS = """
<style>
  body { font-family: -apple-system, 'Segoe UI', sans-serif; max-width: 700px; margin: 20px auto; color: #222; }
  .card { background: #f9fafb; border-left: 4px solid #3b82f6; padding: 20px 24px; border-radius: 6px; }
  h1 { margin: 0 0 8px 0; color: #111; font-size: 24px; }
  .meta { color: #555; font-size: 14px; margin-bottom: 16px; }
  .rationale { background: #fffbeb; border-left: 4px solid #f59e0b; padding: 14px 18px; border-radius: 4px; margin: 20px 0; font-size: 15px; line-height: 1.55; }
  .numbers { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 20px; font-size: 14px; margin: 16px 0; }
  .numbers dt { color: #666; }
  .numbers dd { margin: 0; font-weight: 600; }
  .cta { background: #dbeafe; border: 2px solid #3b82f6; padding: 16px; border-radius: 6px; text-align: center; font-size: 15px; }
  .cta code { background: #fff; padding: 2px 8px; border-radius: 4px; font-size: 16px; }
  details { margin: 14px 0; }
  summary { cursor: pointer; font-weight: 600; color: #374151; }
  .note { font-size: 12px; color: #999; margin-top: 20px; }
</style>
"""


def _render_proposal_email(proposal: dict) -> str:
    t = proposal["ticker"]
    conv = proposal.get("conviction", 0)
    risk = proposal.get("risk", 0)
    kelly_pct = (proposal.get("kelly_pct") or 0) * 100
    shares = proposal.get("shares", 0)
    spot = proposal.get("spot_price", 0)
    dolar = proposal.get("dolar_miktar", 0)
    thesis = proposal.get("thesis", {})
    catalyst = proposal.get("catalyst", {})
    inv = proposal.get("invalidation", [])
    pm = proposal.get("pre_mortem", [])
    rat = proposal.get("rationale_tr", "")

    inv_list = "".join(f"<li>{html.escape(i)}</li>" for i in inv)
    pm_list = "".join(
        f"<li>{html.escape(s.get('senaryo',''))} "
        f"(olasılık {(s.get('olasilik',0)*100):.0f}%, kayıp ~{(s.get('kayip_pct',0)*100):.0f}%)</li>"
        for s in pm
    )

    return f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">{_EMAIL_CSS}</head>
<body>
<div class="card">
  <h1>{html.escape(t)} — pozisyon önerisi</h1>
  <div class="meta">
    {html.escape(proposal.get("sector", ""))} · Conviction {conv}/5 · Risk {risk}/5 · Kelly %{kelly_pct:.1f}
  </div>

  <div class="rationale">
    <b>Neden bu öneri?</b><br>
    {html.escape(rat)}
  </div>

  <dl class="numbers">
    <dt>Hisse fiyatı</dt><dd>${spot:.2f}</dd>
    <dt>Önerilen adet</dt><dd>{shares} adet</dd>
    <dt>Toplam tutar</dt><dd>${dolar:,.0f}</dd>
    <dt>Portföy payı</dt><dd>%{kelly_pct:.1f}</dd>
    <dt>Moat seviyesi</dt><dd>{html.escape(proposal.get("moat_tier","?"))}</dd>
    <dt>Catalyst</dt><dd>{html.escape(catalyst.get("tip","?"))}, {catalyst.get("timeline_ay",0)} ay</dd>
  </dl>

  <details>
    <summary>Thesis detayı (3-bileşen)</summary>
    <p><b>Piyasa görüşü:</b> {html.escape(thesis.get("piyasa",""))}</p>
    <p><b>Kendi görüşüm:</b> {html.escape(thesis.get("kendi_gorusum",""))}</p>
    <p><b>Fark nedeni:</b> {html.escape(thesis.get("fark_nedeni",""))}</p>
  </details>

  <details>
    <summary>Catalyst detayı</summary>
    <p>{html.escape(catalyst.get("aciklama",""))}<br>
    <i>Timeline: {catalyst.get("timeline_ay",0)} ay · Olasılık: {(catalyst.get("olasilik",0)*100):.0f}%</i></p>
  </details>

  <details>
    <summary>Invalidation criteria (hangi durumda thesis yanlıştır)</summary>
    <ul>{inv_list}</ul>
  </details>

  <details>
    <summary>Pre-mortem senaryoları</summary>
    <ul>{pm_list}</ul>
  </details>

  <div class="cta">
    <b>Onay vermek için bu maile şu şekilde reply at:</b><br><br>
    <code>EVET {t}</code> &nbsp;&nbsp; veya &nbsp;&nbsp; <code>HAYIR {t}</code>
    <br><br>
    <small>Onayın 3 gün içinde gelmezse teklif otomatik iptal olur. Gerçek order ancak "EVET" ile gider.</small>
  </div>

  <div class="note">
    Bu öneri agent'ın otonom analizidir — nihai karar senindir.
    Conviction {conv}/5, Risk {risk}/5 kombinasyonu spec'in half-Kelly matrisinden
    %{kelly_pct:.1f} portföy payına işaret ediyor (tek pozisyon tavanı %15).
  </div>
</div>
</body></html>"""


# ---- Main ---------------------------------------------------------------

def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--tickers", nargs="+")
    p.add_argument("--max", type=int, default=10)
    p.add_argument("--no-email", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="DB'ye yazma, print")
    p.add_argument("--timeout", type=int, default=240)
    args = p.parse_args()

    binary = _find_claude()
    conn = connect()
    _ensure_approval_table(conn)

    # Portfolio değeri (Kelly için)
    state = get_portfolio_state(conn)
    portfolio_value = state.total_value

    try:
        log.info("Layer 1 pipeline...")
        report = run_layer1_pipeline(
            conn, top_n=0, ranking_method="triangle_median",
            include_stage_b=True, include_stage_c=True,
        )
    finally:
        pass  # conn'ı aşağıda kapatmayız

    # Filter
    candidates = report.candidates
    if args.tickers:
        want = {t.upper() for t in args.tickers}
        candidates = [c for c in candidates if c.ticker in want]
    else:
        candidates = [c for c in candidates if _passes_quality_gate(c)]
    if len(candidates) > args.max:
        candidates = candidates[: args.max]

    log.info("İncelenecek candidate: %d", len(candidates))
    ac_count = 0
    pas_count = 0

    for i, c in enumerate(candidates, 1):
        log.info("[%d/%d] %s — Claude otonom karar...", i, len(candidates), c.ticker)
        prompt = _build_prompt(c, portfolio_value=portfolio_value)
        result = _run_claude_json(prompt, binary=binary, timeout=args.timeout)
        if result is None:
            log.warning("  %s: Claude cevap üretemedi, skip", c.ticker)
            continue

        # Karar
        karar = result.get("karar", "PAS")
        # Proposal'a ticker metadata da ekle
        result["sector"] = c.sector
        result["spot_price"] = c.spot_price

        if karar == "AC":
            ac_count += 1
            if args.dry_run:
                log.info("  [DRY] %s AC: %s", c.ticker, result.get("rationale_tr", "")[:100])
                continue
            approval_id = _save_proposal(conn, result)
            log.info("  %s AC — approval_id=%d", c.ticker, approval_id)

            if not args.no_email:
                try:
                    from vi.notifications import send_email
                    html_body = _render_proposal_email(result)
                    subject = (
                        f"[VI] Pozisyon önerisi: {c.ticker} — "
                        f"%{(result.get('kelly_pct',0)*100):.1f} "
                        f"(Conv {result.get('conviction',0)}/Risk {result.get('risk',0)})"
                    )
                    send_email(subject=subject, body=html_body, html=True)
                    log.info("  Email gönderildi: %s", subject)
                except Exception as e:     # noqa: BLE001
                    log.warning("  Email başarısız: %s", e)
        else:
            pas_count += 1
            log.info("  %s PAS: %s", c.ticker, result.get("rationale_tr", "")[:100])

    conn.close()
    log.info("=== Sonuç: %d AÇ, %d PAS, %d toplam ===",
             ac_count, pas_count, len(candidates))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
