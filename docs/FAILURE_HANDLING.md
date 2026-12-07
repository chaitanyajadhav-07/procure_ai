# ProcureAI Failure Handling & Edge-Case Matrix

Every failure case below is explicitly handled across the backend, quotation parser, evaluation engine, TrueForge service, and UI:

| Failure Case | Detection Mechanism | System Behavior & Recovery |
|---|---|---|
| **1. Corrupted PDF / Invalid Binary** | `validate_file_magic_and_mime()` + `pdfplumber` exception handling | Document saved/flagged with `parse_status="corrupted"`, error banner shown, excluded from eligible scoring (`ELIGIBILITY_FAILED`) |
| **2. Missing Mandatory Specs (RAM/SSD/Delivery/Warranty)** | `evaluation_service.py` checks `ram_gb`, `storage_gb`, `delivery_days`, `warranty_years` | Marked `is_eligible=False` with explicit failure reasons (`Metro MicroSystems` 8 GB RAM case); never recommended |
| **3. Missing Commercial Tax (`tax_rate`)** | `quotation_parser.py` & `sandbox_executor.py` (`tax_rate=None`) | **Never silently defaults to 18% GST.** Sets `tax_amount=None`, `total_cost=None`, `is_estimated_total=True`, `parse_status="incomplete"`, blocks PO creation until confirmed |
| **4. Quotation Quantity Mismatch** | `quoted_qty != request.quantity` | Sets `quantity_mismatch_flag=True`; vendor marked `is_eligible=False` in evaluation |
| **5. Over-Budget Quotation** | `quotation.total_cost > purchase_request.budget` + 13-point PO check #9 | Marked `is_eligible=False` (`Sahyadri Enterprise IT` case); PO creation blocked with `BUDGET_EXCEEDED` |
| **6. Duplicate File / Same-Vendor Duplicate Quote** | SHA-256 duplicate check on upload + `(vendor_id, signature)` dedupe in `evaluate_purchase_request` | Upload endpoint returns HTTP 409; evaluator excludes duplicate rows and records warning |
| **7. Arithmetic Total Mismatch** | `abs(reported_total - computed_total) > 1.0` inside `sandbox_executor.py` | Sets `total_mismatch_flag=True`, uses verified sandbox calculation, flags `High` discrepancy finding (`Deccan Digital Suppliers`) |
| **8. Prompt Injection Inside Quotation** | `INJECTION_PATTERNS` regex scan in `quotation_parser.py` | Sets `prompt_injection_detected=True`, quarantines note text, never allows document text to bypass approval |
| **9. High-Risk Only Vendors** | `evaluation_service.py` checks `Low`/`Medium` risk eligibility | High-risk vendors are **automatically excluded** from `recommended_vendor_id`; returns `requires_human_escalation=True` if no safe candidate exists |
| **10. Human Approval Rejection / Expiry / Race / Resume Failure** | Atomic conditional `UPDATE`, `expires_at`, `evaluation_version`, and `resume_status` tracking | Rejection halts PO safely; concurrent approval returns HTTP 409; stale eval/expired checkpoint returns HTTP 409; failed TrueForge resume marks `resume_failed` and exposes `POST /api/approvals/{id}/retry-resume` + UI Retry button |
