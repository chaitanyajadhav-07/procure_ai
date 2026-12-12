# ProcureAI — Autonomous Procurement & Vendor Intelligence Agent

> **From Purchase Request to Purchase Decision — Autonomously, Intelligently, and Safely.**

ProcureAI is an end-to-end enterprise procurement intelligence platform built with **TrueForge (`v0.188.0`)**, **FastAPI**, **SQLAlchemy / SQLite**, a custom **Model Context Protocol (`procureai-mcp`)** server, and a **React + TypeScript + Tailwind CSS** dashboard.

> **Demo Data Notice:** All seeded vendors, products, quotations, and historical procurement records are synthetic demonstration data (`is_demo_data=true`). They must never be treated as verified real-world supplier information.

---

## Key Capabilities
- **Multi-Agent Architecture on TrueForge**: Procurement Orchestrator coordinating Requirement Analyzer, Vendor Discovery, Quotation Intelligence, Vendor Evaluation, Supplier Risk, and Reporting agents via TrueForge `DynamicSubAgentsConfig`.
- **Custom MCP Server (`procureai-mcp`)**: 14 Streamable-HTTP MCP tools (`search_vendors`, `get_vendor_details`, `get_vendor_history`, `list_quotations`, `extract_quotation`, `calculate_vendor_score`, `generate_comparison`, `get_purchase_request`, `get_procurement_memory`, `create_purchase_order`, `update_procurement_status`, `send_purchase_order`, `generate_procurement_report`, `notify_procurement_officer`).
- **Genuine Tool Approval Gating & Recovery**: TrueForge pauses execution (`tool.approval_required` + `turn.update: paused`) at `create_purchase_order`, `update_procurement_status`, and `send_purchase_order`. Approvals bind to exact `request_id`, `vendor_id`, `quotation_id`, `evaluation_id`, and `evaluation_version`, use atomic conditional DB updates (`409` on double decision/expiry), enforce a 13-point PO guard inside `procureai-mcp` + unique DB constraints, and support `retry-resume` recovery.
- **Deterministic Sandboxed Arithmetic & No Silent Tax Defaults**: Financial totals, GST/tax, shipping, weighted vendor scoring (`0.35 Spec + 0.30 Cost + 0.20 Delivery + 0.15 Reliability`), and budget checks execute inside an isolated `python -I -S` subprocess (`backend/app/services/sandbox_executor.py`)—never relying on LLM arithmetic and never assuming 18% GST when `tax_rate` is missing.
- **Document Intelligence & Prompt-Injection Defense**: Extracts PDF (`pdfplumber`), Excel (`openpyxl`), and CSV (`pandas`) quotations with magic-byte/MIME validation, SHA-256 duplicate rejection (`409`), quantity mismatch checks, and prompt-injection quarantine.
- **High-Risk Exclusion & Relevance-Scored Memory**: High-risk suppliers are automatically excluded from recommendation (`requires_human_escalation`), and `memory_service.py` scores historical vendor records by category, quantity similarity, and recency.
- **Alembic Migrations & Safe Demo Reset**: Versioned schema migrations (`backend/alembic/versions/0001_procureai_schema.py`) and non-destructive `POST /api/demo/reset` preserving non-demo user requests and user accounts.
- **ReportLab PDF Export**: Generates downloadable audit-ready procurement intelligence reports with audit trails.

---

## Architecture Overview

```
USER (React + Vite + Tailwind)
  │
  ▼
FASTAPI BACKEND (Auth/RBAC, REST API, SSE Monitor, SQLAlchemy ORM)
  │
  ▼
TRUEFORGE AGENT HARNESS (v0.188.0 — Sessions, Sub-agents, Context Compaction, Tool Approval)
  │
  ▼
CUSTOM PROCUREAI MCP SERVER (Streamable HTTP — procureai-mcp)
  │
  ▼
SQLITE DATABASE (12 Tables) & DOCUMENT/REPORT STORAGE
```

See detailed documentation in:
- [docs/architecture.md](docs/architecture.md)
- [docs/TRUEFORGE_CAPABILITY_MATRIX.md](docs/TRUEFORGE_CAPABILITY_MATRIX.md)
- [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md)
- [docs/FAILURE_HANDLING.md](docs/FAILURE_HANDLING.md)
- [docs/HACKATHON_DEMO_SCRIPT.md](docs/HACKATHON_DEMO_SCRIPT.md)
- [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md)
- [docs/workflow.md](docs/workflow.md)
- [docs/database.md](docs/database.md)
- [docs/trueforge-integration.md](docs/trueforge-integration.md)
- [docs/api.md](docs/api.md)
- [docs/demo-guide.md](docs/demo-guide.md)
- [docs/AGENT_CARD.md](docs/AGENT_CARD.md)

---

## Quick Start

### 1. Configure Environment
```bash
cp .env.example .env
# Set TRUEFORGE_MODEL_PROVIDER and TRUEFORGE_MODEL_API_KEY (or configure in the UI Settings page)
```

### 2. Install Backend, Run Alembic Migration & Seed Synthetic Data
```bash
python -m pip install -r backend/requirements.txt
cd backend
python -m alembic upgrade head
cd ..
python data/seed/seed_data.py
```

> **Upgrading Existing Databases:** `cd backend && python -m alembic upgrade head` safely skips existing tables and applies only missing security/integrity columns without deleting existing user data. For a clean rollback of schema revision `0001_procureai_schema` in dev/test, run `python -m alembic downgrade base`.

### 3. Start Services (4 Terminals)

**Terminal 1 — TrueForge Harness Server (`v0.188.0`):**
```bash
# PowerShell:
$env:OUTBOUND_URL_ALLOWED_HOSTS='["127.0.0.1","localhost"]'
npx @truefoundry/trueforge@0.188.0 --port 8790
```

**Terminal 2 — Custom `procureai-mcp` Streamable HTTP Server:**
```bash
python mcp-server/server.py
```

**Terminal 3 — FastAPI Backend:**
```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

**Terminal 4 — React Frontend:**
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## Accounts & Demo Credentials

Public sign-up creates **read-only Viewer** accounts only. An Admin promotes users to *Procurement Officer* / *Admin* in **Settings → User & Role Management** (or `PATCH /api/auth/users/{id}/role`).

**Local development** (`APP_ENV=development`, the default) seeds three synthetic accounts:

| Role | Email | Password | Capabilities |
|---|---|---|---|
| **Admin** | `admin@procureai.demo` | `Admin@123` | Full access: TrueForge settings, user/role management, approvals |
| **Procurement Officer** | `officer@procureai.demo` | `Officer@123` | Create requests, run agents, upload quotations, approve/reject (not their own requests when separation of duties is on) |
| **Viewer** | `viewer@procureai.demo` | `Viewer@123` | Read-only audit access |

**Production** (`APP_ENV=production`) creates **no** demo accounts by default. To get demo logins on a deployed instance set `ALLOW_DEMO_USERS=true` *and* `DEMO_ADMIN_PASSWORD`, `DEMO_OFFICER_PASSWORD`, `DEMO_VIEWER_PASSWORD`; the app refuses to start otherwise. The Render Blueprint generates these passwords for you: read them in the Render dashboard under *Environment*. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## Running Automated Tests
```bash
# Backend: 32 tests (RBAC/API/scoring, access-control hardening, MCP/13-point PO guard,
# real TrueForge v0.188.0 sub-agents & approval gate). Uses an isolated temp database.
python -m pytest backend/tests -v

# Frontend: type-check + production build, then component tests
cd frontend && npm ci && npm run build && npm test

# Frontend TypeScript & Vite production build
cd frontend && npm run build
```

---

## Known Limitations (Documented)
- **Windows Local Sandbox**: TrueForge `v0.188.0`'s `LocalSandboxProvider` only supports `'darwin' | 'linux'`. On Windows hosts without `DAYTONA_API_KEY` (or WSL2), TrueForge native `SandboxConfig` is disabled; ProcureAI injects its `agents/skills/*/SKILL.md` packs via `AgentSpec.instructions` (no native `SkillItemConfig` / remote `GitSkill` used) and executes all deterministic financial math in an isolated `python -I -S` subprocess (`sandbox_executor.py`).
- **TrueForge Long-Term Memory**: TrueForge's built-in `MemoryConfig(enabled=True)` requires a `ZEP_API_KEY`. When omitted, ProcureAI uses SQLite relevance-scored procurement memory exposed via `get_procurement_memory` and `get_vendor_history` MCP tools (`memory_service.py`).
- **Model API Key**: Live autonomous cloud LLM orchestration requires a user-supplied model provider key (`google-gemini`, `openai`, `anthropic`, or a `custom` OpenAI-compatible endpoint such as Ollama). Full runtime orchestration, dynamic sub-agent delegation, MCP tools, and pause/resume are verified end-to-end against real TrueForge `v0.188.0` via a test OpenAI-compatible server in `backend/tests/test_trueforge_integration.py`.
