#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ ! -e .env && -z "${WD_DB_PASSWORD:-}" ]]; then
  password=$(openssl rand -hex 24)
  printf 'WD_DB_PASSWORD=%s\n' "$password" > .env
fi
docker compose up --wait --wait-timeout 480 --build
echo "WerkDialog AI    http://127.0.0.1:8040"
echo "Stoppen mit docker compose stop"
