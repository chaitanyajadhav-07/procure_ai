"""Automated tests for ProcureAI FastAPI backend, scoring, risk, failure handling, and PDF reporting."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
MCP_DIR = PROJECT_ROOT / "mcp-server"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from data.seed.seed_data import seed_all
from app.database.session import SessionLocal, init_db
from app.main import app
from app.models.procurement import Approval, PurchaseOrder, PurchaseRequest, Quotation, Vendor
from app.services.evaluation_service import evaluate_purchase_request
from app.services.quotation_parser import parse_quotation_file
from app.services.requirement_parser import parse_natural_language_request
from app.services.sandbox_executor import calculate_quotation_totals, calculate_weighted_vendor_score
from tools.procurement_tools import tool_create_purchase_order


@pytest.fixture(scope="module")
def client():
    init_db()
    seed_all()
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_auth_and_rbac(client: TestClient):
    viewer_token = _login(client, "viewer@procureai.demo", "Viewer@123")
    officer_token = _login(client, "officer@procureai.demo", "Officer@123")
    admin_token = _login(client, "admin@procureai.demo", "Admin@123")

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {viewer_token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "Viewer"

    # Viewer cannot create vendors or purchase requests
    deny_pr = client.post(
        "/api/requests",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"raw_text": "We need 10 laptops budget 6 lakh"},
    )
    assert deny_pr.status_code == 403

    assert officer_token and admin_token


def test_requirement_analyzer_and_missing_fields(client: TestClient):
    parsed = parse_natural_language_request(
        "We need 20 laptops for our college computer laboratory. Budget ₹12 lakh. "
        "Minimum 16 GB RAM, 512 GB SSD, two-year warranty and delivery within 15 days."
    )
    assert parsed["category"] == "Laptop"
    assert parsed["quantity"] == 20
    assert parsed["budget"] == 1200000.0
    assert parsed["mandatory_specs"]["ram_gb"] == 16
    assert parsed["mandatory_specs"]["storage_gb"] == 512
    assert parsed["warranty_years"] == 2
    assert parsed["delivery_days"] == 15

    officer_token = _login(client, "officer@procureai.demo", "Officer@123")
    incomplete_resp = client.post(
        "/api/requests",
        headers={"Authorization": f"Bearer {officer_token}"},
        json={"raw_text": "We need some equipment soon."},
    )
    assert incomplete_resp.status_code == 422


def test_sandbox_calculations_and_quotation_parser():
    totals = calculate_quotation_totals(
        unit_price=46000,
        quantity=20,
        tax_rate=0.18,
        shipping_cost=4400,
        reported_total=1090000,
    )
    assert totals["subtotal"] == 920000.0
    assert totals["tax_amount"] == 165600.0
    assert totals["total_cost"] == 1090000.0
    assert totals["total_mismatch_flag"] is False

    score = calculate_weighted_vendor_score(
        spec_score=90, cost_score=85, delivery_score=80, reliability_score=90, total_cost=1090000, budget=1200000
    )
    assert score["final_score"] == round(0.35 * 90 + 0.30 * 85 + 0.20 * 80 + 0.15 * 90, 2)
    assert score["budget_utilization_pct"] == 90.83

    # Failure Scenario 1: Corrupted PDF
    corrupt_path = PROJECT_ROOT / "data" / "quotations" / "QT-009_Corrupted_Quotation.pdf"
    corrupt_res = parse_quotation_file(corrupt_path)
    assert corrupt_res.parse_status == "corrupted"
    assert corrupt_res.error_message is not None

    # Prompt-injection sanitization
    inj_path = PROJECT_ROOT / "data" / "quotations" / "QT-006_QuickDeal_Incomplete.csv"
    inj_res = parse_quotation_file(inj_path)
    assert inj_res.parse_status == "incomplete"
    assert inj_res.prompt_injection_detected is True
    assert "warranty_years" in inj_res.missing_fields


def _pr1_id() -> int:
    with SessionLocal() as db:
        pr = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-001").first()
        assert pr is not None
        return pr.id


def test_deterministic_evaluation_eligibility_and_risks(client: TestClient):
    officer_token = _login(client, "officer@procureai.demo", "Officer@123")
    pr1_id = _pr1_id()
    resp = client.post(
        f"/api/evaluations/{pr1_id}/generate",
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    evals = data["evaluations"]
    assert len(evals) >= 7

    # Top eligible vendor must satisfy all mandatory constraints
    top = evals[0]
    assert top["is_eligible"] is True
    assert top["vendor_name"] == "Apex TechnoSystems Pvt Ltd"

    # Cheap 8GB RAM vendor (Metro MicroSystems) MUST be ineligible
    metro = next(e for e in evals if e["vendor_name"] == "Metro MicroSystems")
    assert metro["is_eligible"] is False

    # Over-budget vendor (Sahyadri Enterprise IT) MUST be ineligible (Failure Scenario 5)
    sahyadri = next(e for e in evals if e["vendor_name"] == "Sahyadri Enterprise IT")
    assert sahyadri["is_eligible"] is False
    assert any("exceeds budget" in r.lower() for r in sahyadri["eligibility_reasons"])

    # QuickDeal Imports must be High risk
    quickdeal = next(e for e in evals if e["vendor_name"] == "QuickDeal Imports")
    assert quickdeal["risk_level"] == "High"


def test_po_blocked_without_approval_and_approval_flow(client: TestClient):
    with SessionLocal() as db:
        # Attempt direct PO creation without approval -> MUST BE BLOCKED
        pr = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-001").first()
        pr1_id = pr.id
        # Clean any previous approvals/POs for PR-001 in case test re-runs
        db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr.id).delete()
        db.query(Approval).filter(Approval.request_id == pr.id).delete()
        db.commit()

        blocked = tool_create_purchase_order(pr.id, pr.recommended_vendor_id or 1)
        assert "error" in blocked
        assert blocked["status"] == "blocked"

    officer_token = _login(client, "officer@procureai.demo", "Officer@123")
    viewer_token = _login(client, "viewer@procureai.demo", "Viewer@123")

    # Failure Scenario 3: Rejection stops PO creation
    prep1 = client.post(f"/api/approvals/prepare/{pr1_id}", headers={"Authorization": f"Bearer {officer_token}"})
    assert prep1.status_code == 201, prep1.text
    ap1_id = prep1.json()["id"]

    # Viewer cannot approve/reject
    deny_viewer = client.post(
        f"/api/approvals/{ap1_id}/respond",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"decision": "approved"},
    )
    assert deny_viewer.status_code == 403

    rej = client.post(
        f"/api/approvals/{ap1_id}/respond",
        headers={"Authorization": f"Bearer {officer_token}"},
        json={"decision": "rejected", "reason": "Need 3-year onsite SLA confirmation first."},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    with SessionLocal() as db:
        assert db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr1_id).count() == 0

    # Approve next checkpoint -> PO created
    prep2 = client.post(f"/api/approvals/prepare/{pr1_id}", headers={"Authorization": f"Bearer {officer_token}"})
    assert prep2.status_code == 201
    ap2_id = prep2.json()["id"]

    app_resp = client.post(
        f"/api/approvals/{ap2_id}/respond",
        headers={"Authorization": f"Bearer {officer_token}"},
        json={"decision": "approved", "reason": "Budget and SLA verified."},
    )
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "approved"

    pos = client.get("/api/purchase-orders", headers={"Authorization": f"Bearer {officer_token}"})
    assert pos.status_code == 200
    assert any(po["request_id"] == pr1_id for po in pos.json())

    # PDF Report generation
    pdf_resp = client.get(f"/api/reports/{pr1_id}/pdf", headers={"Authorization": f"Bearer {officer_token}"})
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")


def test_conflicting_vendor_scores_detection():
    """Failure Scenario 4: Detect near-identical scores (<= 2.0 pts gap)."""
    with SessionLocal() as db:
        pr = PurchaseRequest(
            request_code="PR-CONF-TEST",
            title="Tie-Break Test",
            raw_text="Test 10 monitors budget 200000",
            category="Monitor",
            quantity=10,
            budget=200000.0,
            mandatory_specs={},
            delivery_days=15,
            warranty_years=2,
            status="Draft",
        )
        db.add(pr)
        db.flush()
        v1 = db.query(Vendor).filter(Vendor.vendor_code == "VND-008").first()
        v2 = db.query(Vendor).filter(Vendor.vendor_code == "VND-011").first()
        db.add(
            Quotation(
                quotation_code="QT-TIE-1",
                request_id=pr.id,
                vendor_id=v1.id,
                category="Monitor",
                product_name="Display A",
                unit_price=14000.0,
                quantity=10,
                tax_rate=0.18,
                shipping_cost=1000.0,
                total_cost=166200.0,
                delivery_days=10,
                warranty_years=3,
                specs={},
                parse_status="valid",
            )
        )
        db.add(
            Quotation(
                quotation_code="QT-TIE-2",
                request_id=pr.id,
                vendor_id=v2.id,
                category="Monitor",
                product_name="Display B",
                unit_price=14050.0,
                quantity=10,
                tax_rate=0.18,
                shipping_cost=1000.0,
                total_cost=166790.0,
                delivery_days=10,
                warranty_years=3,
                specs={},
                parse_status="valid",
            )
        )
        db.flush()
        res = evaluate_purchase_request(db, pr.id)
        assert res["conflict_warning"] is not None
        assert "Near-identical" in res["conflict_warning"]
        db.rollback()
