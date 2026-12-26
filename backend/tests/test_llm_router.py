"""Tests for the multi-provider OpenAI-compatible LLM failover & key-rotation router."""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
MCP_DIR = PROJECT_ROOT / "mcp-server"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from agents.configuration.trueforge_setup import _sanitize_resource_name
from app.core.config import Settings, get_settings
from app.database.session import init_db
from app.main import app
from app.services.llm_router import build_targets_from_settings, get_llm_router
from data.seed.seed_data import seed_all


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_upstream_app() -> tuple[str, dict[str, int], uvicorn.Server]:
    hits = {"t1": 0, "t2": 0, "t3": 0}
    upstream = FastAPI()

    @upstream.post("/t1/v1/chat/completions")
    async def t1(_req: Request):
        hits["t1"] += 1
        return JSONResponse(status_code=429, content={"error": "rate_limit"}, headers={"Retry-After": "45"})

    @upstream.post("/t2/v1/chat/completions")
    async def t2(req: Request):
        hits["t2"] += 1
        body = await req.json()
        if body.get("stream"):
            # Simulate an aggregator returning HTTP 200 with an error JSON body
            async def err_stream():
                yield f'data: {json.dumps({"error": {"message": "quota exhausted"}})}\n\n'

            return StreamingResponse(err_stream(), media_type="text/event-stream")
        return JSONResponse(status_code=402, content={"error": "quota_exhausted"})

    @upstream.post("/t3/v1/chat/completions")
    async def t3(req: Request):
        hits["t3"] += 1
        body = await req.json()
        assert body["model"] == "cheaperinference/toolcall"
        if body.get("stream"):
            async def ok_stream():
                chunk = {
                    "id": "chatcmpl-failover",
                    "object": "chat.completion.chunk",
                    "choices": [
                        {
                            "index": 0,
                            "delta": {
                                "role": "assistant",
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "tc_1",
                                        "type": "function",
                                        "function": {"name": "search_vendors", "arguments": '{"category":"Laptop"}'},
                                    }
                                ],
                            },
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(chunk)}\n\n"
                yield "data: [DONE]\n\n"

            return StreamingResponse(ok_stream(), media_type="text/event-stream")
        return {
            "id": "chatcmpl-failover",
            "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok-from-t3"}, "finish_reason": "stop"}],
        }

    port = _free_port()
    srv = uvicorn.Server(uvicorn.Config(upstream, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}", hits, srv


@pytest.fixture(scope="module")
def client():
    init_db()
    seed_all()
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_router_requires_bearer_token(client):
    r1 = client.post("/api/llm/v1/chat/completions", json={"messages": [{"role": "user", "content": "hi"}]})
    assert r1.status_code == 401
    r2 = client.get("/api/llm/v1/models", headers={"Authorization": "Bearer wrong-token"})
    assert r2.status_code == 401
    r3 = client.get("/api/llm/v1/models", headers={"Authorization": f"Bearer {get_settings().llm_router_token}"})
    assert r3.status_code == 200
    assert r3.json()["data"][0]["id"] == "procureai-router"


def test_router_nonstream_and_stream_failover_with_cooldown(client):
    base, hits, srv = _start_upstream_app()
    router = get_llm_router()
    try:
        router.configure_targets(
            [
                {"provider": "custom", "base_url": f"{base}/t1/v1", "api_key": "secret-key-alpha-1111", "model": "m1", "label": "t1"},
                {"provider": "custom", "base_url": f"{base}/t2/v1", "api_key": "secret-key-beta-2222", "model": "m2", "label": "t2"},
                {"provider": "custom", "base_url": f"{base}/t3/v1", "api_key": "fai_secret_gamma_3333", "model": "cheaperinference/toolcall", "label": "t3"},
            ]
        )
        headers = {"Authorization": f"Bearer {get_settings().llm_router_token}"}

        # 1. Non-streaming failover: t1 (429) -> t2 (402) -> t3 (200)
        r = client.post(
            "/api/llm/v1/chat/completions",
            headers=headers,
            json={"model": "procureai-router", "messages": [{"role": "user", "content": "hello"}], "stream": False},
        )
        assert r.status_code == 200, r.text
        assert r.json()["choices"][0]["message"]["content"] == "ok-from-t3"
        assert hits == {"t1": 1, "t2": 1, "t3": 1}

        # 2. Streaming failover: t1 & t2 are now on cooldown so t3 is chosen immediately
        with client.stream(
            "POST",
            "/api/llm/v1/chat/completions",
            headers=headers,
            json={"model": "procureai-router", "messages": [{"role": "user", "content": "find vendors"}], "stream": True},
        ) as sr:
            assert sr.status_code == 200
            body = "".join(sr.iter_text())
            assert "search_vendors" in body
            assert "data: [DONE]" in body
        assert hits["t1"] == 1 and hits["t2"] == 1 and hits["t3"] == 2

        # 3. Reset cooldowns and verify streaming path ALSO fails over cleanly across t1 (429) and t2 (200-error) -> t3
        for t in router.list_targets():
            t.cooldown_until = 0.0
        with client.stream(
            "POST",
            "/api/llm/v1/chat/completions",
            headers=headers,
            json={"model": "procureai-router", "messages": [{"role": "user", "content": "stream retry"}], "stream": True},
        ) as sr:
            assert sr.status_code == 200
            assert "search_vendors" in "".join(sr.iter_text())
        assert hits == {"t1": 2, "t2": 2, "t3": 3}

        # 4. Admin status endpoint exposes redacted keys only
        admin_tok = _login(client, "admin@procureai.demo", "Admin@123")
        officer_tok = _login(client, "officer@procureai.demo", "Officer@123")
        assert client.get("/api/settings/llm-router", headers={"Authorization": f"Bearer {officer_tok}"}).status_code == 403
        st = client.get("/api/settings/llm-router", headers={"Authorization": f"Bearer {admin_tok}"})
        assert st.status_code == 200
        dumped = st.text
        assert "secret-key-alpha-1111" not in dumped
        assert "fai_secret_gamma_3333" not in dumped
        assert "secr...1111" in dumped
        assert "fai_...3333" in dumped
    finally:
        srv.should_exit = True
        router.reload_from_settings()


def test_build_targets_from_env_pools(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "gem-key-1,gem-key-2")
    monkeypatch.setenv("GROQ_API_KEYS", "groq-key-1")
    monkeypatch.setenv("FREEAI_API_KEYS", "fai-key-1")
    monkeypatch.setenv("OPENROUTER_API_KEYS", "or-key-1")
    monkeypatch.setenv("TRUEFORGE_MODEL_API_KEY", "")
    s = Settings()
    targets = build_targets_from_settings(s)
    providers = [t.provider for t in targets]
    assert providers == ["google-gemini", "google-gemini", "groq", "openrouter", "freeai"]
    assert targets[-1].base_url == "https://www.freeai.com/api/v1"
    assert targets[-1].model == "cheaperinference/toolcall"
    assert _sanitize_resource_name("auto/coding-free") == "auto-coding-free"
