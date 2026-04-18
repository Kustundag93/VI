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
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR                                    # noqa: E402
from vi.config.thresholds import DEFAULT_DECISION                  # noqa: E402
from vi.db.connection import connect                              # noqa: E402
from vi.pipeline import run_layer1_pipeline                        # noqa: E402
from vi.pm.actions import (                                        # noqa: E402
    load_pending_pm_decisions,
    mark_pm_decision_processed,
)
from vi.portfolio import get_portfolio_state                       # noqa: E402

log = logging.getLogger(__name__)


# =============================================================================
# Quality gate (deep_dive_email ile aynı) — config.thresholds.DEFAULT_DECISION
# =============================================================================
_MIN_MOS: float = DEFAULT_DECISION.min_mos
_MAX_MOS: float = DEFAULT_DECISION.max_mos
_MIN_PIOTROSKI: int = DEFAULT_DECISION.proposal_min_piotroski
_MAX_RED_FLAG: int = 0
_MIN_CONVICTION_FOR_AUTO_PROPOSE: int = DEFAULT_DECISION.min_conviction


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


# =============================================================================
# Claude headless — structured JSON prompt
# =============================================================================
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
        first_nl = t.find("\n")
        if first_nl > 0:
            t = t[first_nl + 1:]
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()


def _normalize_kelly_pct(raw, ticker: str = "") -> float:
    """Claude bazen `kelly_pct`'i ondalık (0.09) yerine yüzde (9.0) olarak döner.

    Spec: tek pozisyon Kelly tavanı %15 → 0.15. 0.20'nin üzerindeki değerler
    yüzde formatında gelmiş kabul edilip 100'e bölünür. Negatif veya parse-edilemez
    değerler 0.0 → caller karar mantığında bunu PAS'a çevirir.
    """
    if raw is None:
        return 0.0
    try:
        v = float(raw)
    except (TypeError, ValueError):
        log.warning("Kelly parse edilemedi: %s raw=%r → 0.0", ticker, raw)
        return 0.0
    if v < 0:
        log.warning("Kelly negatif: %s %.4f → 0.0", ticker, v)
        return 0.0
    if v > 0.20:
        normalized = v / 100.0
        log.warning(
            "Kelly normalize: %s %.2f → %.4f (yüzde formatından ondalığa)",
            ticker, v, normalized,
        )
        return normalized
    return v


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


# =============================================================================
# DB: pending_approvals table
# =============================================================================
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


# =============================================================================
# Translations — enum → Türkçe plain language
# =============================================================================
_CATALYST_LABELS: dict[str, str] = {
    "earnings_normalization": "Kârlılık normalizasyonu",
    "spinoff_restructuring": "Spinoff / yeniden yapılanma",
    "capital_allocation_change": "Sermaye dağılımı değişikliği",
    "regulation_change": "Regülasyon değişikliği",
    "management_change": "Yönetim değişikliği",
    "asset_monetization": "Varlık monetizasyonu",
    "secular_trend_shift": "Uzun vadeli trend değişimi",
}


_MOAT_LABELS: dict[str, str] = {
    "wide":   "Wide — 15+ yıl sürdürülebilir avantaj",
    "medium": "Medium — yaklaşık 8 yıl rekabet koruması",
    "narrow": "Narrow — yaklaşık 4 yıl zayıf koruma",
    "none":   "None — belirgin moat yok",
}


def _catalyst_label(tip: str) -> str:
    return _CATALYST_LABELS.get(tip, tip.replace("_", " ").title())


def _moat_label(tier: str) -> str:
    return _MOAT_LABELS.get(tier, tier.title() if tier else "—")


def _moat_short(tier: str) -> str:
    return (tier or "—").capitalize()


def _expected_loss(pre_mortem: list) -> float:
    """E[loss] = Σ olasılık × kayıp (olasılık ağırlıklı beklenen kayıp)."""
    total = 0.0
    for s in pre_mortem or []:
        p = s.get("olasilik", 0) or 0
        l = s.get("kayip_pct", 0) or 0
        total += p * l
    return total


def _fetch_company_name(conn, ticker: str) -> str:
    row = conn.execute(
        "SELECT name FROM companies WHERE ticker = ?", (ticker,),
    ).fetchone()
    return row["name"] if row else ""


# =============================================================================
# CSS — weekly/deep_dive paralel, propose-özgü ASK card stili
# =============================================================================
_EMAIL_CSS = """
<style>
  * { box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
    background: #fafaf9;
    color: #1e293b;
    max-width: 780px;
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
    margin: 32px 0 12px 0; padding: 0; border: none;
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
    margin-bottom: 18px;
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

  /* ---------- Agent warning ---------- */
  .agent-warn {
    background: #fef3c7;
    border: 1px solid #fde68a;
    border-left: 4px solid #d97706;
    border-radius: 12px;
    padding: 16px 20px;
    margin: 16px 0 24px 0;
  }
  .agent-warn .head {
    font-size: 11px; font-weight: 700;
    letter-spacing: 0.1em; text-transform: uppercase;
    color: #92400e; margin-bottom: 5px;
  }
  .agent-warn .body {
    font-size: 13.5px; color: #78350f;
    line-height: 1.6; margin: 0;
  }
  .agent-warn .body b { color: #4a2d0a; }

  /* ---------- THE ASK CARD — büyük, prominent ---------- */
  .ask {
    background: #ffffff;
    border: 1px solid #e8eae6;
    border-radius: 14px;
    padding: 26px 28px;
    margin: 20px 0 32px 0;
    box-shadow: 0 1px 3px rgba(15,23,42,0.04);
  }
  .ask-label {
    font-size: 11px; font-weight: 700;
    letter-spacing: 0.12em; text-transform: uppercase;
    color: #0d9488; margin-bottom: 12px;
  }
  .ask-ticker-row {
    margin-bottom: 8px; line-height: 1.2;
  }
  .ask-ticker {
    font-family: 'SF Mono', 'Monaco', 'Consolas', monospace;
    font-weight: 700; font-size: 28px;
    color: #0f172a; letter-spacing: -0.02em;
    margin-right: 12px;
  }
  .ask-name {
    font-size: 18px; font-weight: 600;
    color: #1e293b; letter-spacing: -0.015em;
  }
  .ask-sector {
    font-size: 13px; color: #8a8f85;
    margin-bottom: 20px;
  }
  .ask-order {
    background: #fafaf9;
    border-radius: 10px;
    padding: 18px 22px;
    margin: 16px 0;
    font-size: 17px;
    color: #0f172a;
    text-align: center;
    letter-spacing: -0.01em;
    font-variant-numeric: tabular-nums;
  }
  .ask-order b {
    color: #0d9488; font-weight: 700;
  }
  .ask-order .x { color: #8a8f85; margin: 0 8px; font-weight: 400; }
  .ask-context {
    font-size: 13px; color: #4a5568;
    text-align: center;
    margin: -6px 0 20px 0; line-height: 1.6;
  }
  .ask-context b { color: #0f172a; }

  /* Action pair — EVET / HAYIR */
  .actions {
    display: table; width: 100%;
    border-spacing: 10px 0;
    margin: 16px -10px 10px -10px;
    table-layout: fixed;
  }
  .action {
    display: table-cell;
    width: 50%;
    padding: 16px 14px;
    border-radius: 10px;
    text-align: center;
    vertical-align: top;
    border: 2px solid;
  }
  .action.approve {
    background: #ecfdf5;
    border-color: #0d9488;
  }
  .action.reject {
    background: #fafaf9;
    border-color: #94a3b8;
  }
  .action .label {
    font-size: 10.5px; font-weight: 700;
    letter-spacing: 0.1em; text-transform: uppercase;
    margin-bottom: 8px;
  }
  .action.approve .label { color: #065f46; }
  .action.reject  .label { color: #475569; }
  .action .cmd {
    font-family: 'SF Mono', 'Monaco', monospace;
    font-size: 18px; font-weight: 700;
    letter-spacing: -0.01em;
    margin: 4px 0 6px 0;
  }
  .action.approve .cmd { color: #065f46; }
  .action.reject  .cmd { color: #1e293b; }
  .action .hint {
    font-size: 11.5px;
    color: #4a5568;
    line-height: 1.5;
  }
  .ask-expiry {
    font-size: 12px; color: #8a8f85;
    text-align: center; margin-top: 14px;
    padding-top: 12px;
    border-top: 1px dashed #e8eae6;
  }

  /* ---------- KPI strip (confidence profile) ---------- */
  .kpi-row {
    display: table; width: 100%;
    table-layout: fixed;
    background: #ffffff;
    border: 1px solid #e8eae6;
    border-radius: 12px;
    padding: 14px 0;
    margin: 12px 0;
  }
  .kpi-cell {
    display: table-cell; text-align: center;
    padding: 4px 8px;
    border-right: 1px solid #e8eae6;
    vertical-align: middle;
  }
  .kpi-cell:last-child { border-right: none; }
  .kpi-num {
    font-size: 20px; font-weight: 700;
    color: #0f172a; line-height: 1.15;
    letter-spacing: -0.02em;
    font-variant-numeric: tabular-nums;
  }
  .kpi-label {
    font-size: 10.5px; font-weight: 600;
    color: #8a8f85; letter-spacing: 0.08em;
    text-transform: uppercase; margin-top: 4px;
  }

  /* ---------- Section block (generic) ---------- */
  .section-block {
    background: #ffffff;
    border: 1px solid #e8eae6;
    border-radius: 12px;
    padding: 20px 22px;
    margin: 12px 0;
  }
  .section-block h3 { margin-bottom: 10px; }
  .section-block .lede {
    font-size: 13.5px; color: #4a5568;
    margin: 4px 0 12px 0;
  }
  .section-block p {
    font-size: 14.5px; color: #1e293b;
    line-height: 1.7; margin: 0 0 10px 0;
  }
  .section-block p:last-child { margin-bottom: 0; }

  /* ---------- Rationale ---------- */
  .rationale-prose {
    font-size: 15px; color: #1e293b;
    line-height: 1.75; margin: 0;
  }

  /* ---------- Catalyst meta pills ---------- */
  .pill-row {
    margin-top: 10px;
  }
  .pill {
    display: inline-block;
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 12.5px;
    font-weight: 600;
    margin-right: 6px;
    margin-bottom: 4px;
    background: #f1f5f9;
    color: #334155;
    font-variant-numeric: tabular-nums;
  }
  .pill.time { background: #e0e7ff; color: #3730a3; }
  .pill.prob { background: #ecfdf5; color: #065f46; }

  /* ---------- Pre-mortem table ---------- */
  table.premortem {
    width: 100%;
    border-collapse: separate; border-spacing: 0;
    margin-top: 8px;
    font-size: 13.5px;
  }
  table.premortem th {
    background: transparent;
    text-align: left;
    font-size: 11px; font-weight: 700;
    letter-spacing: 0.07em; text-transform: uppercase;
    color: #8a8f85;
    padding: 6px 10px 8px 10px;
    border-bottom: 1px solid #e8eae6;
  }
  table.premortem th.num { text-align: right; }
  table.premortem td {
    padding: 10px;
    border-bottom: 1px solid #f1f5f9;
    color: #1e293b;
    line-height: 1.5;
  }
  table.premortem td.num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    font-weight: 600;
  }
  table.premortem tr:last-child td { border-bottom: none; }
  table.premortem tfoot td {
    border-top: 2px solid #e8eae6;
    border-bottom: none;
    padding-top: 12px;
    color: #1e293b;
  }
  table.premortem tfoot .expected {
    color: #c2410c; font-weight: 700;
    font-size: 15px;
  }

  /* ---------- Invalidation list ---------- */
  ul.invalidation {
    margin: 8px 0 0 0;
    padding-left: 22px;
  }
  ul.invalidation li {
    margin: 6px 0;
    color: #1e293b;
    line-height: 1.6;
    font-size: 14px;
  }

  /* ---------- Thesis grid (3 rows) ---------- */
  .thesis-grid { margin-top: 10px; }
  .thesis-row {
    padding: 10px 0;
    border-bottom: 1px solid #f1f5f9;
  }
  .thesis-row:last-child { border-bottom: none; padding-bottom: 0; }
  .thesis-row:first-child { padding-top: 0; }
  .thesis-label {
    font-size: 11px; font-weight: 700;
    letter-spacing: 0.08em; text-transform: uppercase;
    color: #64748b;
    margin-bottom: 4px;
  }
  .thesis-text {
    font-size: 14.5px; color: #1e293b;
    line-height: 1.65;
  }

  /* ---------- Ask repeat (bottom) ---------- */
  .ask.bottom {
    margin-top: 36px;
    background: #f8f7f4;
    border: 1px solid #d4d8d4;
  }
  .ask.bottom .ask-label { color: #475569; }
  .ask.bottom .ask-title {
    font-size: 17px; font-weight: 700;
    color: #0f172a; margin-bottom: 8px;
    letter-spacing: -0.015em;
  }
  .ask.bottom .ask-desc {
    font-size: 14px; color: #4a5568;
    line-height: 1.6; margin-bottom: 6px;
  }

  /* ---------- Methodology ---------- */
  .methodology {
    background: #ffffff; border: 1px solid #e8eae6;
    border-radius: 12px; padding: 20px 22px;
  }
  .methodology .terms {
    font-size: 13px; margin: 0;
  }
  .methodology .terms dt {
    font-weight: 700; color: #334155;
    margin-top: 10px;
    font-size: 13px;
    letter-spacing: -0.005em;
  }
  .methodology .terms dt:first-child { margin-top: 0; }
  .methodology .terms dd {
    color: #4a5568; margin: 2px 0 0 0;
    line-height: 1.65; font-size: 13px;
  }
  .methodology-close {
    margin-top: 16px; padding-top: 12px;
    border-top: 1px dashed #e8eae6;
    font-size: 12.5px; color: #4a5568; line-height: 1.6;
  }
  .methodology-close b { color: #0f172a; }

  /* ---------- Footer ---------- */
  footer {
    margin-top: 36px; padding-top: 16px;
    border-top: 1px solid #e8eae6;
    font-size: 11.5px; color: #8a8f85;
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
def _render_header(ticker: str, company_name: str, now: datetime) -> str:
    months = [
        "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
        "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
    ]
    date_str = f"{now.day} {months[now.month - 1]} {now.year}"
    subtitle = f"{ticker}" + (f" · {company_name}" if company_name else "")
    return f"""
    <div class="doc-header">
      <div class="brand">VI Pozisyon Önerisi</div>
      <div class="title">Onay Gerekiyor — {html.escape(subtitle)}</div>
      <div class="date">{date_str}</div>
    </div>"""


def _render_agent_warning() -> str:
    return """
    <div class="agent-warn">
      <div class="head">⚠️ Agent önerisi — nihai karar senin</div>
      <p class="body">
        Aşağıdaki thesis, moat ve Kelly değerlendirmeleri <b>Claude'un otomatik
        ön önerileridir</b>. Onayladığında IBKR <b>paper hesabına</b> order
        gönderilir (gerçek para değil; süreç test ediliyor). Her karar
        <b>decision_logs</b>'a düşer.
      </p>
    </div>"""


def _render_ask_card(
    proposal: dict, company_name: str, portfolio_value: float,
) -> str:
    t = proposal["ticker"]
    shares = int(proposal.get("shares") or 0)
    spot = float(proposal.get("spot_price") or 0)
    dolar = float(proposal.get("dolar_miktar") or (shares * spot))
    kelly_pct = (proposal.get("kelly_pct") or 0) * 100
    sector = proposal.get("sector", "") or "—"

    # Portföy context
    if portfolio_value and portfolio_value > 0:
        port_line = (
            f'Portföyün <b>%{kelly_pct:.1f}</b>\'ı '
            f'· toplam portföy ≈ <b>${portfolio_value:,.0f}</b>'
        )
    else:
        port_line = f'Kelly matrisi önerisi: <b>%{kelly_pct:.1f}</b>'

    return f"""
    <div class="ask">
      <div class="ask-label">🎯 Onay gerekiyor</div>

      <div class="ask-ticker-row">
        <span class="ask-ticker">{html.escape(t)}</span>
        <span class="ask-name">{html.escape(company_name) if company_name else ""}</span>
      </div>
      <div class="ask-sector">{html.escape(sector)}</div>

      <div class="ask-order">
        <b>{shares} adet</b>
        <span class="x">×</span>
        <b>${spot:,.2f}</b>
        <span class="x">=</span>
        <b>${dolar:,.0f}</b>
      </div>
      <div class="ask-context">{port_line}</div>

      <div class="actions">
        <div class="action approve">
          <div class="label">✓ Onayla</div>
          <div class="cmd">EVET {html.escape(t)}</div>
          <div class="hint">Reply at — paper order gider</div>
        </div>
        <div class="action reject">
          <div class="label">✗ Reddet</div>
          <div class="cmd">HAYIR {html.escape(t)}</div>
          <div class="hint">Reply at — teklif iptal</div>
        </div>
      </div>

      <div class="ask-expiry">
        ⏰ 3 gün içinde yanıt gelmezse teklif otomatik iptal olur.
      </div>
    </div>"""


def _render_kpi_strip(proposal: dict) -> str:
    conv = int(proposal.get("conviction", 0) or 0)
    risk = int(proposal.get("risk", 0) or 0)
    kelly_pct = (proposal.get("kelly_pct") or 0) * 100
    moat = _moat_short(proposal.get("moat_tier", ""))
    timeline = int((proposal.get("catalyst") or {}).get("timeline_ay", 0) or 0)

    return f"""
    <div class="kpi-row">
      <div class="kpi-cell">
        <div class="kpi-num">{conv}/5</div>
        <div class="kpi-label">Güven</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-num">{risk}/5</div>
        <div class="kpi-label">Risk</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-num">{html.escape(moat)}</div>
        <div class="kpi-label">Moat</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-num">~{timeline} ay</div>
        <div class="kpi-label">Catalyst</div>
      </div>
    </div>"""


def _render_rationale(proposal: dict) -> str:
    rat = proposal.get("rationale_tr", "")
    if not rat:
        return ""
    return f"""
    <div class="section-block">
      <h3>Neden bu öneri?</h3>
      <p class="rationale-prose">{html.escape(rat)}</p>
    </div>"""


def _render_catalyst(proposal: dict) -> str:
    cat = proposal.get("catalyst") or {}
    tip = cat.get("tip", "")
    aciklama = cat.get("aciklama", "")
    timeline = int(cat.get("timeline_ay", 0) or 0)
    olasilik = cat.get("olasilik")

    if not aciklama and not tip:
        return ""

    pills_html = f'<span class="pill time">~{timeline} ay</span>'
    if isinstance(olasilik, (int, float)):
        pills_html += f'<span class="pill prob">Olasılık %{olasilik*100:.0f}</span>'

    return f"""
    <div class="section-block">
      <h3>Bu pozisyon ne zaman çalışır?</h3>
      <p class="lede"><b>Katalizör tipi:</b> {html.escape(_catalyst_label(tip))}</p>
      <p>{html.escape(aciklama)}</p>
      <div class="pill-row">{pills_html}</div>
    </div>"""


def _render_premortem(proposal: dict) -> str:
    pm = proposal.get("pre_mortem") or []
    if not pm:
        return ""

    rows = []
    for s in pm:
        senaryo = s.get("senaryo", "")
        olasilik = (s.get("olasilik", 0) or 0) * 100
        kayip = (s.get("kayip_pct", 0) or 0) * 100
        rows.append(f"""
          <tr>
            <td>{html.escape(senaryo)}</td>
            <td class="num">%{olasilik:.0f}</td>
            <td class="num">%{kayip:.0f}</td>
          </tr>""")

    exp_loss_pct = _expected_loss(pm) * 100

    return f"""
    <div class="section-block">
      <h3>Yanlış giderse?</h3>
      <p class="lede">Her senaryo için olasılık × kayıp hesaplanır.
      Toplamları beklenen kayıp değerini verir.</p>
      <table class="premortem">
        <thead>
          <tr>
            <th>Senaryo</th>
            <th class="num">Olasılık</th>
            <th class="num">Kayıp</th>
          </tr>
        </thead>
        <tbody>{"".join(rows)}
        </tbody>
        <tfoot>
          <tr>
            <td><b>Beklenen kayıp</b><br><span style="font-size:12px;color:#8a8f85;font-weight:400;">olasılık ağırlıklı toplam</span></td>
            <td></td>
            <td class="num expected">%{exp_loss_pct:.1f}</td>
          </tr>
        </tfoot>
      </table>
    </div>"""


def _render_invalidation(proposal: dict) -> str:
    inv = proposal.get("invalidation") or []
    if not inv:
        return ""
    items = "".join(f"<li>{html.escape(i)}</li>" for i in inv)
    return f"""
    <div class="section-block">
      <h3>Hangi durumda pozisyonu satarım?</h3>
      <p class="lede">Thesis aşağıdaki koşullardan biri gerçekleşirse bozulur
      — pozisyon otomatik gözden geçirmeye girer.</p>
      <ul class="invalidation">{items}</ul>
    </div>"""


def _render_thesis(proposal: dict) -> str:
    th = proposal.get("thesis") or {}
    piyasa = th.get("piyasa", "")
    kendi = th.get("kendi_gorusum", "")
    fark = th.get("fark_nedeni", "")
    moat_g = proposal.get("moat_gerekce", "")

    if not any([piyasa, kendi, fark]):
        return ""

    rows = []
    if piyasa:
        rows.append(f"""
        <div class="thesis-row">
          <div class="thesis-label">Piyasa Görüşü</div>
          <div class="thesis-text">{html.escape(piyasa)}</div>
        </div>""")
    if kendi:
        rows.append(f"""
        <div class="thesis-row">
          <div class="thesis-label">Kendi Görüşüm</div>
          <div class="thesis-text">{html.escape(kendi)}</div>
        </div>""")
    if fark:
        rows.append(f"""
        <div class="thesis-row">
          <div class="thesis-label">Farkın Nedeni</div>
          <div class="thesis-text">{html.escape(fark)}</div>
        </div>""")

    moat_block = ""
    if moat_g:
        moat_full = _moat_label(proposal.get("moat_tier", ""))
        moat_block = f"""
        <div class="thesis-row">
          <div class="thesis-label">Moat Değerlendirmesi</div>
          <div class="thesis-text"><b>{html.escape(moat_full)}</b><br>{html.escape(moat_g)}</div>
        </div>"""

    return f"""
    <div class="section-block">
      <h3>Thesis detayı</h3>
      <div class="thesis-grid">{"".join(rows)}{moat_block}
      </div>
    </div>"""


def _render_ask_bottom(ticker: str) -> str:
    return f"""
    <div class="ask bottom">
      <div class="ask-label">Karar vakti</div>
      <div class="ask-title">Onay ya da ret?</div>
      <p class="ask-desc">Yukarıdaki detayları gördün. Kararın için bu maile reply at:</p>
      <div class="actions">
        <div class="action approve">
          <div class="label">✓ Onayla</div>
          <div class="cmd">EVET {html.escape(ticker)}</div>
          <div class="hint">Paper order gider</div>
        </div>
        <div class="action reject">
          <div class="label">✗ Reddet</div>
          <div class="cmd">HAYIR {html.escape(ticker)}</div>
          <div class="hint">Teklif iptal</div>
        </div>
      </div>
      <div class="ask-expiry">⏰ 3 gün içinde yanıt yoksa otomatik iptal.</div>
    </div>"""


def _render_methodology() -> str:
    return """
    <div class="methodology">
      <dl class="terms">
        <dt>Güven (Conviction, 1–5)</dt>
        <dd>Thesis'e güven derecesi. 5 = çok güçlü (tanıdık sektör + somut data). 4 = güçlü. 3 = ortalama. Spec gereği <b>≥4 olmadan otonom öneri çıkmaz</b>.</dd>
        <dt>Risk (1–5)</dt>
        <dd>Pozisyonun risk profili. 1 = defensive/öngörülebilir (consumer staples, utilities). 5 = oynak/belirsiz (early-stage, cyclical).</dd>
        <dt>Kelly %</dt>
        <dd>Güven × Risk matrisinden çıkan pozisyon boyutu. <b>Half-Kelly</b> kullanılır (full Kelly aşırı). Tek pozisyon tavanı %15.</dd>
        <dt>Moat</dt>
        <dd>Şirketin rekabet avantajı süresi. <b>Wide</b>=15+ yıl, <b>Medium</b>=~8 yıl, <b>Narrow</b>=~4 yıl, <b>None</b>=0. DCF'nin fade süresini bu belirler.</dd>
        <dt>Catalyst</dt>
        <dd>12–36 ay içinde değer realizasyonunu tetikleyecek somut olay. Katalizörsüz pozisyon açılmaz (Klarman kuralı).</dd>
        <dt>Invalidation</dt>
        <dd>Thesis'in YANLIŞ olduğunu ispatlayacak ölçülebilir koşul. Tetiklenirse pozisyon gözden geçirmeye alınır.</dd>
        <dt>Beklenen kayıp</dt>
        <dd>Pre-mortem senaryolarının olasılık × kayıp toplamı. Olasılık ağırlıklı "worst case" göstergesi.</dd>
      </dl>
      <div class="methodology-close">
        <b>Paper trading:</b> Onay verirsen IBKR <b>paper</b> hesabına order
        gider — gerçek para değil. Süreç + karar disiplini test ediliyor.
      </div>
    </div>"""


# =============================================================================
# Full email renderer
# =============================================================================
def _render_proposal_email(
    proposal: dict, company_name: str, portfolio_value: float,
) -> str:
    ticker = proposal["ticker"]
    now = datetime.now(timezone.utc)

    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light only">
<meta name="supported-color-schemes" content="light">
<title>VI Pozisyon Önerisi — {html.escape(ticker)}</title>
{_EMAIL_CSS}
</head>
<body>

  {_render_header(ticker, company_name, now)}

  {_render_agent_warning()}

  {_render_ask_card(proposal, company_name, portfolio_value)}

  <h2>Karar Profili</h2>
  {_render_kpi_strip(proposal)}

  <h2>Analiz</h2>
  {_render_rationale(proposal)}
  {_render_catalyst(proposal)}
  {_render_premortem(proposal)}
  {_render_invalidation(proposal)}
  {_render_thesis(proposal)}

  {_render_ask_bottom(ticker)}

  <h2>Kavramlar</h2>
  {_render_methodology()}

  <footer>
    VI Agent · {now.strftime('%Y-%m-%d')}<br>
    Paper trading · IBKR · Her karar <code>decision_logs</code>'a düşer
  </footer>

</body>
</html>"""


# =============================================================================
# main
# =============================================================================
def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--tickers", nargs="+")
    p.add_argument("--max", type=int, default=10)
    p.add_argument("--no-email", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="DB'ye yazma, print")
    p.add_argument("--timeout", type=int, default=240)
    p.add_argument(
        "--from-pm-decisions", action="store_true",
        help=(
            "Layer 1 quality-gate yerine pending_pm_decisions tablosundaki "
            "PM-onaylı new_open aksiyonlarını al. Her ticker için PM rationale "
            "+ target_pct Claude prompt'una girer, sonrasında processed işaretlenir."
        ),
    )
    args = p.parse_args()

    binary = _find_claude()
    conn = connect()
    _ensure_approval_table(conn)

    # Portfolio değeri (Kelly için)
    state = get_portfolio_state(conn)
    portfolio_value = state.total_value
    open_tickers = {p.ticker for p in state.open_positions}

    # PM decisions map (ticker → decision dict); --from-pm-decisions modunda dolar
    pm_decisions: dict[str, dict] = {}
    pm_run_id: Optional[str] = None

    if args.from_pm_decisions:
        pending = load_pending_pm_decisions(
            conn, action_filter=("new_open",),
        )
        if not pending:
            log.info("pending_pm_decisions'ta new_open yok — çıkış.")
            conn.close()
            return 0
        pm_run_id = pending[0]["pm_run_id"]
        pm_decisions = {r["ticker"]: r for r in pending}
        log.info(
            "PM moduna alındı: run=%s, %d new_open ticker",
            pm_run_id, len(pm_decisions),
        )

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
    if args.from_pm_decisions:
        # PM-approved ticker listesi ile kesiş
        want = set(pm_decisions.keys())
        candidates = [c for c in candidates if c.ticker in want]
        missing = want - {c.ticker for c in candidates}
        if missing:
            log.warning(
                "PM önerdi ama Layer 1'de bulunamadı: %s — skipping",
                sorted(missing),
            )
    elif args.tickers:
        want = {t.upper() for t in args.tickers}
        candidates = [c for c in candidates if c.ticker in want]
    else:
        candidates = [c for c in candidates if _passes_quality_gate(c)]
        # Zaten açık pozisyonları filtrele (duplicate öneri önleme)
        before = len(candidates)
        candidates = [c for c in candidates if c.ticker not in open_tickers]
        if before != len(candidates):
            log.info(
                "Açık pozisyonlar filtrelendi: %d → %d",
                before, len(candidates),
            )
    if len(candidates) > args.max:
        candidates = candidates[: args.max]

    log.info("İncelenecek candidate: %d", len(candidates))
    ac_count = 0
    pas_count = 0

    # Claude çağrıları paralel — her aday bağımsız subprocess.
    # Max plan: 32 muhafazakar RAM tavanı (~3 GB); pratikte aday_sayısı kadar.
    max_workers = min(len(candidates), 32) if candidates else 1

    def _claude_for(c):
        prompt = _build_prompt(c, portfolio_value=portfolio_value)
        if args.from_pm_decisions and c.ticker in pm_decisions:
            pm = pm_decisions[c.ticker]
            pm_target = pm.get("target_pct") or 0.0
            pm_rationale = pm.get("rationale") or ""
            prompt += (
                "\n\n# PM Subagent (upstream) kararı\n"
                f"- PM bu ticker için 'new_open' önerdi, target_pct={pm_target:.4f}\n"
                f"- PM rationale: {pm_rationale}\n"
                "- Sen tam thesis + catalyst + moat + invalidation + pre_mortem üret.\n"
                f"- Kelly önerin PM target'ına yakın olmalı (aşağı sapabilir): {pm_target:.4f}\n"
            )
        return _run_claude_json(prompt, binary=binary, timeout=args.timeout)

    log.info("Claude paralel çağrı: %d worker", max_workers)
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        results_list = list(ex.map(_claude_for, candidates))

    # Side effect'ler (DB save + email) main thread'de sırayla — yarış koşulu yok
    for i, (c, result) in enumerate(zip(candidates, results_list), 1):
        log.info("[%d/%d] %s — Claude cevap işleniyor...", i, len(candidates), c.ticker)
        if result is None:
            log.warning("  %s: Claude cevap üretemedi, skip", c.ticker)
            continue

        # Kelly güvenlik normalizasyonu — yüzde/ondalık karışıklığı düzelt
        result["kelly_pct"] = _normalize_kelly_pct(result.get("kelly_pct"), c.ticker)

        # Karar
        karar = result.get("karar", "PAS")
        # Proposal'a metadata ekle
        result["sector"] = c.sector
        result["spot_price"] = c.spot_price
        result["portfolio_value"] = portfolio_value

        if karar == "AC":
            ac_count += 1
            if args.dry_run:
                log.info("  [DRY] %s AC: %s", c.ticker, result.get("rationale_tr", "")[:100])
                continue
            approval_id = _save_proposal(conn, result)
            log.info("  %s AC — approval_id=%d", c.ticker, approval_id)

            # PM moduysa decision'ı processed işaretle
            if args.from_pm_decisions and pm_run_id:
                mark_pm_decision_processed(
                    conn, pm_run_id=pm_run_id, ticker=c.ticker,
                )

            if not args.no_email:
                try:
                    from vi.notifications import send_email
                    company_name = _fetch_company_name(conn, c.ticker)
                    html_body = _render_proposal_email(
                        result, company_name, portfolio_value,
                    )
                    shares = int(result.get("shares") or 0)
                    spot = float(result.get("spot_price") or 0)
                    dolar = float(result.get("dolar_miktar") or (shares * spot))
                    kelly_pct = (result.get("kelly_pct") or 0) * 100
                    subject = (
                        f"[VI] Onay gerekiyor: {c.ticker} "
                        f"{shares} adet (${dolar:,.0f} · %{kelly_pct:.1f} portföy)"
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
