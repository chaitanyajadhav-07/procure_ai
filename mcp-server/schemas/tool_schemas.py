"""Typed Pydantic schemas for ProcureAI MCP tools and specialist sub-agent contracts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class SearchVendorsInput(BaseModel):
    category: str = Field(..., min_length=1, max_length=100)
    max_delivery_days: int | None = Field(default=None, ge=1, le=365)
    verified_only: bool = False


class RequestIdInput(BaseModel):
    request_id: int = Field(..., ge=1)


class VendorIdInput(BaseModel):
    vendor_id: int = Field(..., ge=1)


class ExtractQuotationInput(BaseModel):
    file_path: str = Field(..., min_length=1, max_length=500)
    request_id: int | None = Field(default=None, ge=1)
    vendor_id: int | None = Field(default=None, ge=1)


class CreatePurchaseOrderInput(BaseModel):
    request_id: int = Field(..., ge=1)
    vendor_id: int = Field(..., ge=1)
    quotation_id: int | None = Field(default=None, ge=1)
    payment_terms: str = Field(default="Net 30 Days on Delivery", min_length=3, max_length=120)


class UpdateProcurementStatusInput(BaseModel):
    request_id: int = Field(..., ge=1)
    new_status: Literal[
        "Draft",
        "Running",
        "Evaluation Complete",
        "Awaiting Approval",
        "Approved",
        "Rejected",
        "Completed",
        "Failed",
    ]
    reason: str = Field(default="", max_length=500)


class SendPurchaseOrderInput(BaseModel):
    po_number: str = Field(..., min_length=3, max_length=60)

    @field_validator("po_number")
    @classmethod
    def check_prefix(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("po_number cannot be blank")
        return v.strip()


class NotifyOfficerInput(BaseModel):
    request_id: int = Field(..., ge=1)
    subject: str = Field(..., min_length=2, max_length=200)
    message: str = Field(..., min_length=2, max_length=2000)


class SpecialistAgentContract(BaseModel):
    """Structured result contract for TrueForge specialist sub-agents."""

    agent: str
    status: Literal["running", "completed", "failed"]
    request_id: int
    task: str = ""
    tools_called: list[str] = Field(default_factory=list)
    summary: str = ""
    evidence: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
