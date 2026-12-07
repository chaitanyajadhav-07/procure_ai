"""Quotation upload, SHA-256 duplicate protection, magic-byte validation, and document endpoints."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user, require_roles
from app.database.session import get_db
from app.models.procurement import Document, Quotation, User, Vendor
from app.schemas.procurement import QuotationOut
from app.services.audit import record_audit_log
from app.services.quotation_parser import ALLOWED_MIME_BY_EXT, compute_sha256, parse_quotation_file

router = APIRouter(tags=["Quotations & Documents"])


def _quotation_to_out(q: Quotation, db: Session) -> QuotationOut:
    vendor = db.query(Vendor).filter(Vendor.id == q.vendor_id).first()
    out = QuotationOut.model_validate(q)
    out.vendor_name = vendor.name if vendor else None
    return out


@router.post("/api/quotations/upload", status_code=status.HTTP_201_CREATED)
async def upload_quotation(
    file: UploadFile = File(...),
    request_id: int | None = Form(default=None),
    vendor_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin", "Procurement Officer")),
):
    settings = get_settings()
    filename = Path(file.filename or "quotation").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf, .xlsx, and .csv quotation files are supported.",
        )

    if file.content_type and file.content_type.lower() not in ALLOWED_MIME_BY_EXT[ext]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"MIME type '{file.content_type}' is not valid for '{ext}' files.",
        )

    content = await file.read()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {settings.max_upload_size_mb} MB upload limit.",
        )
    if len(content) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

    header = content[:16]
    if ext == ".pdf" and not header.startswith(b"%PDF"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF signature: file header does not start with %PDF.",
        )
    if ext == ".xlsx" and not header.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid XLSX signature: OOXML ZIP header missing.",
        )
    if ext == ".csv" and b"\x00" in content[:512]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid CSV file: binary null bytes detected.",
        )

    # Check SHA-256 duplicate BEFORE saving new quotation record
    sha = hashlib.sha256(content).hexdigest()
    dup_q = db.query(Document).filter(Document.sha256_hash == sha)
    if request_id is not None:
        dup_q = dup_q.filter(Document.request_id == request_id)
    existing_doc = dup_q.first()
    if existing_doc is not None:
        existing_quot = db.query(Quotation).filter(Quotation.document_id == existing_doc.id).first()
        record_audit_log(
            db,
            action="quotation.duplicate_blocked",
            entity_type="Document",
            entity_id=existing_doc.id,
            details={"filename": filename, "sha256": sha},
            actor=current_user,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": f"Duplicate document detected: '{filename}' matches already uploaded '{existing_doc.filename}' (SHA-256 identical).",
                "existing_document_id": existing_doc.id,
                "existing_quotation_id": existing_quot.id if existing_quot else None,
            },
        )

    safe_name = f"UP-{uuid.uuid4().hex[:8]}_{filename}"
    dest = settings.upload_dir / safe_name
    dest.write_bytes(content)

    parsed = parse_quotation_file(dest, content_type=file.content_type)

    resolved_vendor = None
    if vendor_id is not None:
        resolved_vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    if resolved_vendor is None and parsed.vendor_name:
        resolved_vendor = db.query(Vendor).filter(Vendor.name.ilike(f"%{parsed.vendor_name}%")).first()
    if resolved_vendor is None:
        resolved_vendor = db.query(Vendor).first()
    if resolved_vendor is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No vendor found or matched for quotation.")

    doc = Document(
        request_id=request_id,
        vendor_id=resolved_vendor.id,
        filename=filename,
        file_path=str(dest),
        file_type=ext.lstrip("."),
        file_size_bytes=len(content),
        sha256_hash=compute_sha256(dest),
        parse_status=parsed.parse_status,
        parse_error=parsed.error_message,
        extracted_metadata={
            "vendor_name": parsed.vendor_name,
            "product_name": parsed.product_name,
            "missing_fields": parsed.missing_fields,
            "prompt_injection_detected": parsed.prompt_injection_detected,
        },
        is_demo_data=False,
        uploaded_by=current_user.id,
    )
    db.add(doc)
    db.flush()

    qcode = f"QT-UP-{uuid.uuid4().hex[:6].upper()}"
    quot = Quotation(
        quotation_code=qcode,
        request_id=request_id,
        vendor_id=resolved_vendor.id,
        document_id=doc.id,
        category=parsed.category or resolved_vendor.category,
        product_name=parsed.product_name or f"Uploaded Quotation ({filename})",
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
        is_demo_data=False,
    )
    db.add(quot)
    db.flush()

    record_audit_log(
        db,
        action="quotation.upload",
        entity_type="Quotation",
        entity_id=quot.id,
        details={"filename": filename, "parse_status": parsed.parse_status, "vendor_id": resolved_vendor.id},
        actor=current_user,
    )
    db.commit()
    db.refresh(quot)
    return _quotation_to_out(quot, db)


@router.get("/api/quotations", response_model=list[QuotationOut])
def list_quotations(
    request_id: int | None = None,
    category: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(Quotation)
    if request_id is not None:
        q = q.filter(Quotation.request_id == request_id)
    if category:
        q = q.filter(Quotation.category.ilike(f"%{category}%"))
    rows = q.order_by(Quotation.id.desc()).all()
    return [_quotation_to_out(r, db) for r in rows]


@router.get("/api/quotations/{quotation_id}", response_model=QuotationOut)
def get_quotation(
    quotation_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    quot = db.query(Quotation).filter(Quotation.id == quotation_id).first()
    if quot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quotation not found")
    return _quotation_to_out(quot, db)


@router.get("/api/documents")
def list_documents(
    request_id: int | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(Document)
    if request_id is not None:
        q = q.filter(Document.request_id == request_id)
    docs = q.order_by(Document.id.desc()).all()
    return [
        {
            "id": d.id,
            "request_id": d.request_id,
            "vendor_id": d.vendor_id,
            "filename": d.filename,
            "file_type": d.file_type,
            "file_size_bytes": d.file_size_bytes,
            "sha256_hash": d.sha256_hash,
            "parse_status": d.parse_status,
            "parse_error": d.parse_error,
            "extracted_metadata": d.extracted_metadata,
            "is_demo_data": d.is_demo_data,
            "created_at": d.created_at,
        }
        for d in docs
    ]
