# CLAUDE.md: Rüzgâr ve Güneş Üretiminin Olasılıksal Tahmini ve Karar Değeri

Bu dosya, Claude Code'un bu depoda nasıl çalışacağını tanımlar. Çalışmaya başlamadan önce bunu, sonra `docs/PLAN.md` ve `docs/DATA_NOTES.md` dosyalarını oku.

## 1. Proje özeti

- **Ders:** Matematik Mühendisliği, Çok Disiplinli Tasarım Projesi. Bireysel, yaklaşık 12 hafta.
- **Araştırma sorusu:** Kalibre edilmiş olasılıksal tahmin aralıkları, tek noktalı tahmine göre ertesi gün teklif kararında dengesizlik maliyetini ne kadar azaltır?
- **Ana vaka:** Türkiye saatlik rüzgâr üretimi. **İkinci vaka:** güneş üretimi (yalnızca gündüz saatleri).
- **Veri:** EPİAŞ Şeffaflık Platformu (üretim, PTF), hava verisi (kaynak henüz seçilmedi).
- **Çıktılar:** veri hattı, tahmin modelleri, kalibrasyon analizi, karar simülasyonu, basit karar destek paneli, rapor, düzenli kod deposu.
- **Dürüstlük çerçevesi:** Bu bir ders projesi ve geriye dönük bir analizdir. Gerçek ticaret sistemi değildir. Sonuç "azaltıyor", "fark yok" ya da "koşula bağlı" olabilir. Hangisi çıkarsa çıksın olduğu gibi raporlanır.

## 2. Çalışma kuralları (öncelikli)

1. **Küçük adım, çalıştır, göster.** Her adımda kodu çalıştır, çıktıyı göster, sonra ilerle. Çalıştırmadığın kodu "çalışıyor" diye sunma.
2. **Sayı uydurma.** Raporda veya panelde görünen her sayı bir script veya notebook çıktısından gelmeli ve `reports/` altına yazılmalı. Rastgelelik için sabit seed kullan.
3. **Belirsizlikte sor.** Varsayım yapman gerekiyorsa önce sor. Alınan her karar `docs/DECISIONS.md` dosyasına tarih ve gerekçeyle yazılır.
4. **Zaman sızıntısına dikkat.** Her özellik, tahmin anında gerçekten bilinebilir olmalı. Rastgele (shuffle) bölme yok, zaman sıralı bölme kullan.
5. **Gizli bilgi.** `.env` dosyası ve kimlik bilgileri asla commit edilmez, çıktıya basılmaz, loglanmaz. `.env.example` yalnızca değişken adlarını içerir.
6. **Kapsam disiplini.** Sıra: (a) rüzgârda uçtan uca çalışan sürüm, (b) güneş vakası, (c) panel, (d) süsleme. Bir önceki aşama bitmeden sonrakine geçme.
7. **Rapor metni öğrencinindir.** Claude yapı önerir, teknik açıklama yapar, geri bildirim verir. Öğrencinin yerine rapor yazmaz. Her anlamlı yardım `docs/AI_USAGE.md` dosyasına kısaca not edilir (tarih, ne için yardım alındı). Bu not, ders formundaki yapay zekâ etik beyanını dürüstçe doldurmak için gereklidir.
8. **Hata ve belirsizliği saklama.** Bir şey çalışmıyorsa veya sonuç şüpheliyse açıkça söyle.

## 3. Doğrulanmış bilgiler (EPİAŞ erişimi)

Bunlar öğrencinin kendi hesabıyla yaptığı testlerle görüldü:

- Erişim `eptr2` Python paketiyle çalışıyor: `from eptr2 import EPTR2`. Kimlik bilgileri ortam değişkeni veya `.env` ile verilir (değişken adlarını güncel eptr2 dokümanından doğrula).
- `eptr.call("mcp", start_date=..., end_date=...)`: PTF. Sütunlar: `date`, `hour`, `price` (TL/MWh), `priceUsd`, `priceEur`.
- `eptr.call("rt-gen", ...)`: gerçek zamanlı üretim, saatlik, 19 sütun (`date`, `hour`, `total`, `wind`, `sun`, `naturalGas`, `dammedHydro`, `lignite`, `river`, `importCoal`, `fueloil`, `geothermal`, `asphaltiteCoal`, `blackCoal`, `biomass`, `naphta`, `lng`, `importExport`, `wasteheat`). **Birincil üretim kaynağı budur.**
- `eptr.call("ren-rt-gen", ...)`: Türkçe sütun adlı (`ruzgar`, `gunes` vb.) ve görünüşe göre daha dar kapsamlı bir servis. 2023 sonrası `rt-gen`'den ayrışıyor. Kapsamı doğrulanmadı. Kullanma, yalnızca karşılaştırma için tut.
- `eptr.get_available_calls()` mevcut servisleri listeler (toplam 232 servis).
- Ek servisler (2025-08-01/03 kısa testi): `smp` (`systemMarginalPrice`), `mcp-smp-imb`, `load-plan` (`lep`, gün öncesi talep tahmini), `rt-cons` (`consumption`), `uevm` (uzlaştırma üretimi, 20 sütun, `sun` ve `wind` dahil), `ren-uevm` ve `ren-ul-gen` (dar alt küme gibi görünüyor, kapsamı doğrulanmadı). `imbalance-price` ve `dpp` tanımlı değil. `kgup` ve `dpp-bulk` listede var, test edilmedi.
- Servislerin zaman sütunları farklı biçimde: birleştirmede saat dilimli `date` sütununu kullan.
- 2020-01 – 2026-09 arası `rt-gen` ve `mcp` için 81 ayın hepsinde satır sayısı beklenene eşit, yinelenen kayıt ve rüzgârda boş değer yok (aylık denetim tablosuyla doğrulandı).
- Ham veri Google Drive'da (`wind-solar-forecast/raw`): 486 CSV (81 ay × 6 servis: `gen` = rt-gen, `mcp`, `imb` = mcp-smp-imb, `lep` = load-plan, `cons` = rt-cons, `uevm`), Ocak 2020 – Eylül 2026. Servis hata vermeden **boş tablo** döndürebiliyor, bu yüzden yüklerken satır sayısı mutlaka kontrol edilmeli.
- `uevm` Eylül 2026 için boş (0 satır). `lep` Mayıs 2026'da 720 satır (beklenen 744, ayın bir günü eksik, hangi gün olduğu doğrulanmadı). Diğer tüm ay ve servislerde satır sayısı beklenene eşit.
- Rüzgâr: `uevm` / `rt-gen` aylık tepe oranı 2020–2026 boyunca 0,99–1,04. İki seri tutarlı.
- Gece (00–03) güneş değeri sıfır değil: `uevm` ortalaması 1,1 (2020) → 18,8 MWh (2026), `rt-gen` 0,0 → 1,5. Gündüz tepe değerlere göre çok küçük (binde bir), nedeni doğrulanmadı (depolamalı veya hibrit santral, sınıflandırma ya da ölçüm artefaktı olabilir). Güneşi yalnızca gündüz saatlerinde modelle ve bunu raporda veri notu olarak yaz.
- 1 Ağustos 2020, 2022, 2024 ve 2025 için örnek günlerde 24 satır/gün eksiksiz geldi.
- Tarih alanları `+03:00` ofsetiyle geliyor.
- Haftalık örneklerde (Şubat, Mayıs, Ağustos, Kasım; 10–16'sı) `rt-gen` haftalık tepe değeri: güneş 98 (Şubat 2020) → 3.225 (Ağustos 2025), rüzgâr 5.854 (Şubat 2020) → 9.494 (Ağustos 2025).

## 4. Doğrulanmamış / açık noktalar (ilk haftaların işi)

| Konu | Durum | Not |
|---|---|---|
| Hava verisi kaynağı | Seçilmedi | Kaynak seç, erişimi test et, DATA_NOTES'a yaz |
| Dengeleme (dengesizlik) fiyatı (SMF) | **Çalışıyor** (`mcp-smp-imb`, `smp`) | Sütunlar: `ptf`, `smf`, `positiveImbalance`, `negativeImbalance`, `systemStatus`. İlk 3 satırda `positiveImbalance = 0.97 × min(ptf, smf)` ve `negativeImbalance = 1.03 × max(ptf, smf)` tutuyor; tüm dönem ve kural değişiklikleri için doğrulanmadı. SMF bazı saatlerde 3.400'de sabit (fiyat tavanı olabilir, doğrulanmadı) |
| Güneş serisinde kapsam değişimi | Kısmen doğrulandı | `uevm` güneş tepe değeri / `rt-gen` güneş tepe değeri oranı: 2020 başında ~33, 2021 sonunda ~8, 2023'ten sonra ~5–6 civarında sabit. `rt-gen` toplam güneşin yaklaşık beşte biri kadarını görüyor ve kapsamı 2020–2022'de genişlemiş görünüyor (yorum, kanıt değil). Hedef seri seçimi (`rt-gen` 2023+ veya `uevm`) ilk iki haftada yapılacak |
| Üretim biriminin (MW/MWh) doğruluğu | Doğrulanmadı | `describe` ile veya doküman ile kontrol et |
| Toplu çekimde hız sınırı ve geçmiş derinliği | Test edilmedi | Aylık parçalar halinde çek, hataya dayanıklı yaz, ham CSV olarak kaydet |
| Kurulu güç serisi | Yok | Yoksa "görünür kapasite" (kayan pencere tepe değeri) ile normalleştir |
| Gün öncesi piyasa kapanış saati | Doğrulanmadı | Tahmin zamanı (D-1 bilgi kümesi) tanımını buna göre koy |

## 5. Metodolojik uyarılar (kritik)

- **Hava verisi sızıntısı:** Gerçekleşen hava değerlerini özellik olarak kullanmak doğruluğu olduğundan iyi gösterir. Mümkünse hava **tahmini** kullan. Yoksa yalnızca gecikmeli özellikler (saat, takvim, gecikmeli üretim) kullan ve sınırlamayı yaz.
- **Trend ve kapasite artışı:** Ham MW yerine görünür kapasiteye oranlı üretim (kapasite faktörü benzeri) modelle. Normalizasyon yöntemini DECISIONS'a yaz.
- **Güneş:** Geceler sıfır. Yalnızca gündüz saatlerini modelle. Eğitim ve test penceresini kapsam sıçramalarına göre seç (ör. yakın dönem).
- **Conformal prediction ve zaman serisi:** Klasik conformal garantisi değiştirilebilirlik (exchangeability) varsayar, zaman serisinde bu tam sağlanmaz. Kalibrasyon penceresini yakın tut (rolling/split conformal), kapsama oranını zaman içinde izle, sınırlamayı raporda açıkça yaz.
- **Karar katmanı:** Eksik ve fazla sapma maliyeti doğrusal ve asimetrik varsayıldığında en iyi teklif, üretim tahmin dağılımının `tau = c_fazla_uretim / (c_fazla_uretim + c_eksik_uretim)` kantilidir (gazete satıcısı mantığı). Burada `c_eksik_uretim`, tekliften az üretilen MWh'nin maliyetidir (negatif dengesizlik fiyatı − PTF), `c_fazla_uretim` ise teklifi aşan üretimin MWh başına maliyetidir (PTF − pozitif dengesizlik fiyatı). Eksik üretim pahalıysa tau düşer ve daha temkinli (düşük) teklif verilir. Maliyetler SMF/PTF'den türetilemezse parametrik (ör. PTF'nin belirli bir katı) tanımlanır ve **duyarlılık analizi zorunludur**. Gerçek piyasa kuralları sadeleştirilir, bu sadeleştirme raporda açıkça yazılır.

## 6. Değerlendirme ölçütleri

- Olasılıksal kalite: pinball (kantil) kaybı, CRPS (kantillerden yaklaşık), kapsama oranı, ortalama aralık genişliği.
- Doğrulama: rolling-origin (zaman sıralı) çapraz doğrulama.
- Kıyas tabanları: persistans (aynı saat, önceki gün / önceki hafta), mevsimsel naif, SARIMA.
- Olasılıksal modeller: kantil regresyon, kantil kayıplı LightGBM.
- Karar sonucu: nokta tahminli teklife göre toplam dengesizlik maliyeti farkı ve duyarlılık analizi.

## 7. Önerilen depo yapısı

```
.
├── CLAUDE.md
├── README.md
├── pyproject.toml           # veya requirements.txt
├── .env.example             # yalnızca değişken adları
├── .gitignore               # .env, data/raw, data/interim dahil
├── data/
│   ├── raw/                 # git'e girmez
│   ├── interim/             # git'e girmez
│   └── processed/
├── notebooks/               # yalnızca keşif; nihai mantık src/ içinde
├── src/
│   ├── data/                # fetch_epias.py, clean.py
│   ├── features/
│   ├── models/              # baselines.py, quantile.py, conformal.py
│   ├── decision/            # simulate.py
│   └── evaluation/
├── app/                     # karar destek paneli (en son)
├── tests/
├── reports/                 # figürler, tablolar, rapor
└── docs/
    ├── PLAN.md
    ├── DECISIONS.md
    ├── DATA_NOTES.md
    └── AI_USAGE.md
```

## 8. Kod kuralları

- Python 3.11+, tip ipuçları, küçük fonksiyonlar. Biçim ve lint için `ruff`, test için `pytest`.
- **Dil kuralı:** Öğrenciyle sohbet **Türkçe**. Projeyle ilgili her şey **İngilizce**: kod, yorum satırları, değişken ve dosya adları, commit mesajları, README, `docs/` dosyaları, panel arayüz metinleri, grafik başlıkları ve eksen etiketleri, konu başlığı, rapor ve sunum. (Öğrenci İngilizce programda; bu kural öğrenciye bildirildi, hocayla teyit edilecek.) Bu `CLAUDE.md` dosyası çalışma talimatı olduğu için Türkçe kalır.
- Öğrenci Türkçe bir terim veya cümle verirse, projeye girecek karşılığı İngilizce yaz ve Türkçe kısa açıklama ekle.
- Zaman dilimi: `Europe/Istanbul`. Verideki `+03:00` ofseti korunur, tz-aware datetime kullan.
- Veri çekimi yeniden çalıştırılabilir olmalı: `python -m src.data.fetch_epias --start YYYY-MM-DD --end YYYY-MM-DD`. Ham veriyi aylık parçalar halinde kaydet, hata durumunda kaldığı yerden devam et.
- Notebook'lar keşif içindir. Rapora giren her sonuç `src/` veya script üzerinden yeniden üretilebilir olmalı.
- Testler: veri doğrulama (satır sayısı, eksik saat, negatif üretim), kantil sıralaması (çapraz geçiş yok), zaman sızıntısı kontrolü, karar fonksiyonu için basit birim testler.

## 9. Aşamalar ve "bitti" ölçütü

| Aşama | Hafta | Bitti ölçütü |
|---|---|---|
| 1. Veri | 1–2 | Rüzgâr, güneş, PTF 2020–bugün ham ve temiz CSV olarak kayıtlı; eksik saat raporu; kapsam kontrolü grafiği; hava kaynağı kararı |
| 2. Kıyas tabanı | 3–4 | Persistans ve SARIMA metrikleri tablosu. **Kontrol noktası 1 (hafta 4)** |
| 3. Olasılıksal modeller | 5–6 | Kantil regresyon ve LightGBM; pinball ve kapsama karşılaştırması (rüzgâr) |
| 4. Kalibrasyon | 7–8 | Conformal kalibrasyon; rüzgârda uçtan uca çalışan sürüm. **Kontrol noktası 2 (hafta 8)** |
| 5. Karar ve güneş | 9–10 | Karar simülasyonu; güneş vakası (gündüz saatleri) |
| 6. Sonuç ve rapor | 11–12 | Duyarlılık analizi; panel; rapor taslağı (**kontrol noktası 3, hafta 11**); kod deposu ve README |

Hocanın web sistemindeki haftalık görevlerle bu plan hizalanacak. Çakışma olursa hocanın yapısı esas alınır.

## 10. Yapılmayacaklar

- Gerçek ticaret, canlı teklif veya yatırım tavsiyesi iddiası.
- Kimlik bilgisini koda gömmek, loglamak veya paylaşmak.
- Doğrulanmamış bir varsayımı kesinmiş gibi raporlamak.
- Raporun yorum ve sonuç bölümlerini öğrencinin yerine yazmak.
