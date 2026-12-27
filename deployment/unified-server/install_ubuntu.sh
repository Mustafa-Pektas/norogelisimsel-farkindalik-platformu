#!/usr/bin/env bash
# ==============================================================================
# Nörogelişimsel Farkındalık Platformu — Ubuntu 24.04 Tek Akış Kurulum Yardımcısı
# ==============================================================================
# Kullanım (Ubuntu 24.04 sunucuda):
#   sudo bash install_ubuntu.sh --gpu                 # NVIDIA GPU'lu sunucu (önerilen, varsayılan dal: main)
#   sudo bash install_ubuntu.sh --cpu                 # Yalnız CPU sunucu
#   sudo bash install_ubuntu.sh --gpu --branch entegrasyon  # İsteğe bağlı özel dal seçimi
#
# Not: Bu betik API anahtarlarını (.env) ve DNS alan adını SİZE bırakır;
# hiçbir gizli anahtarı tahmin etmez veya internete göndermez.
set -euo pipefail

MODE="gpu"
APP_USER="norogelisim"
BASE_DIR="/opt/norogelisim"
REPO_URL="https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git"
BRANCH="${BRANCH:-main}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --gpu) MODE="gpu"; shift ;;
    --cpu) MODE="cpu"; shift ;;
    --branch)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "[HATA] --branch parametresi bir dal adı gerektirir (ör. --branch main)"
        exit 1
      fi
      BRANCH="$2"
      shift 2
      ;;
    *) echo "Bilinmeyen parametre: $1 (kullanım: --gpu | --cpu | --branch <dal>)"; exit 1 ;;
  esac
done

if [[ $EUID -ne 0 ]]; then
  echo "[HATA] Lütfen sudo ile çalıştırın: sudo ./install_ubuntu.sh --$MODE"
  exit 1
fi

echo "=== [1/7] Sistem paketleri (git, curl, nano, zstd, ffmpeg, font, python3, OpenCV/MediaPipe lib, ufw) kuruluyor ==="
apt-get update
apt-get install -y ca-certificates curl git gnupg nano zstd openssl ffmpeg fonts-dejavu-core python3 python3-venv python3-pip ufw libgl1 libgles2 libegl1
apt-get install -y libglib2.0-0t64 || apt-get install -y libglib2.0-0 || true

echo "=== [2/7] Node.js 24 LTS kuruluyor ==="
if ! command -v node >/dev/null 2>&1 || [[ "$(node -v | cut -d. -f1 | tr -d v)" -lt 22 ]]; then
  curl -fsSL https://deb.nodesource.com/setup_24.x | bash -
  apt-get install -y nodejs
fi
node -v

echo "=== [3/7] Caddy (otomatik HTTPS ters proxy) kuruluyor ==="
if ! command -v caddy >/dev/null 2>&1; then
  apt-get install -y debian-keyring debian-archive-keyring apt-transport-https
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  apt-get update
  apt-get install -y caddy
fi

echo "=== [4/7] Uygulama kullanıcısı ve klasörler hazırlanıyor ($BASE_DIR) ==="
id -u "$APP_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash "$APP_USER"
usermod -aG video,render "$APP_USER" 2>/dev/null || true
mkdir -p "$BASE_DIR"/{app,models,storage/video-production,tmp-analysis}
chown -R "$APP_USER:$APP_USER" "$BASE_DIR"

if [[ ! -d "$BASE_DIR/app/.git" ]]; then
  sudo -u "$APP_USER" git clone --branch "$BRANCH" "$REPO_URL" "$BASE_DIR/app"
else
  sudo -u "$APP_USER" git -C "$BASE_DIR/app" fetch origin "$BRANCH"
  sudo -u "$APP_USER" git -C "$BASE_DIR/app" checkout "$BRANCH"
  sudo -u "$APP_USER" git -C "$BASE_DIR/app" pull --ff-only origin "$BRANCH"
fi

echo "=== [5/7] Backend Node bağımlılıkları kuruluyor ==="
sudo -u "$APP_USER" bash -lc "cd '$BASE_DIR/app/backend' && npm ci --omit=dev"

echo "=== [6/7] Python analiz sanal ortamı ve yapay zekâ paketleri kuruluyor ($MODE) ==="
if [[ ! -x "$BASE_DIR/venv/bin/python" ]]; then
  sudo -u "$APP_USER" python3 -m venv "$BASE_DIR/venv"
fi
sudo -u "$APP_USER" "$BASE_DIR/venv/bin/pip" install --upgrade pip
if [[ "$MODE" == "gpu" ]]; then
  sudo -u "$APP_USER" "$BASE_DIR/venv/bin/pip" install torch torchvision --index-url https://download.pytorch.org/whl/cu124
else
  sudo -u "$APP_USER" "$BASE_DIR/venv/bin/pip" install torch torchvision --index-url https://download.pytorch.org/whl/cpu
fi
sudo -u "$APP_USER" "$BASE_DIR/venv/bin/pip" install -r "$BASE_DIR/app/research/analysis/requirements.txt"

echo "=== [7/7] Yerel analiz modelleri indiriliyor ($BASE_DIR/models) ==="
if [[ "$MODE" == "gpu" ]]; then
  if ! command -v ollama >/dev/null 2>&1; then
    echo "-> Ollama kuruluyor (D04 Hayali Oyun VLM için)..."
    curl -fsSL https://ollama.com/install.sh | sh
  fi
  systemctl enable --now ollama || true
  echo "-> Ollama servisinin hazır olması bekleniyor..."
  OLLAMA_READY=0
  for _ in $(seq 1 15); do
    if curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
      OLLAMA_READY=1
      break
    fi
    sleep 2
  done
  if [[ "$OLLAMA_READY" -ne 1 ]]; then
    echo "[UYARI] Ollama 30 sn içinde yanıt vermedi; D04 VLM modeli sonradan 'ollama pull qwen2.5vl:3b' ile çekilebilir."
  fi
  sudo -u "$APP_USER" "$BASE_DIR/venv/bin/python" "$BASE_DIR/app/research/analysis/setup_local_models.py" \
    --download all --models-dir "$BASE_DIR/models" --print-env
else
  sudo -u "$APP_USER" "$BASE_DIR/venv/bin/python" "$BASE_DIR/app/research/analysis/setup_local_models.py" \
    --download core --models-dir "$BASE_DIR/models" --print-env
fi

if [[ ! -f "$BASE_DIR/app/backend/.env" ]]; then
  sudo -u "$APP_USER" cp "$BASE_DIR/app/backend/.env.example" "$BASE_DIR/app/backend/.env"
  if [[ "$MODE" == "cpu" ]]; then
    sed -i 's/^ANALYSIS_ASR_DEVICE=.*/ANALYSIS_ASR_DEVICE=cpu/' "$BASE_DIR/app/backend/.env"
    sed -i 's/^ANALYSIS_GAZE_DEVICE=.*/ANALYSIS_GAZE_DEVICE=off/' "$BASE_DIR/app/backend/.env"
    sed -i 's/^ANALYSIS_OBJECT_DEVICE=.*/ANALYSIS_OBJECT_DEVICE=off/' "$BASE_DIR/app/backend/.env"
    sed -i 's/^ANALYSIS_VLM_BACKEND=.*/ANALYSIS_VLM_BACKEND=off/' "$BASE_DIR/app/backend/.env"
  fi
  chmod 600 "$BASE_DIR/app/backend/.env"
fi

cp "$BASE_DIR/app/deployment/unified-server/norogelisim-api.service" /etc/systemd/system/norogelisim-api.service
systemctl daemon-reload

echo ""
echo "========================================================================="
echo " KURULUM TABANI TAMAMLANDI! ŞİMDİ SON 4 ADIMI YAPIN:"
echo "========================================================================="
echo " 1) Gizli anahtarları girin:  sudo -u $APP_USER nano $BASE_DIR/app/backend/.env"
echo "    (TEAM_ACCESS_KEY, GEMINI_API_KEY, FAL_KEY, VIDEO_ACCESS_TOKENS)"
echo " 2) Fal manifestini hazırlayın (video üretimi açıksa):"
echo "    sudo -u $APP_USER bash -lc 'cd $BASE_DIR/app/backend && npm run video:prepare'"
echo " 3) Sağlık denetimini çalıştırın:"
echo "    sudo -u $APP_USER bash -lc 'cd $BASE_DIR/app/backend && npm run server:check'"
echo " 4) Servisi ve HTTPS Caddy'yi başlatın:"
echo "    sudo cp $BASE_DIR/app/deployment/unified-server/Caddyfile /etc/caddy/Caddyfile"
echo "    sudo nano /etc/caddy/Caddyfile   # api.alanadiniz.com yerine alan adınızı yazın"
echo "    # UYARI: SSH portunuz 22 değilse (ör. TensorDock özel portu) 22/tcp yerine kendi SSH portunuzu yazın!"
echo "    sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw --force enable"
echo "    sudo systemctl enable --now norogelisim-api && sudo systemctl reload caddy"
echo "========================================================================="
