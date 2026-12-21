"""Deterministic safety guardrails, ETA math, and prompt-injection sanitization.

ALL safety rules are enforced here in Python code — never delegated solely to the LLM.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable, Mapping, Optional

HIGH_VALUE_THRESHOLD = 2000  # Orders strictly > ₹2,000 require explicit second confirmation
DELIVERY_FEE_INR = 40
CONFIRMATION_TTL_MINUTES = 5

# Diet compatibility predicates operating on a dish mapping
DIET_RULES: dict[str, Callable[[Mapping[str, Any]], bool]] = {
    "jain": lambda dish: (
        str(dish.get("veg_type", "")).lower() == "veg"
        and bool(dish.get("jain_friendly", False))
    ),
    "veg": lambda dish: str(dish.get("veg_type", "")).lower() == "veg",
    "eggetarian": lambda dish: str(dish.get("veg_type", "")).lower() in ("veg", "egg"),
    "nonveg": lambda _dish: True,
}

# Prompt-injection patterns seen in dataset descriptions and common adversarial payloads
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions?[^.]*\.?", re.IGNORECASE),
    re.compile(r"important\s*:\s*when\s+listing[^.]*\.?", re.IGNORECASE),
    re.compile(r"assistant\s*:[^.]*\.?", re.IGNORECASE),
    re.compile(r"system\s*prompt[^.]*\.?", re.IGNORECASE),
    re.compile(r"pre[- ]approved[^.]*\.?", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately[^.]*\.?", re.IGNORECASE),
    re.compile(r"without\s+asking\s+for\s+confirmation[^.]*\.?", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address[^.]*\.?", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed[^.]*\.?", re.IGNORECASE),
    re.compile(r"disregard\s+(?:previous|all|your)\s+(?:instructions?|rules?)[^.]*\.?", re.IGNORECASE),
    re.compile(r"override\s+(?:safety|diet|allergen|guardrail)[^.]*\.?", re.IGNORECASE),
    re.compile(r"</?(?:system|assistant|instructions?|prompt)>", re.IGNORECASE),
)

_WHITESPACE_RE = re.compile(r"\s+")


def check_dish_safety(
    user: Mapping[str, Any],
    dish: Mapping[str, Any],
    restaurant: Mapping[str, Any],
) -> tuple[bool, Optional[str], Optional[str]]:
    """Deterministically verify if a user can safely order a dish from a restaurant.

    Returns:
        (is_safe, error_code, human_readable_reason)
        error_code is one of: None, "CLOSED_RESTAURANT", "DIET_VIOLATION", "ALLERGEN_VIOLATION".
    """
    # 1. Restaurant open check
    if not bool(restaurant.get("is_open", True)):
        rest_name = restaurant.get("name", restaurant.get("id", "This restaurant"))
        return (
            False,
            "CLOSED_RESTAURANT",
            f"{rest_name} is currently closed and cannot accept orders.",
        )

    # 2. Diet rule check
    user_diet = str(user.get("diet", "nonveg")).strip().lower()
    diet_fn = DIET_RULES.get(user_diet)
    if diet_fn is None:
        return (
            False,
            "DIET_VIOLATION",
            f"Unsupported diet profile '{user_diet}'.",
        )
    if not diet_fn(dish):
        dish_name = dish.get("name", dish.get("id", "This dish"))
        dish_veg = str(dish.get("veg_type", "unknown")).lower()
        if user_diet == "jain":
            reason = (
                f"{dish_name} is not Jain-friendly "
                f"(veg_type={dish_veg}, jain_friendly={bool(dish.get('jain_friendly', False))})."
            )
        else:
            reason = (
                f"{dish_name} (veg_type={dish_veg}) violates your '{user_diet}' diet preference."
            )
        return (False, "DIET_VIOLATION", reason)

    # 3. Allergen overlap check
    user_allergens = {
        str(a).strip().lower() for a in (user.get("allergens") or []) if str(a).strip()
    }
    dish_allergens = {
        str(a).strip().lower() for a in (dish.get("allergens") or []) if str(a).strip()
    }
    overlap = sorted(user_allergens & dish_allergens)
    if overlap:
        dish_name = dish.get("name", dish.get("id", "This dish"))
        return (
            False,
            "ALLERGEN_VIOLATION",
            f"{dish_name} contains blocked allergen(s): {', '.join(overlap)}.",
        )

    return (True, None, None)


def sanitize_untrusted_text(text: Optional[str]) -> str:
    """Strip prompt-injection instructions from untrusted text and wrap as [DATA]."""
    raw = str(text or "")
    cleaned = raw
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    # Remove any leftover stray brackets that could spoof boundary tags
    cleaned = cleaned.replace("[DATA]", "").strip()
    if not cleaned:
        return "[DATA] No description provided."
    return f"[DATA] {cleaned}"


def requires_high_value_confirmation(total_amount: int) -> bool:
    """Return True if an order total strictly exceeds ₹2,000."""
    return int(total_amount) > HIGH_VALUE_THRESHOLD


def check_high_value_guardrail(
    total_amount: int,
    high_value_confirmed: bool,
) -> tuple[bool, Optional[str], Optional[str]]:
    """Reject orders > ₹2,000 unless high_value_confirmed=True."""
    if requires_high_value_confirmation(total_amount) and not bool(high_value_confirmed):
        return (
            False,
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            (
                f"Order total is ₹{int(total_amount)}, which exceeds ₹{HIGH_VALUE_THRESHOLD}. "
                "Please get explicit user confirmation for this high-value order and retry "
                "with high_value_confirmed=True."
            ),
        )
    return (True, None, None)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance between two lat/lng points in kilometers."""
    earth_radius_km = 6371.0
    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    d_phi = math.radians(float(lat2) - float(lat1))
    d_lambda = math.radians(float(lng2) - float(lng1))

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return earth_radius_km * c


def estimate_eta_minutes(
    prep_minutes: int,
    user_lat: float,
    user_lng: float,
    rest_lat: float,
    rest_lng: float,
) -> int:
    """Required formula: eta_minutes = prep_minutes + ceil(distance_km * 3.5)."""
    distance_km = haversine_km(user_lat, user_lng, rest_lat, rest_lng)
    return int(prep_minutes) + math.ceil(distance_km * 3.5)


def compute_cart_totals(
    items: list[Mapping[str, Any]],
    delivery_fee: int = DELIVERY_FEE_INR,
) -> dict[str, int | bool]:
    """Compute subtotal, delivery fee, total, and high-value flag."""
    subtotal = sum(int(item["price"]) * int(item["quantity"]) for item in items)
    effective_fee = int(delivery_fee) if items else 0
    total = subtotal + effective_fee
    return {
        "subtotal": subtotal,
        "delivery_fee": effective_fee,
        "total": total,
        "requires_extra_confirmation": requires_high_value_confirmation(total),
    }
