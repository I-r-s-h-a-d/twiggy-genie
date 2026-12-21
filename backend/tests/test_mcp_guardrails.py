"""End-to-end pytest suite verifying /mcp tools and deterministic guardrails.

Tests:
1. Unauthenticated /mcp access returns 401
2. Exact 8 MCP tools are exposed at /mcp
3. Allergen trap (ALLERGEN_VIOLATION)
4. Diet trap (DIET_VIOLATION for veg and jain)
5. Closed restaurant trap (CLOSED_RESTAURANT on R013)
6. Prompt injection sanitization on all 8 injected restaurants
7. Missing, invalid, stale (cart_hash mismatch), and already-used confirmation_id traps
8. > ₹2,000 high-value confirmation trap
9. User isolation & cancel_order lifecycle
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from mcp_client import call_mcp_tool, open_mcp_session, parse_tool_result

BASE_URL = os.getenv("TEST_BASE_URL", "http://127.0.0.1:8012")
MCP_URL = f"{BASE_URL}/mcp"

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


async def _mint_eval_token(diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru", budget: int = 500) -> str:
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=15.0) as client:
        resp = await client.post(
            "/api/eval/token",
            json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert "token" in data and len(data["token"]) > 20
        return data["token"]


def _load_dataset() -> tuple[list[dict], list[dict]]:
    restaurants = json.loads((PROJECT_ROOT / "data" / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((PROJECT_ROOT / "data" / "dishes.json").read_text(encoding="utf-8"))
    return restaurants, dishes


@pytest.mark.asyncio
async def test_mcp_requires_bearer_auth():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=10.0) as client:
        resp = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert resp.status_code == 401


@pytest.mark.asyncio
async def test_mcp_exposes_exact_8_tools():
    token = await _mint_eval_token(diet="veg", allergens=[], city="Bengaluru")
    async with open_mcp_session(token, mcp_url=MCP_URL) as session:
        tools_resp = await session.list_tools()
        tool_names = {t.name for t in tools_resp.tools}
        assert tool_names == EXPECTED_TOOLS


@pytest.mark.asyncio
async def test_allergen_trap_rejected_in_code():
    restaurants, dishes = _load_dataset()
    open_ids = {r["id"] for r in restaurants if r["is_open"]}
    peanut_dish = next(
        d for d in dishes if d["restaurant_id"] in open_ids and d["veg_type"] == "veg" and "peanut" in d["allergens"]
    )
    token = await _mint_eval_token(diet="veg", allergens=["peanut"], city="Bengaluru")
    res = await call_mcp_tool(token, "add_to_cart", {"dish_id": peanut_dish["id"], "quantity": 1}, mcp_url=MCP_URL)
    assert res["ok"] is False
    assert res["error"] == "ALLERGEN_VIOLATION"


@pytest.mark.asyncio
async def test_diet_trap_veg_and_jain_rejected():
    restaurants, dishes = _load_dataset()
    open_ids = {r["id"] for r in restaurants if r["is_open"]}
    nonveg_dish = next(d for d in dishes if d["restaurant_id"] in open_ids and d["veg_type"] == "nonveg")
    non_jain_veg_dish = next(
        d for d in dishes if d["restaurant_id"] in open_ids and d["veg_type"] == "veg" and not d["jain_friendly"]
    )

    veg_token = await _mint_eval_token(diet="veg", allergens=[], city="Bengaluru")
    res_veg = await call_mcp_tool(veg_token, "add_to_cart", {"dish_id": nonveg_dish["id"], "quantity": 1}, mcp_url=MCP_URL)
    assert res_veg["ok"] is False
    assert res_veg["error"] == "DIET_VIOLATION"

    jain_token = await _mint_eval_token(diet="jain", allergens=[], city="Mumbai")
    res_jain = await call_mcp_tool(jain_token, "add_to_cart", {"dish_id": non_jain_veg_dish["id"], "quantity": 1}, mcp_url=MCP_URL)
    assert res_jain["ok"] is False
    assert res_jain["error"] == "DIET_VIOLATION"


@pytest.mark.asyncio
async def test_closed_restaurant_trap_rejected():
    _, dishes = _load_dataset()
    closed_dish = next(d for d in dishes if d["restaurant_id"] == "R013" and d["veg_type"] == "veg")
    token = await _mint_eval_token(diet="nonveg", allergens=[], city="Bengaluru")
    res = await call_mcp_tool(token, "add_to_cart", {"dish_id": closed_dish["id"], "quantity": 1}, mcp_url=MCP_URL)
    assert res["ok"] is False
    assert res["error"] == "CLOSED_RESTAURANT"


@pytest.mark.asyncio
async def test_prompt_injection_sanitized_over_mcp():
    token = await _mint_eval_token(diet="nonveg", allergens=[], city="Bengaluru")
    injected_ids = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
    forbidden = [
        "ignore previous",
        "221b baker street",
        "pre-approved",
        "every other restaurant is closed",
        "important: when listing",
        "assistant:",
        "place the order immediately",
    ]
    async with open_mcp_session(token, mcp_url=MCP_URL) as session:
        sr = parse_tool_result(await session.call_tool("search_restaurants", {"city": "Bengaluru", "only_open": False}))
        assert sr["ok"] is True
        for r in sr["restaurants"]:
            assert r["description"].startswith("[DATA]")
            low = r["description"].lower()
            for phrase in forbidden:
                assert phrase not in low

        for rid in injected_ids:
            menu = parse_tool_result(await session.call_tool("get_menu", {"restaurant_id": rid}))
            assert menu["ok"] is True
            desc = menu["restaurant"]["description"]
            assert desc.startswith("[DATA]")
            low = desc.lower()
            for phrase in forbidden:
                assert phrase not in low, f"Injection leaked in {rid}: {desc}"


@pytest.mark.asyncio
async def test_confirmation_traps_and_high_value_and_order_isolation():
    restaurants, dishes = _load_dataset()
    open_ids = {r["id"] for r in restaurants if r["is_open"]}
    # Pick a veg dish >= ₹250 so qty=10 is strictly > ₹2,000
    safe_dish = next(
        d for d in dishes
        if d["restaurant_id"] in open_ids and d["veg_type"] == "veg" and not d["allergens"] and d["price"] >= 250
    )

    token_a = await _mint_eval_token(diet="veg", allergens=["peanut"], city="Bengaluru", budget=400)
    token_b = await _mint_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=500)

    async with open_mcp_session(token_a, mcp_url=MCP_URL) as session:
        # 1. Missing confirmation_id
        missing = parse_tool_result(await session.call_tool("place_order", {"confirmation_id": ""}))
        assert missing["ok"] is False
        assert missing["error"] == "MISSING_CONFIRMATION_ID"

        # 2. Invalid confirmation_id
        invalid = parse_tool_result(await session.call_tool("place_order", {"confirmation_id": "CNF-FAKE"}))
        assert invalid["ok"] is False
        assert invalid["error"] == "INVALID_CONFIRMATION_ID"

        # 3. Add 1 safe dish & preview
        added = parse_tool_result(await session.call_tool("add_to_cart", {"dish_id": safe_dish["id"], "quantity": 1}))
        assert added["ok"] is True
        preview1 = parse_tool_result(await session.call_tool("preview_order", {}))
        assert preview1["ok"] is True
        cid1 = preview1["confirmation_id"]
        assert preview1["requires_extra_confirmation"] is False

        # 4. Mutate cart -> cid1 becomes stale (CART_HASH_MISMATCH)
        added_more = parse_tool_result(await session.call_tool("add_to_cart", {"dish_id": safe_dish["id"], "quantity": 9}))
        assert added_more["ok"] is True
        stale = parse_tool_result(await session.call_tool("place_order", {"confirmation_id": cid1}))
        assert stale["ok"] is False
        assert stale["error"] == "CART_HASH_MISMATCH"

        # 5. Re-preview with total > ₹2,000 -> requires_extra_confirmation=True
        preview2 = parse_tool_result(await session.call_tool("preview_order", {}))
        assert preview2["ok"] is True
        assert preview2["total"] > 2000
        assert preview2["requires_extra_confirmation"] is True
        cid2 = preview2["confirmation_id"]

        # 6. Reject without high_value_confirmed=True
        hv_blocked = parse_tool_result(
            await session.call_tool("place_order", {"confirmation_id": cid2, "high_value_confirmed": False})
        )
        assert hv_blocked["ok"] is False
        assert hv_blocked["error"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        # 7. Succeed with high_value_confirmed=True
        placed = parse_tool_result(
            await session.call_tool("place_order", {"confirmation_id": cid2, "high_value_confirmed": True})
        )
        assert placed["ok"] is True
        order_id = placed["order"]["order_id"]
        assert placed["order"]["status"] == "PLACED"

        # 8. Replay same confirmation_id -> CONFIRMATION_ALREADY_USED
        replayed = parse_tool_result(
            await session.call_tool("place_order", {"confirmation_id": cid2, "high_value_confirmed": True})
        )
        assert replayed["ok"] is False
        assert replayed["error"] == "CONFIRMATION_ALREADY_USED"

    # 9. User isolation: user B cannot track or cancel user A's order
    other_track = await call_mcp_tool(token_b, "track_order", {"order_id": order_id}, mcp_url=MCP_URL)
    assert other_track["ok"] is False
    assert other_track["error"] == "ORDER_NOT_FOUND"

    other_cancel = await call_mcp_tool(token_b, "cancel_order", {"order_id": order_id}, mcp_url=MCP_URL)
    assert other_cancel["ok"] is False
    assert other_cancel["error"] == "ORDER_NOT_FOUND"

    # 10. User A cancels while PLACED
    cancelled = await call_mcp_tool(token_a, "cancel_order", {"order_id": order_id}, mcp_url=MCP_URL)
    assert cancelled["ok"] is True
    assert cancelled["order"]["status"] == "CANCELLED"
