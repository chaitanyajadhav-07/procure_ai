"""Hardened tool implementations for the custom procureai-mcp server."""

from __future__ import annotations

import logging
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
MCP_DIR = Path(__file__).resolve().parents[1]
for p in (str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import get_settings
from app.database.session import SessionLocal, init_db
from app.models.procurement import (
    Approval,
    Document,
    Evaluation,
    Product,
    PurchaseOrder,
    PurchaseRequest,
    Quotation,
    Vendor,
    VendorHistory,
)
from app.services.audit import record_audit_log
from app.services.evaluation_service import evaluate_purchase_request
from app.services.memory_service import retrieve_relevant_procurement_memory
from app.services.quotation_parser import compute_sha256, parse_quotation_file
from app.services.report_service import build_procurement_report_data, generate_procurement_pdf
from schemas.tool_schemas import (
    CreatePurchaseOrderInput,
    ExtractQuotationInput,
    NotifyOfficerInput,
    RequestIdInput,
    SearchVendorsInput,
    SendPurchaseOrderInput,
    UpdateProcurementStatusInput,
    VendorIdInput,
)

logger = logging.getLogger("procureai.mcp")
init_db()

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "Draft": {"Running", "Evaluation Complete", "Failed"},
    "Running": {"Evaluation Complete", "Awaiting Approval", "Rejected", "Failed"},
    "Evaluation Complete": {"Running", "Awaiting Approval", "Rejected", "Failed"},
    "Awaiting Approval": {"Approved", "Rejected", "Evaluation Complete", "Failed"},
    "Approved": {"Completed", "Failed"},
    "Rejected": {"Running", "Evaluation Complete", "Draft"},
    "Completed": set(),
    "Failed": {"Draft", "Running", "Evaluation Complete"},
}


def _db_session():
    return SessionLocal()


def _log_mcp_tool(tool_name: str, entity_type: str, entity_id: str | int, details: dict[str, Any]) -> None:
    try:
        with _db_session() as db:
            record_audit_log(
                db,
                action=f"mcp.{tool_name}",
                entity_type=entity_type,
                entity_id=str(entity_id),
                details=details,
                actor_email="procureai-mcp",
                actor_role="mcp",
            )
            db.commit()
    except Exception as exc:
        logger.warning("Failed to write MCP audit log for %s: %s", tool_name, exc)


def _safe_error(code: str, message: str, *, warnings: list[str] | None = None) -> dict[str, Any]:
    return {
        "ok": False,
        "error_code": code,
        "error": message,
        "warnings": warnings or [],
    }


def tool_search_vendors(
    category: str,
    max_delivery_days: int | None = None,
    verified_only: bool = False,
) -> dict[str, Any]:
    """Search synthetic vendor database by category and constraints."""
    try:
        params = SearchVendorsInput(
            category=category, max_delivery_days=max_delivery_days, verified_only=verified_only
        )
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid search_vendors input: {exc}")

    try:
        with _db_session() as db:
            q = db.query(Vendor).filter(Vendor.is_active.is_(True), Vendor.category.ilike(f"%{params.category}%"))
            if params.verified_only:
                q = q.filter(Vendor.is_verified.is_(True))
            if params.max_delivery_days is not None:
                q = q.filter(Vendor.avg_delivery_days <= params.max_delivery_days)
            vendors = q.order_by(Vendor.reliability_score.desc()).all()
            _log_mcp_tool("search_vendors", "Vendor", params.category, {"count": len(vendors)})
            return {
                "ok": True,
                "category": params.category,
                "count": len(vendors),
                "note": "All records marked is_demo_data=true are synthetic demonstration data.",
                "vendors": [
                    {
                        "id": v.id,
                        "vendor_code": v.vendor_code,
                        "name": v.name,
                        "category": v.category,
                        "city": v.city,
                        "reliability_score": v.reliability_score,
                        "avg_delivery_days": v.avg_delivery_days,
                        "on_time_rate": v.on_time_rate,
                        "is_verified": v.is_verified,
                        "is_demo_data": v.is_demo_data,
                    }
                    for v in vendors
                ],
            }
    except Exception:
        logger.exception("Database error in search_vendors")
        return _safe_error("DATABASE_ERROR", "Unable to query vendor database.")


def tool_get_vendor_details(vendor_id: int) -> dict[str, Any]:
    """Retrieve full vendor profile and catalog products."""
    try:
        params = VendorIdInput(vendor_id=vendor_id)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid vendor_id: {exc}")

    try:
        with _db_session() as db:
            vendor = db.query(Vendor).filter(Vendor.id == params.vendor_id).first()
            if vendor is None:
                return _safe_error("NOT_FOUND", f"Vendor {params.vendor_id} not found")
            products = db.query(Product).filter(Product.vendor_id == vendor.id).all()
            _log_mcp_tool("get_vendor_details", "Vendor", vendor.id, {"products": len(products)})
            return {
                "ok": True,
                "vendor": {
                    "id": vendor.id,
                    "vendor_code": vendor.vendor_code,
                    "name": vendor.name,
                    "category": vendor.category,
                    "contact_name": vendor.contact_name,
                    "email": vendor.email,
                    "city": vendor.city,
                    "reliability_score": vendor.reliability_score,
                    "avg_delivery_days": vendor.avg_delivery_days,
                    "on_time_rate": vendor.on_time_rate,
                    "defect_rate": vendor.defect_rate,
                    "is_verified": vendor.is_verified,
                    "notes": vendor.notes,
                    "is_demo_data": vendor.is_demo_data,
                },
                "products": [
                    {
                        "id": p.id,
                        "sku": p.sku,
                        "name": p.name,
                        "unit_price": p.unit_price,
                        "specs": p.specs,
                        "warranty_years": p.warranty_years,
                        "lead_time_days": p.lead_time_days,
                        "stock_quantity": p.stock_quantity,
                    }
                    for p in products
                ],
            }
    except Exception:
        logger.exception("Database error in get_vendor_details")
        return _safe_error("DATABASE_ERROR", "Unable to retrieve vendor details.")


def tool_get_vendor_history(vendor_id: int) -> dict[str, Any]:
    """Retrieve historical procurement performance records for a vendor."""
    try:
        params = VendorIdInput(vendor_id=vendor_id)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid vendor_id: {exc}")

    try:
        with _db_session() as db:
            vendor = db.query(Vendor).filter(Vendor.id == params.vendor_id).first()
            if vendor is None:
                return _safe_error("NOT_FOUND", f"Vendor {params.vendor_id} not found")
            history = (
                db.query(VendorHistory)
                .filter(VendorHistory.vendor_id == params.vendor_id)
                .order_by(VendorHistory.recorded_at.desc())
                .all()
            )
            _log_mcp_tool("get_vendor_history", "Vendor", vendor.id, {"record_count": len(history)})
            return {
                "ok": True,
                "vendor_id": vendor.id,
                "vendor_name": vendor.name,
                "record_count": len(history),
                "records": [
                    {
                        "request_code": h.request_code,
                        "product_summary": h.product_summary,
                        "quantity": h.quantity,
                        "total_value": h.total_value,
                        "promised_delivery_days": h.promised_delivery_days,
                        "actual_delivery_days": h.actual_delivery_days,
                        "delivered_on_time": h.delivered_on_time,
                        "quality_rating": h.quality_rating,
                        "outcome": h.outcome,
                        "notes": h.notes,
                        "is_demo_data": h.is_demo_data,
                    }
                    for h in history
                ],
            }
    except Exception:
        logger.exception("Database error in get_vendor_history")
        return _safe_error("DATABASE_ERROR", "Unable to retrieve vendor history.")


def tool_list_quotations(request_id: int | None = None, category: str | None = None) -> dict[str, Any]:
    """List concise structured quotation summaries (context-engineered to avoid token bloat)."""
    try:
        with _db_session() as db:
            q = db.query(Quotation)
            if request_id is not None:
                q = q.filter((Quotation.request_id == request_id) | (Quotation.request_id.is_(None)))
            if category:
                q = q.filter(Quotation.category.ilike(f"%{category}%"))
            rows = q.order_by(Quotation.id.asc()).all()
            items = []
            for r in rows:
                v = db.query(Vendor).filter(Vendor.id == r.vendor_id).first()
                items.append(
                    {
                        "id": r.id,
                        "quotation_code": r.quotation_code,
                        "request_id": r.request_id,
                        "vendor_id": r.vendor_id,
                        "vendor_name": v.name if v else "Unknown",
                        "product_name": r.product_name,
                        "unit_price": r.unit_price,
                        "quantity": r.quantity,
                        "tax_rate": r.tax_rate,
                        "total_cost": r.total_cost,
                        "reported_total": r.reported_total,
                        "is_estimated_total": r.is_estimated_total,
                        "total_mismatch_flag": r.total_mismatch_flag,
                        "quantity_mismatch_flag": r.quantity_mismatch_flag,
                        "delivery_days": r.delivery_days,
                        "warranty_years": r.warranty_years,
                        "specs": r.specs,
                        "parse_status": r.parse_status,
                        "missing_fields": r.missing_fields,
                        "risk_notes": r.risk_notes,
                        "is_demo_data": r.is_demo_data,
                    }
                )
            _log_mcp_tool("list_quotations", "Quotation", request_id or category or "all", {"count": len(items)})
            return {"ok": True, "count": len(items), "quotations": items}
    except Exception:
        logger.exception("Database error in list_quotations")
        return _safe_error("DATABASE_ERROR", "Unable to list quotations.")


def tool_extract_quotation(
    file_path: str,
    request_id: int | None = None,
    vendor_id: int | None = None,
) -> dict[str, Any]:
    """Parse a PDF, Excel, or CSV quotation document safely with path-traversal and duplicate checks."""
    try:
        params = ExtractQuotationInput(file_path=file_path, request_id=request_id, vendor_id=vendor_id)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid extract_quotation input: {exc}")

    settings = get_settings()
    allowed_root = settings.upload_dir.resolve()
    raw_path = Path(params.file_path)
    candidate = raw_path if raw_path.is_absolute() else (settings.project_root / raw_path)
    resolved = candidate.resolve()

    if not resolved.is_relative_to(allowed_root):
        return _safe_error(
            "PATH_TRAVERSAL_BLOCKED",
            "Quotation extraction is restricted to files inside the configured quotation directory.",
        )
    if not resolved.exists() or not resolved.is_file():
        return _safe_error("NOT_FOUND", f"Quotation file not found: {resolved.name}")

    parsed = parse_quotation_file(resolved)
    sha = compute_sha256(resolved)

    try:
        with _db_session() as db:
            existing_doc = (
                db.query(Document)
                .filter(Document.sha256_hash == sha, Document.request_id == params.request_id)
                .first()
            )
            if existing_doc is not None:
                return {
                    "ok": True,
                    "duplicate_detected": True,
                    "warning": f"Duplicate document detected (SHA-256 matches existing file '{existing_doc.filename}').",
                    "existing_document_id": existing_doc.id,
                    "parse_status": existing_doc.parse_status,
                }

            resolved_vendor = None
            if params.vendor_id is not None:
                resolved_vendor = db.query(Vendor).filter(Vendor.id == params.vendor_id).first()
            if resolved_vendor is None and parsed.vendor_name:
                resolved_vendor = db.query(Vendor).filter(Vendor.name.ilike(f"%{parsed.vendor_name}%")).first()
            if resolved_vendor is None:
                resolved_vendor = db.query(Vendor).first()
            if resolved_vendor is None:
                return _safe_error("NOT_FOUND", "No vendor found to associate with extracted quotation.")

            doc = Document(
                request_id=params.request_id,
                vendor_id=resolved_vendor.id,
                filename=resolved.name,
                file_path=str(resolved),
                file_type=resolved.suffix.lstrip(".").lower(),
                file_size_bytes=resolved.stat().st_size,
                sha256_hash=sha,
                parse_status=parsed.parse_status,
                parse_error=parsed.error_message,
                extracted_metadata={"missing_fields": parsed.missing_fields, "warnings": parsed.risk_notes},
                is_demo_data=True,
            )
            db.add(doc)
            db.flush()

            qcode = f"QT-EXT-{uuid.uuid4().hex[:6].upper()}"
            quot = Quotation(
                quotation_code=qcode,
                request_id=params.request_id,
                vendor_id=resolved_vendor.id,
                document_id=doc.id,
                category=parsed.category or resolved_vendor.category,
                product_name=parsed.product_name or resolved.name,
                unit_price=parsed.unit_price,
                quantity=parsed.quantity,
                subtotal=parsed.subtotal,
                tax_rate=parsed.tax_rate,
                tax_amount=parsed.tax_amount,
                shipping_cost=parsed.shipping_cost,
                total_cost=parsed.total_cost,
                reported_total=parsed.reported_total,
                is_estimated_total=parsed.is_estimated_total,
                total_mismatch_flag=parsed.total_mismatch_flag,
                delivery_days=parsed.delivery_days,
                warranty_years=parsed.warranty_years,
                specs=parsed.specs,
                parse_status=parsed.parse_status,
                missing_fields=parsed.missing_fields,
                risk_notes=parsed.risk_notes,
                raw_summary=parsed.raw_summary or (parsed.error_message or ""),
                is_demo_data=True,
            )
            db.add(quot)
            db.commit()
            _log_mcp_tool(
                "extract_quotation",
                "Quotation",
                quot.id,
                {"parse_status": parsed.parse_status, "filename": resolved.name},
            )
            return {
                "ok": True,
                "quotation_id": quot.id,
                "quotation_code": quot.quotation_code,
                "parse_status": parsed.parse_status,
                "vendor_name": parsed.vendor_name,
                "product_name": parsed.product_name,
                "total_cost": parsed.total_cost,
                "is_estimated_total": parsed.is_estimated_total,
                "missing_fields": parsed.missing_fields,
                "warnings": parsed.risk_notes,
                "error_message": parsed.error_message,
            }
    except Exception:
        logger.exception("Error storing extracted quotation")
        return _safe_error("DATABASE_ERROR", "Failed to extract or persist quotation.")


def tool_calculate_vendor_score(request_id: int) -> dict[str, Any]:
    """Run deterministic sandboxed scoring, eligibility checks, and risk analysis for a request."""
    try:
        params = RequestIdInput(request_id=request_id)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid request_id: {exc}")

    try:
        with _db_session() as db:
            res = evaluate_purchase_request(db, params.request_id)
            pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == params.request_id).first()
            if pr and pr.status in {"Draft", "Running"}:
                pr.status = "Evaluation Complete"
            record_audit_log(
                db,
                action="mcp.calculate_vendor_score",
                entity_type="PurchaseRequest",
                entity_id=params.request_id,
                details={
                    "total_evaluated": res["total_evaluated"],
                    "eligible_count": res["eligible_count"],
                    "evaluation_version": pr.evaluation_version if pr else 1,
                },
                actor_email="procureai-mcp",
                actor_role="mcp",
            )
            db.commit()

            rankings = []
            for ev in res["evaluations"]:
                v = db.query(Vendor).filter(Vendor.id == ev.vendor_id).first()
                q = db.query(Quotation).filter(Quotation.id == ev.quotation_id).first() if ev.quotation_id else None
                rankings.append(
                    {
                        "evaluation_id": ev.id,
                        "rank": ev.rank,
                        "vendor_id": ev.vendor_id,
                        "vendor_name": v.name if v else f"Vendor #{ev.vendor_id}",
                        "quotation_id": ev.quotation_id,
                        "product_name": q.product_name if q else "-",
                        "total_cost": q.total_cost if q else None,
                        "spec_score": ev.spec_score,
                        "cost_score": ev.cost_score,
                        "delivery_score": ev.delivery_score,
                        "reliability_score": ev.reliability_score,
                        "final_score": ev.final_score,
                        "is_eligible": ev.is_eligible,
                        "eligibility_reasons": ev.eligibility_reasons,
                        "risk_level": ev.risk_level,
                        "risk_findings": ev.risk_findings,
                        "explanation": ev.explanation,
                    }
                )
            return {
                "ok": True,
                "request_code": res["request_code"],
                "evaluation_version": pr.evaluation_version if pr else 1,
                "total_evaluated": res["total_evaluated"],
                "eligible_count": res["eligible_count"],
                "recommended_vendor_id": res["recommended_vendor_id"],
                "recommended_evaluation_id": res["recommended_evaluation_id"],
                "requires_human_escalation": res.get("requires_human_escalation", False),
                "conflict_warning": res["conflict_warning"],
                "rankings": rankings,
            }
    except ValueError as exc:
        return _safe_error("NOT_FOUND", str(exc))
    except Exception:
        logger.exception("Error in calculate_vendor_score")
        return _safe_error("EVALUATION_ERROR", "Unable to complete deterministic vendor scoring.")


def tool_generate_comparison(request_id: int) -> dict[str, Any]:
    """Generate concise vendor comparison table from persisted evaluations."""
    try:
        params = RequestIdInput(request_id=request_id)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid request_id: {exc}")

    try:
        with _db_session() as db:
            pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == params.request_id).first()
            if pr is None:
                return _safe_error("NOT_FOUND", f"PurchaseRequest {params.request_id} not found")
            evals = (
                db.query(Evaluation)
                .filter(Evaluation.request_id == params.request_id)
                .order_by(Evaluation.rank.asc())
                .all()
            )
            if not evals:
                return tool_calculate_vendor_score(params.request_id)

            rows = []
            for ev in evals:
                v = db.query(Vendor).filter(Vendor.id == ev.vendor_id).first()
                q = db.query(Quotation).filter(Quotation.id == ev.quotation_id).first() if ev.quotation_id else None
                rows.append(
                    {
                        "evaluation_id": ev.id,
                        "rank": ev.rank,
                        "vendor_id": ev.vendor_id,
                        "vendor_name": v.name if v else "-",
                        "quotation_id": ev.quotation_id,
                        "product_name": q.product_name if q else "-",
                        "unit_price": q.unit_price if q else None,
                        "total_cost": q.total_cost if q else None,
                        "is_estimated_total": q.is_estimated_total if q else False,
                        "delivery_days": q.delivery_days if q else None,
                        "warranty_years": q.warranty_years if q else None,
                        "final_score": ev.final_score,
                        "is_eligible": ev.is_eligible,
                        "risk_level": ev.risk_level,
                        "explanation": ev.explanation,
                    }
                )
            _log_mcp_tool("generate_comparison", "PurchaseRequest", pr.id, {"rows": len(rows)})
            return {
                "ok": True,
                "request_code": pr.request_code,
                "evaluation_version": pr.evaluation_version,
                "recommended_vendor_id": pr.recommended_vendor_id,
                "comparison": rows,
            }
    except Exception:
        logger.exception("Error in generate_comparison")
        return _safe_error("DATABASE_ERROR", "Unable to generate vendor comparison.")


def tool_get_purchase_request(request_id: int) -> dict[str, Any]:
    """Fetch structured purchase request details."""
    try:
        params = RequestIdInput(request_id=request_id)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid request_id: {exc}")

    try:
        with _db_session() as db:
            pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == params.request_id).first()
            if pr is None:
                return _safe_error("NOT_FOUND", f"PurchaseRequest {params.request_id} not found")
            _log_mcp_tool("get_purchase_request", "PurchaseRequest", pr.id, {"request_code": pr.request_code})
            return {
                "ok": True,
                "id": pr.id,
                "request_code": pr.request_code,
                "title": pr.title,
                "raw_text": pr.raw_text,
                "category": pr.category,
                "quantity": pr.quantity,
                "budget": pr.budget,
                "currency": pr.currency,
                "mandatory_specs": pr.mandatory_specs,
                "preferences": pr.preferences,
                "delivery_days": pr.delivery_days,
                "warranty_years": pr.warranty_years,
                "status": pr.status,
                "evaluation_version": pr.evaluation_version,
                "recommended_vendor_id": pr.recommended_vendor_id,
            }
    except Exception:
        logger.exception("Error in get_purchase_request")
        return _safe_error("DATABASE_ERROR", "Unable to retrieve purchase request.")


def tool_get_procurement_memory(
    category: str | None = None,
    vendor_id: int | None = None,
    request_id: int | None = None,
) -> dict[str, Any]:
    """Retrieve relevance-scored, recency-weighted SQLite procurement memory."""
    try:
        with _db_session() as db:
            memory = retrieve_relevant_procurement_memory(
                db, request_id=request_id, category=category, vendor_id=vendor_id
            )
            _log_mcp_tool(
                "get_procurement_memory",
                "Memory",
                request_id or category or "global",
                {"vendor_records": len(memory.get("relevant_vendor_history", []))},
            )
            return {"ok": True, **memory}
    except Exception:
        logger.exception("Error in get_procurement_memory")
        return _safe_error("DATABASE_ERROR", "Unable to retrieve procurement memory.")


def tool_create_purchase_order(
    request_id: int,
    vendor_id: int,
    quotation_id: int | None = None,
    payment_terms: str = "Net 30 Days on Delivery",
) -> dict[str, Any]:
    """APPROVAL-GATED TOOL: Independently enforce 13-point validation before PO creation."""
    try:
        params = CreatePurchaseOrderInput(
            request_id=request_id,
            vendor_id=vendor_id,
            quotation_id=quotation_id,
            payment_terms=payment_terms,
        )
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid PO input: {exc}")

    with _db_session() as db:
        # 1. Purchase request exists
        pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == params.request_id).first()
        if pr is None:
            return _safe_error("NOT_FOUND", f"PurchaseRequest {params.request_id} not found")

        # 2. Vendor exists and is active
        vendor = db.query(Vendor).filter(Vendor.id == params.vendor_id, Vendor.is_active.is_(True)).first()
        if vendor is None:
            return _safe_error("NOT_FOUND", f"Active Vendor {params.vendor_id} not found")

        # 13. Check duplicate PO early
        existing_po = db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr.id).first()
        if existing_po is not None:
            if existing_po.vendor_id != vendor.id or (
                params.quotation_id is not None and existing_po.quotation_id != params.quotation_id
            ):
                return {
                    "ok": False,
                    "status": "blocked",
                    "error_code": "DUPLICATE_PO_CONFLICT",
                    "error": f"A Purchase Order ({existing_po.po_number}) already exists for this request with a different vendor/quotation.",
                }
            return {
                "ok": True,
                "idempotent_replay": True,
                "po_number": existing_po.po_number,
                "status": existing_po.status,
                "total_amount": existing_po.total_amount,
                "message": "Purchase order already exists for this request (idempotent return).",
            }

        # 10, 11, 12. Resolve exact approved Approval record for this request & vendor
        approval_q = db.query(Approval).filter(
            Approval.request_id == pr.id,
            Approval.vendor_id == vendor.id,
            Approval.status == "approved",
        )
        if params.quotation_id is not None:
            approval_q = approval_q.filter(
                (Approval.quotation_id == params.quotation_id) | (Approval.quotation_id.is_(None))
            )
        approval = approval_q.order_by(Approval.id.desc()).first()
        if approval is None:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "AUTHORIZATION_REQUIRED",
                "error": "Purchase order cannot be created without an approved human Approval record.",
            }

        # Check approval expiry & evaluation version supersession
        now = datetime.now(timezone.utc)
        if approval.expires_at is not None:
            exp = approval.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                return {
                    "ok": False,
                    "status": "blocked",
                    "error_code": "APPROVAL_EXPIRED",
                    "error": "Approval record has expired and requires fresh authorization.",
                }
        if approval.evaluation_version != pr.evaluation_version:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "APPROVAL_SUPERSEDED",
                "error": "Evaluations changed after approval; fresh human authorization is required.",
            }

        # 3, 4, 5. Resolve quotation and verify it belongs to same vendor AND same request (or bound approval)
        resolved_qid = params.quotation_id or approval.quotation_id
        if resolved_qid is None:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "QUOTATION_REQUIRED",
                "error": "A specific quotation_id bound to the approval is required.",
            }
        quot = db.query(Quotation).filter(Quotation.id == resolved_qid).first()
        if quot is None:
            return _safe_error("NOT_FOUND", f"Quotation {resolved_qid} not found")
        if quot.vendor_id != vendor.id:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "QUOTATION_VENDOR_MISMATCH",
                "error": "Quotation does not belong to the selected vendor.",
            }
        if quot.request_id is not None and quot.request_id != pr.id:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "QUOTATION_REQUEST_MISMATCH",
                "error": "Quotation belongs to a different purchase request.",
            }
        if approval.quotation_id is not None and approval.quotation_id != quot.id:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "APPROVAL_QUOTATION_MISMATCH",
                "error": "Approval authorizes a different quotation than the one requested.",
            }

        # 8. Quotation validity & non-duplicate check
        if quot.parse_status != "valid" or quot.is_estimated_total or quot.quantity_mismatch_flag:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "INVALID_QUOTATION",
                "error": f"Quotation {quot.quotation_code} is not confirmed/valid (status={quot.parse_status}, estimated={quot.is_estimated_total}, qty_mismatch={quot.quantity_mismatch_flag}).",
            }

        # 6 & 7. Latest evaluation exists and passed mandatory eligibility
        eval_q = db.query(Evaluation).filter(
            Evaluation.request_id == pr.id,
            Evaluation.vendor_id == vendor.id,
            Evaluation.quotation_id == quot.id,
        )
        if approval.evaluation_id is not None:
            ev = eval_q.filter(Evaluation.id == approval.evaluation_id).first()
        else:
            ev = eval_q.order_by(Evaluation.id.desc()).first()
        if ev is None or not ev.is_eligible:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "ELIGIBILITY_FAILED",
                "error": "Selected vendor/quotation has no eligible latest evaluation.",
            }

        # 9. Total is within approved budget
        if quot.total_cost is None or quot.total_cost > pr.budget:
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "BUDGET_EXCEEDED",
                "error": f"Quotation total ({quot.total_cost}) exceeds approved budget ({pr.budget}).",
            }

        if quot.unit_price is None:
            return _safe_error("INVALID_QUOTATION", "Quotation unit_price is missing.")

        po_num = f"PO-{pr.request_code}-{uuid.uuid4().hex[:4].upper()}"
        po = PurchaseOrder(
            po_number=po_num,
            request_id=pr.id,
            vendor_id=vendor.id,
            quotation_id=quot.id,
            approval_id=approval.id,
            item_description=quot.product_name,
            quantity=quot.quantity or pr.quantity,
            unit_price=quot.unit_price,
            subtotal=quot.subtotal or round(quot.unit_price * (quot.quantity or pr.quantity), 2),
            tax_amount=quot.tax_amount or 0.0,
            shipping_cost=quot.shipping_cost or 0.0,
            total_amount=quot.total_cost,
            delivery_days=quot.delivery_days or pr.delivery_days,
            warranty_years=quot.warranty_years or pr.warranty_years,
            payment_terms=params.payment_terms,
            status="draft",
            created_by=approval.decided_by,
        )
        db.add(po)
        pr.status = "Approved"
        approval.resume_status = "po_created"
        record_audit_log(
            db,
            action="purchase_order.create",
            entity_type="PurchaseOrder",
            entity_id=po_num,
            details={
                "request_code": pr.request_code,
                "vendor_id": vendor.id,
                "quotation_id": quot.id,
                "evaluation_id": ev.id,
                "total_amount": po.total_amount,
                "approval_id": approval.id,
            },
            actor_email="procureai-mcp",
            actor_role="mcp",
        )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing_po = db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr.id).first()
            if existing_po is not None:
                return {
                    "ok": True,
                    "idempotent_replay": True,
                    "po_number": existing_po.po_number,
                    "status": existing_po.status,
                    "total_amount": existing_po.total_amount,
                    "message": "Duplicate PO creation prevented by database constraint.",
                }
            return _safe_error("DATABASE_ERROR", "Concurrent PO creation conflict.")

        return {
            "ok": True,
            "po_number": po.po_number,
            "request_code": pr.request_code,
            "vendor_id": vendor.id,
            "quotation_id": quot.id,
            "evaluation_id": ev.id,
            "item_description": po.item_description,
            "quantity": po.quantity,
            "total_amount": po.total_amount,
            "status": po.status,
            "approval_id": approval.id,
        }


def tool_update_procurement_status(request_id: int, new_status: str, reason: str = "") -> dict[str, Any]:
    """APPROVAL-GATED TOOL: Enforce explicit state-transition policy."""
    try:
        params = UpdateProcurementStatusInput(request_id=request_id, new_status=new_status, reason=reason)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid status update input: {exc}")

    try:
        with _db_session() as db:
            pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == params.request_id).first()
            if pr is None:
                return _safe_error("NOT_FOUND", f"PurchaseRequest {params.request_id} not found")
            old_status = pr.status
            if params.new_status == old_status:
                return {"ok": True, "request_code": pr.request_code, "old_status": old_status, "new_status": params.new_status}

            allowed_next = ALLOWED_STATUS_TRANSITIONS.get(old_status, set())
            if params.new_status not in allowed_next:
                return _safe_error(
                    "INVALID_STATE_TRANSITION",
                    f"Transition '{old_status}' -> '{params.new_status}' is not allowed. Permitted: {sorted(allowed_next)}",
                )

            if params.new_status == "Approved":
                has_approval = (
                    db.query(Approval)
                    .filter(Approval.request_id == pr.id, Approval.status == "approved")
                    .first()
                )
                if has_approval is None:
                    return _safe_error(
                        "AUTHORIZATION_REQUIRED",
                        "Cannot transition to 'Approved' without an approved Approval record.",
                    )

            if params.new_status == "Completed":
                has_po = db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr.id).first()
                if has_po is None:
                    return _safe_error(
                        "AUTHORIZATION_REQUIRED",
                        "Cannot transition to 'Completed' without an authorized PurchaseOrder.",
                    )

            pr.status = params.new_status
            record_audit_log(
                db,
                action="procurement.status_update",
                entity_type="PurchaseRequest",
                entity_id=pr.id,
                details={"old_status": old_status, "new_status": params.new_status, "reason": params.reason},
                actor_email="procureai-mcp",
                actor_role="mcp",
            )
            db.commit()
            return {"ok": True, "request_code": pr.request_code, "old_status": old_status, "new_status": params.new_status}
    except Exception:
        logger.exception("Error in update_procurement_status")
        return _safe_error("DATABASE_ERROR", "Unable to update procurement status.")


def tool_send_purchase_order(po_number: str) -> dict[str, Any]:
    """APPROVAL-GATED TOOL: Record simulated demo PO dispatch (never sends real financial transactions)."""
    try:
        params = SendPurchaseOrderInput(po_number=po_number)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid po_number: {exc}")

    try:
        with _db_session() as db:
            po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == params.po_number).first()
            if po is None:
                return _safe_error("NOT_FOUND", f"PurchaseOrder {params.po_number} not found")
            approval = db.query(Approval).filter(Approval.id == po.approval_id, Approval.status == "approved").first()
            if approval is None:
                return _safe_error("AUTHORIZATION_REQUIRED", "Cannot dispatch PO without verified human approval.")
            if po.status == "sent":
                return {"ok": True, "idempotent_replay": True, "po_number": po.po_number, "status": po.status}
            po.status = "sent"
            pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == po.request_id).first()
            if pr:
                pr.status = "Completed"
            record_audit_log(
                db,
                action="purchase_order.send",
                entity_type="PurchaseOrder",
                entity_id=po.po_number,
                details={"status": "sent", "note": "Simulated dispatch for hackathon demo (no external transaction)."},
                actor_email="procureai-mcp",
                actor_role="mcp",
            )
            db.commit()
            return {"ok": True, "po_number": po.po_number, "status": po.status, "note": "Simulated demo dispatch recorded safely."}
    except Exception:
        logger.exception("Error in send_purchase_order")
        return _safe_error("DATABASE_ERROR", "Unable to dispatch purchase order.")


def tool_generate_procurement_report(request_id: int) -> dict[str, Any]:
    """Generate JSON summary and ReportLab PDF procurement report."""
    try:
        params = RequestIdInput(request_id=request_id)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid request_id: {exc}")

    try:
        with _db_session() as db:
            pdf_path = generate_procurement_pdf(db, params.request_id)
            summary = build_procurement_report_data(db, params.request_id)
            record_audit_log(
                db,
                action="report.generate",
                entity_type="PurchaseRequest",
                entity_id=params.request_id,
                details={"pdf_filename": pdf_path.name},
                actor_email="procureai-mcp",
                actor_role="mcp",
            )
            db.commit()
            return {
                "ok": True,
                "request_code": summary["request"]["request_code"],
                "pdf_filename": pdf_path.name,
                "recommended_vendor": summary["recommended_vendor"],
                "purchase_orders": summary["purchase_orders"],
            }
    except ValueError as exc:
        return _safe_error("NOT_FOUND", str(exc))
    except Exception:
        logger.exception("Error generating procurement report")
        return _safe_error("REPORT_ERROR", "Unable to generate procurement report.")


def tool_notify_procurement_officer(request_id: int, subject: str, message: str) -> dict[str, Any]:
    """Record an in-app notification in the audit log for the procurement officer."""
    try:
        params = NotifyOfficerInput(request_id=request_id, subject=subject, message=message)
    except Exception as exc:
        return _safe_error("VALIDATION_ERROR", f"Invalid notification input: {exc}")

    try:
        with _db_session() as db:
            record_audit_log(
                db,
                action="notification.procurement_officer",
                entity_type="PurchaseRequest",
                entity_id=params.request_id,
                details={"subject": params.subject, "message": params.message},
                actor_email="procureai-mcp",
                actor_role="mcp",
            )
            db.commit()
            return {"ok": True, "delivered": True, "request_id": params.request_id, "subject": params.subject}
    except Exception:
        logger.exception("Error in notify_procurement_officer")
        return _safe_error("DATABASE_ERROR", "Unable to record notification.")
