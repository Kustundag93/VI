# Modern Ucuzluk Araştırması

Bu klasör, Layer 1 filtrelerimizdeki "ucuzluk" (cheapness) tanımını modern, veri-kanıtlı bulgularla yeniden düşünme çalışmasıdır.

## Neden bu klasör var?

2026-04-22 haftalık taramasında MAG7 hisselerinin hepsi "pahalı" veya "riskli" olarak damgalandı. Oysa bu şirketler son 10 yılda endeksi açık farkla yendi. Mevcut ucuzluk tanımımız (fiyat vs DCF+relative+liquidation üçgen medyanı) modern compounder'ları sistematik olarak cezalandırıyor gibi görünüyor.

Bu araştırma **bir test** — bir bulguya varırsak uygulayacağız, varamazsak mevcut sistem aynen kalacak. Hiçbir fazında mevcut kod/veri zarar görmez.

## İzolasyon

- Bu klasördeki kodlar `src/vi/`'ye dokunmaz
- Veritabanında yazma yapmaz, sadece okur
- Kendi branch'ında yaşar: `research/modern-cheapness`
- Çıktılar `data/research/cheapness/` altında — prod DB'den ayrı

## Dosya yapısı

| Dosya | Ne anlatıyor | Durum |
|-------|--------------|-------|
| [00_glossary.md](00_glossary.md) | Tüm finansal + akademik terimler (sıfırdan) | ✅ |
| [01_problem.md](01_problem.md) | Mevcut "ucuzluk" tanımı neden yetersiz? | ✅ |
| [02_novy_marx.md](02_novy_marx.md) | Profitability faktörü — Novy-Marx 2013 | ✅ |
| [03_qmj_asness.md](03_qmj_asness.md) | Quality Minus Junk — AQR 2019 | ✅ |
| [04_mauboussin_roic.md](04_mauboussin_roic.md) | ROIC persistence — Mauboussin | ✅ |
| [05_reverse_dcf.md](05_reverse_dcf.md) | Reverse DCF / Expectations Investing | ✅ |
| [06_practitioners.md](06_practitioners.md) | Smith / Akre / Sleep / Kantesaria | ✅ |
| [07_hypotheses.md](07_hypotheses.md) | Test edilebilir hipotez seti (Faz 2 girdisi) | ✅ |

## Faz haritası

1. **Literatür** (bu klasör) → test edilebilir hipotezler
2. **Aday metrik kodu** → `research/cheapness/metrics.py`
3. **Backtest** → `data/research/cheapness/results.csv`
4. **Karar** → `03_decision.md`
5. **Implementasyon** (sadece karar "go" ise) → `src/vi/layer1/stage_b.py` güncelleme
