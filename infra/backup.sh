#!/usr/bin/env bash
# Nightly encrypted backup of the database and uploaded files.
# Cron (as the deploy user):  15 2 * * *  cd /srv/loan-prep && ./infra/backup.sh >> backups/backup.log 2>&1
# Needs BACKUP_PASSPHRASE in .env. Copy the backups/ folder offsite (for example with rclone to
# Cloudflare R2 or Oracle Object Storage). Keeps the last 14 locally.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
: "${BACKUP_PASSPHRASE:?set BACKUP_PASSPHRASE in .env}"

mkdir -p backups
stamp=$(date +%Y%m%d-%H%M%S)
out="backups/loan-prep-$stamp.tar.gz.enc"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
docker compose exec -T db pg_dump -U "${POSTGRES_USER:-underwrite}" -Fc "${POSTGRES_DB:-underwrite}" > "$tmp/db.dump"
docker compose exec -T api tar -C /data -cf - files > "$tmp/files.tar"
tar -C "$tmp" -czf - db.dump files.tar |
  openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_PASSPHRASE -out "$out"

ls -1t backups/loan-prep-*.enc | tail -n +15 | xargs -r rm --
echo "$(date -Is) wrote $out ($(du -h "$out" | cut -f1))"

# Restore: openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in FILE | tar -xzf -
#          then pg_restore -U ... -d ... --clean db.dump, and untar files.tar into the appdata volume.
