"""Twiggy Genie FastAPI application.

Exposes:
- Auth & required eval token contract (/api/auth/*, /api/me, /api/eval/token)
- Commerce REST API (/api/restaurants, /api/cart, /api/orders, SSE /api/orders/{id}/stream)
- Streaming Genie Agent endpoint (/api/chat) [mounted when agent.py is imported]
- Remote MCP Server over Streamable HTTP (/mcp) [mounted when mcp_server.py is imported]
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Any, Literal, Optional

import asyncpg
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field

from agent import clear_conversation, stream_agent_chat
from auth import (
    create_access_token,
    extract_bearer_token,
    generate_eval_email,
    generate_eval_password_hash,
    get_city_centroid,
    get_current_user,
    hash_password,
    normalize_allergens,
    normalize_city,
    serialize_user_row,
    verify_password,
)
from commerce import (
    add_to_cart_db,
    cancel_order_db,
    clear_cart_db,
    get_menu_db,
    list_orders_db,
    place_order_db,
    preview_order_db,
    search_restaurants_db,
    track_order_db,
    update_cart_item_db,
    view_cart_db,
)
from db import apply_schema, close_pool, get_pool, init_pool
from mcp_server import create_mcp_http_app, mcp_server
from simulator import (
    get_order_for_user,
    resume_pending_orders,
    shutdown_simulators,
    subscribe,
    unsubscribe,
)

DietLiteral = Literal["veg", "jain", "eggetarian", "nonveg"]


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    diet: DietLiteral = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru", min_length=1, max_length=80)
    address: str = Field(default="City Centre", min_length=1, max_length=250)
    default_budget: int = Field(default=500, gt=0, le=100000)
    lat: Optional[float] = None
    lng: Optional[float] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    diet: DietLiteral = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru", min_length=1, max_length=80)
    budget: int = Field(default=500, gt=0, le=100000)


class CartItemAddRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class CartItemUpdateRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=128)
    high_value_confirmed: bool = False


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: Optional[str] = Field(default=None, max_length=128)


# ---------------------------------------------------------------------------
# Lifespan & App Initialization
# ---------------------------------------------------------------------------

mcp_http_app = create_mcp_http_app()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    pool = await init_pool()
    await apply_schema(pool)
    await resume_pending_orders()
    async with mcp_server.session_manager.run():
        yield
    await shutdown_simulators()
    await close_pool()


app = FastAPI(
    title="Twiggy Genie API",
    version="1.0.0",
    description="MCP-powered food ordering platform with deterministic safety guardrails.",
    lifespan=lifespan,
)

raw_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
)
allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "service": "twiggy-genie"}


# ---------------------------------------------------------------------------
# Phase 2: Auth & Required Eval Token Contract (M1)
# ---------------------------------------------------------------------------


@app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest) -> dict[str, Any]:
    email = payload.email.strip().lower()
    city = normalize_city(payload.city)
    allergens = normalize_allergens(payload.allergens)
    c_lat, c_lng = get_city_centroid(city)
    lat = float(payload.lat) if payload.lat is not None else c_lat
    lng = float(payload.lng) if payload.lng is not None else c_lng
    password_hash = hash_password(payload.password)

    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO users (
                    email, password_hash, diet, allergens, city,
                    address, lat, lng, default_budget, is_eval
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, FALSE)
                RETURNING id, email, diet, allergens, city, address, lat, lng,
                          default_budget, is_eval, created_at
                """,
                email,
                password_hash,
                payload.diet,
                allergens,
                city,
                payload.address.strip(),
                lat,
                lng,
                int(payload.default_budget),
            )
    except asyncpg.UniqueViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc

    user = serialize_user_row(row)
    token = create_access_token(user["id"], user["email"], is_eval=False)
    return {"token": token, "user": user}


@app.post("/api/auth/login")
async def login(payload: LoginRequest) -> dict[str, Any]:
    email = payload.email.strip().lower()
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, email, password_hash, diet, allergens, city, address,
                   lat, lng, default_budget, is_eval, created_at
            FROM users
            WHERE email = $1
            """,
            email,
        )
    if not row or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    user = serialize_user_row(row)
    token = create_access_token(user["id"], user["email"], is_eval=bool(user["is_eval"]))
    return {"token": token, "user": user}


@app.get("/api/me")
async def me(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {"user": current_user}


@app.post("/api/eval/token")
async def eval_token(payload: EvalTokenRequest) -> dict[str, Any]:
    """Required evaluator contract.

    Creates a fresh isolated eval user at the requested city's centroid and returns
    a Bearer JWT usable directly against both REST endpoints and /mcp.
    """
    city = normalize_city(payload.city)
    allergens = normalize_allergens(payload.allergens)
    lat, lng = get_city_centroid(city)
    email = generate_eval_email()
    password_hash = generate_eval_password_hash()
    address = f"Eval Delivery Point, {city}"

    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO users (
                email, password_hash, diet, allergens, city,
                address, lat, lng, default_budget, is_eval
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, TRUE)
            RETURNING id, email, diet, allergens, city, address, lat, lng,
                      default_budget, is_eval, created_at
            """,
            email,
            password_hash,
            payload.diet,
            allergens,
            city,
            address,
            lat,
            lng,
            int(payload.budget),
        )

    user = serialize_user_row(row)
    token = create_access_token(user["id"], user["email"], is_eval=True)
    return {"token": token}


# ---------------------------------------------------------------------------
# Phase 4: Commerce REST API (M2)
# ---------------------------------------------------------------------------


@app.get("/api/restaurants")
async def list_restaurants(
    city: Optional[str] = Query(default=None),
    cuisine: Optional[str] = Query(default=None),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    max_eta_minutes: Optional[int] = Query(default=None, ge=1, le=240),
    only_open: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=50),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await search_restaurants_db(
        current_user,
        city=city,
        cuisine=cuisine,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        only_open=only_open,
        limit=limit,
    )


@app.get("/api/restaurants/{restaurant_id}/menu")
async def restaurant_menu(
    restaurant_id: str,
    max_price: Optional[int] = Query(default=None, ge=0),
    min_spice: Optional[int] = Query(default=None, ge=0, le=5),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    result = await get_menu_db(
        current_user,
        restaurant_id=restaurant_id,
        max_price=max_price,
        min_spice=min_spice,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result)
    return result


@app.get("/api/cart")
async def get_cart(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return await view_cart_db(current_user)


@app.post("/api/cart/items")
async def add_cart_item(
    payload: CartItemAddRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    result = await add_to_cart_db(
        current_user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        replace_cart=payload.replace_cart,
    )
    if not result.get("ok"):
        code = result.get("error")
        http_status = (
            status.HTTP_404_NOT_FOUND
            if code == "DISH_NOT_FOUND"
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=http_status, detail=result)
    return result


@app.patch("/api/cart/items/{dish_id}")
async def patch_cart_item(
    dish_id: str,
    payload: CartItemUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    result = await update_cart_item_db(current_user, dish_id=dish_id, quantity=payload.quantity)
    if not result.get("ok"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result)
    return result


@app.delete("/api/cart/items/{dish_id}")
async def delete_cart_item(
    dish_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await update_cart_item_db(current_user, dish_id=dish_id, quantity=0)


@app.delete("/api/cart")
async def empty_cart(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return await clear_cart_db(current_user)


@app.post("/api/orders/preview")
async def preview_order(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    result = await preview_order_db(current_user)
    if not result.get("ok"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result)
    return result


@app.post("/api/orders")
async def create_order(
    payload: PlaceOrderRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    result = await place_order_db(
        current_user,
        confirmation_id=payload.confirmation_id,
        high_value_confirmed=payload.high_value_confirmed,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result)
    return result


@app.get("/api/orders")
async def list_orders(
    limit: int = Query(default=20, ge=1, le=50),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await list_orders_db(current_user, limit=limit)


@app.get("/api/orders/{order_id}")
async def get_order(
    order_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    result = await track_order_db(current_user, order_id=order_id)
    if not result.get("ok"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result)
    return result


@app.post("/api/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    result = await cancel_order_db(current_user, order_id=order_id)
    if not result.get("ok"):
        code = result.get("error")
        http_status = (
            status.HTTP_404_NOT_FOUND
            if code == "ORDER_NOT_FOUND"
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=http_status, detail=result)
    return result


@app.get("/api/orders/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    """Server-Sent Events endpoint pushing live order status transitions."""
    oid = order_id.strip().upper()
    initial = await get_order_for_user(oid, current_user["id"])
    if not initial:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"ok": False, "error": "ORDER_NOT_FOUND", "message": "Order not found."},
        )

    async def event_generator():
        queue = subscribe(oid)
        try:
            init_payload = {
                "order_id": initial["order_id"],
                "status": initial["status"],
                "eta_minutes": initial["eta_minutes"],
                "total_amount": initial["total_amount"],
                "updated_at": initial["updated_at"],
                "terminal": initial["terminal"],
            }
            yield f"event: status\ndata: {json.dumps(init_payload)}\n\n"
            if initial["terminal"]:
                return

            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"event: status\ndata: {json.dumps(event)}\n\n"
                    if event.get("terminal"):
                        break
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            unsubscribe(oid, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# Phase 6: Streaming Genie Agent Chat Endpoint (M4 / G1)
# ---------------------------------------------------------------------------


@app.post("/api/chat")
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    token = extract_bearer_token(request.headers.get("Authorization"))
    base_url = str(request.base_url).rstrip("/")
    mcp_url = os.getenv("MCP_BASE_URL", "").strip() or f"{base_url}/mcp"

    return StreamingResponse(
        stream_agent_chat(
            user=current_user,
            token=token,
            message=payload.message,
            thread_id=payload.thread_id,
            mcp_url=mcp_url,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.delete("/api/chat/{thread_id}")
async def reset_chat(
    thread_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    clear_conversation(str(current_user["id"]), thread_id)
    return {"ok": True, "thread_id": thread_id}


# ---------------------------------------------------------------------------
# Phase 5: Mount Remote MCP Server at /mcp (must remain last)
# ---------------------------------------------------------------------------

app.mount("/", mcp_http_app)
