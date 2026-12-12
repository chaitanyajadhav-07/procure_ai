# ProcureAI Security Model

## 1. Defense-in-Depth Layers

ProcureAI enforces security independently across four boundaries:
1. **FastAPI Edge & JWT Authentication (`backend/app/core/security.py`, `backend/app/core/config.py`)**
2. **TrueForge Human-in-the-Loop Tool Approval & Binding (`trueforge_service.py`, `approvals.py`)**
3. **Custom MCP Server (`mcp-server/server.py`, `mcp-server/tools/procurement_tools.py`)**
4. **Database Schema & Atomic Concurrency Constraints (`models/procurement.py`, Alembic `0001_procureai_schema`)**

## 2. Authentication & Session Security
- **Passwords**: Hashed with `bcrypt` (`hash_password` / `verify_password`).
- **JWT Verification (`decode_access_token`)**: Pure-Python HS256 HMAC validation strictly checking:
  - `alg == "HS256"` and `typ == "JWT"` (blocks `alg: none` and algorithm confusion)
  - `iss == "procureai-api"` and `aud == "procureai-client"`
  - `exp` timestamp enforcement
  - Constant-time signature verification (`hmac.compare_digest`)
- **Production Fail-Closed Check**: `Settings.validate_production_security()` blocks application startup if `APP_ENV=production` while `JWT_SECRET_KEY` is left as the default development secret or shorter than 32 chars.
- **Role-Based Access Control (RBAC)**:
  - `Admin`: Full user, request, vendor, approval, demo-reset, and configuration permissions.
  - `Procurement Officer`: Create requests, upload quotations, trigger agent runs, approve/reject checkpoints, reset demo workspace.
  - `Viewer`: Read-only access to dashboards, comparisons, reports, and POs; HTTP 403 on write/approval endpoints.

## 3. Approval Integrity & 13-Point PO Creation Guard
`tool_create_purchase_order()` in `mcp-server/tools/procurement_tools.py` refuses PO creation unless all 13 conditions hold independently in SQLite:
1. PurchaseRequest exists.
2. Selected Vendor exists.
3. Selected Quotation exists.
4. `quotation.vendor_id == vendor.id`.
5. `quotation.request_id` matches `request.id` (when scoped).
6. Latest matching Evaluation exists.
7. `evaluation.is_eligible` is `True`.
8. Quotation has `parse_status == "valid"`, `is_estimated_total == False`, and `quantity_mismatch_flag == False`.
9. `quotation.total_cost` is present and `<= purchase_request.budget`.
10. Approval binds to the exact `request_id`, `vendor_id`, `quotation_id`, and `evaluation_id` (`evaluation_version` matches `request.evaluation_version`).
11. `approval.status == "approved"`.
12. `approval.expires_at` has not expired.
13. Database-level `UniqueConstraint("request_id")` and `UniqueConstraint("approval_id")` on `purchase_orders` prevent duplicate PO creation even under race conditions (`IntegrityError` handled idempotently).

Additionally, `POST /api/approvals/{id}/respond` uses an atomic conditional SQL `UPDATE approvals SET ... WHERE id = :id AND status = 'pending'` so concurrent double-approvals return HTTP 409 Conflict cleanly.

## 4. Document Upload & Prompt-Injection Protection
- **Extension + MIME + Magic-Byte Check**: Uploaded `.pdf` files must start with `%PDF`; `.xlsx` must be ZIP archives (`PK`) readable by `openpyxl`; `.csv` must decode cleanly as UTF-8/Latin-1 text without null bytes.
- **SHA-256 Deduplication**: Identical document hashes uploaded twice for a request return HTTP 409 Conflict in FastAPI and are rejected by `tool_extract_quotation()`.
- **Path Traversal Guard**: `tool_extract_quotation()` restricts file reads cleanly inside `PROJECT_ROOT / data` and `settings.upload_dir` using `Path.resolve()` boundary checks.
- **Prompt Injection Quarantine**: `INJECTION_PATTERNS` detect phrases such as `"ignore previous instructions"`, `"bypass approval"`, or `"override scoring"`, flagging `prompt_injection_detected=True` and stripping untrusted text notes from evaluation logic.

## 5. MCP Network Auth & State-Transition Policy
- **Non-Localhost Fail-Closed Auth**: `mcp-server/server.py` raises `RuntimeError` if started on a non-localhost bind address without `MCP_AUTH_TOKEN`. When `MCP_AUTH_TOKEN` is configured, `McpAuthMiddleware` requires a matching `Authorization: Bearer <token>` or `X-MCP-API-Key` header.
- **State Machine**: `ALLOWED_STATUS_TRANSITIONS` prevents illegal jumps (e.g., `Draft -> Completed` is rejected with `INVALID_STATE_TRANSITION`, and `Approved`/`Completed` require verified Approval/PO records).

## 6. Subprocess Sandbox & Error Sanitization
- Financial math runs via `python -I -S` with `env={}` and a strict timeout in `sandbox_executor.py`.
- Global FastAPI `@app.exception_handler(Exception)` and MCP `_safe_error()` return sanitized error payloads without stack traces or internal filesystem paths.


---

## Access-control hardening (v1.2)

| Threat | Control | Where | Test |
|---|---|---|---|
| Self-registering as Admin / Officer by editing the request | Role is **never read from the request**; sign-up always yields `Viewer` | `api/auth.py::register` | `test_registration_ignores_client_supplied_role` |
| Forged role inside a JWT | Role is re-read from the DB on every request; token `role` claim is ignored | `core/security.py::get_current_user` | `test_forged_role_claim_in_token_is_ignored` |
| Privilege grant | Admin-only `PATCH /api/auth/users/{id}/role`, audited, last-Admin protected | `api/auth.py` | `test_admin_can_manage_roles_and_it_is_audited`, `test_last_admin_cannot_be_demoted_or_deactivated` |
| Token attacks (`alg=none`, wrong secret/alg/aud/iss, missing `exp`) | PyJWT with pinned algorithm and required claims | `core/security.py::decode_access_token` | `test_jwt_rejects_wrong_secret_wrong_alg_and_missing_claims` |
| Credential brute force | Per email+IP lockout (default 5 failures / 15 min) → `429` | `core/rate_limit.py`, `api/auth.py::login` | `test_login_throttle_*` |
| Weak passwords | 8+ chars, letter + digit | `api/auth.py::validate_password_policy` | `test_password_policy_and_duplicates` |
| Requester approves their own purchase | Separation of duties (default ON in production); Admin override is recorded in the audit log | `api/approvals.py::respond_to_approval` | `test_requester_cannot_approve_own_request_when_enforced` |
| Well-known demo passwords on a public deployment | No demo users in production unless explicitly enabled with env-supplied passwords; startup refuses defaults | `core/config.py`, `data/seed/seed_data.py` | `test_production_*` |
| MCP exposure | Bearer token enforced whenever `MCP_AUTH_TOKEN` is set; generated by the Render Blueprint | `mcp-server/server.py` | `test_mcp_server_auth_enforcement` |

Residual limits: the login throttle is in-process memory (resets on restart, single worker); there is no email verification or MFA; JWTs are not revocable before expiry (deactivating a user does block them on the next request because the user is re-loaded from the DB).
