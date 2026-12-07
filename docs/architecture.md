# ProcureAI System Architecture

```mermaid
flowchart TB
    User["Procurement Officer / Admin / Viewer"]
    UI["React + Vite + TypeScript + Tailwind UI<br/>(Dashboard, Monitor, Comparison, Approval Center, Reports)"]
    API["FastAPI Backend<br/>(Auth/RBAC, REST APIs, SSE Event Stream, PDF Reports)"]
    TF["TrueForge Agent Harness v0.188.0<br/>(Sessions, Turns, Dynamic Sub-Agents, Context Compaction, Tool Approval)"]
    MCP["Custom procureai-mcp Server<br/>(Streamable HTTP — 14 Read/Write/Approval-Gated Tools)"]
    SB["Isolated Calculation Sandbox<br/>(backend/app/services/sandbox_executor.py)"]
    DB[("SQLite Database<br/>12 Persistent Tables")]
    FS["Document & Report Storage<br/>(data/quotations, reports/*.pdf)"]

    User --> UI
    UI -->|REST + JWT + SSE| API
    API -->|trueforge-sdk 0.188.0| TF
    TF -->|Streamable HTTP MCP| MCP
    MCP --> SB
    MCP --> DB
    MCP --> FS
    API --> DB
    API --> FS
```

## Separation of Concerns
- The React frontend communicates **only** with the FastAPI backend over REST/SSE.
- The FastAPI backend manages RBAC, document storage, deterministic fallback services, and `trueforge-sdk` lifecycle.
- TrueForge runs as an independent agent harness runtime (`npx @truefoundry/trueforge@0.188.0`) invoking `procureai-mcp` over Streamable HTTP.
- All financial arithmetic is offloaded from the LLM to `sandbox_executor.py`.
