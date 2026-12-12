# Deployment Guide

## Option A — Render Free Tier (default `render.yaml`, ephemeral)

1. Push the repo to GitHub -> Render -> **New -> Blueprint** -> select the repo (`render.yaml` uses `plan: free`).
2. The Blueprint sets:
   - `JWT_SECRET_KEY`, `MCP_AUTH_TOKEN`, `DEMO_*_PASSWORD` -> **auto-generated** secrets.
   - `ALLOW_DEMO_USERS=true` and `ENFORCE_SEPARATION_OF_DUTIES=true`.
3. In the Render dashboard set **`TRUEFORGE_MODEL_API_KEY`** (marked `sync: false`, never committed) and, if you change provider, `TRUEFORGE_MODEL_PROVIDER` (or configure it later in the UI **Settings** page as Admin).
4. Open *Environment* to read `DEMO_ADMIN_PASSWORD`, `DEMO_OFFICER_PASSWORD`, `DEMO_VIEWER_PASSWORD`; log in as `admin@procureai.demo` etc.
5. Health: `GET /healthz` (also wired as the Docker `HEALTHCHECK`).

Limits of the free plan: no persistent disk, so SQLite, uploaded quotations, and generated reports are rebuilt idempotently from `seed_data.py` on every restart/redeploy (users, approvals, and POs created during a session do not survive restarts). Free instances cold-start after inactivity and share 512 MB RAM across Node (TrueForge, capped at 256 MB heap), `procureai-mcp`, and `uvicorn`.

## Option B — Render with persistent disk (`render.starter.yaml`, paid Starter plan)

Rename `render.starter.yaml` to `render.yaml` before creating the Blueprint if you want a 1 GB persistent disk at `/var/data` (`DATABASE_URL`, `UPLOAD_DIR`, `REPORTS_DIR`, `TRUEFORGE_SQLITE_PATH`), so users, approvals, POs, audit logs, uploaded quotations, PDF reports, and TrueForge sessions survive restarts and redeploys.

Boot sequence (`start.sh`): `alembic upgrade head` -> idempotent synthetic seed -> TrueForge (:8790) -> procureai-mcp (:8001, bearer auth) -> waits for both ports -> uvicorn on `$PORT`. Restarting is safe: migrations and seed are idempotent and never delete user data.

## Option C — local

See README *Quick Start* (4 terminals) or `docker compose up`.

## Verifying after deploy

1. Open `https://<your-service>.onrender.com/healthz` -> `{"status": "ok"}`.
2. Log in using `DEMO_OFFICER_PASSWORD` from Render *Environment*, create a request, run agents, and prepare an approval.
