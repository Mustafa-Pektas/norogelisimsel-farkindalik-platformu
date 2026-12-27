#!/usr/bin/env bash
# Nörogelişim - Lightning AI Studio kurulumu ve başlatma
#   bash ~/lightning_kur.sh kur       -> ücretsiz (CPU) makinede bir kez
#   bash ~/lightning_kur.sh vlm       -> Ollama ve görüntü-dil modelini kurar (bir kez)
#   bash ~/lightning_kur.sh baslat    -> sunucuyu 18088 portunda açar (normalde ac.sh çağırır)
#   bash ~/lightning_kur.sh gpu-test  -> GPU makineye geçince denetler
# Video üretimi kapalıdır: fal anahtarı gerekmez, üretim harcaması oluşmaz.
set -euo pipefail

BASE="${BASE:-$HOME/norogelisim}"
APP="$BASE/app"
MODELS="$BASE/models"
PY="$(command -v python || command -v python3)"
REPO="https://github.com/Mustafa-Pektas/norogelisimsel-farkindalik-platformu.git"
BRANCH="${BRANCH:-main}"
export PATH="$BASE/node/bin:$PATH" OLLAMA_MODELS="$BASE/ollama_models"

sistem_paketleri() {
  # Studio yeniden başlayınca apt paketleri kaybolabilir; eksikse tekrar kurar.
  if ! command -v ffmpeg >/dev/null || ! fc-list 2>/dev/null | grep -qi dejavu \
    || ! ldconfig -p | grep 'libGLESv2.so.2' >/dev/null || ! ldconfig -p | grep 'libEGL.so.1' >/dev/null; then
    sudo apt-get update -qq
    sudo apt-get install -y -qq ffmpeg fonts-dejavu-core fontconfig libgl1 libgles2 libegl1 xz-utils
  fi
}

kur() {
  mkdir -p "$BASE" "$MODELS" "$BASE/tmp-analysis"
  sistem_paketleri

  if [[ ! -x "$BASE/node/bin/node" ]]; then
    local url="https://nodejs.org/dist/latest-v24.x" dosya
    curl -fsSL "$url/SHASUMS256.txt" -o "$BASE/node.sums"
    dosya="$(awk '/linux-x64\.tar\.xz$/{print $2}' "$BASE/node.sums")"
    curl -fsSL "$url/$dosya" -o "$BASE/$dosya"
    (cd "$BASE" && grep " $dosya\$" node.sums | sha256sum -c -)
    mkdir -p "$BASE/node"
    tar -xJf "$BASE/$dosya" -C "$BASE/node" --strip-components=1
    rm -f "$BASE/$dosya" "$BASE/node.sums"
  fi

  if [[ -d "$APP/.git" ]]; then
    git -C "$APP" pull --ff-only origin "$BRANCH"
  else
    git clone --depth 1 --branch "$BRANCH" "$REPO" "$APP"
  fi
  (cd "$APP/backend" && npm ci --omit=dev)

  # Studio'nun hazır torch'u varsa korunur.
  "$PY" -c 'import torch, torchvision' 2>/dev/null || \
    "$PY" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
  "$PY" -m pip install -r "$APP/research/analysis/requirements.txt"

  local grup
  for grup in core page gdino repnet; do
    "$PY" "$APP/research/analysis/setup_local_models.py" --download "$grup" --models-dir "$MODELS" \
      || echo "[UYARI] $grup indirilemedi; kurulum onsuz devam ediyor"
  done

  if [[ ! -f "$APP/backend/.env" ]]; then
    umask 077
    cat > "$APP/backend/.env" <<EOF
PORT=18088
HOST=0.0.0.0
BACKEND_MODE=deployment
TEAM_ACCESS_KEY=$(openssl rand -hex 24)
GEMINI_API_KEY=
ANALYSIS_SUMMARY_MODE=deterministic
AUTONOMOUS_ANALYSIS_ENABLED=true
ANALYSIS_PYTHON=$PY
NOROGELISIM_MODELS=$MODELS
HF_HOME=$MODELS/hf_cache
ANALYSIS_FACE_MODEL=$MODELS/face_landmarker.task
ANALYSIS_POSE_MODEL=$MODELS/pose_landmarker_lite.task
ANALYSIS_HAND_MODEL=$MODELS/hand_landmarker.task
ANALYSIS_WHISPER_MODEL=$MODELS/d01_faster_whisper_small
REPNET360_WEIGHTS=$MODELS/6DRepNet360_Full-Rotation_300W_LP+Panoptic.pth
ANALYSIS_ASR_DEVICE=cpu
ANALYSIS_GAZE_DEVICE=auto
ANALYSIS_OBJECT_DEVICE=auto
ANALYSIS_VLM_BACKEND=off
ANALYSIS_POSE_BACKEND=mediapipe
ANALYSIS_WORK_ROOT=$BASE/tmp-analysis
VIDEO_PRODUCTION_ENABLED=false
PILOT_D01_ENABLED=false
EOF
  fi
  echo "KURULUM TAMAM. Şimdi: bash $0 vlm, ardından bash ~/ac.sh kur"
  echo "Uygulamaya girilecek anahtar $APP/backend/.env içindeki TEAM_ACCESS_KEY satırında."
}

ollama_ac() {
  curl -sf -m 3 http://127.0.0.1:11434/ >/dev/null && return 0
  nohup setsid "$BASE/ollama/bin/ollama" serve > "$HOME/ollama.log" 2>&1 < /dev/null &
  local i
  for i in $(seq 30); do curl -sf -m 3 http://127.0.0.1:11434/ >/dev/null && return 0; sleep 1; done
  echo "[UYARI] Ollama acilmadi:"; tail -5 "$HOME/ollama.log"; return 1
}

vlm() {
  # Görüntü-dil modeli: D04 için şart, D06-D10 için doğrulayıcı.
  if [[ ! -x "$BASE/ollama/bin/ollama" ]]; then
    command -v zstd >/dev/null || { sudo apt-get update -qq; sudo apt-get install -y -qq zstd; }
    mkdir -p "$BASE/ollama"
    curl -fL https://ollama.com/download/ollama-linux-amd64.tar.zst -o "$BASE/ollama.tar.zst"
    tar -I zstd -xf "$BASE/ollama.tar.zst" -C "$BASE/ollama"
    rm -f "$BASE/ollama.tar.zst"
  fi
  ollama_ac
  "$BASE/ollama/bin/ollama" pull "${1:-qwen2.5vl:3b}"
  "$BASE/ollama/bin/ollama" list
  sed -i 's/^ANALYSIS_VLM_BACKEND=.*/ANALYSIS_VLM_BACKEND=auto/' "$APP/backend/.env"
  # CPU'da çok yavaş; GPU'lu makinede "baslat" kendisi açar.
  command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1 || pkill -x ollama || true
  echo "VLM TAMAM"
}

baslat() {
  sistem_paketleri
  if [[ -x "$BASE/ollama/bin/ollama" ]] && command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
    ollama_ac || true
  fi
  cd "$APP/backend"
  exec node server.js
}

gpu_test() {
  nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
  # Windows'ta görülen cuDNN çakışmasının burada olup olmadığını iki sırayla dener.
  local sira
  for sira in "torch, ctranslate2" "ctranslate2, torch"; do
    echo "== import $sira"
    "$PY" -c "import $sira; x=torch.randn(1,3,64,64).cuda(); torch.nn.Conv2d(3,8,3).cuda()(x); torch.cuda.synchronize(); print('CALISTI')" \
      || echo "COKTU: bu sirayla analiz calismaz"
  done
  (cd "$APP" && "$PY" research/analysis/setup_local_models.py --check --models-dir "$MODELS") || true
  (cd "$APP/backend" && npm run server:check) || true
}

case "${1:-}" in
  kur) kur ;;
  baslat) baslat ;;
  gpu-test) gpu_test ;;
  vlm) vlm "${2:-}" ;;
  *) echo "Kullanim: bash $0 kur | vlm | baslat | gpu-test"; exit 1 ;;
esac
