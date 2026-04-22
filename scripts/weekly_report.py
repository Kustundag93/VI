"""Haftalık Layer 1 tarama raporu — tek komut, HTML çıktı, tarayıcıda açılır.

Kullanım:
    python scripts/weekly_report.py
    python scripts/weekly_report.py --top 20
    python scripts/weekly_report.py --no-open    # sadece dosya, tarayıcı açma
    python scripts/weekly_report.py --email      # Gmail'e HTML body gönder

Çıktı:
    data/reports/weekly_YYYY-MM-DD.html
    6 bölümlü modern research-report layout — light + dark mode uyumlu.
"""
from __future__ import annotations

import argparse
import html
import logging
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import _bootstrap  # noqa: F401

from vi.config import DATA_DIR                              # noqa: E402
from vi.config.thresholds import DEFAULT_DECISION            # noqa: E402
from vi.db import connect                        # noqa: E402
from vi.format import fmt_money as _fmt_money                # noqa: E402
from vi.format import fmt_pct                                # noqa: E402
from vi.metrics.qarp import QarpSnapshot, compute_qarp_snapshot  # noqa: E402
from vi.monitoring.weekly import run_weekly_monitoring       # noqa: E402
from vi.pipeline import run_layer1_pipeline                  # noqa: E402
from vi.scheduler.freshness import get_data_freshness       # noqa: E402

log = logging.getLogger(__name__)


# =============================================================================
# CSS — tek palet, flat renk, tutarlı hiyerarşi, dark mode uyumlu
# =============================================================================
_CSS = """
<style>
  /* ---------- Reset & base ---------- */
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
    margin: 36px 0 14px 0; padding: 0;
    border: none;
  }
  h3 {
    font-size: 16px; font-weight: 700;
    color: #0f172a; margin: 0;
    letter-spacing: -0.01em;
  }
  p { margin: 0 0 10px 0; }
  code {
    font-family: 'SF Mono', 'Monaco', 'Consolas', 'Liberation Mono', monospace;
  }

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
  .doc-header .date {
    font-size: 13px; color: #8a8f85; margin-top: 4px;
  }

  /* ---------- Status line (freshness) ---------- */
  .status-line {
    font-size: 13px; margin: 12px 0 20px 0;
    padding: 8px 14px; border-radius: 8px;
    background: #f4f4f0; color: #4a5568;
  }
  .status-line.ok { background: #f0f7f0; color: #2d6b50; }
  .status-line.stale { background: #fdf2e9; color: #8a4a17; }

  /* ---------- Banner (KPI strip + verdict) ---------- */
  .banner {
    background: #ffffff;
    border: 1px solid #e8eae6;
    border-radius: 12px;
    padding: 22px 24px;
    margin: 8px 0 28px 0;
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
  .kpi-num.strong { color: #0d9488; }
  .kpi-num.radar  { color: #64748b; }
  .kpi-num.caution { color: #c2410c; }
  .kpi-num.flow   { color: #475569; font-size: 18px; }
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

  /* ---------- Candidate cards (Strong) ---------- */
  .candidate {
    background: #ffffff;
    border: 1px solid #e8eae6;
    border-left: 3px solid #0d9488;
    border-radius: 12px;
    padding: 18px 20px;
    margin-bottom: 12px;
  }
  .cand-head {
    display: table; width: 100%;
    margin-bottom: 14px;
  }
  .cand-ticker-col {
    display: table-cell; vertical-align: middle;
    width: 88px;
  }
  .cand-ticker {
    font-family: 'SF Mono', 'Monaco', 'Consolas', monospace;
    font-weight: 700; font-size: 20px;
    color: #0f172a; letter-spacing: -0.01em;
  }
  .cand-info { display: table-cell; vertical-align: middle; }
  .cand-name {
    font-size: 15px; font-weight: 600;
    color: #1e293b; letter-spacing: -0.008em;
  }
  .cand-sector {
    font-size: 12.5px; color: #8a8f85;
    margin-top: 2px;
  }
  .cand-metrics {
    display: table; width: 100%;
    background: #fafaf9;
    border-radius: 8px;
    padding: 12px 0;
    margin-bottom: 12px;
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
  .cand-action {
    font-size: 13px; color: #4a5568;
    padding-top: 12px;
    border-top: 1px dashed #e8eae6;
    line-height: 1.6;
  }
  .cand-action code {
    background: #0f172a; color: #f1f5f9;
    padding: 3px 10px; border-radius: 6px;
    font-size: 12px; margin-left: 4px;
  }

  /* ---------- Empty state (no strong candidates) ---------- */
  .empty-state {
    background: #ffffff; border: 1px dashed #d4d8d4;
    border-radius: 12px; padding: 24px;
    text-align: center; color: #4a5568;
  }
  .empty-state b { display: block; color: #1e293b; margin-bottom: 6px; font-size: 15px; }
  .empty-state p { font-size: 13.5px; margin: 0; }

  /* ---------- Watchlist card (Radar / Caution) ---------- */
  .watchlist-card {
    background: #ffffff; border: 1px solid #e8eae6;
    border-radius: 12px; padding: 18px 20px;
    margin-bottom: 12px;
  }
  .watchlist-card.radar   { border-left: 3px solid #94a3b8; }
  .watchlist-card.caution { border-left: 3px solid #c2410c; }
  .watchlist-card .head {
    margin-bottom: 12px;
  }
  .watchlist-card h3 {
    font-size: 15px; display: inline-block; margin: 0;
  }
  .badge {
    display: inline-block; padding: 2px 9px;
    border-radius: 6px; font-size: 11px;
    font-weight: 700; letter-spacing: 0.04em;
    margin-left: 8px; vertical-align: middle;
  }
  .badge.radar   { background: #f1f5f9; color: #475569; }
  .badge.caution { background: #fdf2e9; color: #9a3412; }
  .watchlist-card .sub {
    font-size: 13px; color: #4a5568;
    margin: 6px 0 10px 0; line-height: 1.55;
  }
  table.watchlist {
    width: 100%; border-collapse: separate;
    border-spacing: 0; font-size: 13px; margin-top: 4px;
  }
  table.watchlist th {
    background: transparent; text-align: left;
    font-weight: 700; font-size: 10.5px;
    letter-spacing: 0.07em; text-transform: uppercase;
    color: #8a8f85; padding: 6px 10px 8px 10px;
    border-bottom: 1px solid #e8eae6;
  }
  table.watchlist th.num-head { text-align: right; }
  table.watchlist td {
    padding: 10px; border-bottom: 1px solid #f1f5f9;
    vertical-align: middle;
  }
  table.watchlist tr:last-child td { border-bottom: none; }
  table.watchlist td.t-ticker {
    font-family: 'SF Mono', 'Monaco', monospace;
    font-weight: 700; color: #0f172a;
    font-size: 13px;
  }
  table.watchlist td.t-name { color: #4a5568; font-size: 13px; }
  table.watchlist td.t-sector { color: #8a8f85; font-size: 12.5px; }
  table.watchlist td.t-num {
    font-variant-numeric: tabular-nums;
    text-align: right; font-weight: 600;
  }
  table.watchlist td.t-num.pos  { color: #0d9488; }
  table.watchlist td.t-num.neg  { color: #b91c1c; }
  table.watchlist td.t-num.warn { color: #c2410c; }

  /* ---------- Alert cards (monitoring) ---------- */
  .alert-card {
    border: 1px solid; border-radius: 12px;
    padding: 18px 22px; margin-bottom: 12px;
  }
  .alert-card.info { background: #f4f6fa; border-color: #e2e6ee; color: #1e293b; }
  .alert-card.warn { background: #fdf2e9; border-color: #f5d7b4; color: #4a2d0a; }
  .alert-card.crit { background: #fef2f2; border-color: #f4cccc; color: #4a0a0a; }
  .alert-card > .alert-head {
    font-size: 13px; font-weight: 700;
    letter-spacing: 0.02em; margin-bottom: 4px;
    display: block;
  }
  .mon-block { margin-top: 14px; }
  .mon-block + .mon-block {
    border-top: 1px dashed rgba(15,23,42,0.1);
    padding-top: 16px; margin-top: 18px;
  }
  .mon-heading {
    font-size: 15px; font-weight: 700;
    margin-bottom: 6px; color: inherit;
    letter-spacing: -0.008em;
  }
  .mon-lede {
    font-size: 13.5px; line-height: 1.65;
    margin-bottom: 12px;
  }
  .mon-example {
    background: rgba(255,255,255,0.6);
    border-radius: 8px; padding: 10px 14px;
    margin: 10px 0; font-size: 12.5px;
  }
  .mon-example .label {
    font-weight: 700; display: block; margin-bottom: 6px;
    color: #0f172a;
  }
  .mon-example ul { margin: 4px 0 0 0; padding-left: 20px; color: #4a5568; }
  .mon-example li { margin: 4px 0; line-height: 1.55; }
  .mon-list { font-size: 13.5px; margin-top: 12px; }
  .mon-list .label {
    font-weight: 700; display: block; margin-bottom: 6px;
  }
  .mon-list ul { margin: 4px 0 0 0; padding-left: 20px; }
  .mon-list li { margin: 3px 0; line-height: 1.5; }
  .mon-list li b {
    font-family: 'SF Mono', 'Monaco', monospace;
    letter-spacing: 0;
  }
  .mon-list .co { color: #4a5568; font-weight: 500; }
  .mon-list .meta { color: #8a8f85; font-size: 12px; }
  .mon-action {
    background: rgba(255,255,255,0.6);
    border-radius: 8px; padding: 10px 14px;
    margin-top: 12px; font-size: 13px; line-height: 1.55;
  }
  .mon-action code {
    background: #0f172a; color: #f1f5f9;
    padding: 2px 7px; border-radius: 4px; font-size: 11.5px;
  }

  /* ---------- Methodology (consolidated reference) ---------- */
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
    font-size: 12px; letter-spacing: 0;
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
  .methodology-close code {
    background: #fafaf9; color: #1e293b;
    padding: 1px 6px; border-radius: 4px;
    font-size: 11.5px; border: 1px solid #e8eae6;
  }

  /* ---------- Footer ---------- */
  footer {
    margin-top: 48px; padding-top: 20px;
    border-top: 1px solid #e8eae6;
    font-size: 12px; color: #8a8f85;
    text-align: center; line-height: 1.7;
    letter-spacing: 0.01em;
  }
  footer code {
    background: #fafaf9; color: #4a5568;
    padding: 1px 6px; border-radius: 4px;
    font-size: 11px;
  }

  /* =================================================================
     FORCE LIGHT MODE — email client'ın kendi dark mode'una izin verme
     Profesyonel email pattern: tasarım tek modda kilitli, render stabil
     ================================================================= */
  :root { color-scheme: light; }
  body { color-scheme: light; }
</style>
"""


# =============================================================================
# Utility helpers
# =============================================================================
def _mos_signal(mos: float | None) -> str:
    """Metric-val class: pos / warn / neg / '' (neutral)."""
    if mos is None:
        return ""
    pct = mos * 100
    if pct >= 20:
        return "pos"
    if pct > 0:
        return "warn"
    return "neg"


def _pi_signal(pi: int | None) -> str:
    if pi is None:
        return ""
    if pi >= 7:
        return "pos"
    if pi >= 5:
        return "warn"
    return "neg"


def _rf_signal(rf: int | None) -> str:
    if rf is None:
        return ""
    if rf == 0:
        return "pos"
    if rf <= 2:
        return "warn"
    return "neg"


def _fetch_compounder_signals(conn, tickers: list[str]) -> dict[str, float]:
    """{ticker: compounder_signal_code} — en son incremental_roic_signal değeri.

    vi.metrics.runner encode:
      2.0 = capital_returning, 1.0 = capital_light, 0.0 = normal, -1.0 = shrinking.
    Dict'te yer almayan ticker → henüz hesaplanmamış.
    """
    if not tickers:
        return {}
    placeholders = ",".join("?" * len(tickers))
    rows = conn.execute(
        f"""SELECT ticker, value FROM company_metrics
            WHERE metric_name = 'incremental_roic_signal'
              AND ticker IN ({placeholders})
              AND (ticker, fiscal_year) IN (
                  SELECT ticker, MAX(fiscal_year) FROM company_metrics
                  WHERE metric_name = 'incremental_roic_signal'
                    AND ticker IN ({placeholders})
                  GROUP BY ticker
              )""",
        list(tickers) + list(tickers),
    ).fetchall()
    return {r["ticker"]: float(r["value"]) for r in rows if r["value"] is not None}


def _compounder_badge(signal: Optional[float]) -> str:
    """Sinyal kodu → HTML rozet. Normal/None ise boş string."""
    if signal == 2.0:
        return ('<span style="display:inline-block;padding:2px 8px;margin-left:6px;'
                'background:#fef3c7;color:#92400e;border-radius:4px;'
                'font-size:11px;font-weight:600;" '
                'title="Capital-Returning Compounder: şirket sermayeyi iade ediyor '
                've kâr hala artıyor — Buffett sınıfı">⭐⭐ Capital-Returning</span>')
    if signal == 1.5:
        return ('<span style="display:inline-block;padding:2px 8px;margin-left:6px;'
                'background:#ddd6fe;color:#5b21b6;border-radius:4px;'
                'font-size:11px;font-weight:600;" '
                'title="Reinvestment Compounder: şirket büyük capex yatırımı '
                'yapıyor ama her ek dolar %15+ getiri üretiyor (MSFT/AMZN tipi)">'
                '⭐ Reinvestment</span>')
    if signal == 1.0:
        return ('<span style="display:inline-block;padding:2px 8px;margin-left:6px;'
                'background:#dbeafe;color:#1e40af;border-radius:4px;'
                'font-size:11px;font-weight:600;" '
                'title="Capital-Light Compounder: şirket büyümek için yeni '
                'sermayeye muhtaç değil (See\'s Candies tipi)">⭐ Capital-Light</span>')
    return ""


def _qarp_badge(snap: Optional[QarpSnapshot]) -> str:
    """QARP flag rozet. Flag=True → HTML; aksi halde boş string.

    Title'da percentile'lar yer alır (GPA × E/P) — hover edilince ayrıntı.
    Karar değiştirmez; yalnızca bilgi katmanı (FINAL_decision.md Plan B).
    """
    if snap is None or not snap.qarp_flag:
        return ""
    title = (
        f"QARP (Quality At Reasonable Price): top-quintile GPA "
        f"({snap.gpa_rank_pct*100:.0f}%ile) × top-quintile E/P "
        f"({snap.ey_rank_pct*100:.0f}%ile). "
        "Faz 2 backtest sinyali; karar kriteri değil."
    )
    return (
        '<span style="display:inline-block;padding:2px 8px;margin-left:6px;'
        'background:#dcfce7;color:#166534;border-radius:4px;'
        f'font-size:11px;font-weight:600;" title="{html.escape(title)}">'
        '🏷 QARP</span>'
    )


def _fetch_names(conn, tickers: list[str]) -> dict[str, str]:
    """Ticker → şirket adı sözlüğü. Toplu lookup."""
    if not tickers:
        return {}
    placeholders = ",".join("?" * len(tickers))
    rows = conn.execute(
        f"SELECT ticker, name FROM companies WHERE ticker IN ({placeholders})",
        tickers,
    ).fetchall()
    return {r["ticker"]: r["name"] for r in rows}


def _categorize_candidate(c) -> str:
    """Üç kategori: strong / radar / caution."""
    mos = c.mos_vs_triangle_median
    pi = c.piotroski_fscore
    rf = c.red_flag_count

    # Caution: risk bayrağı var ya da MoS fazla iyimser (değer tuzağı ihtimali)
    if rf is not None and rf >= 1:
        return "caution"
    if mos is not None and mos > 0.50:
        return "caution"

    # Strong: sweet spot
    if (
        mos is not None
        and DEFAULT_DECISION.weekly_report_min_mos <= mos <= DEFAULT_DECISION.weekly_report_max_mos
        and pi is not None and pi >= 7
        and (rf is None or rf == 0)
    ):
        return "strong"

    return "radar"


# =============================================================================
# Header + status
# =============================================================================
def _render_header(now: datetime) -> str:
    # Türkçe tarih formatı
    months = [
        "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
        "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
    ]
    date_str = f"{now.day} {months[now.month - 1]} {now.year}"
    return f"""
    <div class="doc-header">
      <div class="brand">VI Weekly</div>
      <div class="title">Haftalık Değer Yatırım Taraması</div>
      <div class="date">{date_str}</div>
    </div>"""


def _render_freshness(freshness) -> str:
    stale = [n for n, f in freshness.items() if f.is_stale]
    if not stale:
        return '<div class="status-line ok">✓ Tüm veri kaynakları güncel.</div>'
    pieces = []
    for n in stale:
        f = freshness[n]
        age = f"{f.age_days:.0f} gün" if f.age_days is not None else "hiç"
        pieces.append(f"<b>{html.escape(n)}</b> ({age})")
    return (
        f'<div class="status-line stale">⚠ {len(stale)} kaynak bayat: '
        f'{", ".join(pieces)} — karar öncesi <code>run_scheduled.py weekly</code> ile tazele.</div>'
    )


# =============================================================================
# Banner (KPI strip + 1-sentence verdict)
# =============================================================================
def _render_banner(report, n_strong: int, n_radar: int, n_caution: int, mon_report) -> str:
    """Üst banner — 4 KPI + 1 cümlelik verdict."""
    universe = report.universe_size
    total = len(report.candidates)

    # Verdict inşa
    parts: list[str] = []
    if n_strong > 0:
        parts.append(f"sweet spot'ta <b>{n_strong}</b> aday var")
    else:
        parts.append("sweet spot'ta aday yok")

    if n_caution > 0:
        parts.append(f"<b>{n_caution}</b> şirket \"ucuz ama riskli\"")

    # Portföy kısmı
    if mon_report.positions_scanned > 0:
        crit_n = len(mon_report.critical)
        warn_n = len(mon_report.warnings)
        info_n = len(mon_report.infos)
        if crit_n > 0:
            parts.append(f"portföyde <b>{crit_n} kritik</b> uyarı")
        elif warn_n > 0:
            parts.append(f"portföyde <b>{warn_n} uyarı</b>")
        elif info_n > 0:
            parts.append(f"portföyde <b>{info_n} pozisyon</b> rutin kontrolde")
        else:
            parts.append("portföy sessiz")

    verdict = "Bu hafta " + ", ".join(parts) + "."

    return f"""
    <div class="banner">
      <div class="kpi-row">
        <div class="kpi-cell">
          <div class="kpi-num strong">{n_strong}</div>
          <div class="kpi-label">İncelenebilir</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-num radar">{n_radar}</div>
          <div class="kpi-label">Radar</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-num caution">{n_caution}</div>
          <div class="kpi-label">Ucuz-Riskli</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-num flow">{universe}→{total}</div>
          <div class="kpi-label">Filtre Akışı</div>
        </div>
      </div>
      <p class="verdict">{verdict}</p>
    </div>"""


# =============================================================================
# Monitoring (narrative) — flag_type bazlı gruplu
# =============================================================================
_FLAG_NARRATIVES: dict[str, dict[str, str]] = {
    "invalidation_review_needed": {
        "heading": "Thesis durumu — periyodik kontrol",
        "lede": (
            "Bir pozisyon açarken \"hangi şartlarda tezim bozulur?\" sorusunu "
            "yazmıştın — bunlara <b>invalidation criteria</b> (bozulma kriterleri) "
            "diyoruz. Bu haftaki rutin ajan taraması, bu koşulların hâlâ geçerli "
            "olup olmadığını teyit etmek ister. <b>Kritik değil, planlı bakım.</b>"
        ),
        "action": (
            "Her ticker için <code>analyze_ticker.py &lt;TICKER&gt;</code> çalıştır "
            "ve her kriter için \"hâlâ geçerli mi?\" sorusuna cevap ver. "
            "Tez bozulmadıysa \"onayla\" ve sonraki haftaya geç."
        ),
        "example_intro": "Örneğin <b>{ticker_display}</b> için yazdığın kriterler:",
    },
    "capital_allocation_review": {
        "heading": "Sermaye dağılımı kontrolü",
        "lede": (
            "Açık pozisyonun üç aylık sermaye dağılımı (buyback, temettü, capex, "
            "M&A) gözden geçirilmeli — yönetim söylediği gibi mi hareket ediyor?"
        ),
        "action": (
            "<code>analyze_ticker.py &lt;TICKER&gt;</code> ile son 10-Q'yu tara, "
            "yönetim kalitesi puanını güncelle."
        ),
        "example_intro": None,
    },
}


def _severity_meta(sev: str) -> tuple[str, str, str]:
    """severity → (alert-card class, label, icon)."""
    if sev == "critical":
        return ("crit", "Kritik", "🚨")
    if sev == "warning":
        return ("warn", "Uyarı", "⚠️")
    return ("info", "Rutin bakım", "ℹ️")


def _render_flag_type_block(flag_type: str, items: list, name_map: dict[str, str]) -> str:
    """Aynı flag_type'a sahip flag'leri tek narrative altında topla."""
    narr = _FLAG_NARRATIVES.get(flag_type)

    # Bilinmeyen flag_type → generic düz liste
    if narr is None:
        lines = []
        for f in items:
            name = name_map.get(f.ticker, "")
            suffix = f' <span class="co">— {html.escape(name)}</span>' if name else ""
            lines.append(
                f'<li><b>{html.escape(f.ticker)}</b>{suffix}: '
                f'{html.escape(f.message)}</li>'
            )
        return (
            f'<div class="mon-block">'
            f'<div class="mon-heading">{html.escape(flag_type.replace("_", " ").title())}</div>'
            f'<ul style="font-size:13px;margin:6px 0;padding-left:22px;">{"".join(lines)}</ul>'
            f'</div>'
        )

    # Bilinen flag_type → narrative + ticker listesi + örnek + aksiyon
    ticker_items: list[str] = []
    for f in items:
        name = name_map.get(f.ticker, "")
        criteria_count = ""
        if isinstance(getattr(f, "details", None), dict):
            crit_list = f.details.get("criteria")
            if isinstance(crit_list, list):
                criteria_count = f" · {len(crit_list)} kriter"
        name_part = (
            f' <span class="co">— {html.escape(name)}</span>' if name else ""
        )
        meta_part = (
            f'<span class="meta">{html.escape(criteria_count)}</span>'
            if criteria_count else ""
        )
        ticker_items.append(
            f'<li><b>{html.escape(f.ticker)}</b>{name_part}{meta_part}</li>'
        )

    example_html = ""
    example_intro = narr.get("example_intro")
    if example_intro and items:
        first = items[0]
        details = getattr(first, "details", None)
        if isinstance(details, dict):
            crit_list = details.get("criteria")
            if isinstance(crit_list, list) and crit_list:
                first_name = name_map.get(first.ticker, "")
                ticker_display = (
                    f"{first.ticker} ({first_name})" if first_name else first.ticker
                )
                label = example_intro.format(
                    ticker_display=html.escape(ticker_display)
                )
                bullets = "".join(
                    f"<li>{html.escape(c)}</li>" for c in crit_list
                )
                example_html = (
                    f'<div class="mon-example">'
                    f'<span class="label">{label}</span>'
                    f'<ul>{bullets}</ul>'
                    f'</div>'
                )

    action_html = ""
    if narr.get("action"):
        action_html = (
            f'<div class="mon-action">'
            f'<b>👉 Aksiyon:</b> {narr["action"]}'
            f'</div>'
        )

    return f"""
    <div class="mon-block">
      <div class="mon-heading">{html.escape(narr["heading"])}</div>
      <div class="mon-lede">{narr["lede"]}</div>
      {example_html}
      <div class="mon-list">
        <span class="label">Kontrol bekleyen pozisyonlar ({len(items)}):</span>
        <ul>{"".join(ticker_items)}</ul>
      </div>
      {action_html}
    </div>"""


def _render_severity_bucket(flags: list, severity: str, name_map: dict[str, str]) -> str:
    """Severity altındaki flag'leri flag_type ile grupla."""
    from collections import defaultdict
    if not flags:
        return ""

    css_class, label, icon = _severity_meta(severity)
    grouped: dict[str, list] = defaultdict(list)
    for f in flags:
        grouped[f.flag_type].append(f)

    inner = "".join(
        _render_flag_type_block(ft, items, name_map)
        for ft, items in grouped.items()
    )

    return (
        f'<div class="alert-card {css_class}">'
        f'<span class="alert-head">{icon} {label} — {len(flags)} flag</span>'
        f'{inner}'
        f'</div>'
    )


def _render_monitoring(mon_report, name_map: dict[str, str]) -> str:
    """Açık pozisyonlar için narrative-style flag raporu."""
    if mon_report.positions_scanned == 0:
        return ""

    crit = mon_report.critical
    warn = mon_report.warnings
    info = mon_report.infos

    if not (crit or warn or info):
        return (
            f'<div class="alert-card info">'
            f'<span class="alert-head">✓ Portföy sessiz</span>'
            f'<div style="font-size:13.5px;line-height:1.6;margin-top:4px;">'
            f'<b>{mon_report.positions_scanned}</b> açık pozisyon, hiçbir flag yok. '
            f'Pozisyonlar plan dâhilinde seyrediyor.</div>'
            f'</div>'
        )

    return "\n".join(
        _render_severity_bucket(flags, sev, name_map)
        for flags, sev in [(crit, "critical"), (warn, "warning"), (info, "info")]
        if flags
    )


# =============================================================================
# Strong candidates — rich cards
# =============================================================================
def _render_candidate_card(
    c, name_map: dict[str, str], compounder_map: dict[str, float],
    qarp_map: dict[str, QarpSnapshot],
) -> str:
    """Strong bucket aday kartı — detaylı metrikler + CLI action."""
    name = name_map.get(c.ticker, "")
    mos = c.mos_vs_triangle_median
    mos_str = fmt_pct(mos, signed=False) if mos is not None else "—"
    pi = c.piotroski_fscore
    rf = c.red_flag_count
    badge = _compounder_badge(compounder_map.get(c.ticker))
    qarp = _qarp_badge(qarp_map.get(c.ticker))

    return f"""
    <div class="candidate">
      <div class="cand-head">
        <div class="cand-ticker-col">
          <span class="cand-ticker">{html.escape(c.ticker)}</span>
        </div>
        <div class="cand-info">
          <div class="cand-name">{html.escape(name)}{badge}{qarp}</div>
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
      <div class="cand-action">
        Derin analiz:
        <code>python scripts/analyze_ticker.py {html.escape(c.ticker)}</code>
      </div>
    </div>"""


def _render_strong_section(
    report, name_map: dict[str, str], compounder_map: dict[str, float],
    qarp_map: dict[str, QarpSnapshot],
) -> str:
    """Strong bucket — kart listesi + lede."""
    strong = [c for c in report.candidates if _categorize_candidate(c) == "strong"]

    if not strong:
        return """
    <div class="empty-state">
      <b>Sweet spot'ta aday yok.</b>
      <p>Bu olağan — piyasa çoğu hafta fırsatsız. Alt bölümdeki Radar
      listesine bak ya da pas geç. <i>Cash bir pozisyondur.</i></p>
    </div>"""

    cards = "".join(
        _render_candidate_card(c, name_map, compounder_map, qarp_map) for c in strong
    )
    lede = (
        f'<p style="font-size:14px;color:#4a5568;margin-bottom:14px;line-height:1.65;">'
        f'Aşağıdaki <b>{len(strong)}</b> şirket sweet spot\'ta: iskonto <b>%10–45</b>, '
        f'sağlık skoru <b>≥7</b>, risk bayrağı yok. Circle-of-competence içindeki '
        f'1–3 tanesini seç, derin analize gir.</p>'
    )
    return lede + cards


# =============================================================================
# Watchlist (Radar + Caution) — compact tables
# =============================================================================
def _render_watchlist_row(
    c, name_map: dict[str, str], compounder_map: dict[str, float],
    qarp_map: dict[str, QarpSnapshot],
) -> str:
    name = name_map.get(c.ticker, "")
    mos = c.mos_vs_triangle_median
    mos_str = fmt_pct(mos) if mos is not None else "—"
    pi = c.piotroski_fscore if c.piotroski_fscore is not None else "—"
    rf = c.red_flag_count if c.red_flag_count is not None else "—"
    badge = _compounder_badge(compounder_map.get(c.ticker))
    qarp = _qarp_badge(qarp_map.get(c.ticker))
    return f"""
      <tr>
        <td class="t-ticker">{html.escape(c.ticker)}</td>
        <td class="t-name">{html.escape(name)}{badge}{qarp}</td>
        <td class="t-sector">{html.escape(c.sector or "—")}</td>
        <td class="t-num {_mos_signal(mos)}">{mos_str}</td>
        <td class="t-num">{pi}/9</td>
        <td class="t-num">{rf}</td>
      </tr>"""


def _render_watchlist_card(
    title: str, items: list, variant: str, subtitle: str,
    name_map: dict[str, str], compounder_map: dict[str, float],
    qarp_map: dict[str, QarpSnapshot],
) -> str:
    """Radar veya Caution bucket için kompakt tablo kartı."""
    if not items:
        return f"""
    <div class="watchlist-card {variant}">
      <div class="head"><h3>{html.escape(title)}</h3>
      <span class="badge {variant}">0 aday</span></div>
      <div class="sub" style="font-style:italic;color:#8a8f85;">Bu hafta bu kategoride aday yok.</div>
    </div>"""

    rows = "".join(
        _render_watchlist_row(c, name_map, compounder_map, qarp_map) for c in items
    )
    return f"""
    <div class="watchlist-card {variant}">
      <div class="head">
        <h3>{html.escape(title)}</h3>
        <span class="badge {variant}">{len(items)} aday</span>
      </div>
      <div class="sub">{subtitle}</div>
      <table class="watchlist">
        <thead>
          <tr>
            <th>Ticker</th>
            <th>Şirket</th>
            <th>Sektör</th>
            <th class="num-head">İskonto</th>
            <th class="num-head">Sağlık</th>
            <th class="num-head">Risk</th>
          </tr>
        </thead>
        <tbody>{rows}
        </tbody>
      </table>
    </div>"""


def _render_watchlist_section(
    report, name_map: dict[str, str], compounder_map: dict[str, float],
    qarp_map: dict[str, QarpSnapshot],
) -> str:
    radar = [c for c in report.candidates if _categorize_candidate(c) == "radar"]
    caution = [c for c in report.candidates if _categorize_candidate(c) == "caution"]

    if not radar and not caution:
        return ""

    return (
        _render_watchlist_card(
            "Radar", radar, "radar",
            "Pozitif sinyal var ama sweet spot'un dışında — iskonto dar, sağlık "
            "orta (5–6) veya ikincil sinyaller zayıf. Takibe al, öncelik sonra.",
            name_map, compounder_map, qarp_map,
        )
        + _render_watchlist_card(
            "Ucuz ama riskli", caution, "caution",
            "Fiyat cazip görünüyor ama değer tuzağı ihtimali yüksek: risk bayrağı "
            "taşıyor ya da %50+ iskonto (çoğunlukla DCF varsayımının fazla iyimser "
            "olduğu sinyali — piyasa aptal değil).",
            name_map, compounder_map, qarp_map,
        )
    )


# =============================================================================
# Methodology — tek kartta referans (kaynaklar, süreç, terimler, sınırlar)
# =============================================================================
def _render_methodology() -> str:
    return """
    <div class="methodology">
      <div class="method-grid">
        <div class="method-row">
          <div class="method-cell">
            <b>📦 Veri kaynakları</b>
            <p>SEC EDGAR 10-Q/10-K dosyaları (27 concept) · Damodaran (NYU Stern) sektör benchmark · FRED makro. Haber, sosyal medya veya analist tahmini <b>kullanılmaz</b>.</p>
          </div>
          <div class="method-cell">
            <b>🔬 Filtre akışı</b>
            <p>Stage A (temel sağlık · Piotroski ≥5) → Stage B (5-boyut composite skor) → Stage C (anti-trap · Beneish, accrual kalitesi). Değerleme: DCF + Piyasa Katsayısı medyanı.</p>
          </div>
        </div>
        <div class="method-row">
          <div class="method-cell">
            <b>⏱ Güncelleme</b>
            <p>Haftalık otomatik tazeleme (Pazartesi). Veri 10+ gün bayatlarsa raporun üstünde uyarı görünür — karar öncesi tazele.</p>
          </div>
          <div class="method-cell">
            <b>⚠️ Sınırlar</b>
            <p>DCF varsayımlara duyarlı (büyüme, WACC). Tarihsel baz oranlar gelecek garantisi değildir; makro/sektörel şoklar modellenemez. Bu liste bir <b>fırsat hipotezidir</b> — "al" komutu değil.</p>
          </div>
        </div>
      </div>
      <dl class="terms">
        <dt>İskonto (MoS%)</dt>
        <dd>Fiyatın, tahmini değere göre ne kadar altında olduğu. <b>+</b> ucuz, <b>−</b> pahalı. Pozisyon için ≥%25 tercih edilir.</dd>
        <dt>Sağlık Skoru (Piotroski 0–9)</dt>
        <dd>9 kriterli finansal sağlık skoru (kârlılık, kaldıraç, verimlilik). ≥7 güçlü, 5–6 kabul, &lt;5 elenir.</dd>
        <dt>Risk Bayrağı (RF)</dt>
        <dd>Yönetim kalitesi uyarı sayısı — aşırı SBC (hisseyle ödeme), alacak bozulması, Q4 surprise vb. 3+ endişe, 5+ eleme.</dd>
        <dt>Ortalama Değer (Triangle)</dt>
        <dd>DCF ile Piyasa Katsayısı tahminlerinin medyanı. Sıralama için kullanılır.</dd>
        <dt>Circle of Competence</dt>
        <dd>Anladığın sektör/iş modelleri. Dışındaki şirket "too hard pile" — pas geç, vakit kaybetme.</dd>
        <dt>🏷 QARP (bilgi rozeti)</dt>
        <dd>Quality At Reasonable Price — kalite (GPA) ve değer (E/P) kesişimi. Ticker S&amp;P 500'de hem üst %20 kaliteli hem üst %20 ucuzsa rozet gösterilir. Faz 2 backtest sinyali; <b>karar kriteri değil</b>, ek bilgi.</dd>
      </dl>
      <div class="methodology-close">
        <b>Süreç sonuçtan önemlidir.</b> Her karar — al, sat, ya da pas — <code>decision_logs</code> tablosuna düşer. Üç ay sonra "ben o zaman ne düşünüyordum?" sorusu her zaman cevaplanabilir olsun diye.
      </div>
    </div>"""


# =============================================================================
# main() — orkestra
# =============================================================================
def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--top", type=int, default=0, help="Top N (default 0 = limitsiz, tüm Stage C pass)")
    p.add_argument("--rank", default="triangle_median",
                   choices=["triangle_median", "dcf", "relative_preferred", "stage_b_composite"])
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--no-open", action="store_true",
                   help="HTML'i tarayıcıda açma, sadece dosyayı oluştur")
    p.add_argument("--email", action="store_true",
                   help="Raporu Gmail'e HTML body olarak gönder (.env'den yapılandırılmış SMTP)")
    args = p.parse_args()

    now = datetime.now(timezone.utc)
    out_path = args.out or (
        DATA_DIR / "reports" / f"weekly_{now.strftime('%Y-%m-%d')}.html"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect()
    try:
        freshness = get_data_freshness(conn)
        log.info("Layer 1 pipeline çalışıyor...")
        report = run_layer1_pipeline(
            conn, top_n=args.top, ranking_method=args.rank,
            include_stage_b=True, include_stage_c=True,
            stage_b_top_n=0,
        )
        log.info("Weekly monitoring çalışıyor...")
        mon_report = run_weekly_monitoring(conn)
        all_tickers = set(c.ticker for c in report.candidates)
        for bucket in (mon_report.critical, mon_report.warnings, mon_report.infos):
            all_tickers.update(f.ticker for f in bucket)
        name_map = _fetch_names(conn, sorted(all_tickers))
        compounder_map = _fetch_compounder_signals(conn, sorted(all_tickers))
        log.info("QARP snapshot hesaplanıyor (universe %d ticker)...", len(all_tickers))
        qarp_map = compute_qarp_snapshot(conn)
    finally:
        conn.close()

    # Kategori sayıları
    n_strong = sum(1 for c in report.candidates if _categorize_candidate(c) == "strong")
    n_radar = sum(1 for c in report.candidates if _categorize_candidate(c) == "radar")
    n_caution = sum(1 for c in report.candidates if _categorize_candidate(c) == "caution")

    # Parçaları render et
    header_html = _render_header(now)
    freshness_html = _render_freshness(freshness)
    banner_html = _render_banner(report, n_strong, n_radar, n_caution, mon_report)
    monitoring_html = _render_monitoring(mon_report, name_map)
    strong_html = _render_strong_section(report, name_map, compounder_map, qarp_map)
    watchlist_html = _render_watchlist_section(report, name_map, compounder_map, qarp_map)
    methodology_html = _render_methodology()

    # Bölüm başlıkları — sadece content varsa görünür
    portfolio_section = (
        f'<h2>Portföy Durumu</h2>{monitoring_html}'
        if monitoring_html else ""
    )
    strong_section = f'<h2>Bu Hafta İncelenebilir</h2>{strong_html}'
    watchlist_section = (
        f'<h2>Daha Fazla Aday</h2>{watchlist_html}'
        if watchlist_html else ""
    )

    html_out = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light only">
<meta name="supported-color-schemes" content="light">
<title>VI Weekly — {out_path.stem}</title>
{_CSS}
</head>
<body>

  {header_html}

  {freshness_html}

  {banner_html}

  {portfolio_section}

  {strong_section}

  {watchlist_section}

  <h2>Metodoloji & Terimler</h2>
  {methodology_html}

  <footer>
    VI Agent · {now.strftime('%Y-%m-%d')}<br>
    Haber/sosyal medya kullanılmaz · Her karar <code>decision_logs</code>'a düşer
  </footer>
</body>
</html>"""

    out_path.write_text(html_out, encoding="utf-8")
    log.info("Rapor: %s", out_path)

    latest_path = out_path.parent / "weekly_latest.html"
    latest_path.write_text(html_out, encoding="utf-8")
    log.info("Latest : %s", latest_path)
    log.info("Browser: http://localhost:8080/weekly_latest.html  (server açıksa)")

    if args.email:
        try:
            from vi.notifications import send_email
            mon_prefix = ""
            if mon_report.critical:
                mon_prefix = f"⚠{len(mon_report.critical)} KRİTİK • "
            elif mon_report.warnings:
                mon_prefix = f"⚠{len(mon_report.warnings)} uyarı • "
            subject = (
                f"[VI] Weekly — {mon_prefix}"
                f"{n_strong} incelenebilir · {n_radar} radar · {n_caution} riskli"
            )
            send_email(subject=subject, body=html_out, html=True)
            log.info("Email gönderildi: %s", subject)
        except Exception as e:      # noqa: BLE001
            log.warning("Email gönderimi başarısız: %s", e)

    if not args.no_open:
        try:
            os.startfile(str(out_path))   # Windows
        except AttributeError:
            subprocess.run(["start", str(out_path)], shell=True, check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
