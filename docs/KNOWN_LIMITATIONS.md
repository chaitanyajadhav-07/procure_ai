# Known Limitations & Honest Engineering Disclosures

To maintain full technical accuracy for judges and evaluators, ProcureAI explicitly discloses the following platform and prototype constraints:

1. **TrueForge OS Sandbox Limitation on Windows**:
   - TrueForge `v0.188.0`'s built-in `LocalSandboxProvider` supports `darwin` and `linux` only (`DaytonaSandboxProvider` requires a cloud `DAYTONA_API_KEY`).
   - On Windows, ProcureAI executes deterministic financial and scoring math inside `backend/app/services/sandbox_executor.py` using an isolated Python subprocess (`python -I -S`, cleared environment `env={}`, strict Pydantic validation, and timeout), rather than claiming OS container/VM isolation.

2. **Procurement Memory Implementation**:
   - TrueForge's native `MemoryConfig(enabled=True)` requires an external `ZEP_API_KEY`.
   - ProcureAI implements `retrieve_relevant_procurement_memory()` in `backend/app/services/memory_service.py` on top of SQLite (`VendorHistory`, past `PurchaseRequest`, `Approval` rejections, and `PurchaseOrder` records) with category/quantity/recency relevance scoring and provenance tags, clearly labeled `sqlite_application_memory`.

3. **LLM Provider Requirement for Live Autonomous Runs**:
   - Deterministic evaluation, quotation parsing, RBAC, human approvals, PO generation, and ReportLab PDF export work 100% locally without external cloud APIs.
   - Triggering live LLM reasoning inside TrueForge requires setting `TRUEFORGE_MODEL_API_KEY` (or a `custom` OpenAI-compatible `TRUEFORGE_CUSTOM_BASE_URL` endpoint as exercised in `test_trueforge_integration.py`).

4. **SQLite Concurrency Scale**:
   - SQLite + Alembic is ideal for a single-node hackathon prototype and enforces atomic `UPDATE ... WHERE status='pending'` plus unique constraints on `purchase_orders(request_id)` and `purchase_orders(approval_id)`, though multi-worker production scale would use PostgreSQL.

5. **Simulated External Actions & Demo Data**:
   - All seeded vendors, quotations, GSTINs, historical records, and `send_purchase_order` dispatches are synthetic demonstration artifacts (`is_demo_data=True`); no external email, ERP call, or real financial transaction occurs.


---

## Status after the v1.2 hardening pass

Resolved: Admin self-registration, demo credentials in production, ephemeral state on the recommended Render plan (persistent disk blueprint), hand-rolled JWT, no login throttling, self-approval, tests touching the real dev database, no frontend tests, role dropdown on the sign-up form.

Still open (be upfront with judges):
- **Real-LLM behaviour is not covered by automated tests.** The TrueForge integration test drives the *real* TrueForge runtime and MCP server with a scripted OpenAI-compatible stub. Follow `docs/LIVE_DEMO_VERIFICATION.md` to record a live run with your model key before presenting.
- The "sandbox" is a `python -I -S` subprocess (timeouts, no network use by design), not a container/VM.
- Only SQLite is exercised in tests; PostgreSQL is untested.
- The Render *free* plan has no disk (use `render.yaml` free plan for throw-away demos, or `render.starter.yaml` for a persistent disk) and 512 MB RAM is shared by Node, MCP and uvicorn.
- Login throttling is per-process memory; no MFA / email verification.
