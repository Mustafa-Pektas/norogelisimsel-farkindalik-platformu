# D04 (Hayali Oyun — Mış Gibi Yapma) VLM Fizibilite ve Kanıt Sınırı Raporu

**Tarih:** 19 Aralık 2026 (Hafta 10 — Faz 4)  
**Kapsam:** Otonom video davranış analizi hattında (`video-analysis-1.0`) 9/10 kartın (`D01, D02, D03, D05, D06, D07, D08, D09, D10`) 2B yüz/iskelet/el/renk kurallarıyla çalışır hale getirilmesinin ardından, geriye kalan tek davranış kartı olan **D04 (Hayali Oyun / Mış Gibi Yapma)** için görsel-dil modeli (VLM) tabanlı 2. aşama mimarisinin teknik fizibilitesi, gizlilik/maliyet sınırları ve kanıt ilkeleri.

> **Klinik ve Kanıt Sınırı Notu:** Bu belge bir mühendislik fizibilite değerlendirmesidir. Önerilen mimari tıbbi veya klinik tanı koymaz; *"otizm vardır / yoktur"* sonucu üretmez. Düşük çözünürlük, kapatılma veya belirsiz nesne etkileşimlerinde zorunlu karar yerine **`uncertain` (Sonuç belirsiz)** veya **`not_assessable` (Değerlendirilemedi)** üretmesi esastır. Bu çalışma kapsamında hiçbir ücretli VLM/API çağrısı yapılmamıştır.

---

## 1. D04 Davranışının Tanımı ve Mevcut 9/10 Kartla Farkı

Proje ontolojisi (`KLINIK_KAYNAKLAR_VE_ONTOLOJI_HARITASI.md`, `ONT-09 → D04`, referanslar: ADOS-2 C1/C2, STAT Görev 1–2, M-CHAT-R/F M3, Leslie 1987) kapsamında **D04**, çocuğun bir nesneyi gerçek işlevinin ötesinde temsili/sembolik bir amaçla kullanmasıdır:

| Yaş Bandı | Tipik Sembolik Eylem Örneği | Atipik / Sembolik Olmayan Manipülasyon Örneği |
| :--- | :--- | :--- |
| **12–18 Ay** | Boş fincanı kendi ağzına götürerek içme taklidi yapma (işlevsel taklit) | Fincanı yalnızca yere vurma, fırlatma veya çiğneme |
| **18–24 Ay** | Boş fincan/kaşıkla oyuncak bebeğe su içirme veya yemek yedirme (tek basamaklı) | Nesneyi yalnızca sıraya dizme, döndürme veya amaçsız vurma |
| **24–36 Ay** | Bebeğe içirme + tabağı karıştırma + bebeği uyutma (çok basamaklı) | Sembolik bağ kurmadan nesneyi fırlatma veya stereotipik tekrar |

### Neden 2B İskelet / Yüz / Piksel Kuralları D04 İçin Yeterli Değildir?

Mevcut otonom analiz hattında çalışan 9 kartın tamamı (`D01, D02, D03, D05, D06, D07, D08, D09, D10`) **geometrik veya düşük seviye görsel/işitsel imzalarla** ayrıştırılabilmektedir (baş yaw/pitch açısı, el-çırpma mesafe salınımı, izole işaret parmağı geometrisi, yüz gülümseme blendshape'i, el-ele temas mesafesi, Lab ΔE kalıcı kâğıt/kap farkı).

Buna karşın **D04**, yerel test videolarımızda görsel olarak doğrulandığı üzere saf 2B iskelet geometrisiyle ayrılamaz:

1. **Elif (`9555093f-stitched.mp4`, `78–81 sn`):** Çocuk, masadaki ~`20×18 px` boyutundaki küçük pembe oyuncak fincanı kaldırıp masada yatan oyuncak bebeğin ağzına doğru eğmektedir. Çocuğun omuz-dirsek-bilek geometrisi, masadaki herhangi bir bloğa uzanıp dokunmasından veya oyuncağı itmesinden 2B koordinat uzayında neredeyse ayırt edilemez.
2. **Deniz (`ikinciOtomatikSenaryo(135sn).mp4`, `38–41 sn`):** Çocuk, bej halı üzerinde arka plandan neredeyse seçilemeyen ~`25×20 px` şeffaf plastik bardağı alıp halıdaki oyuncak bebeğin ağzına eğmektedir. Bardağın eğim açısı ve bebeğin yüzüne göre konumu anlaşılmadan, çocuğun öne eğilip halıdaki bir oyuncağı almasından (ör. araba sürme) ayrılması mümkün değildir.
3. **Semantik Bağlam Gereksinimi:** *"Fincanı bebeğin ağzına götürüp eğmek"* (sembolik besleme) ile *"fincanı bebeğin kafasına vurmak"* (atipik/işlevsiz vurma) arasındaki fark, yalnız üçlü semantik ilişkide yatmaktadır: **(nesne kimliği: fincan/kaşık) + (hedef kimliği: bebek ağzı / çocuk ağzı) + (eylem niyeti: nazik eğme / besleme vs. vurma / atma)**.

Bu nedenle D04 için kural tabanlı sahte bir sezgisel (ör. "çocuk aşağı eğildi → D04 gözlendi") **bilinçli olarak canlı hatta eklenmemiş**, yanlış pozitif (FP) riski nedeniyle VLM aşamasına ayrılmıştır.

---

## 2. Önerilen İki Aşamalı (Gated) VLM Mimarisi

Tüm 2–3 dakikalık videoyu ham olarak yüksek maliyetli bir VLM'e göndermek yerine, mevcut hızlı CPU hattıyla beslenen **seçici 2 aşamalı (gated)** mimari önerilir:

```text
[Aşama 1: Mevcut CPU Hattı — Ücretsiz / Yerel]
  ├── Kişi/çocuk takibi (person_tracker.py) + İskelet (pose_tracker.py)
  ├── Çalışan 9 kartın zaman pencerelerini çıkar (D01–D03, D05–D10)
  └── Aday Sembolik Oyun Pencereleri (D04 Trigger):
        • Çocuğun elleri kendi önündeki oyun yüzeyinde / yüzüne yakın aktif hareketli,
        • D03 (işaret), D05 (gösterme), D06 (alkış), D08 (teslim), D09 (kap), D10 (karalama)
          pencerelerinin DIŞINDA kalan,
        • En az 3–4 sn süren odaklanmış masa/yer manipülasyon segmentleri (videoda en fazla 2–3 aday pencere).

[Aşama 2: Seçici VLM Doğrulayıcı — Yalnız Aday Pencerelerde]
  ├── Her aday pencereden 1–2 FPS hızında 6–8 karelik kırpılmış çocuk+oyun alanı şeridi (crop)
  ├── Yapılandırılmış JSON şemalı istem (prompt) + zorunlu "uncertain / not_assessable" çıkış yolu
  └── Çıktı doğrulama (schema guard + non-diagnostic filter) → video-analysis-1.0 CardFinding("D04")
```

### Aşama 2 Yapılandırılmış Çıktı Sözleşmesi (Öneri)

VLM'in serbest metin halüsinasyonu üretmesini engellemek için kesin JSON şeması zorunlu kılınır:

```json
{
  "card": "D04",
  "visible_objects": ["toy_cup", "baby_doll"],
  "interaction_type": "pretend_feeding | self_drinking | functional_manipulation | banging_throwing | unclear",
  "target": "doll_mouth | child_mouth | table_floor | none | unclear",
  "confidence": 0.0,
  "status": "observed | not_observed | uncertain | not_assessable",
  "evidence_frames_s": [38.0, 39.5, 41.0],
  "reason_tr": "Kısa, tanı iddiası içermeyen görsel kanıt özeti."
}
```

### Zorunlu Çekinme (Abstention) Kuralları

- Nesne boyutu `480p` karede bulanık/kapatılmışsa veya `visible_objects` içinde sembolik oyun nesnesi (fincan, kaşık, biberon, telefon, bebek vb.) net seçilemiyorsa VLM **hiçbir zaman `observed` veya `not_observed` döndüremez**; sonuç `not_assessable` veya `uncertain` olur.
- Videoda oyuncak bebek/fincan gibi sembolik oyun materyali yoksa D04 kartı **"gözlenmedi (Kırmızı)"** olarak raporlanmaz; **`None` (uygulanabilir bağlam yok)** olarak atlanır. Aksi halde yalnızca araba ve kalem içeren bir kayıt (ör. Mert videosu) haksız yere Kırmızı'ya düşer.
- VLM güven skoru `< 0.70` ise sonuç otomatik olarak `uncertain` seviyesine indirgenir.

---

## 3. Aday VLM Seçeneklerinin Karşılaştırması

| Kriter | Seçenek A: Yerel Açık Ağırlıklı VLM (`Qwen2.5-VL-7B-Instruct`, 4-bit GGUF/AWQ) | Seçenek B: Yerel Hafif VLM (`Gemma-3-4B/12B-IT` veya `Qwen2.5-VL-3B`) | Seçenek C: Bulut VLM API (örn. Gemini 2.5 Flash — yalnızca açık kullanıcı onayı + anonimleştirme ile) |
| :--- | :--- | :--- | :--- |
| **KVKK / Çocuk Mahremiyeti** | **En Yüksek** — Video kareleri cihazdan/yerel sunucudan hiç çıkmaz. | **En Yüksek** — Tamamen çevrimdışı/yerel çalışır. | **Hassas** — Çocuk yüzü içeren karelerin dış API'ye gitmesi açık onam ve yüz bulanıklaştırma/KVKK uyumu gerektirir. |
| **Donanım Gereksinimi** | ~6–8 GB VRAM (RTX 3060/4060+ GPU) veya CPU'da yavaş (~15–30 sn/pencere) | ~3–5 GB VRAM (4B) veya CPU'da orta (~8–15 sn/pencere) | Yerel GPU gerektirmez; internet ve API kotası gerektirir. |
| **Küçük Nesne (`20px` fincan) Başarısı** | **Yüksek** (çocuk+oyun alanı crop edilirse fincan/bebek ayrımı güçlü) | **Orta** (480p'de şeffaf bardak gibi düşük kontrastlı nesnelerde zorlanabilir) | **Yüksek** (yüksek çözünürlüklü çoklu kare anlama güçlü) |
| **Değişken Maliyet** | **\$0** (açık ağırlık, Apache-2.0) | **\$0** (açık ağırlık) | Ücretli (çağrı başına token maliyeti; bütçe/onay gerektirir) |
| **Proje İçin Tavsiye** | **Birincil hedef (GPU sunucu/üniversite laboratuvarı için)** | **Düşük VRAM / dizüstü test ortamı için alternatif** | **Yalnız akademik kıyaslama (benchmark) kolu; varsayılan canlı akışta kapalı** |

---

## 4. Doğrulama Protokolü (Gelecek Faz — Veri ve Etiketleme Gereksinimleri)

D04 VLM modülü canlı `analyze_video.py` hattına alınmadan önce şu ölçütlerin tamamlanması gerekir:

1. **Dengeli Etiketli Küme:** En az **15–20 kısa klip** — 3 dengeli sınıf:
   - *Pozitif (Sembolik):* Bebeğe içirme/besleme, kendi ağzına boş fincan götürme, telefonla konuşma taklidi (Elif `78–81 sn`, Deniz `38–41 sn`, Deniz-2 ve yeni çekimler).
   - *Negatif (Sembolik Olmayan Manipülasyon):* Aynı oyuncak/fincanı yalnızca yere vurma, fırlatma, sıraya dizme veya başka oyuncakla (araba/blok) oynama.
   - *Belirsiz / Kapatılmış:* Çocuğun sırtı dönük, el/nesne masa kenarında gizli veya çözünürlük yetersiz.
2. **Çift Kademeli Değerlendirme:**
   - Çocuğun yüzü bulanıklaştırılmış (privacy-preserving) kırpılmış oyun alanı şeridi vs. tam kare karşılaştırması.
   - Yanlış Pozitif Oranı (`FPR`) ve Kırmızı Yanlış Alarm Oranı (`not_observed` FP) ayrı ayrı raporlanmalı; **belirsiz kliplerde çekinme oranı ≥ %80** olmalıdır.
3. **Klinik Sınır Koruması:** VLM çıktısı doğrudan WP5 Karar Motoru'na (`backend/awareness_decision.js`) bağlandığında, `D04` tek başına *"otizm göstergesi"* dili üretemez; yalnızca materyalin mevcut olduğu doğrulanmış pencerelerde standart 4 durumdan (`observed`, `not_observed`, `uncertain`, `not_assessable`) biri olarak sunulur.

---

## 5. Özet Karar (Hafta 10)

- **Canlı Otonom Hat (Bugün):** 9/10 davranış kartı (`D01, D02, D03, D05, D06, D07, D08, D09, D10`) 100% yerel, ücretsiz CPU modelleriyle (MediaPipe Face/Pose/Hand + Faster-Whisper + Lab/geometri kuralları) doğrulanmış biçimde çalışmaktadır.
- **D04 Konumu:** 2B iskelet/piksel kurallarıyla güvenilmez tahmin üretmek yerine bilinçli olarak **VLM Faz-2 kapsamına** ayrılmıştır. Bir sonraki aşamada yerel GPU ortamında **Seçenek A (`Qwen2.5-VL-7B`, 4-bit, kırpılmış çocuk+oyun alanı şeridi)** ile sıfır ücretli API maliyeti ve tam KVKK uyumu korunarak prototiplenmesi önerilir.
