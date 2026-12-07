---
name: purchase-order-generation
description: Prepare purchase order details, enforce TrueForge human-in-the-loop approval gating, and generate audit-ready procurement reports.
---

# Purchase Order Generation Skill

## Purpose
Safely transition an evaluated procurement recommendation to an authorized Purchase Order draft and final PDF report.

## Approval & Safety Rules
1. **Strict Approval Gate**:
   - `create_purchase_order`, `update_procurement_status`, and `send_purchase_order` are **approval-gated MCP tools** in TrueForge (`require_approval_for_tools`).
   - NEVER fabricate a PO number or claim a PO was created before TrueForge receives human `user.tool_approval` (`allow`) from an authorized `Admin` or `Procurement Officer`.
2. **Pre-PO Verification**:
   - Confirm the selected vendor has `is_eligible = true`.
   - Include verified `unit_price`, `quantity`, `subtotal`, `tax_amount`, `shipping_cost`, `total_cost`, `delivery_days`, `warranty_years`, and `risk_level` in the PO preparation summary.
3. **Rejection Handling**:
   - If the human approver denies `create_purchase_order`, immediately stop PO creation, acknowledge the rejection reason, preserve the audit trail, and offer evaluation of alternative eligible vendors.
4. **Final Reporting**:
   - After approval and PO creation, invoke `generate_procurement_report` to produce the structured report and downloadable PDF.
