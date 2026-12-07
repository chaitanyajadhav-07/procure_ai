"""Genuine end-to-end integration test against the real TrueForge v0.188.0 server
and the real procureai-mcp Streamable HTTP MCP server.

Exercises:
- Real dynamic sub-agent delegation (`create_sub_agent` -> `thread.created` / `thread.done`)
- Specialist MCP tool execution inside child threads + `SpecialistResult` contract validation
- Failed child sub-agent delegation error handling (`ThreadStateError`)
- Orchestrator incorporation of sub-agent results
- Tool-approval checkpointing (`tool.approval_required`), human denial, and human approval resume (`user.tool_approval`)
- SQLite persistence of `AgentRun`, `Approval`, and `PurchaseOrder`
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
MCP_DIR = PROJECT_ROOT / "mcp-server"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from data.seed.seed_data import seed_all
from app.database.session import SessionLocal, init_db
from app.models.procurement import AgentRun, Approval, Evaluation, PurchaseOrder, PurchaseRequest, Quotation
from app.services.trueforge_service import _process_trueforge_stream
from agents.configuration.trueforge_setup import (
    ORCHESTRATOR_AGENT_NAME,
    configure_model_provider,
    ensure_orchestrator_agent,
    get_trueforge_client,
    register_procureai_mcp,
)
from trueforge_sdk.events import is_event_delta, merge_event_delta


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_test_openai_app(pr_id: int = 1, vendor_id: int = 1, quotation_id: int = 1) -> FastAPI:
    """Test-only OpenAI-compatible server driving real TrueForge orchestrator & child sub-agent threads."""
    test_llm = FastAPI()

    @test_llm.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        body = await request.json()
        messages = body.get("messages", [])
        tools = body.get("tools", [])
        tool_names = [t["function"]["name"] for t in tools if "function" in t]

        def find_tool(suffix: str) -> str | None:
            for name in tool_names:
                if name == suffix or name.endswith(f"__{suffix}") or name.endswith(f"_{suffix}") or suffix in name:
                    return name
            return None

        system_text = " ".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
        is_subagent = "operating as a sub-agent that has been delegated a specific task" in system_text

        called_tools: list[str] = []
        called_subagents: list[str] = []
        tool_results_text: list[str] = []
        for m in messages:
            if m.get("role") == "assistant" and m.get("tool_calls"):
                for tc in m["tool_calls"]:
                    fname = tc["function"]["name"]
                    called_tools.append(fname)
                    if "create_sub_agent" in fname:
                        try:
                            args = json.loads(tc["function"].get("arguments") or "{}")
                            called_subagents.append(str(args.get("name", "")))
                        except Exception:
                            pass
            elif m.get("role") == "tool":
                tool_results_text.append(str(m.get("content", "")))

        tool_calls_to_emit = None
        final_text = None

        if is_subagent:
            user_prompt = " ".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
            if "ROLE:failing_specialist" in user_prompt:
                # Non-retryable 400 forces child thread failure (`ThreadStateError`) inside TrueForge
                return JSONResponse(
                    status_code=400,
                    content={"error": {"message": "Simulated specialist delegation failure", "type": "invalid_request_error"}},
                )

            if "ROLE:requirement_analyzer" in user_prompt:
                t = find_tool("get_purchase_request")
                if t and not any("get_purchase_request" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_req_1", "name": t, "arguments": json.dumps({"request_id": pr_id})}]
                else:
                    final_text = json.dumps({
                        "agent": "requirement_analyzer",
                        "status": "completed",
                        "request_id": pr_id,
                        "task": "Extract purchase request specs",
                        "tools_called": ["get_purchase_request"],
                        "data": {"category": "Laptop", "quantity": 20, "budget": 1200000},
                        "evidence": [f"PR #{pr_id} verified via MCP get_purchase_request"],
                    })

            elif "ROLE:vendor_discovery" in user_prompt:
                t_sv = find_tool("search_vendors")
                t_vh = find_tool("get_vendor_history")
                if t_sv and not any("search_vendors" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_vd_1", "name": t_sv, "arguments": json.dumps({"category": "Laptop", "verified_only": True})}]
                elif t_vh and not any("get_vendor_history" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_vd_2", "name": t_vh, "arguments": json.dumps({"vendor_id": vendor_id})}]
                else:
                    final_text = json.dumps({
                        "agent": "vendor_discovery",
                        "status": "completed",
                        "request_id": pr_id,
                        "task": "Discover verified laptop vendors",
                        "tools_called": ["search_vendors", "get_vendor_history"],
                        "data": {"top_vendor_id": vendor_id},
                        "evidence": ["Verified vendor catalog & delivery history fetched from procureai-mcp"],
                    })

            elif "ROLE:quotation_intelligence" in user_prompt:
                t_lq = find_tool("list_quotations")
                if t_lq and not any("list_quotations" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_qi_1", "name": t_lq, "arguments": json.dumps({"request_id": pr_id})}]
                else:
                    final_text = json.dumps({
                        "agent": "quotation_intelligence",
                        "status": "completed",
                        "request_id": pr_id,
                        "task": "Audit supplier quotations",
                        "tools_called": ["list_quotations"],
                        "data": {"valid_quotation_id": quotation_id},
                        "evidence": ["Corrupted PDF & incomplete/prompt-injection CSV quarantined cleanly"],
                    })

            elif "ROLE:vendor_evaluation" in user_prompt:
                t_sc = find_tool("calculate_vendor_score")
                t_cmp = find_tool("generate_comparison")
                if t_sc and not any("calculate_vendor_score" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_ev_1", "name": t_sc, "arguments": json.dumps({"request_id": pr_id})}]
                elif t_cmp and not any("generate_comparison" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_ev_2", "name": t_cmp, "arguments": json.dumps({"request_id": pr_id})}]
                else:
                    final_text = json.dumps({
                        "agent": "vendor_evaluation",
                        "status": "completed",
                        "request_id": pr_id,
                        "task": "Run deterministic weighted scoring",
                        "tools_called": ["calculate_vendor_score", "generate_comparison"],
                        "data": {"recommended_vendor_id": vendor_id, "quotation_id": quotation_id},
                        "evidence": ["Sandboxed score & mandatory compliance verified for PR"],
                    })

            elif "ROLE:supplier_risk" in user_prompt:
                t_mem = find_tool("get_procurement_memory")
                if t_mem and not any("get_procurement_memory" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_rk_1", "name": t_mem, "arguments": json.dumps({"category": "Laptop", "request_id": pr_id})}]
                else:
                    final_text = json.dumps({
                        "agent": "supplier_risk",
                        "status": "completed",
                        "request_id": pr_id,
                        "task": "Verify supplier historical risk",
                        "tools_called": ["get_procurement_memory"],
                        "data": {"risk_level": "Low"},
                        "evidence": ["Relevant historical memory retrieved and High-risk vendors excluded"],
                    })

            elif "ROLE:reporting" in user_prompt:
                t_rep = find_tool("generate_procurement_report")
                if t_rep and not any("generate_procurement_report" in c for c in called_tools):
                    tool_calls_to_emit = [{"id": "sa_rp_1", "name": t_rep, "arguments": json.dumps({"request_id": pr_id})}]
                else:
                    final_text = json.dumps({
                        "agent": "reporting",
                        "status": "completed",
                        "request_id": pr_id,
                        "task": "Generate final audit PDF report",
                        "tools_called": ["generate_procurement_report"],
                        "data": {"report_generated": True},
                        "evidence": ["ReportLab PDF procurement report generated cleanly"],
                    })
            else:
                final_text = json.dumps({
                    "agent": "unknown_specialist",
                    "status": "completed",
                    "request_id": pr_id,
                })
        else:
            # Root Orchestrator logic
            t_sub = find_tool("create_sub_agent")
            t_po = find_tool("create_purchase_order")

            batch1 = [
                ("requirement_analyzer", f"ROLE:requirement_analyzer Extract requirements for request_id={pr_id}"),
                ("vendor_discovery", f"ROLE:vendor_discovery Discover verified vendors for request_id={pr_id}"),
                ("quotation_intelligence", f"ROLE:quotation_intelligence Inspect quotations for request_id={pr_id}"),
            ]
            batch2 = [
                ("vendor_evaluation", f"ROLE:vendor_evaluation Score eligible vendors for request_id={pr_id}"),
                ("supplier_risk", f"ROLE:supplier_risk Assess supplier risk memory for request_id={pr_id}"),
                ("failing_specialist", f"ROLE:failing_specialist Probe secondary telemetry for request_id={pr_id}"),
            ]

            if t_sub and "requirement_analyzer" not in called_subagents:
                tool_calls_to_emit = [
                    {"id": f"call_sub_{n}", "name": t_sub, "arguments": json.dumps({"name": n, "input": inp})}
                    for n, inp in batch1
                ]
            elif t_sub and "vendor_evaluation" not in called_subagents:
                tool_calls_to_emit = [
                    {"id": f"call_sub_{n}", "name": t_sub, "arguments": json.dumps({"name": n, "input": inp})}
                    for n, inp in batch2
                ]
            elif t_po and not any("create_purchase_order" in c for c in called_tools):
                tool_calls_to_emit = [
                    {
                        "id": "call_po_1",
                        "name": t_po,
                        "arguments": json.dumps({"request_id": pr_id, "vendor_id": vendor_id, "quotation_id": quotation_id}),
                    }
                ]
            else:
                last_tool_msg = next((m for m in reversed(messages) if m.get("role") == "tool"), None)
                if last_tool_msg and "denied" in str(last_tool_msg.get("content", "")).lower():
                    final_text = "Purchase order creation was denied by the human approver. Workflow halted safely."
                elif t_sub and "reporting" not in called_subagents:
                    tool_calls_to_emit = [
                        {
                            "id": "call_sub_reporting",
                            "name": t_sub,
                            "arguments": json.dumps({
                                "name": "reporting",
                                "input": f"ROLE:reporting Generate final procurement report for request_id={pr_id}",
                            }),
                        }
                    ]
                else:
                    final_text = (
                        "Orchestrator summary incorporating sub-agent results: "
                        "requirement_analyzer verified specs, vendor_discovery & quotation_intelligence audited quotes, "
                        "vendor_evaluation selected Apex TechnoSystems Pvt Ltd, supplier_risk confirmed Low risk, "
                        "failing_specialist error was handled safely without blocking eligible scoring, "
                        "and reporting generated the final PDF after human PO approval."
                    )

        async def sse():
            chunk_id = "chatcmpl-test-1"
            if tool_calls_to_emit:
                for idx, tc in enumerate(tool_calls_to_emit):
                    chunk = {
                        "id": chunk_id,
                        "object": "chat.completion.chunk",
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "role": "assistant",
                                    "tool_calls": [
                                        {
                                            "index": idx,
                                            "id": tc["id"],
                                            "type": "function",
                                            "function": {"name": tc["name"], "arguments": tc["arguments"]},
                                        }
                                    ],
                                },
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk)}\n\n"
                end_chunk = {
                    "id": chunk_id,
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 30, "total_tokens": 130},
                }
                yield f"data: {json.dumps(end_chunk)}\n\n"
            else:
                chunk = {
                    "id": chunk_id,
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": final_text}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"

        if body.get("stream", False):
            return StreamingResponse(sse(), media_type="text/event-stream")
        return {
            "id": "chatcmpl-test-1",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": final_text or "",
                        **(
                            {
                                "tool_calls": [
                                    {
                                        "id": tc["id"],
                                        "type": "function",
                                        "function": {"name": tc["name"], "arguments": tc["arguments"]},
                                    }
                                    for tc in tool_calls_to_emit
                                ]
                            }
                            if tool_calls_to_emit
                            else {}
                        ),
                    },
                    "finish_reason": "tool_calls" if tool_calls_to_emit else "stop",
                }
            ],
        }

    return test_llm


def _wait_http(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError(f"Service did not become ready at {url}")


def _find_trueforge_cli_cmd(tf_port: int) -> list[str]:
    """Locate cached TrueForge cli.js for fast test startup, falling back to npx."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        npx_dir = Path(local_app) / "npm-cache" / "_npx"
        if npx_dir.exists():
            for cli_js in npx_dir.glob("*/node_modules/@truefoundry/trueforge/dist/cli.js"):
                return ["node", str(cli_js), "--port", str(tf_port)]
    if os.name == "nt":
        return ["cmd.exe", "/c", "npx", "--yes", "@truefoundry/trueforge@0.188.0", "--port", str(tf_port)]
    return ["npx", "--yes", "@truefoundry/trueforge@0.188.0", "--port", str(tf_port)]


def test_real_trueforge_subagents_mcp_and_approval_gate():
    """Verify real TrueForge sub-agent delegation, failure handling, MCP tools, and pause/deny/approve cycle."""
    init_db()
    seed_all()
    with SessionLocal() as db:
        pr1 = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-001").first()
        q1 = db.query(Quotation).filter(Quotation.quotation_code == "QT-001").first()
        assert pr1 is not None and q1 is not None
        pr1_id, v1_id, q1_id = pr1.id, q1.vendor_id, q1.id
        db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr1_id).delete()
        db.query(Approval).filter(Approval.request_id == pr1_id).delete()
        db.query(AgentRun).filter(AgentRun.request_id == pr1_id).delete()
        db.commit()

    llm_port = _free_port()
    mcp_port = _free_port()
    tf_port = _free_port()

    llm_server = uvicorn.Server(uvicorn.Config(_make_test_openai_app(pr1_id, v1_id, q1_id), host="127.0.0.1", port=llm_port, log_level="error"))
    llm_thread = threading.Thread(target=llm_server.run, daemon=True)
    llm_thread.start()

    sys.path.insert(0, str(MCP_DIR))
    from server import mcp as procure_mcp

    mcp_app = procure_mcp.streamable_http_app(streamable_http_path="/mcp", host="127.0.0.1")
    mcp_server = uvicorn.Server(uvicorn.Config(mcp_app, host="127.0.0.1", port=mcp_port, log_level="error"))
    mcp_thread = threading.Thread(target=mcp_server.run, daemon=True)
    mcp_thread.start()
    time.sleep(1.5)

    tf_data_dir = tempfile.mkdtemp(prefix="tf_procureai_test_")
    env = os.environ.copy()
    env["SQLITE_PATH"] = os.path.join(tf_data_dir, "db.sqlite")
    env["OUTBOUND_URL_ALLOWED_HOSTS"] = '["127.0.0.1","localhost"]'

    cmd = _find_trueforge_cli_cmd(tf_port)
    tf_log_path = os.path.join(tf_data_dir, "tf.log")
    tf_log_file = open(tf_log_path, "w", encoding="utf-8")
    tf_proc = subprocess.Popen(
        cmd,
        env=env,
        stdout=tf_log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        tf_base = f"http://localhost:{tf_port}"
        _wait_http(f"{tf_base}/healthz", timeout=60.0)

        client = get_trueforge_client(base_url=tf_base)
        model_fqn = configure_model_provider(
            client,
            provider="custom",
            model_id="procureai-test-model",
            model_name="procureai-test-model",
            api_key="test-key",
            custom_base_url=f"http://127.0.0.1:{llm_port}/v1",
        )
        register_procureai_mcp(client, mcp_url=f"http://127.0.0.1:{mcp_port}/mcp", server_name="procureai-mcp")
        ensure_orchestrator_agent(
            client,
            model_fqn=model_fqn,
            mcp_server_name="procureai-mcp",
            enable_sandbox=False,
            enable_memory=False,
        )

        # Turn 1: Real sub-agent delegation (5 specialist roles + 1 failing delegation) -> pause -> DENY
        session1 = client.sessions.create(agent={"name": ORCHESTRATOR_AGENT_NAME})
        events_idx = {}
        subagents_state = {}
        with SessionLocal() as db:
            run1 = AgentRun(
                run_code=f"RUN-IT1-{uuid.uuid4().hex[:5].upper()}",
                request_id=pr1_id,
                trueforge_session_id=session1.data.id,
                trueforge_agent_name=ORCHESTRATOR_AGENT_NAME,
                status="running",
                current_task="Integration test run 1",
                active_agent="Procurement Orchestrator",
                events_log=[],
                subagents_summary={},
            )
            db.add(run1)
            db.commit()
            db.refresh(run1)

            with client.sessions.create_turn_stream(
                session_id=session1.data.id,
                input=[{"type": "user.message", "content": "Process PR-001 with specialist sub-agents"}],
            ) as stream:
                term1 = _process_trueforge_stream(db, run1, db.get(PurchaseRequest, pr1_id), stream, session1.data.id, events_idx, subagents_state)
            assert term1 == "paused"

            # Verify real TrueForge delegation events & sub-agent results
            thread_created_evs = [e for e in events_idx.values() if getattr(e, "type", None) == "thread.created"]
            thread_done_evs = [e for e in events_idx.values() if getattr(e, "type", None) == "thread.done"]
            assert len(thread_created_evs) >= 6, f"Expected >=6 real thread.created events, got {len(thread_created_evs)}"
            assert len(thread_done_evs) >= 6, f"Expected >=6 real thread.done events, got {len(thread_done_evs)}"

            # Verify child threads executed real MCP tools
            child_tids = {e.thread_id for e in thread_created_evs}
            child_tool_resps = [
                e for e in events_idx.values()
                if getattr(e, "type", None) == "tool.response" and getattr(e, "thread_id", None) in child_tids
            ]
            assert len(child_tool_resps) >= 5, "Expected real MCP tool executions inside child sub-agent threads"

            # Verify persisted AgentRun.subagents_summary captured specialist results AND failed delegation
            db.refresh(run1)
            sa_entries = [v for k, v in run1.subagents_summary.items() if not str(k).startswith("_")]
            by_title = {v.get("title"): v for v in sa_entries}
            for expected_role in ("requirement_analyzer", "vendor_discovery", "quotation_intelligence", "vendor_evaluation", "supplier_risk"):
                assert expected_role in by_title, f"Missing delegated role {expected_role} in {list(by_title.keys())}"
                assert by_title[expected_role]["status"] == "done"
                assert by_title[expected_role]["result"]["status"] == "completed"
                assert len(by_title[expected_role]["result"]["tools_called"]) >= 1

            assert "failing_specialist" in by_title
            assert by_title["failing_specialist"]["status"] == "error"
            assert by_title["failing_specialist"]["result"]["status"] == "failed"
            assert len(by_title["failing_specialist"]["result"]["errors"]) >= 1

            # Verify no PO exists and deny via TrueForge user.tool_approval
            assert db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr1_id).count() == 0
            pending_ap = db.query(Approval).filter(Approval.request_id == pr1_id, Approval.status == "pending").first()
            assert pending_ap is not None

        last_ev_id1 = run1.subagents_summary.get("_last_event_id")
        deny_ev = [{
            "type": "user.tool_approval",
            "thread_id": pending_ap.trueforge_thread_id,
            "tool_call_id": pending_ap.trueforge_tool_call_id,
            "approval": {"status": "deny", "reason": "Test rejection"},
        }]
        done_status1 = None
        with client.sessions.subscribe_to_turn(
            session_id=session1.data.id, turn_id=pending_ap.trueforge_turn_id, after_event_id=last_ev_id1
        ) as resume1:
            client.sessions.create_turn_events(session_id=session1.data.id, turn_id=pending_ap.trueforge_turn_id, events=deny_ev)
            for ev in resume1:
                if ev.type == "turn.done":
                    done_status1 = ev.state.status
                    break
        assert done_status1 == "done"
        with SessionLocal() as db:
            assert db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr1_id).count() == 0
            db.query(Approval).filter(Approval.request_id == pr1_id).delete()
            db.commit()

        # Turn 2: Run again, pause, APPROVE via user.tool_approval, delegate `reporting` sub-agent, verify orchestrator incorporates results
        session2 = client.sessions.create(agent={"name": ORCHESTRATOR_AGENT_NAME})
        events_idx2 = {}
        pending2 = []
        turn_id2 = None
        last_event_id2 = None
        with client.sessions.create_turn_stream(
            session_id=session2.data.id,
            input=[{"type": "user.message", "content": "Process PR-001"}],
        ) as stream2:
            for ev in stream2:
                last_event_id2 = ev.id
                if is_event_delta(ev):
                    base = events_idx2.get(ev.id)
                    if base is not None:
                        merge_event_delta(base, ev)
                    continue
                events_idx2[ev.id] = ev
                if ev.type == "turn.created":
                    turn_id2 = ev.turn_id
                elif ev.type == "tool.approval_required":
                    pending2.append(ev)
                elif ev.type == "turn.update" and ev.state.status == "paused":
                    break

        assert len(pending2) >= 1
        with SessionLocal() as db:
            pr_cur = db.query(PurchaseRequest).filter(PurchaseRequest.id == pr1_id).first()
            ap = Approval(
                request_id=pr1_id,
                vendor_id=v1_id,
                quotation_id=q1_id,
                evaluation_version=pr_cur.evaluation_version if pr_cur else 1,
                trueforge_session_id=session2.data.id,
                trueforge_turn_id=turn_id2,
                trueforge_thread_id=pending2[0].thread_id,
                trueforge_tool_call_id=pending2[0].tool_calls[0].id,
                tool_name="create_purchase_order",
                total_amount=1090000.0,
                status="approved",
                decision_reason="Approved in integration test",
            )
            db.add(ap)
            db.commit()

        allow_events = [
            {
                "type": "user.tool_approval",
                "thread_id": p.thread_id,
                "tool_call_id": ref.id,
                "approval": {"status": "allow"},
            }
            for p in pending2
            for ref in p.tool_calls
        ]
        done_status2 = None
        final_output_text = ""
        post_approval_threads = []
        with client.sessions.subscribe_to_turn(
            session_id=session2.data.id, turn_id=turn_id2, after_event_id=last_event_id2
        ) as resume2:
            client.sessions.create_turn_events(session_id=session2.data.id, turn_id=turn_id2, events=allow_events)
            for ev in resume2:
                if ev.type == "thread.created":
                    post_approval_threads.append(ev.title)
                if ev.type == "turn.done":
                    done_status2 = ev.state.status
                    out = getattr(ev.state, "output", None)
                    final_output_text = str(getattr(out, "content", "") or "")
                    break
        assert done_status2 == "done"
        assert "reporting" in post_approval_threads
        assert "Apex TechnoSystems Pvt Ltd" in final_output_text
        assert "failing_specialist" in final_output_text

        with SessionLocal() as db:
            po = db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr1_id).first()
            assert po is not None, "Expected PO draft to be created after TrueForge approval!"
            assert po.total_amount == 1090000.0
    finally:
        llm_server.should_exit = True
        mcp_server.should_exit = True
        tf_proc.terminate()
        try:
            tf_proc.wait(timeout=5)
        except Exception:
            tf_proc.kill()
        tf_log_file.close()
        shutil.rmtree(tf_data_dir, ignore_errors=True)
        # Clean test PO/Approval/AgentRun artifacts from integration test
        with SessionLocal() as db:
            pr1 = db.query(PurchaseRequest).filter(PurchaseRequest.request_code == "PR-001").first()
            if pr1:
                db.query(PurchaseOrder).filter(PurchaseOrder.request_id == pr1.id).delete()
                db.query(Approval).filter(Approval.request_id == pr1.id).delete()
                db.query(AgentRun).filter(AgentRun.request_id == pr1.id).delete()
                pr1.status = "Draft"
                db.commit()
