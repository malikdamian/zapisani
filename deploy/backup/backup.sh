#!/bin/sh
# Sends the database and the uploaded files, encrypted, to the off-site storage.
set -eu
umask 077

mkdir -p /backup
trap 'rm -f /backup/db.dump' EXIT

# 10: there is no repository yet. Any other error (no network, a wrong password) stops here.
code=0
restic cat config > /dev/null || code=$?
if [ "$code" -eq 10 ]; then
  restic init
elif [ "$code" -ne 0 ]; then
  exit "$code"
fi

# Uncompressed, because restic compresses it itself and then stores only what changed.
# The database goes first: every file it names is then in the same backup.
pg_dump --format=custom --compress=none --file=/backup/db.dump
restic backup --host zapisani /backup/db.dump /media

# Removed clients must be gone from the backups after 30 days (docs/client-data-removal.md).
restic unlock
restic forget --group-by host --keep-within 30d --prune

# An outside service that alerts when this call does not come.
if [ -n "${BACKUP_PING_URL:-}" ]; then
  wget -q -O /dev/null "$BACKUP_PING_URL" || echo "The backup is done, but the ping failed."
fi
echo "Backup done."
