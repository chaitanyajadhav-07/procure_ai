"""TrueForge Agent Harness orchestration, streaming event tracking, and recoverable pause/resume service."""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from trueforge_sdk.events import is_event_delta, merge_event_delta

from agents.configuration.trueforge_setup import (
    ORCHESTRATOR_AGENT_NAME,
    configure_model_provider,
    ensure_orchestrator_agent,
    get_trueforge_client,
    register_procureai_mcp,
)
from agents.subagents.definitions import SpecialistResult
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.procurement import AgentRun, Approval, Evaluation, PurchaseOrder, PurchaseRequest, Quotation, User
from app.services.audit import record_audit_log
from app.services.llm_router import get_llm_router


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_trueforge_readiness() -> dict[str, Any]:
    """Probe the running TrueForge server, registered models, and MCP connector status."""
    settings = get_settings()
    client = get_trueforge_client(settings.trueforge_base_url, settings.trueforge_api_key or None)
    try:
        models_resp = client.models.list()
        models = getattr(models_resp, "data", []) or []
        mcp_resp = client.settings.mcp_servers.list()
        mcps = getattr(mcp_resp, "data", []) or []
        return {
            "reachable": True,
            "base_url": settings.trueforge_base_url,
            "configured_models": [getattr(m, "name", str(m)) for m in models],
            "configured_mcp_servers": [getattr(s, "name", str(s)) for s in mcps],
            "has_model": len(models) > 0,
        }
    except Exception as exc:
        return {
            "reachable": False,
            "base_url": settings.trueforge_base_url,
            "configured_models": [],
            "configured_mcp_servers": [],
            "has_model": False,
            "error": str(exc),
        }


def sync_trueforge_configuration(
    *,
    provider: str | None = None,
    api_key: str | None = None,
    model_id: str | None = None,
    model_name: str | None = None,
    custom_base_url: str | None = None,
) -> dict[str, Any]:
    """Ensure model provider, procureai-mcp, and orchestrator agent are synced in TrueForge."""
    settings = get_settings()
    client = get_trueforge_client(settings.trueforge_base_url, settings.trueforge_api_key or None)

    register_procureai_mcp(
        client,
        settings.mcp_server_url,
        settings.mcp_server_name,
        mcp_auth_token=settings.mcp_auth_token,
    )

    prov = provider or settings.trueforge_model_provider
    key = api_key if api_key is not None else settings.trueforge_model_api_key
    m_id = model_id or settings.trueforge_model_id
    m_name = model_name or settings.trueforge_model_name
    c_url = custom_base_url if custom_base_url is not None else settings.trueforge_custom_base_url

    router = get_llm_router()
    if prov == "router" or (provider is None and router.has_multi_target_env(settings)):
        if not router.list_targets():
            raise RuntimeError(
                "LLM Failover Router selected, but no targets/keys are configured. "
                "Add at least one provider target in Settings or environment variables."
            )
        prov = "router"
        c_url = settings.llm_router_base_url
        key = settings.llm_router_token
        m_id = "procureai-router"
        m_name = "procureai-router"

    model_fqn = None
    if key or (prov in {"custom", "router"} and c_url):
        model_fqn = configure_model_provider(
            client,
            provider=prov,
            model_id=m_id,
            model_name=m_name,
            api_key=key,
            custom_base_url=c_url,
        )
    else:
        existing_models = getattr(client.models.list(), "data", []) or []
        if existing_models:
            first_m = existing_models[0]
            model_fqn = getattr(first_m, "name", None) or getattr(first_m, "fqn", None)

    if not model_fqn:
        raise RuntimeError(
            "No LLM model provider is configured in TrueForge. "
            "Configure an API key (Gemini, OpenAI, Anthropic, or Custom OpenAI-compatible URL) in Settings or .env."
        )

    enable_sandbox = bool(settings.daytona_api_key)
    enable_memory = bool(settings.zep_api_key)

    agent_resp = ensure_orchestrator_agent(
        client,
        model_fqn=model_fqn,
        mcp_server_name=settings.mcp_server_name,
        enable_sandbox=enable_sandbox,
        enable_memory=enable_memory,
    )
    return {
        "agent_name": ORCHESTRATOR_AGENT_NAME,
        "agent_id": getattr(getattr(agent_resp, "data", None), "id", None),
        "model_fqn": model_fqn,
        "mcp_server": settings.mcp_server_name,
        "sandbox_enabled": enable_sandbox,
        "memory_enabled": enable_memory,
    }


def _append_run_event(db: Session, run: AgentRun, event_payload: dict[str, Any]) -> None:
    log = list(run.events_log or [])
    log.append({"timestamp": _utc_iso(), **event_payload})
    run.events_log = log
    db.add(run)
    db.commit()


def _extract_tool_call_details(events_index: dict[str, Any], source_event_id: str, tool_call_id: str) -> tuple[str, dict[str, Any]]:
    msg = events_index.get(source_event_id)
    if msg is None:
        return "create_purchase_order", {}
    for tc in getattr(msg, "tool_calls", None) or []:
        if tc.id == tool_call_id:
            tool_info = getattr(tc, "tool_info", None)
            tname = getattr(tool_info, "name", None) or tc.function.name
            raw_args = tc.function.arguments or "{}"
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = {"raw": raw_args}
            if tname == "call_tool" and "tool_name" in args:
                tname = args["tool_name"]
                inner_args = args.get("arguments") or args.get("tool_arguments") or {}
                if isinstance(inner_args, str):
                    try:
                        inner_args = json.loads(inner_args)
                    except json.JSONDecodeError:
                        inner_args = {"raw": inner_args}
                return tname, inner_args if isinstance(inner_args, dict) else {}
            return tname, args if isinstance(args, dict) else {}
    return "create_purchase_order", {}


def _try_parse_specialist_contract(content: str, title: str, request_id: int, tools_called: list[str]) -> dict[str, Any]:
    """Validate optional JSON specialist output or build an inspectable structured record."""
    parsed_data: dict[str, Any] = {}
    try:
        start = content.find("{")
        end = content.rfind("}")
        if start != -1 and end > start:
            candidate = json.loads(content[start : end + 1])
            if isinstance(candidate, dict) and "agent" in candidate:
                validated = SpecialistResult.model_validate(candidate)
                return validated.model_dump()
    except Exception:
        pass
    return SpecialistResult(
        agent=title,
        status="completed",
        request_id=request_id,
        task=title,
        tools_called=tools_called,
        data=parsed_data,
        evidence=[content[:300]] if content else [],
    ).model_dump()


def _create_pending_approval_from_trueforge(
    db: Session,
    run: AgentRun,
    pr: PurchaseRequest,
    session_id: str,
    turn_id: str,
    thread_id: str,
    tool_call_id: str,
    tool_name: str,
    tool_args: dict[str, Any],
) -> Approval:
    db.expire_all()
    db.refresh(pr)
    idem_key = f"{session_id}:{turn_id}:{tool_call_id}"
    existing = db.query(Approval).filter(Approval.idempotency_key == idem_key).first()
    if existing is not None:
        return existing

    vendor_id = tool_args.get("vendor_id") or pr.recommended_vendor_id
    if vendor_id is None:
        top_ev = (
            db.query(Evaluation)
            .filter(Evaluation.request_id == pr.id, Evaluation.is_eligible.is_(True))
            .order_by(Evaluation.rank.asc())
            .first()
        )
        vendor_id = top_ev.vendor_id if top_ev else 1

    ev = (
        db.query(Evaluation)
        .filter(Evaluation.request_id == pr.id, Evaluation.vendor_id == int(vendor_id))
        .order_by(Evaluation.id.desc())
        .first()
    )
    quot_id = tool_args.get("quotation_id") or (ev.quotation_id if ev else None)
    quot = db.query(Quotation).filter(Quotation.id == int(quot_id)).first() if quot_id else None

    total_amount = float(quot.total_cost) if (quot and quot.total_cost) else float(pr.budget)
    risk_level = ev.risk_level if ev else "Medium"
    risk_warnings = [f"[{rf.get('severity')}] {rf.get('message')}" for rf in (ev.risk_findings if ev else [])]
    eval_summary = ev.explanation if ev else "Pending Procurement Officer authorization."

    approval = Approval(
        request_id=pr.id,
        run_id=run.id,
        vendor_id=int(vendor_id),
        quotation_id=int(quot_id) if quot_id else None,
        evaluation_id=ev.id if ev else None,
        evaluation_version=pr.evaluation_version,
        trueforge_session_id=session_id,
        trueforge_turn_id=turn_id,
        trueforge_thread_id=thread_id,
        trueforge_tool_call_id=tool_call_id,
        tool_name=tool_name,
        tool_arguments=tool_args,
        total_amount=total_amount,
        risk_level=risk_level,
        risk_warnings=risk_warnings,
        evaluation_summary=eval_summary,
        status="pending",
        resume_status="not_applicable",
        idempotency_key=idem_key,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.add(approval)
    pr.status = "Awaiting Approval"
    run.status = "paused"
    run.current_task = f"Paused at TrueForge checkpoint: {tool_name}"
    run.active_agent = "Approval Checkpoint"
    db.flush()

    record_audit_log(
        db,
        action="trueforge.approval_paused",
        entity_type="Approval",
        entity_id=approval.id,
        details={
            "tool_name": tool_name,
            "tool_call_id": tool_call_id,
            "vendor_id": vendor_id,
            "quotation_id": quot_id,
            "evaluation_id": ev.id if ev else None,
            "total_amount": total_amount,
        },
        actor_email="trueforge-harness",
        actor_role="agent",
    )
    db.commit()
    db.refresh(approval)
    return approval


def _process_trueforge_stream(
    db: Session,
    run: AgentRun,
    pr: PurchaseRequest,
    stream: Any,
    session_id: str,
    events_index: dict[str, Any],
    subagents: dict[str, Any],
    initial_turn_id: str | None = None,
) -> str:
    """Process a TrueForge turn SSE stream; returns terminal state ('paused', 'done', 'error', etc.)."""
    turn_id = initial_turn_id
    last_event_id = None
    pending_approvals: list[Any] = []

    for event in stream:
        last_event_id = getattr(event, "id", last_event_id)
        etype = getattr(event, "type", "unknown")

        if is_event_delta(event):
            base = events_index.get(event.id)
            if base is not None:
                merge_event_delta(base, event)
            continue

        events_index[event.id] = event

        if etype == "turn.created":
            turn_id = event.turn_id
            run.trueforge_turn_id = turn_id
            _append_run_event(db, run, {"type": "turn.created", "turn_id": turn_id, "agent": "Procurement Orchestrator"})

        elif etype == "mcp.initialize":
            servers = [getattr(s, "name", str(s)) for s in (getattr(event, "mcp_servers", None) or [])]
            _append_run_event(db, run, {"type": "mcp.initialize", "mcp_servers": servers})

        elif etype == "thread.created":
            tid = event.thread_id
            title = getattr(event, "title", tid)
            agent_info = getattr(event, "agent_info", None)
            task_input = getattr(agent_info, "input", "") if agent_info else ""
            subagents[tid] = {
                "name": title,
                "title": title,
                "task": str(task_input)[:300],
                "tools_called": [],
                "status": "running",
                "started_at": _utc_iso(),
            }
            run.subagents_summary = dict(subagents)
            run.active_agent = title
            _append_run_event(db, run, {"type": "thread.created", "thread_id": tid, "title": title, "task": str(task_input)[:200]})

        elif etype == "thread.done":
            tid = event.thread_id
            title = getattr(event, "title", tid)
            state_obj = getattr(event, "state", None)
            st = getattr(state_obj, "status", "done")
            out = getattr(state_obj, "output", None)
            err_msg = getattr(state_obj, "error", None)
            out_text = str(getattr(out, "content", "") or "") if out else ""
            prev = subagents.get(tid, {})
            tools_called = prev.get("tools_called", [])
            if st == "error":
                contract = SpecialistResult(
                    agent=title,
                    status="failed",
                    request_id=pr.id,
                    task=prev.get("task", title),
                    tools_called=tools_called,
                    data={},
                    evidence=[],
                    errors=[str(err_msg or out_text or "Sub-agent thread failed")],
                ).model_dump()
            else:
                contract = _try_parse_specialist_contract(out_text, title, pr.id, tools_called)
            subagents[tid] = {
                **prev,
                "name": title,
                "title": title,
                "status": st,
                "completed_at": _utc_iso(),
                "result": contract,
            }
            run.subagents_summary = dict(subagents)
            run.active_agent = "Procurement Orchestrator"
            _append_run_event(
                db,
                run,
                {
                    "type": "thread.done",
                    "thread_id": tid,
                    "title": title,
                    "status": st,
                    "specialist_status": contract.get("status"),
                    **({"error": str(err_msg)} if err_msg else {}),
                },
            )

        elif etype == "model.message":
            tid = getattr(event, "thread_id", "main")
            tcalls = getattr(event, "tool_calls", None) or []
            if tcalls:
                names = [getattr(getattr(tc, "tool_info", None), "name", None) or tc.function.name for tc in tcalls]
                if tid in subagents:
                    subagents[tid].setdefault("tools_called", []).extend(names)
                    run.subagents_summary = dict(subagents)
                run.current_task = f"Calling tools: {', '.join(names)}"
                _append_run_event(db, run, {"type": "tool.call", "thread_id": tid, "tools": names})
            elif getattr(event, "content", None):
                _append_run_event(
                    db,
                    run,
                    {"type": "model.message", "thread_id": tid, "content_preview": str(event.content)[:500]},
                )

        elif etype == "tool.response":
            _append_run_event(
                db,
                run,
                {
                    "type": "tool.response",
                    "thread_id": getattr(event, "thread_id", "main"),
                    "tool_call_id": getattr(event, "tool_call_id", ""),
                    "content_preview": str(getattr(event, "content", ""))[:400],
                },
            )

        elif etype == "tool.approval_required":
            pending_approvals.append(event)
            _append_run_event(
                db,
                run,
                {
                    "type": "tool.approval_required",
                    "thread_id": getattr(event, "thread_id", "main"),
                    "tool_calls": [tc.id for tc in (getattr(event, "tool_calls", None) or [])],
                },
            )

        elif etype == "turn.update":
            st = getattr(getattr(event, "state", None), "status", "")
            if st == "paused":
                for pending in pending_approvals:
                    for ref in pending.tool_calls:
                        tname, targs = _extract_tool_call_details(events_index, ref.source_event_id, ref.id)
                        _create_pending_approval_from_trueforge(
                            db,
                            run,
                            pr,
                            session_id,
                            turn_id or run.trueforge_turn_id or "",
                            pending.thread_id,
                            ref.id,
                            tname,
                            targs,
                        )
                meta = dict(run.subagents_summary or {})
                meta["_last_event_id"] = last_event_id
                run.subagents_summary = meta
                _append_run_event(db, run, {"type": "turn.paused", "last_event_id": last_event_id})
                return "paused"

        elif etype == "turn.done":
            st = getattr(getattr(event, "state", None), "status", "done")
            if st == "done":
                out = getattr(event.state, "output", None)
                content = getattr(out, "content", "") if out else ""
                run.status = "completed"
                run.current_task = "Procurement workflow completed"
                run.active_agent = "Completed"
                run.completed_at = datetime.now(timezone.utc)
                if pr.status == "Running":
                    pr.status = "Evaluation Complete"
                _append_run_event(db, run, {"type": "turn.done", "status": "done", "output_preview": str(content)[:800]})
                return "done"
            if st == "error":
                err_msg = getattr(event.state, "message", "Unknown TrueForge turn error")
                run.status = "failed"
                run.error_message = err_msg
                pr.status = "Failed"
                _append_run_event(db, run, {"type": "turn.error", "message": err_msg})
                return "error"
            run.status = st
            _append_run_event(db, run, {"type": "turn.done", "status": st})
            return st

    return "ended"


def _run_orchestration_worker(run_id: int, request_id: int) -> None:
    """Background worker executing a real TrueForge turn stream for a PurchaseRequest."""
    settings = get_settings()
    db = SessionLocal()
    try:
        run = db.query(AgentRun).filter(AgentRun.id == run_id).first()
        pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
        if run is None or pr is None:
            return

        run.status = "running"
        run.current_task = "Syncing TrueForge agent and MCP connector"
        db.commit()

        sync_info = sync_trueforge_configuration()
        _append_run_event(db, run, {"type": "trueforge.synced", **sync_info})

        client = get_trueforge_client(settings.trueforge_base_url, settings.trueforge_api_key or None)
        session_resp = client.sessions.create(
            agent={"name": ORCHESTRATOR_AGENT_NAME},
            metadata={"request_code": pr.request_code, "run_code": run.run_code},
        )
        session_id = session_resp.data.id
        run.trueforge_session_id = session_id
        run.current_task = "Running Procurement Orchestrator in TrueForge"
        db.commit()

        prompt = (
            f"Execute the complete autonomous procurement workflow for Purchase Request ID {pr.id} ({pr.request_code}).\n"
            f"Title: {pr.title}\n"
            f"Raw Request: {pr.raw_text}\n"
            f"Category: {pr.category}, Quantity: {pr.quantity}, Budget: {pr.currency} {pr.budget:,.2f}, "
            f"Max Delivery: {pr.delivery_days} days, Min Warranty: {pr.warranty_years} years, "
            f"Mandatory Specs: {json.dumps(pr.mandatory_specs)}.\n\n"
            "Follow your instructions: inspect the purchase request and memory, discover vendors and quotations "
            "(using parallel subagents where helpful), run deterministic sandbox scoring (`calculate_vendor_score`), "
            "verify risks, select the best eligible Low/Medium-risk vendor, and invoke `create_purchase_order` so the "
            "human approval checkpoint triggers cleanly."
        )

        events_index: dict[str, Any] = {}
        subagents: dict[str, Any] = {}
        with client.sessions.create_turn_stream(
            session_id=session_id,
            input=[{"type": "user.message", "content": prompt}],
        ) as stream:
            _process_trueforge_stream(db, run, pr, stream, session_id, events_index, subagents)

    except Exception as exc:
        run = db.query(AgentRun).filter(AgentRun.id == run_id).first()
        pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).first()
        if run:
            run.status = "failed"
            run.error_message = str(exc)
            run.current_task = "Execution failed"
            _append_run_event(db, run, {"type": "execution.error", "error": str(exc)})
        if pr and pr.status == "Running":
            pr.status = "Failed"
        db.commit()
    finally:
        db.close()


def start_procurement_orchestration(
    db: Session,
    pr: PurchaseRequest,
    actor: User,
    background_tasks: BackgroundTasks,
) -> AgentRun:
    """Validate TrueForge connectivity and launch an AgentRun for a PurchaseRequest."""
    readiness = check_trueforge_readiness()
    if not readiness["reachable"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"TrueForge harness server is not reachable at {readiness['base_url']}: {readiness.get('error')}",
        )
    if not readiness["has_model"] and not get_settings().trueforge_model_api_key and not get_settings().trueforge_custom_base_url:
        raise HTTPException(
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            detail=(
                "No LLM model provider is configured in TrueForge. "
                "Please configure a model API key (Gemini, OpenAI, Anthropic, or Custom OpenAI-compatible endpoint) "
                "in Settings before starting autonomous orchestration."
            ),
        )

    run_code = f"RUN-{pr.request_code}-{uuid.uuid4().hex[:5].upper()}"
    run = AgentRun(
        run_code=run_code,
        request_id=pr.id,
        trueforge_agent_name=ORCHESTRATOR_AGENT_NAME,
        status="queued",
        current_task="Queued for TrueForge execution",
        active_agent="Procurement Orchestrator",
        events_log=[{"timestamp": _utc_iso(), "type": "run.queued", "request_code": pr.request_code}],
        subagents_summary={},
    )
    db.add(run)
    pr.status = "Running"
    db.flush()

    record_audit_log(
        db,
        action="agent_run.start",
        entity_type="AgentRun",
        entity_id=run.id,
        details={"run_code": run_code, "request_code": pr.request_code},
        actor=actor,
    )
    db.commit()
    db.refresh(run)

    background_tasks.add_task(_run_orchestration_worker, run.id, pr.id)
    return run


def resume_trueforge_after_approval(
    db: Session,
    approval: Approval,
    approved: bool,
    reason: str | None,
) -> dict[str, Any]:
    """Resume a paused TrueForge turn via `user.tool_approval` with recoverable failure handling."""
    if not approval.trueforge_session_id or not approval.trueforge_turn_id or not approval.trueforge_tool_call_id:
        return {"resumed": False, "resume_status": approval.resume_status}

    settings = get_settings()
    client = get_trueforge_client(settings.trueforge_base_url, settings.trueforge_api_key or None)
    run = db.query(AgentRun).filter(AgentRun.id == approval.run_id).first() if approval.run_id else None
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == approval.request_id).first()

    approval.resume_status = "pending_resume"
    approval.resume_attempts = (approval.resume_attempts or 0) + 1
    approval.resume_error = None
    db.commit()

    meta = dict(run.subagents_summary or {}) if run else {}
    last_event_id = meta.get("_last_event_id")

    approval_payload = (
        {"status": "allow"}
        if approved
        else {"status": "deny", "reason": reason or "Rejected by Procurement Officer"}
    )
    user_event = {
        "type": "user.tool_approval",
        "thread_id": approval.trueforge_thread_id or "main",
        "tool_call_id": approval.trueforge_tool_call_id,
        "approval": approval_payload,
    }

    events_index: dict[str, Any] = {}
    subagents = dict(meta)

    if run and pr:
        run.status = "running"
        run.current_task = "Resuming TrueForge turn after human decision"
        _append_run_event(
            db,
            run,
            {"type": "user.tool_approval", "decision": "allow" if approved else "deny", "reason": reason},
        )

    try:
        sub_kwargs: dict[str, Any] = {
            "session_id": approval.trueforge_session_id,
            "turn_id": approval.trueforge_turn_id,
            "request_options": {"timeout": 600},
        }
        if last_event_id:
            sub_kwargs["after_event_id"] = last_event_id

        with client.sessions.subscribe_to_turn(**sub_kwargs) as resume_stream:
            client.sessions.create_turn_events(
                session_id=approval.trueforge_session_id,
                turn_id=approval.trueforge_turn_id,
                events=[user_event],
            )
            if run and pr:
                terminal = _process_trueforge_stream(
                    db,
                    run,
                    pr,
                    resume_stream,
                    approval.trueforge_session_id,
                    events_index,
                    subagents,
                    initial_turn_id=approval.trueforge_turn_id,
                )
            else:
                terminal = "done"
                for ev in resume_stream:
                    if getattr(ev, "type", None) == "turn.done":
                        terminal = getattr(getattr(ev, "state", None), "status", "done")
                        break

        db.refresh(approval)
        po_exists = db.query(PurchaseOrder).filter(PurchaseOrder.request_id == approval.request_id).first() is not None
        if approved and po_exists:
            approval.resume_status = "po_created"
        elif terminal in {"done", "paused"}:
            approval.resume_status = "resumed"
        else:
            approval.resume_status = "resume_failed"
            approval.resume_error = f"TrueForge resumed with terminal state '{terminal}'."

        record_audit_log(
            db,
            action="trueforge.resume_completed",
            entity_type="Approval",
            entity_id=approval.id,
            details={"resume_status": approval.resume_status, "po_created": po_exists},
            actor_email="trueforge-harness",
            actor_role="agent",
        )
        db.commit()
        return {"resumed": True, "resume_status": approval.resume_status}

    except Exception as exc:
        db.rollback()
        ap = db.query(Approval).filter(Approval.id == approval.id).first()
        if ap:
            ap.resume_status = "resume_failed"
            ap.resume_error = f"TrueForge resume error: {str(exc)[:400]}"
            if run:
                r = db.query(AgentRun).filter(AgentRun.id == run.id).first()
                if r:
                    r.status = "failed"
                    r.error_message = ap.resume_error
                    _append_run_event(db, r, {"type": "trueforge.resume_failed", "error": ap.resume_error})
            record_audit_log(
                db,
                action="trueforge.resume_failed",
                entity_type="Approval",
                entity_id=ap.id,
                details={"error": ap.resume_error, "attempts": ap.resume_attempts},
                actor_email="trueforge-harness",
                actor_role="agent",
            )
            db.commit()
        return {"resumed": False, "resume_status": "resume_failed", "error": str(exc)}
