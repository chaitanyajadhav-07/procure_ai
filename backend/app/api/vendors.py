"""Vendor and product management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.database.session import get_db
from app.models.procurement import Product, User, Vendor, VendorHistory
from app.schemas.procurement import ProductOut, VendorCreate, VendorHistoryOut, VendorOut, VendorUpdate
from app.services.audit import record_audit_log

router = APIRouter(prefix="/api/vendors", tags=["Vendors"])


@router.get("", response_model=list[VendorOut])
def list_vendors(
    category: str | None = Query(default=None),
    verified_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(Vendor)
    if category:
        q = q.filter(Vendor.category.ilike(f"%{category}%"))
    if verified_only:
        q = q.filter(Vendor.is_verified.is_(True))
    return q.order_by(Vendor.reliability_score.desc()).all()


@router.get("/{vendor_id}")
def get_vendor(
    vendor_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    if vendor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vendor not found")
    products = db.query(Product).filter(Product.vendor_id == vendor.id).all()
    history = (
        db.query(VendorHistory)
        .filter(VendorHistory.vendor_id == vendor.id)
        .order_by(VendorHistory.recorded_at.desc())
        .all()
    )
    return {
        "vendor": VendorOut.model_validate(vendor),
        "products": [ProductOut.model_validate(p) for p in products],
        "history": [VendorHistoryOut.model_validate(h) for h in history],
    }


@router.post("", response_model=VendorOut, status_code=status.HTTP_201_CREATED)
def create_vendor(
    payload: VendorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    if db.query(Vendor).filter(Vendor.vendor_code == payload.vendor_code).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Vendor code already exists")
    vendor = Vendor(**payload.model_dump())
    db.add(vendor)
    db.flush()
    record_audit_log(
        db,
        action="vendor.create",
        entity_type="Vendor",
        entity_id=vendor.id,
        details={"vendor_code": vendor.vendor_code, "name": vendor.name},
        actor=current_user,
    )
    db.commit()
    db.refresh(vendor)
    return vendor


@router.put("/{vendor_id}", response_model=VendorOut)
def update_vendor(
    vendor_id: int,
    payload: VendorUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    if vendor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vendor not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(vendor, field, value)
    record_audit_log(
        db,
        action="vendor.update",
        entity_type="Vendor",
        entity_id=vendor.id,
        details=payload.model_dump(exclude_unset=True),
        actor=current_user,
    )
    db.commit()
    db.refresh(vendor)
    return vendor
