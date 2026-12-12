# Live (real-LLM) verification checklist

Automated tests prove the TrueForge runtime wiring, MCP tools, approval gate and PO guard with a *scripted* model. Before presenting, run this once with your real model key and keep the evidence (screenshots / the Agent Monitor timeline / exported PDF report).

Prereqs: services running, model key saved in **Settings → Configure TrueForge Model Provider**, two logged-in browsers: an **Officer** (requester) and a second **Officer/Admin** (approver) because separation of duties is on in production.

| # | Step | Expected evidence |
|---|---|---|
| 1 | Officer submits: *"Need 25 laptops, 16GB RAM, 512GB SSD, 3-year warranty, budget ₹18 lakh, delivery in 15 days."* | Parsed requirement with mandatory specs |
| 2 | Run agents | Agent Monitor shows orchestrator plus specialist sub-agent threads (`thread.created`/`thread.done`) and MCP tool calls |
| 3 | Check comparison | Cheap 8 GB vendor (Metro MicroSystems) is **ineligible**; over-budget vendor ineligible; QuickDeal flagged High risk; weights 35/30/20/15 shown |
| 4 | Upload `data/quotations/QT-008_Bharat_Duplicate.csv` and `QT-009_Corrupted_Quotation.pdf` | Duplicate → `409`; corrupted PDF → graceful parse error |
| 5 | Run reaches the approval checkpoint | Status *Paused / awaiting approval*; **no PO exists** |
| 6 | Requester tries to approve own request | `403 Separation of duties` |
| 7 | Second user rejects with a reason | No PO; request *Rejected* |
| 8 | Re-run, second user approves | Run resumes, PO draft created once; PDF report downloadable |
| 9 | Re-approve / re-prepare | `409` duplicate decision; no second PO |
| 10 | Admin → Settings → User management | Register a new account → it is a Viewer until promoted |
| 11 | (Option A) restart the service | Data persists |

If step 2 does not delegate with your chosen model, switch to a stronger tool-calling model in Settings; the orchestrator prompt is in `agents/orchestrator/instructions.py`.
