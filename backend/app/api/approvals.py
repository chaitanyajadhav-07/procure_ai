"""Approval Center endpoints with atomic concurrency locks, integrity checks, and TrueForge resume recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user, require_roles
from app.database.session import SessionLocal, get_db
from app.models.procurement import Approval, Evaluation, PurchaseOrder, PurchaseRequest, Quotation, User, Vendor
from app.schemas.procurement import ApprovalDecisionIn, ApprovalOut
from app.services.audit import record_audit_log
from app.services.trueforge_service import resume_trueforge_after_approval

router = APIRouter(prefix="/api/approvals", tags=["Approvals"])


def _approval_to_out(ap: Approval, db: Session) -> ApprovalOut:
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == ap.request_id).first()
    vendor = db.query(Vendor).filter(Vendor.id == ap.vendor_id).first()
    out = ApprovalOut.model_validate(ap)
    out.request_code = pr.request_code if pr else None
    out.request_title = pr.title if pr else None
    out.vendor_name = vendor.name if vendor else None
    return out


@router.get("/pending", response_model=list[ApprovalOut])
def list_pending_approvals(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    rows = db.query(Approval).filter(Approval.status == "pending").order_by(Approval.created_at.desc()).all()
    return [_approval_to_out(r, db) for r in rows]


@router.get("", response_model=list[ApprovalOut])
def list_all_approvals(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    rows = db.query(Approval).order_by(Approval.created_at.desc()).all()
    return [_approval_to_out(r, db) for r in rows]


@router.post("/prepare/{request_id}", response_model=ApprovalOut, status_code=status.HTTP_201_CREATED)
def prepare_manual_approval(
    request_id: int,
    vendor_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    """Prepare a PO approval checkpoint bound to exact request, vendor, quotation, and evaluation version."""
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase request not found")

    existing = db.query(Approval).filter(Approval.request_id == pr.id, Approval.status == "pending").first()
    if existing:
        if existing.evaluation_version == pr.evaluation_version:
            return _approval_to_out(existing, db)
        existing.status = "superseded"
        db.flush()

    q = db.query(Evaluation).filter(Evaluation.request_id == pr.id, Evaluation.is_eligible.is_(True))
    if vendor_id is not None:
        q = q.filter(Evaluation.vendor_id == vendor_id)
    else:
        q = q.filter(Evaluation.risk_level != "High")
    ev = q.order_by(Evaluation.rank.asc()).first()
    if ev is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No eligible Low/Medium-risk evaluated vendor found. Specify vendor_id explicitly for escalation.",
        )

    quot = db.query(Quotation).filter(Quotation.id == ev.quotation_id).first() if ev.quotation_id else None
    total_amount = float(quot.total_cost) if (quot and quot.total_cost) else pr.budget

    approval = Approval(
        request_id=pr.id,
        vendor_id=ev.vendor_id,
        quotation_id=ev.quotation_id,
        evaluation_id=ev.id,
        evaluation_version=pr.evaluation_version,
        tool_name="create_purchase_order",
        tool_arguments={"request_id": pr.id, "vendor_id": ev.vendor_id, "quotation_id": ev.quotation_id},
        total_amount=total_amount,
        risk_level=ev.risk_level,
        risk_warnings=[f"[{rf.get('severity')}] {rf.get('message')}" for rf in (ev.risk_findings or [])],
        evaluation_summary=ev.explanation,
        status="pending",
        resume_status="not_applicable",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.add(approval)
    pr.status = "Awaiting Approval"
    db.flush()
    record_audit_log(
        db,
        action="approval.prepare",
        entity_type="Approval",
        entity_id=approval.id,
        details={
            "request_code": pr.request_code,
            "vendor_id": ev.vendor_id,
            "quotation_id": ev.quotation_id,
            "evaluation_id": ev.id,
            "total_amount": total_amount,
        },
        actor=current_user,
    )
    db.commit()
    db.refresh(approval)
    return _approval_to_out(approval, db)


def _resume_in_background(approval_id: int, approved: bool, reason: str | None) -> None:
    db = SessionLocal()
    try:
        ap = db.query(Approval).filter(Approval.id == approval_id).first()
        if ap:
            resume_trueforge_after_approval(db, ap, approved, reason)
    finally:
        db.close()


@router.post("/{approval_id}/respond", response_model=ApprovalOut)
def respond_to_approval(
    approval_id: int,
    payload: ApprovalDecisionIn,
    background_tasks: BackgroundTasks,
    sync_resume: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    """Atomically approve or reject a pending checkpoint and resume TrueForge execution."""
    approval = db.query(Approval).filter(Approval.id == approval_id).first()
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval record not found")
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval is already '{approval.status}' (duplicate decision ignored).",
        )

    if payload.decision == "rejected" and not (payload.reason and payload.reason.strip()):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A rejection reason is required.")

    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == approval.request_id).first()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase request not found")

    now = datetime.now(timezone.utc)
    if approval.expires_at is not None:
        exp = approval.expires_at if approval.expires_at.tzinfo else approval.expires_at.replace(tzinfo=timezone.utc)
        if exp < now:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Approval checkpoint has expired. Re-run evaluation to create a fresh checkpoint.",
            )

    if approval.evaluation_version != pr.evaluation_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evaluation changed after this approval checkpoint was created. Fresh approval is required.",
        )

    # Separation of duties: the requester cannot approve their own request (Admin override is audited).
    self_approval = pr.created_by is not None and pr.created_by == current_user.id
    if self_approval and get_settings().enforce_separation_of_duties:
        if current_user.role != "Admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Separation of duties: you cannot approve or reject a request you created. Ask another approver.",
            )

    reason_text = payload.reason.strip() if payload.reason else "Approved by Procurement Officer"
    has_trueforge_turn = bool(
        approval.trueforge_session_id and approval.trueforge_turn_id and approval.trueforge_tool_call_id
    )
    initial_resume_status = "pending_resume" if has_trueforge_turn else "not_applicable"

    # Atomic conditional update prevents concurrent double-approval race conditions
    stmt = (
        update(Approval)
        .where(Approval.id == approval_id, Approval.status == "pending")
        .values(
            status=payload.decision,
            decided_by=current_user.id,
            decision_reason=reason_text,
            decided_at=now,
            resume_status=initial_resume_status,
        )
    )
    res = db.execute(stmt)
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval state changed concurrently; duplicate submission rejected.",
        )

    approved = payload.decision == "approved"
    if not approved:
        pr.status = "Rejected"

    record_audit_log(
        db,
        action=f"approval.{payload.decision}",
        entity_type="Approval",
        entity_id=approval.id,
        details={
            "request_id": approval.request_id,
            "reason": reason_text,
            "self_approval_admin_override": bool(self_approval),
        },
        actor=current_user,
    )
    db.commit()
    db.refresh(approval)

    if has_trueforge_turn:
        if sync_resume:
            resume_trueforge_after_approval(db, approval, approved, reason_text)
        else:
            background_tasks.add_task(_resume_in_background, approval.id, approved, reason_text)
    elif approved:
        from tools.procurement_tools import tool_create_purchase_order

        po_res = tool_create_purchase_order(pr.id, approval.vendor_id, approval.quotation_id)
        if not po_res.get("ok"):
            approval.resume_status = "resume_failed"
            approval.resume_error = po_res.get("error", "PO creation blocked by policy")
            db.commit()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=po_res.get("error"))

    db.refresh(approval)
    return _approval_to_out(approval, db)


@router.post("/{approval_id}/retry-resume", response_model=ApprovalOut)
def retry_trueforge_resume(
    approval_id: int,
    sync_resume: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    """Recover and retry a failed TrueForge turn resume after an approval was recorded."""
    approval = db.query(Approval).filter(Approval.id == approval_id).first()
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval record not found")
    if approval.status not in {"approved", "rejected"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only decided approvals can be resumed.")
    if approval.resume_status == "po_created":
        return _approval_to_out(approval, db)

    approved = approval.status == "approved"
    if approval.trueforge_session_id and approval.trueforge_turn_id and approval.trueforge_tool_call_id:
        if sync_resume:
            resume_trueforge_after_approval(db, approval, approved, approval.decision_reason)
    elif approved:
        from tools.procurement_tools import tool_create_purchase_order

        po_res = tool_create_purchase_order(approval.request_id, approval.vendor_id, approval.quotation_id)
        if po_res.get("ok"):
            approval.resume_status = "po_created"
            approval.resume_error = None
        else:
            approval.resume_status = "resume_failed"
            approval.resume_error = po_res.get("error")

    record_audit_log(
        db,
        action="approval.retry_resume",
        entity_type="Approval",
        entity_id=approval.id,
        details={"resume_status": approval.resume_status},
        actor=current_user,
    )
    db.commit()
    db.refresh(approval)
    return _approval_to_out(approval, db)
