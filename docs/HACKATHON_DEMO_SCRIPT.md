# ProcureAI Hackathon Live Demo Script (5–7 Minutes)

## Setup Verification
1. Ensure the 4 services are running:
   - TrueForge Harness (`http://localhost:8790`)
   - Custom `procureai-mcp` (`http://127.0.0.1:8001/mcp`)
   - FastAPI Backend (`http://localhost:8000`)
   - React Frontend (`http://localhost:5173`)
2. Open `http://localhost:5173` and sign in with demo account `officer@procureai.demo` / `Officer@123`.
3. Optional: Click **Reset Demo Data** on the Dashboard (as Admin/Procurement Officer) to start from a clean synthetic baseline without deleting non-demo user requests.

## Step-by-Step Judge Walkthrough
1. **Dashboard Overview (`/`)**:
   - Point out synthetic demo data labeling, KPI cards (including Active Agent Runs), supplier reliability chart, and recent audit activity.
2. **Natural-Language Purchase Request (`/requests/new`)**:
   - Use the pre-filled laptop lab prompt (20 laptops, ₹12,00,000 budget, 16 GB RAM, 512 GB SSD, 2-year warranty, 15-day delivery).
   - Click **Extract Structured Specs** to demonstrate the requirement extraction review card (`confidence`, `missing_fields`, ambiguity checks).
3. **Document & Quotation Intelligence (`/documents`)**:
   - Show pre-seeded PDF, Excel, and CSV quotations, including `QT-009` (`corrupted`), `QT-006` (`incomplete` + prompt-injection quarantine), `QT-005` (`Total Mismatch!`), and explain our **no silent 18% GST assumption** policy + SHA-256 duplicate protection.
4. **Deterministic Scoring & Risk Exclusion (`/comparison`)**:
   - Inspect `PR-001` weighted scores: Spec (35%) + Cost (30%) + Delivery (20%) + Reliability (15%).
   - Point out why `Apex TechnoSystems Pvt Ltd` ranks #1 Eligible, why `Metro MicroSystems` (8 GB RAM) and `Sahyadri Enterprise IT` (over ₹12L budget) are ineligible, and why High-risk `QuickDeal Imports` is automatically excluded.
5. **TrueForge Agent Monitor (`/monitor`) & Approval Checkpoint (`/approvals`)**:
   - Launch TrueForge orchestration (or inspect the live event stream) showing orchestrator + sub-agent telemetry and the pause at `tool.approval_required` (`create_purchase_order`).
   - Open **Approval Center**, verify budget headroom (`₹1,10,000 under budget`), evaluation version, expiry timestamp, and confirm Approval.
   - Mention recovery & safety: demonstrate role restriction (`Viewer` gets HTTP 403), 13-point MCP PO guard, and `Retry Resume` recovery support.
6. **Audit-Ready Report & PDF Export (`/reports`)**:
   - View the final PO draft (`draft` status, no real financial dispatch) + Audit Trail table, and click **Export PDF** to download the ReportLab PDF report.
