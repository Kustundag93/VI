# VI Agent — Kullanım Rehberi

Bu doküman **sen (Kaan)** için. Sistem büyük ölçüde otonom; bu rehber
sadece email'leri nasıl okuyacağını, reply'ları nasıl atacağını ve sorun
çıkarsa ne yapacağını anlatır.

**Mimari özet:**
- Deterministik iş (veri, pipeline, metrikler) → Python + scheduler
- Analiz + karar taslağı (thesis, moat, Kelly) → Claude Code headless (otonom)
- Onay → Sen Gmail'den reply
- Order → IBKR TWS paper (reply sonrası Claude Code'da manuel komut)

**Kurulum durumu ✅:** Scheduler kuruldu, IBKR paper DUE279727 bağlı, ilk
veri dolumu yapıldı, Gmail SMTP + IMAP + Claude Code OAuth token ayarlı,
local HTTP server arkada çalışıyor.

---

## 1. Haftalık döngü (her Pazartesi, tamamen otonom)

Scheduler Pzt sabahı sırasıyla çalışır; sen hiçbir şey başlatmazsın.

| Saat | Task | Çıktı |
|---|---|---|
| 09:00 | `VI_Weekly` | SEC + companyfacts + events + metrics tazele |
| 09:15 | `VI_WeeklyReport` | **Mail 1** → Layer 1 tarama raporu (top 30 ticker, sütun sözlüğü, pozisyon flag'leri) |
| 09:30 | `VI_DeepDive` | **Mail 2** → Her quality-gate adayı için Claude thesis/moat/pre-mortem/Kelly analizi |
| 09:45 | `VI_Propose` | **Mail 3..N** → AÇ önerisi olan her aday için ayrı onay emaili |

Ayrıca her gün 12:00 **VI_Daily** (FRED + prices), 15 Ocak **VI_Damodaran**
(sektör base rate'ler) çalışır.

### Senin haftalık işin

1. Gmail'i aç — 3+N mail görmelisin
2. **Mail 1 (tarama)** — bu haftanın universe sağlık özeti
3. **Mail 2 (deep dive)** — her aday için detaylı analiz
4. **Mail 3..N (öneriler)** — her biri ayrı bir teklif, karar ver:
   - **EVET için:** Reply → body'ye `EVET <TICKER>` yaz → Send
   - **HAYIR için:** Reply → body'ye `HAYIR <TICKER>` yaz → Send
   - **Görmezden gel:** 3 gün sonra otomatik expire
5. Reply'ları attıktan sonra Claude Code oturumunda tek komut:
   > "Gmail'deki onay replylerimi işle, gerçek paper order gönder."

   → Claude `python scripts/check_inbox_approvals.py --live --mark-seen`
   çalıştırır, her EVET için TWS'e paper order atar, her HAYIR için
   teklifi iptal eder, her biri için confirmation email gönderir.

**TWS açık olmalı** — aksi halde order fail, pozisyon DB'de `open` kalır
ama IBKR'da görünmez.

### Email format

Onay maili:
```
Subject: Re: [VI] Pozisyon önerisi: MAS — %9.0 (Conv 4/Risk 2)
Body:
EVET MAS
```

Confirmation mailleri (otomatik gelir):
- `[VI] ✓ MAS pozisyonu açıldı (paper)` — başarılı açılış
- `[VI] ✗ MAS teklifi reddedildi` — HAYIR sonucu

---

## 2. Sistem sağlığı (tamamen otonom)

Scheduler bir şeyler bozulursa Gmail'e alert atar:
- `[VI] <job> — STALE` → bir dataset 10+ gün bayat
- `[VI] <job> — FAIL` → alt işlerden biri hata verdi

**Alert yoksa sistem yeşil, hiçbir şey yapma.**

**Alert geldiğinde:**
```bash
python scripts/health_check.py                   # detay
```

Stale dataset'e göre ilgili job'u elle tetikle:

| Stale dataset | Komut |
|---|---|
| `companyfacts`, `sec_events`, `metrics`, `universe` | `python scripts/run_scheduled.py weekly` |
| `fred`, `prices` | `python scripts/run_scheduled.py daily` |
| `damodaran_datasets` | `python scripts/run_scheduled.py damodaran` |

Tipik hatalar: HTTP 429/503 (5 dk bekle, tekrar), connection error (internet
kontrol), parse error (format değişmiş, bana haber ver).

---

## 3. Dashboard & raporlar — sabit URL'ler

Local HTTP server boot-at-startup olarak arka planda çalışıyor. Tarayıcıdan:

| URL | Ne gösterir |
|---|---|
| http://localhost:8080/dashboard_latest.html | Portföy durumu (pozisyonlar, sektör dağılımı, flag'ler, veri tazeliği) |
| http://localhost:8080/weekly_latest.html | En güncel Layer 1 tarama raporu |
| http://localhost:8080/deepdive_latest.html | En güncel deep dive analizleri |
| http://localhost:8080/ | Tüm rapor dizini |

Dashboard'u yenilemek istersen:
```bash
python scripts/generate_dashboard.py
```

---

## 4. Aylık rebalance (ayın ilk iş günü — manuel Claude Code)

Claude Code oturumunda:
> "Monthly rebalance çalıştır. Her pozisyon için Kelly drift, trim/add/exit
> adaylarını göster."

Çıktıda 4 action tipi:
- `trim_concentration` — pozisyon %20+ oldu → %15'e trim
- `add` — Kelly ideal'in altında, ekleme
- `trim` — Kelly ideal'in üstünde
- `exit_candidate` — conviction <3'e düştü

Her işlem için sen manuel onay verirsin.

---

## 5. Yıllık full review (Ocak ilk haftası)

Claude Code'da:
> "Annual review çalıştır. Her pozisyon için 'bugün yeni açsaydım açar
> mıydım?' sorusuna cevap ver."

"Hayır" → **exit aday**.

15 Ocak civarı VI_Damodaran otomatik çalışır; sonrasında:
> "Damodaran güncel değerler geldi. Açık pozisyonlarımın valuation
> triangle'ını yeniden hesapla, thesis snapshot'larını güncelle."

---

## 6. Pozisyon kapatma

6 meşru sell trigger (philosophy Part III.d):
1. Thesis broken — invalidation kriterinden biri tetiklendi
2. Fair value reached — spot ≥ %90 × DCF
3. Better opportunity — yeni IRR > mevcut IRR × 1.5
4. Concentration limit — pozisyon %20 üstüne çıktı → %15'e trim
5. Annual review fail
6. Discontinuity alert — CEO+CFO ayrılması + restatement kombosu

Claude Code'da:
> "MAS'ı sell_reason='fair_value_reached' ile kapat. Dry_run → gerçek."

Post-mortem:
> "MAS kapandı, pozisyon outcome kaydı düş: gerçek PnL, thesis doğrulandı mı,
> hangi component yanlış çıktı, gelecek dersler."

---

## 7. Audit / takip

Her karar izlenir (philosophy Part VI gereği).

```bash
python scripts/health_check.py                       # sistem durumu
python scripts/run_scheduled.py weekly --show-freshness   # veri tazeliği
```

Claude Code'da:
> "Son 7 gün decision_logs özet."
> "Son 30 gün monitoring events: kaç flag, hangi ticker?"

---

## 8. Sorun giderme

**Scheduler çalışmadı:**
```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup_schedule.ps1 -Action status
```
`Ready` değilse re-install.

**IBKR bağlantı hatası:**
- TWS açık mı?
- API settings port 7497 enabled?
- Trusted IP `127.0.0.1` listede?
- `python scripts/ibkr_test_connection.py`

**Local HTTP server cevap vermiyor:**
- Arka planda çalışıyor mu? Task Manager → `pythonw.exe` process
- Reboot sonrası Windows Startup klasöründeki `vi_server_startup.vbs` tetiklemeliydi
- Manuel başlat: `python scripts/serve_reports.py`

**Email gelmedi:**
- Gmail spam klasörünü kontrol et
- `.env` → `GMAIL_APP_PASSWORD` geçerli mi?
- Test: `python scripts/send_health_email.py --smoke-test`

**Claude headless çalışmıyor:**
- `claude --version` → CLI kurulu mu?
- `.env` → `CLAUDE_CODE_OAUTH_TOKEN` dolu mu?
- Test: `echo "2+2" | claude -p`

---

## 9. "Bugün ne yapmalıyım?" — karar ağacı

```
Gmail'de alert var mı? ([VI] <job> — STALE/FAIL)
├── Evet → Bölüm 2 (health_check + ilgili job tetikle)
└── Hayır, devam

Bugün Pazartesi mi?
├── Evet → Gmail'de 3+ VI mail olmalı
│   └── Öneri mailleri (Mail 3..N)?
│       ├── EVET/HAYIR reply at → Claude Code'da "onayları işle"
│       └── Hiç öneri gelmedi (0 aday) → pas, disiplin
├── Ayın 1'i → Bölüm 4 (aylık rebalance)
├── 15 Ocak → Bölüm 5 (yıllık review)
├── Pozisyonda monitoring flag var mı (dashboard'da)?
│   └── Evet → Claude Code'da "X için invalidation kontrol et, exit mi trim mi?"
└── Hiçbiri → pas. Cash bir pozisyondur, fırsat yoksa konuşlandırma yapılmaz.
```

---

## 10. Elle tetikleme komutları (acil/test için)

```bash
# Haftalık rapor
python scripts/weekly_report.py --email

# Deep dive email
python scripts/deep_dive_email.py

# Pozisyon önerisi üret (tek ticker test)
python scripts/propose_positions.py --tickers ADP

# Reply'ları işle — dry-run
python scripts/check_inbox_approvals.py

# Reply'ları işle — gerçek paper order (TWS açık)
python scripts/check_inbox_approvals.py --live

# Sistem sağlığı
python scripts/health_check.py

# Scheduled job (elle)
python scripts/run_scheduled.py weekly|daily|damodaran|metrics
```

---

## 11. Felsefe hatırlatması

> "Cash bir pozisyondur, default değil. Fırsat yoksa konuşlandırma yapılmaz."
> "Pas geçmek meşru bir karardır. Her hafta pozisyon açmak zorunda değilsin."
> "Süreç, sonuçtan önemlidir."

Sıfır AÇ mail gelen hafta = iyi disiplin, eksik değil.
Philosophy doc ayda bir: `C:\Users\Kaan\Downloads\investment-philosophy 1.1.md`.

---

## Ek A — Yeniden kurulum (sıfırdan)

Başka makineye kurma veya reset senaryosunda:

```bash
# 1. Python 3.11+ venv
python -m venv .venv
source .venv/Scripts/activate
pip install -e ".[dev]"

# 2. Claude Code CLI (maliyetsiz, abonelik içinde)
npm install -g @anthropic-ai/claude-code
# npm global dir'i PATH'a ekle (%APPDATA%\npm)
claude setup-token
# Token'ı .env'de CLAUDE_CODE_OAUTH_TOKEN olarak kaydet

# 3. .env dosyası
cp .env.example .env
# Doldur: SEC_USER_AGENT, FRED_API_KEY, GMAIL_USER, GMAIL_APP_PASSWORD,
#         NOTIFY_EMAIL, CLAUDE_CODE_OAUTH_TOKEN

# 4. DB şema + ilk veri dolumu (30-60 dk)
python scripts/init_db.py
python scripts/run_backfill.py

# 5. IBKR TWS paper hesap bağlantısı
# TWS → Global Configuration → API:
#   Enable ActiveX and Socket Clients ✅
#   Socket port: 7497
#   Trusted IPs: 127.0.0.1
python scripts/ibkr_test_connection.py

# 6. Windows scheduler (6 task)
powershell -ExecutionPolicy Bypass -File scripts/setup_schedule.ps1

# 7. Local HTTP server boot-at-startup
# vi_server_startup.vbs dosyasını Windows Startup klasörüne kopyala:
# %APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\
```

Kaldırma: `powershell scripts/setup_schedule.ps1 -Action uninstall`, VBS
dosyasını Startup klasöründen sil.

---

## Ek B — Altyapı özeti (hızlı referans)

**Scheduler task'ları:**
- `VI_Daily` — her gün 12:00 (FRED + prices)
- `VI_Weekly` — Pzt 09:00 (SEC + metrics)
- `VI_WeeklyReport` — Pzt 09:15 (tarama raporu email)
- `VI_DeepDive` — Pzt 09:30 (Claude deep dive analizleri email)
- `VI_Propose` — Pzt 09:45 (otonom pozisyon önerisi + onay email)
- `VI_Damodaran` — 15 Ocak 09:00 (yıllık sektör datası)

**Ayrıca:** `vi_server_startup.vbs` boot-at-startup (local HTTP server 8080).

**Dosya konumları:**
- Spec + felsefe → `C:\Users\Kaan\Downloads\investment-philosophy 1.1.md`, `data-infrastructure-spec.md`
- CLAUDE.md (operasyonel) → `C:\Users\Kaan\Desktop\VI\CLAUDE.md`
- DB → `data/vi.db`
- Raporlar → `data/reports/`
- Cache (Damodaran vs.) → `data/cache/`
- Memory (agent hatırlaması) → `.claude/projects/.../memory/project_vi.md`
