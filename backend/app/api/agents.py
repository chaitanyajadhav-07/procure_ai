"""Agent Run monitoring, live SSE event streaming, and TrueForge settings endpoints."""

from __future__ import annotations

import asyncio
import json
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user, require_roles
from app.database.session import SessionLocal, get_db
from app.models.procurement import AgentRun, User
from app.schemas.procurement import AgentRunOut, TrueForgeProviderConfigIn
from app.services.audit import record_audit_log
from app.services.llm_router import get_llm_router
from app.services.trueforge_service import check_trueforge_readiness, sync_trueforge_configuration

router = APIRouter(tags=["Agent Monitor & TrueForge Settings"])


@router.get("/api/agents/runs", response_model=list[AgentRunOut])
def list_agent_runs(
    request_id: int | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(AgentRun)
    if request_id is not None:
        q = q.filter(AgentRun.request_id == request_id)
    return q.order_by(AgentRun.id.desc()).all()


@router.get("/api/agents/runs/{run_id}", response_model=AgentRunOut)
def get_agent_run(
    run_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    run = db.query(AgentRun).filter(AgentRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found")
    return run


@router.get("/api/agents/runs/{run_id}/events")
def get_agent_run_events(
    run_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    run = db.query(AgentRun).filter(AgentRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found")
    return {
        "run_id": run.id,
        "run_code": run.run_code,
        "status": run.status,
        "current_task": run.current_task,
        "active_agent": run.active_agent,
        "error_message": run.error_message,
        "subagents_summary": run.subagents_summary,
        "events": run.events_log or [],
    }


@router.get("/api/agents/runs/{run_id}/stream")
async def stream_agent_run_events(
    run_id: int,
    _user: User = Depends(get_current_user),
):
    """Server-Sent Events endpoint streaming persisted TrueForge events as they arrive."""

    async def event_generator() -> AsyncGenerator[str, None]:
        sent_count = 0
        for _ in range(180):
            with SessionLocal() as db:
                run = db.query(AgentRun).filter(AgentRun.id == run_id).first()
                if run is None:
                    yield f"event: error\ndata: {json.dumps({'error': 'Run not found'})}\n\n"
                    return
                events = run.events_log or []
                while sent_count < len(events):
                    ev = events[sent_count]
                    sent_count += 1
                    yield f"data: {json.dumps(ev, default=str)}\n\n"
                if run.status in {"completed", "failed", "rejected", "cancelled"}:
                    yield f"event: status\ndata: {json.dumps({'status': run.status, 'current_task': run.current_task})}\n\n"
                    return
            await asyncio.sleep(0.8)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/api/settings/trueforge")
def get_trueforge_settings(_user: User = Depends(get_current_user)):
    """Return TrueForge server connectivity and configured capabilities (keys redacted)."""
    settings = get_settings()
    readiness = check_trueforge_readiness()
    return {
        **readiness,
        "mcp_server_name": settings.mcp_server_name,
        "mcp_server_url": settings.mcp_server_url,
        "daytona_configured": bool(settings.daytona_api_key),
        "zep_configured": bool(settings.zep_api_key),
        "default_provider": settings.trueforge_model_provider,
        "default_model_id": settings.trueforge_model_id,
        "default_model_name": settings.trueforge_model_name,
        "llm_router": get_llm_router().get_status(),
    }


@router.post("/api/settings/trueforge")
def update_trueforge_settings(
    payload: TrueForgeProviderConfigIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("Admin")),
):
    """Configure model provider and sync procureai-mcp + orchestrator agent in TrueForge."""
    settings = get_settings()
    if payload.daytona_api_key:
        settings.daytona_api_key = payload.daytona_api_key
    if payload.zep_api_key:
        settings.zep_api_key = payload.zep_api_key
    settings.trueforge_model_provider = payload.provider
    settings.trueforge_model_id = payload.model_id
    settings.trueforge_model_name = payload.model_name
    if payload.api_key:
        settings.trueforge_model_api_key = payload.api_key
    if payload.custom_base_url:
        settings.trueforge_custom_base_url = payload.custom_base_url

    if payload.provider == "router" and payload.router_targets:
        get_llm_router().configure_targets([t.model_dump() for t in payload.router_targets], settings)

    try:
        synced = sync_trueforge_configuration(
            provider=payload.provider,
            api_key=payload.api_key,
            model_id=payload.model_id,
            model_name=payload.model_name,
            custom_base_url=payload.custom_base_url,
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"TrueForge configuration failed: {exc}") from exc

    record_audit_log(
        db,
        action="settings.trueforge_sync",
        entity_type="Settings",
        entity_id="trueforge",
        details={
            "provider": payload.provider,
            "model_id": payload.model_id,
            "mcp_server": settings.mcp_server_name,
            "router_targets": len(get_llm_router().list_targets()) if payload.provider == "router" else 0,
        },
        actor=current_user,
    )
    db.commit()
    return {"status": "synced", **synced}
