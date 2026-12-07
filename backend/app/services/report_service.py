"""Procurement report generation service (JSON summary & ReportLab PDF export with audit trail)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.procurement import (
    Approval,
    AuditLog,
    Evaluation,
    PurchaseOrder,
    PurchaseRequest,
    Quotation,
    Vendor,
)


def build_procurement_report_data(db: Session, request_id: int) -> dict[str, Any]:
    """Assemble full structured procurement report including score breakdown, risks, approvals, POs, and audit trail."""
    req = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
    if req is None:
        raise ValueError(f"PurchaseRequest {request_id} not found")

    evals = (
        db.query(Evaluation)
        .filter(Evaluation.request_id == req.id)
        .order_by(Evaluation.rank.asc())
        .all()
    )
    approvals = (
        db.query(Approval)
        .filter(Approval.request_id == req.id)
        .order_by(Approval.created_at.asc())
        .all()
    )
    pos = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.request_id == req.id)
        .order_by(PurchaseOrder.created_at.asc())
        .all()
    )

    # Gather related audit events
    audit_rows = (
        db.query(AuditLog)
        .filter(
            (AuditLog.entity_id == str(req.id))
            | (AuditLog.entity_id.in_([str(a.id) for a in approvals]))
            | (AuditLog.entity_id.in_([po.po_number for po in pos]))
        )
        .order_by(AuditLog.created_at.desc())
        .limit(20)
        .all()
    )

    comparison_rows: list[dict[str, Any]] = []
    risk_findings: list[dict[str, Any]] = []
    for ev in evals:
        vendor = db.query(Vendor).filter(Vendor.id == ev.vendor_id).first()
        quot = db.query(Quotation).filter(Quotation.id == ev.quotation_id).first() if ev.quotation_id else None
        vname = vendor.name if vendor else f"Vendor #{ev.vendor_id}"
        comparison_rows.append(
            {
                "rank": ev.rank,
                "vendor_id": ev.vendor_id,
                "vendor_name": vname,
                "is_demo_data": vendor.is_demo_data if vendor else True,
                "product_name": quot.product_name if quot else "-",
                "unit_price": quot.unit_price if quot else None,
                "total_cost": quot.total_cost if quot else None,
                "is_estimated_total": quot.is_estimated_total if quot else False,
                "delivery_days": quot.delivery_days if quot else None,
                "warranty_years": quot.warranty_years if quot else None,
                "spec_score": ev.spec_score,
                "cost_score": ev.cost_score,
                "delivery_score": ev.delivery_score,
                "reliability_score": ev.reliability_score,
                "final_score": ev.final_score,
                "is_eligible": ev.is_eligible,
                "eligibility_reasons": ev.eligibility_reasons,
                "risk_level": ev.risk_level,
                "explanation": ev.explanation,
            }
        )
        for rf in ev.risk_findings or []:
            risk_findings.append({"vendor_name": vname, **rf})

    recommended_row = next((r for r in comparison_rows if r["is_eligible"] and r["risk_level"] != "High"), None)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "request": {
            "id": req.id,
            "request_code": req.request_code,
            "title": req.title,
            "raw_text": req.raw_text,
            "category": req.category,
            "quantity": req.quantity,
            "budget": req.budget,
            "currency": req.currency,
            "delivery_days": req.delivery_days,
            "warranty_years": req.warranty_years,
            "mandatory_specs": req.mandatory_specs,
            "status": req.status,
            "evaluation_version": req.evaluation_version,
            "is_demo_data": req.is_demo_data,
        },
        "recommended_vendor": recommended_row,
        "vendor_comparison": comparison_rows,
        "risk_findings": risk_findings,
        "approvals": [
            {
                "id": a.id,
                "status": a.status,
                "resume_status": a.resume_status,
                "tool_name": a.tool_name,
                "total_amount": a.total_amount,
                "decision_reason": a.decision_reason,
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            }
            for a in approvals
        ],
        "purchase_orders": [
            {
                "po_number": po.po_number,
                "item_description": po.item_description,
                "quantity": po.quantity,
                "unit_price": po.unit_price,
                "subtotal": po.subtotal,
                "tax_amount": po.tax_amount,
                "shipping_cost": po.shipping_cost,
                "total_amount": po.total_amount,
                "status": po.status,
                "created_at": po.created_at.isoformat(),
            }
            for po in pos
        ],
        "audit_trail": [
            {
                "action": al.action,
                "actor_email": al.actor_email,
                "entity_type": al.entity_type,
                "entity_id": al.entity_id,
                "created_at": al.created_at.isoformat(),
            }
            for al in audit_rows
        ],
        "disclaimer": "Generated by ProcureAI. Synthetic demonstration records (is_demo_data=true) do not represent real-world suppliers.",
    }


def generate_procurement_pdf(db: Session, request_id: int) -> Path:
    """Generate and persist a downloadable PDF procurement report using ReportLab."""
    report = build_procurement_report_data(db, request_id)
    settings = get_settings()
    req_code = report["request"]["request_code"]
    pdf_path = settings.reports_dir / f"{req_code}_procurement_report.pdf"

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    elements: list[Any] = []

    elements.append(Paragraph(f"ProcureAI — Procurement Intelligence Report ({req_code})", styles["Title"]))
    elements.append(Paragraph(f"Generated: {report['generated_at']} | Eval Version: v{report['request']['evaluation_version']}", styles["Normal"]))
    elements.append(Spacer(1, 5 * mm))

    req_info = report["request"]
    elements.append(Paragraph("1. Purchase Request Summary", styles["Heading2"]))
    req_table = Table(
        [
            ["Request Code", req_info["request_code"], "Status", req_info["status"]],
            ["Category", req_info["category"], "Quantity", str(req_info["quantity"])],
            ["Budget", f"{req_info['currency']} {req_info['budget']:,.2f}", "Max Delivery", f"{req_info['delivery_days']} days"],
            ["Min Warranty", f"{req_info['warranty_years']} years", "Mandatory Specs", str(req_info["mandatory_specs"])],
        ],
        colWidths=[32 * mm, 55 * mm, 32 * mm, 55 * mm],
    )
    req_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EFF6FF")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EFF6FF")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(req_table)
    elements.append(Spacer(1, 5 * mm))

    elements.append(Paragraph("2. Recommended Supplier", styles["Heading2"]))
    rec = report["recommended_vendor"]
    if rec:
        elements.append(
            Paragraph(
                f"<b>{rec['vendor_name']}</b> {'[Demo Data]' if rec['is_demo_data'] else ''} — {rec['product_name']} | "
                f"Total: INR {rec['total_cost']:,.2f} | Score: {rec['final_score']}/100 | Risk: {rec['risk_level']}<br/>"
                f"{rec['explanation']}",
                styles["Normal"],
            )
        )
    else:
        elements.append(Paragraph("No eligible Low/Medium-risk supplier met all mandatory constraints.", styles["Normal"]))
    elements.append(Spacer(1, 5 * mm))

    elements.append(Paragraph("3. Vendor Comparison &amp; Score Breakdown", styles["Heading2"]))
    comp_data = [["Rank", "Vendor", "Product", "Total (INR)", "Spec/Cost/Del/Rel", "Score", "Risk", "Eligible"]]
    for row in report["vendor_comparison"]:
        comp_data.append(
            [
                str(row["rank"] or "-"),
                row["vendor_name"][:18],
                row["product_name"][:18],
                f"{row['total_cost']:,.0f}" if row["total_cost"] is not None else "Unconfirmed",
                f"{row['spec_score']:.0f}/{row['cost_score']:.0f}/{row['delivery_score']:.0f}/{row['reliability_score']:.0f}",
                f"{row['final_score']:.1f}",
                row["risk_level"],
                "Yes" if row["is_eligible"] else "No",
            ]
        )
    comp_table = Table(comp_data, colWidths=[10 * mm, 32 * mm, 32 * mm, 22 * mm, 32 * mm, 14 * mm, 16 * mm, 16 * mm])
    comp_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(comp_table)
    elements.append(Spacer(1, 5 * mm))

    elements.append(Paragraph("4. Risk Assessment Findings", styles["Heading2"]))
    for rf in report["risk_findings"][:12]:
        elements.append(
            Paragraph(
                f"• <b>[{rf['severity']}] {rf['vendor_name']} — {rf['category']}</b>: {rf['message']} ({rf['evidence']})",
                styles["Normal"],
            )
        )
    elements.append(Spacer(1, 5 * mm))

    elements.append(Paragraph("5. Approvals &amp; Purchase Orders", styles["Heading2"]))
    if report["approvals"]:
        for ap in report["approvals"]:
            elements.append(
                Paragraph(
                    f"• Approval #{ap['id']} ({ap['tool_name']}): <b>{ap['status'].upper()}</b> "
                    f"(Resume: {ap['resume_status']}) | Amount: INR {ap['total_amount']:,.2f} | "
                    f"Reason: {ap['decision_reason'] or 'N/A'}",
                    styles["Normal"],
                )
            )
    else:
        elements.append(Paragraph("No approval records recorded yet.", styles["Normal"]))

    if report["purchase_orders"]:
        for po in report["purchase_orders"]:
            elements.append(
                Paragraph(
                    f"• PO <b>{po['po_number']}</b> ({po['status']}): {po['quantity']} × {po['item_description']} — "
                    f"Total INR {po['total_amount']:,.2f}",
                    styles["Normal"],
                )
            )

    elements.append(Spacer(1, 5 * mm))
    elements.append(Paragraph("6. Audit Trail", styles["Heading2"]))
    for al in report["audit_trail"][:10]:
        elements.append(
            Paragraph(
                f"• {al['created_at']} — <b>{al['action']}</b> ({al['entity_type']} #{al['entity_id']}) by {al['actor_email']}",
                styles["Normal"],
            )
        )

    elements.append(Spacer(1, 6 * mm))
    elements.append(Paragraph(f"<i>{report['disclaimer']}</i>", styles["Normal"]))
    doc.build(elements)
    return pdf_path
