# ProcureAI Database Schema (12 Tables)

```mermaid
erDiagram
    USERS ||--o{ PURCHASE_REQUESTS : creates
    USERS ||--o{ APPROVALS : decides
    USERS ||--o{ AUDIT_LOGS : triggers
    VENDORS ||--o{ PRODUCTS : supplies
    VENDORS ||--o{ QUOTATIONS : submits
    VENDORS ||--o{ VENDOR_HISTORY : has
    VENDORS ||--o{ EVALUATIONS : receives
    PURCHASE_REQUESTS ||--o{ QUOTATIONS : collects
    PURCHASE_REQUESTS ||--o{ EVALUATIONS : ranks
    PURCHASE_REQUESTS ||--o{ AGENT_RUNS : executes
    PURCHASE_REQUESTS ||--o{ APPROVALS : gates
    PURCHASE_REQUESTS ||--o{ PURCHASE_ORDERS : generates
    PURCHASE_REQUESTS ||--o{ DOCUMENTS : stores
    DOCUMENTS ||--o| QUOTATIONS : parsed_into
    APPROVALS ||--o| PURCHASE_ORDERS : authorizes
```

## Migrations & Constraints (Alembic)
- Managed via Alembic (`backend/alembic.ini`, `backend/alembic/versions/0001_procureai_schema.py`).
- `approvals` includes `evaluation_id`, `evaluation_version`, `idempotency_key` (unique), `expires_at`, `resume_status`, `resume_error`, and `resume_attempts`.
- `purchase_orders` enforces `UniqueConstraint("request_id")` and `UniqueConstraint("approval_id")` alongside foreign keys so duplicate PO creation is impossible even under concurrent races.
- `quotations` tracks `is_estimated_total` and `quantity_mismatch_flag` so missing tax rates never silently default to 18% GST.
## Table Summary
1. `users`: RBAC accounts (`Admin`, `Procurement Officer`, `Viewer`) with bcrypt password hashes.
2. `purchase_requests`: Structured requirements, budget, mandatory specs, delivery/warranty SLAs, status lifecycle.
3. `vendors`: Supplier master records with reliability, on-time rate, defect rate, verification, and `is_demo_data`.
4. `products`: Vendor product catalog with specs JSON, unit prices, warranty, lead time, and stock.
5. `documents`: Uploaded/seeded PDF, Excel, and CSV quotation metadata, SHA-256 hash, parse status, and errors.
6. `quotations`: Extracted financial fields, verified sandboxed totals, mismatch flags, missing fields, and risk notes.
7. `vendor_history`: Historical order outcomes, promised vs actual delivery days, quality ratings, and notes.
8. `evaluations`: Component scores (`spec`, `cost`, `delivery`, `reliability`), weighted final score, rank, eligibility, and risk findings.
9. `approvals`: Human-in-the-loop checkpoints linked to TrueForge `session_id`, `turn_id`, `thread_id`, and `tool_call_id`.
10. `purchase_orders`: Authorized PO drafts strictly linked to an approved `Approval` foreign key.
11. `agent_runs`: TrueForge run metadata, active agent, current task, subagent summary, and real streamed event logs.
12. `audit_logs`: Immutable action log across auth, evaluations, MCP tools, approvals, and PO creation.
