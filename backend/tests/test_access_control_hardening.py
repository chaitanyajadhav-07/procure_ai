"""Regression tests for the access-control hardening: no privilege escalation at registration,
admin-only role management, login throttling, PyJWT validation, separation of duties and
production-safe demo-account seeding."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

import jwt as pyjwt
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
MCP_DIR = PROJECT_ROOT / "mcp-server"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from data.seed.seed_data import seed_all
from app.core.config import get_settings
from app.core.security import create_access_token
from app.database.session import SessionLocal, init_db
from app.main import app
from app.models.procurement import Approval, AuditLog, PurchaseOrder, PurchaseRequest, User


@pytest.fixture(scope="module")
def client():
    init_db()
    seed_all()
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def _register(client, email, **extra):
    body = {"email": email, "full_name": "Test User", "password": "Str0ngPass1"}
    body.update(extra)
    return client.post("/api/auth/register", json=body)


# ------------------------------------------------------------------ privilege escalation
@pytest.mark.parametrize("idx,role", [(0, "Admin"), (1, "Procurement Officer"), (2, "admin"), (3, "root")])
def test_registration_ignores_client_supplied_role(client, idx, role):
    r = _register(client, f"attacker{idx}@example.com", role=role)
    assert r.status_code == 201, r.text
    assert r.json()["user"]["role"] == "Viewer"
    tok = r.json()["access_token"]

    # The new account has no admin or approver powers.
    assert client.get("/api/auth/users", headers=_h(tok)).status_code == 403
    assert client.post("/api/requests", headers=_h(tok), json={"raw_text": "10 laptops budget 6 lakh"}).status_code == 403
    assert client.post("/api/approvals/1/respond", headers=_h(tok), json={"decision": "approved"}).status_code == 403


def test_forged_role_claim_in_token_is_ignored(client):
    """A token whose `role` claim says Admin must not grant Admin: roles come from the database."""
    r = _register(client, "claimforger@example.com")
    uid, email = r.json()["user"]["id"], r.json()["user"]["email"]
    forged = create_access_token(uid, email, "Admin")
    assert client.get("/api/auth/me", headers=_h(forged)).json()["role"] == "Viewer"
    assert client.get("/api/auth/users", headers=_h(forged)).status_code == 403


def test_password_policy_and_duplicates(client):
    assert _register(client, "weak1@example.com", password="short1").status_code == 422
    assert _register(client, "weak2@example.com", password="allletters").status_code == 422
    assert _register(client, "weak3@example.com", password="12345678").status_code == 422
    assert _register(client, "not-an-email", password="Str0ngPass1").status_code == 422
    assert _register(client, "dupe@example.com").status_code == 201
    assert _register(client, "DUPE@example.com").status_code == 409


def test_public_registration_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_public_registration", False)
    assert _register(client, "closed@example.com").status_code == 403


# ------------------------------------------------------------------ admin user management
def test_admin_can_manage_roles_and_it_is_audited(client):
    admin = _login(client, "admin@procureai.demo", "Admin@123")
    officer = _login(client, "officer@procureai.demo", "Officer@123")

    uid = _register(client, "promote-me@example.com").json()["user"]["id"]
    assert client.patch(f"/api/auth/users/{uid}/role", headers=_h(officer), json={"role": "Admin"}).status_code == 403

    r = client.patch(f"/api/auth/users/{uid}/role", headers=_h(admin), json={"role": "Procurement Officer"})
    assert r.status_code == 200 and r.json()["role"] == "Procurement Officer"
    assert client.patch(f"/api/auth/users/{uid}/role", headers=_h(admin), json={"role": "Superuser"}).status_code == 422

    with SessionLocal() as db:
        log = db.query(AuditLog).filter(AuditLog.action == "user.role_changed", AuditLog.entity_id == str(uid)).first()
        assert log is not None and log.details["to"] == "Procurement Officer"

    # deactivated users can no longer log in
    assert client.patch(f"/api/auth/users/{uid}/active", headers=_h(admin), json={"is_active": False}).status_code == 200
    r = client.post("/api/auth/login", json={"email": "promote-me@example.com", "password": "Str0ngPass1"})
    assert r.status_code == 403


def test_last_admin_cannot_be_demoted_or_deactivated(client):
    admin = _login(client, "admin@procureai.demo", "Admin@123")
    with SessionLocal() as db:
        for u in db.query(User).filter(User.role == "Admin", User.email != "admin@procureai.demo").all():
            u.role = "Viewer"
        db.commit()
        admin_id = db.query(User).filter(User.email == "admin@procureai.demo").first().id
    assert client.patch(f"/api/auth/users/{admin_id}/role", headers=_h(admin), json={"role": "Viewer"}).status_code == 409
    assert client.patch(f"/api/auth/users/{admin_id}/active", headers=_h(admin), json={"is_active": False}).status_code == 409


# ------------------------------------------------------------------ brute force
def test_login_throttle_locks_out_after_repeated_failures(client):
    max_f = get_settings().login_max_failures
    for _ in range(max_f):
        assert client.post("/api/auth/login", json={"email": "viewer@procureai.demo", "password": "wrong"}).status_code == 401
    locked = client.post("/api/auth/login", json={"email": "viewer@procureai.demo", "password": "Viewer@123"})
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers


def test_successful_login_resets_failure_counter(client):
    for _ in range(get_settings().login_max_failures - 1):
        client.post("/api/auth/login", json={"email": "viewer@procureai.demo", "password": "wrong"})
    assert client.post("/api/auth/login", json={"email": "viewer@procureai.demo", "password": "Viewer@123"}).status_code == 200
    for _ in range(get_settings().login_max_failures - 1):
        client.post("/api/auth/login", json={"email": "viewer@procureai.demo", "password": "wrong"})
    assert client.post("/api/auth/login", json={"email": "viewer@procureai.demo", "password": "Viewer@123"}).status_code == 200


# ------------------------------------------------------------------ JWT
def test_jwt_rejects_wrong_secret_wrong_alg_and_missing_claims(client):
    s = get_settings()
    now = int(time.time())
    good = {"sub": "1", "email": "x", "role": "Admin", "iss": s.jwt_issuer, "aud": s.jwt_audience, "iat": now, "exp": now + 600}
    assert client.get("/api/auth/me", headers=_h(pyjwt.encode(good, s.jwt_secret_key, algorithm="HS256"))).status_code == 200
    bad_secret = pyjwt.encode(good, "x" * 40, algorithm="HS256")
    wrong_alg = pyjwt.encode(good, s.jwt_secret_key, algorithm="HS512")
    wrong_aud = pyjwt.encode({**good, "aud": "someone-else"}, s.jwt_secret_key, algorithm="HS256")
    wrong_iss = pyjwt.encode({**good, "iss": "someone-else"}, s.jwt_secret_key, algorithm="HS256")
    no_exp = pyjwt.encode({k: v for k, v in good.items() if k != "exp"}, s.jwt_secret_key, algorithm="HS256")
    bad_sub = pyjwt.encode({**good, "sub": "abc"}, s.jwt_secret_key, algorithm="HS256")
    for tok in (bad_secret, wrong_alg, wrong_aud, wrong_iss, no_exp, bad_sub, "garbage", ""):
        assert client.get("/api/auth/me", headers=_h(tok)).status_code == 401, tok[:20]


# ------------------------------------------------------------------ separation of duties
def test_requester_cannot_approve_own_request_when_enforced(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "enforce_separation_of_duties", True)
    admin = _login(client, "admin@procureai.demo", "Admin@123")
    officer = _login(client, "officer@procureai.demo", "Officer@123")

    # second, independent officer (created by promoting a fresh account)
    uid = _register(client, "officer2@example.com").json()["user"]["id"]
    assert client.patch(f"/api/auth/users/{uid}/role", headers=_h(admin), json={"role": "Procurement Officer"}).status_code == 200
    officer2 = _login(client, "officer2@example.com", "Str0ngPass1")

    with SessionLocal() as db:
        pr = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-001").first()
        pr_id, owner = pr.id, pr.created_by
        officer_id = db.query(User).filter(User.email == "officer@procureai.demo").first().id
        assert owner == officer_id, "seed data should attribute PR-001 to the demo officer"
        db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr_id).delete()
        db.query(Approval).filter(Approval.request_id == pr_id).delete()
        db.commit()

    assert client.post(f"/api/evaluations/{pr_id}/generate", headers=_h(officer)).status_code == 200
    ap = client.post(f"/api/approvals/prepare/{pr_id}", headers=_h(officer))
    assert ap.status_code == 201, ap.text
    ap_id = ap.json()["id"]

    own = client.post(f"/api/approvals/{ap_id}/respond", headers=_h(officer), json={"decision": "approved"})
    assert own.status_code == 403 and "separation of duties" in own.json()["detail"].lower()
    with SessionLocal() as db:
        assert db.get(Approval, ap_id).status == "pending"
        assert db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr_id).count() == 0

    # an independent officer can decide; rejection creates no PO
    other = client.post(f"/api/approvals/{ap_id}/respond", headers=_h(officer2), json={"decision": "rejected", "reason": "Need a second quote."})
    assert other.status_code == 200 and other.json()["status"] == "rejected"
    with SessionLocal() as db:
        assert db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr_id).count() == 0


# ------------------------------------------------------------------ production-safe seeding
def _run_isolated(script: str, env_extra: dict[str, str]) -> subprocess.CompletedProcess:
    tmp = tempfile.mkdtemp(prefix="procureai-prod-")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DEMO_", "ALLOW_", "ENFORCE_"))}
    env.update(
        DATABASE_URL=f"sqlite:///{tmp}/p.db", UPLOAD_DIR=f"{tmp}/q", REPORTS_DIR=f"{tmp}/r",
        PYTHONPATH=os.pathsep.join([str(PROJECT_ROOT), str(BACKEND_DIR), str(MCP_DIR)]),
    )
    env.update(env_extra)
    return subprocess.run([sys.executable, "-c", textwrap.dedent(script)], capture_output=True, text=True, env=env, timeout=120, cwd=str(PROJECT_ROOT))


_SECRET = "p" * 48


def test_production_refuses_demo_users_without_explicit_passwords():
    r = _run_isolated(
        "from app.core.config import get_settings; get_settings().validate_production_security()",
        {"APP_ENV": "production", "JWT_SECRET_KEY": _SECRET, "ALLOW_DEMO_USERS": "true"},
    )
    assert r.returncode != 0 and "DEMO_ADMIN_PASSWORD" in (r.stderr + r.stdout)


def test_production_default_creates_no_demo_accounts():
    r = _run_isolated(
        """
        from data.seed.seed_data import seed_all
        from app.database.session import SessionLocal
        from app.models.procurement import User
        seed_all()
        with SessionLocal() as db:
            print("USERS=", db.query(User).count())
        """,
        {"APP_ENV": "production", "JWT_SECRET_KEY": _SECRET},
    )
    assert r.returncode == 0, r.stderr
    assert "USERS= 0" in r.stdout


def test_production_demo_accounts_use_env_passwords_not_defaults():
    r = _run_isolated(
        """
        from fastapi.testclient import TestClient
        from data.seed.seed_data import seed_all
        from app.main import app
        seed_all()
        with TestClient(app) as c:
            ok = c.post("/api/auth/login", json={"email": "admin@procureai.demo", "password": "Gen3rated-Admin-pw"}).status_code
            old = c.post("/api/auth/login", json={"email": "admin@procureai.demo", "password": "Admin@123"}).status_code
            print("RESULT", ok, old)
        """,
        {"APP_ENV": "production", "JWT_SECRET_KEY": _SECRET, "ALLOW_DEMO_USERS": "true",
         "DEMO_ADMIN_PASSWORD": "Gen3rated-Admin-pw", "DEMO_OFFICER_PASSWORD": "Gen3rated-Off-pw1", "DEMO_VIEWER_PASSWORD": "Gen3rated-View-pw1"},
    )
    assert r.returncode == 0, r.stderr
    assert "RESULT 200 401" in r.stdout
