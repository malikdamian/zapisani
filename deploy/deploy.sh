#!/usr/bin/env bash
# Puts the newest main on the server: backup, new images, migrations, restart.
set -euo pipefail
cd "$(dirname "$0")/.."

git pull --ff-only
RELEASE=$(git rev-parse --short HEAD) docker compose build --pull
docker compose run --rm backup backup.sh
docker compose up --detach --remove-orphans --wait
docker image prune --force
docker compose ps
