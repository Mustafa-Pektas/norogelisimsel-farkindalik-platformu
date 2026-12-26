# Sunucu Öncesi Hazırlık ve Fiziksel Android Dağıtım Kılavuzu

> **Kapsamlı Adım Adım Kılavuz:** Sıfırdan sunucu seçimi, resmi linkler, Ubuntu 24.04 kurulumu, otomatik HTTPS/Caddy, fiziksel Android APK derleme, demo akışı ve sorun giderme için ana rehber: **[GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md](GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.md)** ([Word .docx](GENEL_DEVREYE_ALMA_VE_SUNUCU_KILAVUZU.docx)).

Son doğrulama: **26 Aralık 2026** · Dal: `entegrasyon`

Bu belge, projeyi uzak bir sunucuya kurup **fiziksel Android telefondan** tek uçtan uca demo yapmadan önce doğrulanmış sistem durumunu, sunucu gereksinimlerini ve tek komutluk APK derleme adımlarını özetler.

---

## 1. Doğrulanmış Sistem Durumu (Sunucu Öncesi)

| Katman | Test / Doğrulama | Durum |
|---|---|---|
| **Backend (`backend/`)** | `node --test --test-concurrency=4 test/*.test.js` | **291 / 291 geçti** |
| **Otonom Video Analizi (`research/analysis/`)** | `python -m unittest research.analysis.test_autonomous_analysis` | **71 / 71 geçti** |
| **Mobil Uygulama (`mobile_skeleton/`)** | `flutter analyze --no-pub` + `flutter test` | **Temiz · 516 / 516 geçti** |
| **Sentetik Video Üretimi (`D01–D10`)** | Tipik, Atipik, Belirsiz ve Karma canlı HappyWan 2×45 sn üretimleri | **Doğrulandı** (Kerem 90 sn Karma + Asya 90 sn Saf Atipik onaylı) |
| **Uzak Sunucu + Android Kimlik Doğrulama** | `TEAM_ACCESS_KEY` (`Bearer`), `VIDEO_ACCESS_TOKENS`, HTTPS + HMAC işaretli video | **Hazır** (`ServerApiService` + `VideoAnalysisScreen` + `GuidedVideoScreen`) |

---

## 2. Uzak Sunucu Seçimi İçin Minimum / Önerilen Gereksinimler

Tek bir Express sunucusu (`node backend/server.js`, `0.0.0.0:$PORT`) tüm uç noktaları birlikte sunar:
- `/health`
- `/api/analysis/jobs` (+ `/result`, `/annotated-video`)
- `/api/video-production/*` (+ `/guided/*`, `/playback/*`)
- `/api/generate-scenario-input`, `/api/generate-clip-plan`, `/api/compare-scenario`

### Donanım
- **GPU (Otonom Analiz + Yerel VLM için):** En az **1× NVIDIA GPU (8–16 GB VRAM, CUDA 12.x)** — ör. T4, L4, RTX 4000 Ada, RTX 3090/4090.
  - 90 sn video tam analiz süresi (RTX 4050 6 GB referans): ~2,5–3 dk (VLM açıkken).
  - Sunucuda GPU yoksa CPU ile de çalışır (`ANALYSIS_ASR_DEVICE=cpu`, `ANALYSIS_GAZE_DEVICE=cpu`, `ANALYSIS_OBJECT_DEVICE=cpu`, `ANALYSIS_VLM_BACKEND=off`), ancak süre belirgin uzar ve `D04` VLM devre dışı kalır.
- **RAM / Disk:** En az **16 GB RAM**, **40+ GB boş disk** (Python modelleri + Ollama VLM + video arşivi).
- **Ağ ve TLS (Zorunlu):** `GuidedVideoScreen` güvenlik kuralı gereği yerel dışı tüm sunucular için **HTTPS** zorunlu tutar. Sunucu önünde **Caddy** (`deployment/unified-server/Caddyfile`) veya **Nginx + Let's Encrypt** ters vekili (`client_max_body_size 360M; proxy_read_timeout 300s;`) bulunmalıdır.

---

## 3. Sunucu Kurulum Adımları (Özet)

1. **Sistem paketleri:** Node.js 22/24, Python 3.11+, `ffmpeg` + `ffprobe`, (GPU varsa) NVIDIA sürücü + CUDA.
2. **Backend bağımlılıkları:**
   ```bash
   cd backend && npm ci --omit=dev
   ```
3. **Python analiz ortamı ve yerel modeller:**
   ```bash
   python3 -m venv .venv_analysis
   source .venv_analysis/bin/activate
   pip install -r research/analysis/requirements.txt   # veya mevcut venv paketleri
   python research/analysis/setup_local_models.py --download all --models-dir /opt/norogelisim/models --print-env
   ```
4. **Yerel VLM (D04 Hayali Oyun ve VLM doğrulaması için — önerilir):**
   ```bash
   ollama serve &
   ollama pull qwen2.5vl:3b
   ollama pull qwen3-vl:4b
   ```
5. **Ortam değişkenleri (`backend/.env` — gizli değerler repoya asla yazılmaz):**
   ```env
   BACKEND_MODE=deployment
   PORT=18088
   TEAM_ACCESS_KEY=<uzun-rastgele-ekip-anahtari>
   AUTONOMOUS_ANALYSIS_ENABLED=true
   ANALYSIS_PYTHON=/mutlak/yol/.venv_analysis/bin/python
   ANALYSIS_FACE_MODEL=/mutlak/yol/face_landmarker.task
   ANALYSIS_WHISPER_MODEL=/mutlak/yol/d01_faster_whisper_small
   ANALYSIS_POSE_MODEL=/mutlak/yol/pose_landmarker_lite.task
   ANALYSIS_HAND_MODEL=/mutlak/yol/hand_landmarker.task

   GEMINI_API_KEY=<gemini-anahtari>
   VIDEO_PRODUCTION_ENABLED=true
   VIDEO_PROVIDER=fal
   VIDEO_GUIDED_GEMINI_ENABLED=true
   VIDEO_GUIDED_LIVE=true
   VIDEO_EXTERNAL_NETWORK=true
   VIDEO_PROMPT_PROVIDER=gemini
   VIDEO_PROMPT_MODEL=gemini-3-flash-preview
   VIDEO_PROMPT_FALLBACK_MODELS=gemini-2.5-flash
   VIDEO_IMAGE_PROVIDER=fal
   VIDEO_IMAGE_MODEL=fal-ai/flux-2-pro
   VIDEO_MODEL=happywan
   VIDEO_HAPPYWAN_RESOLUTION=480p
   VIDEO_SOURCE_TRANSPORT=inline
   VIDEO_FAL_ACCOUNT_ID=<hesap-etiketi>
   VIDEO_FAL_MANIFEST=/opt/norogelisim/storage/video-fal-manifest.json
   VIDEO_PRODUCTION_DIR=/opt/norogelisim/storage/video-production
   VIDEO_TOTAL_BUDGET_MINOR=9400
   VIDEO_FFMPEG=/usr/bin/ffmpeg
   VIDEO_FFPROBE=/usr/bin/ffprobe
   VIDEO_ACCESS_TOKENS={"ekip":"<en-az-24-karakter-rastgele-video-anahtari>"}
   FAL_KEY=<fal-anahtari>
   ```
   *(İpucu: Demo kolaylığı için `TEAM_ACCESS_KEY` ile `VIDEO_ACCESS_TOKENS` içindeki anahtarı aynı ve en az 24 karakter (`openssl rand -hex 24`) tanımlayabilirsiniz; böylece telefonda tek anahtar hem analizi hem video üretimini açar. Canlı yeni video üretimi için 24 saatte bir `npm run video:prepare` ile manifesti yenileyin.)*

---

## 4. Fiziksel Android Telefon İçin Release APK Derleme

Sunucu HTTPS adresi belli olduktan sonra, telefonun ek ayar bile girmeden doğrudan bağlanacağı APK tek komutla derlenir:

```powershell
cd mobile_skeleton
flutter build apk --release `
  --dart-define=SCENARIO_SERVER_URL=https://sunucu.alanadiniz.com `
  --dart-define=TEAM_ACCESS_KEY=<ekip-anahtari> `
  --dart-define=VIDEO_ACCESS_TOKEN=<video-anahtari>
```

Derlenen dosya: `mobile_skeleton/build/app/outputs/flutter-apk/app-release.apk`

> Uygulama içinden adres veya erişim anahtarını değiştirmek gerekirse **Video Analizi → Sağ üst sunucu ikonu (Sunucu Bağlantı Ayarları)** menüsünden hem **Sunucu Adresi** hem **Ekip Erişim Anahtarı** anında güncellenip **Test Et** ile doğrulanabilir.
