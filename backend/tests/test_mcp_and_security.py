"""Comprehensive security, approval-integrity, MCP state-policy, and edge-case test suite."""

from __future__ import annotations

import base64
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.responses import JSONResponse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
MCP_DIR = PROJECT_ROOT / "mcp-server"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from data.seed.seed_data import seed_all
from app.core.config import DEFAULT_DEV_JWT_SECRET, Settings
from app.core.security import create_access_token, decode_access_token
from app.database.session import SessionLocal, init_db
from app.main import app
from app.models.procurement import Approval, Document, Evaluation, PurchaseOrder, PurchaseRequest, Quotation, Vendor
from app.services.evaluation_service import evaluate_purchase_request
from app.services.memory_service import retrieve_relevant_procurement_memory
from app.services.quotation_parser import parse_quotation_file
from app.services.sandbox_executor import SandboxExecutionError, calculate_quotation_totals
from agents.subagents.definitions import SpecialistResult
from schemas.tool_schemas import SpecialistAgentContract
from server import McpAuthMiddleware, create_app as create_mcp_app
from tools.procurement_tools import (
    tool_create_purchase_order,
    tool_extract_quotation,
    tool_update_procurement_status,
)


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


# ---------------------------------------------------------------------------
# Section C: Authentication, JWT hardening & Production fail-closed checks
# ---------------------------------------------------------------------------

def test_jwt_expiry_and_algorithm_rejection(client: TestClient):
    expired = create_access_token(user_id=1, email="officer@procureai.demo", role="Procurement Officer", expires_in_seconds=-10)
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401
    assert "expired" in resp.json()["detail"].lower()

    # Craft an alg=none token -> MUST be rejected
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    pld = base64.urlsafe_b64encode(json.dumps({"sub": "1", "exp": 9999999999}).encode()).rstrip(b"=").decode()
    forged = f"{hdr}.{pld}."
    resp2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert resp2.status_code == 401

    with pytest.raises(Exception):
        decode_access_token(forged)


def test_production_config_fails_with_default_jwt_secret():
    s = Settings()
    s.app_env = "production"
    s.jwt_secret_key = DEFAULT_DEV_JWT_SECRET
    with pytest.raises(RuntimeError, match="Production startup blocked"):
        s.validate_production_security()


# ---------------------------------------------------------------------------
# Section C & D: MCP Server Non-Localhost Auth & State Transition Policy
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_mcp_server_auth_enforcement():
    # Non-localhost without token must fail closed
    with pytest.raises(RuntimeError, match="MCP_AUTH_TOKEN"):
        create_mcp_app(auth_token="", host="0.0.0.0")

    async def dummy_mcp_app(scope, receive, send):
        resp = JSONResponse({"ok": True}, status_code=200)
        await resp(scope, receive, send)

    protected = McpAuthMiddleware(dummy_mcp_app, expected_token="test-mcp-secret-token", require_auth=True)
    transport = httpx.ASGITransport(app=protected)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8001") as ac:
        unauth = await ac.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert unauth.status_code == 401

        wrong = await ac.post(
            "/mcp",
            headers={"Authorization": "Bearer wrong-token"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert wrong.status_code == 401

        good_key = await ac.post(
            "/mcp",
            headers={"X-MCP-API-Key": "test-mcp-secret-token"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert good_key.status_code == 200

        good_bearer = await ac.post(
            "/mcp",
            headers={"Authorization": "Bearer test-mcp-secret-token"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert good_bearer.status_code == 200


def test_mcp_state_transition_policy():
    with SessionLocal() as db:
        pr = PurchaseRequest(
            request_code=f"PR-STATE-{uuid.uuid4().hex[:5].upper()}",
            title="State Policy Test",
            raw_text="Test 5 switches",
            category="Networking",
            quantity=5,
            budget=200000.0,
            mandatory_specs={},
            delivery_days=14,
            warranty_years=2,
            status="Draft",
        )
        db.add(pr)
        db.commit()
        pr_id = pr.id

    try:
        # Illegal jump Draft -> Completed
        bad_jump = tool_update_procurement_status(pr_id, "Completed", "Skipping steps")
        assert bad_jump["ok"] is False
        assert bad_jump["error_code"] == "INVALID_STATE_TRANSITION"

        # Valid transition Draft -> Evaluation Complete
        ok_eval = tool_update_procurement_status(pr_id, "Evaluation Complete", "Done")
        assert ok_eval["ok"] is True

        # Illegal jump Evaluation Complete -> Approved without Approval row (forbidden unless transition allowed AND approved)
        bad_app = tool_update_procurement_status(pr_id, "Approved", "No approval")
        assert bad_app["ok"] is False
    finally:
        with SessionLocal() as db:
            db.query(PurchaseRequest).filter(PurchaseRequest.id == pr_id).delete()
            db.commit()


# ---------------------------------------------------------------------------
# Section B & E: Financial Correctness (No Silent 18% GST), Quantity Mismatch,
# MIME/Hash Duplicate Upload, Path Traversal & Sandbox Input Validation
# ---------------------------------------------------------------------------

def test_missing_tax_not_silently_assumed_and_sandbox_bounds(tmp_path: Path):
    # Direct sandbox check: tax_rate=None must NOT assume 0.18
    totals = calculate_quotation_totals(unit_price=10000, quantity=5, tax_rate=None, shipping_cost=None)
    assert totals["subtotal"] == 50000.0
    assert totals["tax_amount"] is None
    assert totals["total_cost"] is None
    assert totals["is_estimated_total"] is True

    # Invalid negative inputs rejected cleanly
    with pytest.raises((SandboxExecutionError, ValidationError)):
        calculate_quotation_totals(unit_price=-50, quantity=5, tax_rate=0.18)

    # CSV quotation missing tax_rate -> flagged as missing & incomplete
    csv_file = tmp_path / "missing_tax.csv"
    csv_file.write_text(
        "vendor_name,category,product_name,unit_price,quantity,delivery_days,warranty_years,ram_gb,storage_gb\n"
        "Apex TechnoSystems Pvt Ltd,Laptop,ThinkBook 16,45000,20,10,2,16,512\n",
        encoding="utf-8",
    )
    parsed = parse_quotation_file(csv_file)
    assert parsed.parse_status == "incomplete"
    assert "tax_rate" in parsed.missing_fields
    assert parsed.tax_amount is None
    assert parsed.total_cost is None
    assert parsed.is_estimated_total is True


def test_upload_mime_duplicate_sha_and_path_traversal(client: TestClient, tmp_path: Path):
    officer_token = _login(client, "officer@procureai.demo", "Officer@123")

    # Path traversal in MCP extract_quotation MUST be blocked
    trav = tool_extract_quotation("../../../Windows/System32/drivers/etc/hosts")
    assert trav["ok"] is False
    assert trav["error_code"] == "PATH_TRAVERSAL_BLOCKED"

    # Spoofed PDF magic bytes uploaded as .pdf -> HTTP 400
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_bytes(b"NOT_A_REAL_PDF_CONTENT")
    r_fake = client.post(
        "/api/quotations/upload",
        headers={"Authorization": f"Bearer {officer_token}"},
        files={"file": ("fake.pdf", fake_pdf.read_bytes(), "application/pdf")},
    )
    assert r_fake.status_code == 400

    with SessionLocal() as db:
        pr2 = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-002").first()
        pr2_id = str(pr2.id) if pr2 else "1"

    # Unique CSV uploaded once -> 201, second identical upload -> 409 duplicate SHA-256
    uniq_csv = (
        "vendor_name,category,product_name,unit_price,quantity,tax_rate,shipping_cost,reported_total,delivery_days,warranty_years,ram_gb,storage_gb\n"
        f"Apex TechnoSystems Pvt Ltd,Laptop,UniqueTest-{uuid.uuid4().hex[:6]},45000,20,0.18,2000,1064000,10,2,16,512\n"
    ).encode("utf-8")
    r1 = client.post(
        "/api/quotations/upload",
        headers={"Authorization": f"Bearer {officer_token}"},
        data={"request_id": pr2_id},
        files={"file": ("unique_test.csv", uniq_csv, "text/csv")},
    )
    assert r1.status_code == 201, r1.text
    created_q_id = r1.json()["id"]

    r2 = client.post(
        "/api/quotations/upload",
        headers={"Authorization": f"Bearer {officer_token}"},
        data={"request_id": pr2_id},
        files={"file": ("unique_test_copy.csv", uniq_csv, "text/csv")},
    )
    assert r2.status_code == 409
    assert "duplicate" in str(r2.json()["detail"]).lower()

    # Clean up test quotation/doc and uploaded runtime file so data/quotations stays pristine
    with SessionLocal() as db:
        q = db.query(Quotation).filter(Quotation.id == created_q_id).first()
        if q:
            doc = db.query(Document).filter(Document.id == q.document_id).first() if q.document_id else None
            db.delete(q)
            if doc:
                if doc.file_path:
                    Path(doc.file_path).unlink(missing_ok=True)
                db.delete(doc)
            db.commit()


def test_quantity_mismatch_and_high_risk_exclusion():
    with SessionLocal() as db:
        pr = PurchaseRequest(
            request_code=f"PR-HRISK-{uuid.uuid4().hex[:5].upper()}",
            title="High Risk & Qty Mismatch Test",
            raw_text="Need 10 laptops within 15 days budget 700000",
            category="Laptop",
            quantity=10,
            budget=700000.0,
            mandatory_specs={"ram_gb": 16, "storage_gb": 512},
            delivery_days=15,
            warranty_years=2,
            status="Draft",
        )
        db.add(pr)
        db.flush()

        v_high = db.query(Vendor).filter(Vendor.vendor_code == "VND-006").first()  # Low reliability / High risk
        v_good = db.query(Vendor).filter(Vendor.vendor_code == "VND-001").first()

        # QuickDeal quotation is valid numbers but Vendor reliability is low + price anomaly -> High risk
        q_high = Quotation(
            quotation_code=f"QT-HR-{uuid.uuid4().hex[:4].upper()}",
            request_id=pr.id,
            vendor_id=v_high.id,
            category="Laptop",
            product_name="Budget Laptop",
            unit_price=15000.0,
            quantity=10,
            tax_rate=0.18,
            tax_amount=27000.0,
            shipping_cost=0.0,
            total_cost=177000.0,
            delivery_days=10,
            warranty_years=2,
            specs={"ram_gb": 16, "storage_gb": 512},
            parse_status="valid",
            risk_notes=["Prompt injection detected in notes"],
        )
        # Apex quotation has quantity=5 instead of 10 -> quantity_mismatch -> ineligible
        q_qty = Quotation(
            quotation_code=f"QT-QM-{uuid.uuid4().hex[:4].upper()}",
            request_id=pr.id,
            vendor_id=v_good.id,
            category="Laptop",
            product_name="Lenovo 16",
            unit_price=45000.0,
            quantity=5,
            tax_rate=0.18,
            tax_amount=40500.0,
            shipping_cost=1000.0,
            total_cost=266500.0,
            delivery_days=10,
            warranty_years=2,
            specs={"ram_gb": 16, "storage_gb": 512},
            parse_status="valid",
        )
        db.add_all([q_high, q_qty])
        db.flush()

        res = evaluate_purchase_request(db, pr.id)
        assert res["recommended_vendor_id"] is None
        assert res["requires_human_escalation"] is True
        db.rollback()


# ---------------------------------------------------------------------------
# Section A: 13-Point PO Validation, Binding, Expiry, Stale Eval & Recovery
# ---------------------------------------------------------------------------

def test_approval_binding_expiry_stale_eval_and_resume_recovery(client: TestClient):
    officer_token = _login(client, "officer@procureai.demo", "Officer@123")

    with SessionLocal() as db:
        pr = PurchaseRequest(
            request_code=f"PR-SEC-{uuid.uuid4().hex[:5].upper()}",
            title="Approval Security Test",
            raw_text="Need 10 laptops budget 700000",
            category="Laptop",
            quantity=10,
            budget=700000.0,
            mandatory_specs={"ram_gb": 16, "storage_gb": 512},
            delivery_days=15,
            warranty_years=2,
            status="Draft",
        )
        db.add(pr)
        db.flush()
        v1 = db.query(Vendor).filter(Vendor.vendor_code == "VND-001").first()
        v2 = db.query(Vendor).filter(Vendor.vendor_code == "VND-002").first()
        q1 = Quotation(
            quotation_code=f"QT-S1-{uuid.uuid4().hex[:4].upper()}",
            request_id=pr.id,
            vendor_id=v1.id,
            category="Laptop",
            product_name="Lenovo ThinkBook",
            unit_price=46000.0,
            quantity=10,
            subtotal=460000.0,
            tax_rate=0.18,
            tax_amount=82800.0,
            shipping_cost=2000.0,
            total_cost=544800.0,
            delivery_days=10,
            warranty_years=3,
            specs={"ram_gb": 16, "storage_gb": 512},
            parse_status="valid",
        )
        db.add(q1)
        db.commit()
        pr_id, v1_id, v2_id, q1_id = pr.id, v1.id, v2.id, q1.id

    try:
        ev_res = client.post(f"/api/evaluations/{pr_id}/generate", headers={"Authorization": f"Bearer {officer_token}"})
        assert ev_res.status_code == 200

        # 1. Expired approval -> respond returns 409
        prep_exp = client.post(f"/api/approvals/prepare/{pr_id}", headers={"Authorization": f"Bearer {officer_token}"})
        assert prep_exp.status_code == 201
        exp_id = prep_exp.json()["id"]
        with SessionLocal() as db:
            ap = db.query(Approval).filter(Approval.id == exp_id).first()
            ap.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()
        r_exp = client.post(
            f"/api/approvals/{exp_id}/respond",
            headers={"Authorization": f"Bearer {officer_token}"},
            json={"decision": "approved"},
        )
        assert r_exp.status_code == 409

        # Clean expired approval and test stale evaluation version check
        with SessionLocal() as db:
            db.query(Approval).filter(Approval.id == exp_id).delete()
            db.commit()

        prep_stale = client.post(f"/api/approvals/prepare/{pr_id}", headers={"Authorization": f"Bearer {officer_token}"})
        stale_id = prep_stale.json()["id"]
        client.post(f"/api/evaluations/{pr_id}/generate", headers={"Authorization": f"Bearer {officer_token}"})
        r_stale = client.post(
            f"/api/approvals/{stale_id}/respond",
            headers={"Authorization": f"Bearer {officer_token}"},
            json={"decision": "approved"},
        )
        assert r_stale.status_code == 409
        assert "evaluation changed" in r_stale.json()["detail"].lower()

        with SessionLocal() as db:
            db.query(Approval).filter(Approval.id == stale_id).delete()
            db.commit()

        # 2. Fresh approval -> duplicate approval blocked (409), wrong vendor PO blocked, retry-resume endpoint works
        prep_ok = client.post(f"/api/approvals/prepare/{pr_id}", headers={"Authorization": f"Bearer {officer_token}"})
        ok_id = prep_ok.json()["id"]
        r_ok = client.post(
            f"/api/approvals/{ok_id}/respond",
            headers={"Authorization": f"Bearer {officer_token}"},
            json={"decision": "approved", "reason": "Verified"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["status"] == "approved"

        # Duplicate decision blocked
        r_dup = client.post(
            f"/api/approvals/{ok_id}/respond",
            headers={"Authorization": f"Bearer {officer_token}"},
            json={"decision": "rejected", "reason": "Late change"},
        )
        assert r_dup.status_code == 409

        # Calling tool_create_purchase_order with DIFFERENT vendor_id must be blocked!
        bad_vendor_po = tool_create_purchase_order(pr_id, v2_id, q1_id)
        assert bad_vendor_po["ok"] is False

        # Valid PO creation succeeds once, then second PO call is idempotent replay (no duplicate PO)
        po1 = tool_create_purchase_order(pr_id, v1_id, q1_id)
        assert po1["ok"] is True
        po2 = tool_create_purchase_order(pr_id, v1_id, q1_id)
        assert po2["ok"] is True
        assert po2.get("idempotent_replay") is True

        # Retry-resume endpoint on failed resume returns clean status
        with SessionLocal() as db:
            ap = db.query(Approval).filter(Approval.id == ok_id).first()
            ap.resume_status = "resume_failed"
            ap.trueforge_session_id = None  # Triggers fallback PO check
            db.commit()
        r_retry = client.post(
            f"/api/approvals/{ok_id}/retry-resume",
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert r_retry.status_code == 200
    finally:
        with SessionLocal() as db:
            db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr_id).delete()
            db.query(Approval).filter(Approval.request_id == pr_id).delete()
            db.query(Evaluation).filter(Evaluation.request_id == pr_id).delete()
            db.query(Quotation).filter(Quotation.request_id == pr_id).delete()
            db.query(PurchaseRequest).filter(PurchaseRequest.id == pr_id).delete()
            db.commit()


# ---------------------------------------------------------------------------
# Section E & F: Memory Scoring, Subagent Contract & Safe Demo Reset
# ---------------------------------------------------------------------------

def test_memory_scoring_subagent_contract_and_demo_reset(client: TestClient):
    with SessionLocal() as db:
        pr1 = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-001").first()
        mem = retrieve_relevant_procurement_memory(db, request_id=pr1.id if pr1 else None, category="Laptop")
        assert mem["memory_backend"] == "sqlite_application_memory"
        assert len(mem["relevant_vendor_history"]) > 0
        # Records sorted descending by relevance_score
        scores = [r["relevance_score"] for r in mem["relevant_vendor_history"]]
        assert scores == sorted(scores, reverse=True)
        assert all(r["is_historical_fact"] is True for r in mem["relevant_vendor_history"])

    # SpecialistResult & SpecialistAgentContract schema validation
    contract = SpecialistResult(
        agent="vendor_discovery",
        status="completed",
        request_id=1,
        tools_called=["search_vendors", "get_vendor_history"],
        data={"vendors_found": 7},
        evidence=["VND-001 verified=True reliability=91"],
    )
    assert contract.status == "completed"
    mcp_contract = SpecialistAgentContract(
        agent="vendor_discovery",
        status="completed",
        request_id=1,
        tools_called=["search_vendors"],
    )
    assert mcp_contract.status == "completed"

    # Safe Demo Reset preserves non-demo user requests
    officer_token = _login(client, "officer@procureai.demo", "Officer@123")
    with SessionLocal() as db:
        user_pr = PurchaseRequest(
            request_code=f"PR-USER-{uuid.uuid4().hex[:4].upper()}",
            title="Real Non-Demo Request",
            raw_text="Keep this non-demo request",
            category="Laptop",
            quantity=5,
            budget=350000.0,
            mandatory_specs={},
            delivery_days=14,
            warranty_years=2,
            status="Draft",
            is_demo_data=False,
        )
        db.add(user_pr)
        db.commit()
        user_pr_id = user_pr.id

    try:
        reset_resp = client.post("/api/demo/reset", headers={"Authorization": f"Bearer {officer_token}"})
        assert reset_resp.status_code == 200
        assert reset_resp.json()["status"] == "reset_complete"

        with SessionLocal() as db:
            still_there = db.query(PurchaseRequest).filter(PurchaseRequest.id == user_pr_id).first()
            assert still_there is not None
            demo_pr = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-001").first()
            assert demo_pr is not None
    finally:
        with SessionLocal() as db:
            db.query(PurchaseRequest).filter(PurchaseRequest.id == user_pr_id).delete()
            db.commit()
