"""Deterministic vendor evaluation, eligibility checking, and risk-gated recommendation."""

from __future__ import annotations

import statistics
from typing import Any

from sqlalchemy.orm import Session

from app.models.procurement import (
    Approval,
    Evaluation,
    Product,
    PurchaseRequest,
    Quotation,
    Vendor,
    VendorHistory,
)
from app.services.memory_service import retrieve_relevant_procurement_memory
from app.services.sandbox_executor import calculate_quotation_totals, calculate_weighted_vendor_score


def _check_mandatory_eligibility(
    db: Session,
    req: PurchaseRequest,
    quotation: Quotation,
    vendor: Vendor,
    verified_total: float | None,
) -> tuple[bool, list[str], float]:
    """Verify mandatory specifications, quantity, tax confirmation, budget, warranty, and delivery.

    Returns (is_eligible, failure_reasons, spec_score_0_to_100).
    """
    reasons: list[str] = []
    if quotation.parse_status in {"corrupted", "invalid", "duplicate"}:
        reasons.append(f"Quotation document is '{quotation.parse_status}' and excluded from automatic selection.")
        return False, reasons, 0.0

    if quotation.parse_status == "incomplete" or quotation.missing_fields:
        reasons.append(f"Incomplete quotation; missing fields: {', '.join(quotation.missing_fields)}")

    if not vendor.is_active:
        reasons.append("Vendor is currently inactive.")

    # Quantity validation (exact match required; never silently treat wrong quantity as matching)
    if quotation.quantity is None:
        reasons.append("Quoted quantity is missing.")
    elif quotation.quantity != req.quantity:
        quotation.quantity_mismatch_flag = True
        reasons.append(f"Quoted quantity ({quotation.quantity}) does not match requested ({req.quantity}).")
    else:
        quotation.quantity_mismatch_flag = False

    # Check catalog stock availability if product linked
    if quotation.product_id is not None:
        prod = db.query(Product).filter(Product.id == quotation.product_id).first()
        if prod is not None and prod.stock_quantity < req.quantity:
            reasons.append(f"Available stock ({prod.stock_quantity}) is below requested quantity ({req.quantity}).")

    # Confirmed tax & total check
    if quotation.tax_rate is None or quotation.is_estimated_total or verified_total is None:
        reasons.append("Confirmed total cost is unavailable (tax/shipping unconfirmed).")
    elif verified_total > req.budget:
        over_by = round(verified_total - req.budget, 2)
        reasons.append(
            f"Total cost {req.currency} {verified_total:,.2f} exceeds budget {req.currency} {req.budget:,.2f} by {req.currency} {over_by:,.2f}."
        )

    # Delivery check
    if quotation.delivery_days is None:
        reasons.append("Delivery lead time is missing.")
    elif quotation.delivery_days > req.delivery_days:
        reasons.append(
            f"Delivery time ({quotation.delivery_days} days) exceeds deadline ({req.delivery_days} days)."
        )

    # Warranty check
    if quotation.warranty_years is None:
        reasons.append("Warranty period is missing.")
    elif quotation.warranty_years < req.warranty_years:
        reasons.append(
            f"Warranty ({quotation.warranty_years} yr) is below minimum requirement ({req.warranty_years} yr)."
        )

    # Mandatory technical specifications check
    specs = quotation.specs or {}
    mandatory = req.mandatory_specs or {}
    matched_points = 0
    total_checks = max(1, len(mandatory) + 2)

    for spec_key, min_val in mandatory.items():
        actual_val = specs.get(spec_key)
        if actual_val is None:
            reasons.append(f"Missing mandatory specification '{spec_key}' (required >= {min_val}).")
            continue
        if isinstance(min_val, (int, float)) and isinstance(actual_val, (int, float)):
            if actual_val < min_val:
                reasons.append(f"Specification '{spec_key}' ({actual_val}) fails minimum ({min_val}).")
            else:
                matched_points += 1
        elif str(actual_val).lower() != str(min_val).lower():
            reasons.append(f"Specification '{spec_key}' ({actual_val}) does not match required '{min_val}'.")
        else:
            matched_points += 1

    if quotation.warranty_years is not None and quotation.warranty_years >= req.warranty_years:
        matched_points += 1
    if quotation.delivery_days is not None and quotation.delivery_days <= req.delivery_days:
        matched_points += 1

    base_spec_score = (matched_points / total_checks) * 85.0
    if not reasons:
        bonus = 0.0
        if quotation.warranty_years and quotation.warranty_years > req.warranty_years:
            bonus += 5.0
        for spec_key, min_val in mandatory.items():
            actual_val = specs.get(spec_key)
            if isinstance(min_val, (int, float)) and isinstance(actual_val, (int, float)) and actual_val > min_val:
                bonus += 5.0
        spec_score = min(100.0, round(base_spec_score + 10.0 + bonus, 2))
    else:
        spec_score = round(max(0.0, base_spec_score - len(reasons) * 10.0), 2)

    return len(reasons) == 0, reasons, spec_score


def assess_supplier_risk(
    db: Session,
    req: PurchaseRequest,
    quotation: Quotation,
    vendor: Vendor,
    verified_total: float | None,
    median_unit_price: float | None,
    duplicate_quotation_ids: set[int],
) -> tuple[str, list[dict[str, Any]]]:
    """Identify supplier and quotation risks with explicit supporting evidence."""
    findings: list[dict[str, Any]] = []

    def add_finding(severity: str, category: str, message: str, evidence: str) -> None:
        findings.append(
            {
                "severity": severity,
                "category": category,
                "message": message,
                "evidence": evidence,
            }
        )

    if quotation.parse_status in {"corrupted", "invalid"}:
        add_finding(
            "High",
            "Document Integrity",
            "Quotation file could not be parsed reliably.",
            f"Quotation {quotation.quotation_code} has parse_status='{quotation.parse_status}'.",
        )

    if quotation.id in duplicate_quotation_ids or quotation.parse_status == "duplicate":
        add_finding(
            "Medium",
            "Duplicate Quotation",
            "Duplicate quotation submission detected from the same vendor.",
            f"Quotation {quotation.quotation_code} from {vendor.name} duplicates an earlier bid.",
        )

    if quotation.missing_fields:
        add_finding(
            "High" if len(quotation.missing_fields) >= 2 else "Medium",
            "Incomplete Quotation",
            "Mandatory commercial or technical fields are missing from the quotation.",
            f"Missing fields in {quotation.quotation_code}: {', '.join(quotation.missing_fields)}.",
        )

    if quotation.quantity_mismatch_flag:
        add_finding(
            "High",
            "Quantity Mismatch",
            "Quoted quantity does not match requested purchase quantity.",
            f"Quoted {quotation.quantity} vs requested {req.quantity}.",
        )

    if quotation.total_mismatch_flag:
        add_finding(
            "High",
            "Financial Inconsistency",
            "Reported quotation grand total does not match verified unit_price * quantity + tax + shipping.",
            f"Reported={quotation.reported_total}, Verified={verified_total}.",
        )

    if (
        median_unit_price
        and quotation.unit_price is not None
        and quotation.unit_price < median_unit_price * 0.65
    ):
        pct_below = round((1.0 - quotation.unit_price / median_unit_price) * 100.0, 1)
        add_finding(
            "High",
            "Anomalous Pricing",
            "Quoted unit price is unusually low compared to peer median (potential counterfeit or hidden-cost risk).",
            f"Unit price {quotation.unit_price:,.2f} is {pct_below}% below peer median {median_unit_price:,.2f}.",
        )

    if not vendor.is_verified:
        add_finding(
            "High",
            "Unverified Supplier",
            "Supplier has not completed vendor verification.",
            f"Vendor {vendor.name} has is_verified=False and reliability_score={vendor.reliability_score}.",
        )

    if quotation.delivery_days is not None and quotation.delivery_days > req.delivery_days:
        add_finding(
            "Medium",
            "Schedule Risk",
            "Quoted delivery lead time misses the procurement deadline.",
            f"Quoted {quotation.delivery_days} days vs required {req.delivery_days} days.",
        )

    if quotation.warranty_years is not None and quotation.warranty_years < req.warranty_years:
        add_finding(
            "Medium",
            "Warranty Deficit",
            "Quoted warranty does not meet minimum organizational policy.",
            f"Quoted {quotation.warranty_years} yr vs required {req.warranty_years} yr.",
        )

    if verified_total is not None and verified_total > req.budget:
        add_finding(
            "Medium",
            "Budget Overrun",
            "Quotation total exceeds approved budget ceiling.",
            f"Verified total {verified_total:,.2f} > budget {req.budget:,.2f}.",
        )

    history = (
        db.query(VendorHistory)
        .filter(VendorHistory.vendor_id == vendor.id)
        .order_by(VendorHistory.recorded_at.desc())
        .all()
    )
    delayed_count = sum(1 for h in history if not h.delivered_on_time or h.outcome == "delayed")
    if history and delayed_count / len(history) >= 0.4:
        add_finding(
            "Medium",
            "Historical Delivery Delays",
            "Supplier has recurring delivery delays in historical procurement records.",
            f"{delayed_count} of {len(history)} past orders experienced delays.",
        )
    if vendor.reliability_score < 65.0:
        add_finding(
            "High",
            "Low Historical Reliability",
            "Vendor reliability score is below acceptable threshold (65).",
            f"Current reliability_score={vendor.reliability_score}, defect_rate={vendor.defect_rate}%.",
        )

    for note in quotation.risk_notes or []:
        if "injection" in note.lower():
            add_finding("High", "Untrusted Document Instruction", "Prompt-injection attempt detected in document.", note)

    severities = {f["severity"] for f in findings}
    if "High" in severities:
        risk_level = "High"
    elif "Medium" in severities:
        risk_level = "Medium"
    else:
        risk_level = "Low"
        if not findings:
            add_finding(
                "Low",
                "Verified Compliance",
                "No material commercial, specification, or historical risks detected.",
                f"Verified supplier ({vendor.reliability_score}/100 reliability, {vendor.on_time_rate}% on-time).",
            )

    return risk_level, findings


def evaluate_purchase_request(db: Session, request_id: int) -> dict[str, Any]:
    """Run deterministic evaluation & risk assessment across all relevant quotations.

    Policy:
    - Mandatory compliance checks run BEFORE ranking.
    - High-risk vendors are excluded from automatic recommendation (unless no Low/Medium eligible
      vendor exists, in which case human escalation is explicitly flagged).
    - Increments `PurchaseRequest.evaluation_version` so stale prior approvals are invalidated.
    """
    req = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
    if req is None:
        raise ValueError(f"PurchaseRequest {request_id} not found")

    quotations = (
        db.query(Quotation)
        .filter(
            (Quotation.request_id == req.id)
            | ((Quotation.request_id.is_(None)) & (Quotation.category.ilike(req.category)))
        )
        .order_by(Quotation.id.asc())
        .all()
    )

    if not quotations:
        raise ValueError(f"No quotations found for request {req.request_code} (category={req.category})")

    memory_context = retrieve_relevant_procurement_memory(db, request_id=req.id, category=req.category)

    # Identify duplicate quotations (same vendor + same product + same unit_price)
    seen_signatures: dict[tuple[int, str, float | None], int] = {}
    duplicate_quotation_ids: set[int] = set()
    unit_prices: list[float] = []
    for q in quotations:
        sig = (q.vendor_id, q.product_name.strip().lower(), q.unit_price)
        if sig in seen_signatures and q.parse_status not in {"corrupted", "invalid"}:
            duplicate_quotation_ids.add(q.id)
            q.parse_status = "duplicate"
        else:
            seen_signatures[sig] = q.id
        if q.unit_price is not None and q.unit_price > 0 and q.parse_status not in {"corrupted", "invalid", "duplicate"}:
            unit_prices.append(q.unit_price)

    median_unit_price = statistics.median(unit_prices) if unit_prices else None

    staged: list[dict[str, Any]] = []
    eligible_costs: list[float] = []
    for q in quotations:
        vendor = db.query(Vendor).filter(Vendor.id == q.vendor_id).first()
        if vendor is None:
            continue

        verified_total = q.total_cost
        if q.unit_price is not None and q.quantity is not None and q.quantity > 0:
            calc = calculate_quotation_totals(
                unit_price=q.unit_price,
                quantity=q.quantity,
                tax_rate=q.tax_rate,
                shipping_cost=q.shipping_cost,
                reported_total=q.reported_total,
            )
            verified_total = calc["total_cost"]
            q.subtotal = calc["subtotal"]
            q.tax_amount = calc["tax_amount"]
            q.total_cost = verified_total
            q.is_estimated_total = bool(calc["is_estimated_total"])
            q.total_mismatch_flag = bool(calc["total_mismatch_flag"])

        is_eligible, reasons, spec_score = _check_mandatory_eligibility(db, req, q, vendor, verified_total)
        risk_level, risk_findings = assess_supplier_risk(
            db, req, q, vendor, verified_total, median_unit_price, duplicate_quotation_ids
        )

        # Incorporate human rejection memory
        prior_rejections = (
            db.query(Approval)
            .filter(Approval.request_id == req.id, Approval.vendor_id == vendor.id, Approval.status == "rejected")
            .all()
        )
        if prior_rejections:
            last_rej = prior_rejections[-1]
            risk_findings.append(
                {
                    "severity": "Medium",
                    "category": "Prior Human Rejection",
                    "message": "This vendor was previously rejected for this procurement request.",
                    "evidence": f"Memory approval#{last_rej.id}: {last_rej.decision_reason or 'Rejected by Procurement Officer'}",
                }
            )
            if risk_level == "Low":
                risk_level = "Medium"

        if is_eligible and verified_total is not None:
            eligible_costs.append(verified_total)

        staged.append(
            {
                "quotation": q,
                "vendor": vendor,
                "verified_total": verified_total,
                "is_eligible": is_eligible,
                "reasons": reasons,
                "spec_score": spec_score,
                "risk_level": risk_level,
                "risk_findings": risk_findings,
            }
        )

    min_cost = min(eligible_costs) if eligible_costs else None

    req.evaluation_version = (req.evaluation_version or 0) + 1
    db.query(Evaluation).filter(Evaluation.request_id == req.id).delete()
    db.flush()

    results: list[Evaluation] = []
    for item in staged:
        q = item["quotation"]
        vendor = item["vendor"]
        verified_total = item["verified_total"]

        if verified_total is None or verified_total <= 0:
            cost_score = 0.0
        elif not item["is_eligible"] and verified_total > req.budget:
            cost_score = 0.0
        elif min_cost is not None and min_cost > 0:
            cost_score = round(min(100.0, (min_cost / verified_total) * 95.0), 2)
        else:
            cost_score = round(max(0.0, min(100.0, (1.0 - (verified_total / max(req.budget, 1.0)) * 0.4) * 100.0)), 2)

        if q.delivery_days is None:
            delivery_score = 0.0
        elif q.delivery_days <= req.delivery_days:
            slack = (req.delivery_days - q.delivery_days) / max(req.delivery_days, 1)
            delivery_score = round(min(100.0, 75.0 + slack * 25.0), 2)
        else:
            over = (q.delivery_days - req.delivery_days) / max(req.delivery_days, 1)
            delivery_score = round(max(0.0, 50.0 - over * 40.0), 2)

        reliability_score = round(max(0.0, min(100.0, vendor.reliability_score)), 2)

        sandbox_scores = calculate_weighted_vendor_score(
            spec_score=item["spec_score"],
            cost_score=cost_score,
            delivery_score=delivery_score,
            reliability_score=reliability_score,
            total_cost=verified_total or 0.0,
            budget=req.budget,
        )

        # High-risk policy note
        is_high_risk_excluded = item["is_eligible"] and item["risk_level"] == "High"
        explanation_parts = []
        if item["is_eligible"] and not is_high_risk_excluded:
            explanation_parts.append(
                f"Eligible: satisfies all mandatory specs, qty={req.quantity}, delivery <= {req.delivery_days}d, warranty >= {req.warranty_years}y, and budget."
            )
        elif is_high_risk_excluded:
            explanation_parts.append(
                "Excluded from automatic recommendation due to High risk policy (requires explicit human escalation)."
            )
        else:
            explanation_parts.append("Ineligible: " + " ".join(item["reasons"]))

        explanation_parts.append(
            f"Weighted Score {sandbox_scores['final_score']}/100 "
            f"(Spec {sandbox_scores['spec_score']}×0.35 + Cost {sandbox_scores['cost_score']}×0.30 + "
            f"Delivery {sandbox_scores['delivery_score']}×0.20 + Reliability {sandbox_scores['reliability_score']}×0.15). "
            f"Risk: {item['risk_level']}."
        )

        ev = Evaluation(
            request_id=req.id,
            vendor_id=vendor.id,
            quotation_id=q.id,
            spec_score=sandbox_scores["spec_score"],
            cost_score=sandbox_scores["cost_score"],
            delivery_score=sandbox_scores["delivery_score"],
            reliability_score=sandbox_scores["reliability_score"],
            final_score=sandbox_scores["final_score"],
            is_eligible=item["is_eligible"],
            eligibility_reasons=item["reasons"],
            risk_level=item["risk_level"],
            risk_findings=item["risk_findings"],
            explanation=" ".join(explanation_parts),
            score_breakdown={
                "weights": {"spec": 0.35, "cost": 0.30, "delivery": 0.20, "reliability": 0.15},
                "budget_utilization_pct": sandbox_scores["budget_utilization_pct"],
                "verified_total": verified_total,
                "evaluation_version": req.evaluation_version,
                "historical_benchmark_unit_price": memory_context.get("historical_benchmark_unit_price"),
            },
        )
        results.append(ev)

    results.sort(
        key=lambda e: (
            1 if e.is_eligible else 0,
            1 if e.risk_level != "High" else 0,
            e.final_score,
        ),
        reverse=True,
    )

    for idx, ev in enumerate(results, start=1):
        ev.rank = idx
        db.add(ev)

    eligible_low_med = [e for e in results if e.is_eligible and e.risk_level != "High"]
    eligible_any = [e for e in results if e.is_eligible]
    requires_human_escalation = False

    if eligible_low_med:
        recommended = eligible_low_med[0]
    elif eligible_any:
        recommended = None
        requires_human_escalation = True
    else:
        recommended = None

    req.recommended_vendor_id = recommended.vendor_id if recommended else None

    conflict_warning = None
    if len(eligible_low_med) >= 2:
        gap = round(eligible_low_med[0].final_score - eligible_low_med[1].final_score, 2)
        if gap <= 2.0:
            v1 = db.query(Vendor).filter(Vendor.id == eligible_low_med[0].vendor_id).first()
            v2 = db.query(Vendor).filter(Vendor.id == eligible_low_med[1].vendor_id).first()
            conflict_warning = (
                f"Near-identical top scores detected (gap={gap} pts between "
                f"{v1.name if v1 else 'Vendor 1'} [{eligible_low_med[0].final_score}] and "
                f"{v2.name if v2 else 'Vendor 2'} [{eligible_low_med[1].final_score}]). "
                "Human review of cost vs. delivery/reliability trade-offs is recommended."
            )

    db.flush()

    return {
        "request_code": req.request_code,
        "evaluation_version": req.evaluation_version,
        "total_evaluated": len(results),
        "eligible_count": len(eligible_any),
        "recommended_vendor_id": recommended.vendor_id if recommended else None,
        "recommended_evaluation_id": recommended.id if recommended else None,
        "requires_human_escalation": requires_human_escalation,
        "conflict_warning": conflict_warning,
        "memory_context": memory_context,
        "evaluations": results,
    }
