"""Authentication & user administration endpoints.

Security notes:
- Public registration ALWAYS creates a `Viewer`. A client-supplied role is ignored.
- Only an authenticated Admin can change roles or deactivate accounts (all audited).
- Failed logins are throttled per email + client IP.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.database.session import get_db
from app.models.procurement import User
from app.schemas.procurement import (
    TokenResponse,
    UserActiveUpdate,
    UserLogin,
    UserOut,
    UserRegister,
    UserRoleUpdate,
)
from app.services.audit import record_audit_log

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_password_policy(password: str) -> None:
    """Raise 422 if the password does not meet the minimum policy."""
    settings = get_settings()
    problems: list[str] = []
    if len(password) < settings.min_password_length:
        problems.append(f"at least {settings.min_password_length} characters")
    if not re.search(r"[A-Za-z]", password):
        problems.append("a letter")
    if not re.search(r"\d", password):
        problems.append("a digit")
    if problems:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must contain " + ", ".join(problems) + ".",
        )


def _client_key(request: Request, email: str) -> str:
    host = request.client.host if request.client else "unknown"
    return f"{email.lower().strip()}|{host}"


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.allow_public_registration:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Public registration is disabled")

    email = payload.email.lower().strip()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid email address")
    validate_password_policy(payload.password)

    if db.query(User).filter(User.email == email).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="Viewer",  # never taken from the request
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_audit_log(
        db,
        action="user.register",
        entity_type="User",
        entity_id=user.id,
        details={"email": user.email, "role": user.role},
        actor=user,
    )
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.email, user.role)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)):
    settings = get_settings()
    key = _client_key(request, payload.email)
    wait = rate_limit.seconds_until_unlocked(key, settings.login_max_failures, settings.login_lockout_seconds)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )

    user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        rate_limit.record_failure(key, settings.login_lockout_seconds)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    rate_limit.clear(key)
    record_audit_log(
        db,
        action="user.login",
        entity_type="User",
        entity_id=user.id,
        details={"email": user.email},
        actor=user,
    )
    db.commit()
    token = create_access_token(user.id, user.email, user.role)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


# ---------------------------------------------------------------- admin user management
def _active_admin_count(db: Session) -> int:
    return db.query(User).filter(User.role == "Admin", User.is_active.is_(True)).count()


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _admin: User = Depends(require_roles("Admin"))):
    return [UserOut.model_validate(u) for u in db.query(User).order_by(User.id).all()]


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("Admin")),
):
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if target.role == "Admin" and payload.role != "Admin" and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot demote the last active Admin")
    old_role = target.role
    target.role = payload.role
    record_audit_log(
        db,
        action="user.role_changed",
        entity_type="User",
        entity_id=target.id,
        details={"email": target.email, "from": old_role, "to": payload.role},
        actor=admin,
    )
    db.commit()
    db.refresh(target)
    return UserOut.model_validate(target)


@router.patch("/users/{user_id}/active", response_model=UserOut)
def update_user_active(
    user_id: int,
    payload: UserActiveUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("Admin")),
):
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not payload.is_active and target.role == "Admin" and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot deactivate the last active Admin")
    target.is_active = payload.is_active
    record_audit_log(
        db,
        action="user.activated" if payload.is_active else "user.deactivated",
        entity_type="User",
        entity_id=target.id,
        details={"email": target.email},
        actor=admin,
    )
    db.commit()
    db.refresh(target)
    return UserOut.model_validate(target)
