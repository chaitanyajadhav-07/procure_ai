# ProcureAI Agent Workflow & Failure Handling

## End-to-End Agent Workflow

```mermaid
sequenceDiagram
    participant Officer as Procurement Officer
    participant UI as React Frontend
    participant API as FastAPI Backend
    participant TF as TrueForge Orchestrator
    participant Sub as TrueForge Sub-Agents
    participant MCP as procureai-mcp
    participant DB as SQLite DB

    Officer->>UI: Submit PR-001 (20 laptops, ₹12L, 16GB/512GB, 2yr, 15d)
    UI->>API: POST /api/requests/{id}/execute
    API->>TF: sessions.create + create_turn_stream
    TF->>MCP: get_purchase_request + get_procurement_memory
    TF->>Sub: create_sub_agent (Vendor Discovery, Quotation Intelligence, Risk)
    Sub->>MCP: search_vendors, list_quotations, get_vendor_history
    TF->>MCP: calculate_vendor_score (Sandboxed Math + Risk Assessment)
    MCP->>DB: Persist Evaluations & Rankings
    TF->>MCP: Attempt create_purchase_order(...)
    Note over TF: TrueForge pauses at require_approval_for_tools!
    TF-->>API: tool.approval_required + turn.update (paused)
    API->>DB: Create Approval(status="pending")
    UI-->>Officer: Approval Center displays recommendation & risk summary
    Officer->>UI: Approve (or Reject with reason)
    UI->>API: POST /api/approvals/{id}/respond
    API->>TF: subscribe_to_turn + create_turn_events(user.tool_approval)
    alt Approved
        TF->>MCP: create_purchase_order (verified Approval row)
        MCP->>DB: Persist PurchaseOrder(status="draft")
        TF->>MCP: generate_procurement_report
        TF-->>API: turn.done (status="done")
    else Rejected
        TF-->>API: turn.done (PO halted, reason recorded)
    end
```

## Failure Handling Matrix
1. **Invalid / Corrupted Quotation**: `quotation_parser.py` retries boundedly (`max_retries=1`), marks `parse_status="corrupted"`, logs an error, and continues evaluating other suppliers without fabricating values.
2. **Vendor DB / TrueForge Unavailable**: `/api/requests/{id}/execute` returns HTTP `503` with diagnostic details; cached vendor/evaluation views remain accessible via REST and deterministic evaluation endpoints remain operational.
3. **Approval Rejected**: Rejection requires a mandatory reason, stops `create_purchase_order` at both TrueForge (`approval: {status: "deny"}`) and MCP DB authorization level, sets request status to `Rejected`, and permits alternative vendor selection.
4. **Conflicting Vendor Scores**: `evaluation_service.py` detects top eligible scores within `<= 2.0` points and emits an explicit `conflict_warning` explaining the trade-off for human review.
5. **Budget Exceeded / Spec Mismatch**: Mandatory checks run before scoring; non-compliant vendors are marked `is_eligible=false` with explicit reasons and cannot win regardless of lower price.
