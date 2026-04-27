# Value Investment Agent (VI)

> **⚠️ Rebuild in progress (2026-04-27).** Eski hesap katmanı silindi (DCF, Triangle, Layer 1, vb.).
> Yeni sistem **[investment-philosophy-v2.md](investment-philosophy-v2.md)** üzerinden inşa ediliyor.
> Operasyonel rehber: [`CLAUDE.md`](CLAUDE.md). Eski koda erişim: `git show v1-archive:<path>`.

$50K paper trading value investment agent. Deterministik veri katmanı
(Python + SQLite) ile LLM karar katmanı (Claude Code) birbirinden izole.
S&P 500 universe, IBKR paper execution, haftalık disiplin.

Felsefe: [investment-philosophy-v2.md](investment-philosophy-v2.md)
Operasyonel rehber: [`CLAUDE.md`](CLAUDE.md)

---

⚠️ **Aşağıdaki açıklama eski sistemi anlatır, referans için tutuluyor. Yeni sistem henüz inşa aşamasında.**

---

## Kurulum (tek seferlik)

```bash
# Python 3.11+ gerekli (geliştirme: 3.14)
python -m venv .venv
source .venv/Scripts/activate         # Windows bash
# veya: .venv\Scripts\activate        # cmd

pip install -e ".[dev]"

# .env oluştur
cp .env.example .env
# → SEC_USER_AGENT zorunlu (format: "App Name email@domain")
# → FRED_API_KEY zorunlu (https://fredaccount.stlouisfed.org/apikeys)

# Şema
python scripts/init_db.py             # → data/vi.db
```

IBKR paper trading (opsiyonel):
```bash
pip install ib_insync
# TWS'i paper account ile başlat, port 7497 aç, API bağlantısını etkinleştir
python scripts/ibkr_test_connection.py
```

---

## Veri akışı

```
┌─── External sources ──────────────────────────────────────────┐
│ SEC EDGAR   yfinance   Damodaran   FRED    datahub S&P500     │
└────┬───────────┬───────────┬─────────┬──────────┬─────────────┘
     │ 10 req/s  │ best-eff  │ yıllık  │ free key │ haftalık
     ▼           ▼           ▼         ▼          ▼
┌──────────────────────────────────────────────────────────────┐
│  vi.collectors  +  vi.resolver (27 us-gaap concept fallback) │
└──────────────────────────┬───────────────────────────────────┘
                           ▼
                    ┌─────────────┐
                    │ SQLite      │   data/vi.db
                    │ ~325 MB     │   fundamentals / prices / metrics
                    │             │   damodaran / macro / sec_events
                    │             │   positions / thesis / decision_logs
                    └──────┬──────┘
                           ▼
┌──────────────────────────────────────────────────────────────┐
│  vi.metrics  (Piotroski / Beneish / Greenblatt / Altman)     │
│  vi.valuation  (DCF / Relative / Liquidation / Triangle)     │
│  vi.layer1   (Stage A / Stage B / Stage C)                    │
│  vi.moat     vi.management     vi.catalyst                    │
│  vi.thesis   vi.kelly   vi.portfolio   vi.decision            │
│  vi.monitoring  (weekly / monthly / annual / average-down)    │
│  vi.backtest   vi.pipeline   vi.audit   vi.dashboard          │
└──────────────────────────┬───────────────────────────────────┘
                           ▼
                    ┌─────────────┐
                    │ vi.api      │   ~25 read-only fonksiyon
                    │ (facade)    │   (Claude Code tüketir)
                    └──────┬──────┘
                           ▼
                    ┌─────────────┐          ┌───────────┐
                    │ Claude Code │ ── Layer ▶│ vi.broker │── IBKR
                    │ (LLM)       │   2/3/4   │ (ib_insync)│  paper
                    └─────────────┘          └───────────┘
```

---

## Key scripts

| Script | Ne yapar |
|---|---|
| `run_backfill.py` | Full S&P 500: universe → fundamentals → prices → metrics → Stage A/B/C (30-60 dk). Haftalık tam tazeleme. |
| `run_layer1_pipeline.py` | Stage A/B/C pipeline + Layer 2 snapshot, ranked candidate listesi. |
| `run_backtest.py` | Tarihsel replay + SPY benchmark (alpha/beta/Sharpe/drawdown). `--start / --end / --freq / --top-n`. |
| `setup_schedule.ps1` | Windows Task Scheduler kurulumu: Weekly/Daily/Damodaran. `-Action install \| uninstall \| status`. |
| `stage_a_breakdown.py` | Stage A reason histogram + top reason combinations + CSV export. |
| `analyze_ticker.py` | Tek ticker deep dive: Stage A + valuation triangle + moat + mgmt + catalyst + SEC events + agent prompt'ları. |
| `run_scheduled.py` | Named job runner (`weekly` / `daily` / `damodaran` / `metrics`). cron/schtasks buradan çağırır. |
| `run_stage_a.py` | Sadece hard filter pass (universe/metrics güncelse saniyeler). |
| `run_dcf.py`, `run_relative.py`, `run_valuation.py` | Tek ticker valuation çıktısı. |
| `compute_metrics.py` | Piotroski/Beneish/Greenblatt/Altman recompute. |
| `refresh_*.py` | Kaynak bazlı fetcher: `universe`, `fundamentals`, `prices`, `damodaran`, `fred`, `events`. |
| `generate_dashboard.py` | Static HTML raporu → `data/reports/dashboard_YYYY-MM-DD.html`. |
| `ibkr_test_connection.py` | IBKR smoke test (dry_run default). |
| `init_db.py` | SQLite şemayı sıfırdan kurar. |

---

## Paket yapısı

```
src/vi/
├── api/              # ~25 read-only fonksiyon (LLM erişim noktası)
├── audit/            # decision_logs, monitoring_events persistence
├── backtest/         # point_in_time context + runner
├── broker/           # IBKR ib_insync sarıcı (dry_run default)
├── catalyst/         # 7-tip catalyst yönetimi
├── collectors/       # SEC, yfinance, Damodaran, FRED, universe, events
├── dashboard/        # Self-contained HTML renderer
├── db/               # connection + schema migration
├── decision/         # 11-madde checklist runner
├── kelly/            # Conviction × Risk matrisi, size öneri
├── layer1/           # Stage A (hard) / B (5-dim composite) / C (deep anti-trap)
├── management/       # Thorndike cap alloc + forensic earnings quality
├── metrics/          # Piotroski, Beneish, Greenblatt ROC, klasik ROIC, Altman Z, interest coverage
├── moat/             # Porter 5 Forces + Helmer 7 Powers + tier derivation
├── monitoring/       # weekly / monthly / annual / average-down
├── pipeline/         # layer1 orchestrator + full backfill
├── portfolio/        # positions, state, constraints, persistence
├── resolver/         # us-gaap tag fallback (27 logical concept)
├── scheduler/        # refresh_log context + freshness guard + named jobs
├── thesis/           # 3-komponent thesis + pre-mortem + invalidation
├── valuation/        # DCF, Relative, Liquidation, Triangle composite
└── config.py         # env + path
```

---

## Agent session — örnek akış

```python
from vi.api import vi_db, get_active_tickers
from vi.pipeline.layer1 import run_layer1_pipeline
from vi.valuation.triangle import build_valuation_triangle
from vi.moat import derive_moat_tier, save_moat_assessment
from vi.thesis import save_thesis
from vi.kelly import suggest_size_from_thesis
from vi.decision import run_checklist
from vi.portfolio import open_position
from vi.broker import place_market_order_audited

with vi_db() as db:
    # 1. Weekly screen (Pazartesi)
    report = run_layer1_pipeline(db, include_stage_b=True, include_stage_c=True)
    candidates = report.candidates[:10]

    # 2. Her candidate için deep dive
    for c in candidates:
        tri = build_valuation_triangle(db, c.ticker)
        if not tri.has_fair_range:
            continue

        moat = derive_moat_tier(...)          # agent judgment
        save_moat_assessment(db, c.ticker, moat, ...)

        thesis_id = save_thesis(db, c.ticker,
            market_view=..., own_view=..., divergence=...,
            pre_mortem=[...], invalidation=[...],
            conviction=4, risk=2)

        size = suggest_size_from_thesis(db, thesis_id, portfolio_value=50_000)
        if not size.actionable:
            continue

        checks = run_checklist(db, thesis_id)
        if not checks.all_checks_passed:
            continue

        # 3. Pozisyon aç (thesis → acted_on)
        pid = open_position(db, c.ticker, shares=..., entry_price=..., thesis_id=thesis_id)
        place_market_order_audited(db, c.ticker, shares=..., dry_run=True)

    # 4. Monitoring (haftalık/aylık/yıllık)
    # run_weekly_monitoring(db); run_monthly_rebalance(db); ...
```

Detay: [`CLAUDE.md`](CLAUDE.md) bölüm 3.

---

## Test

```bash
pytest                        # 628 test (tam paket)
pytest tests/pipeline -v      # alt modül
pytest -k "stage_a"           # pattern
```

IBKR testleri tamamen mock'lu — TWS gerektirmez. Canlı paper order
smoke test'i için `scripts/ibkr_test_connection.py` (TWS manuel açılır).

---

## Disiplin

Her session:
1. **CLAUDE.md'yi oku** (operasyonel rehber + disiplin kuralları)
2. **memory/project_vi.md'yi oku** (önceki session özeti)
3. **`git status`** ve DB state kontrolü
4. Kod yazmadan önce mevcut modülle kesişimi kontrol et
5. Her adım sonunda pytest
6. Session sonunda memory'ye ilerleme notu düş

Philosophy: "süreç sonuçtan önemli." Pas geçmeler de kaydedilir
(`decision_logs` → `decision_type='passed'`).

---

## Durum (2026-04-17)

| Parça | Durum |
|---|---|
| Veri altyapısı (Layer 0) | ✅ Tamamlandı, canlı doğrulandı |
| Layer 1 Stage A / B / C | ✅ Tamamlandı |
| Layer 2 (valuation + moat + mgmt + catalyst) | ✅ Tamamlandı |
| Layer 3 (thesis + Kelly + portfolio + decision) | ✅ Tamamlandı |
| Layer 4 (weekly / monthly / annual / avg-down) | ✅ Tamamlandı |
| Backfill pipeline | ✅ Tamamlandı |
| Audit / decision_logs | ✅ Tamamlandı |
| Dashboard | ✅ Tamamlandı |
| Backtest runner | ✅ (SPY benchmark entegrasyonu sırada) |
| IBKR paper broker | ✅ Paper DUE279727 canlı bağlandı |
| Tests | 628 yeşil |
| Full S&P 500 backfill | 🟡 Devam ediyor (ilk run) |
| FRED full series | 🟡 API key + trigger gerekli |
| CAPE collector | ⏳ Phase 2 |
| filed_date PIT kolonu | ⏳ Pending |
| Quarterly fundamentals | ⏳ Pending |
| Windows scheduler (schtasks) | ⏳ Pending |

Açık TODO detayı: `memory/project_vi.md`.
