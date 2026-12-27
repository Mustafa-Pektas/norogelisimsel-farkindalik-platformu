#!/usr/bin/env bash
# Lightning'deki sunucuda video üretimini (Fal.ai) açar. Analiz aynı adresle çalışmaya devam eder.
#   bash ~/uretim.sh ac      -> anahtarları sorar, üretimi açar, sunucuyu yeniden başlatır
#   bash ~/uretim.sh yenile  -> Fal fiyat bilgisini yeniler (24 saatte bir gerekir)
#   bash ~/uretim.sh kapat   -> üretimden önceki ayarlara döner; üretilen videolar silinmez
# Bu betik ücretli istek göndermez. Ücret, uygulamada bir üretim onaylanınca oluşur.
set -euo pipefail
umask 077

BASE="${BASE:-$HOME/norogelisim}"
BACKEND="$BASE/app/backend"
ENVF="$BACKEND/.env"
YEDEK="$BASE/env.uretim_oncesi"
export PATH="$BASE/node/bin:$PATH"

oku() { sed -n "s/^$1=//p" "$ENVF" | tail -1; }
ayarla() {
  { grep -v "^$1=" "$ENVF" || true; printf '%s=%s\n' "$1" "$2"; } > "$ENVF.yeni"
  mv "$ENVF.yeni" "$ENVF"
}

# Yapıştırırken karışan boşluk, tırnak ve görünmez karakterleri atar.
temizle() { printf '%s' "${1//[[:space:][:cntrl:]\"\']/}"; }

anahtar_dene() { # ad, başlık, adres, anahtar -> ücretsiz bir sorguyla dener
  local kod
  kod="$(printf '%s%s' "$2" "$4" | curl -s -o /dev/null -w '%{http_code}' -m 20 -H @- "$3" || true)"
  case "$kod" in
    200) echo "  $1 anahtarı geçerli." ;;
    000|"") echo "  $1 sunucusuna ulaşılamadı. Hiçbir ayar değişmedi, biraz sonra tekrar deneyin."; return 1 ;;
    *) echo "  $1 anahtarı kabul edilmedi (${#4} karakter alındı, HTTP $kod). Hiçbir ayar değişmedi."
       echo "  Anahtarı yeniden kopyalayın; Ctrl+V yerine Ctrl+Shift+V veya sağ tık ile yapıştırın."; return 1 ;;
  esac
}

fiyat_al() {
  # Hazırlık komutu .env.video.local da yazar; sunucu onu okumaz, denetimi yanıltmasın diye kaldırılır.
  local vardi=0 sonuc=0
  [ -e "$BACKEND/.env.video.local" ] && vardi=1
  (cd "$BACKEND" && node prepare_video_live.js > "$BASE/uretim_hazirlik.log" 2>&1) || sonuc=1
  [ "$vardi" = 1 ] || rm -f "$BACKEND/.env.video.local"
  [ "$sonuc" = 0 ] || { echo "Fal bilgisi alınamadı:"; tail -3 "$BASE/uretim_hazirlik.log"; }
  return "$sonuc"
}

yeniden_baslat() {
  pkill -f 'node server\.js' || true
  sleep 2
  bash ~/ac.sh
}

uretim_acik_mi() {
  local yanit
  yanit="$(printf 'Authorization: Bearer %s' "$(oku TEAM_ACCESS_KEY)" \
    | curl -sf -m 10 -H @- "http://localhost:$(oku PORT)/api/video-production/guided/config")" || return 1
  [[ "$yanit" == *'"liveEnabled":true'* ]]
}

geri_al() {
  [ -f "$YEDEK" ] || { echo "Yedek yok; değişiklik yapılmadı."; return 1; }
  cp "$YEDEK" "$ENVF" && rm -f "$YEDEK"
}

ac() {
  local fal gemini tavan ff fp
  ff="${FFMPEG:-$(command -v ffmpeg || true)}"; fp="${FFPROBE:-$(command -v ffprobe || true)}"
  [ -n "$ff" ] && [ -n "$fp" ] || { echo "ffmpeg bulunamadı; önce bash ~/ac.sh çalıştırın."; exit 1; }
  read -rsp "Fal anahtarı (yazarken görünmez): " fal; echo
  fal="$(temizle "$fal")"
  [ -n "$fal" ] || { echo "Fal anahtarı alınamadı; Ctrl+Shift+V veya sağ tık ile yapıştırın."; exit 1; }
  anahtar_dene Fal "Authorization: Key " "https://api.fal.ai/v1/models/pricing?endpoint_id=alibaba%2Fhappy-wan%2Fimage-to-video" "$fal" || exit 1
  read -rsp "Gemini anahtarı (yoksa Enter): " gemini; echo
  gemini="$(temizle "$gemini")"
  [ -z "$gemini" ] || anahtar_dene Gemini "x-goog-api-key: " "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1" "$gemini" || exit 1
  read -rp "Toplam harcama tavanı, dolar (1-100, tam sayı): " tavan
  [[ "$tavan" =~ ^[0-9]{1,3}$ ]] && ((10#$tavan >= 1 && 10#$tavan <= 100)) || { echo "Tavan 1 ile 100 arasında tam sayı olmalı."; exit 1; }

  [ -f "$YEDEK" ] || cp "$ENVF" "$YEDEK"
  mkdir -p "$BASE/video-production"
  ayarla FAL_KEY "$fal"
  ayarla VIDEO_PRODUCTION_ENABLED true
  ayarla VIDEO_PROVIDER fal
  ayarla VIDEO_EXTERNAL_NETWORK true
  ayarla VIDEO_SOURCE_TRANSPORT inline
  ayarla VIDEO_GUIDED_LIVE true
  ayarla VIDEO_MODEL happywan
  ayarla VIDEO_HAPPYWAN_RESOLUTION 480p
  ayarla VIDEO_FAL_ACCOUNT_ID norogelisim-lightning
  ayarla VIDEO_FAL_MANIFEST "$BASE/video-fal-manifest.json"
  ayarla VIDEO_PRODUCTION_DIR "$BASE/video-production"
  ayarla VIDEO_TOTAL_BUDGET_MINOR "$((10#$tavan * 100))"
  ayarla VIDEO_FFMPEG "$ff"
  ayarla VIDEO_FFPROBE "$fp"
  ayarla VIDEO_ASR_PYTHON "$(oku ANALYSIS_PYTHON)"
  ayarla VIDEO_ASR_MODEL "$(oku ANALYSIS_WHISPER_MODEL)"
  # Uygulamada tek anahtar yetsin: üretim de ekip anahtarını kabul eder.
  ayarla VIDEO_ACCESS_TOKENS "{\"ekip\":\"$(oku TEAM_ACCESS_KEY)\"}"
  if [ -n "$gemini" ]; then
    ayarla GEMINI_API_KEY "$gemini"
    ayarla SCENARIO_INPUT_MODEL gemini-3.5-flash-lite
    ayarla VIDEO_GUIDED_GEMINI_ENABLED true
    ayarla VIDEO_PROMPT_MODEL gemini-3-flash-preview
    ayarla VIDEO_PROMPT_FALLBACK_MODELS gemini-2.5-flash
    ayarla VIDEO_IMAGE_PROVIDER fal
  fi

  if fiyat_al && yeniden_baslat && uretim_acik_mi; then
    echo "ÜRETİM AÇIK. Tavan: $((10#$tavan)) dolar. Uygulamada aynı adres ve aynı ekip anahtarı geçerli."
  else
    echo "Üretim açılamadı; eski ayarlara dönülüyor."
    geri_al; yeniden_baslat; exit 1
  fi
}

[ -f "$ENVF" ] || { echo "Önce bash ~/lightning_kur.sh kur çalıştırın."; exit 1; }
case "${1:-}" in
  ac) ac ;;
  yenile) fiyat_al; yeniden_baslat; uretim_acik_mi && echo "Fiyat bilgisi yenilendi, üretim açık." ;;
  kapat) geri_al; yeniden_baslat; echo "Üretim kapatıldı; analiz çalışıyor." ;;
  *) echo "Kullanım: bash $0 ac | yenile | kapat"; exit 1 ;;
esac
