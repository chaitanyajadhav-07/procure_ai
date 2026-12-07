# TrueForge `v0.188.0` Integration & Capability Mapping

ProcureAI integrates directly with **TrueForge (`@truefoundry/trueforge@0.188.0` and `trueforge-sdk==0.188.0`)** via verified interfaces inspected from the TrueForge source code and Python SDK.

> For a strict breakdown of **Native TrueForge**, **ProcureAI Application-Level**, **External Provider**, and **Unverified** capabilities, see [TRUEFORGE_CAPABILITY_MATRIX.md](file:///d:/Project/ProcureAi/docs/TRUEFORGE_CAPABILITY_MATRIX.md).

## Verified SDK & Runtime Interfaces

| Feature Area | Exact TrueForge `v0.188.0` API / Events Used | ProcureAI Location |
|---|---|---|
| **Orchestrator Registration** | `TrueForge`, `client.agents.create` / `update`, `AgentSpec`, `FixedModel`, `RuntimeConfig` | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py) |
| **Dynamic Sub-Agents** | `DynamicSubAgentsConfig(enabled=True)`, builtin `create_sub_agent`, SSE `thread.created` / `thread.done` (`ThreadStateDone` / `ThreadStateError`) | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py), [backend/app/services/trueforge_service.py](file:///d:/Project/ProcureAi/backend/app/services/trueforge_service.py) |
| **Tool Approval Checkpointing** | `McpServer(..., require_approval_for_tools=...)`, SSE `tool.approval_required` + `turn.update` (`paused`), resumed via `client.sessions.subscribe_to_turn` + `client.sessions.create_turn_events` (`user.tool_approval`) | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py), [backend/app/services/trueforge_service.py](file:///d:/Project/ProcureAi/backend/app/services/trueforge_service.py) |
| **MCP Connector & Auth** | `RemoteMcpServerManifest(type="remote", name="procureai-mcp", url=...)` + optional `McpServerHeaderAuth(headers={"Authorization": ...}, type="header")` | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py), [mcp-server/server.py](file:///d:/Project/ProcureAi/mcp-server/server.py) |
| **Context Engineering** | `ContextManagementConfig(compaction=CompactionConfig(enabled=True), large_tool_response=LargeToolResponseConfig(enabled=True))` | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py) |
| **Instructions & Skills** | Local `agents/skills/*/SKILL.md` loaded via `load_skill_markdown()` into `AgentSpec.instructions` (application-level prompt injection; no native `SkillItemConfig` / remote `GitSkill` used) | [agents/subagents/definitions.py](file:///d:/Project/ProcureAi/agents/subagents/definitions.py), [agents/orchestrator/instructions.py](file:///d:/Project/ProcureAi/agents/orchestrator/instructions.py) |
| **Memory** | `MemoryConfig(enabled=True)` only when `ZEP_API_KEY` is present; SQLite relevance-scored `retrieve_relevant_procurement_memory()` (`get_procurement_memory`) always active | [backend/app/services/memory_service.py](file:///d:/Project/ProcureAi/backend/app/services/memory_service.py) |
| **Sandboxed Math** | `SandboxConfig(enabled=True)` only when `DAYTONA_API_KEY` is present; isolated `python -I -S` subprocess (`env={}`) deterministic calculation runner always active | [backend/app/services/sandbox_executor.py](file:///d:/Project/ProcureAi/backend/app/services/sandbox_executor.py) |

## Documented Platform Notes in `v0.188.0`
1. **Localhost MCP SSRF Guard**: TrueForge enables `NETWORK_POLICY_ENABLED=true` by default and blocks private/loopback URLs unless listed in `OUTBOUND_URL_ALLOWED_HOSTS` (JSON array string). Start TrueForge with `OUTBOUND_URL_ALLOWED_HOSTS='["127.0.0.1","localhost"]'`.
2. **Optional `auth` Omission**: `RemoteMcpServerManifest` must omit `auth` (rather than passing `"auth": null`) when `MCP_AUTH_TOKEN` is empty; TrueForge `v0.188.0` validates `manifest.auth` as an object when present.
3. **TrueForge Local Sandbox (`LocalSandboxProvider`)**: In TrueForge `v0.188.0`, `LocalSandboxPlatform` supports `'darwin' | 'linux'` only. On Windows, native `SandboxConfig` requires `DAYTONA_API_KEY` or running TrueForge on Linux/WSL2.
4. **TrueForge Memory Provider**: `MemoryConfig(enabled=True)` requires a `zep` provider (`ZEP_API_KEY`); otherwise TrueForge returns HTTP 422.
