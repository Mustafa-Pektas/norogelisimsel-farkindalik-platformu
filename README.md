# Nörogelişimsel Farkındalık Platformu

12–36 aylık çocukların sosyal iletişim davranışlarını (`D01–D10`) konu alan **otonom video davranış analizi**, **tipik/atipik/belirsiz sentetik gözlem videosu üretimi**, **dallanmalı eğitim simülasyonu** ve **ontoloji rehberini** tek bir mobil ve sunucu mimarisinde birleştiren üniversite tasarım projesi.

**Bursa Uludağ Üniversitesi · Bilgisayar Mühendisliği · Tasarım Projesi**

> **Bilimsel ve Etik Sınır:** Bu platform bir araştırma ve erken farkındalık mühendislik prototipidir. **Klinik tanı koyan veya doğrulanmış otizm risk puanı veren bir tıbbi cihaz değildir.** Analiz çıktıları Yeşil / Sarı / Kırmızı / Değerlendirilemedi farkındalık göstergeleri sunar; şüpheli durumlarda çocuk ve ergen ruh sağlığı uzmanına yönlendirir.

---

## Hızlı Bağlantılar (Teslim ve Kurulum Belgeleri)

| Belge / Konum | Açıklama |
|---|---|
| **[Genel Devreye Alma ve Sunucuya Taşıma Kılavuzu (Markdown)](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)** | Hiç bilmeyen biri için sıfırdan sunucu seçimi, resmi linkler, Ubuntu 24.04 kurulumu, HTTPS/Caddy, fiziksel Android APK derleme, demo akışı ve sorun giderme |
| **[Genel Devreye Alma Kılavuzu (Word .docx)](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.docx)** | Aynı kapsamlı kılavuzun teslim ve yazdırma için hazır Microsoft Word sürümü |
| **[Tek Akış Ubuntu Kurulum Şablonları](deployment/unified-server/)** | `install_ubuntu.sh`, `norogelisim-api.service` (`systemd`) ve üretim `Caddyfile` |
| **[Davranış Kartları v0.2 (Kanonik Kaynak)](backend/resources/Davranis_Kartlari_v02.md)** | D01–D10 davranış tanımları, yaş kapsamı ve gözlem protokolü |
| **[Kullanım Rehberi (Mobil)](mobile_skeleton/docs/KULLANIM_REHBERI.md)** | Uygulama ekranları ve kullanıcı akışları |
| **[Backend Ortam Şablonu](backend/.env.example)** | Tüm sunucu, analiz ve video üretim ortam değişkenlerinin açıklamalı listesi |
| **[Literatür Taraması (`main` dalı)](https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu/blob/main/literatur/README.md)** | Akademik kaynaklar, bağlantılar ve projeyle ilişkileri |

---

## Platformun Ana Özellikleri (Güncel Durum — 26 Aralık 2026)

| Modül | Mevcut Yetenekler |
|---|---|
| **1. Otonom Video Davranış Analizi (`D01–D10`)** | Elle yüz veya zaman işaretlemeden 2–10 dk sabit kameralı MP4 videolarını uçtan uca analiz eder: ön doğrulama (süre, sabit kamera, yüz/selfie reddi), MediaPipe yüz/iskelet/el takibi + hayalet iz koruması, Faster-Whisper Türkçe/çok dilli konuşma dökümü + akustik başlangıç düzeltmesi, PaGE gerçek bakış hedefi, seçici 6DRepNet360 yan-profil kurtarma, Grounding DINO nesne doğrulama, yerel Ollama VLM (`qwen2.5vl:3b` / `qwen3-vl:4b` ile D04 Hayali Oyun ve VLM denetimi), **işaretli analiz videosu (annotated MP4)** ve **WP5 farkındalık kararı** (Yeşil/Sarı/Kırmızı/Belirsiz + tanı iddiasız Türkçe özet). |
| **2. Sentetik Video Üretim Stüdyosu (`D01–D10`)** | Seçilen davranış kartları için kart bazında **Tipik (`Gözlendi`)**, **Atipik (`Gözlenmedi`)**, **Belirsiz** ve **Karma** profillerle (klinik tanı etiketi olmadan, analiz motoruyla uyumlu somut davranış tarifleriyle) Gemini sahne planı, FLUX.2 Pro açılış fotoğrafı (onay/yeniden üretim) ve HappyWan 45–180 sn kesintisiz zincir video üretimi + FFmpeg birleştirme + arşiv yönetimi. |
| **3. Senaryo, Graf ve Dallanmalı Simülasyon** | Davranış kartlarından senaryo üretimi, A/B/C RAG karşılaştırması, deterministik olay grafı, klip/prompt planı ve hazır D01 dallanmalı video oynatma. |
| **4. Mobil Uygulama (`mobile_skeleton/`)** | Flutter tabanlı Android/Web istemci: Ana Panel, Video Analizi (zaman damgasına tıklayarak videoda zıplama + Orijinal / İşaretli Analiz geçişi + Sunucu Bağlantı & Erişim Anahtarı ayarları), Senaryo Stüdyosu, Otomatik Video Üretimi, Ontoloji ve Kurumlar ekranları. |
| **5. Güvenlik ve Uzak Dağıtım** | `BACKEND_MODE=deployment` modunda sıkı uç nokta filtresi, `TEAM_ACCESS_KEY` (`Bearer`), HMAC imzalı süreli işaretli video URL'leri, gizli anahtar sızdırmayan Python alt-süreç ortamı (`buildSafeChildEnv`), `npm run server:check` sağlık denetçisi ve Caddy 2 otomatik HTTPS. |

---

## Mimari Özeti

```
[Fiziksel Android APK (Flutter)]
        │  HTTPS + Authorization: Bearer
        ▼
[Caddy 2 Ters Proxy (443 · Otomatik SSL)]
        │  HTTP 127.0.0.1:18088
        ▼
[Node.js Birleşik API (backend/server.js)]
   ├──► [Python Otonom Analiz (research/analysis/analyze_video.py · CUDA/CPU)]
   │       └──► [Yerel Ollama VLM (qwen2.5vl:3b / qwen3-vl:4b)]
   ├──► [Google Gemini API] (Senaryo & video planlama, WP5 Türkçe özet)
   ├──► [Fal.ai API] (FLUX.2 Pro başlangıç görseli + HappyWan video)
   └──► [SQLite + Medya Deposu] (Onaylı video arşivi ve iş kayıtları)
```

---

## Hızlı Başlangıç (Özet)

Ayrıntılı, sıfırdan adım adım kurulum için **[Genel Devreye Alma ve Sunucuya Taşıma Kılavuzu](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)** belgesini izleyin.

```bash
# 1) Ubuntu 24.04 VM sunucuda tek komutluk kurulum tabanı (--gpu veya --cpu)
git clone --branch entegrasyon https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git /tmp/norogelisim-setup
sudo bash /tmp/norogelisim-setup/deployment/unified-server/install_ubuntu.sh --gpu

# 2) Gizli anahtarları /opt/norogelisim/app/backend/.env içine girin, manifest + sağlık denetimi yapın
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run video:prepare && npm run server:check"

# 3) Fiziksel Android telefon için Release APK derleme (Windows/macOS/Linux PC'de, Flutter 3.47.5)
cd mobile_skeleton
flutter build apk --release \
  --dart-define=SCENARIO_SERVER_URL=https://api.alanadiniz.com \
  --dart-define=TEAM_ACCESS_KEY=<en-az-24-karakter-ekip-anahtari> \
  --dart-define=VIDEO_ACCESS_TOKEN=<en-az-24-karakter-ekip-anahtari>
```

---

## Doğrulama ve Test Durumu

GitHub Actions CI (`Project checks`), her push işleminde üç ayrı işi otomatik çalıştırır:
- **`backend`**: Node.js birim ve entegrasyon test paketi (`node --test test/*.test.js` — **289+ test**)
- **`analysis-evaluation`**: D01 etiket uyumu, hareket adayı, seslenme ve zaman ilişkileri değerlendirme testleri (`research/d01`)
- **`mobile`**: Flutter statik analiz (`flutter analyze --no-pub`) + widget/birim testleri (**510+ test**)

Ayrıca tam Python otonom analiz test paketi (`research/analysis/test_autonomous_analysis.py` — **69 test**) yerel/sunucu Python ortamında `python -m unittest research.analysis.test_autonomous_analysis` ile doğrulanır.

---

## Güvenlik ve Gizlilik Kuralları

- Gerçek `.env` dosyaları, `GEMINI_API_KEY`, `FAL_KEY`, `TEAM_ACCESS_KEY`, `VIDEO_ACCESS_TOKENS`, kişisel çocuk video kayıtları ve yerel medya klasörleri **asla** kaynak kod deposuna eklenmez.
- Güncel ortak geliştirme dalı **`entegrasyon`** dalıdır; haftalık ilerleme raporları ve literatür dokümanları **`main`** dalında tutulur.
