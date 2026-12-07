"""Audit logging helper for recording all sensitive and agentic actions."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.procurement import AuditLog, User


def record_audit_log(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str | int,
    details: dict[str, Any] | None = None,
    actor: User | None = None,
    actor_email: str = "system",
    actor_role: str = "system",
) -> AuditLog:
    """Create and persist an AuditLog entry."""
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_email=actor.email if actor else actor_email,
        actor_role=actor.role if actor else actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=details or {},
    )
    db.add(entry)
    db.flush()
    return entry
