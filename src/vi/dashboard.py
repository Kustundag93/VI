"""Monitoring HTML dashboard — static, self-contained, no JS.

Agent `render_dashboard()` çağırır; HTML string döner. Opsiyonel olarak diske
yazılır. Browser'da açılır.

Inline CSS, no JS. Sections:
  1. Portfolio state summary
  2. Open positions table (spot + P&L)
  3. Sector exposure
  4. Recent monitoring flags (weekly)
  5. Decision log (son N)
  6. Data freshness

Kullanım:
    from vi.dashboard import render_dashboard
    html = render_dashboard(conn, output_path=Path('data/reports/dash.html'))
"""
from __future__ import annotations

import html as _html
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from vi.format import fmt_money, fmt_num, fmt_pct


_CSS = """
* { box-sizing: border-box; }
body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
    margin: 0; padding: 24px; background: #f9fafb; color: #1f2937;
    line-height: 1.5;
}
h1 { font-size: 24px; margin: 0 0 4px; }
h2 { font-size: 18px; margin: 0 0 12px; color: #111827; border-bottom: 2px solid #e5e7eb; padding-bottom: 6px; }
.meta { color: #6b7280; font-size: 13px; margin-bottom: 24px; }
.card {
    background: #fff; border: 1px solid #e5e7eb; border-radius: 8px;
    padding: 20px; margin-bottom: 20px;
}
.metric-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: 12px;
}
.metric {
    background: #f3f4f6; border-radius: 6px; padding: 12px;
}
.metric-label { font-size: 11px; text-transform: uppercase; color: #6b7280; font-weight: 600; letter-spacing: 0.5px; }
.metric-value { font-size: 22px; font-weight: 600; margin-top: 4px; color: #1f2937; }
.metric-sub { font-size: 12px; color: #6b7280; margin-top: 2px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #f3f4f6; }
th { background: #f9fafb; font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: #6b7280; }
tr:hover { background: #fafbff; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.badge {
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;
}
.sev-critical { background: #fee2e2; color: #991b1b; }
.sev-warn     { background: #fef3c7; color: #92400e; }
.sev-info     { background: #dbeafe; color: #1e40af; }
.sev-good     { background: #d1fae5; color: #065f46; }
.sev-stale    { background: #f3e8ff; color: #6b21a8; }
.pnl-pos { color: #059669; font-weight: 500; }
.pnl-neg { color: #dc2626; font-weight: 500; }
.empty { color: #9ca3af; font-style: italic; padding: 12px 0; }
"""


def _e(text: Any) -> str:
    """HTML escape helper."""
    if text is None:
        return ""
    return _html.escape(str(text))


def _fmt_money(v: Optional[float]) -> str:
    return fmt_money(v, decimals=0)


def _fmt_pct(v: Optional[float], decimals: int = 1) -> str:
    return fmt_pct(v, decimals=decimals)


def _fmt_num(v: Optional[float], decimals: int = 2) -> str:
    return fmt_num(v, decimals=decimals)


def _pnl_class(v: Optional[float]) -> str:
    if v is None or v == 0:
        return ""
    return "pnl-pos" if v > 0 else "pnl-neg"


# --- Section renderers ----------------------------------------------------

def _render_portfolio_summary(state) -> str:
    cards = [
        ("Total Value", _fmt_money(state.total_value), f"Cash: {_fmt_money(state.cash_balance)}"),
        ("Unrealized P&L", _fmt_money(state.unrealized_pnl),
         f"<span class='{_pnl_class(state.unrealized_pnl)}'>{_fmt_pct(state.unrealized_pnl / state.starting_capital if state.starting_capital else None)}</span>"),
        ("Realized P&L", _fmt_money(state.realized_pnl), ""),
        ("Positions", str(state.position_count), f"Mag 7: {state.mag7_count} / 2"),
        ("Cash %", _fmt_pct(state.cash_pct), f"{_fmt_money(state.cash_balance)}"),
    ]
    parts = ["<div class='card'><h2>Portfolio Summary</h2><div class='metric-grid'>"]
    for label, val, sub in cards:
        parts.append(
            f"<div class='metric'><div class='metric-label'>{_e(label)}</div>"
            f"<div class='metric-value'>{val}</div>"
            f"<div class='metric-sub'>{sub}</div></div>"
        )
    parts.append("</div></div>")
    return "".join(parts)


def _render_open_positions(state) -> str:
    if not state.open_positions:
        return "<div class='card'><h2>Open Positions</h2><div class='empty'>No open positions.</div></div>"

    rows = []
    for p in state.open_positions:
        current = state.price_source.get(p.ticker, p.entry_price)
        mv = current * p.shares
        pnl_pct = (current - p.entry_price) / p.entry_price if p.entry_price else 0
        pct_of = state.position_pct(p.ticker)
        rows.append(
            f"<tr>"
            f"<td><strong>{_e(p.ticker)}</strong></td>"
            f"<td class='num'>{_fmt_num(p.shares, 0)}</td>"
            f"<td class='num'>{_fmt_money(p.entry_price)}</td>"
            f"<td class='num'>{_fmt_money(current)}</td>"
            f"<td class='num {_pnl_class(pnl_pct)}'>{_fmt_pct(pnl_pct)}</td>"
            f"<td class='num'>{_fmt_money(mv)}</td>"
            f"<td class='num'>{_fmt_pct(pct_of)}</td>"
            f"<td>{_e(p.entry_date)}</td>"
            f"</tr>"
        )

    return (
        "<div class='card'><h2>Open Positions</h2>"
        "<table><thead><tr>"
        "<th>Ticker</th><th class='num'>Shares</th><th class='num'>Entry</th>"
        "<th class='num'>Spot</th><th class='num'>P&L%</th>"
        "<th class='num'>Market Val</th><th class='num'>% Port</th><th>Entry Date</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def _render_sector_exposure(state) -> str:
    if not state.sector_exposure:
        return "<div class='card'><h2>Sector Exposure</h2><div class='empty'>No positions.</div></div>"

    rows = []
    for exp in state.sector_exposure:
        over_limit = exp.pct_of_portfolio > 0.30
        badge = "<span class='badge sev-warn'>Over 30%</span>" if over_limit else ""
        rows.append(
            f"<tr>"
            f"<td><strong>{_e(exp.sector)}</strong></td>"
            f"<td class='num'>{exp.position_count}</td>"
            f"<td class='num'>{_fmt_money(exp.market_value)}</td>"
            f"<td class='num'>{_fmt_pct(exp.pct_of_portfolio)}</td>"
            f"<td>{badge}</td>"
            f"</tr>"
        )
    return (
        "<div class='card'><h2>Sector Exposure</h2>"
        "<table><thead><tr>"
        "<th>Sector</th><th class='num'>#Pos</th>"
        "<th class='num'>Market Val</th><th class='num'>% Port</th><th>Status</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def _render_recent_flags(conn, *, limit: int = 30) -> str:
    rows = conn.execute(
        """SELECT event_date, run_type, ticker, event_code, severity, details
           FROM monitoring_events
           WHERE event_category = 'flag'
           ORDER BY event_date DESC, event_id DESC
           LIMIT ?""",
        (limit,),
    ).fetchall()
    if not rows:
        return (
            "<div class='card'><h2>Recent Monitoring Flags</h2>"
            "<div class='empty'>No flags recorded. "
            "Run <code>persist_weekly_report()</code> after monitoring.</div></div>"
        )

    html_rows = []
    for r in rows:
        sev = r["severity"] or "info"
        badge_class = f"sev-{sev}"
        html_rows.append(
            f"<tr>"
            f"<td>{_e(r['event_date'])}</td>"
            f"<td>{_e(r['run_type'])}</td>"
            f"<td><strong>{_e(r['ticker'] or '—')}</strong></td>"
            f"<td><code>{_e(r['event_code'])}</code></td>"
            f"<td><span class='badge {badge_class}'>{_e(sev)}</span></td>"
            f"</tr>"
        )
    return (
        "<div class='card'><h2>Recent Monitoring Flags</h2>"
        "<table><thead><tr>"
        "<th>Date</th><th>Run</th><th>Ticker</th><th>Code</th><th>Severity</th>"
        "</tr></thead><tbody>" + "".join(html_rows) + "</tbody></table></div>"
    )


def _render_decision_log(conn, *, limit: int = 20) -> str:
    rows = conn.execute(
        """SELECT log_date, ticker, decision, layer_reached, rationale
           FROM decision_logs
           ORDER BY log_date DESC, log_id DESC
           LIMIT ?""",
        (limit,),
    ).fetchall()
    if not rows:
        return (
            "<div class='card'><h2>Decision Log</h2>"
            "<div class='empty'>No decisions logged yet.</div></div>"
        )

    decision_class = {
        "opened": "sev-good", "added": "sev-good",
        "passed": "sev-info", "deferred": "sev-info",
        "rejected": "sev-warn", "closed": "sev-info", "trimmed": "sev-warn",
    }
    html_rows = []
    for r in rows:
        dec = r["decision"]
        cls = decision_class.get(dec, "sev-info")
        rationale = (r["rationale"] or "")[:80]
        html_rows.append(
            f"<tr>"
            f"<td>{_e(r['log_date'])}</td>"
            f"<td><strong>{_e(r['ticker'])}</strong></td>"
            f"<td><span class='badge {cls}'>{_e(dec)}</span></td>"
            f"<td>{_e(r['layer_reached'] or '—')}</td>"
            f"<td>{_e(rationale)}</td>"
            f"</tr>"
        )
    return (
        "<div class='card'><h2>Decision Log</h2>"
        "<table><thead><tr>"
        "<th>Date</th><th>Ticker</th><th>Decision</th><th>Layer</th><th>Rationale</th>"
        "</tr></thead><tbody>" + "".join(html_rows) + "</tbody></table></div>"
    )


def _render_data_freshness(conn) -> str:
    from vi.scheduler.freshness import get_data_freshness
    freshness = get_data_freshness(conn)
    if not freshness:
        return (
            "<div class='card'><h2>Data Freshness</h2>"
            "<div class='empty'>No refresh_log entries yet.</div></div>"
        )

    html_rows = []
    for name, f in sorted(freshness.items()):
        status = f.last_status or "unknown"
        status_cls = {
            "success": "sev-good", "failed": "sev-critical",
            "partial": "sev-warn", "running": "sev-info",
        }.get(status, "sev-info")
        age = f"{f.age_days:.1f} gün" if f.age_days is not None else "never"
        stale_badge = "<span class='badge sev-stale'>STALE</span>" if f.is_stale else ""
        html_rows.append(
            f"<tr>"
            f"<td><strong>{_e(name)}</strong></td>"
            f"<td><span class='badge {status_cls}'>{_e(status)}</span></td>"
            f"<td>{_e(age)}</td>"
            f"<td>{_e(f.last_success_at or '—')}</td>"
            f"<td>{stale_badge}</td>"
            f"</tr>"
        )
    return (
        "<div class='card'><h2>Data Freshness</h2>"
        "<table><thead><tr>"
        "<th>Dataset</th><th>Last Status</th><th>Age</th><th>Last Success</th><th>Stale?</th>"
        "</tr></thead><tbody>" + "".join(html_rows) + "</tbody></table></div>"
    )


# --- Main renderer --------------------------------------------------------

def render_dashboard(
    conn: sqlite3.Connection,
    *,
    output_path: Optional[Path] = None,
    now: Optional[datetime] = None,
    current_prices: Optional[dict[str, float]] = None,
) -> str:
    from vi.portfolio.state import get_portfolio_state

    generated = now or datetime.now(timezone.utc)
    state = get_portfolio_state(conn, current_prices=current_prices)

    sections = [
        _render_portfolio_summary(state),
        _render_open_positions(state),
        _render_sector_exposure(state),
        _render_recent_flags(conn),
        _render_decision_log(conn),
        _render_data_freshness(conn),
    ]

    body = (
        f"<h1>Value Investment Dashboard</h1>"
        f"<div class='meta'>Generated {_e(generated.isoformat(timespec='seconds'))}</div>"
        + "".join(sections)
    )

    html = (
        "<!DOCTYPE html><html lang='tr'><head>"
        "<meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>VI Dashboard</title>"
        f"<style>{_CSS}</style>"
        "</head><body>"
        f"{body}"
        "</body></html>"
    )

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html, encoding="utf-8")
    return html
