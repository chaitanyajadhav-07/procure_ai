# ProcureAI Demo Execution Guide

1. **Start Infrastructure**:
   - TrueForge server: `npx @truefoundry/trueforge@0.188.0 --port 8790`
   - Custom MCP server: `python mcp-server/server.py`
   - FastAPI backend: `cd backend && python -m uvicorn app.main:app --port 8000`
   - React frontend: `cd frontend && npm run dev`
2. **Sign In**:
   - Open `http://localhost:5173` and click **Officer** (`officer@procureai.demo` / `Officer@123`) or **Admin** (`admin@procureai.demo` / `Admin@123`).
3. **Configure Model Provider (for Live TrueForge LLM Run)**:
   - Open **Settings**, choose a provider (`Google Gemini`, `OpenAI`, `Anthropic`, or `Custom / Ollama`), enter your API key, and click **Save & Sync TrueForge Agent**.
4. **Run Scenario `PR-001` (20 College Lab Laptops, Budget ₹12,00,000)**:
   - Navigate to **New Request** (pre-loaded with the `PR-001` prompt) or **Agent Monitor** → **Run PR-001 in TrueForge**.
   - Watch live TrueForge & `procureai-mcp` events stream as vendors are discovered, quotations extracted (including catching the corrupted PDF, incomplete CSV, 8 GB RAM failure, and ₹13.27L budget overrun), and deterministic scores calculated.
   - TrueForge automatically pauses at `create_purchase_order` (`status: paused`).
5. **Compare & Approve**:
   - Open **Vendor Comparison** to inspect component scores, risk evidence, and why **Apex TechnoSystems Pvt Ltd** ranked #1.
   - Open **Approval Center** to **Approve & Create PO** (or **Reject** with a reason to verify safe PO halting).
6. **Export Audit PDF**:
   - Open **Reports** and click **Export PDF** to download `PR-001_procurement_report.pdf`.
