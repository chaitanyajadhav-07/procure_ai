"""Deterministic natural-language purchase requirement extractor and validator."""

from __future__ import annotations

import re
from typing import Any

CATEGORY_KEYWORDS = {
    "Laptop": ["laptop", "laptops", "notebook", "thinkpad", "thinkbook", "latitude", "macbook"],
    "Server": ["server", "servers", "rack", "poweredge", "proliant", "nas"],
    "Networking": ["switch", "switches", "router", "firewall", "access point", "wifi", "wi-fi", "networking"],
    "Monitor": ["monitor", "monitors", "display", "displays", "screen"],
    "Workstation": ["workstation", "workstations", "cad", "gpu pc", "tower"],
    "Projector": ["projector", "projectors", "av system"],
}


def parse_natural_language_request(text: str) -> dict[str, Any]:
    """Extract structured procurement fields from a natural-language purchase request."""
    lower = text.lower()

    # Category
    category = None
    for cat, kws in CATEGORY_KEYWORDS.items():
        if any(kw in lower for kw in kws):
            category = cat
            break

    # Quantity (e.g., "20 laptops", "need 15 units")
    quantity = None
    qty_match = re.search(
        r"\b(\d{1,4})\s+(?:laptops?|notebooks?|servers?|switches?|monitors?|workstations?|projectors?|units?|pcs?|systems?)\b",
        lower,
    )
    if qty_match:
        quantity = int(qty_match.group(1))

    # Budget (supports "₹12 lakh", "INR 12,00,000", "budget 1200000", "1.5 crore")
    budget = None
    lakh_match = re.search(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs)\b", lower)
    crore_match = re.search(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:crore|crores|cr)\b", lower)
    num_budget_match = re.search(
        r"(?:budget(?:\s+is|\s+of)?|under|max(?:imum)?|₹|inr|rs\.?)\s*[:\-]?\s*(?:₹|inr|rs\.?)?\s*([\d,]{4,15}(?:\.\d+)?)",
        lower,
    )
    if lakh_match:
        budget = float(lakh_match.group(1)) * 100000.0
    elif crore_match:
        budget = float(crore_match.group(1)) * 10000000.0
    elif num_budget_match:
        budget = float(num_budget_match.group(1).replace(",", ""))

    # RAM
    mandatory_specs: dict[str, Any] = {}
    ram_match = re.search(r"(\d+)\s*gb\s*(?:ram|memory)", lower)
    if ram_match:
        mandatory_specs["ram_gb"] = int(ram_match.group(1))

    # Storage / SSD
    ssd_tb = re.search(r"(\d+)\s*tb\s*(?:ssd|nvme|storage)", lower)
    ssd_gb = re.search(r"(\d+)\s*gb\s*(?:ssd|nvme|storage)", lower)
    if ssd_tb:
        mandatory_specs["storage_gb"] = int(ssd_tb.group(1)) * 1024
    elif ssd_gb:
        mandatory_specs["storage_gb"] = int(ssd_gb.group(1))

    # Warranty
    word_nums = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
    warranty_years = None
    w_num = re.search(
        r"(\d+|one|two|three|four|five)(?:\s*\+|[\s\-]+plus)?[\s\-]+(?:year|years|yr|yrs)(?:\s+of)?\s+warranty"
        r"|warranty(?:\s+of)?[\s\-]+(\d+|one|two|three|four|five)[\s\-]+(?:year|years|yr|yrs)",
        lower,
    )
    if w_num:
        raw_w = w_num.group(1) or w_num.group(2)
        warranty_years = word_nums.get(raw_w, int(raw_w) if raw_w.isdigit() else None)

    # Delivery days
    delivery_days = None
    d_match = re.search(r"(?:within|in|delivery(?:\s+within|\s+in)?|under)\s*(\d+)\s*(?:day|days)", lower)
    if d_match:
        delivery_days = int(d_match.group(1))

    missing_fields: list[str] = []
    if category is None:
        missing_fields.append("category")
    if quantity is None:
        missing_fields.append("quantity")
    if budget is None:
        missing_fields.append("budget")

    return {
        "category": category,
        "quantity": quantity,
        "budget": budget,
        "mandatory_specs": mandatory_specs,
        "delivery_days": delivery_days,
        "warranty_years": warranty_years,
        "missing_fields": missing_fields,
    }
