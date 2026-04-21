"""Hedge fund 13F → Obsidian markdown render.

Page tipleri:
  Funds/<Slug>.md       — fund portfolio + changes
  _Dashboard.md         — giriş noktası (tüm fonlar özet + cluster sinyalleri)

Ticker sayfaları ve consensus index smart_money modülünde render edilir
(tek-source-of-truth per ticker).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from vi.collectors.sec_13f import Filing13F, Holding13F, ParsedFiling
from vi.obsidian.resolver import CusipResolver


@dataclass
class ResolvedHolding:
    """Holding + ticker resolved (Obsidian wikilink hazır)."""
    cusip: str
    ticker: Optional[str]
    name: str
    shares: int
    value_usd: int
    weight_pct: float  # portföy içinde %
    put_call: Optional[str] = None

    @property
    def display_link(self) -> str:
        if self.ticker:
            return f"[[{self.ticker}]]"
        return f"`{self.cusip}`"

    @property
    def display_name(self) -> str:
        return self.ticker or self.name


@dataclass
class HoldingChange:
    """Bir CUSIP için QoQ değişim."""
    cusip: str
    ticker: Optional[str]
    name: str
    kind: str              # "new" | "exited" | "added" | "reduced"
    shares_prev: int
    shares_curr: int
    value_prev: int
    value_curr: int
    weight_curr: float     # current portfolio %
    put_call: Optional[str] = None

    @property
    def delta_shares(self) -> int:
        return self.shares_curr - self.shares_prev

    @property
    def delta_value(self) -> int:
        """Trade impact: shares_delta × avg price.

        Filing value change (value_curr - value_prev) market hareketini de
        içerir. Biz puro pozisyon değişiminin dolar tutarını istiyoruz:
        "kaç dolarlık hisse aldı/sattı" sorusuna cevap.
        """
        if self.kind == "new":
            return self.value_curr
        if self.kind == "exited":
            return -self.value_prev
        # added / reduced
        if self.shares_curr > 0:
            avg_price = self.value_curr / self.shares_curr
        elif self.shares_prev > 0:
            avg_price = self.value_prev / self.shares_prev
        else:
            return 0
        return int(avg_price * (self.shares_curr - self.shares_prev))

    @property
    def delta_shares_pct(self) -> Optional[float]:
        if self.shares_prev == 0:
            return None
        return (self.shares_curr - self.shares_prev) / self.shares_prev * 100

    @property
    def display_link(self) -> str:
        if self.ticker:
            return f"[[{self.ticker}]]"
        return f"`{self.cusip}`"


@dataclass
class FundSnapshot:
    """Tek fonun tek quarter özeti (Obsidian için hazırlanmış)."""
    fund_slug: str
    fund_name: str
    manager: str
    style: str
    filing: Filing13F
    holdings: list[ResolvedHolding] = field(default_factory=list)
    changes: list[HoldingChange] = field(default_factory=list)
    prev_filing: Optional[Filing13F] = None

    @property
    def total_value(self) -> int:
        return sum(h.value_usd for h in self.holdings)


# ────────────────────────── builders ──────────────────────────


def resolve_holdings(
    holdings: list[Holding13F],
    resolver: CusipResolver,
) -> list[ResolvedHolding]:
    total = sum(h.value_usd for h in holdings) or 1
    out: list[ResolvedHolding] = []
    for h in holdings:
        ticker = resolver.resolve(h.cusip, h.name_of_issuer)
        out.append(ResolvedHolding(
            cusip=h.cusip,
            ticker=ticker,
            name=h.name_of_issuer,
            shares=h.shares,
            value_usd=h.value_usd,
            weight_pct=h.value_usd / total * 100,
            put_call=h.put_call,
        ))
    return out


def compute_changes(
    curr: list[ResolvedHolding],
    prev: list[Holding13F],
) -> list[HoldingChange]:
    """Quarter-over-quarter değişim: new / exited / added / reduced."""
    prev_by_cusip: dict[tuple[str, Optional[str]], Holding13F] = {
        (p.cusip, p.put_call): p for p in prev
    }
    curr_keys = {(c.cusip, c.put_call) for c in curr}

    changes: list[HoldingChange] = []

    for c in curr:
        key = (c.cusip, c.put_call)
        prev_h = prev_by_cusip.get(key)
        if prev_h is None:
            changes.append(HoldingChange(
                cusip=c.cusip, ticker=c.ticker, name=c.name,
                kind="new",
                shares_prev=0, shares_curr=c.shares,
                value_prev=0, value_curr=c.value_usd,
                weight_curr=c.weight_pct, put_call=c.put_call,
            ))
        else:
            if c.shares > prev_h.shares:
                kind = "added"
            elif c.shares < prev_h.shares:
                kind = "reduced"
            else:
                continue  # no share change (value swing = market hareketi)
            changes.append(HoldingChange(
                cusip=c.cusip, ticker=c.ticker, name=c.name,
                kind=kind,
                shares_prev=prev_h.shares, shares_curr=c.shares,
                value_prev=prev_h.value_usd, value_curr=c.value_usd,
                weight_curr=c.weight_pct, put_call=c.put_call,
            ))

    for (cusip, pc), p in prev_by_cusip.items():
        if (cusip, pc) in curr_keys:
            continue
        changes.append(HoldingChange(
            cusip=p.cusip, ticker=None, name=p.name_of_issuer,
            kind="exited",
            shares_prev=p.shares, shares_curr=0,
            value_prev=p.value_usd, value_curr=0,
            weight_curr=0.0, put_call=p.put_call,
        ))
    return changes


# ────────────────────────── formatting helpers ──────────────────────────

def _fmt_usd(v: int) -> str:
    if v == 0:
        return "$0"
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e9:
        return f"{sign}${a/1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}${a/1e6:.1f}M"
    if a >= 1e3:
        return f"{sign}${a/1e3:.0f}K"
    return f"{sign}${a}"


def _fmt_shares(n: int) -> str:
    a = abs(n)
    sign = "-" if n < 0 else ""
    if a >= 1e6:
        return f"{sign}{a/1e6:.2f}M"
    if a >= 1e3:
        return f"{sign}{a/1e3:.1f}K"
    return f"{sign}{a:,}"


def _kind_icon(kind: str) -> str:
    return {"new": "🆕", "exited": "❌", "added": "📈", "reduced": "📉"}.get(kind, "•")


# ────────────────────────── renderers ──────────────────────────

def render_fund_page(snap: FundSnapshot) -> str:
    """Funds/<Slug>.md."""
    f = snap.filing
    lines: list[str] = [
        "---",
        f"fund: {snap.fund_name}",
        f"manager: {snap.manager}",
        f"cik: {f.cik}",
        f"style: {snap.style}",
        f"quarter: {f.quarter_label}",
        f"period: {f.period_of_report}",
        f"filed: {f.filing_date}",
        f"holdings: {len(snap.holdings)}",
        f"aum_13f: {_fmt_usd(snap.total_value)}",
        f"last_synced: {datetime.now().isoformat(timespec='seconds')}",
        "---",
        "",
        f"# {snap.fund_name}",
        "",
        f"**Manager:** {snap.manager}  ",
        f"**Style:** {snap.style}  ",
        f"**13F AUM:** {_fmt_usd(snap.total_value)} ({len(snap.holdings)} holdings)  ",
        f"**Latest Filing:** {f.filing_date} — period ending {f.period_of_report} ({f.quarter_label})",
        "",
        f"## Current Portfolio — {f.quarter_label}",
        "",
        "| # | Ticker | Company | Shares | % Portfolio | $ Value | QoQ |",
        "|--:|--------|---------|-------:|------------:|--------:|-----|",
    ]

    changes_by_cusip = {
        (c.cusip, c.put_call): c for c in snap.changes if c.kind != "exited"
    }

    for i, h in enumerate(snap.holdings, 1):
        ch = changes_by_cusip.get((h.cusip, h.put_call))
        qoq = ""
        if ch is None:
            qoq = "—"
        elif ch.kind == "new":
            qoq = f"🆕 NEW"
        elif ch.kind == "added":
            pct = ch.delta_shares_pct
            qoq = f"📈 +{pct:.1f}%" if pct is not None else "📈"
        elif ch.kind == "reduced":
            pct = ch.delta_shares_pct
            qoq = f"📉 {pct:.1f}%" if pct is not None else "📉"
        put = f" ({h.put_call})" if h.put_call else ""
        lines.append(
            f"| {i} | {h.display_link} | {h.name}{put} | "
            f"{_fmt_shares(h.shares)} | {h.weight_pct:.2f}% | "
            f"{_fmt_usd(h.value_usd)} | {qoq} |"
        )

    if snap.prev_filing:
        lines += [
            "",
            f"## {f.quarter_label} Moves (vs. {snap.prev_filing.quarter_label})",
            "",
        ]
        for kind, title in [
            ("new", "🆕 New Positions"),
            ("added", "📈 Added"),
            ("reduced", "📉 Reduced"),
            ("exited", "❌ Exited"),
        ]:
            bucket = [c for c in snap.changes if c.kind == kind]
            if not bucket:
                continue
            bucket.sort(key=lambda c: abs(c.delta_value), reverse=True)
            lines.append(f"### {title}")
            for c in bucket:
                dv = _fmt_usd(c.delta_value)
                ds = _fmt_shares(c.delta_shares)
                pct_s = (
                    f", {c.delta_shares_pct:+.1f}%"
                    if c.delta_shares_pct is not None else ""
                )
                if kind == "new":
                    lines.append(
                        f"- {c.display_link} **{c.name}** — "
                        f"{_fmt_shares(c.shares_curr)} shares / "
                        f"{_fmt_usd(c.value_curr)} ({c.weight_curr:.2f}%)"
                    )
                elif kind == "exited":
                    lines.append(
                        f"- {c.display_link} **{c.name}** — "
                        f"sold {_fmt_shares(c.shares_prev)} shares "
                        f"({_fmt_usd(c.value_prev)} exited)"
                    )
                else:
                    lines.append(
                        f"- {c.display_link} **{c.name}** — "
                        f"{ds} shares ({dv}{pct_s})"
                    )
            lines.append("")
    else:
        lines += [
            "",
            "## Moves",
            "",
            "_İlk sync — previous quarter verisi yok. Bir sonraki run'da diff hesaplanacak._",
            "",
        ]

    return "\n".join(lines).rstrip() + "\n"


def _compute_clusters(
    snaps: list[FundSnapshot],
    *,
    min_funds: int = 3,
) -> list[tuple[str, str, str, list[tuple[FundSnapshot, HoldingChange]]]]:
    """Cross-fund cluster: aynı ticker'a 3+ fon aynı yönde hareket.

    Returns: [(ticker_or_cusip, direction, display_link, [(snap, change), ...])]
    sorted by absolute total dollar impact.
    """
    all_moves: list[tuple[FundSnapshot, HoldingChange]] = []
    for s in snaps:
        for c in s.changes:
            all_moves.append((s, c))

    buckets: dict[tuple[str, str], list[tuple[FundSnapshot, HoldingChange]]] = {}
    for s, c in all_moves:
        key_ticker = c.ticker or c.cusip
        direction = "BUY" if c.kind in {"new", "added"} else "SELL"
        buckets.setdefault((key_ticker, direction), []).append((s, c))

    out = []
    for (tk, direction), items in buckets.items():
        if len(items) < min_funds:
            continue
        # distinct fund count — aynı fon iki move yapmışsa 1 sayılır
        if len({s.fund_slug for s, _ in items}) < min_funds:
            continue
        sample_change = items[0][1]
        out.append((tk, direction, sample_change.display_link, items))
    out.sort(key=lambda x: sum(abs(c.delta_value) for _, c in x[3]), reverse=True)
    return out


def render_dashboard(snaps: list[FundSnapshot]) -> str:
    """_Dashboard.md — giriş noktası + cross-fund cluster sinyalleri."""
    lines = [
        "---",
        f"last_synced: {datetime.now().isoformat(timespec='seconds')}",
        f"funds: {len(snaps)}",
        "tags: [view, dashboard]",
        "---",
        "",
        "# Hedge Fund Tracker",
        "",
        "13F-HR holdings (SEC EDGAR). 45-day lag; filings quarterly.",
        "",
        "## 🧭 Views",
        "",
        "- [[_Consensus]] — 3+ fon konsensüsü (tier: Deep 10+ / Strong 5-9 / Moderate 3-4)",
        "- `Funds/` — her fonun tam portföyü + bu quarter hareketleri",
        "- `Tickers/` — her hisse için tek sayfa (holders + moves, consensus tier metadata)",
        "",
        "> Graph view: `tier/deep`, `tier/strong`, `tier/moderate`, `tier/single` tag group'larını "
        "renklendir → konsensüs görsel olarak emerge olur.",
        "",
        "## Funds",
        "",
        "| Fund | Manager | Holdings | 13F AUM | Latest | Moves |",
        "|------|---------|---------:|--------:|--------|------:|",
    ]
    for s in sorted(snaps, key=lambda x: x.total_value, reverse=True):
        moves_count = len(s.changes)
        lines.append(
            f"| [[{s.fund_slug}]] | {s.manager} | {len(s.holdings)} | "
            f"{_fmt_usd(s.total_value)} | {s.filing.quarter_label} | {moves_count} |"
        )

    # Cross-fund cluster sinyalleri
    clusters = _compute_clusters(snaps, min_funds=3)
    if clusters:
        lines += [
            "",
            "## 🎯 Cluster Sinyalleri (3+ fon aynı yönde)",
            "",
            "| Ticker | Yön | Fonlar | Toplam Δ$ |",
            "|--------|-----|--------|----------:|",
        ]
        for tk, direction, link, items in clusters:
            fund_links = ", ".join(f"[[{s.fund_slug}]]" for s, _ in items)
            total = sum(c.delta_value for _, c in items)
            icon = "📈" if direction == "BUY" else "📉"
            lines.append(f"| {link} | {icon} {direction} | {fund_links} | {_fmt_usd(total)} |")

    # Biggest moves across all funds (flatten + sort)
    all_moves: list[tuple[FundSnapshot, HoldingChange]] = []
    for s in snaps:
        for c in s.changes:
            all_moves.append((s, c))

    top_new = sorted(
        [(s, c) for s, c in all_moves if c.kind == "new"],
        key=lambda x: abs(x[1].delta_value), reverse=True,
    )[:10]
    top_exit = sorted(
        [(s, c) for s, c in all_moves if c.kind == "exited"],
        key=lambda x: abs(x[1].delta_value), reverse=True,
    )[:10]
    top_add = sorted(
        [(s, c) for s, c in all_moves if c.kind == "added"],
        key=lambda x: abs(x[1].delta_value), reverse=True,
    )[:10]
    top_reduce = sorted(
        [(s, c) for s, c in all_moves if c.kind == "reduced"],
        key=lambda x: abs(x[1].delta_value), reverse=True,
    )[:10]

    if top_new:
        lines += ["", "## 🆕 Top Yeni Pozisyonlar", "",
                  "| Fon | Ticker | $ Value | % of Fund |",
                  "|-----|--------|--------:|----------:|"]
        for s, c in top_new:
            lines.append(
                f"| [[{s.fund_slug}]] | {c.display_link} | "
                f"{_fmt_usd(c.value_curr)} | {c.weight_curr:.2f}% |"
            )
    if top_exit:
        lines += ["", "## ❌ Top Tam Çıkışlar", "",
                  "| Fon | Ticker | Previous $ |",
                  "|-----|--------|-----------:|"]
        for s, c in top_exit:
            lines.append(
                f"| [[{s.fund_slug}]] | {c.display_link} | "
                f"{_fmt_usd(c.value_prev)} |"
            )
    if top_add:
        lines += ["", "## 📈 Top Artırımlar", "",
                  "| Fon | Ticker | Δ $ | Δ % |",
                  "|-----|--------|----:|----:|"]
        for s, c in top_add:
            pct = f"{c.delta_shares_pct:+.1f}%" if c.delta_shares_pct is not None else "—"
            lines.append(
                f"| [[{s.fund_slug}]] | {c.display_link} | "
                f"{_fmt_usd(c.delta_value)} | {pct} |"
            )
    if top_reduce:
        lines += ["", "## 📉 Top Azaltımlar", "",
                  "| Fon | Ticker | Δ $ | Δ % |",
                  "|-----|--------|----:|----:|"]
        for s, c in top_reduce:
            pct = f"{c.delta_shares_pct:+.1f}%" if c.delta_shares_pct is not None else "—"
            lines.append(
                f"| [[{s.fund_slug}]] | {c.display_link} | "
                f"{_fmt_usd(c.delta_value)} | {pct} |"
            )

    return "\n".join(lines).rstrip() + "\n"
