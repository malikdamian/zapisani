#!/bin/sh
# Brings back the files and the database from a backup: restore.sh [snapshot], default the latest.
# The database that was in use stays under another name until somebody deletes it.
set -eu
umask 077

snapshot=${1:-latest}
trap 'rm -f /backup/db.dump' EXIT

in_use=$(psql -d postgres -Atc \
  "SELECT count(*) FROM pg_stat_activity WHERE datname = '$PGDATABASE'")
if [ "$in_use" -ne 0 ]; then
  echo "The app still uses the database. First: docker compose stop web backend worker beat" >&2
  exit 1
fi

restic restore "$snapshot" --host zapisani --target /

dropdb --if-exists "${PGDATABASE}_restored"
createdb "${PGDATABASE}_restored"
pg_restore --exit-on-error --dbname="${PGDATABASE}_restored" /backup/db.dump

old="${PGDATABASE}_before_$(date -u +%Y%m%d%H%M%S)"
psql -d postgres -v ON_ERROR_STOP=1 --single-transaction \
  -c "ALTER DATABASE $PGDATABASE RENAME TO $old" \
  -c "ALTER DATABASE ${PGDATABASE}_restored RENAME TO $PGDATABASE"
echo "Restored. The previous database is now $old."
