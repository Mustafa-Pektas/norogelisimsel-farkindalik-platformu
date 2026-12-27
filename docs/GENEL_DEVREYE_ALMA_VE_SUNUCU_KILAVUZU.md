# Nörogelişimsel Farkındalık Platformu — Genel Devreye Alma ve Sunucuya Taşıma Kılavuzu

**Bursa Uludağ Üniversitesi · Bilgisayar Mühendisliği · Tasarım Projesi**  
**Son Güncelleme:** 27 Aralık 2026 · **Kaynak Dal:** `main` *(teslim dalı; aktif geliştirme: `entegrasyon`)*  
**Depo:** https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu

> **Bilimsel ve Etik Sınır Notu:** Bu platform bir erken farkındalık, eğitim ve karar destek mühendislik prototipidir. **Klinik tanı koymaz** ve doğrulanmış tıbbi skor iddiası taşımaz; bulguları Yeşil / Sarı / Kırmızı / Değerlendirilemedi farkındalık düzeyleriyle sunar ve gerekli durumlarda uzman değerlendirmesine yönlendirir.

---

## Bu Kılavuz Kimler İçindir?

Bu belge, projeyi **hiç sunucu veya mobil geliştirme deneyimi olmayan bir kişinin bile** adım adım okuyarak:
1. Uygun bir uzak sunucu seçip kiralaması,
2. Gerekli tüm hesap ve API anahtarlarını alması,
3. Sıfırdan Linux (Ubuntu 24.04) sunucuya taşıyıp 7/24 otomatik **HTTPS** ile yayına alması,
4. Fiziksel **Android telefon** için kurulum dosyasını (`app-release.apk`) derleyip telefona yüklemesi,
5. İsterse kendi **Windows bilgisayarında** yerel geliştirme/test ortamı kurması ve
6. Hoca / jüri önünde canlı demoyu sorunsuz gerçekleştirmesi

için tek kaynak olarak hazırlanmıştır.

---

## Bölüm 1 — Sistem Nasıl Çalışır? (Büyük Resim)

Platform **beş ana katmandan** oluşur. Aşağıdaki şema, telefondan bir video yüklendiğinde veya sentetik video istendiğinde isteğin nereden nereye gittiğini gösterir:

```mermaid
flowchart LR
    Phone["Fiziksel Android Telefon\n(Flutter APK)"]
    Caddy["Caddy 2 Ters Proxy\n(Otomatik HTTPS / 443)"]
    Node["Node.js Birleşik API\n(backend/server.js · :18088)"]
    Py["Python Otonom Analiz\n(D01–D10 · CUDA/CPU)"]
    Ollama["Yerel Ollama VLM\n(qwen2.5vl:3b / qwen3-vl:4b)"]
    Cloud["Bulut API'ler\n(Google Gemini + Fal.ai FLUX & HappyWan)"]
    Store["Yerel Disk + SQLite\n(Videolar ve Arşiv)"]

    Phone -->|"HTTPS + Bearer Anahtar"| Caddy
    Caddy -->|"HTTP 127.0.0.1:18088"| Node
    Node -->|"MP4 Analiz İşi"| Py
    Py -->|"D04 & VLM Doğrulama"| Ollama
    Node -->|"Senaryo / Görsel / Video"| Cloud
    Node -->|"Arşiv & Kayıt"| Store
```

| Katman | Ne İş Yapar? | Nerede Çalışır? |
|---|---|---|
| **1. Mobil Uygulama (`mobile_skeleton/`)** | Kullanıcının kullandığı Android uygulaması: Video Analizi, Senaryo Stüdyosu, Otomatik Video Üretimi, Simülasyon ve Ontoloji ekranları. | Fiziksel Android telefon (veya emülatör / tarayıcı) |
| **2. Caddy 2 Ters Proxy** | Uygulama ile sunucu arasındaki trafiği otomatik **SSL/HTTPS** şifreler (`https://api.alanadiniz.com`). Video üretim ekranı güvenlik gereği uzak sunucuda HTTPS zorunlu tutar. | Uzak Linux sunucu (port 80 ve 443) |
| **3. Node.js Birleşik API (`backend/server.js`)** | Tek giriş kapısıdır. Kimlik doğrulama (`TEAM_ACCESS_KEY` / `VIDEO_ACCESS_TOKENS`), senaryo üretimi, otonom analiz iş kuyruğu, WP5 karar motoru, işaretli video akışı ve sentetik video zincirini yönetir. | Uzak Linux sunucu (`127.0.0.1:18088`) |
| **4. Python Analiz Motoru (`research/analysis/`) + Ollama** | Yüklenen 2–10 dakikalık videoda elle yüz/zaman işaretlemeden **D01–D10** tüm davranışları tarar (MediaPipe, Faster-Whisper, PaGE bakış, 6DRepNet360, Grounding DINO, Ollama VLM) ve işaretli analiz videosu (annotated MP4) üretir. | Uzak Linux sunucu (tercihen NVIDIA GPU) |
| **5. Bulut Yapay Zekâ Servisleri** | **Google Gemini**: Senaryo planı, İngilizce video sahne promptu ve Türkçe farkındalık özeti. **Fal.ai**: FLUX.2 Pro açılış fotoğrafı ve HappyWan 45–180 sn zincir video üretimi. | Bulut (sunucudaki API anahtarlarıyla çağrılır) |

---

## Bölüm 2 — Gerekli Hesaplar, Yazılımlar ve Resmi İndirme Linkleri

Kuruluma başlamadan önce aşağıdaki araç ve hesapların neler olduğunu bilin. Ücretli olanlar açıkça işaretlenmiştir.

### 2.1. Hesaplar ve API Anahtarları

| Servis | Ne İçin Gerekli? | Maliyet | Resmi Adres / Alma Adımı |
|---|---|---|---|
| **GitHub** | Proje kodunu sunucuya indirmek (`git clone`). | Ücretsiz | https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu |
| **Alan Adı (Domain / DNS)** | Otomatik HTTPS (`https://api.alanadiniz.com`) sertifikası için zorunlu. | Ücretsiz (DuckDNS / `sslip.io`) veya ~\$2–\$10/yıl | Ücretsiz alt alan adı: https://www.duckdns.org veya IP tabanlı ücretsiz DNS (`<SUNUCU-IP>.sslip.io`, kayıt gerekmez: https://sslip.io) · Ücretli alan adı: https://www.cloudflare.com/products/registrar/ veya https://www.namecheap.com |
| **Google AI Studio (`GEMINI_API_KEY`)** | Senaryo üretimi, video planlama ve analiz Türkçe özeti. | Ücretsiz katman + kullandıkça öde | https://aistudio.google.com/app/apikey → Google hesabıyla giriş → **Create API Key** → anahtarı kopyalayıp güvenli bir yere kaydedin. |
| **Fal.ai (`FAL_KEY`)** | Açılış fotoğrafı (FLUX.2 Pro, ~\$0.05) ve 90 sn sentetik video üretimi (HappyWan, ~\$4.50). | Kullandıkça öde (kredi yüklemeli) | Anahtar: https://fal.ai/dashboard/keys → **Add Key** · Kredi: https://fal.ai/dashboard/billing |

### 2.2. Sunucuya ve Bilgisayara Kurulacak Yazılımlar (Resmi Linkler)

| Yazılım | Görevi | Resmi İndirme / Kurulum Linki |
|---|---|---|
| **Git** | Kodu indirme ve güncelleme | https://git-scm.com/downloads |
| **Node.js 24 LTS** | Backend API sunucusunu çalıştırma | https://nodejs.org/en/download |
| **Python 3.11** | Otonom video analiz motoru | https://www.python.org/downloads/ |
| **FFmpeg & FFprobe** | Video birleştirme, son kare çıkarma, ses işleme | Linux: `apt install ffmpeg` · Windows: https://www.gyan.dev/ffmpeg/builds/ (Essentials ZIP) · Resmi: https://ffmpeg.org/download.html |
| **Caddy 2** | Sıfır zahmetle otomatik HTTPS (Let's Encrypt) | https://caddyserver.com/docs/install |
| **Ollama** | Yerel Vision LLM (D04 Hayali Oyun & VLM doğrulama) | https://ollama.com/download |
| **NVIDIA CUDA Toolkit / Sürücü** | GPU hızlandırma (yalnız NVIDIA GPU sunucuda) | https://developer.nvidia.com/cuda-downloads |
| **Flutter SDK (3.47.5 · Dart `^3.13.4`)** | Android APK derlemek için (yalnız kendi PC'nizde) | https://docs.flutter.dev/get-started/install/windows/mobile |
| **Java JDK 17 (Eclipse Temurin)** | Android Gradle APK derleyici için (kendi PC'nizde) | https://adoptium.net/temurin/releases/?version=17 |
| **Android Studio / Platform-Tools (ADB)** | Android SDK ve telefona USB kurulum (kendi PC'nizde) | https://developer.android.com/studio · Yalnız ADB: https://developer.android.com/tools/releases/platform-tools |

### 2.3. Açık Ağırlıklı Yapay Zekâ Modelleri (Otomatik İndirilir)

Aşağıdaki modellerin tamamı sunucuda tek bir komutla (`setup_local_models.py`) indirilir; şeffaflık ve el ile yedek indirme için resmi kaynakları aşağıdadır:

| Model | Görevi | Boyut | Resmi Kaynak |
|---|---|---|---|
| **MediaPipe FaceLandmarker** | Yüz ve baş pozu takibi (D01, D02, D07) | ~4 MB | https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task |
| **MediaPipe PoseLandmarker Lite** | İskelet ve işaret kolu takibi (D02–D09) | ~6 MB | https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task |
| **MediaPipe HandLandmarker** | 21 nokta el / işaret parmağı (D03) | ~8 MB | https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task |
| **Faster-Whisper Small** | Türkçe / çok dilli seslenme ve yönerge (D01, D02, D08, D09) | ~480 MB | https://huggingface.co/Systran/faster-whisper-small |
| **PaGE (`Octopus1/page-vitb`)** | Gerçek bakış hedefi doğrulaması (GPU) | ~750 MB | https://huggingface.co/Octopus1/page-vitb |
| **Grounding DINO Tiny** | Gerçek nesne doğrulama (D05, D08, D09, D10) | ~690 MB | https://huggingface.co/IDEA-Research/grounding-dino-tiny |
| **6DRepNet360** | Yan-profil yüz kaybı kurtarma (D01, D02) | ~95 MB | https://github.com/thohemp/6DRepNet360 |
| **Ollama `qwen2.5vl:3b` / `qwen3-vl:4b`** | Hayali oyun (D04) ve kap/kalem VLM doğrulama | ~3.2 GB | https://ollama.com/library/qwen2.5vl · https://ollama.com/library/qwen3-vl |

---

## Bölüm 3 — Hangi Sunucuyu Seçmelisiniz? (Karşılaştırma)

İşletim sistemi olarak mutlaka **Ubuntu 24.04 LTS (64-bit x86_64)** seçin. Dört senaryo vardır:

### Senaryo A — GPU'lu Bulut Sunucu (Demo ve Teslim İçin EN ÖNERİLEN)
- **Ne zaman seçin?** Telefondan yüklenen 90 saniyelik videonun GPU hızlandırmayla *(RTX 4050 referans ölçümünde ~2–3 dk)* analiz edilmesini ve **10/10 kartın tamamının** (`D04` Ollama VLM + `PaGE` bakış + `Grounding DINO` dahil) çalışmasını istiyorsanız.
- **Önerilen donanım:** 1× NVIDIA GPU (**8–16 GB VRAM**, ör. L4, T4, RTX 4000 Ada, RTX A4000 veya RTX 3090), **16+ GB RAM**, **4+ vCPU**, **60+ GB SSD**.
- **Sağlayıcı örnekleri (Tam Ubuntu 24.04 VM / VPS / Dedicated):**
  - **TensorDock Core Compute (anında KVM Ubuntu 24.04 GPU VM · Dedicated IPv4 · saatlik ön ödemeli kullanım):** https://www.tensordock.com
  - **Google Cloud Compute Engine (L4 / T4 GPU VM — yeni hesapta ücretsiz deneme kredisi olabilir):** https://cloud.google.com/compute/docs/gpus
  - **Hetzner Dedicated GPU / Cloud:** https://www.hetzner.com/dedicated-rootserver/matrix-gpu/
  - **DigitalOcean GPU Droplets:** https://www.digitalocean.com/products/gpu-droplets
  - **OVHcloud / Vultr Cloud GPU VM:** https://www.vultr.com/products/cloud-gpu/
- **Kritik Uyarı (Konteyner Pod vs Gerçek VM):** RunPod veya Vast.ai gibi **konteyner tabanlı GPU Pod** hizmetlerinde `systemd`, `ufw` ve doğrudan 80/443 port erişimi çalışmayabilir. Bu kılavuzdaki `install_ubuntu.sh` + `systemd` + `Caddy` kurulumu için mutlaka **tam Ubuntu 24.04 VM (sanal makine) veya fiziksel sunucu** kiralayın. Kiralamadan önce şu 7 şartı doğrulayın:
  1. `systemd` çalışıyor (`systemctl --version` yanıt verir),
  2. `root` veya `sudo` yetkisi mevcut,
  3. Kalıcı disk (en az 60 GB SSD) mevcut,
  4. Genel (public) IPv4 adresi mevcut,
  5. TCP **80** ve **443** portları doğrudan dışa açılabiliyor,
  6. `nvidia-smi` NVIDIA GPU sürücüsünü gösteriyor,
  7. Gerçek SSH port numarası biliniyor (22 dışında özel bir portsa güvenlik duvarında önce o porta izin verilmelidir).

### Senaryo B — CPU-Only Linux VDS (Aylık Sabit ve Ekonomik)
- **Ne zaman seçin?** 7/24 sabit IP ve düşük aylık maliyet istiyorsanız (`\$8–\$20/ay`).
- **Donanım:** **4–8 vCPU**, **16 GB RAM**, **60+ GB SSD**, Ubuntu 24.04 LTS.
- **Sağlayıcı örnekleri:**
  - **Hetzner Cloud (CX42 / CPX41):** https://www.hetzner.com/cloud
  - **DigitalOcean Droplets:** https://www.digitalocean.com/products/droplets
  - **Contabo / Yerli VDS (Lunhost vb.):** https://contabo.com
- **Farkı nedir?** Sentetik video üretimi (Gemini + Fal.ai) bulutta çalıştığı için **%100 aynı hızda** çalışır. Otonom video analizi ise CPU profilinde (`ANALYSIS_ASR_DEVICE=cpu`, `ANALYSIS_GAZE_DEVICE=off`, `ANALYSIS_OBJECT_DEVICE=off`, `ANALYSIS_VLM_BACKEND=off`) çalışır; 90 sn video analizi ~4–7 dk sürer, PaGE bakış, Grounding DINO nesne ve `D04` yerel VLM adımları devre dışı kalır *(tam 10/10 kart kapsamı için Senaryo A GPU sunucu önerilir)*.

### Senaryo C — Acil Durum / Yedek Plan (Kendi GPU'lu Windows PC + Cloudflare Quick Tunnel)
- Uzak sunucu kiralanmadan önce veya sunum sırasında acil yedek gerekiyorsa, kendi RTX GPU'lu bilgisayarınızda backend'i başlatıp **Cloudflare Tunnel** (`https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/`) ile tek komutla geçici bir `https://....trycloudflare.com` adresi alabilirsiniz:
  ```powershell
  cloudflared tunnel --url http://127.0.0.1:18088
  ```
  *(Üretim için kalıcı Linux sunucu önerilir; bu yalnızca acil demo yedeğidir.)*

### Senaryo D — GPU'suz VDS + Lightning AI GPU
- **Ne zaman seçin?** Sürekli açık bir VDS istiyor, ancak GPU'lu sunucunun aylık ücretini ödemek istemiyorsanız.
- **Nasıl çalışır?** Senaryo B'deki VDS uygulamanın tek adresi olur. Caddy yalnızca video analizi isteklerini (`/api/analysis/*`) Lightning AI üzerindeki T4 GPU'ya iletir; kalan her şey VDS'te çalışır.
- **Sınırı:** Lightning Studio kapalıyken video analizi yapılamaz, diğer özellikler çalışır. İki sunucuda `TEAM_ACCESS_KEY` aynı olmalıdır.
- **Durum:** Lightning'e telefondan doğrudan bağlanarak analiz 27 Aralık 2026'da denendi. VDS üzerinden iletim hazırlandı, gerçek bir VDS'te henüz denenmedi.
- **VDS yoksa:** Video üretimi de Lightning'de açılabilir (`uretim.sh`); analiz ve üretim aynı adresten çalışır. Studio kapalıyken ikisi de durur.
- **Kurulum:** VDS için Bölüm 4'ü `--cpu` ile uygulayın, GPU tarafı için [deployment/lightning/README.md](../deployment/lightning/README.md) belgesini izleyin.

---

## Bölüm 4 — Sıfırdan Ubuntu 24.04 Sunucuya Taşıma (Adım Adım)

> Bu bölümdeki her komutu sırayla kopyalayıp çalıştırmanız yeterlidir. `<...>` içindeki yerleri kendi gerçek bilgilerinizle değiştirin.

### Adım 4.1 — Alan Adını (DNS) Sunucu IP Adresine Yönlendirin

1. Sunucunuzu kiraladığınızda sağlayıcı size bir **IPv4 adresi** verir (örnek: `203.0.113.45`).
2. Alan adınızı aldığınız panelde (Cloudflare / Namecheap / DuckDNS) **DNS Kayıtları** bölümüne girin ve bir **A Kaydı** ekleyin:
   - **Tür (Type):** `A`
   - **Ad (Name / Host):** `api` *(böylece adresiniz `api.alanadiniz.com` olur; DuckDNS kullanıyorsanız doğrudan `norogelisim.duckdns.org` → IPv4 yapıştırıp Update IP'ye basın)*
   - **Değer (IPv4):** `203.0.113.45` *(sunucunuzun gerçek IP'si)*
   - **Proxy / Turuncu Bulut (Cloudflare ise):** İlk sertifika alınırken **DNS Only (Gri bulut)** yapın *(Caddy'nin Let's Encrypt sertifikasını doğrudan alması ve 350 MB video yükleme sınırına takılmaması için gri bulut önerilir)*.
3. Windows PowerShell'de şu komutu yazıp alan adının sunucu IP'nize döndüğünü doğrulayın:
   ```powershell
   nslookup api.alanadiniz.com
   ```
   Çıktıda sunucunuzun IP adresini görüyorsanız DNS hazırdır.

---

### Adım 4.2 — Windows Bilgisayarınızdan Sunucuya SSH ile Bağlanın

Windows'ta **Başlat → PowerShell** açın ve bağlanın:

```powershell
ssh root@203.0.113.45
```
- İlk kez bağlanırken `"Are you sure you want to continue connecting (yes/no)?"` sorar → **`yes`** yazıp Enter'a basın.
- Sağlayıcının verdiği root parolasını (veya SSH anahtarını) girin *(Linux'ta parola yazarken ekranda yıldız görünmez, bu normaldir; yazıp Enter'a basın)*.

*(İpucu: Sunucuda `nvidia-smi` yazarak NVIDIA GPU'nun tanındığını kontrol edin. GPU tablosu geliyorsa GPU hazırdır; `command not found` diyorsa önce sağlayıcının "Ubuntu + NVIDIA CUDA" imajını seçin veya CPU modunu kullanın.)*

---

### Adım 4.3 — Sunucu Kurulumunu Çalıştırın (Otomatik Tek Betik VEYA Elle Adım Adım)

#### Yöntem A — Hazır Kurulum Betiği ile Otomatik Kurulum (ÖNERİLEN · ~10 dk)

Repodaki hazır kurulum betiği Node.js 24, FFmpeg, Caddy, Git deposu, Python sanal ortamı, PyTorch, Ollama ve tüm yapay zekâ modellerini tek seferde kurar:

```bash
# 1) Kodu geçici olarak çekip kurulum betiğini çalıştırın (varsayılan dal: main)
sudo apt-get update && sudo apt-get install -y git curl
git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git /tmp/ng-setup

# NVIDIA GPU'lu sunucu ise:
sudo bash /tmp/ng-setup/deployment/unified-server/install_ubuntu.sh --gpu

# Yalnız CPU sunucu ise:
# sudo bash /tmp/ng-setup/deployment/unified-server/install_ubuntu.sh --cpu

rm -rf /tmp/ng-setup
```

Betik bittiğinde doğrudan **Adım 4.4**'e geçebilirsiniz!

---

#### Yöntem B — Her Şeyi Elle Tek Tek Kurmak İsteyenler İçin

Otomatik betik yerine her adımı kendiniz görmek isterseniz aşağıdaki blokları sırayla çalıştırın:

```bash
# 1) Sistem güncelleme ve temel araçlar (OpenCV, MediaPipe, Türkçe font ve Ollama için gerekli paketler dahil)
sudo apt-get update && sudo apt-get full-upgrade -y
sudo apt-get install -y ca-certificates curl git gnupg nano zstd openssl ffmpeg fonts-dejavu-core python3 python3-venv python3-pip ufw libgl1 libgles2 libegl1
sudo apt-get install -y libglib2.0-0t64 || sudo apt-get install -y libglib2.0-0

# 2) Node.js 24 LTS kurulumu
curl -fsSL https://deb.nodesource.com/setup_24.x | sudo bash -
sudo apt-get install -y nodejs
node -v   # v24.x görmelisiniz

# 3) Caddy 2 (otomatik HTTPS) kurulumu
sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt-get update && sudo apt-get install -y caddy

# 4) Uygulama kullanıcısı ve kalıcı klasörler
sudo useradd --system --create-home --shell /bin/bash norogelisim
sudo usermod -aG video,render norogelisim 2>/dev/null || true
sudo mkdir -p /opt/norogelisim/{app,models,storage/video-production,tmp-analysis}
sudo chown -R norogelisim:norogelisim /opt/norogelisim

# 5) Projeyi GitHub'dan indirme ve Node bağımlılıkları
sudo -u norogelisim git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git /opt/norogelisim/app
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm ci --omit=dev"

# 6) Python sanal ortamı ve yapay zekâ paketleri
sudo -u norogelisim python3 -m venv /opt/norogelisim/venv
sudo -u norogelisim /opt/norogelisim/venv/bin/pip install --upgrade pip
# GPU için:
sudo -u norogelisim /opt/norogelisim/venv/bin/pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
# (Yalnız CPU ise üst satır yerine: --index-url https://download.pytorch.org/whl/cpu)
sudo -u norogelisim /opt/norogelisim/venv/bin/pip install -r /opt/norogelisim/app/research/analysis/requirements.txt

# 7) Ollama (GPU'lu sunucuda D04 Hayali Oyun VLM için)
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl enable --now ollama
sleep 5 && curl -sf http://127.0.0.1:11434/api/tags >/dev/null && echo "Ollama hazir"

# 8) Tüm yerel yapay zekâ modellerini tek komutla indir ve .env satırlarını yazdır
sudo -u norogelisim /opt/norogelisim/venv/bin/python \
  /opt/norogelisim/app/research/analysis/setup_local_models.py \
  --download all --models-dir /opt/norogelisim/models --print-env
```

*(İsteğe bağlı yüksek doğruluklu VLM: `ollama pull qwen3-vl:4b` komutuyla ikinci vision modelini de ekleyebilirsiniz.)*

---

### Adım 4.4 — Güvenli Erişim Anahtarı Üretin ve `backend/.env` Dosyasını Doldurun

Önce kendiniz için rastgele ve tahmin edilemez bir ekip erişim anahtarı üretin:

```bash
openssl rand -hex 24
```
Çıkan uzun metni (örneğin `9f4c2a...`) kopyalayın. Hem **`TEAM_ACCESS_KEY`** hem **`VIDEO_ACCESS_TOKENS`** için aynı anahtarı kullanırsanız fiziksel Android telefonda **tek bir anahtarla** hem otonom analizi hem video üretimini kullanabilirsiniz.

Şimdi `.env` dosyasını düzenleyiciden açın:

```bash
sudo -u norogelisim cp -n /opt/norogelisim/app/backend/.env.example /opt/norogelisim/app/backend/.env
sudo chmod 600 /opt/norogelisim/app/backend/.env
sudo -u norogelisim nano /opt/norogelisim/app/backend/.env
```

Aşağıdaki zorunlu satırları kendi değerlerinizle doldurun *(örnek GPU sunucu yapılandırması)*:

```env
PORT=18088
BACKEND_MODE=deployment
TEAM_ACCESS_KEY=BURAYA_OPENSSL_ILE_URETTIGINIZ_ANAHTAR
PUBLIC_DOMAIN=api.alanadiniz.com
GENERATION_MAX_CONCURRENT=1

GEMINI_API_KEY=AIzaSy...GERCEK_GEMINI_ANAHTARINIZ
SCENARIO_INPUT_MODEL=gemini-2.5-flash

AUTONOMOUS_ANALYSIS_ENABLED=true
ANALYSIS_PYTHON=/opt/norogelisim/venv/bin/python
NOROGELISIM_MODELS=/opt/norogelisim/models
HF_HOME=/opt/norogelisim/models/hf_cache
ANALYSIS_FACE_MODEL=/opt/norogelisim/models/face_landmarker.task
ANALYSIS_POSE_MODEL=/opt/norogelisim/models/pose_landmarker_lite.task
ANALYSIS_HAND_MODEL=/opt/norogelisim/models/hand_landmarker.task
ANALYSIS_WHISPER_MODEL=/opt/norogelisim/models/d01_faster_whisper_small
REPNET360_WEIGHTS=/opt/norogelisim/models/6DRepNet360_Full-Rotation_300W_LP+Panoptic.pth
ANALYSIS_OLLAMA_URL=http://127.0.0.1:11434
ANALYSIS_ASR_DEVICE=auto
ANALYSIS_GAZE_DEVICE=auto
ANALYSIS_OBJECT_DEVICE=auto
ANALYSIS_VLM_BACKEND=auto
ANALYSIS_POSE_BACKEND=auto
ANALYSIS_WORK_ROOT=/opt/norogelisim/tmp-analysis
ANALYSIS_MAX_VIDEO_SECONDS=600
ANALYSIS_TIMEOUT_MS=600000
ANALYSIS_ANNOTATED_VIDEO=true

VIDEO_PRODUCTION_ENABLED=true
VIDEO_PROVIDER=fal
VIDEO_EXTERNAL_NETWORK=true
VIDEO_SOURCE_TRANSPORT=inline
VIDEO_GUIDED_GEMINI_ENABLED=true
VIDEO_GUIDED_LIVE=true
VIDEO_ACCESS_TOKENS={"ekip":"BURAYA_OPENSSL_ILE_URETTIGINIZ_EN_AZ_24_KARAKTER_ANAHTAR"}
VIDEO_PROMPT_PROVIDER=gemini
VIDEO_PROMPT_MODEL=gemini-3-flash-preview
VIDEO_PROMPT_FALLBACK_MODELS=gemini-2.5-flash
VIDEO_IMAGE_PROVIDER=fal
VIDEO_IMAGE_MODEL=fal-ai/flux-2-pro
FAL_KEY=BURAYA_FAL_AI_ANAHTARINIZ
VIDEO_MODEL=happywan
# 480p = $0.05/sn (90 sn ~$4.50, önerilen) | 720p = $0.10/sn (90 sn ~$9.00)
VIDEO_HAPPYWAN_RESOLUTION=480p
VIDEO_FAL_ACCOUNT_ID=norogelisim-prod
VIDEO_FAL_MANIFEST=/opt/norogelisim/storage/video-fal-manifest.json
VIDEO_PRODUCTION_DIR=/opt/norogelisim/storage/video-production
VIDEO_TOTAL_BUDGET_MINOR=9400
VIDEO_FFMPEG=/usr/bin/ffmpeg
VIDEO_FFPROBE=/usr/bin/ffprobe
VIDEO_ASR_PYTHON=/opt/norogelisim/venv/bin/python
VIDEO_ASR_MODEL=/opt/norogelisim/models/d01_faster_whisper_small

PILOT_D01_ENABLED=false
```

*(Önemli: `VIDEO_ACCESS_TOKENS` içindeki anahtar güvenlik gereği **en az 24 karakter** olmalıdır; `openssl rand -hex 24` komutu 48 karakterli güvenli anahtar üretir. CPU-only `--cpu` kurulumunda `install_ubuntu.sh` otomatik olarak `ANALYSIS_ASR_DEVICE=cpu`, `ANALYSIS_GAZE_DEVICE=off`, `ANALYSIS_OBJECT_DEVICE=off` ve `ANALYSIS_VLM_BACKEND=off` değerlerini ayarlar.)*  
`nano` içinde kaydetmek için **`Ctrl + O` → Enter**, çıkmak için **`Ctrl + X`** tuşlarına basın.

---

### Adım 4.5 — Fal.ai Manifestini Hazırlayın ve Sunucuyu Tek Komutla Denetleyin

```bash
# 1) Fal.ai HappyWan model manifestini oluşturun (ücret harcamaz, .env dosyasını doğrudan okur)
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run video:prepare"

# 2) Tüm bileşenleri tek komutla denetleyin (gizli anahtar yazdırmaz!)
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run server:check"
```

Ekranda **`SONUÇ: Kritik tüm bileşenler HAZIR.`** mesajını gördüğünüzde sunucu yazılımı eksiksiz demektir!

> **Önemli (24 Saatlik Fiyat Manifesti Kuralı):** `npm run video:prepare` ile alınan Fal.ai fiyat manifesti güvenlik gereği **24 saat** geçerlidir (`price_expired`). Sunucuyu teslimden birkaç gün önce kurduysanız, **sunum sabahı canlı yeni sentetik video üretecekseniz** bu komutu yeniden çalıştırıp `sudo systemctl restart norogelisim-api` yapın (3 saniye sürer, \$0 ücret harcar). Kayıtlı videoları izlemek veya Otonom Video Analizi çalıştırmak için yenileme gerekmez.

---

### Adım 4.6 — Güvenlik Duvarı (UFW), 7/24 Servis (`systemd`) ve Otomatik HTTPS (`Caddy`)

```bash
# 1) Güvenlik duvarı: ÖNCE SSH portunuza izin verin (özel port kullanıyorsanız 22 yerine kendi portunuzu yazın!),
#    ardından HTTP (80) ve HTTPS (443) portlarını açın:
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
sudo ufw status

# 2) Backend'i 7/24 çalışan sistem servisi olarak başlatın
sudo cp /opt/norogelisim/app/deployment/unified-server/norogelisim-api.service /etc/systemd/system/norogelisim-api.service
sudo systemctl daemon-reload
sudo systemctl enable --now norogelisim-api
sudo systemctl status norogelisim-api --no-pager

# 3) Caddy HTTPS ayarını kopyalayın ve kendi alan adınızı yazın
sudo cp /opt/norogelisim/app/deployment/unified-server/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile   # api.alanadiniz.com -> kendi alan adınız
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
```

**Canlı HTTPS Doğrulama Testi (kendi Windows bilgisayarınızdan):**

```powershell
curl.exe -s https://api.alanadiniz.com/health
```
Beklenen yanıt:
```json
{"status":"online","service":"Nörogelişimsel Farkındalık Platformu API","timestamp":"..."}
```
Bu JSON'ı görüyorsanız **uzak HTTPS sunucunuz canlı ve çalışır durumdadır!**

---

### Adım 4.7 — (Önerilen) Hazır Onaylı Demo Videolarını Hazırlama

Sunum sırasında 20 dk HappyWan beklemeden **Tipik + Kerem (90 sn Karma) + Asya (90 sn Saf Atipik)** videolarını hemen göstermek için en güvenilir ve sıfır riskli yöntem, onaylı `.mp4` dosyalarını doğrudan **fiziksel Android telefonun galerisine** (veya USB/Google Drive ile `Download`/`Movies` klasörüne) kopyalamaktır:

- Windows'taki onaylı demo videolarının konumu:
  `C:\Projeler\Norogelisim\mobil_rag_223bc7d\outputs\video-production-happywan-pilot-20261213\media\`
- Bu klasördeki birleşik (`*-stitched.mp4`) dosyaları telefona aktardığınızda **Video Analizi** ekranından tek dokunuşla seçip uzak sunucuya göndererek canlı otonom analizi hemen gösterebilirsiniz.

> **Neden Windows'taki `production.sqlite` dosyasını doğrudan Linux sunucuya kopyalamamalısınız?**  
> Windows'ta oluşan `production.sqlite` kayıtları içindeki video yolları `C:\Projeler\...` biçimindedir; Linux sunucu bu Windows yollarını okuyamaz ve oynatmada `404` hatası verir. Uzak sunucudaki **`Üretilen Videolarım`** arşivini de dolu göstermek isterseniz, sunucu kurulumu bittikten sonra uygulama içinden 1–2 temiz demo üretimi çalıştırmanız yeterlidir (Linux yollarıyla kalıcı olarak `/opt/norogelisim/storage/video-production` altına kaydedilir).

---

## Bölüm 5 — Fiziksel Android Telefon İçin APK Derleme ve Kurma (Adım Adım)

Bu bölüm **kendi Windows bilgisayarınızda** yapılır.

### Adım 5.1 — Bilgisayarda Flutter, Android Lisansları ve Depoyu Hazırlayın

Proje **Flutter `3.47.5`** (Dart `^3.13.4`) ve **Java JDK 17** ile derlenir. PowerShell'de sırayla doğrulayın:
```powershell
flutter --version
flutter doctor
# Android SDK lisansları henüz onaylanmadıysa (çıkan tüm sorulara 'y' yazın):
flutter doctor --android-licenses
```
**Flutter**, **Android toolchain** ve **Java** satırlarının yeşil `[✓]` olduğunu görün. USB kurulumu için `adb` komutunun PATH'te olduğunu (`adb version`) doğrulayın; eksikse Bölüm 2.2'deki resmi **Android Platform-Tools** linkinden indirip PATH'e ekleyin.

Depo bu bilgisayarda henüz indirilmediyse önce klonlayın:
```powershell
git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git
cd norogelisimsel-farkindalik-platformu\mobile_skeleton
```

### Adım 5.2 — Sunucu Adresi Gömülü Release APK Derleyin (Anahtar Gömmeden · ÖNERİLEN)

Aşağıdaki komutu `mobile_skeleton` klasörü içinde **kendi gerçek HTTPS alan adınızla** çalıştırın. Güvenlik gereği kalıcı erişim anahtarı APK dosyasına gömülmez; uygulama telefona kurulduktan sonra **Adım 5.4**'te uygulama ayarlarına bir kez girilir *(Release APK'da dış alan adları için açık metin HTTP Android güvenlik yapılandırmasıyla otomatik kapalıdır)*:

```powershell
flutter pub get
flutter build apk --release `
  --dart-define=SCENARIO_SERVER_URL=https://api.alanadiniz.com
```

İşlem ~1–2 dakika sürer. Bittiğinde APK dosyanız şurada oluşur:
`mobile_skeleton\build\app\outputs\flutter-apk\app-release.apk`

> **İmza ve Güvenlik Notu:** Demo/teslim APK'sı varsayılan Android debug keystore'u ile imzalanır; farklı bir bilgisayardan yeni APK derlenirse önce telefondaki eski kurulumu kaldırıp yenisini yükleyin. Demo sonrasında sunucudaki `TEAM_ACCESS_KEY` ve `VIDEO_ACCESS_TOKENS` değerlerini değiştirerek geçici demo anahtarlarını iptal edebilirsiniz. *(Sunucu adresi değişirse APK'yı yeniden derlemek zorunda değilsiniz; telefon uygulamasındaki **Video Analizi → sağ üst Sunucu ikonu** üzerinden yeni adres ve anahtarı girip kaydedebilirsiniz.)*

### Adım 5.3 — APK'yı Fiziksel Android Telefona Kurma

#### Yöntem 1 — USB Kablo ile Kurulum (En Hızlı)
1. Telefonda **Ayarlar → Telefon Hakkında → Yazılım Bilgileri → Yapım Numarası (Build Number)** üzerine art arda **7 kez** dokunun (*"Artık geliştiricisiniz"* yazısı çıkar).
2. **Ayarlar → Geliştirici Seçenekleri → USB Hata Ayıklama (USB Debugging)** anahtarını açın.
3. Telefonu USB kablo ile bilgisayara bağlayın; ekranda çıkan *"USB hata ayıklamaya izin verilsin mi?"* uyarısında **İzin Ver**'e dokunun.
4. PowerShell'de kurulumu çalıştırın:
   ```powershell
   adb devices
   adb install -r ".\build\app\outputs\flutter-apk\app-release.apk"
   ```
   `Success` yazdığında uygulama telefonunuzda kuruludur!

#### Yöntem 2 — Kablosuz / Dosya Göndererek Kurulum (USB Gerekmez)
1. `app-release.apk` dosyasını kendinize WhatsApp, Telegram, Google Drive veya USB dosya aktarımıyla gönderin.
2. Telefonda `.apk` dosyasına dokunun.
3. Android *"Bu kaynaktan bilinmeyen uygulamalara izin ver"* sorarsa **Ayarlar → İzin Ver** deyip geri dönün ve **Yükle**'ye basın.

### Adım 5.4 — Telefonda İlk Bağlantı Doğrulaması

1. Telefonu **mobil veriye** (veya bilgisayarınızdan farklı bir Wi-Fi ağına) alın — böylece gerçekten uzak sunucuya bağlandığınızdan emin olun.
2. Uygulamayı açın → **Video Analizi** sekmesine girin → sağ üstteki **Sunucu (DNS)** simgesine dokunun.
3. **Sunucu Adresi** kutusunda `https://api.alanadiniz.com` adresinin geldiğini görün; **Ekip Erişim Anahtarı** kutusuna Adım 4.4'te ürettiğiniz `TEAM_ACCESS_KEY` değerini yapıştırın *(uygulama ayarlarında saklanır, şu an şifrelenmez)*.
4. **Test Et** düğmesine dokunun → yeşil **`Bağlantı ve erişim anahtarı doğrulandı`** mesajını görün *(bu düğme hem sunucuyu hem de Ekip Erişim Anahtarınızı gerçekten test eder)* → **Kaydet**.

---

## Bölüm 6 — Yerel Windows Bilgisayarda Sıfırdan Kurulum (Geliştirici / Hoca PC'si İçin)

Hocanın veya başka bir ekip üyesinin projeyi uzak sunucu olmadan doğrudan Windows 10/11 bilgisayarında çalıştırması gerekirse:

```powershell
# 1) Depoyu indir
git clone https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git
cd norogelisimsel-farkindalik-platformu

# 2) Backend kurulumu ve ortam dosyası
cd backend
npm ci
copy .env.example .env
# .env dosyasında BACKEND_MODE=development, GEMINI_API_KEY=... ve model yollarını düzenleyin

# 3) Python sanal ortamı ve yapay zekâ modelleri
cd ..
python -m venv .venv_analysis
.\.venv_analysis\Scripts\Activate.ps1
# NVIDIA GPU varsa:
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
# (GPU yoksa: --index-url https://download.pytorch.org/whl/cpu)
pip install -r research\analysis\requirements.txt
python research\analysis\setup_local_models.py --download all --models-dir .\local_models --print-env
# Ekrana basılan ANALYSIS_* satırlarını backend\.env içine yapıştırın

# 4) Sağlık denetimi ve backend başlatma
cd backend
npm run server:check
npm start
```

### Tüm Otomatik Testleri Çalıştırma Komutları

```powershell
# Backend test paketi (294 test)
cd backend
node --test --test-concurrency=4 test/*.test.js

# Python otonom analiz test paketi (75 test)
cd ..
.\.venv_analysis\Scripts\python.exe -m unittest research.analysis.test_autonomous_analysis

# Flutter statik analiz + mobil test paketi (543 test)
cd mobile_skeleton
flutter analyze --no-pub
flutter test
```

---

## Bölüm 7 — Hoca / Jüri Canlı Demo Senaryosu (5 Dakikalık Akış)

Sunumdan önce telefonun galerisine **2 hazır test videosu** (1 **Tipik** referans video + 1 **Atipik / Karma** video — ör. *Kerem Karma 90 sn* ve *Asya Saf Atipik 90 sn*) kopyalayın.

1. **Ana Ekran & Bilimsel Çerçeve (30 sn):** Platformun klinik tanı koymadığını, `D01–D10` nörogelişimsel farkındalık davranış kartlarını ve ontoloji rehberini gösterin.
2. **Otonom Video Analizi — Canlı Gösterim (2–3 dk, sunucu GPU/CPU hızına bağlı):**
   - Telefon galerisine önceden kopyalanmış onaylı gözlem videolarından birini seçip **Analizi Başlat**'a dokunun (elle yüz/zaman işaretlemeden tamamen otonom akış).
   - Sonuç geldiğinde:
     - **Genel Farkındalık Göstergesi** (videodaki davranış kanıtına göre Yeşil / Sarı / Kırmızı / Değerlendirilemedi; klinik tanı iddiası olmadan Türkçe özet),
     - Kart bazlı kanıt zaman damgaları (herhangi bir zaman damgasına dokununca video o saniyeye zıplar),
     - **İşaretli Analiz** anahtarına geçerek çocuk/yetişkin takip kutularını, PaGE bakış oklarını ve algılanan Türkçe seslenme şeridini video üzerinde gösterin.
3. **Sentetik Video Stüdyosu — Tipik / Atipik / Belirsiz / Karma Üretimi (1,5 dk):**
   - **Senaryo Stüdyosu → Senaryodan Video Hazırla** ekranında her `D01–D10` kartı için ayrı ayrı **Gözlendi / Gözlenmedi / Belirsiz** profil seçimini gösterin (klinik etiket kullanmadan somut davranış tarifleriyle üretildiğini vurgulayın).
   - Uzak sunucuda önceden üretilip onaylanmış videoları **`Üretilen Videolarım`** arşivinden açıp oynatın (hazır yerel pilot MP4 kayıtlarını ise telefon galerisi üzerinden analiz demosunda kullanın).
4. **Dallanmalı Eğitim Simülasyonu ve Kalite Doğrulaması (1 dk):**
   - Kayıtlı D01 dallanmalı oynatma akışını gösterin ve **GitHub Actions CI (3/3 yeşil: backend + analysis-evaluation + mobile)** test güvencesini paylaşın.

> **Altın Sunum İpucu:** Sunum sabahı canlı yeni sentetik video üretecekseniz sunucuda `sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run video:prepare && npm run server:check"` ve `sudo systemctl restart norogelisim-api` çalıştırarak 24 saatlik Fal.ai manifestini tazeleyin. Ayrıca telefon ekran kaydı ile 2–3 dakikalık bir yedek video alın — salon Wi-Fi'si koparsa sunumunuz aksamadan devam eder.

---

## Bölüm 8 — Sorun Giderme (Troubleshooting) ve Bakım Komutları

### Sık Karşılaşılan Hatalar ve Anında Çözümleri

| Belirti / Hata Mesajı | Nedeni | Çözüm |
|---|---|---|
| **HTTP 401 (`Ekip erişimi doğrulanamadı`)** | Uzak sunucu `BACKEND_MODE=deployment` açık ancak telefondaki `TEAM_ACCESS_KEY` boş veya farklı. | Telefonda **Video Analizi → Sağ üst Sunucu ikonu → Ekip Erişim Anahtarı** alanına sunucudaki `TEAM_ACCESS_KEY` değerini yazıp **Kaydet**'e basın. |
| **`Video üretimi için yerel veya HTTPS sunucu adresi gerekli`** | Uzak sunucu adresi `http://` ile girilmiş. | Alan adı + Caddy HTTPS kurulumunu (Adım 4.6) tamamlayıp adresi **`https://`** ile girin. |
| **Caddy SSL sertifikası alamıyor** | DNS `A` kaydı henüz yayılmamış, 80/443 portu kapalı veya Cloudflare turuncu bulut açık. | `sudo ufw status` ile 80/443 açık olduğunu, `nslookup` ile IP'nin doğru döndüğünü kontrol edin; Cloudflare'de gri bulut (DNS Only) yapın ve `sudo systemctl reload caddy` çalıştırın. |
| **HTTP 413 (`Video dosyası boyut sınırını aşıyor`)** | Proxy yükleme boyutu düşük kalmış. | `/etc/caddy/Caddyfile` içinde `request_body { max_size 380MB }` (Nginx ise `client_max_body_size 380M;`) tanımlayıp proxy'yi yeniden yükleyin. |
| **HTTP 504 (`Sunucu geçici olarak yanıt veremedi`)** | Proxy yanıt zaman aşımı kısa. | `Caddyfile` içinde `response_header_timeout 420s` olduğunu doğrulayın. |
| **Analiz çok yavaş veya `Ollama erişilemiyor`** | GPU sürücüsü eksik veya Ollama servisi çalışmıyor. | Sunucuda `nvidia-smi` ve `sudo systemctl status ollama` kontrol edin; başlatmak için `sudo systemctl enable --now ollama`. |
| **`libGLESv2.so.2: cannot open shared object file`** | MediaPipe'ın kullandığı sistem kütüphaneleri eksik. | `sudo apt-get install -y libgles2 libegl1` çalıştırıp analizi yeniden başlatın. |
| **Analiz `CUDA out of memory` hatası** | 6–8 GB VRAM'li GPU'da aynı anda başka bir ağır işlem çalışıyor. | `ollama ps` ile gereksiz modelleri kontrol edin; sunucuda yalnızca tek analiz işi (sistem bunu otomatik kilitler) çalıştığından emin olun. |
| **Video üretiminde `reliable_price_required` veya `price_expired` hatası** | Fal.ai manifesti henüz oluşturulmamış veya 24 saatlik fiyat geçerlilik süresi dolmuş. | Sunucuda `sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run video:prepare"` çalıştırıp `sudo systemctl restart norogelisim-api` yapın. |
| **APK telefona yüklenmiyor (`Uygulama yüklenmedi`)** | Telefonda farklı imzalı eski bir sürüm kurulu. | Telefondaki eski `neuro_awareness_app` uygulamasını kaldırıp yeni `app-release.apk` dosyasını tekrar kurun. |
| **HuggingFace model indirme çok yavaş / hata veriyor** | XET aktarım katmanı veya geçici ağ kesintisi. | `setup_local_models.py` otomatik `HF_HUB_DISABLE_XET=1` uygular; komutu tekrar çalıştırırsanız inen dosyaları atlayıp kaldığı yerden devam eder. |

### Günlük Sunucu Bakım ve Güncelleme Komutları

```bash
# Canlı sunucu loglarını izleme (Ctrl+C ile çıkılır)
sudo journalctl -u norogelisim-api -f

# Caddy HTTPS loglarını izleme
sudo journalctl -u caddy -f

# GitHub'dan yeni güncellemeleri alıp sunucuyu yenileme (Node + Python + systemd + sağlık kontrolü)
sudo -u norogelisim git -C /opt/norogelisim/app pull --ff-only origin main
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm ci --omit=dev"
sudo -u norogelisim /opt/norogelisim/venv/bin/pip install -r /opt/norogelisim/app/research/analysis/requirements.txt
sudo cp /opt/norogelisim/app/deployment/unified-server/norogelisim-api.service /etc/systemd/system/norogelisim-api.service
sudo systemctl daemon-reload
sudo -u norogelisim bash -lc "cd /opt/norogelisim/app/backend && npm run server:check"
sudo systemctl restart norogelisim-api
# Caddyfile güncellendiyse alan adınızı koruyarak /etc/caddy/Caddyfile dosyasını kontrol edip:
# sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl reload caddy

# Sunucu sağlık kontrolü
curl -s https://api.alanadiniz.com/health
```
