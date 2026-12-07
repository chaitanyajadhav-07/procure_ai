"""Initial versioned schema and approval-integrity migration for ProcureAI.

Revision ID: 0001_procureai_schema
Revises:
Create Date: 2026-12-07

Upgrade behavior:
- On a clean database, creates all 12 tables, foreign keys, unique constraints, and indexes.
- On a pre-Alembic populated database, skips existing tables so zero user rows are lost and
  only applies missing additive columns and unique indexes safely.

Downgrade behavior:
- Drops all 12 application tables in reverse foreign-key dependency order.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0001_procureai_schema"
down_revision = None
branch_labels = None
depends_on = None


def _ensure_additive_columns(bind) -> None:
    """Apply missing security/integrity columns to pre-existing SQLite tables non-destructively."""
    insp = inspect(bind)
    existing_tables = set(insp.get_table_names())
    migrations = {
        "purchase_requests": [
            ("evaluation_version", "INTEGER NOT NULL DEFAULT 1"),
        ],
        "quotations": [
            ("is_estimated_total", "BOOLEAN NOT NULL DEFAULT 0"),
            ("quantity_mismatch_flag", "BOOLEAN NOT NULL DEFAULT 0"),
        ],
        "approvals": [
            ("evaluation_id", "INTEGER"),
            ("evaluation_version", "INTEGER NOT NULL DEFAULT 1"),
            ("resume_status", "VARCHAR(40) NOT NULL DEFAULT 'not_applicable'"),
            ("resume_error", "TEXT"),
            ("resume_attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("idempotency_key", "VARCHAR(120)"),
            ("expires_at", "DATETIME"),
        ],
    }
    for table, cols in migrations.items():
        if table not in existing_tables:
            continue
        existing_cols = {c["name"] for c in insp.get_columns(table)}
        for col_name, col_ddl in cols:
            if col_name not in existing_cols:
                bind.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}"))


def _ensure_index(insp, table: str, index_name: str, columns: list[str], *, unique: bool = False) -> None:
    existing = {idx["name"] for idx in insp.get_indexes(table)}
    if index_name not in existing:
        op.create_index(index_name, table, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    existing = set(insp.get_table_names())

    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("full_name", sa.String(255), nullable=False),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("role", sa.String(50), nullable=False, server_default="Viewer"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("email", name="uq_users_email"),
        )
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    if "vendors" not in existing:
        op.create_table(
            "vendors",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("vendor_code", sa.String(50), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("category", sa.String(100), nullable=False),
            sa.Column("contact_name", sa.String(255), nullable=False, server_default=""),
            sa.Column("email", sa.String(255), nullable=False, server_default=""),
            sa.Column("phone", sa.String(50), nullable=False, server_default=""),
            sa.Column("city", sa.String(100), nullable=False, server_default=""),
            sa.Column("state", sa.String(100), nullable=False, server_default=""),
            sa.Column("gstin", sa.String(30), nullable=False, server_default=""),
            sa.Column("reliability_score", sa.Float(), nullable=False, server_default="75.0"),
            sa.Column("avg_delivery_days", sa.Integer(), nullable=False, server_default="14"),
            sa.Column("on_time_rate", sa.Float(), nullable=False, server_default="85.0"),
            sa.Column("defect_rate", sa.Float(), nullable=False, server_default="2.0"),
            sa.Column("years_in_business", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("is_demo_data", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("vendor_code", name="uq_vendors_vendor_code"),
        )
        op.create_index("ix_vendors_vendor_code", "vendors", ["vendor_code"], unique=True)
        op.create_index("ix_vendors_name", "vendors", ["name"], unique=False)
        op.create_index("ix_vendors_category", "vendors", ["category"], unique=False)

    if "products" not in existing:
        op.create_table(
            "products",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sku", sa.String(100), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("category", sa.String(100), nullable=False),
            sa.Column("brand", sa.String(100), nullable=False, server_default=""),
            sa.Column("unit_price", sa.Float(), nullable=False),
            sa.Column("specs", sa.JSON(), nullable=False),
            sa.Column("warranty_years", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("lead_time_days", sa.Integer(), nullable=False, server_default="14"),
            sa.Column("stock_quantity", sa.Integer(), nullable=False, server_default="50"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("is_demo_data", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("sku", name="uq_products_sku"),
        )
        op.create_index("ix_products_vendor_id", "products", ["vendor_id"], unique=False)
        op.create_index("ix_products_sku", "products", ["sku"], unique=True)
        op.create_index("ix_products_category", "products", ["category"], unique=False)

    if "purchase_requests" not in existing:
        op.create_table(
            "purchase_requests",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("request_code", sa.String(50), nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("raw_text", sa.Text(), nullable=False),
            sa.Column("category", sa.String(100), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("budget", sa.Float(), nullable=False),
            sa.Column("currency", sa.String(10), nullable=False, server_default="INR"),
            sa.Column("mandatory_specs", sa.JSON(), nullable=False),
            sa.Column("preferences", sa.JSON(), nullable=False),
            sa.Column("delivery_days", sa.Integer(), nullable=False, server_default="15"),
            sa.Column("warranty_years", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("status", sa.String(50), nullable=False, server_default="Draft"),
            sa.Column("evaluation_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("recommended_vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True),
            sa.Column("is_demo_data", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("request_code", name="uq_purchase_requests_request_code"),
        )
        op.create_index("ix_purchase_requests_request_code", "purchase_requests", ["request_code"], unique=True)
        op.create_index("ix_purchase_requests_category", "purchase_requests", ["category"], unique=False)
        op.create_index("ix_purchase_requests_status", "purchase_requests", ["status"], unique=False)

    if "documents" not in existing:
        op.create_table(
            "documents",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("request_id", sa.Integer(), sa.ForeignKey("purchase_requests.id", ondelete="SET NULL"), nullable=True),
            sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True),
            sa.Column("filename", sa.String(255), nullable=False),
            sa.Column("file_path", sa.String(500), nullable=False),
            sa.Column("file_type", sa.String(20), nullable=False),
            sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("sha256_hash", sa.String(64), nullable=False),
            sa.Column("parse_status", sa.String(30), nullable=False, server_default="pending"),
            sa.Column("parse_error", sa.Text(), nullable=True),
            sa.Column("extracted_metadata", sa.JSON(), nullable=False),
            sa.Column("is_demo_data", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_documents_request_id", "documents", ["request_id"], unique=False)
        op.create_index("ix_documents_vendor_id", "documents", ["vendor_id"], unique=False)
        op.create_index("ix_documents_sha256_hash", "documents", ["sha256_hash"], unique=False)

    if "quotations" not in existing:
        op.create_table(
            "quotations",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("quotation_code", sa.String(60), nullable=False),
            sa.Column("request_id", sa.Integer(), sa.ForeignKey("purchase_requests.id", ondelete="SET NULL"), nullable=True),
            sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
            sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("category", sa.String(100), nullable=False),
            sa.Column("product_name", sa.String(255), nullable=False),
            sa.Column("unit_price", sa.Float(), nullable=True),
            sa.Column("quantity", sa.Integer(), nullable=True),
            sa.Column("subtotal", sa.Float(), nullable=True),
            sa.Column("tax_rate", sa.Float(), nullable=True),
            sa.Column("tax_amount", sa.Float(), nullable=True),
            sa.Column("shipping_cost", sa.Float(), nullable=True),
            sa.Column("total_cost", sa.Float(), nullable=True),
            sa.Column("reported_total", sa.Float(), nullable=True),
            sa.Column("is_estimated_total", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("total_mismatch_flag", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("quantity_mismatch_flag", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("delivery_days", sa.Integer(), nullable=True),
            sa.Column("warranty_years", sa.Integer(), nullable=True),
            sa.Column("specs", sa.JSON(), nullable=False),
            sa.Column("parse_status", sa.String(30), nullable=False, server_default="valid"),
            sa.Column("missing_fields", sa.JSON(), nullable=False),
            sa.Column("risk_notes", sa.JSON(), nullable=False),
            sa.Column("raw_summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("is_demo_data", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("quotation_code", name="uq_quotations_quotation_code"),
        )
        op.create_index("ix_quotations_quotation_code", "quotations", ["quotation_code"], unique=True)
        op.create_index("ix_quotations_request_id", "quotations", ["request_id"], unique=False)
        op.create_index("ix_quotations_vendor_id", "quotations", ["vendor_id"], unique=False)
        op.create_index("ix_quotations_category", "quotations", ["category"], unique=False)
        op.create_index("ix_quotations_req_vendor", "quotations", ["request_id", "vendor_id"], unique=False)

    if "vendor_history" not in existing:
        op.create_table(
            "vendor_history",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False),
            sa.Column("request_code", sa.String(50), nullable=False),
            sa.Column("category", sa.String(100), nullable=False),
            sa.Column("product_summary", sa.String(255), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("total_value", sa.Float(), nullable=False),
            sa.Column("quoted_unit_price", sa.Float(), nullable=False),
            sa.Column("promised_delivery_days", sa.Integer(), nullable=False),
            sa.Column("actual_delivery_days", sa.Integer(), nullable=False),
            sa.Column("delivered_on_time", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("quality_rating", sa.Float(), nullable=False, server_default="4.0"),
            sa.Column("outcome", sa.String(40), nullable=False, server_default="completed"),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("is_demo_data", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_vendor_history_vendor_id", "vendor_history", ["vendor_id"], unique=False)
        op.create_index("ix_vendor_history_category", "vendor_history", ["category"], unique=False)

    if "evaluations" not in existing:
        op.create_table(
            "evaluations",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("request_id", sa.Integer(), sa.ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False),
            sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False),
            sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("spec_score", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("cost_score", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("delivery_score", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("reliability_score", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("final_score", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("rank", sa.Integer(), nullable=True),
            sa.Column("is_eligible", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("eligibility_reasons", sa.JSON(), nullable=False),
            sa.Column("risk_level", sa.String(20), nullable=False, server_default="Medium"),
            sa.Column("risk_findings", sa.JSON(), nullable=False),
            sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
            sa.Column("score_breakdown", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("request_id", "vendor_id", "quotation_id", name="uq_eval_req_vendor_quote"),
        )
        op.create_index("ix_evaluations_request_id", "evaluations", ["request_id"], unique=False)
        op.create_index("ix_evaluations_vendor_id", "evaluations", ["vendor_id"], unique=False)
        op.create_index("ix_evaluations_req_rank", "evaluations", ["request_id", "rank"], unique=False)

    if "agent_runs" not in existing:
        op.create_table(
            "agent_runs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_code", sa.String(60), nullable=False),
            sa.Column("request_id", sa.Integer(), sa.ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False),
            sa.Column("trueforge_session_id", sa.String(120), nullable=True),
            sa.Column("trueforge_turn_id", sa.String(120), nullable=True),
            sa.Column("trueforge_agent_name", sa.String(120), nullable=True),
            sa.Column("status", sa.String(40), nullable=False, server_default="queued"),
            sa.Column("current_task", sa.String(255), nullable=False, server_default="Initializing"),
            sa.Column("active_agent", sa.String(120), nullable=False, server_default="Procurement Orchestrator"),
            sa.Column("events_log", sa.JSON(), nullable=False),
            sa.Column("subagents_summary", sa.JSON(), nullable=False),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("run_code", name="uq_agent_runs_run_code"),
        )
        op.create_index("ix_agent_runs_run_code", "agent_runs", ["run_code"], unique=True)
        op.create_index("ix_agent_runs_request_id", "agent_runs", ["request_id"], unique=False)
        op.create_index("ix_agent_runs_status", "agent_runs", ["status"], unique=False)

    if "approvals" not in existing:
        op.create_table(
            "approvals",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("request_id", sa.Integer(), sa.ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False),
            sa.Column("run_id", sa.Integer(), sa.ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False),
            sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("evaluation_id", sa.Integer(), sa.ForeignKey("evaluations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("evaluation_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("trueforge_session_id", sa.String(120), nullable=True),
            sa.Column("trueforge_turn_id", sa.String(120), nullable=True),
            sa.Column("trueforge_thread_id", sa.String(120), nullable=True),
            sa.Column("trueforge_tool_call_id", sa.String(120), nullable=True),
            sa.Column("tool_name", sa.String(100), nullable=False, server_default="create_purchase_order"),
            sa.Column("tool_arguments", sa.JSON(), nullable=False),
            sa.Column("total_amount", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("risk_level", sa.String(20), nullable=False, server_default="Low"),
            sa.Column("risk_warnings", sa.JSON(), nullable=False),
            sa.Column("evaluation_summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
            sa.Column("resume_status", sa.String(40), nullable=False, server_default="not_applicable"),
            sa.Column("resume_error", sa.Text(), nullable=True),
            sa.Column("resume_attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("idempotency_key", sa.String(120), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("decision_reason", sa.Text(), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("idempotency_key", name="uq_approvals_idempotency_key"),
        )
        op.create_index("ix_approvals_request_id", "approvals", ["request_id"], unique=False)
        op.create_index("ix_approvals_trueforge_tool_call_id", "approvals", ["trueforge_tool_call_id"], unique=False)
        op.create_index("ix_approvals_status", "approvals", ["status"], unique=False)
        op.create_index("ix_approvals_idempotency_key", "approvals", ["idempotency_key"], unique=True)

    if "purchase_orders" not in existing:
        op.create_table(
            "purchase_orders",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("po_number", sa.String(60), nullable=False),
            sa.Column("request_id", sa.Integer(), sa.ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False),
            sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False),
            sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approval_id", sa.Integer(), sa.ForeignKey("approvals.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("item_description", sa.String(255), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("unit_price", sa.Float(), nullable=False),
            sa.Column("subtotal", sa.Float(), nullable=False),
            sa.Column("tax_amount", sa.Float(), nullable=False),
            sa.Column("shipping_cost", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("total_amount", sa.Float(), nullable=False),
            sa.Column("delivery_days", sa.Integer(), nullable=False),
            sa.Column("warranty_years", sa.Integer(), nullable=False),
            sa.Column("payment_terms", sa.String(120), nullable=False, server_default="Net 30 Days on Delivery"),
            sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
            sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("po_number", name="uq_purchase_orders_po_number"),
            sa.UniqueConstraint("request_id", name="uq_po_request_id"),
            sa.UniqueConstraint("approval_id", name="uq_po_approval_id"),
        )
        op.create_index("ix_purchase_orders_po_number", "purchase_orders", ["po_number"], unique=True)
        op.create_index("ix_purchase_orders_request_id", "purchase_orders", ["request_id"], unique=False)
        op.create_index("ix_purchase_orders_status", "purchase_orders", ["status"], unique=False)

    if "audit_logs" not in existing:
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("actor_email", sa.String(255), nullable=False, server_default="system"),
            sa.Column("actor_role", sa.String(50), nullable=False, server_default="system"),
            sa.Column("action", sa.String(100), nullable=False),
            sa.Column("entity_type", sa.String(50), nullable=False),
            sa.Column("entity_id", sa.String(60), nullable=False),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
        op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)

    # Non-destructive upgrade for any pre-Alembic database already containing tables
    _ensure_additive_columns(bind)
    insp_after = inspect(bind)
    if "approvals" in insp_after.get_table_names():
        _ensure_index(insp_after, "approvals", "ix_approvals_idempotency_key", ["idempotency_key"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for table_name in (
        "audit_logs",
        "purchase_orders",
        "approvals",
        "agent_runs",
        "evaluations",
        "vendor_history",
        "quotations",
        "documents",
        "purchase_requests",
        "products",
        "vendors",
        "users",
    ):
        if table_name in existing:
            op.drop_table(table_name)
