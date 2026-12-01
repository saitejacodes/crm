#!/usr/bin/env bash
# Daily database backup: pg_dump -> gzip -> encrypted with age. Run by .github/workflows/backup.yml.
#
#   DATABASE_URL_DIRECT=postgresql://...  BACKUP_AGE_RECIPIENT=age1...  scripts/backup.sh [out-dir]
#
# Only the PUBLIC age key is needed here. The private key stays with Teja (offline), so a leaked backup
# file is unreadable. Prints the path of the file it wrote.
set -euo pipefail

url="${DATABASE_URL_DIRECT:?set DATABASE_URL_DIRECT (the direct, non-pooler address)}"
recipient="${BACKUP_AGE_RECIPIENT:?set BACKUP_AGE_RECIPIENT (the public age key, age1...)}"
out="${1:-.}"
url="${url/postgresql+psycopg2:/postgresql:}"   # pg_dump doesn't know the SQLAlchemy driver name

mkdir -p "$out"
tmp="$out/.in-progress"
trap 'rm -f "$tmp"' EXIT
pg_dump --no-owner --no-privileges "$url" | gzip -9 | age -r "$recipient" > "$tmp"

# a real dump of this app is far bigger; a tiny file means something went wrong
size=$(wc -c < "$tmp")
if [ "$size" -lt 2000 ]; then
  echo "Backup is only $size bytes. Not keeping it." >&2
  exit 1
fi
name="$out/gym-$(date -u +%F).sql.gz.age"
mv "$tmp" "$name"
trap - EXIT
echo "$name"
