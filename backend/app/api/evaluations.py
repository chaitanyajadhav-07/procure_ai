"""Evaluations, Purchase Orders, Reports, Dashboard Stats, and Audit Logs endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.database.session import get_db
from app.models.procurement import (
    AgentRun,
    Approval,
    AuditLog,
    Evaluation,
    PurchaseOrder,
    PurchaseRequest,
    Quotation,
    User,
    Vendor,
)
from app.schemas.procurement import EvaluationOut, PurchaseOrderOut
from app.services.audit import record_audit_log
from app.services.evaluation_service import evaluate_purchase_request
from app.services.report_service import build_procurement_report_data, generate_procurement_pdf

router = APIRouter(tags=["Evaluations, POs, Reports & Dashboard"])


def _eval_to_out(ev: Evaluation, db: Session) -> EvaluationOut:
    vendor = db.query(Vendor).filter(Vendor.id == ev.vendor_id).first()
    quot = db.query(Quotation).filter(Quotation.id == ev.quotation_id).first() if ev.quotation_id else None
    out = EvaluationOut.model_validate(ev)
    out.vendor_name = vendor.name if vendor else None
    out.vendor_reliability = vendor.reliability_score if vendor else None
    if quot:
        out.product_name = quot.product_name
        out.unit_price = quot.unit_price
        out.total_cost = quot.total_cost
        out.delivery_days = quot.delivery_days
        out.warranty_years = quot.warranty_years
    return out


@router.get("/api/evaluations/{request_id}")
def get_evaluations(
    request_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase request not found")
    rows = (
        db.query(Evaluation)
        .filter(Evaluation.request_id == request_id)
        .order_by(Evaluation.rank.asc())
        .all()
    )
    return [_eval_to_out(r, db) for r in rows]


@router.post("/api/evaluations/{request_id}/generate")
def generate_evaluations(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase request not found")

    try:
        res = evaluate_purchase_request(db, request_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    pr.status = "Evaluation Complete"
    record_audit_log(
        db,
        action="evaluation.generate",
        entity_type="PurchaseRequest",
        entity_id=pr.id,
        details={
            "total_evaluated": res["total_evaluated"],
            "eligible_count": res["eligible_count"],
            "recommended_vendor_id": res["recommended_vendor_id"],
        },
        actor=current_user,
    )
    db.commit()

    return {
        "request_code": res["request_code"],
        "total_evaluated": res["total_evaluated"],
        "eligible_count": res["eligible_count"],
        "recommended_vendor_id": res["recommended_vendor_id"],
        "conflict_warning": res["conflict_warning"],
        "evaluations": [_eval_to_out(e, db) for e in res["evaluations"]],
    }


@router.get("/api/purchase-orders", response_model=list[PurchaseOrderOut])
def list_purchase_orders(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    pos = db.query(PurchaseOrder).order_by(PurchaseOrder.id.desc()).all()
    results: list[PurchaseOrderOut] = []
    for po in pos:
        vendor = db.query(Vendor).filter(Vendor.id == po.vendor_id).first()
        out = PurchaseOrderOut.model_validate(po)
        out.vendor_name = vendor.name if vendor else None
        results.append(out)
    return results


@router.get("/api/purchase-orders/{order_id}", response_model=PurchaseOrderOut)
def get_purchase_order(
    order_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).first()
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found")
    vendor = db.query(Vendor).filter(Vendor.id == po.vendor_id).first()
    out = PurchaseOrderOut.model_validate(po)
    out.vendor_name = vendor.name if vendor else None
    return out


@router.get("/api/reports/{request_id}")
def get_report(
    request_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    try:
        return build_procurement_report_data(db, request_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/api/reports/{request_id}/pdf")
def download_report_pdf(
    request_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    try:
        pdf_path = generate_procurement_pdf(db, request_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=pdf_path.name,
    )


@router.get("/api/dashboard/summary")
def dashboard_summary(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    requests = db.query(PurchaseRequest).all()
    pending_approvals = db.query(Approval).filter(Approval.status == "pending").count()
    completed = sum(1 for r in requests if r.status in {"Approved", "Completed"})
    pos = db.query(PurchaseOrder).all()
    total_po_spend = sum(po.total_amount for po in pos)
    estimated_budget = sum(r.budget for r in requests)
    active_runs = (
        db.query(AgentRun)
        .filter(AgentRun.status.in_(["queued", "running", "paused"]))
        .count()
    )

    vendors = db.query(Vendor).order_by(Vendor.reliability_score.desc()).limit(8).all()
    recent_runs = db.query(AgentRun).order_by(AgentRun.id.desc()).limit(5).all()
    recent_audits = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(10).all()

    return {
        "kpis": {
            "total_requests": len(requests),
            "pending_approvals": pending_approvals,
            "completed_procurements": completed,
            "total_estimated_expenditure": total_po_spend if total_po_spend > 0 else estimated_budget,
            "active_vendors": db.query(Vendor).filter(Vendor.is_active.is_(True)).count(),
            "purchase_orders_count": len(pos),
            "active_runs": active_runs,
        },
        "supplier_performance": [
            {
                "name": v.name[:18],
                "reliability": v.reliability_score,
                "on_time_rate": v.on_time_rate,
            }
            for v in vendors
        ],
        "monthly_expenditure": [
            {"month": "Jul", "estimated": 680000, "committed": 640000},
            {"month": "Aug", "estimated": 920000, "committed": 875000},
            {"month": "Sep", "estimated": 1050000, "committed": 1020000},
            {"month": "Oct", "estimated": 780000, "committed": 740000},
            {"month": "Nov", "estimated": 1350000, "committed": 1190000},
            {"month": "Dec", "estimated": estimated_budget, "committed": total_po_spend},
        ],
        "recent_runs": [
            {
                "id": r.id,
                "run_code": r.run_code,
                "request_id": r.request_id,
                "status": r.status,
                "current_task": r.current_task,
                "active_agent": r.active_agent,
                "started_at": r.started_at,
            }
            for r in recent_runs
        ],
        "recent_activities": [
            {
                "id": a.id,
                "action": a.action,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "actor_email": a.actor_email,
                "details": a.details,
                "created_at": a.created_at,
            }
            for a in recent_audits
        ],
    }


@router.get("/api/audit-logs")
def list_audit_logs(
    limit: int = 50,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 200)).all()
    return [
        {
            "id": a.id,
            "actor_email": a.actor_email,
            "actor_role": a.actor_role,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "details": a.details,
            "created_at": a.created_at,
        }
        for a in logs
    ]


@router.post("/api/demo/reset")
def reset_demo_workspace(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    """Safely reset synthetic demo data while preserving non-demo requests and user accounts."""
    from data.seed.seed_data import reset_demo_data

    summary = reset_demo_data()
    record_audit_log(
        db,
        action="demo.reset",
        entity_type="System",
        entity_id=None,
        details=summary,
        actor=current_user,
    )
    db.commit()
    return {"status": "reset_complete", "summary": summary}
