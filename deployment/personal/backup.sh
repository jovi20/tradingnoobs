#!/bin/bash
set -euo pipefail
umask 077
cd /opt/tradingnoobs
mkdir -p backups
tmp=$(mktemp backups/.pending.XXXXXXXX)
trap 'rm -f "$tmp"' EXIT
docker exec -u postgres tn-personal-db-1 pg_dump -Fc journal |
  openssl cms -encrypt -binary -aes-256-gcm -outform DER -out "$tmp" backup-cert.pem
test -s "$tmp"
mv "$tmp" "backups/journal-$(date -u +%Y%m%dT%H%M%SZ).cms"
find backups -maxdepth 1 -type f -name 'journal-*.cms' -mtime +13 -delete
