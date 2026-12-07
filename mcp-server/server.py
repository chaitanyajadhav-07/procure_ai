"""Custom ProcureAI MCP Server (`procureai-mcp`) using MCP 2.x Streamable HTTP with non-localhost auth."""

from __future__ import annotations

import hmac
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
MCP_DIR = Path(__file__).resolve().parent
for p in (str(BACKEND_DIR), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import get_settings
from tools.procurement_tools import (
    tool_calculate_vendor_score,
    tool_create_purchase_order,
    tool_extract_quotation,
    tool_generate_comparison,
    tool_generate_procurement_report,
    tool_get_procurement_memory,
    tool_get_purchase_request,
    tool_get_vendor_details,
    tool_get_vendor_history,
    tool_list_quotations,
    tool_notify_procurement_officer,
    tool_search_vendors,
    tool_send_purchase_order,
    tool_update_procurement_status,
)

mcp = MCPServer(
    name="procureai-mcp",
    title="ProcureAI MCP Server",
    description="Procurement intelligence tools for vendor discovery, quotation parsing, deterministic scoring, risk analysis, reporting, and approval-gated purchase orders.",
    version="1.1.0",
)

READ_ANNOTATIONS = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)
WRITE_APPROVAL_ANNOTATIONS = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False)
REPORT_ANNOTATIONS = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True)


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, default=str)


@mcp.tool(annotations=READ_ANNOTATIONS)
def search_vendors(category: str, max_delivery_days: int | None = None, verified_only: bool = False) -> str:
    """Search synthetic vendor database by product category, delivery SLA, and verification status."""
    return _json(tool_search_vendors(category, max_delivery_days, verified_only))


@mcp.tool(annotations=READ_ANNOTATIONS)
def get_vendor_details(vendor_id: int) -> str:
    """Retrieve complete vendor profile and catalog products for a vendor_id."""
    return _json(tool_get_vendor_details(vendor_id))


@mcp.tool(annotations=READ_ANNOTATIONS)
def get_vendor_history(vendor_id: int) -> str:
    """Retrieve historical procurement performance records for a vendor_id."""
    return _json(tool_get_vendor_history(vendor_id))


@mcp.tool(annotations=READ_ANNOTATIONS)
def list_quotations(request_id: int | None = None, category: str | None = None) -> str:
    """List concise structured quotation summaries for a purchase request or category."""
    return _json(tool_list_quotations(request_id, category))


@mcp.tool(annotations=REPORT_ANNOTATIONS)
def extract_quotation(file_path: str, request_id: int | None = None, vendor_id: int | None = None) -> str:
    """Extract structured commercial and spec fields from a PDF, Excel, or CSV quotation document."""
    return _json(tool_extract_quotation(file_path, request_id, vendor_id))


@mcp.tool(annotations=READ_ANNOTATIONS)
def calculate_vendor_score(request_id: int) -> str:
    """Run deterministic sandboxed weighted scoring, eligibility verification, and risk analysis for request_id."""
    return _json(tool_calculate_vendor_score(request_id))


@mcp.tool(annotations=READ_ANNOTATIONS)
def generate_comparison(request_id: int) -> str:
    """Generate a ranked vendor comparison table with risk levels and explanations for request_id."""
    return _json(tool_generate_comparison(request_id))


@mcp.tool(annotations=READ_ANNOTATIONS)
def get_purchase_request(request_id: int) -> str:
    """Fetch structured purchase request details including budget, quantity, specs, and deadlines."""
    return _json(tool_get_purchase_request(request_id))


@mcp.tool(annotations=READ_ANNOTATIONS)
def get_procurement_memory(
    category: str | None = None,
    vendor_id: int | None = None,
    request_id: int | None = None,
) -> str:
    """Retrieve relevance-scored procurement memory: past requests, POs, rejections, and historical pricing."""
    return _json(tool_get_procurement_memory(category, vendor_id, request_id))


@mcp.tool(annotations=WRITE_APPROVAL_ANNOTATIONS)
def create_purchase_order(
    request_id: int,
    vendor_id: int,
    quotation_id: int | None = None,
    payment_terms: str = "Net 30 Days on Delivery",
) -> str:
    """APPROVAL-GATED: Create a purchase order draft after 13-point validation and human approval."""
    return _json(tool_create_purchase_order(request_id, vendor_id, quotation_id, payment_terms))


@mcp.tool(annotations=WRITE_APPROVAL_ANNOTATIONS)
def update_procurement_status(request_id: int, new_status: str, reason: str = "") -> str:
    """APPROVAL-GATED: Update a purchase request status following the explicit state-transition policy."""
    return _json(tool_update_procurement_status(request_id, new_status, reason))


@mcp.tool(annotations=WRITE_APPROVAL_ANNOTATIONS)
def send_purchase_order(po_number: str) -> str:
    """APPROVAL-GATED: Dispatch an approved purchase order draft (simulated demo action)."""
    return _json(tool_send_purchase_order(po_number))


@mcp.tool(annotations=REPORT_ANNOTATIONS)
def generate_procurement_report(request_id: int) -> str:
    """Generate and save a downloadable PDF procurement report and summary."""
    return _json(tool_generate_procurement_report(request_id))


@mcp.tool(annotations=REPORT_ANNOTATIONS)
def notify_procurement_officer(request_id: int, subject: str, message: str) -> str:
    """Send an audit-logged notification to the Procurement Officer."""
    return _json(tool_notify_procurement_officer(request_id, subject, message))


class McpAuthMiddleware:
    """Enforce Bearer / X-MCP-API-Key authentication whenever MCP_AUTH_TOKEN is set or host is non-localhost."""

    def __init__(self, app: ASGIApp, expected_token: str, require_auth: bool) -> None:
        self.app = app
        self.expected_token = expected_token
        self.require_auth = require_auth

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (self.require_auth or self.expected_token):
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
            auth_header = headers.get("authorization", "")
            api_key_header = headers.get("x-mcp-api-key", "")
            provided = ""
            if auth_header.lower().startswith("bearer "):
                provided = auth_header[7:].strip()
            elif api_key_header:
                provided = api_key_header.strip()

            if not self.expected_token or not provided or not hmac.compare_digest(provided, self.expected_token):
                resp = JSONResponse(
                    {"error": "Unauthorized MCP request. Valid Bearer token or X-MCP-API-Key required."},
                    status_code=401,
                )
                await resp(scope, receive, send)
                return

        await self.app(scope, receive, send)


def create_app(auth_token: str | None = None, host: str | None = None):
    settings = get_settings()
    bind_host = host or settings.mcp_server_host
    token = auth_token if auth_token is not None else settings.mcp_auth_token
    is_localhost = bind_host in {"127.0.0.1", "localhost", "::1"}
    if not is_localhost and not token:
        raise RuntimeError(
            "Security error: Non-localhost MCP deployment requires MCP_AUTH_TOKEN to be configured."
        )

    inner = mcp.streamable_http_app(streamable_http_path="/mcp", host=bind_host)
    return McpAuthMiddleware(inner, expected_token=token, require_auth=(not is_localhost or bool(token)))


if __name__ == "__main__":
    settings = get_settings()
    app = create_app()
    uvicorn.run(app, host=settings.mcp_server_host, port=settings.mcp_server_port)
