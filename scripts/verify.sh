#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON_BIN:-python}"
"$PYTHON_BIN" -m pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent
"$PYTHON_BIN" -m ruff check backend
"$PYTHON_BIN" -m ruff format --check backend
npm --prefix frontend test
npm --prefix frontend run build

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  created_production_env=0
  if [ ! -f .env.production ]; then
    cp .env.production.example .env.production
    created_production_env=1
  fi
  trap '[ "$created_production_env" -eq 0 ] || rm -f .env.production' EXIT
  docker compose -f docker-compose.prod.yml --env-file .env.production.example config >/dev/null
else
  printf '%s\n' 'warning: Docker unavailable; skipped production Compose validation.'
fi
