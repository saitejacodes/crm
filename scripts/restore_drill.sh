#!/usr/bin/env bash
# Restore a backup into an EMPTY test database (a Neon branch), then print its counts and money total.
# Compare them with `python -m app.manage summary` on production. Do this once a month.
#
#   RESTORE_URL=postgresql://...(an empty Neon branch)  AGE_KEY_FILE=~/gym-backup-key.txt \
#     scripts/restore_drill.sh gym-2026-12-01.sql.gz.age
#
# It refuses to touch production (DATABASE_URL / DATABASE_URL_DIRECT) or any database that already has tables.
set -euo pipefail

file="${1:?give the backup file}"
target="${RESTORE_URL:?set RESTORE_URL to an empty test database, never production}"
key="${AGE_KEY_FILE:?set AGE_KEY_FILE to the private age key file}"
target="${target/postgresql+psycopg2:/postgresql:}"

host() { printf '%s' "$1" | sed -E 's#^[^@]*@##; s#[:/?].*##; s#-pooler##'; }
dbname() { printf '%s' "$1" | sed -E 's#^[^@]*@[^/]*/##; s#\?.*##'; }
for prod in "${DATABASE_URL:-}" "${DATABASE_URL_DIRECT:-}"; do
  if [ -n "$prod" ] && [ "$(host "$prod")" = "$(host "$target")" ] && [ "$(dbname "$prod")" = "$(dbname "$target")" ]; then
    echo "RESTORE_URL is the production database. Stopped; nothing was changed." >&2
    exit 1
  fi
done

tables=$(psql "$target" -tAc "select count(*) from information_schema.tables where table_schema = 'public'")
if [ "$tables" != "0" ]; then
  echo "The test database already has $tables tables. Use a new, empty branch. Nothing was changed." >&2
  exit 1
fi

age -d -i "$key" "$file" | gunzip | psql -v ON_ERROR_STOP=1 -q "$target"
echo "Restored. Counts in the restored copy:"
cd "$(dirname "$0")/../backend"
DATABASE_URL="$target" DATABASE_URL_DIRECT="" ${PYTHON:-python} -m app.manage summary
