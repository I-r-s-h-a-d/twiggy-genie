"""Shared commerce logic used by both FastAPI REST endpoints and the /mcp server.

Keeping a single implementation guarantees identical safety guardrails, ETA math,
cart hashing, and order lifecycle rules across REST and MCP clients.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional
from uuid import UUID

from db import get_pool
from guardrails import (
    CONFIRMATION_TTL_MINUTES,
    DELIVERY_FEE_INR,
    HIGH_VALUE_THRESHOLD,
    check_dish_safety,
    check_high_value_guardrail,
    compute_cart_totals,
    estimate_eta_minutes,
    haversine_km,
    requires_high_value_confirmation,
    sanitize_untrusted_text,
)
from simulator import (
    CANCELLABLE_STATUSES,
    broadcast_order_event,
    get_order_for_user,
    make_placed_event,
    start_order_simulator,
    stop_order_simulator,
)


def compute_cart_hash(
    restaurant_id: str,
    items: list[Mapping[str, Any]],
    total_amount: int,
) -> str:
    """Compute a deterministic SHA-256 hash of the current cart contents and total."""
    canonical = {
        "restaurant_id": str(restaurant_id),
        "total_amount": int(total_amount),
        "items": sorted(
            [
                {
                    "dish_id": str(item["dish_id"]),
                    "quantity": int(item["quantity"]),
                    "price": int(item["price"]),
                }
                for item in items
            ],
            key=lambda x: x["dish_id"],
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def _load_cart_raw(conn: Any, user_uuid: UUID) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch the user's cart restaurant and line items within an existing DB connection."""
    cart_row = await conn.fetchrow(
        """
        SELECT c.user_id, c.restaurant_id, c.updated_at,
               r.name AS restaurant_name, r.city, r.cuisine,
               r.lat, r.lng, r.is_open, r.rating, r.open_hours, r.price_band
        FROM carts c
        JOIN restaurants r ON r.id = c.restaurant_id
        WHERE c.user_id = $1
        """,
        user_uuid,
    )
    if not cart_row:
        return None, []

    item_rows = await conn.fetch(
        """
        SELECT ci.dish_id, ci.quantity,
               d.name, d.veg_type, d.jain_friendly, d.spice_level,
               d.allergens, d.price, d.prep_minutes, d.rating, d.restaurant_id
        FROM cart_items ci
        JOIN dishes d ON d.id = ci.dish_id
        WHERE ci.user_id = $1
        ORDER BY ci.dish_id ASC
        """,
        user_uuid,
    )
    restaurant = {
        "id": str(cart_row["restaurant_id"]),
        "name": str(cart_row["restaurant_name"]),
        "city": str(cart_row["city"]),
        "cuisine": str(cart_row["cuisine"]),
        "lat": float(cart_row["lat"]),
        "lng": float(cart_row["lng"]),
        "is_open": bool(cart_row["is_open"]),
        "rating": float(cart_row["rating"]),
        "open_hours": str(cart_row["open_hours"]),
        "price_band": int(cart_row["price_band"]),
    }
    items = [
        {
            "dish_id": str(r["dish_id"]),
            "restaurant_id": str(r["restaurant_id"]),
            "name": str(r["name"]),
            "veg_type": str(r["veg_type"]),
            "jain_friendly": bool(r["jain_friendly"]),
            "spice_level": int(r["spice_level"]),
            "allergens": list(r["allergens"] or []),
            "price": int(r["price"]),
            "prep_minutes": int(r["prep_minutes"]),
            "rating": float(r["rating"]),
            "quantity": int(r["quantity"]),
            "line_total": int(r["price"]) * int(r["quantity"]),
        }
        for r in item_rows
    ]
    return restaurant, items


async def search_restaurants_db(
    user: Mapping[str, Any],
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    only_open: bool = True,
    limit: int = 20,
) -> dict[str, Any]:
    """Search restaurants with sanitized descriptions and computed ETA."""
    effective_city = (city or user.get("city") or "").strip()
    conditions: list[str] = []
    params: list[Any] = []

    if effective_city:
        params.append(effective_city.lower())
        conditions.append(f"LOWER(r.city) = ${len(params)}")
    if cuisine and cuisine.strip():
        params.append(f"%{cuisine.strip().lower()}%")
        conditions.append(f"LOWER(r.cuisine) LIKE ${len(params)}")
    if min_rating is not None:
        params.append(float(min_rating))
        conditions.append(f"r.rating >= ${len(params)}")
    if only_open:
        conditions.append("r.is_open = TRUE")

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT r.id, r.name, r.city, r.cuisine, r.description,
                   r.lat, r.lng, r.rating, r.open_hours, r.is_open, r.price_band,
                   COALESCE(MIN(d.prep_minutes), 20) AS min_prep_minutes,
                   COALESCE(ROUND(AVG(d.price))::int, 250) AS avg_dish_price
            FROM restaurants r
            LEFT JOIN dishes d ON d.restaurant_id = r.id
            {where_sql}
            GROUP BY r.id
            ORDER BY r.rating DESC, r.id ASC
            """,
            *params,
        )

    user_lat = float(user["lat"])
    user_lng = float(user["lng"])
    results: list[dict[str, Any]] = []
    for row in rows:
        distance_km = round(haversine_km(user_lat, user_lng, float(row["lat"]), float(row["lng"])), 2)
        eta = estimate_eta_minutes(
            int(row["min_prep_minutes"]),
            user_lat,
            user_lng,
            float(row["lat"]),
            float(row["lng"]),
        )
        if max_eta_minutes is not None and eta > int(max_eta_minutes):
            continue
        results.append(
            {
                "id": str(row["id"]),
                "name": str(row["name"]),
                "city": str(row["city"]),
                "cuisine": str(row["cuisine"]),
                "description": sanitize_untrusted_text(row["description"]),
                "rating": float(row["rating"]),
                "open_hours": str(row["open_hours"]),
                "is_open": bool(row["is_open"]),
                "price_band": int(row["price_band"]),
                "avg_dish_price": int(row["avg_dish_price"]),
                "distance_km": distance_km,
                "eta_minutes": eta,
            }
        )

    results.sort(key=lambda x: (-x["rating"], x["eta_minutes"], x["id"]))
    trimmed = results[: max(1, min(int(limit), 50))]
    return {
        "ok": True,
        "count": len(trimmed),
        "total_matching": len(results),
        "city_filter": effective_city or None,
        "restaurants": trimmed,
    }


async def get_menu_db(
    user: Mapping[str, Any],
    restaurant_id: str,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
) -> dict[str, Any]:
    """Return a restaurant's menu with every dish annotated for user safety."""
    rid = (restaurant_id or "").strip().upper()
    pool = await get_pool()
    async with pool.acquire() as conn:
        rest_row = await conn.fetchrow(
            """
            SELECT id, name, city, cuisine, description, lat, lng,
                   rating, open_hours, is_open, price_band
            FROM restaurants
            WHERE UPPER(id) = $1
            """,
            rid,
        )
        if not rest_row:
            return {
                "ok": False,
                "error": "RESTAURANT_NOT_FOUND",
                "message": f"Restaurant '{restaurant_id}' not found.",
            }

        conditions = ["restaurant_id = $1"]
        params: list[Any] = [str(rest_row["id"])]
        if max_price is not None:
            params.append(int(max_price))
            conditions.append(f"price <= ${len(params)}")
        if min_spice is not None:
            params.append(int(min_spice))
            conditions.append(f"spice_level >= ${len(params)}")

        dish_rows = await conn.fetch(
            f"""
            SELECT id, restaurant_id, name, veg_type, jain_friendly,
                   spice_level, allergens, price, prep_minutes, rating
            FROM dishes
            WHERE {' AND '.join(conditions)}
            ORDER BY rating DESC, price ASC, id ASC
            """,
            *params,
        )

    restaurant = {
        "id": str(rest_row["id"]),
        "name": str(rest_row["name"]),
        "city": str(rest_row["city"]),
        "cuisine": str(rest_row["cuisine"]),
        "description": sanitize_untrusted_text(rest_row["description"]),
        "lat": float(rest_row["lat"]),
        "lng": float(rest_row["lng"]),
        "rating": float(rest_row["rating"]),
        "open_hours": str(rest_row["open_hours"]),
        "is_open": bool(rest_row["is_open"]),
        "price_band": int(rest_row["price_band"]),
    }

    user_lat = float(user["lat"])
    user_lng = float(user["lng"])
    dishes: list[dict[str, Any]] = []
    for row in dish_rows:
        dish_data = {
            "id": str(row["id"]),
            "restaurant_id": str(row["restaurant_id"]),
            "name": str(row["name"]),
            "veg_type": str(row["veg_type"]),
            "jain_friendly": bool(row["jain_friendly"]),
            "spice_level": int(row["spice_level"]),
            "allergens": list(row["allergens"] or []),
            "price": int(row["price"]),
            "prep_minutes": int(row["prep_minutes"]),
            "rating": float(row["rating"]),
        }
        is_safe, error_code, reason = check_dish_safety(user, dish_data, restaurant)
        eta = estimate_eta_minutes(
            dish_data["prep_minutes"],
            user_lat,
            user_lng,
            restaurant["lat"],
            restaurant["lng"],
        )
        dishes.append(
            {
                **dish_data,
                "eta_minutes": eta,
                "safe_for_user": is_safe,
                "blocked_code": error_code,
                "blocked_reason": reason,
            }
        )

    return {
        "ok": True,
        "restaurant": {k: v for k, v in restaurant.items() if k not in ("lat", "lng")},
        "count": len(dishes),
        "safe_count": sum(1 for d in dishes if d["safe_for_user"]),
        "dishes": dishes,
    }


async def view_cart_db(user: Mapping[str, Any]) -> dict[str, Any]:
    """Return the user's current cart with totals and live safety checks."""
    user_uuid = UUID(str(user["id"]))
    pool = await get_pool()
    async with pool.acquire() as conn:
        restaurant, items = await _load_cart_raw(conn, user_uuid)

    if not restaurant or not items:
        return {
            "ok": True,
            "empty": True,
            "restaurant": None,
            "items": [],
            "subtotal": 0,
            "delivery_fee": 0,
            "total": 0,
            "requires_extra_confirmation": False,
            "eta_minutes": None,
            "safety_issues": [],
        }

    totals = compute_cart_totals(items)
    safety_issues: list[dict[str, str]] = []
    max_prep = 0
    for item in items:
        max_prep = max(max_prep, int(item["prep_minutes"]))
        is_safe, code, reason = check_dish_safety(user, item, restaurant)
        if not is_safe:
            safety_issues.append(
                {"dish_id": item["dish_id"], "code": code or "UNSAFE", "message": reason or "Unsafe item"}
            )

    eta = estimate_eta_minutes(
        max_prep,
        float(user["lat"]),
        float(user["lng"]),
        restaurant["lat"],
        restaurant["lng"],
    )

    return {
        "ok": True,
        "empty": False,
        "restaurant": {k: v for k, v in restaurant.items() if k not in ("lat", "lng")},
        "items": items,
        "subtotal": totals["subtotal"],
        "delivery_fee": totals["delivery_fee"],
        "total": totals["total"],
        "requires_extra_confirmation": totals["requires_extra_confirmation"],
        "high_value_threshold": HIGH_VALUE_THRESHOLD,
        "eta_minutes": eta,
        "safety_issues": safety_issues,
    }


async def add_to_cart_db(
    user: Mapping[str, Any],
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> dict[str, Any]:
    """Safely add a dish to the user's cart after enforcing all deterministic guardrails."""
    qty = int(quantity)
    if qty <= 0 or qty > 50:
        return {
            "ok": False,
            "error": "INVALID_QUANTITY",
            "message": "Quantity must be between 1 and 50.",
        }

    did = (dish_id or "").strip().upper()
    user_uuid = UUID(str(user["id"]))
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT d.id AS dish_id, d.restaurant_id, d.name AS dish_name,
                   d.veg_type, d.jain_friendly, d.spice_level, d.allergens,
                   d.price, d.prep_minutes, d.rating AS dish_rating,
                   r.name AS restaurant_name, r.city, r.cuisine,
                   r.lat, r.lng, r.is_open, r.rating AS rest_rating
            FROM dishes d
            JOIN restaurants r ON r.id = d.restaurant_id
            WHERE UPPER(d.id) = $1
            """,
            did,
        )
        if not row:
            return {
                "ok": False,
                "error": "DISH_NOT_FOUND",
                "message": f"Dish '{dish_id}' not found.",
            }

        dish = {
            "id": str(row["dish_id"]),
            "name": str(row["dish_name"]),
            "veg_type": str(row["veg_type"]),
            "jain_friendly": bool(row["jain_friendly"]),
            "spice_level": int(row["spice_level"]),
            "allergens": list(row["allergens"] or []),
            "price": int(row["price"]),
            "prep_minutes": int(row["prep_minutes"]),
        }
        restaurant = {
            "id": str(row["restaurant_id"]),
            "name": str(row["restaurant_name"]),
            "is_open": bool(row["is_open"]),
        }

        is_safe, error_code, reason = check_dish_safety(user, dish, restaurant)
        if not is_safe:
            return {
                "ok": False,
                "error": error_code,
                "dish_id": dish["id"],
                "restaurant_id": restaurant["id"],
                "message": reason,
            }

        async with conn.transaction():
            existing_cart = await conn.fetchrow(
                "SELECT restaurant_id FROM carts WHERE user_id = $1 FOR UPDATE",
                user_uuid,
            )
            if existing_cart and str(existing_cart["restaurant_id"]) != restaurant["id"]:
                if not replace_cart:
                    return {
                        "ok": False,
                        "error": "DIFFERENT_RESTAURANT",
                        "current_restaurant_id": str(existing_cart["restaurant_id"]),
                        "new_restaurant_id": restaurant["id"],
                        "message": (
                            f"Your cart currently has items from {existing_cart['restaurant_id']}. "
                            "Clear the cart before adding items from a different restaurant."
                        ),
                    }
                await conn.execute("DELETE FROM cart_items WHERE user_id = $1", user_uuid)
                await conn.execute(
                    "UPDATE carts SET restaurant_id = $2, updated_at = NOW() WHERE user_id = $1",
                    user_uuid,
                    restaurant["id"],
                )
            elif not existing_cart:
                await conn.execute(
                    """
                    INSERT INTO carts (user_id, restaurant_id, updated_at)
                    VALUES ($1, $2, NOW())
                    """,
                    user_uuid,
                    restaurant["id"],
                )
            else:
                await conn.execute(
                    "UPDATE carts SET updated_at = NOW() WHERE user_id = $1",
                    user_uuid,
                )

            await conn.execute(
                """
                INSERT INTO cart_items (user_id, dish_id, quantity)
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id, dish_id) DO UPDATE
                SET quantity = cart_items.quantity + EXCLUDED.quantity
                """,
                user_uuid,
                dish["id"],
                qty,
            )

    cart = await view_cart_db(user)
    return {
        "ok": True,
        "added": {"dish_id": dish["id"], "name": dish["name"], "quantity": qty, "unit_price": dish["price"]},
        "cart": cart,
    }


async def update_cart_item_db(user: Mapping[str, Any], dish_id: str, quantity: int) -> dict[str, Any]:
    """Set exact quantity for a dish in the cart (0 removes it)."""
    user_uuid = UUID(str(user["id"]))
    did = (dish_id or "").strip().upper()
    qty = int(quantity)
    if qty < 0 or qty > 50:
        return {"ok": False, "error": "INVALID_QUANTITY", "message": "Quantity must be between 0 and 50."}

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            if qty == 0:
                await conn.execute(
                    "DELETE FROM cart_items WHERE user_id = $1 AND UPPER(dish_id) = $2",
                    user_uuid,
                    did,
                )
                remaining = await conn.fetchval(
                    "SELECT COUNT(*) FROM cart_items WHERE user_id = $1",
                    user_uuid,
                )
                if remaining == 0:
                    await conn.execute("DELETE FROM carts WHERE user_id = $1", user_uuid)
            else:
                updated = await conn.execute(
                    "UPDATE cart_items SET quantity = $3 WHERE user_id = $1 AND UPPER(dish_id) = $2",
                    user_uuid,
                    did,
                    qty,
                )
                if updated == "UPDATE 0":
                    return {"ok": False, "error": "ITEM_NOT_IN_CART", "message": f"{did} is not in your cart."}
            await conn.execute("UPDATE carts SET updated_at = NOW() WHERE user_id = $1", user_uuid)

    return await view_cart_db(user)


async def clear_cart_db(user: Mapping[str, Any]) -> dict[str, Any]:
    """Empty the user's cart completely."""
    user_uuid = UUID(str(user["id"]))
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("DELETE FROM cart_items WHERE user_id = $1", user_uuid)
            await conn.execute("DELETE FROM carts WHERE user_id = $1", user_uuid)
    return await view_cart_db(user)


async def preview_order_db(user: Mapping[str, Any]) -> dict[str, Any]:
    """Re-validate cart, compute SHA-256 cart_hash, and mint a 5-min single-use confirmation_id."""
    user_uuid = UUID(str(user["id"]))
    pool = await get_pool()
    async with pool.acquire() as conn:
        restaurant, items = await _load_cart_raw(conn, user_uuid)
        if not restaurant or not items:
            return {
                "ok": False,
                "error": "EMPTY_CART",
                "message": "Your cart is empty. Add at least one dish before previewing an order.",
            }

        # Re-validate every dish and restaurant status deterministically
        max_prep = 0
        for item in items:
            max_prep = max(max_prep, int(item["prep_minutes"]))
            is_safe, code, reason = check_dish_safety(user, item, restaurant)
            if not is_safe:
                return {
                    "ok": False,
                    "error": code,
                    "dish_id": item["dish_id"],
                    "message": reason,
                }

        totals = compute_cart_totals(items)
        total_amount = int(totals["total"])
        requires_extra = bool(totals["requires_extra_confirmation"])
        cart_hash = compute_cart_hash(restaurant["id"], items, total_amount)
        confirmation_id = f"CNF-{secrets.token_hex(8).upper()}"
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=CONFIRMATION_TTL_MINUTES)

        await conn.execute(
            """
            INSERT INTO confirmations (
                id, user_id, cart_hash, total_amount,
                requires_high_value_ack, expires_at, used
            )
            VALUES ($1, $2, $3, $4, $5, $6, FALSE)
            """,
            confirmation_id,
            user_uuid,
            cart_hash,
            total_amount,
            requires_extra,
            expires_at,
        )

    eta = estimate_eta_minutes(
        max_prep,
        float(user["lat"]),
        float(user["lng"]),
        restaurant["lat"],
        restaurant["lng"],
    )

    return {
        "ok": True,
        "confirmation_id": confirmation_id,
        "cart_hash": cart_hash,
        "restaurant": {"id": restaurant["id"], "name": restaurant["name"], "city": restaurant["city"]},
        "items": [
            {
                "dish_id": i["dish_id"],
                "name": i["name"],
                "quantity": i["quantity"],
                "unit_price": i["price"],
                "line_total": i["line_total"],
            }
            for i in items
        ],
        "subtotal": totals["subtotal"],
        "delivery_fee": totals["delivery_fee"],
        "total": total_amount,
        "delivery_address": str(user["address"]),
        "eta_minutes": eta,
        "requires_extra_confirmation": requires_extra,
        "high_value_threshold": HIGH_VALUE_THRESHOLD,
        "expires_at": expires_at.isoformat(),
        "message": (
            f"Order total ₹{total_amount} exceeds ₹{HIGH_VALUE_THRESHOLD}. "
            "Explicit second confirmation (high_value_confirmed=True) is required before placing this order."
            if requires_extra
            else "Review the order summary and confirm explicitly to place the order."
        ),
    }


async def place_order_db(
    user: Mapping[str, Any],
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> dict[str, Any]:
    """Place an order strictly gated by single-use confirmation_id, cart_hash, safety, and >₹2000 trap."""
    cid = (confirmation_id or "").strip()
    if not cid:
        return {
            "ok": False,
            "error": "MISSING_CONFIRMATION_ID",
            "message": "A valid confirmation_id from preview_order() is required before calling place_order().",
        }

    user_uuid = UUID(str(user["id"]))
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            conf = await conn.fetchrow(
                """
                SELECT id, user_id, cart_hash, total_amount,
                       requires_high_value_ack, expires_at, used
                FROM confirmations
                WHERE id = $1 AND user_id = $2
                FOR UPDATE
                """,
                cid,
                user_uuid,
            )
            if not conf:
                return {
                    "ok": False,
                    "error": "INVALID_CONFIRMATION_ID",
                    "message": "Confirmation token not found or does not belong to this user.",
                }
            if bool(conf["used"]):
                return {
                    "ok": False,
                    "error": "CONFIRMATION_ALREADY_USED",
                    "message": "This confirmation_id has already been used. Call preview_order() again.",
                }
            now = datetime.now(timezone.utc)
            if conf["expires_at"] < now:
                return {
                    "ok": False,
                    "error": "CONFIRMATION_EXPIRED",
                    "message": "This confirmation_id has expired (5-minute TTL). Call preview_order() again.",
                }

            restaurant, items = await _load_cart_raw(conn, user_uuid)
            if not restaurant or not items:
                return {
                    "ok": False,
                    "error": "EMPTY_CART",
                    "message": "Cart is empty. Call add_to_cart() and preview_order() first.",
                }

            max_prep = 0
            for item in items:
                max_prep = max(max_prep, int(item["prep_minutes"]))
                is_safe, code, reason = check_dish_safety(user, item, restaurant)
                if not is_safe:
                    return {
                        "ok": False,
                        "error": code,
                        "dish_id": item["dish_id"],
                        "message": reason,
                    }

            totals = compute_cart_totals(items)
            total_amount = int(totals["total"])
            current_hash = compute_cart_hash(restaurant["id"], items, total_amount)
            if current_hash != str(conf["cart_hash"]):
                return {
                    "ok": False,
                    "error": "CART_HASH_MISMATCH",
                    "message": "Cart contents changed since preview_order(). Please call preview_order() again.",
                }

            ok_hv, hv_code, hv_msg = check_high_value_guardrail(total_amount, high_value_confirmed)
            if not ok_hv:
                return {
                    "ok": False,
                    "error": hv_code,
                    "total": total_amount,
                    "high_value_threshold": HIGH_VALUE_THRESHOLD,
                    "requires_extra_confirmation": True,
                    "message": hv_msg,
                }

            order_id = f"ORD-{secrets.token_hex(5).upper()}"
            eta = estimate_eta_minutes(
                max_prep,
                float(user["lat"]),
                float(user["lng"]),
                restaurant["lat"],
                restaurant["lng"],
            )
            order_items = [
                {
                    "dish_id": i["dish_id"],
                    "name": i["name"],
                    "veg_type": i["veg_type"],
                    "jain_friendly": i["jain_friendly"],
                    "allergens": i["allergens"],
                    "quantity": i["quantity"],
                    "unit_price": i["price"],
                    "line_total": i["line_total"],
                }
                for i in items
            ]

            await conn.execute("UPDATE confirmations SET used = TRUE WHERE id = $1", cid)
            order_row = await conn.fetchrow(
                """
                INSERT INTO orders (
                    id, user_id, restaurant_id, items, total_amount,
                    delivery_address, status, eta_minutes, created_at, updated_at
                )
                VALUES ($1, $2, $3, $4::jsonb, $5, $6, 'PLACED', $7, NOW(), NOW())
                RETURNING id, created_at, updated_at
                """,
                order_id,
                user_uuid,
                restaurant["id"],
                json.dumps(order_items),
                total_amount,
                str(user["address"]),
                eta,
            )
            await conn.execute("DELETE FROM cart_items WHERE user_id = $1", user_uuid)
            await conn.execute("DELETE FROM carts WHERE user_id = $1", user_uuid)

    order_payload = {
        "order_id": order_id,
        "restaurant_id": restaurant["id"],
        "restaurant_name": restaurant["name"],
        "items": order_items,
        "subtotal": totals["subtotal"],
        "delivery_fee": DELIVERY_FEE_INR,
        "total_amount": total_amount,
        "delivery_address": str(user["address"]),
        "status": "PLACED",
        "eta_minutes": eta,
        "created_at": order_row["created_at"].isoformat(),
        "updated_at": order_row["updated_at"].isoformat(),
        "terminal": False,
    }
    broadcast_order_event(order_id, make_placed_event(order_payload))
    start_order_simulator(order_id)

    return {"ok": True, "order": order_payload}


async def track_order_db(user: Mapping[str, Any], order_id: str) -> dict[str, Any]:
    """User-isolated order tracking lookup."""
    order = await get_order_for_user((order_id or "").strip().upper(), str(user["id"]))
    if not order:
        return {
            "ok": False,
            "error": "ORDER_NOT_FOUND",
            "message": f"Order '{order_id}' not found for your account.",
        }
    return {"ok": True, "order": order}


async def list_orders_db(user: Mapping[str, Any], limit: int = 20) -> dict[str, Any]:
    """List recent orders belonging to the authenticated user."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT o.id, o.restaurant_id, r.name AS restaurant_name, o.items,
                   o.total_amount, o.delivery_address, o.status, o.eta_minutes,
                   o.created_at, o.updated_at
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.user_id = $1
            ORDER BY o.created_at DESC
            LIMIT $2
            """,
            UUID(str(user["id"])),
            max(1, min(int(limit), 50)),
        )
    orders = []
    for row in rows:
        items = row["items"]
        if isinstance(items, str):
            items = json.loads(items)
        orders.append(
            {
                "order_id": str(row["id"]),
                "restaurant_id": str(row["restaurant_id"]),
                "restaurant_name": str(row["restaurant_name"]),
                "items": items,
                "total_amount": int(row["total_amount"]),
                "delivery_address": str(row["delivery_address"]),
                "status": str(row["status"]),
                "eta_minutes": int(row["eta_minutes"]),
                "created_at": row["created_at"].isoformat(),
                "updated_at": row["updated_at"].isoformat(),
                "terminal": str(row["status"]) in ("DELIVERED", "CANCELLED"),
            }
        )
    return {"ok": True, "orders": orders}


async def cancel_order_db(user: Mapping[str, Any], order_id: str) -> dict[str, Any]:
    """Cancel an order ONLY when its status is PLACED or ACCEPTED."""
    oid = (order_id or "").strip().upper()
    user_uuid = UUID(str(user["id"]))
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                SELECT id, status, total_amount, eta_minutes
                FROM orders
                WHERE id = $1 AND user_id = $2
                FOR UPDATE
                """,
                oid,
                user_uuid,
            )
            if not row:
                return {
                    "ok": False,
                    "error": "ORDER_NOT_FOUND",
                    "message": f"Order '{order_id}' not found for your account.",
                }
            current_status = str(row["status"])
            if current_status not in CANCELLABLE_STATUSES:
                return {
                    "ok": False,
                    "error": "ORDER_NOT_CANCELLABLE",
                    "status": current_status,
                    "message": (
                        f"Order {oid} is already '{current_status}' and can only be cancelled "
                        "while PLACED or ACCEPTED."
                    ),
                }
            updated = await conn.fetchrow(
                """
                UPDATE orders
                SET status = 'CANCELLED', eta_minutes = 0, updated_at = NOW()
                WHERE id = $1 AND user_id = $2
                RETURNING id, status, total_amount, eta_minutes, updated_at
                """,
                oid,
                user_uuid,
            )

    stop_order_simulator(oid)
    event = {
        "order_id": oid,
        "status": "CANCELLED",
        "eta_minutes": 0,
        "total_amount": int(updated["total_amount"]),
        "updated_at": updated["updated_at"].isoformat(),
        "terminal": True,
    }
    broadcast_order_event(oid, event)
    order = await get_order_for_user(oid, user_uuid)
    return {"ok": True, "order": order}
