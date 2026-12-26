"""OpenAI-compatible LLM failover router endpoints and admin status controls."""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.config import get_settings
from app.core.security import require_roles
from app.models.procurement import User
from app.services.llm_router import forward_chat_completion, get_llm_router

router = APIRouter(tags=["LLM Failover Router"])


def _verify_router_auth(request: Request) -> None:
    """Require the internal router bearer token so public deployments cannot act as an open proxy."""
    settings = get_settings()
    expected = settings.llm_router_token
    auth_header = request.headers.get("authorization", "")
    api_key_header = request.headers.get("x-api-key", "")
    provided = ""
    if auth_header.lower().startswith("bearer "):
        provided = auth_header[7:].strip()
    elif api_key_header:
        provided = api_key_header.strip()

    if not expected or not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid LLM router token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.get("/api/llm/v1/models", include_in_schema=False)
def list_router_models(request: Request):
    _verify_router_auth(request)
    return {
        "object": "list",
        "data": [{"id": "procureai-router", "object": "model", "owned_by": "procureai"}],
    }


@router.post("/api/llm/v1/chat/completions", include_in_schema=False)
async def chat_completions_proxy(request: Request):
    _verify_router_auth(request)
    try:
        body: dict[str, Any] = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON request body") from exc
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Request must include 'messages' array")
    return await forward_chat_completion(body)


@router.get("/api/settings/llm-router")
def get_llm_router_status(_admin: User = Depends(require_roles("Admin"))):
    """Return redacted health and cooldown status for all configured LLM failover targets."""
    return get_llm_router().get_status()
