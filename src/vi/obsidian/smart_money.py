"""Ticker-centric aggregate view — her hisse için tek dosya, tier/consensus
metadata ile zenginleştirilmiş.

Mimari prensibi: "her kavram → bir dosya". Consensus bir entity değil,
bir property — ticker sayfasının frontmatter'ında tier olarak yaşar,
graph view'de tag-based coloring ile emerge olur.

Tier sistemi (fund_count'a göre, 40-fon universe için kalibreli):
  🔥 Deep     — 10+ fon  (güçlü crowd konsensüsü)
  ⭐ Strong    — 5-9 fon
  •  Moderate — 3-4 fon  (asgari eşik)
  ·  Single   — 1-2 fon  (contrarian/fon-spesifik tez)

Momentum (bu quarter):
  📈 Rising  — net buy (yeni/added > reduced/exited)
  📉 Fading  — net sell
  ➖ Stable  — eşit veya hareket yok
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from vi.obsidian.hedge_funds import (
    FundSnapshot, HoldingChange, ResolvedHolding,
    _fmt_shares, _fmt_usd, _kind_icon,
)


@dataclass
class TickerView:
    """Bir hisse için bütün fonlardan aggregate view — tek dosyanın kaynağı."""
    ticker: Optional[str]      # None → CUSIP fallback
    cusip: str
    name: str
    quarter: str               # en son quarter etiketi (referans)
    holders: list[tuple[FundSnapshot, ResolvedHolding]]
    moves: list[tuple[FundSnapshot, HoldingChange]]

    @property
    def key(self) -> str:
        """Dosya adı için: ticker varsa ticker, yoksa CUSIP."""
        return self.ticker or self.cusip

    @property
    def display_link(self) -> str:
        return f"[[{self.ticker}]]" if self.ticker else f"`{self.cusip}`"

    @property
    def fund_count(self) -> int:
        return len({s.fund_slug for s, _ in self.holders})

    @property
    def total_value(self) -> int:
        return sum(h.value_usd for _, h in self.holders)

    @property
    def avg_weight(self) -> float:
        if not self.holders:
            return 0.0
        return sum(h.weight_pct for _, h in self.holders) / len(self.holders)

    @property
    def max_weight(self) -> float:
        if not self.holders:
            return 0.0
        return max(h.weight_pct for _, h in self.holders)

    @property
    def top_conviction_fund(self) -> Optional[str]:
        if not self.holders:
            return None
        s, _ = max(self.holders, key=lambda x: x[1].weight_pct)
        return s.fund_slug

    @property
    def tier(self) -> str:
        n = self.fund_count
        if n >= 10:
            return "Deep"
        if n >= 5:
            return "Strong"
        if n >= 3:
            return "Moderate"
        return "Single"

    @property
    def tier_slug(self) -> str:
        """Frontmatter / tag için lowercase."""
        return self.tier.lower()

    @property
    def tier_icon(self) -> str:
        return {"Deep": "🔥", "Strong": "⭐", "Moderate": "•", "Single": "·"}[self.tier]

    @property
    def is_consensus(self) -> bool:
        return self.fund_count >= 3

    @property
    def quarter_buys(self) -> list[tuple[FundSnapshot, HoldingChange]]:
        return [(s, c) for s, c in self.moves if c.kind in {"new", "added"}]

    @property
    def quarter_sells(self) -> list[tuple[FundSnapshot, HoldingChange]]:
        return [(s, c) for s, c in self.moves if c.kind in {"reduced", "exited"}]

    @property
    def momentum(self) -> str:
        b = len(self.quarter_buys)
        s = len(self.quarter_sells)
        if b > s:
            return "Rising"
        if s > b:
            return "Fading"
        return "Stable"

    @property
    def momentum_slug(self) -> str:
        return self.momentum.lower()

    @property
    def momentum_icon(self) -> str:
        return {"Rising": "📈", "Fading": "📉", "Stable": "➖"}[self.momentum]

    @property
    def net_trade_impact(self) -> int:
        """Bu quarter net alım-satım dolar etkisi (shares × avg price)."""
        return sum(c.delta_value for _, c in self.moves)


# ────────────────────────── builder ──────────────────────────

def compute_ticker_views(
    snaps: list[FundSnapshot],
    *,
    min_funds: int = 1,
    exclude_options: bool = True,
) -> list[TickerView]:
    """Tüm fonların holdings + changes'ini ticker bazında aggregate.

    Default min_funds=1 → her ticker için view (tek-holder dahil).
    min_funds=2 ile sadece consensus.
    """
    by_key: dict[str, dict] = {}
    for s in snaps:
        for h in s.holdings:
            if exclude_options and h.put_call:
                continue
            key = h.ticker or h.cusip
            entry = by_key.setdefault(key, {
                "ticker": h.ticker,
                "cusip": h.cusip,
                "name": h.name,
                "quarter": s.filing.quarter_label,
                "holders": [],
                "moves": [],
            })
            entry["holders"].append((s, h))
        for s_change in s.changes:
            if exclude_options and s_change.put_call:
                continue
            key = s_change.ticker or s_change.cusip
            entry = by_key.setdefault(key, {
                "ticker": s_change.ticker,
                "cusip": s_change.cusip,
                "name": s_change.name,
                "quarter": s.filing.quarter_label,
                "holders": [],
                "moves": [],
            })
            entry["moves"].append((s, s_change))

    out: list[TickerView] = []
    for _, data in by_key.items():
        holders = data["holders"]
        distinct_funds = len({s.fund_slug for s, _ in holders})
        if distinct_funds < min_funds:
            continue
        out.append(TickerView(
            ticker=data["ticker"],
            cusip=data["cusip"],
            name=data["name"],
            quarter=data["quarter"],
            holders=holders,
            moves=data["moves"],
        ))
    out.sort(key=lambda x: (x.fund_count, x.total_value), reverse=True)
    return out


# ────────────────────────── renderers ──────────────────────────

def render_ticker_page(tv: TickerView) -> str:
    """HedgeFunds/Tickers/<Ticker>.md — her hisse için tek, unified sayfa.

    Consensus bilgisi 2+ fon ise "## 🔥 Deep Consensus" şeklinde header'a
    çıkar ve özet bölümü render edilir. Single için minimal: başlık +
    holders + moves.
    """
    tags = [f"ticker", f"tier/{tv.tier_slug}"]
    if tv.moves:
        tags.append(f"momentum/{tv.momentum_slug}")

    lines: list[str] = [
        "---",
        f"ticker: {tv.ticker or ''}",
        f"cusip: {tv.cusip}",
        f"company: {tv.name}",
        f"tier: {tv.tier_slug}",
        f"fund_count: {tv.fund_count}",
        f"total_value_usd: {tv.total_value}",
        f"avg_weight_pct: {tv.avg_weight:.2f}",
        f"max_weight_pct: {tv.max_weight:.2f}",
        f"momentum: {tv.momentum_slug}",
        f"net_trade_impact_usd: {tv.net_trade_impact}",
        f"quarter: {tv.quarter}",
        f"tags: [{', '.join(tags)}]",
        f"last_synced: {datetime.now().isoformat(timespec='seconds')}",
        "---",
        "",
        f"# {tv.ticker or tv.cusip} — {tv.name}",
        "",
        f"**CUSIP:** `{tv.cusip}`  ",
        f"**Quarter:** {tv.quarter}",
        "",
    ]

    if tv.is_consensus:
        lines += [
            f"## {tv.tier_icon} {tv.tier} Consensus",
            "",
            f"- **Tier:** {tv.tier_icon} {tv.tier} — {tv.fund_count} value fund holds",
            f"- **Aggregate Value:** {_fmt_usd(tv.total_value)}",
            f"- **Avg Conviction:** {tv.avg_weight:.2f}% of holder portfolio",
            f"- **Max Conviction:** {tv.max_weight:.2f}% "
            f"(top: [[{tv.top_conviction_fund}]])",
            f"- **Momentum ({tv.quarter}):** {tv.momentum_icon} {tv.momentum} "
            f"— {len(tv.quarter_buys)} buy vs {len(tv.quarter_sells)} sell, "
            f"net {_fmt_usd(tv.net_trade_impact)}",
            "",
        ]
    else:
        # Single holder — kısa bağlam notu
        if tv.holders:
            s, _ = tv.holders[0]
            lines += [
                f"_Solo holding: only [[{s.fund_slug}]] ({s.manager}) holds "
                f"this. Fon-spesifik tez — contrarian/niche için incelemeye değer._",
                "",
            ]

    lines += [
        "## Holders",
        "",
        "| Fund | Manager | Shares | $ Value | % of Fund |",
        "|------|---------|-------:|--------:|----------:|",
    ]
    holders_sorted = sorted(
        tv.holders, key=lambda x: x[1].weight_pct, reverse=True,
    )
    for s, h in holders_sorted:
        lines.append(
            f"| [[{s.fund_slug}]] | {s.manager} | "
            f"{_fmt_shares(h.shares)} | {_fmt_usd(h.value_usd)} | "
            f"{h.weight_pct:.2f}% |"
        )

    if tv.moves:
        lines += ["", f"## {tv.quarter} Moves", ""]
        for s, c in sorted(tv.moves, key=lambda x: abs(x[1].delta_value), reverse=True):
            icon = _kind_icon(c.kind)
            if c.kind == "new":
                lines.append(
                    f"- {icon} [[{s.fund_slug}]] → **NEW** "
                    f"{_fmt_shares(c.shares_curr)} / {_fmt_usd(c.value_curr)} "
                    f"({c.weight_curr:.2f}% of fund)"
                )
            elif c.kind == "exited":
                lines.append(
                    f"- {icon} [[{s.fund_slug}]] → **EXITED** "
                    f"(was {_fmt_shares(c.shares_prev)} / {_fmt_usd(c.value_prev)})"
                )
            else:
                pct_s = (
                    f", {c.delta_shares_pct:+.1f}%"
                    if c.delta_shares_pct is not None else ""
                )
                lines.append(
                    f"- {icon} [[{s.fund_slug}]] → "
                    f"{_fmt_shares(c.delta_shares)} shares "
                    f"({_fmt_usd(c.delta_value)}{pct_s})"
                )

    return "\n".join(lines).rstrip() + "\n"


def render_consensus_index(views: list[TickerView]) -> str:
    """HedgeFunds/_Consensus.md — VIEW sayfası (dosya çoğaltmıyor).

    Sadece fund_count >= 3 ticker'ları listeler; her satır tek Tickers/
    sayfasına wikilink.
    """
    consensus = [v for v in views if v.is_consensus]
    by_tier = {"Deep": [], "Strong": [], "Moderate": []}
    for v in consensus:
        by_tier[v.tier].append(v)

    lines: list[str] = [
        "---",
        f"last_synced: {datetime.now().isoformat(timespec='seconds')}",
        f"consensus_count: {len(consensus)}",
        f"deep: {len(by_tier['Deep'])}",
        f"strong: {len(by_tier['Strong'])}",
        f"moderate: {len(by_tier['Moderate'])}",
        "tags: [view, consensus]",
        "---",
        "",
        "# Smart Money Consensus — Index",
        "",
        "3+ value-oriented 13F filer'ın aynı hisseyi tuttuğu kümeler.",
        "Her satır tek bir Tickers/ sayfasına gider — **dosya duplikasyonu yok**.",
        "",
        "> ⚠️ Kopya-trade sinyali DEĞİLDİR. Idea generation + conviction cross-check için. "
        "45-day filing lag, Stage A/B/C ve thesis zorunlu.",
        "",
        "## Dağılım",
        "",
        "| Tier | # Ticker | Kriter |",
        "|------|---------:|--------|",
        f"| 🔥 Deep | {len(by_tier['Deep'])} | 10+ fon tutuyor |",
        f"| ⭐ Strong | {len(by_tier['Strong'])} | 5-9 fon tutuyor |",
        f"| • Moderate | {len(by_tier['Moderate'])} | 3-4 fon tutuyor |",
        f"| **Toplam** | **{len(consensus)}** | |",
    ]

    if by_tier["Deep"]:
        lines += [
            "",
            "## 🔥 Deep Consensus (10+ fon)",
            "",
            "| Ticker | Company | # Funds | Σ $ Value | Avg % | Max % | Top Holder | Momentum |",
            "|--------|---------|--------:|----------:|------:|------:|------------|---------|",
        ]
        for v in by_tier["Deep"]:
            top = f"[[{v.top_conviction_fund}]]" if v.top_conviction_fund else "—"
            link = v.display_link
            lines.append(
                f"| {link} | {v.name} | {v.fund_count} | "
                f"{_fmt_usd(v.total_value)} | {v.avg_weight:.2f}% | "
                f"{v.max_weight:.2f}% | {top} | "
                f"{v.momentum_icon} {v.momentum} |"
            )

    if by_tier["Strong"]:
        lines += [
            "",
            "## ⭐ Strong Consensus (5-9 fon)",
            "",
            "| Ticker | Company | # Funds | Σ $ Value | Avg % | Momentum |",
            "|--------|---------|--------:|----------:|------:|---------|",
        ]
        for v in by_tier["Strong"]:
            lines.append(
                f"| {v.display_link} | {v.name} | {v.fund_count} | "
                f"{_fmt_usd(v.total_value)} | {v.avg_weight:.2f}% | "
                f"{v.momentum_icon} {v.momentum} |"
            )

    if by_tier["Moderate"]:
        moderate_sorted = sorted(by_tier["Moderate"], key=lambda x: x.total_value, reverse=True)
        lines += [
            "",
            f"## • Moderate Consensus (3-4 fon) — Top 30 ($ value)",
            "",
            "| Ticker | Company | Σ $ Value | Momentum |",
            "|--------|---------|----------:|---------|",
        ]
        for v in moderate_sorted[:30]:
            lines.append(
                f"| {v.display_link} | {v.name} | "
                f"{_fmt_usd(v.total_value)} | {v.momentum_icon} {v.momentum} |"
            )
        if len(by_tier["Moderate"]) > 30:
            lines.append("")
            lines.append(f"_… ve {len(by_tier['Moderate']) - 30} ticker daha "
                         f"(tümü Tickers/ klasöründe, `tier: moderate` ile)._ ")

    rising = [v for v in consensus if v.momentum == "Rising"]
    rising.sort(key=lambda x: x.net_trade_impact, reverse=True)
    if rising:
        lines += [
            "",
            "## 📈 Rising Consensus (cluster buy, bu quarter)",
            "",
            "Net alım > net satım. Yeni teze girerken conviction sinyali.",
            "",
            "| Ticker | Tier | # Funds | Buy / Sell | Net Δ$ |",
            "|--------|------|--------:|-----------:|-------:|",
        ]
        for v in rising[:25]:
            lines.append(
                f"| {v.display_link} | {v.tier_icon} {v.tier} | {v.fund_count} | "
                f"{len(v.quarter_buys)} / {len(v.quarter_sells)} | "
                f"{_fmt_usd(v.net_trade_impact)} |"
            )

    fading = [v for v in consensus if v.momentum == "Fading"]
    fading.sort(key=lambda x: x.net_trade_impact)
    if fading:
        lines += [
            "",
            "## 📉 Fading Consensus (cluster sell, bu quarter)",
            "",
            "Net satım > net alım. İzlediğin/tuttuğun ticker buradaysa → anti-trap gözden geçir.",
            "",
            "| Ticker | Tier | # Funds | Buy / Sell | Net Δ$ |",
            "|--------|------|--------:|-----------:|-------:|",
        ]
        for v in fading[:25]:
            lines.append(
                f"| {v.display_link} | {v.tier_icon} {v.tier} | {v.fund_count} | "
                f"{len(v.quarter_buys)} / {len(v.quarter_sells)} | "
                f"{_fmt_usd(v.net_trade_impact)} |"
            )

    high_conv = [v for v in consensus if v.avg_weight >= 5.0]
    high_conv.sort(key=lambda x: x.avg_weight, reverse=True)
    if high_conv:
        lines += [
            "",
            "## 💎 Highest Average Conviction (ortalama ≥ %5)",
            "",
            "Birden fazla fonun her birinde portföyün önemli parçası.",
            "",
            "| Ticker | Company | # Funds | Avg % | Max % |",
            "|--------|---------|--------:|------:|------:|",
        ]
        for v in high_conv[:25]:
            lines.append(
                f"| {v.display_link} | {v.name} | "
                f"{v.fund_count} | {v.avg_weight:.2f}% | {v.max_weight:.2f}% |"
            )

    return "\n".join(lines).rstrip() + "\n"
