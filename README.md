# Nörogelişimsel Farkındalık Platformu

12–36 aylık çocukların sosyal iletişim davranışlarını (`D01–D10`) konu alan **otonom video davranış analizi**, **tipik/atipik/belirsiz sentetik gözlem videosu üretimi**, **dallanmalı eğitim simülasyonu** ve **ontoloji rehberini** tek bir mobil ve sunucu mimarisinde birleştiren üniversite tasarım projesi.

**Bursa Uludağ Üniversitesi · Bilgisayar Mühendisliği · Tasarım Projesi**

> **Bilimsel ve Etik Sınır:** Bu platform bir araştırma ve erken farkındalık mühendislik prototipidir. **Klinik tanı koyan veya doğrulanmış otizm risk puanı veren bir tıbbi cihaz değildir.** Analiz çıktıları Yeşil / Sarı / Kırmızı / Değerlendirilemedi farkındalık göstergeleri sunar; şüpheli durumlarda çocuk ve ergen ruh sağlığı uzmanına yönlendirir. Üretilen sentetik videolar planlanmış gözlem senaryolarıdır; gerçek klinik hasta kaydı yerine geçmez.

---

## Hızlı Bağlantılar (Teslim, Kurulum ve Araştırma Belgeleri)

| Belge / Konum | Açıklama |
|---|---|
| **[Genel Devreye Alma ve Sunucuya Taşıma Kılavuzu (Markdown)](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)** | Hiç bilmeyen biri için sıfırdan sunucu seçimi, resmi linkler, Ubuntu 24.04 kurulumu, otomatik HTTPS/Caddy, fiziksel Android APK derleme, demo akışı ve sorun giderme |
| **[Genel Devreye Alma Kılavuzu (Word .docx)](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.docx)** | Aynı kapsamlı kılavuzun teslim ve yazdırma için hazır Microsoft Word sürümü |
| **[CORDIS Benzer Proje Araştırması (Word .docx)](CORDIS%20Ara%C5%9Ft%C4%B1rmas%C4%B1/)** | Avrupa Komisyonu CORDIS veri tabanında 58 AB projesinin incelenmesi, en yakın 12 projenin karşılaştırması ve özgünlük raporu |
| **[Tek Akış Ubuntu Kurulum Şablonları](deployment/unified-server/)** | `install_ubuntu.sh`, `norogelisim-api.service` (`systemd`) ve üretim `Caddyfile` |
| **[Davranış Kartları v0.2 (Kanonik Kaynak)](backend/resources/Davranis_Kartlari_v02.md)** | D01–D10 davranış tanımları, yaş kapsamı ve gözlem protokolü |
| **[Kullanım Rehberi (Mobil)](mobile_skeleton/docs/KULLANIM_REHBERI.md)** | Uygulama ekranları, kullanım akışları ve mevcut sınırlar |
| **[Backend Ortam Şablonu](backend/.env.example)** | Tüm sunucu, analiz ve video üretim ortam değişkenlerinin açıklamalı listesi |
| **[Haftalık Raporlar (1–10. Hafta)](Haftal%C4%B1k%20Raporlar/)** | Proje sürecinin haftalık ilerleme kayıtları |
| **[Deney Raporları](Deney%20Raporlar%C4%B1/)** | Model karşılaştırma ve stres testi deney sonuçları |
| **[Literatür Taraması](literatur/README.md)** | Akademik kaynaklar, tıklanabilir bağlantılar ve projeyle ilişkileri |
| **[RAG Kaynak ve Klinik Dayanaklar](RAG_KAYNAK_VE_KLINIK_DAYANAKLAR.md)** | Davranış kartlarının referans temelleri |

---

## Platformun Ana Özellikleri (27 Aralık 2026)

| Modül | Mevcut Yetenekler |
|---|---|
| **1. Otonom Video Davranış Analizi (`D01–D10`)** | Elle yüz veya zaman işaretlemeden 2–10 dk (en fazla 350 MiB) sabit kameralı MP4 videolarını uçtan uca analiz eder: ön doğrulama (süre, sabit kamera, parlaklık, yüz/selfie reddi), MediaPipe yüz/iskelet/el takibi + hayalet iz koruması, Faster-Whisper Türkçe/çok dilli konuşma dökümü + akustik başlangıç düzeltmesi, PaGE 3B bakış hedefi doğrulaması, seçici 6DRepNet360 yan-profil kurtarma, Grounding DINO nesne doğrulama, yerel Ollama VLM (`qwen2.5vl:3b` / `qwen3-vl:4b` ile D04 Hayali Oyun ve VLM denetimi), **işaretli analiz videosu (annotated MP4)** ve **WP5 farkındalık kararı** (Yeşil/Sarı/Kırmızı/Belirsiz + tanı iddiasız Türkçe özet). |
| **2. Sentetik Video Üretim Stüdyosu (`D01–D10`)** | Seçilen davranış kartları için kart bazında **Tipik (`Gözlendi`)**, **Atipik (`Gözlenmedi`)**, **Belirsiz** ve **Karma** profillerle (klinik tanı etiketi olmadan, analiz motoruyla uyumlu somut davranış tarifleriyle) Gemini sahne planı, FLUX.2 Pro onaylı açılış fotoğrafı ve HappyWan 45–180 sn kesintisiz zincir video üretimi (480p/720p) + FFmpeg birleştirme + SQLite arşiv yönetimi. |
| **3. Senaryo, Graf ve Dallanmalı Simülasyon** | Davranış kartlarından 8 sn kısa klip veya 45 sn HappyWan segment profilli senaryo üretimi, adım adım Evet/Hayır dallı senaryo grafı, klip/prompt planı ve hazır D01/D02 dallanmalı video oynatma. |
| **4. Mobil Uygulama (`mobile_skeleton/`)** | Flutter tabanlı Android istemci (**Safir Klinik Hassasiyet** tasarım sistemi): Ana Panel, Video Analizi (zaman damgasına tıklayarak videoda zıplama + Orijinal / İşaretli Analiz geçişi + şifreli `FlutterSecureStorage` sunucu/erişim anahtarı ayarları), Simülasyon ve Eğitim, Ontoloji ve konum izinsiz **81 İl Sağlık Kurumları Rehberi** (15 ilde 19 sabit hastane/ÇERS + 66 il genel yönlendirme). |
| **5. Güvenlik ve Uzak Dağıtım** | `BACKEND_MODE=deployment` modunda sıkı uç nokta filtresi, fail-closed `systemd` (`.env` yoksa açılmaz), `TEAM_ACCESS_KEY` (`Bearer`), HMAC imzalı süreli işaretli video URL'leri, gizli anahtar sızdırmayan Python alt-süreç ortamı (`buildSafeChildEnv`), `npm run server:check` sağlık denetçisi ve Caddy 2 otomatik HTTPS (`380MB` yükleme / `420s` zaman aşımı). |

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
git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git /tmp/norogelisim-setup
sudo bash /tmp/norogelisim-setup/deployment/unified-server/install_ubuntu.sh --gpu

# 2) Gizli anahtarları /opt/norogelisim/app/backend/.env içine girin, manifest + sağlık denetimi yapın
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run video:prepare && npm run server:check"

# 3) Fiziksel Android telefon için Release APK derleme (Windows/macOS/Linux PC'de, Flutter 3.47.5)
#    Not: Kalıcı erişim anahtarını APK'ya gömmek yerine kurulum sonrası uygulama içindeki
#    "Sunucu Bağlantı Ayarları" ekranından bir kez girin.
cd mobile_skeleton
flutter build apk --release \
  --dart-define=SCENARIO_SERVER_URL=https://api.alanadiniz.com
```

---

## Doğrulama ve Sürekli Entegrasyon (CI)

GitHub Actions CI (`Project checks`), `main` ve `entegrasyon` dallarındaki her push ve PR işleminde üç ayrı işi otomatik çalıştırır (**977 otomatik CI testi**; genişletilmiş yerel Python test keşfiyle toplam **1.131 test**):

| İş (CI Job) | Kapsam | Son Doğrulama |
|---|---|---|
| **`backend`** | Node.js birim ve entegrasyon testleri (`node --test test/*.test.js`) | **294 / 294 geçti** |
| **`analysis-evaluation`** | D01 değerlendirme (`research/d01`, 54) + kafa pozu (`headpose_benchmark`, 11) + Python otonom analiz (`test_autonomous_analysis`, 75) | **140 / 140 geçti** |
| **`mobile`** | Flutter statik analiz (`flutter analyze --no-pub`) + widget/birim testleri | **Temiz · 543 / 543 geçti** |

---

## Literatür Taraması

Tam kaynakça ve açıklamalar: **[literatur/README.md](literatur/README.md)** · AB projeleri karşılaştırması: **[CORDIS Araştırması](CORDIS%20Ara%C5%9Ft%C4%B1rmas%C4%B1/)**.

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

## Güvenlik ve Gizlilik Kuralları

- Gerçek `.env` dosyaları, `GEMINI_API_KEY`, `FAL_KEY`, `TEAM_ACCESS_KEY`, `VIDEO_ACCESS_TOKENS`, kişisel çocuk video kayıtları ve yerel medya klasörleri (`backend/data/`) **asla** kaynak kod deposuna eklenmez.
- Sunucuya sıfırdan kurulum ve APK derleme için **[Genel Devreye Alma ve Sunucuya Taşıma Kılavuzu](docs/GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)** belgesini izleyin.
