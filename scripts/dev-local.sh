#!/usr/bin/env bash
set -euo pipefail

SESSION="lexical-dev"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON_BIN="$ROOT/.venv/bin/python"
elif [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PYTHON_BIN="$ROOT/.venv/Scripts/python.exe"
else
  PYTHON_BIN=""
fi

SERVERS=(
  "api|\"$PYTHON_BIN\" -m uvicorn app.main:app --reload --app-dir backend"
  "worker|PYTHONPATH=backend \"$PYTHON_BIN\" -m app.workers.ingestion"
  "web|npm --prefix frontend run dev"
)
PORTS=("postgres:5432" "api:8000" "minio:9000" "minio-console:9001" "web:5173")

die() { printf 'error: %s\n' "$*" >&2; exit 1; }
ok() { printf 'ok: %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*"; }
port_up() { (echo >/dev/tcp/127.0.0.1/"$1") >/dev/null 2>&1; }

preflight_base() {
  [ -n "$PYTHON_BIN" ] || die "Python environment missing. Create .venv and install -e './backend[dev]'."
  [ -f "$ROOT/.env" ] || die ".env missing. Copy .env.example to .env and review it."
  command -v docker >/dev/null 2>&1 || die "Docker not found. Install and start Docker Desktop."
  docker info >/dev/null 2>&1 || die "Docker daemon is not running. Start Docker Desktop."
}

preflight_up() {
  preflight_base
  command -v tmux >/dev/null 2>&1 || die "tmux not found. Install tmux in WSL/Linux/macOS."
  command -v npm >/dev/null 2>&1 || die "npm not found. Install Node.js 22."
  [ -d "$ROOT/frontend/node_modules" ] || die "Frontend dependencies missing. Run: npm --prefix frontend ci"
}

ensure_infra() {
  (cd "$ROOT" && docker compose up -d postgres minio minio-init)
}

start_window() {
  local name="$1" command="$2"
  if tmux list-windows -t "$SESSION" -F '#{window_name}' 2>/dev/null | grep -qx "$name"; then
    warn "window '$name' already exists; leaving it running"
    return
  fi
  tmux new-window -t "$SESSION" -n "$name" -c "$ROOT"
  tmux send-keys -t "$SESSION:$name" "$command" C-m
}

show_ports() {
  for entry in "${PORTS[@]}"; do
    local name="${entry%%:*}" port="${entry##*:}"
    if port_up "$port"; then printf 'up   %-14s :%s\n' "$name" "$port"
    else printf 'down %-14s :%s\n' "$name" "$port"; fi
  done
}

cmd_up() {
  preflight_up
  ensure_infra
  tmux has-session -t "$SESSION" 2>/dev/null || tmux new-session -d -s "$SESSION" -n _bootstrap -c "$ROOT"
  for server in "${SERVERS[@]}"; do start_window "${server%%|*}" "${server#*|}"; done
  tmux kill-window -t "$SESSION:_bootstrap" 2>/dev/null || true
  ok "stack starting: app http://127.0.0.1:5173, API http://127.0.0.1:8000"
  show_ports
}

cmd_status() {
  if command -v tmux >/dev/null 2>&1 && tmux has-session -t "$SESSION" 2>/dev/null; then
    tmux list-windows -t "$SESSION" -F '#{window_index}: #{window_name}'
  else
    warn "tmux session '$SESSION' is not running"
  fi
  show_ports
}

cmd_logs() {
  command -v tmux >/dev/null 2>&1 || die "tmux not found"
  tmux has-session -t "$SESSION" 2>/dev/null || die "session '$SESSION' is not running"
  tmux capture-pane -p -S -400 -t "$SESSION:${1:?usage: logs <api|worker|web>}"
}

cmd_restart() {
  command -v tmux >/dev/null 2>&1 || die "tmux not found"
  local name="${1:?usage: restart <api|worker|web>}"
  for server in "${SERVERS[@]}"; do
    if [ "${server%%|*}" = "$name" ]; then
      tmux kill-window -t "$SESSION:$name" 2>/dev/null || true
      start_window "$name" "${server#*|}"
      ok "restarted $name"
      return
    fi
  done
  die "unknown service '$name'"
}

cmd_down() {
  if command -v tmux >/dev/null 2>&1; then
    tmux kill-session -t "$SESSION" 2>/dev/null && ok "development servers stopped" || warn "no tmux session '$SESSION'"
  fi
  if [ "${1:-}" = "--all" ]; then
    (cd "$ROOT" && docker compose stop postgres minio)
    ok "infrastructure stopped; volumes preserved"
  fi
}

cmd_migrate() {
  preflight_base
  ensure_infra
  (cd "$ROOT" && "$PYTHON_BIN" -m alembic -c backend/alembic.ini upgrade head)
  ok "database migrated"
}

case "${1:-up}" in
  up) cmd_up ;;
  down) cmd_down "${2:-}" ;;
  status) cmd_status ;;
  logs) cmd_logs "${2:-}" ;;
  restart) cmd_restart "${2:-}" ;;
  attach) command -v tmux >/dev/null 2>&1 || die "tmux not found"; tmux attach -t "$SESSION" ;;
  migrate) cmd_migrate ;;
  help|-h|--help) printf '%s\n' 'usage: scripts/dev-local.sh up|down [--all]|status|logs <name>|restart <name>|attach|migrate' ;;
  *) die "unknown command '$1'" ;;
esac
