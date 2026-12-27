#!/usr/bin/env bash
# Lightning Studio'da analiz sunucusunu ve ngrok bağlantısını birlikte açar.
#   bash ~/ac.sh kur  -> bir kez: sabit ngrok adresini ve otomatik başlatmayı ayarlar
#   bash ~/ac.sh      -> sunucuyu ve bağlantıyı arka planda açar (terminal kapansa da çalışır)
cd ~
BASE=~/norogelisim
NG="$BASE/ngrok"
ALAN="$BASE/ngrok_alan.txt"
saglik() { curl -sf -m 5 http://localhost:18088/health >/dev/null; }

if [ "${1:-}" = "kur" ]; then
  read -rsp "ngrok authtoken (yazarken görünmez): " TOKEN; echo
  read -rp "ngrok alan adı (örnek: abc-def.ngrok-free.dev): " AD
  AD="${AD#https://}"; AD="${AD%%/*}"
  [ -n "$TOKEN" ] && [ -n "$AD" ] || { echo "İkisi de gerekli."; exit 1; }
  if [ ! -x "$NG" ]; then
    curl -fsSL https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz -o "$BASE/ngrok.tgz" \
      && tar -xzf "$BASE/ngrok.tgz" -C "$BASE" ngrok && rm -f "$BASE/ngrok.tgz" || { echo "ngrok indirilemedi"; exit 1; }
  fi
  "$NG" config add-authtoken "$TOKEN" >/dev/null || { echo "authtoken kaydedilemedi"; exit 1; }
  echo "$AD" > "$ALAN"
  mkdir -p ~/.lightning_studio
  grep -qs 'ac.sh' ~/.lightning_studio/on_start.sh \
    || printf '\nbash ~/ac.sh > ~/acilis.log 2>&1 &\n' >> ~/.lightning_studio/on_start.sh
  pkill -x ngrok; sleep 1
fi
[ -s "$ALAN" ] || { echo "Önce bir kez şunu çalıştırın: bash ~/ac.sh kur"; exit 1; }

# Otomatik açılış ile elle çalıştırma çakışmasın: ikincisi birinciyi bekler.
exec 9>/tmp/ac.lock
flock -w 300 9 || { echo "Başka bir ac.sh hâlâ çalışıyor"; exit 1; }

if ! saglik; then
  export PATH="$BASE/node/bin:$PATH"
  # Studio yeniden açılınca node_modules silinebiliyor.
  [ -d "$BASE/app/backend/node_modules/express" ] || (cd "$BASE/app/backend" && npm ci --omit=dev) || exit 1
  python -c 'import torch, mediapipe, faster_whisper, transformers' || echo "UYARI: Python paketleri eksik; analiz çalışmaz"
  nohup setsid bash ~/lightning_kur.sh baslat > ~/sunucu.log 2>&1 < /dev/null 9>&- &
  for i in $(seq 90); do saglik && break; sleep 2; done
fi
saglik || { echo "SUNUCU AÇILMADI:"; tail -20 ~/sunucu.log; exit 1; }

ADRES="https://$(cat "$ALAN")"
pgrep -x ngrok >/dev/null || nohup setsid "$NG" http 18088 --url="$ADRES" --log=stdout > ~/tunel.log 2>&1 < /dev/null 9>&- &
for i in $(seq 20); do
  curl -sf -m 10 "$ADRES/health" 2>/dev/null | grep -q online && { echo "HAZIR: $ADRES"; exit 0; }
  sleep 2
done
echo "TÜNEL AÇILMADI:"; tail -20 ~/tunel.log; exit 1
