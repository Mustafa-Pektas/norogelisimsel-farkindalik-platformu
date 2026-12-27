# Nörogelişimsel Farkındalık Platformu

12–36 aylık çocukların sosyal iletişim davranışlarını (`D01–D10`) konu alan **otonom video davranış analizi**, **tipik/atipik/belirsiz sentetik gözlem videosu üretimi**, **dallanmalı eğitim simülasyonu** ve **ontoloji rehberini** tek bir mobil ve sunucu mimarisinde birleştiren üniversite tasarım projesi.

**Bursa Uludağ Üniversitesi · Bilgisayar Mühendisliği · Tasarım Projesi**

> **Bilimsel ve Etik Sınır:** Bu platform bir araştırma ve erken farkındalık mühendislik prototipidir. **Klinik tanı koyan veya doğrulanmış otizm risk puanı veren bir tıbbi cihaz değildir.** Video analiz çıktıları Yeşil / Sarı / Kırmızı / Değerlendirilemedi farkındalık göstergeleri sunar; şüpheli durumlarda çocuk ve ergen ruh sağlığı uzmanına yönlendirir. Üretilen sentetik videolar planlanmış gözlem senaryolarıdır; gerçek klinik hasta kaydı yerine geçmez.

---

## Güncel Kod, Kurulum Kılavuzu ve Belgeler

Bu `README.md`, **27 Aralık 2026** itibarıyla platformun tamamlanmış teslim-öncesi durumunu özetler. Uygulama, backend ve analiz kaynak kodunun tamamı **`entegrasyon`** dalında; haftalık ilerleme raporları, deney raporları ve literatür kaynakçası bu **`main`** dalında tutulur.

| Konum | Amaç |
|---|---|
| **[Genel Devreye Alma ve Sunucuya Taşıma Kılavuzu (Markdown)](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)** | Hiç bilmeyen biri için sıfırdan sunucu seçimi, resmi linkler, Ubuntu 24.04 kurulumu, otomatik HTTPS/Caddy, fiziksel Android APK derleme, demo akışı ve sorun giderme |
| **[Genel Devreye Alma Kılavuzu (Word .docx)](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.docx)** | Aynı kapsamlı kılavuzun teslim ve yazdırma için hazır Microsoft Word sürümü |
| **[entegrasyon dalı (Güncel Kaynak Kod)](https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu/tree/entegrasyon)** | Mobil uygulama (`mobile_skeleton`), birleşik Node API (`backend`), otonom analiz (`research/analysis`) ve sunucu şablonları (`deployment/unified-server`) |
| **[Davranış Kartları v0.2 (Kanonik Kaynak)](https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu/blob/entegrasyon/backend/resources/Davranis_Kartlari_v02.md)** | D01–D10 davranış tanımları, yaş kapsamı ve gözlem protokolleri |
| **[Kullanım Rehberi (Mobil)](https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu/blob/entegrasyon/mobile_skeleton/docs/KULLANIM_REHBERI.md)** | Mobil ekranların amacı, kullanım akışları ve mevcut sınırlar |
| **[Haftalık Raporlar (1–10. Hafta)](Haftal%C4%B1k%20Raporlar/)** | Proje sürecinin haftalık ilerleme kayıtları |
| **[Deney Raporları](Deney%20Raporlar%C4%B1/)** | Model karşılaştırma ve stres testi deney sonuçları |
| **[CORDIS Benzer Proje Araştırması](CORDIS%20Ara%C5%9Ft%C4%B1rmas%C4%B1/)** | Avrupa Komisyonu CORDIS veri tabanında 58 AB projesinin incelenmesi, en yakın 12 projenin karşılaştırması ve özgünlük raporu (Word `.docx`) |
| **[Literatür Taraması](literatur/README.md)** | Akademik kaynaklar, tıklanabilir bağlantılar ve projeyle ilişkileri |
| **[RAG Kaynak ve Klinik Dayanaklar](RAG_KAYNAK_VE_KLINIK_DAYANAKLAR.md)** | Davranış kartlarının referans temelleri |

---

## Amaç ve Kapsam

Platform, iki ana ihtiyacı tek bir uygulamada birleştirir:

1. **Otonom Video Davranış Analizi (`D01–D10`):** Ebeveyn veya gözlemcinin sabit kamerayla çektiği 2–10 dakikalık oyun videosunu **elle yüz/zaman işaretlemesi gerektirmeden** analiz etme; çocuk/yetişkin takibi, Türkçe/çok dilli konuşma dökümü, gerçek bakış hedefi, nesne/jest doğrulaması, **işaretli analiz videosu (annotated MP4)** ve **WP5 farkındalık göstergesi** (Yeşil/Sarı/Kırmızı/Belirsiz) üretme.
2. **Sentetik Gözlem Videosu Üretimi ve Eğitim Simülasyonu (`D01–D10`):** Davranış kartlarından hem **Tipik (`Gözlendi`)** hem **Atipik (`Gözlenmedi`)**, **Belirsiz** ve **Karma** profillerle sahne planı, başlangıç fotoğrafı ve 45–180 sn kesintisiz sentetik eğitim videoları üretme; ayrıca dallanmalı video oynatma ve ontoloji rehberi sunma.

---

## Tamamlanan Özellikler (27 Aralık 2026)

| Alan | Güncel Durum |
|---|---|
| **Otonom Video Analizi (`D01–D10`)** | 10 kartın tamamı (`D01–D10`), ön doğrulama (süre, sabit kamera, yüz/selfie reddi), MediaPipe yüz/iskelet/el takibi + hayalet iz koruması, Faster-Whisper Türkçe/çok dilli ASR + akustik başlangıç düzeltmesi, PaGE gerçek bakış hedefi, seçici 6DRepNet360 yan-profil kurtarma, Grounding DINO nesne doğrulama, yerel Ollama VLM (`qwen2.5vl:3b` / `qwen3-vl:4b` ile D04 Hayali Oyun ve VLM denetimi), işaretli analiz videosu (MP4) ve WP5 karar motoru. |
| **Sentetik Video Üretimi (`D01–D10`)** | Kart bazında Tipik / Atipik / Belirsiz / Karma profil seçimi (klinik etiket kullanmadan somut davranış tarifleriyle), Gemini sahne planlama (otomatik model failover), Fal.ai FLUX.2 Pro açılış fotoğrafı (onay/yeniden üretim), HappyWan 45–180 sn zincir üretim + FFmpeg birleştirme ve kalıcı SQLite video arşivi. |
| **Senaryo, Graf ve Simülasyon** | Tek formdan senaryo üretimi, A/B/C RAG karşılaştırması, deterministik olay grafı, klip/prompt planı ve hazır D01 dallanmalı oynatma. |
| **Mobil Uygulama (Flutter / Android)** | Ana Panel, Video Analizi (zaman damgasına tıklayarak videoda zıplama + Orijinal / İşaretli Analiz geçişi + Sunucu Adresi ve Erişim Anahtarı ayarları), Senaryo Stüdyosu, Otomatik Video Üretimi, Ontoloji ve Kurumlar ekranları. Release APK (`app-release.apk`) fiziksel Android telefon için derlenmeye hazırdır. |
| **Sunucu Taşıma & Güvenlik** | Birleşik Node API (`backend/server.js`), `BACKEND_MODE=deployment`, `TEAM_ACCESS_KEY` (`Bearer`), HMAC imzalı süreli video URL'leri, gizli anahtar sızdırmayan alt-süreç ortamı, `research/analysis/requirements.txt`, tam otomatik model indirici (`setup_local_models.py`), `npm run server:check` sağlık denetçisi ve hazır Ubuntu 24.04 `install_ubuntu.sh` + `systemd` + `Caddyfile` (otomatik HTTPS). |

---

## Mimari

```
[Fiziksel Android Telefon (Flutter Release APK)]
        │  HTTPS + Authorization: Bearer
        ▼
[Caddy 2 Ters Proxy (443 · Otomatik SSL)]
        │  HTTP 127.0.0.1:18088
        ▼
[Node.js Birleşik API (backend/server.js)]
   ├──► [Python Otonom Analiz (research/analysis/analyze_video.py · CUDA/CPU)]
   │       └──► [Yerel Ollama VLM (qwen2.5vl:3b / qwen3-vl:4b)]
   ├──► [Google Gemini API] (Senaryo & video planlama, WP5 Türkçe özet)
   ├──► [Fal.ai API] (FLUX.2 Pro açılış görseli + HappyWan video)
   └──► [SQLite + Medya Deposu] (Onaylı video arşivi ve iş kayıtları)
```

---

## Doğrulama ve Sürekli Entegrasyon (CI)

`entegrasyon` dalındaki **GitHub Actions (`Project checks`)** her push işleminde 3 ayrı işi otomatik doğrular:

| İş (CI Job) | Kapsam | Son Doğrulama |
|---|---|---|
| **`backend`** | Node.js birim ve entegrasyon testleri (`backend/test/*.test.js`) | **294 / 294 geçti** |
| **`analysis-evaluation`** | `research/d01` (54), `headpose_benchmark` (11) ve Python otonom analiz (`test_autonomous_analysis.py`, 75) | **140 / 140 geçti** |
| **`mobile`** | `flutter analyze --no-pub` + Flutter widget/birim testleri | **Temiz · 537 / 537 geçti** |

Üç CI işinde toplam **971 / 971** otomatik test her push işleminde doğrulanır.

---

## Literatür Taraması

Tam kaynakça ve açıklamalar: **[literatur/README.md](literatur/README.md)**.

| Konu | Başlıca Kaynaklar |
|---|---|
| İsme tepki ve bilgisayarlı görü | [Campbell ve ark., 2019](https://pubmed.ncbi.nlm.nih.gov/29595333/) · [Miller ve ark., 2017](https://pubmed.ncbi.nlm.nih.gov/28162768/) · [Nadig ve ark., 2007](https://pubmed.ncbi.nlm.nih.gov/17404135/) |
| Bakışın hedefi | [Deng ve ark., AAAI 2026](https://ojs.aaai.org/index.php/AAAI/article/view/41177) |
| Ev videosundan analiz | [Kim ve ark., 2025](https://www.nature.com/articles/s41746-025-01993-5) |
| Ortak dikkat ve iletişim | [Mundy ve ark., 2007](https://pubmed.ncbi.nlm.nih.gov/17517014/) · [CSBS DP yayınevi belgesi](https://brookespublishing.com/wp-content/uploads/2012/06/csbs-dp-itc.pdf) |
| Gelişimsel çerçeve ve tarama sınırları | [CDC](https://www.cdc.gov/act-early/milestones/index.html) · [M-CHAT-R/F resmî sitesi](https://www.mchatscreen.com/) · [Robins ve ark., 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC3876182/) |
| Sentetik insan hareketi videosu | [Knapp ve Bohacek, 2025](https://arxiv.org/abs/2506.09411) |
| LLM ile dallanmalı anlatı | [GENEVA, 2024 sürümü](https://arxiv.org/abs/2311.09213) |

---

## Güvenlik ve Ekip Çalışması

- Gerçek `.env` dosyaları, `GEMINI_API_KEY`, `FAL_KEY`, `TEAM_ACCESS_KEY`, `VIDEO_ACCESS_TOKENS`, kişisel çocuk video kayıtları ve build/cache çıktıları kaynak kod deposuna **asla** eklenmez.
- Güncel ortak geliştirme dalı **`entegrasyon`** dalıdır; sunucuya kurulum ve APK derleme için **[Genel Devreye Alma ve Sunucuya Taşıma Kılavuzu](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)** belgesini izleyin.
