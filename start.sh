#!/bin/sh
set -eu

export PYTHONPATH="/app:/app/backend:/app/mcp-server"
export OUTBOUND_URL_ALLOWED_HOSTS='["127.0.0.1","localhost"]'
export NODE_OPTIONS="--max-old-space-size=256"

# Persistent state: on Render with a disk, DATABASE_URL / UPLOAD_DIR / REPORTS_DIR /
# TRUEFORGE_SQLITE_PATH point at the mounted disk (/var/data). Without a disk the defaults
# below are ephemeral and are rebuilt (idempotently) on every boot.
TRUEFORGE_SQLITE_PATH="${TRUEFORGE_SQLITE_PATH:-/app/data/trueforge.db}"
mkdir -p "$(dirname "$TRUEFORGE_SQLITE_PATH")"
[ -n "${UPLOAD_DIR:-}" ] && mkdir -p "$UPLOAD_DIR"
[ -n "${REPORTS_DIR:-}" ] && mkdir -p "$REPORTS_DIR"

wait_for_port() {
  # usage: wait_for_port <port> <name> <seconds>
  i=0
  while [ "$i" -lt "$3" ]; do
    if python - "$1" <<'PY' 2>/dev/null
import socket, sys
s = socket.socket(); s.settimeout(1)
try:
    s.connect(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
PY
    then
      echo "[start] $2 is accepting connections on :$1"
      return 0
    fi
    i=$((i + 1)); sleep 1
  done
  echo "[start] WARNING: $2 did not open :$1 within $3s (continuing; API /healthz reports status)" >&2
  return 0
}

# Migrations + idempotent synthetic seed (no demo accounts unless ALLOW_DEMO_USERS=true)
cd /app/backend
python -m alembic upgrade head
cd /app
python data/seed/seed_data.py

# TrueForge harness (localhost only)
SQLITE_PATH="$TRUEFORGE_SQLITE_PATH" node /opt/trueforge/node_modules/@truefoundry/trueforge/dist/cli.js --port 8790 &
# procureai-mcp (localhost only; bearer auth enforced when MCP_AUTH_TOKEN is set)
python /app/mcp-server/server.py &

wait_for_port 8790 "TrueForge" 60
wait_for_port 8001 "procureai-mcp" 30

cd /app/backend
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
