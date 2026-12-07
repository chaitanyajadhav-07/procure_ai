"""SQLite-backed procurement memory with relevance scoring, recency weighting, and provenance.

Note: This is an application-level SQLite procurement memory system, distinct
from TrueForge's native cloud MemoryConfig (which requires ZEP_API_KEY).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.procurement import (
    Approval,
    PurchaseOrder,
    PurchaseRequest,
    Quotation,
    Vendor,
    VendorHistory,
)


def _recency_weight(dt: datetime | None) -> float:
    if dt is None:
        return 0.5
    now = datetime.now(timezone.utc)
    ts = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    days_ago = max(0.0, (now - ts).total_seconds() / 86400.0)
    return round(1.0 / (1.0 + days_ago / 90.0), 3)


def retrieve_relevant_procurement_memory(
    db: Session,
    *,
    request_id: int | None = None,
    category: str | None = None,
    vendor_id: int | None = None,
) -> dict[str, Any]:
    """Retrieve relevant historical procurement facts separated from current quotation facts."""
    req = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first() if request_id else None
    target_category = category or (req.category if req else None)

    # 1. Relevant VendorHistory with relevance + recency scoring
    hq = db.query(VendorHistory)
    if target_category:
        hq = hq.filter(VendorHistory.category.ilike(f"%{target_category}%"))
    if vendor_id is not None:
        hq = hq.filter(VendorHistory.vendor_id == vendor_id)
    history_rows = hq.all()

    scored_history: list[dict[str, Any]] = []
    for h in history_rows:
        vendor = db.query(Vendor).filter(Vendor.id == h.vendor_id).first()
        recency = _recency_weight(h.recorded_at)
        cat_match = 1.0 if (target_category and h.category.lower() == target_category.lower()) else 0.5
        qty_similarity = 1.0
        if req and req.quantity > 0:
            qty_similarity = max(0.2, 1.0 - abs(h.quantity - req.quantity) / max(req.quantity, h.quantity))
        relevance = round(0.5 * cat_match + 0.3 * recency + 0.2 * qty_similarity, 3)

        scored_history.append(
            {
                "source": f"vendor_history#{h.id} ({h.request_code})",
                "vendor_id": h.vendor_id,
                "vendor_name": vendor.name if vendor else f"Vendor #{h.vendor_id}",
                "category": h.category,
                "product_summary": h.product_summary,
                "historical_unit_price": h.quoted_unit_price,
                "promised_delivery_days": h.promised_delivery_days,
                "actual_delivery_days": h.actual_delivery_days,
                "delivered_on_time": h.delivered_on_time,
                "quality_rating": h.quality_rating,
                "outcome": h.outcome,
                "relevance_score": relevance,
                "recency_weight": recency,
                "notes": h.notes,
                "is_historical_fact": True,
            }
        )
    scored_history.sort(key=lambda x: x["relevance_score"], reverse=True)

    # 2. Human rejection reasons (prioritized for current request or category)
    rej_q = db.query(Approval).filter(Approval.status == "rejected")
    if request_id is not None:
        rej_q = rej_q.filter(Approval.request_id == request_id)
    elif vendor_id is not None:
        rej_q = rej_q.filter(Approval.vendor_id == vendor_id)
    rejections = rej_q.order_by(Approval.decided_at.desc()).limit(5).all()

    # 3. Similar past requests & completed POs
    req_q = db.query(PurchaseRequest)
    if target_category:
        req_q = req_q.filter(PurchaseRequest.category.ilike(f"%{target_category}%"))
    if request_id is not None:
        req_q = req_q.filter(PurchaseRequest.id != request_id)
    similar_requests = req_q.order_by(PurchaseRequest.id.desc()).limit(5).all()

    po_rows = db.query(PurchaseOrder).order_by(PurchaseOrder.created_at.desc()).limit(5).all()
    hist_prices = [h["historical_unit_price"] for h in scored_history if h["historical_unit_price"]]
    avg_hist_price = round(sum(hist_prices) / len(hist_prices), 2) if hist_prices else None

    return {
        "memory_backend": "sqlite_application_memory",
        "disclaimer": "Historical facts are retrieved from SQLite for context only and never override current quotation prices.",
        "filter_context": {"request_id": request_id, "category": target_category, "vendor_id": vendor_id},
        "historical_benchmark_unit_price": avg_hist_price,
        "relevant_vendor_history": scored_history[:8],
        "human_rejections": [
            {
                "source": f"approval#{a.id}",
                "request_id": a.request_id,
                "vendor_id": a.vendor_id,
                "reason": a.decision_reason,
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            }
            for a in rejections
        ],
        "similar_past_requests": [
            {
                "source": f"purchase_request#{r.id} ({r.request_code})",
                "request_code": r.request_code,
                "category": r.category,
                "quantity": r.quantity,
                "budget": r.budget,
                "status": r.status,
            }
            for r in similar_requests
        ],
        "recent_purchase_orders": [
            {
                "source": f"purchase_order#{po.po_number}",
                "po_number": po.po_number,
                "vendor_id": po.vendor_id,
                "total_amount": po.total_amount,
                "status": po.status,
            }
            for po in po_rows
        ],
    }
