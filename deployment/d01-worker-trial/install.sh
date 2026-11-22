#!/bin/sh
# Only run after deployment approval. No existing service is stopped or reconfigured.
set -eu
[ "$(id -u)" = 0 ] || { echo 'Run with sudo'; exit 1; }
: "${D01_CERT:?Set current public certificate file path}"
: "${D01_CERT_KEY:?Set matching private key file path}"
case "$D01_CERT$D01_CERT_KEY" in *[!a-zA-Z0-9_./-]*) echo 'Unsupported certificate path'; exit 1;; esac
base=/opt/norogelisim-d01-worker-trial
config=/etc/norogelisim-d01-worker-trial
[ ! -e "$base" ] && [ ! -e "$config" ] || { echo 'Trial already exists; stop and inspect'; exit 1; }
[ ! -e /etc/systemd/system/norogelisim-d01-worker-trial.service ] && [ ! -e /etc/systemd/system/norogelisim-d01-worker-trial-tls.service ] || { echo 'Trial unit exists; stop and inspect'; exit 1; }
[ -x /usr/bin/node ] && [ -x /usr/local/bin/norogelisim-d01-caddy ]
/usr/bin/node -e 'if(Number(process.versions.node.split(".")[0])<22)process.exit(1)'
if ss -Hlnt | awk '{print $4}' | grep -Eq ':(18086|18486)$'; then echo 'Trial port occupied'; exit 1; fi
openssl x509 -in "$D01_CERT" -noout -checkip 31.77.69.171 >/dev/null
openssl x509 -in "$D01_CERT" -noout -checkend 86400 >/dev/null
cert_pub=$(openssl x509 -in "$D01_CERT" -pubkey -noout | openssl pkey -pubin -outform DER | sha256sum)
key_pub=$(openssl pkey -in "$D01_CERT_KEY" -pubout -outform DER | sha256sum)
[ "$cert_pub" = "$key_pub" ] || { echo 'Certificate/key mismatch'; exit 1; }
cd "$(dirname "$0")/../.."
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
sed -e "s@/run/credentials/norogelisim-d01-worker-trial-tls.service/tls.crt@$D01_CERT@g" -e "s@/run/credentials/norogelisim-d01-worker-trial-tls.service/tls.key@$D01_CERT_KEY@g" deployment/d01-worker-trial/Caddyfile > "$tmp"
/usr/local/bin/norogelisim-d01-caddy validate --config "$tmp" --adapter caddyfile
mkdir -p "$base/app" "$config"
chmod 755 "$config"
cp -R backend research "$base/app/"
cd "$base/app/backend"
env -u NODE_OPTIONS npm ci --omit=dev --ignore-scripts --no-audit --no-fund
cd - >/dev/null
install -m 600 deployment/d01-worker-trial/api.env.example "$config/api.env"
umask 077
# Both keys remain in a root-only env file, never printed or passed in argv.
printf '\nTEAM_ACCESS_KEY=%s\nPILOT_D01_WORKER_KEY=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" >> "$config/api.env"
install -m 644 deployment/d01-worker-trial/Caddyfile "$config/Caddyfile"
install -m 644 deployment/d01-worker-trial/api.service /etc/systemd/system/norogelisim-d01-worker-trial.service
sed -e "s|@@CERT@@|$D01_CERT|g" -e "s|@@KEY@@|$D01_CERT_KEY|g" deployment/d01-worker-trial/tls.service > /etc/systemd/system/norogelisim-d01-worker-trial-tls.service
systemd-analyze verify /etc/systemd/system/norogelisim-d01-worker-trial.service /etc/systemd/system/norogelisim-d01-worker-trial-tls.service
systemctl daemon-reload
echo 'Installed only. Start commands are in README.md; no trial or existing service was started.'
