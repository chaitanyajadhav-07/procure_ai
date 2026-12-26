"""TrueForge v0.188.0 programmatic setup: Model provider, procureai-mcp connector, and Procurement Orchestrator agent."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from trueforge_sdk import (
    AgentSpec,
    AnthropicModelProvider,
    CompactionConfig,
    ConfiguredModel,
    ContextManagementConfig,
    CustomModelProvider,
    DynamicSubAgentsConfig,
    FixedModel,
    GoogleGeminiModelProvider,
    LargeToolResponseConfig,
    McpServer,
    McpServerHeaderAuth,
    MemoryConfig,
    ModelProperties,
    ModelProviderAuth,
    OpenAiModelProvider,
    RemoteMcpServerManifest,
    RuntimeConfig,
    SandboxConfig,
    TrueForge,
)

from agents.orchestrator.instructions import build_orchestrator_instructions

ORCHESTRATOR_AGENT_NAME = "procureai-orchestrator"
ORCHESTRATOR_DESCRIPTION = (
    "ProcureAI autonomous procurement orchestrator coordinating sub-agents, "
    "MCP tools, risk assessment, and approval-gated purchase orders."
)
APPROVAL_GATED_TOOLS = [
    "create_purchase_order",
    "update_procurement_status",
    "send_purchase_order",
]


def get_trueforge_client(base_url: str | None = None, token: str | None = None) -> TrueForge:
    """Create a configured TrueForge SDK client."""
    url = (base_url or os.getenv("TRUEFORGE_BASE_URL") or "http://localhost:8790").rstrip("/")
    tok = token if token is not None else (os.getenv("TRUEFORGE_API_KEY") or None)
    return TrueForge(base_url=url, token=tok, timeout=600.0)


def _sanitize_resource_name(name: str, fallback: str = "procureai-model") -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in "-_") else "-" for ch in (name or "").strip().lower())
    cleaned = "-".join(part for part in cleaned.split("-") if part)
    return cleaned or fallback


def configure_model_provider(
    client: TrueForge,
    *,
    provider: str,
    model_id: str,
    model_name: str,
    api_key: str = "",
    custom_base_url: str = "",
) -> str:
    """Register or update the LLM model provider in TrueForge and return the model FQN (`provider/model`)."""
    props = ModelProperties(context_length=128000, max_output_tokens=8192)
    safe_name = _sanitize_resource_name(model_name, "procureai-router" if provider == "router" else "procureai-model")
    model_cfg = ConfiguredModel(model_id=model_id, name=safe_name, properties=props)

    if provider == "google-gemini":
        manifest = GoogleGeminiModelProvider(auth=ModelProviderAuth(api_key=api_key), models=[model_cfg])
        provider_name = "google-gemini"
    elif provider == "openai":
        manifest = OpenAiModelProvider(auth=ModelProviderAuth(api_key=api_key), models=[model_cfg])
        provider_name = "openai"
    elif provider == "anthropic":
        manifest = AnthropicModelProvider(auth=ModelProviderAuth(api_key=api_key), models=[model_cfg])
        provider_name = "anthropic"
    elif provider in {"custom", "router"}:
        auth = ModelProviderAuth(api_key=api_key) if api_key else None
        manifest = CustomModelProvider(
            name="custom",
            base_url=custom_base_url,
            auth=auth,
            models=[model_cfg],
        )
        provider_name = "custom"
    else:
        raise ValueError(f"Unsupported TrueForge model provider: {provider}")

    client.settings.model_providers.create_or_update(manifest=manifest)
    return f"{provider_name}/{safe_name}"


def register_procureai_mcp(
    client: TrueForge,
    mcp_url: str,
    server_name: str = "procureai-mcp",
    mcp_auth_token: str | None = None,
) -> Any:
    """Register or update the custom procureai-mcp Streamable HTTP server in TrueForge."""
    token = mcp_auth_token if mcp_auth_token is not None else os.getenv("MCP_AUTH_TOKEN", "")
    kwargs: dict[str, Any] = {
        "name": server_name,
        "url": mcp_url,
        "description": "ProcureAI custom MCP server for vendor discovery, quotation parsing, deterministic scoring, risk analysis, reporting, and approval-gated purchase orders.",
    }
    if token:
        kwargs["auth"] = McpServerHeaderAuth(headers={"Authorization": f"Bearer {token}"})
    manifest = RemoteMcpServerManifest(**kwargs)
    return client.settings.mcp_servers.create_or_update(manifest=manifest)


def ensure_orchestrator_agent(
    client: TrueForge,
    *,
    model_fqn: str,
    mcp_server_name: str = "procureai-mcp",
    enable_sandbox: bool = False,
    enable_memory: bool = False,
) -> Any:
    """Create or update the named ProcureAI Procurement Orchestrator agent in TrueForge.

    Note: `LargeToolResponseConfig(enabled=True)` is independent of sandbox availability
    (verified in TrueForge `LargeToolResponse.ts`).
    """
    spec = AgentSpec(
        model=FixedModel(name=model_fqn),
        instructions=build_orchestrator_instructions(),
        mcp_servers=[
            McpServer(
                name=mcp_server_name,
                enable_tools=["@all"],
                preload=True,
                require_approval_for_tools=APPROVAL_GATED_TOOLS,
            )
        ],
        config=RuntimeConfig(
            dynamic_sub_agents=DynamicSubAgentsConfig(enabled=True),
            context_management=ContextManagementConfig(
                compaction=CompactionConfig(enabled=True),
                large_tool_response=LargeToolResponseConfig(enabled=True),
            ),
            sandbox=SandboxConfig(enabled=True, environment_name="trueforge-sandbox-env")
            if enable_sandbox
            else SandboxConfig(enabled=False),
            memory=MemoryConfig(enabled=enable_memory),
        ),
    )

    existing_id = None
    for agent in client.agents.list(agent_name=ORCHESTRATOR_AGENT_NAME):
        if agent.name == ORCHESTRATOR_AGENT_NAME:
            existing_id = agent.id
            break

    if existing_id:
        return client.agents.update(
            agent_id=existing_id,
            description=ORCHESTRATOR_DESCRIPTION,
            manifest=spec,
        )
    return client.agents.create(
        name=ORCHESTRATOR_AGENT_NAME,
        description=ORCHESTRATOR_DESCRIPTION,
        manifest=spec,
    )
