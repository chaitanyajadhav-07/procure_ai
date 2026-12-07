"""Purchase Request endpoints including natural-language requirement parsing."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.database.session import get_db
from app.models.procurement import AgentRun, PurchaseRequest, User
from app.schemas.procurement import PurchaseRequestCreate, PurchaseRequestOut
from app.services.audit import record_audit_log
from app.services.requirement_parser import parse_natural_language_request

router = APIRouter(prefix="/api/requests", tags=["Purchase Requests"])


def _next_request_code(db: Session) -> str:
    count = db.query(PurchaseRequest).count()
    num = count + 1
    while db.query(PurchaseRequest).filter(PurchaseRequest.request_code == f"PR-{num:03d}").first():
        num += 1
    return f"PR-{num:03d}"


@router.post("/parse-nl")
def parse_nl_endpoint(
    payload: dict,
    _user: User = Depends(get_current_user),
):
    """Parse a natural-language purchase request into structured fields without saving."""
    raw_text = str(payload.get("raw_text", "")).strip()
    if not raw_text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="raw_text is required")
    return parse_natural_language_request(raw_text)


@router.post("", response_model=PurchaseRequestOut, status_code=status.HTTP_201_CREATED)
def create_purchase_request(
    payload: PurchaseRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    parsed = parse_natural_language_request(payload.raw_text)
    category = payload.category or parsed.get("category")
    quantity = payload.quantity or parsed.get("quantity")
    budget = payload.budget or parsed.get("budget")

    missing = []
    if not category:
        missing.append("category")
    if not quantity:
        missing.append("quantity")
    if not budget:
        missing.append("budget")
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Missing mandatory purchase requirement details. Please specify them instead of guessing.",
                "missing_fields": missing,
                "parsed": parsed,
            },
        )

    specs = payload.mandatory_specs if payload.mandatory_specs is not None else parsed.get("mandatory_specs", {})
    delivery_days = payload.delivery_days or parsed.get("delivery_days") or 15
    warranty_years = payload.warranty_years if payload.warranty_years is not None else (parsed.get("warranty_years") or 2)
    req_code = _next_request_code(db)
    title = payload.title or f"{category} Procurement ({quantity} Units)"

    pr = PurchaseRequest(
        request_code=req_code,
        title=title,
        raw_text=payload.raw_text,
        category=category,
        quantity=quantity,
        budget=budget,
        currency=payload.currency,
        mandatory_specs=specs,
        preferences=payload.preferences or {},
        delivery_days=delivery_days,
        warranty_years=warranty_years,
        status="Draft",
        created_by=current_user.id,
        is_demo_data=False,
    )
    db.add(pr)
    db.flush()

    record_audit_log(
        db,
        action="purchase_request.create",
        entity_type="PurchaseRequest",
        entity_id=pr.id,
        details={"request_code": pr.request_code, "category": pr.category, "quantity": pr.quantity, "budget": pr.budget},
        actor=current_user,
    )
    db.commit()
    db.refresh(pr)
    return pr


@router.get("", response_model=list[PurchaseRequestOut])
def list_purchase_requests(
    status_filter: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(PurchaseRequest)
    if status_filter:
        q = q.filter(PurchaseRequest.status == status_filter)
    return q.order_by(PurchaseRequest.id.desc()).all()


@router.get("/{request_id}", response_model=PurchaseRequestOut)
def get_purchase_request(
    request_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase request not found")
    return pr


@router.post("/{request_id}/execute")
def execute_purchase_request(
    request_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    """Trigger autonomous TrueForge orchestration for a purchase request."""
    from app.services.trueforge_service import start_procurement_orchestration

    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase request not found")

    run = start_procurement_orchestration(db, pr, current_user, background_tasks)
    return {
        "message": f"TrueForge procurement orchestration started for {pr.request_code}",
        "run_id": run.id,
        "run_code": run.run_code,
        "status": run.status,
    }
