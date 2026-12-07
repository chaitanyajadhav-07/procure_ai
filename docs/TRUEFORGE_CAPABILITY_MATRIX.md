# TrueForge Capability Matrix — ProcureAI

This document maps every TrueForge `v0.188.0` (`trueforge-sdk==0.188.0`, `@truefoundry/trueforge@0.188.0`) interface and ProcureAI integration against four strict categories so evaluators can verify exact API boundaries from source code.

---

## 1. Native TrueForge Functionality (Verified in SDK & Runtime)

| Capability | Exact Verified SDK / Runtime Interface | ProcureAI Implementation | Verification Status |
|---|---|---|---|
| **Client & Agent Lifecycle** | `TrueForge`, `client.agents.list/create/update`, `AgentSpec`, `FixedModel`, `RuntimeConfig` | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py) | Verified against live TrueForge `v0.188.0` |
| **Session & Streaming Turn Loop** | `client.sessions.create`, `create_turn_stream`, `subscribe_to_turn`, `create_turn_events` | [backend/app/services/trueforge_service.py](file:///d:/Project/ProcureAi/backend/app/services/trueforge_service.py) | Verified end-to-end in `test_trueforge_integration.py` |
| **Dynamic Sub-Agent Delegation** | `DynamicSubAgentsConfig(enabled=True)`, builtin `create_sub_agent(name, input)` tool, `thread.created` / `thread.done` (`ThreadCreatedEvent`, `ThreadDoneEvent`, `ThreadStateDone`, `ThreadStateError`) | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py), [backend/app/services/trueforge_service.py](file:///d:/Project/ProcureAi/backend/app/services/trueforge_service.py) | Verified with 6 real delegated sub-agent threads + failed child thread handling |
| **Tool Approval Checkpointing** | `McpServer(..., require_approval_for_tools=APPROVAL_GATED_TOOLS)`, SSE `tool.approval_required` + `turn.update` (`paused`), resumed via `create_turn_events(..., events=[{"type": "user.tool_approval", ...}])` | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py), [backend/app/services/trueforge_service.py](file:///d:/Project/ProcureAi/backend/app/services/trueforge_service.py) | Verified for both `allow` (PO creation) and `deny` (halted safely) |
| **Streamable HTTP MCP Connector & Header Auth** | `RemoteMcpServerManifest(type="remote", ...)`, `McpServerHeaderAuth(headers={"Authorization": ...}, type="header")` when `MCP_AUTH_TOKEN` is set | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py), [mcp-server/server.py](file:///d:/Project/ProcureAi/mcp-server/server.py) | Verified (`test_trueforge_integration.py` + `test_mcp_server_auth_enforcement`) |
| **Context Management & Large Tool Responses** | `ContextManagementConfig(compaction=CompactionConfig(enabled=True), large_tool_response=LargeToolResponseConfig(enabled=True))` | [agents/configuration/trueforge_setup.py](file:///d:/Project/ProcureAi/agents/configuration/trueforge_setup.py) | Verified (`LargeToolResponseConfig` enabled independently of OS sandbox) |

---

## 2. ProcureAI Application-Level Functionality (Built Outside TrueForge Core)

| Capability | Implementation Mechanism | Exact Boundary vs TrueForge |
|---|---|---|
| **Skill Pack Injection** | Local Markdown files in `agents/skills/*/SKILL.md` loaded via `load_skill_markdown()` into `AgentSpec.instructions` | Does **not** use TrueForge native remote `GitSkill` or any `SkillItemConfig` API; static instruction injection |
| **Specialist Output Contracts** | `SpecialistResult` & `SpecialistAgentContract` Pydantic models + `_try_parse_specialist_contract()` | Prompt-guided JSON structure validated in ProcureAI backend on `thread.done` |
| **13-Point PO Guard & Atomic Approval Locking** | Conditional SQL `UPDATE approvals ... WHERE status='pending'`, `evaluation_id`/`evaluation_version`/`expires_at` binding, `tool_create_purchase_order` checks, `UniqueConstraint`s, and `retry-resume` | Independently enforced in SQLite, FastAPI, and `procureai-mcp` regardless of agent prompts |
| **MCP Authentication & State Policy** | `McpAuthMiddleware` (Bearer / `X-MCP-API-Key`), fail-closed non-localhost check, `ALLOWED_STATUS_TRANSITIONS` state machine, path-traversal guard | Enforced inside [mcp-server/server.py](file:///d:/Project/ProcureAi/mcp-server/server.py) and [mcp-server/tools/procurement_tools.py](file:///d:/Project/ProcureAi/mcp-server/tools/procurement_tools.py) |
| **Isolated Financial Math Runner** | `python -I -S` subprocess with cleared `env={}`, Pydantic input validation, and no silent 18% GST default | Replaces TrueForge OS `LocalSandboxProvider` on Windows (`darwin`/`linux` only in `v0.188.0`); process isolation, not container/VM |
| **Application-Level Procurement Memory** | SQLite `retrieve_relevant_procurement_memory()` (`category` 0.5 + `recency` 0.3 + `quantity` 0.2) exposed via `get_procurement_memory` MCP tool | Separate from TrueForge native `MemoryConfig` (which requires `ZEP_API_KEY`) |
| **Alembic Migrations & Safe Demo Reset** | Single canonical revision [0001_procureai_schema.py](file:///d:/Project/ProcureAi/backend/alembic/versions/0001_procureai_schema.py) + `POST /api/demo/reset` | Preserves non-demo user requests and user accounts cleanly |

---

## 3. External Provider Functionality (Requires External Credentials / Services)

| Capability | TrueForge Config / Class | External Dependency |
|---|---|---|
| **Cloud LLM Providers** | `GoogleGeminiModelProvider`, `OpenAiModelProvider`, `AnthropicModelProvider`, `CustomModelProvider` | User-supplied API key (`TRUEFORGE_MODEL_API_KEY`) or compatible endpoint (`TRUEFORGE_CUSTOM_BASE_URL`) |
| **TrueForge Cloud OS Sandbox** | `SandboxConfig(enabled=True, environment_name=...)` | Requires `DAYTONA_API_KEY` (or `LocalSandboxProvider` on Linux/macOS host) |
| **TrueForge Cloud Memory (`MemoryConfig`)** | `MemoryConfig(enabled=True)` | Requires external `ZEP_API_KEY` (`zep` provider in TrueForge `v0.188.0`) |

---

## 4. Unverified Functionality (Not Exercised in This Environment)

| Capability | Reason Unverified | Mitigation / Disclosure |
|---|---|---|
| **Live Cloud Gemini / OpenAI / Anthropic LLM Calls** | No external cloud model API key is bundled in repo or environment | End-to-end TrueForge runtime + MCP + sub-agent + pause/resume verified with test OpenAI-compatible server via `CustomModelProvider` |
| **TrueForge Daytona Sandbox (`SandboxConfig(enabled=True)`)** | No `DAYTONA_API_KEY` and host OS is Windows (`win32`) | Tested `SandboxConfig(enabled=False)` cleanly; deterministic math validated in `sandbox_executor.py` |
| **TrueForge Zep Memory (`MemoryConfig(enabled=True)`)** | No `ZEP_API_KEY` configured | `MemoryConfig(enabled=False)` cleanly; SQLite `memory_service.py` verified in tests |
