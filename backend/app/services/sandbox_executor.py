"""Isolated Python subprocess runner for deterministic financial & scoring math.

Executes pure numerical computations in a minimal subprocess (`python -I`, empty
environment) with input/output validation and strict timeouts. Note: this is a
process-isolated calculation runner for Windows/cross-platform reliability,
not OS-level container/VM sandboxing (which TrueForge supports via Daytona or
Linux/macOS LocalSandboxProvider).
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger("procureai.sandbox")


class SandboxExecutionError(RuntimeError):
    """Raised when sandboxed calculation fails or times out."""


class QuotationTotalsInput(BaseModel):
    unit_price: float = Field(..., ge=0)
    quantity: int = Field(..., gt=0, le=100000)
    tax_rate: float | None = Field(default=None, ge=0, le=1.0)
    shipping_cost: float | None = Field(default=None, ge=0)
    reported_total: float | None = Field(default=None, ge=0)


class WeightedScoreInput(BaseModel):
    spec_score: float = Field(..., ge=0, le=100)
    cost_score: float = Field(..., ge=0, le=100)
    delivery_score: float = Field(..., ge=0, le=100)
    reliability_score: float = Field(..., ge=0, le=100)
    total_cost: float = Field(..., ge=0)
    budget: float = Field(..., ge=0)


_SANDBOX_HARNESS = r'''
import json
import sys

payload = json.loads(sys.stdin.read())
mode = payload["mode"]
data = payload["data"]

if mode == "quotation_totals":
    unit_price = float(data["unit_price"])
    quantity = int(data["quantity"])
    tax_rate = data.get("tax_rate")
    shipping_cost = data.get("shipping_cost")
    reported_total = data.get("reported_total")

    if unit_price < 0 or quantity <= 0:
        raise ValueError("Invalid negative or zero input in quotation calculation")

    subtotal = round(unit_price * quantity, 2)
    eff_shipping = round(float(shipping_cost), 2) if shipping_cost is not None else 0.0

    if tax_rate is None:
        # Missing tax rate must NOT silently invent 18% GST.
        tax_amount = None
        total_cost = None
        is_estimated_total = True
        mismatch = False
        mismatch_diff = 0.0
    else:
        tr = float(tax_rate)
        if tr < 0 or tr > 1.0:
            raise ValueError("tax_rate must be between 0.0 and 1.0")
        tax_amount = round(subtotal * tr, 2)
        total_cost = round(subtotal + tax_amount + eff_shipping, 2)
        is_estimated_total = shipping_cost is None
        mismatch = False
        mismatch_diff = 0.0
        if reported_total is not None:
            mismatch_diff = round(abs(float(reported_total) - total_cost), 2)
            mismatch = mismatch_diff > 1.0

    result = {
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "shipping_cost": round(float(shipping_cost), 2) if shipping_cost is not None else None,
        "total_cost": total_cost,
        "is_estimated_total": is_estimated_total,
        "total_mismatch_flag": mismatch,
        "mismatch_difference": mismatch_diff,
    }

elif mode == "weighted_score":
    spec_score = max(0.0, min(100.0, float(data["spec_score"])))
    cost_score = max(0.0, min(100.0, float(data["cost_score"])))
    delivery_score = max(0.0, min(100.0, float(data["delivery_score"])))
    reliability_score = max(0.0, min(100.0, float(data["reliability_score"])))

    weights = {"spec": 0.35, "cost": 0.30, "delivery": 0.20, "reliability": 0.15}
    final_score = round(
        weights["spec"] * spec_score
        + weights["cost"] * cost_score
        + weights["delivery"] * delivery_score
        + weights["reliability"] * reliability_score,
        2,
    )
    budget = float(data.get("budget", 0.0))
    total_cost = float(data.get("total_cost", 0.0))
    budget_utilization_pct = round((total_cost / budget) * 100.0, 2) if budget > 0 else 0.0

    result = {
        "spec_score": round(spec_score, 2),
        "cost_score": round(cost_score, 2),
        "delivery_score": round(delivery_score, 2),
        "reliability_score": round(reliability_score, 2),
        "final_score": final_score,
        "budget_utilization_pct": budget_utilization_pct,
    }
else:
    raise ValueError(f"Unsupported calculation mode: {mode}")

print(json.dumps(result))
'''


def run_sandboxed_calculation(mode: str, data: dict[str, Any], timeout_seconds: float = 5.0) -> dict[str, Any]:
    """Execute deterministic financial/scoring calculations in a clean isolated Python subprocess."""
    payload = json.dumps({"mode": mode, "data": data})
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-c", _SANDBOX_HARNESS],
            input=payload,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env={},
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.error("Calculation subprocess timed out for mode=%s", mode)
        raise SandboxExecutionError(f"Sandboxed calculation timed out for mode={mode}") from exc
    except Exception as exc:
        logger.error("Calculation subprocess failed to start: %s", exc)
        raise SandboxExecutionError(f"Failed to spawn sandboxed calculation: {exc}") from exc

    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or "Unknown calculation error"
        logger.warning("Calculation subprocess error (%s): %s", mode, err)
        raise SandboxExecutionError(f"Sandboxed calculation failed ({mode}): {err}")

    try:
        parsed = json.loads(proc.stdout.strip())
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object")
        return parsed
    except Exception as exc:
        raise SandboxExecutionError(f"Invalid JSON from sandboxed calculation: {proc.stdout}") from exc


def calculate_quotation_totals(
    *,
    unit_price: float,
    quantity: int,
    tax_rate: float | None = None,
    shipping_cost: float | None = None,
    reported_total: float | None = None,
) -> dict[str, Any]:
    """Compute verified quotation subtotal, tax, shipping, total, and mismatch flag without inventing missing tax."""
    validated = QuotationTotalsInput(
        unit_price=unit_price,
        quantity=quantity,
        tax_rate=tax_rate,
        shipping_cost=shipping_cost,
        reported_total=reported_total,
    )
    return run_sandboxed_calculation("quotation_totals", validated.model_dump())


def calculate_weighted_vendor_score(
    *,
    spec_score: float,
    cost_score: float,
    delivery_score: float,
    reliability_score: float,
    total_cost: float,
    budget: float,
) -> dict[str, Any]:
    """Compute normalized weighted vendor score and budget utilization."""
    validated = WeightedScoreInput(
        spec_score=spec_score,
        cost_score=cost_score,
        delivery_score=delivery_score,
        reliability_score=reliability_score,
        total_cost=total_cost,
        budget=budget,
    )
    return run_sandboxed_calculation("weighted_score", validated.model_dump())
