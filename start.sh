#!/bin/sh
set -eu

export PYTHONPATH="/app:/app/backend:/app/mcp-server"
export OUTBOUND_URL_ALLOWED_HOSTS='["127.0.0.1","localhost"]'
export NODE_OPTIONS="--max-old-space-size=256"

# Run canonical Alembic migration and idempotent synthetic seed
cd /app/backend
python -m alembic upgrade head
cd /app
python data/seed/seed_data.py

# Start TrueForge v0.188.0 harness on localhost:8790
SQLITE_PATH=/app/data/trueforge.db node /opt/trueforge/node_modules/@truefoundry/trueforge/dist/cli.js --port 8790 &

# Start custom procureai-mcp Streamable HTTP server on 127.0.0.1:8001
python /app/mcp-server/server.py &

sleep 1

# Serve FastAPI + built React SPA on $PORT
cd /app/backend
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
