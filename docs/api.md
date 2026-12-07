# ProcureAI REST API Reference

Base URL: `http://localhost:8000` (OpenAPI Swagger UI available at `/docs`).

## Authentication
- `POST /api/auth/register` — Register user (`Admin`, `Procurement Officer`, `Viewer`).
- `POST /api/auth/login` — Authenticate and receive Bearer JWT token.
- `GET /api/auth/me` — Get current authenticated user.

## Purchase Requests & Execution
- `POST /api/requests/parse-nl` — Extract structured requirements from natural language.
- `POST /api/requests` — Create a purchase request (Officer/Admin). Returns HTTP `422` if mandatory fields are missing.
- `GET /api/requests` — List all purchase requests.
- `GET /api/requests/{request_id}` — Get a specific purchase request.
- `POST /api/requests/{request_id}/execute` — Launch TrueForge Procurement Orchestrator (`AgentRun`).

## Agent Monitor & TrueForge Settings
- `GET /api/agents/runs` — List all agent runs.
- `GET /api/agents/runs/{run_id}` — Get run details.
- `GET /api/agents/runs/{run_id}/events` — Get persisted TrueForge & MCP event timeline.
- `GET /api/agents/runs/{run_id}/stream` — Live Server-Sent Events (SSE) stream of execution events.
- `GET /api/settings/trueforge` — Inspect TrueForge server, MCP connector, and model readiness.
- `POST /api/settings/trueforge` — Configure model provider and sync `procureai-mcp` + `procureai-orchestrator` (Admin only).

## Vendors & Quotations
- `GET /api/vendors`, `GET /api/vendors/{vendor_id}`, `POST /api/vendors`, `PUT /api/vendors/{vendor_id}`
- `POST /api/quotations/upload` — Upload `.pdf`, `.xlsx`, or `.csv` quotation (max 10 MB, SHA-256 hashed, parsed & sanitized).
- `GET /api/quotations`, `GET /api/quotations/{quotation_id}`, `GET /api/documents`

## Evaluations, Approvals, Purchase Orders & Reports
- `GET /api/evaluations/{request_id}`, `POST /api/evaluations/{request_id}/generate`
- `GET /api/approvals/pending`, `GET /api/approvals`, `POST /api/approvals/prepare/{request_id}`, `POST /api/approvals/{approval_id}/respond`, `POST /api/approvals/{approval_id}/retry-resume`
- `GET /api/purchase-orders`, `GET /api/purchase-orders/{order_id}`
- `GET /api/reports/{request_id}`, `GET /api/reports/{request_id}/pdf`
- `GET /api/dashboard/summary`, `GET /api/audit-logs`, `POST /api/demo/reset`, `GET /healthz`
