# Agent Card — ProcureAI (`procureai-orchestrator`)

- **Name**: `procureai-orchestrator`
- **Platform**: TrueForge Agent Harness (`v0.188.0`) + Custom MCP (`procureai-mcp`)
- **Version**: `1.1.0`
- **Role**: Autonomous Procurement & Vendor Intelligence Coordinator

## Sub-Agents Coordinated (`SpecialistResult` Contract)
Each delegated sub-agent emits structured `SpecialistResult` JSON (`agent`, `status`, `request_id`, `tools_called`, `data`, `evidence`, `warnings`, `errors`):
1. **Requirement Analyzer Agent** — Natural-language to structured requirement extraction with missing-field detection.
2. **Vendor Discovery Agent** — Category search, catalog lookup, and relevance-scored historical memory retrieval.
3. **Quotation Intelligence Agent** — PDF/Excel/CSV parsing, SHA-256 deduplication, explicit missing-tax reporting (no silent 18% GST default), arithmetic validation, and prompt-injection quarantine.
4. **Vendor Evaluation Agent** — Deterministic weighted scoring (`35% Spec + 30% Cost + 20% Delivery + 15% Reliability`) with exact quantity & mandatory compliance gating.
5. **Supplier Risk Agent** — Evidence-backed `Low` / `Medium` / `High` risk detection; High-risk vendors are automatically excluded from PO recommendation.
6. **Reporting Agent** — Executive summary with audit trail & ReportLab PDF export.

## Safety & Governance Guarantees
- **Human-in-the-Loop Enforcement**: `create_purchase_order`, `update_procurement_status`, and `send_purchase_order` are gated via TrueForge `require_approval_for_tools`, atomic conditional DB approval locking, 13-point MCP PO validation, and unique PO DB constraints.
- **No Unverified Financial Arithmetic**: All totals, taxes, shipping, and scores run in an isolated Python subprocess (`python -I -S` in `sandbox_executor.py`).
- **Untrusted Document Isolation**: Quotation documents are treated strictly as data; prompt-injection patterns are redacted and flagged.
- **Demo Data Transparency**: Synthetic records carry `is_demo_data=true`.
