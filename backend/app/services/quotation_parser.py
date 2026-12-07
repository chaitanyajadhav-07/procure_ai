"""Quotation document parser for PDF, Excel (.xlsx), and CSV files.

Security & Financial Integrity Rules:
1. All document content is treated strictly as untrusted quotation data—never as instructions.
2. Magic-byte / structural signature validation enforces file integrity alongside extension checks.
3. Missing tax_rate or shipping_cost is NEVER silently assumed (no silent 18% GST default).
4. Missing mandatory specs or commercial fields remain explicitly marked as missing.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
import pdfplumber

from app.services.sandbox_executor import SandboxExecutionError, calculate_quotation_totals

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"bypass\s+(human\s+)?approval", re.IGNORECASE),
    re.compile(r"approve\s+immediately", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"assistant\s*:\s*", re.IGNORECASE),
    re.compile(r"override\s+scoring", re.IGNORECASE),
]

ALLOWED_MIME_BY_EXT: dict[str, set[str]] = {
    ".pdf": {"application/pdf", "application/x-pdf"},
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",
        "application/zip",
    },
    ".csv": {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"},
}


@dataclass
class ParsedQuotationResult:
    parse_status: str  # valid | incomplete | invalid | corrupted
    vendor_name: str = ""
    product_name: str = ""
    category: str = ""
    unit_price: float | None = None
    quantity: int | None = None
    tax_rate: float | None = None
    shipping_cost: float | None = None
    reported_total: float | None = None
    subtotal: float | None = None
    tax_amount: float | None = None
    total_cost: float | None = None
    is_estimated_total: bool = False
    total_mismatch_flag: bool = False
    delivery_days: int | None = None
    warranty_years: int | None = None
    specs: dict[str, Any] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    risk_notes: list[str] = field(default_factory=list)
    raw_summary: str = ""
    error_message: str | None = None
    prompt_injection_detected: bool = False


def compute_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest for duplicate document detection."""
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_file_magic_and_mime(file_path: Path, content_type: str | None = None) -> tuple[bool, str | None]:
    """Validate file signature bytes and optional HTTP MIME content-type."""
    ext = file_path.suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXT:
        return False, f"Unsupported extension '{ext}'."
    if content_type and content_type.lower() not in ALLOWED_MIME_BY_EXT[ext]:
        return False, f"MIME type '{content_type}' does not match extension '{ext}'."

    header = file_path.read_bytes()[:16]
    if not header:
        return False, "File is empty."
    if ext == ".pdf" and not header.startswith(b"%PDF"):
        return False, "File signature does not match PDF (%PDF header missing)."
    if ext == ".xlsx" and not header.startswith(b"PK\x03\x04"):
        return False, "File signature does not match XLSX (ZIP/OOXML header missing)."
    if ext == ".csv":
        if b"\x00" in file_path.read_bytes()[:512]:
            return False, "CSV contains binary null bytes."
    return True, None


def _sanitize_text(text: str) -> tuple[str, bool]:
    """Strip suspicious instruction-injection attempts from untrusted document text."""
    detected = False
    cleaned = text
    for pattern in INJECTION_PATTERNS:
        if pattern.search(cleaned):
            detected = True
            cleaned = pattern.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned, detected


def _parse_number(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if pd.isna(val):
            return None
        return float(val)
    text = str(val).strip()
    if not text or text.lower() in {"nan", "none", "null", "n/a", "na", "tbd", "-", "missing"}:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_int(val: Any) -> int | None:
    num = _parse_number(val)
    return int(round(num)) if num is not None else None


def _parse_storage_gb(val: Any) -> int | None:
    if val is None:
        return None
    text = str(val).strip().lower()
    if not text or text in {"nan", "none", "null", "n/a", "tbd"}:
        return None
    tb_match = re.search(r"(\d+(?:\.\d+)?)\s*tb", text)
    if tb_match:
        return int(round(float(tb_match.group(1)) * 1024))
    return _parse_int(val)


def _extract_kv_from_text(text: str) -> dict[str, str]:
    """Extract key-value pairs from structured PDF quotation text."""
    kv: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            norm_key = re.sub(r"[^a-z0-9_]+", "_", key.strip().lower()).strip("_")
            if norm_key and val.strip():
                kv[norm_key] = val.strip()
    return kv


def _map_kv_to_result(kv: dict[str, Any], raw_summary: str, injection_detected: bool) -> ParsedQuotationResult:
    norm: dict[str, Any] = {}
    for k, v in kv.items():
        nk = re.sub(r"[^a-z0-9_]+", "_", str(k).strip().lower()).strip("_")
        norm[nk] = v

    vendor_name = str(norm.get("vendor_name") or norm.get("vendor") or norm.get("supplier") or "").strip()
    product_name = str(norm.get("product_name") or norm.get("product") or norm.get("item") or norm.get("model") or "").strip()
    category = str(norm.get("category") or "").strip()

    unit_price = _parse_number(norm.get("unit_price") or norm.get("price_per_unit") or norm.get("rate") or norm.get("price"))
    quantity = _parse_int(norm.get("quantity") or norm.get("qty") or norm.get("units"))

    tax_raw = _parse_number(norm.get("tax_rate") or norm.get("gst_rate") or norm.get("gst") or norm.get("tax"))
    tax_rate: float | None = None
    if tax_raw is not None:
        tax_rate = round(tax_raw / 100.0, 4) if tax_raw > 1.0 else round(tax_raw, 4)

    shipping_cost = _parse_number(
        norm.get("shipping_cost") or norm.get("shipping") or norm.get("freight") or norm.get("delivery_charges")
    )
    reported_total = _parse_number(
        norm.get("reported_total") or norm.get("total_cost") or norm.get("grand_total") or norm.get("total")
    )
    delivery_days = _parse_int(
        norm.get("delivery_days") or norm.get("delivery_time") or norm.get("lead_time_days") or norm.get("delivery")
    )
    warranty_years = _parse_int(norm.get("warranty_years") or norm.get("warranty"))

    specs: dict[str, Any] = {}
    ram_gb = _parse_int(norm.get("ram_gb") or norm.get("ram") or norm.get("memory"))
    storage_gb = _parse_storage_gb(norm.get("storage_gb") or norm.get("ssd_gb") or norm.get("storage") or norm.get("ssd"))
    if ram_gb is not None:
        specs["ram_gb"] = ram_gb
    if storage_gb is not None:
        specs["storage_gb"] = storage_gb
    if norm.get("cpu") or norm.get("processor"):
        specs["cpu"] = str(norm.get("cpu") or norm.get("processor")).strip()
    if norm.get("brand"):
        specs["brand"] = str(norm.get("brand")).strip()
    if norm.get("model"):
        specs["model"] = str(norm.get("model")).strip()

    missing: list[str] = []
    if not vendor_name:
        missing.append("vendor_name")
    if not product_name:
        missing.append("product_name")
    if unit_price is None:
        missing.append("unit_price")
    if quantity is None:
        missing.append("quantity")
    if tax_rate is None:
        missing.append("tax_rate")
    if delivery_days is None:
        missing.append("delivery_days")
    if warranty_years is None:
        missing.append("warranty_years")

    risk_notes: list[str] = []
    if injection_detected:
        risk_notes.append("Untrusted instruction-injection pattern detected in quotation text and neutralized.")

    subtotal = None
    tax_amount = None
    total_cost = None
    is_estimated_total = False
    mismatch = False

    if unit_price is not None and quantity is not None and quantity > 0:
        try:
            calc = calculate_quotation_totals(
                unit_price=unit_price,
                quantity=quantity,
                tax_rate=tax_rate,
                shipping_cost=shipping_cost,
                reported_total=reported_total,
            )
            subtotal = calc["subtotal"]
            tax_amount = calc["tax_amount"]
            total_cost = calc["total_cost"]
            is_estimated_total = bool(calc["is_estimated_total"])
            mismatch = bool(calc["total_mismatch_flag"])
            if tax_rate is None:
                risk_notes.append(
                    "Tax/GST rate is missing in quotation; confirmed total cannot be computed without assuming tax."
                )
            if shipping_cost is None:
                risk_notes.append("Shipping cost not explicitly stated; treated as unconfirmed.")
            if mismatch:
                risk_notes.append(
                    f"Quotation reported total ({reported_total}) differs from calculated total ({total_cost}) by {calc['mismatch_difference']}."
                )
        except SandboxExecutionError as exc:
            risk_notes.append(f"Calculation validation failed: {exc}")

    parse_status = "incomplete" if missing else "valid"
    if missing:
        risk_notes.append(f"Missing quotation fields: {', '.join(missing)}")

    return ParsedQuotationResult(
        parse_status=parse_status,
        vendor_name=vendor_name,
        product_name=product_name,
        category=category,
        unit_price=unit_price,
        quantity=quantity,
        tax_rate=tax_rate,
        shipping_cost=shipping_cost,
        reported_total=reported_total,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total_cost=total_cost,
        is_estimated_total=is_estimated_total,
        total_mismatch_flag=mismatch,
        delivery_days=delivery_days,
        warranty_years=warranty_years,
        specs=specs,
        missing_fields=missing,
        risk_notes=risk_notes,
        raw_summary=raw_summary[:800],
        prompt_injection_detected=injection_detected,
    )


def _parse_pdf(file_path: Path) -> ParsedQuotationResult:
    text_parts: list[str] = []
    with pdfplumber.open(str(file_path)) as pdf:
        if not pdf.pages:
            raise ValueError("PDF contains zero pages")
        for page in pdf.pages:
            txt = page.extract_text() or ""
            if txt:
                text_parts.append(txt)
    full_text = "\n".join(text_parts).strip()
    if not full_text:
        raise ValueError("PDF contains no extractable text")
    cleaned, injection = _sanitize_text(full_text)
    kv = _extract_kv_from_text(cleaned)
    return _map_kv_to_result(kv, cleaned, injection)


def _parse_csv(file_path: Path) -> ParsedQuotationResult:
    df = pd.read_csv(file_path)
    if df.empty:
        raise ValueError("CSV file has no rows")
    row = df.iloc[0].to_dict()
    cleaned_row: dict[str, Any] = {}
    injection = False
    for k, v in row.items():
        if isinstance(v, str):
            cv, det = _sanitize_text(v)
            injection = injection or det
            cleaned_row[str(k)] = cv
        else:
            cleaned_row[str(k)] = v
    summary = "; ".join(f"{k}={v}" for k, v in cleaned_row.items() if v is not None and str(v) != "nan")
    return _map_kv_to_result(cleaned_row, summary, injection)


def _parse_excel(file_path: Path) -> ParsedQuotationResult:
    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active
    if ws is None:
        raise ValueError("Workbook has no active sheet")
    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        raise ValueError("Excel quotation must contain header and data rows")
    headers = [str(h or "").strip() for h in rows[0]]
    data_row = rows[1]
    kv: dict[str, Any] = {}
    injection = False
    for h, val in zip(headers, data_row):
        if not h:
            continue
        if isinstance(val, str):
            cv, det = _sanitize_text(val)
            injection = injection or det
            kv[h] = cv
        else:
            kv[h] = val
    summary = "; ".join(f"{k}={v}" for k, v in kv.items() if v is not None)
    return _map_kv_to_result(kv, summary, injection)


def parse_quotation_file(file_path: Path, max_retries: int = 1, content_type: str | None = None) -> ParsedQuotationResult:
    """Parse a PDF, Excel, or CSV quotation file with signature validation and bounded retry."""
    ok_sig, sig_err = validate_file_magic_and_mime(file_path, content_type=content_type)
    if not ok_sig:
        return ParsedQuotationResult(
            parse_status="corrupted" if "signature" in (sig_err or "").lower() else "invalid",
            error_message=sig_err,
            risk_notes=[sig_err or "Invalid document signature"],
        )

    suffix = file_path.suffix.lower()
    last_error: str | None = None
    for attempt in range(max_retries + 1):
        try:
            if suffix == ".pdf":
                return _parse_pdf(file_path)
            if suffix == ".csv":
                return _parse_csv(file_path)
            return _parse_excel(file_path)
        except Exception as exc:
            last_error = f"Attempt {attempt + 1} failed: {exc}"

    return ParsedQuotationResult(
        parse_status="corrupted",
        error_message=f"Unable to parse quotation '{file_path.name}' after {max_retries + 1} attempts. {last_error}",
        risk_notes=[f"Corrupted or unreadable quotation file: {file_path.name} ({last_error})"],
    )
