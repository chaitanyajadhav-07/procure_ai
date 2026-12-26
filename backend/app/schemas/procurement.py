"""Pydantic request and response schemas for ProcureAI REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


# --- Auth ---
class UserRegister(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)
    # NOTE: no `role` field. Public self-registration always creates a Viewer; unknown
    # keys such as "role" are ignored by Pydantic and can never influence privileges.


class UserRoleUpdate(BaseModel):
    role: Literal["Admin", "Procurement Officer", "Viewer"]


class UserActiveUpdate(BaseModel):
    is_active: bool


class UserLogin(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Vendors & Products ---
class VendorCreate(BaseModel):
    vendor_code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=255)
    category: str = Field(..., min_length=2, max_length=100)
    contact_name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    state: str = ""
    gstin: str = ""
    reliability_score: float = Field(default=75.0, ge=0, le=100)
    avg_delivery_days: int = Field(default=14, ge=1, le=365)
    on_time_rate: float = Field(default=85.0, ge=0, le=100)
    defect_rate: float = Field(default=2.0, ge=0, le=100)
    years_in_business: int = Field(default=5, ge=0, le=200)
    is_verified: bool = False
    notes: str = ""
    is_demo_data: bool = True


class VendorUpdate(BaseModel):
    name: str | None = None
    category: str | None = None
    contact_name: str | None = None
    email: str | None = None
    phone: str | None = None
    city: str | None = None
    state: str | None = None
    reliability_score: float | None = Field(default=None, ge=0, le=100)
    avg_delivery_days: int | None = Field(default=None, ge=1, le=365)
    on_time_rate: float | None = Field(default=None, ge=0, le=100)
    defect_rate: float | None = Field(default=None, ge=0, le=100)
    is_verified: bool | None = None
    is_active: bool | None = None
    notes: str | None = None


class ProductOut(BaseModel):
    id: int
    vendor_id: int
    sku: str
    name: str
    category: str
    brand: str
    unit_price: float
    specs: dict[str, Any]
    warranty_years: int
    lead_time_days: int
    stock_quantity: int
    is_active: bool
    is_demo_data: bool

    model_config = {"from_attributes": True}


class VendorHistoryOut(BaseModel):
    id: int
    vendor_id: int
    request_code: str
    category: str
    product_summary: str
    quantity: int
    total_value: float
    quoted_unit_price: float
    promised_delivery_days: int
    actual_delivery_days: int
    delivered_on_time: bool
    quality_rating: float
    outcome: str
    notes: str
    recorded_at: datetime
    is_demo_data: bool

    model_config = {"from_attributes": True}


class VendorOut(BaseModel):
    id: int
    vendor_code: str
    name: str
    category: str
    contact_name: str
    email: str
    phone: str
    city: str
    state: str
    gstin: str
    reliability_score: float
    avg_delivery_days: int
    on_time_rate: float
    defect_rate: float
    years_in_business: int
    is_verified: bool
    is_active: bool
    notes: str
    is_demo_data: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Purchase Requests ---
class PurchaseRequestCreate(BaseModel):
    title: str | None = None
    raw_text: str = Field(..., min_length=5)
    category: str | None = None
    quantity: int | None = Field(default=None, gt=0)
    budget: float | None = Field(default=None, gt=0)
    currency: str = "INR"
    mandatory_specs: dict[str, Any] | None = None
    preferences: dict[str, Any] | None = None
    delivery_days: int | None = Field(default=None, gt=0)
    warranty_years: int | None = Field(default=None, ge=0)


class PurchaseRequestOut(BaseModel):
    id: int
    request_code: str
    title: str
    raw_text: str
    category: str
    quantity: int
    budget: float
    currency: str
    mandatory_specs: dict[str, Any]
    preferences: dict[str, Any]
    delivery_days: int
    warranty_years: int
    status: str
    created_by: int | None
    recommended_vendor_id: int | None
    is_demo_data: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Quotations ---
class QuotationOut(BaseModel):
    id: int
    quotation_code: str
    request_id: int | None
    vendor_id: int
    vendor_name: str | None = None
    product_id: int | None
    document_id: int | None
    category: str
    product_name: str
    unit_price: float | None
    quantity: int | None
    subtotal: float | None
    tax_rate: float | None
    tax_amount: float | None
    shipping_cost: float | None
    total_cost: float | None
    reported_total: float | None
    is_estimated_total: bool = False
    total_mismatch_flag: bool
    quantity_mismatch_flag: bool = False
    delivery_days: int | None
    warranty_years: int | None
    specs: dict[str, Any]
    parse_status: str
    missing_fields: list[str]
    risk_notes: list[str]
    raw_summary: str
    is_demo_data: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Evaluations ---
class EvaluationOut(BaseModel):
    id: int
    request_id: int
    vendor_id: int
    vendor_name: str | None = None
    quotation_id: int | None
    product_name: str | None = None
    unit_price: float | None = None
    total_cost: float | None = None
    delivery_days: int | None = None
    warranty_years: int | None = None
    vendor_reliability: float | None = None
    spec_score: float
    cost_score: float
    delivery_score: float
    reliability_score: float
    final_score: float
    rank: int | None
    is_eligible: bool
    eligibility_reasons: list[str]
    risk_level: str
    risk_findings: list[dict[str, Any]]
    explanation: str
    score_breakdown: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Approvals ---
class ApprovalDecisionIn(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str | None = None


class ApprovalOut(BaseModel):
    id: int
    request_id: int
    request_code: str | None = None
    request_title: str | None = None
    run_id: int | None
    vendor_id: int
    vendor_name: str | None = None
    quotation_id: int | None
    evaluation_id: int | None = None
    evaluation_version: int = 1
    trueforge_session_id: str | None
    trueforge_turn_id: str | None
    trueforge_thread_id: str | None
    trueforge_tool_call_id: str | None
    tool_name: str
    tool_arguments: dict[str, Any]
    total_amount: float
    risk_level: str
    risk_warnings: list[str]
    evaluation_summary: str
    status: str
    resume_status: str = "not_applicable"
    resume_error: str | None = None
    resume_attempts: int = 0
    expires_at: datetime | None = None
    decided_by: int | None
    decision_reason: str | None
    decided_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Purchase Orders ---
class PurchaseOrderOut(BaseModel):
    id: int
    po_number: str
    request_id: int
    vendor_id: int
    vendor_name: str | None = None
    quotation_id: int | None
    approval_id: int
    item_description: str
    quantity: int
    unit_price: float
    subtotal: float
    tax_amount: float
    shipping_cost: float
    total_amount: float
    delivery_days: int
    warranty_years: int
    payment_terms: str
    status: str
    created_by: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Agent Runs ---
class AgentRunOut(BaseModel):
    id: int
    run_code: str
    request_id: int
    trueforge_session_id: str | None
    trueforge_turn_id: str | None
    trueforge_agent_name: str | None
    status: str
    current_task: str
    active_agent: str
    events_log: list[dict[str, Any]]
    subagents_summary: dict[str, Any]
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Settings ---
class LlmRouterTargetIn(BaseModel):
    provider: Literal["google-gemini", "groq", "openrouter", "freeai", "openai", "custom"]
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    label: str = ""


class TrueForgeProviderConfigIn(BaseModel):
    provider: Literal["google-gemini", "openai", "anthropic", "custom", "router"]
    api_key: str = ""
    model_id: str = "procureai-router"
    model_name: str = "procureai-router"
    custom_base_url: str = ""
    daytona_api_key: str = ""
    zep_api_key: str = ""
    router_targets: list[LlmRouterTargetIn] = Field(default_factory=list)
