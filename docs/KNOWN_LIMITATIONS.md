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
