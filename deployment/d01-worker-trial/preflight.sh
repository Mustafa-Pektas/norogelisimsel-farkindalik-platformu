#!/bin/sh
# Read-only current host inspection. No env, private keys or service argv dumps.
set -eu
date -u
ss -Hlnt | awk '{print $4}'
systemctl --user is-active norogelisim-d01.service || true
sudo -n systemctl is-active norogelisim-d01-https.service || true
test -x /usr/bin/node && /usr/bin/node --version
test -x /usr/local/bin/norogelisim-d01-caddy && /usr/local/bin/norogelisim-d01-caddy version
if ss -Hlnt | awk '{print $4}' | grep -Eq ':(18086|18486)$'; then echo 'BLOCKED: candidate port occupied'; exit 1; fi
echo 'Candidate ports available at this instant; install.sh checks again.'
sudo -n ufw status
sudo -n find /var/lib/private/norogelisim-d01-https/caddy/certificates/acme-v02.api.letsencrypt.org-directory/31.77.69.171 -maxdepth 1 -type f -name '*.crt' -exec openssl x509 -in '{}' -noout -dates -ext subjectAltName \;
