# Value Investment Agent — Operasyonel Rehber (Rebuild v2)

**Durum (2026-04-27):** Proje **sıfırdan yeniden inşa** sürecinde. Eski hesap katmanı (DCF, Triangle, Layer 1 sıralaması, Piotroski/Beneish skorları) terk edildi. Felsefe v2 yazıldı, kod yeniden yazılacak.

---

## 1. Tek doğruluk kaynağı

- **Felsefe:** [investment-philosophy-v2.md](investment-philosophy-v2.md) — bu doküman tek doğruluk kaynağıdır. Yeni kodun her parçası bu felsefeden türetilir.
- **Eski felsefe doc'u** (`C:\Users\Kaan\Downloads\investment-philosophy 1.1.md`) artık **geçersiz**.
- Bu CLAUDE.md, v2 kodu inşa edildikçe genişleyecek. Şu an sade tutuluyor.

---

## 2. Eski kod erişimi

Eski hesap katmanı bu repo'dan **silindi**. Tarihçe korunuyor:

```bash
# Eski koda bakmak
git show v1-archive:src/vi/valuation/dcf.py
git diff v1-archive rebuild/v2 -- src/vi/api.py

# Eski branch'ler de erişilebilir
git checkout research/triangle-baseline   # eski Phase 3 çalışması
git checkout main                          # main hâlâ eski sistemi içerir
```

### Disiplin kuralı (önemli)

> **Eski koda bakarken amacımız kaynak veriyi/şemayı anlamak, mantığı kopyalamak değil.**
>
> Eğer eski kodun bir mantığını yeniye taşımak istiyorsam, **felsefe v2'ye göre yeniden değerlendirip yeniden yazarım** — eski kodu *al-yapıştır* etmem.
>
> Sebep: Eski sistem sebep değil sonuç odaklı, statik eşik tabanlı, sektörel bağlam zayıftı. Mantığını kopyalarsak v2 = v1 + yeni ad olur, başarısız olur.

---

## 3. Korunan altyapı

Bu modüller **v2'de de geçerli** kalır (felsefeden bağımsız altyapı):

```
src/vi/collectors/   → SEC EDGAR, Damodaran, FRED, yfinance veri çekme
src/vi/db.py + db/   → SQLite bağlantı katmanı
src/vi/config/       → Konfigürasyon
src/vi/splits.py     → Hisse split düzeltmesi
src/vi/audit.py      → Decision logging altyapısı
src/vi/broker.py     → IBKR (paper trade)
src/vi/notifications.py → Email
src/vi/format.py     → Formatlama
src/vi/obsidian/     → Obsidian vault entegrasyonu
src/vi/scheduler/    → Cron / zamanlama
src/vi/utils.py      → Genel yardımcılar
src/vi/resolver.py   → SEC concept tag mapping (v2'de gözden geçirilecek)
src/vi/data_quality/ → Veri kalitesi kontrolleri (v2'de gözden geçirilecek)
```

---

## 4. Korunan veri

```
DB tabloları (data/vi.db):
  companies, fundamentals, prices, damodaran_*, sec_events,
  macro_series, stock_splits, universe_changes,
  collector_runs, refresh_log, data_completeness

Önemli not:
  - Bu tablolar HAM kaynak verisi (SEC, Damodaran, FRED, yfinance).
  - Eski hesap tabloları (stage_a/b/c_results, company_metrics, theses,
    catalysts, moat/management_assessments) koruluyor ama yazılmıyor.
    V2 inşası sırasında temizlenecek.
```

---

## 5. Sıradaki adımlar

```
1. ✅ Felsefe v2 yazıldı
2. ✅ Eski hesap katmanı silindi (bu commit)
3. ⏳ 7-boyutlu manuel peer tag pilot (20 şirket)
4. ⏳ Pilot başarılıysa tam roll-out (~500 şirket)
5. ⏳ V2 hesap katmanı inşası (felsefe v2'ye göre)
6. ⏳ V2 testleri
7. ⏳ V2 ile haftalık tarama
8. ⏳ Eski v1-archive tag'i ve eski branch'ler temizlenir
```

---

## 6. Komutlar (hâlâ geçerli — saf veri katmanı)

```bash
# Sağlık kontrolü
python scripts/health_check.py

# Veri tazeleme
python scripts/refresh_universe.py
python scripts/refresh_fundamentals.py
python scripts/refresh_prices.py
python scripts/refresh_damodaran.py
python scripts/refresh_fred.py
python scripts/refresh_events.py

# IBKR test
python scripts/ibkr_test_connection.py

# Test (artık çok az test kalmış — sadece korunan modüller)
pytest
```

---

## 7. Belirsizlik anında

> Agent bir karar verirken belirsizlikle karşılaştığında, **felsefe v2 dokümanına** dönerek "prensiplerim ne söylüyor" sorusunu cevaplar.

3 ana soru ve 4 meta prensip (sayı yargı yerine geçmez, sebep > sonuç, dinamik > statik, bağlam > mutlak) anlaşmazlık çözücü son mercidir.

Default eylem: **pas geç**. Cash bir pozisyondur.

---

## 8. Türkçe iletişim

- Cevap Türkçe, kısa
- Docstring/yorumlar Türkçe
- Identifier (değişken, fonksiyon adı) İngilizce
