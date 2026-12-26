"""Multi-provider OpenAI-compatible LLM failover & key-rotation router."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.config import Settings, get_settings

logger = logging.getLogger("procureai.llm_router")

PROVIDER_DEFAULTS: dict[str, tuple[str, str]] = {
    "google-gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    "groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "openrouter": ("https://openrouter.ai/api/v1", "openrouter/free"),
    "freeai": ("https://www.freeai.com/api/v1", "cheaperinference/toolcall"),
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "custom": ("", ""),
}


def mask_api_key(key: str) -> str:
    """Return a redacted representation of an API key."""
    cleaned = (key or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:4]}...{cleaned[-4:]}"


@dataclass
class RouterTarget:
    """Single upstream OpenAI-compatible provider/key target."""

    id: str
    provider: str
    base_url: str
    api_key: str
    model: str
    cooldown_until: float = 0.0
    success_count: int = 0
    failure_count: int = 0
    last_status: int | None = None
    last_error: str = ""
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def is_healthy(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        return ts >= self.cooldown_until

    def cooldown_remaining(self, now: float | None = None) -> int:
        ts = time.monotonic() if now is None else now
        return max(0, int(round(self.cooldown_until - ts)))

    def mark_success(self) -> None:
        with self._lock:
            self.success_count += 1
            self.cooldown_until = 0.0
            self.last_status = 200
            self.last_error = ""

    def mark_failure(self, status_code: int | None, error: str, retry_after_header: str | None = None) -> None:
        cooldown = 30
        if status_code == 429:
            cooldown = 60
            if retry_after_header and retry_after_header.strip().isdigit():
                cooldown = max(5, min(300, int(retry_after_header.strip())))
        elif status_code in {401, 402, 403}:
            cooldown = 300
        with self._lock:
            self.failure_count += 1
            self.last_status = status_code
            self.last_error = (error or "")[:240]
            self.cooldown_until = time.monotonic() + cooldown

    def to_public_dict(self) -> dict[str, Any]:
        now = time.monotonic()
        return {
            "id": self.id,
            "provider": self.provider,
            "base_url": self.base_url,
            "model": self.model,
            "masked_key": mask_api_key(self.api_key),
            "healthy": self.is_healthy(now),
            "cooldown_remaining_seconds": self.cooldown_remaining(now),
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "last_status": self.last_status,
            "last_error": self.last_error,
        }


def _split_keys(raw: str) -> list[str]:
    return [k.strip() for k in (raw or "").split(",") if k.strip()]


def _default_model_for(provider: str, settings: Settings) -> str:
    if provider == "google-gemini":
        return settings.gemini_openai_model_id
    if provider == "groq":
        return settings.groq_model_id
    if provider == "openrouter":
        return settings.openrouter_model_id
    if provider == "freeai":
        return settings.freeai_model_id
    if provider == "openai":
        return settings.openai_model_id
    return settings.trueforge_model_id


def build_targets_from_settings(settings: Settings | None = None) -> list[RouterTarget]:
    """Build the ordered failover chain from environment settings."""
    cfg = settings or get_settings()
    targets: list[RouterTarget] = []
    seen: set[tuple[str, str, str]] = set()

    def add_target(provider: str, api_key: str, base_url: str = "", model: str = "", label: str = "") -> None:
        prov = (provider or "custom").strip().lower()
        default_url, _ = PROVIDER_DEFAULTS.get(prov, ("", ""))
        resolved_url = (base_url or default_url).strip().rstrip("/")
        resolved_model = (model or _default_model_for(prov, cfg)).strip()
        resolved_key = (api_key or "").strip()
        if not resolved_url or not resolved_model:
            return
        if prov != "custom" and not resolved_key:
            return
        dedupe_key = (resolved_url, resolved_model, resolved_key)
        if dedupe_key in seen:
            return
        seen.add(dedupe_key)
        idx = len(targets) + 1
        target_id = (label or f"{prov}-{idx}").strip()
        targets.append(
            RouterTarget(
                id=target_id,
                provider=prov,
                base_url=resolved_url,
                api_key=resolved_key,
                model=resolved_model,
            )
        )

    # 1. Explicit JSON target list if provided
    if cfg.llm_router_targets_json.strip():
        try:
            raw_list = json.loads(cfg.llm_router_targets_json)
            if isinstance(raw_list, list):
                for item in raw_list:
                    if isinstance(item, dict):
                        add_target(
                            provider=str(item.get("provider", "custom")),
                            api_key=str(item.get("api_key", "")),
                            base_url=str(item.get("base_url", "")),
                            model=str(item.get("model", "")),
                            label=str(item.get("label", "")),
                        )
        except json.JSONDecodeError as exc:
            logger.warning("Ignoring invalid LLM_ROUTER_TARGETS JSON: %s", exc)

    # 2. Convenience comma-separated key pools
    gemini_keys = _split_keys(cfg.gemini_api_keys)
    if cfg.trueforge_model_provider == "google-gemini" and cfg.trueforge_model_api_key.strip():
        gemini_keys = [cfg.trueforge_model_api_key.strip(), *gemini_keys]
    for key in gemini_keys:
        add_target("google-gemini", key)

    for key in _split_keys(cfg.groq_api_keys):
        add_target("groq", key)

    for key in _split_keys(cfg.openrouter_api_keys):
        add_target("openrouter", key)

    for key in _split_keys(cfg.freeai_api_keys):
        add_target("freeai", key)

    openai_keys = _split_keys(cfg.openai_api_keys)
    if cfg.trueforge_model_provider == "openai" and cfg.trueforge_model_api_key.strip():
        openai_keys = [cfg.trueforge_model_api_key.strip(), *openai_keys]
    for key in openai_keys:
        add_target("openai", key)

    if cfg.trueforge_model_provider == "custom" and cfg.trueforge_custom_base_url.strip():
        add_target(
            "custom",
            cfg.trueforge_model_api_key,
            base_url=cfg.trueforge_custom_base_url,
            model=cfg.trueforge_model_id,
        )

    return targets


class LlmFailoverRouter:
    """Thread-safe failover router across configured OpenAI-compatible targets."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._initialized = False
        self._targets: list[RouterTarget] = []

    def _ensure_initialized(self) -> None:
        if not self._initialized:
            with self._lock:
                if not self._initialized:
                    self._targets = build_targets_from_settings()
                    self._initialized = True

    def reload_from_settings(self, settings: Settings | None = None) -> list[RouterTarget]:
        with self._lock:
            self._targets = build_targets_from_settings(settings)
            self._initialized = True
            return list(self._targets)

    def configure_targets(self, raw_targets: list[dict[str, Any]], settings: Settings | None = None) -> list[RouterTarget]:
        """Replace runtime failover targets from Settings UI / API while preserving unmatched existing keys if omitted."""
        cfg = settings or get_settings()
        self._ensure_initialized()
        with self._lock:
            existing_by_id = {t.id: t for t in self._targets}
            next_targets: list[RouterTarget] = []
            for idx, item in enumerate(raw_targets, start=1):
                prov = str(item.get("provider", "custom")).strip().lower()
                default_url, _ = PROVIDER_DEFAULTS.get(prov, ("", ""))
                base_url = str(item.get("base_url") or default_url).strip().rstrip("/")
                model = str(item.get("model") or _default_model_for(prov, cfg)).strip()
                label = str(item.get("label") or f"{prov}-{idx}").strip()
                api_key = str(item.get("api_key") or "").strip()
                if not api_key and label in existing_by_id:
                    api_key = existing_by_id[label].api_key
                if not base_url or not model:
                    continue
                if prov != "custom" and not api_key:
                    continue
                next_targets.append(
                    RouterTarget(
                        id=label,
                        provider=prov,
                        base_url=base_url,
                        api_key=api_key,
                        model=model,
                    )
                )
            self._targets = next_targets
            self._initialized = True
            return list(self._targets)

    def list_targets(self) -> list[RouterTarget]:
        self._ensure_initialized()
        with self._lock:
            return list(self._targets)

    def has_multi_target_env(self, settings: Settings | None = None) -> bool:
        """Return True when env explicitly configures router targets or >1 fallback keys."""
        cfg = settings or get_settings()
        if cfg.llm_router_targets_json.strip():
            return True
        if any(
            _split_keys(v)
            for v in (cfg.gemini_api_keys, cfg.groq_api_keys, cfg.openrouter_api_keys, cfg.freeai_api_keys, cfg.openai_api_keys)
        ):
            return len(self.list_targets()) >= 1
        return False

    def ordered_candidates(self) -> list[RouterTarget]:
        targets = self.list_targets()
        now = time.monotonic()
        healthy = [t for t in targets if t.is_healthy(now)]
        cooling = sorted((t for t in targets if not t.is_healthy(now)), key=lambda t: t.cooldown_until)
        return healthy + cooling

    def get_status(self) -> dict[str, Any]:
        cfg = get_settings()
        targets = self.list_targets()
        now = time.monotonic()
        return {
            "enabled": len(targets) > 0,
            "base_url": cfg.llm_router_base_url,
            "target_count": len(targets),
            "healthy_count": sum(1 for t in targets if t.is_healthy(now)),
            "targets": [t.to_public_dict() for t in targets],
        }


_router = LlmFailoverRouter()


def get_llm_router() -> LlmFailoverRouter:
    """Return the singleton LLM failover router."""
    return _router


def _build_upstream_headers(target: RouterTarget) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if target.api_key:
        headers["Authorization"] = f"Bearer {target.api_key}"
    if "openrouter.ai" in target.base_url:
        headers["HTTP-Referer"] = "https://procureai.local"
        headers["X-Title"] = "ProcureAI"
    return headers


async def forward_chat_completion(body: dict[str, Any]) -> JSONResponse | StreamingResponse:
    """Forward an OpenAI-compatible chat completion request with automatic failover."""
    router = get_llm_router()
    candidates = router.ordered_candidates()
    if not candidates:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "message": "No LLM router targets configured. Add API keys in Settings or environment variables.",
                    "type": "router_unconfigured",
                }
            },
        )

    is_stream = bool(body.get("stream", False))
    last_err = "Unknown upstream failure"

    for target in candidates:
        url = f"{target.base_url.rstrip('/')}/chat/completions"
        payload = {**body, "model": target.model}
        headers = _build_upstream_headers(target)
        host = (urlparse(url).hostname or "").lower()
        use_env_proxy = host not in {"127.0.0.1", "localhost", "::1"}

        if not is_stream:
            try:
                async with httpx.AsyncClient(timeout=90.0, trust_env=use_env_proxy) as client:
                    resp = await client.post(url, json=payload, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, dict) and "error" not in data and "choices" in data:
                        target.mark_success()
                        return JSONResponse(content=data, status_code=200)
                    err_msg = str(data.get("error", "Invalid completion payload"))[:240]
                    target.mark_failure(resp.status_code, err_msg)
                    last_err = f"{target.id}: {err_msg}"
                    continue

                err_text = resp.text[:240]
                target.mark_failure(resp.status_code, err_text, resp.headers.get("Retry-After"))
                last_err = f"{target.id} HTTP {resp.status_code}: {err_text}"
                logger.warning("LLM target %s failed (%s); failing over", target.id, resp.status_code)
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {exc}"[:240]
                target.mark_failure(None, err_msg)
                last_err = f"{target.id}: {err_msg}"
                logger.warning("LLM target %s error (%s); failing over", target.id, type(exc).__name__)
            continue

        # Streaming SSE path: probe HTTP status + first non-empty chunk before committing stream
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=15.0, read=120.0, write=30.0, pool=15.0),
            trust_env=use_env_proxy,
        )
        stream_ctx = client.stream("POST", url, json=payload, headers=headers)
        try:
            resp = await stream_ctx.__aenter__()
        except Exception as exc:
            await client.aclose()
            err_msg = f"{type(exc).__name__}: {exc}"[:240]
            target.mark_failure(None, err_msg)
            last_err = f"{target.id}: {err_msg}"
            logger.warning("LLM stream target %s connect error (%s); failing over", target.id, type(exc).__name__)
            continue

        if resp.status_code != 200:
            try:
                raw_err = (await resp.aread()).decode("utf-8", errors="ignore")[:240]
            except Exception:
                raw_err = f"HTTP {resp.status_code}"
            retry_after = resp.headers.get("Retry-After")
            await stream_ctx.__aexit__(None, None, None)
            await client.aclose()
            target.mark_failure(resp.status_code, raw_err, retry_after)
            last_err = f"{target.id} HTTP {resp.status_code}: {raw_err}"
            logger.warning("LLM stream target %s returned HTTP %s; failing over", target.id, resp.status_code)
            continue

        # Peek first non-empty chunk to catch 200-with-JSON-error responses
        byte_iter = resp.aiter_bytes()
        first_chunk: bytes | None = None
        try:
            async for chunk in byte_iter:
                if chunk and chunk.strip():
                    first_chunk = chunk
                    break
        except Exception as exc:
            await stream_ctx.__aexit__(None, None, None)
            await client.aclose()
            err_msg = f"{type(exc).__name__}: {exc}"[:240]
            target.mark_failure(None, err_msg)
            last_err = f"{target.id}: {err_msg}"
            continue

        if not first_chunk:
            await stream_ctx.__aexit__(None, None, None)
            await client.aclose()
            target.mark_failure(502, "Empty upstream stream")
            last_err = f"{target.id}: Empty upstream stream"
            continue

        preview = first_chunk.decode("utf-8", errors="ignore").lstrip()
        if '"error"' in preview[:300] and '"choices"' not in preview[:300]:
            await stream_ctx.__aexit__(None, None, None)
            await client.aclose()
            target.mark_failure(502, preview[:240])
            last_err = f"{target.id}: {preview[:200]}"
            continue

        target.mark_success()

        async def _stream_response():
            try:
                yield first_chunk
                async for chunk in byte_iter:
                    if chunk:
                        yield chunk
            finally:
                try:
                    await stream_ctx.__aexit__(None, None, None)
                finally:
                    await client.aclose()

        return StreamingResponse(_stream_response(), media_type="text/event-stream")

    return JSONResponse(
        status_code=502,
        content={
            "error": {
                "message": f"All {len(candidates)} LLM router targets failed. Last error: {last_err}",
                "type": "router_exhausted",
            }
        },
    )
