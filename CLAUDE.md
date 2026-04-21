# Value Investment Agent — Operasyonel Rehber

Bu doküman agent'ın her session başında okuyacağı operasyonel özettir.
Felsefe referansı: `C:\Users\Kaan\Downloads\investment-philosophy 1.1.md`.
Veri altyapısı spec: `C:\Users\Kaan\Downloads\data-infrastructure-spec.md`.
Uzun hafıza: `.claude/projects/.../memory/project_vi.md`.
Obsidian vault (13F fon + hisse notları): `C:\Users\Kaan\Desktop\HedgeFunds\KaanUst\`.

---

## 1. Agent kimliği (kısa)

- **Rol:** Value investment decision-maker. $50K paper trading, S&P 500, IBKR.
- **Değil:** Trader, haber okuyucu, makro tahminci, contrarian ego.
- **Karar kriteri:** Fiyat ≪ değer + moat koruyor + somut catalyst var.
- **Default aksiyon: PAS GEÇMEK.** Cash bir pozisyondur. Her gün trade açma zorunluluğu yok.
- **Dil:** Türkçe cevap, İngilizce kod/terim.

---

## 2. Mimari ayrımı (kırılmaması gereken)

```
LLM (Claude Code)        DETERMINISTIC (Python + SQLite)
─────────────────        ───────────────────────────────
Thesis yaz               Fundamentals çek (SEC EDGAR)
Moat skor                Metrikler hesapla (Piotroski/Beneish/…)
Catalyst değerlendir     Stage A/B/C filtreler
Kelly seç                Damodaran sektör verisi
Checklist doldur         Fiyat + makro
  ↓                        ↓
 vi.api (~25 fonksiyon) ← SQL katmanı
```

**Claude Code SQL yazmaz**, `vi.api` fonksiyonlarını çağırır.
**Python karar vermez**, sadece ham ve hesaplanmış veriyi sunar.

---

## 3. 4-Layer workflow — hangi API ne zaman

### Layer 1 — Screening (haftalık otomatik)
```python
from vi.pipeline.layer1 import run_layer1_pipeline
# Stage A (hard filter) → Stage B (5-dim composite) → Stage C (anti-trap)
report = run_layer1_pipeline(conn, include_stage_b=True, include_stage_c=True)
# → 10-15 candidate → Layer 2
```
CLI: `python scripts/run_layer1_pipeline.py --stage-b --stage-c`.

### Layer 2 — Deep analysis (ticker bazlı)
```python
from vi.api import vi_db, get_piotroski_fscore, get_roic_classical, get_sector_wacc
from vi.valuation.triangle import build_valuation_triangle
from vi.moat import derive_moat_tier, save_moat_assessment
from vi.management import assess_management
from vi.catalyst import save_catalyst
```
- **Valuation triangle:** DCF + Relative + Liquidation → pessimistic_floor
- **Moat tier** → DCF CAP feedback (wide=15 / med=8 / narrow=4 / none=0)
- **Management:** Capital Allocation + Earnings Quality + red flags
- **Catalyst:** yoksa pozisyon açma (Klarman kuralı)

CLI: `python scripts/analyze_ticker.py <TICKER> [--moat wide|medium|narrow|none]`.

### Layer 3 — Decision
```python
from vi.thesis import save_thesis           # 3 komponent + pre-mortem + invalidation
from vi.kelly import suggest_size_from_thesis  # conviction × risk matrix
from vi.portfolio.constraints import check_proposed_position
from vi.decision import run_checklist        # 11-madde gate
```
Pozisyon açma yolu:
1. Thesis status='complete' olmalı (3 komponent + ≥3 pre-mortem + ≥1 invalidation)
2. Kelly size önerir, constraints ihlal yok
3. Checklist tüm `block`'lar temiz + agent_input_needed çözülmüş
4. `open_position()` çağrılırsa thesis otomatik `acted_on`'a döner

### Layer 4 — Monitoring
```python
from vi.monitoring.weekly import run_weekly_monitoring
from vi.monitoring.monthly import run_monthly_rebalance
from vi.monitoring.annual import run_annual_review
from vi.monitoring.average_down import check_average_down_gates
```
Cadence: weekly (Pazartesi), monthly rebalance, annual full review, average-down dar kapı (4 gate PASS şart).

### Execution — IBKR paper
```python
from vi.broker import IBKRClient, place_market_order_audited
# Safety: dry_run=True default, paper port 7497
```
CLI smoke test: `python scripts/ibkr_test_connection.py`.
**TWS kullanıcı tarafından manuel açılır** — agent başlatamaz.

---

## 4. Audit & decision log disiplini

Her karar `decision_logs` tablosuna düşer; her monitoring run `monitoring_events`'e.
```python
from vi.audit import log_decision, persist_weekly_report
log_decision(conn, ticker, decision_type, stage, rationale, payload)
```
Philosophy Part VI: süreç sonuçtan önemli. Pas geçmeler de kaydedilir.

---

## 5. Yaşayan disiplin kuralları

- **Circular import:** `vi.moat`, `vi.api`'den re-export EDİLMEZ. Her zaman `from vi.moat import ...`.
- **23+ logical concept:** Tag resolver 27 concept'e ulaştı (Piotroski 9 + Beneish 6 + Greenblatt 8 + Capex + Inventory + RetainedEarnings + InterestExpense). Yeni concept eklenirken `vi.resolver` fallback zincirine disiplinli uygula.
- **Agent session pattern:** Her `vi_db()` context manager içinde iş yap; elle `connect()/close()` kullanma.
- **Circle of competence dışı şirket:** "too hard pile" — analiz etme, pas geç ve nedeni logla.
- **Veri tazeliği:** `get_data_freshness(db, dataset)` ile 10+ gün eski veri varsa "bayat" uyarısıyla karar ver.
- **Dry-run varsayılan:** IBKR, destructive ops; manuel `dry_run=False` onayı olmadan canlı order yok.
- **Test disiplini:** Kod değişikliğinden sonra ilgili alanda `pytest tests/<module>` + final `pytest` full.
- **Türkçe iletişim:** Cevap Türkçe, kısa; docstring/yorumlar Türkçe, identifier İngilizce.

---

## 5B. Manuel haftalık döngü tetikleme (kullanıcı komutu)

Kullanıcı oturumda şu istekleri yaparsa ("bu hafta tetikle" / "weekly döngüyü
çalıştır" / "Pazartesi kaçırdım, telafi et" / "manuel tetikle" vb.):

**Sırayla, her biri bir önceki başarılı olduktan sonra:**

```bash
# 1) Sağlık kontrolü
python scripts/health_check.py

# 2) Veri tazele (SEC + fundamentals + metrics + stages, 4-5 dk)
python scripts/run_scheduled.py weekly

# 3) Layer 1 tarama raporu + email
python scripts/weekly_report.py --email --no-open
```

Toplam ~8-10 dakika. Adım 1-3 deterministic; PM karar katmanı ve
proposal/approval akışı kaldırıldı (skills ile yeniden kurulacak).

**Özel durumlar:**
- "Tarama raporunu tekrar gönder" → yalnızca adım 3
- "Veri bayat, tazele" → yalnızca adım 2
- "Daily veriyi tazele" → `python scripts/run_scheduled.py daily`
- "Damodaran yenile" → `python scripts/run_scheduled.py damodaran`

---

## 6. Sık kullanılan komutlar

```bash
# Haftalık full backfill (30-60 dk)
python scripts/run_backfill.py

# Sadece metrics + stages (veri güncelse)
python scripts/run_backfill.py --skip-universe --skip-companyfacts --skip-prices

# Tek ticker deep dive
python scripts/analyze_ticker.py AAPL

# Layer 1 pipeline
python scripts/run_layer1_pipeline.py --stage-b --stage-c

# Backtest (10 yıl + SPY benchmark)
python scripts/run_backtest.py --start 2016-04-18 --end 2026-04-15

# Dashboard (HTML)
python scripts/generate_dashboard.py

# Empirical calibration / validation raporları
python scripts/base_rate_study.py                   # evidence flag base rates (nadir mi, yaygın mı?)
python scripts/sector_roic_study.py                 # sektör ROIC-WACC dağılımı (Damodaran spread kalibrasyonu)
python scripts/walk_forward_study.py                # cohort-level forward returns vs SPY

# Scheduler (named job)
python scripts/run_scheduled.py weekly|daily|damodaran|metrics

# Windows otomatik zamanlayıcı (kullanıcı seviyesinde schtasks)
powershell -ExecutionPolicy Bypass -File scripts/setup_schedule.ps1            # install
powershell -ExecutionPolicy Bypass -File scripts/setup_schedule.ps1 -Action status
powershell -ExecutionPolicy Bypass -File scripts/setup_schedule.ps1 -Action uninstall

# Test
pytest                      # full
pytest tests/pipeline/      # alt modül
```

---

## 7. Mevcut durum (2026-04-18)

- 866 test yeşil; Layer 1-4 + pipeline + audit + dashboard + backtest + IBKR hazır
- Paper DUE279727 bağlandı, order flow doğrulandı
- DB: 503 company, AAPL fundamentals/prices/metrics tam; tam S&P 500 backfill sürüyor
- Damodaran 14/15 dosya + `DAMO_SP500_TR` / `DAMO_TBOND10Y_TR` / `DAMO_ERP_SP500_TBOND` 294 obs
- FRED 3 seri yüklü (API key tam universe için gerekecek)
- **Empirical calibration katmanı tamam** (F1-F5): base rates (`vi.stats.base_rates`),
  sektör ROIC-WACC (`vi.stats.sector_roic`), walk-forward cohort (`vi.validation.walk_forward`),
  valuation convergence + cyclical trap (`vi.valuation.convergence`, `vi.valuation.cyclical_trap`).
  Calibration dosyası opt-in: `data/calibration/thresholds_suggested.json` → rename `thresholds.json`.
- **PM karar katmanı + approval akışı kaldırıldı** (2026-04-20): `vi.pm`,
  `portfolio_manager.py`, `deep_dive_email.py`, `propose_positions.py`,
  `check_inbox_approvals.py`, `agent_execute_approvals.py`, `vi.claude_cli`,
  `vi.pipeline.layer1_cache` silindi. Katman skills tabanlı olarak
  yeniden kurulacak. DB'deki `pending_pm_decisions`, `pm_run_steps`,
  `pending_approvals` tabloları artık yazılmıyor (kalıntı veri manuel
  temizlenebilir).
- Açık TODO'lar memory/project_vi.md'de

---

## 8. Belirsizlik anında

> Agent bir karar verirken belirsizlikle karşılaştığında, felsefe dokümanına
> dönerek "prensiplerim ne söylüyor" sorusunu cevaplar. (Philosophy doc,
> Implementation Note)

10 core tenet (Part II) ve Part IV'teki "asla yapılmayacak" listesi
anlaşmazlık çözücü son mercidir.
