"""Async background order-status simulator and SSE subscriber hub."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from db import get_pool

STATUS_SEQUENCE: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})

SIMULATOR_INTERVAL_SECONDS = float(os.getenv("SIMULATOR_INTERVAL_SECONDS", "15"))

# Active simulator tasks keyed by order_id
_active_tasks: dict[str, asyncio.Task[None]] = {}
# SSE queues keyed by order_id
_subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}


def subscribe(order_id: str) -> asyncio.Queue[dict[str, Any]]:
    """Register an SSE subscriber queue for an order_id."""
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
    _subscribers.setdefault(order_id, []).append(queue)
    return queue


def unsubscribe(order_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
    """Remove an SSE subscriber queue for an order_id."""
    queues = _subscribers.get(order_id)
    if not queues:
        return
    try:
        queues.remove(queue)
    except ValueError:
        pass
    if not queues:
        _subscribers.pop(order_id, None)


def broadcast_order_event(order_id: str, payload: dict[str, Any]) -> None:
    """Push an order status update to all live SSE subscribers."""
    queues = _subscribers.get(order_id)
    if not queues:
        return
    for queue in list(queues):
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
                queue.put_nowait(payload)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass


async def _run_order_progression(order_id: str, interval_seconds: float) -> None:
    """Advance an order through PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
    try:
        while True:
            await asyncio.sleep(interval_seconds)
            pool = await get_pool()
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT id, user_id, status, eta_minutes, total_amount, updated_at
                    FROM orders
                    WHERE id = $1
                    """,
                    order_id,
                )
                if not row:
                    return
                current_status = str(row["status"])
                if current_status in ("CANCELLED", "DELIVERED"):
                    return
                try:
                    idx = STATUS_SEQUENCE.index(current_status)
                except ValueError:
                    return
                if idx >= len(STATUS_SEQUENCE) - 1:
                    return

                next_status = STATUS_SEQUENCE[idx + 1]
                remaining_steps = len(STATUS_SEQUENCE) - 1 - (idx + 1)
                new_eta = 0 if next_status == "DELIVERED" else max(
                    1, int(round(int(row["eta_minutes"]) * (remaining_steps / max(1, len(STATUS_SEQUENCE) - 1 - idx))))
                )

                updated = await conn.fetchrow(
                    """
                    UPDATE orders
                    SET status = $2, eta_minutes = $3, updated_at = NOW()
                    WHERE id = $1 AND status = $4
                    RETURNING id, status, eta_minutes, total_amount, updated_at
                    """,
                    order_id,
                    next_status,
                    new_eta,
                    current_status,
                )

            if not updated:
                # Status changed concurrently (e.g., cancelled)
                return

            event = {
                "order_id": str(updated["id"]),
                "status": str(updated["status"]),
                "eta_minutes": int(updated["eta_minutes"]),
                "total_amount": int(updated["total_amount"]),
                "updated_at": updated["updated_at"].isoformat(),
                "terminal": str(updated["status"]) in ("DELIVERED", "CANCELLED"),
            }
            broadcast_order_event(order_id, event)
            if event["terminal"]:
                return
    except asyncio.CancelledError:
        return
    finally:
        _active_tasks.pop(order_id, None)


def start_order_simulator(
    order_id: str,
    interval_seconds: Optional[float] = None,
) -> Optional[asyncio.Task[None]]:
    """Start the background status progression task for a newly placed order."""
    if order_id in _active_tasks and not _active_tasks[order_id].done():
        return _active_tasks[order_id]
    interval = SIMULATOR_INTERVAL_SECONDS if interval_seconds is None else interval_seconds
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None
    task = loop.create_task(_run_order_progression(order_id, interval), name=f"sim-{order_id}")
    _active_tasks[order_id] = task
    return task


def stop_order_simulator(order_id: str) -> None:
    """Cancel a running simulator task (e.g., after order cancellation)."""
    task = _active_tasks.pop(order_id, None)
    if task and not task.done():
        task.cancel()


async def resume_pending_orders() -> int:
    """Restart simulator tasks for any non-terminal orders on server startup."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id FROM orders
            WHERE status NOT IN ('DELIVERED', 'CANCELLED')
            """
        )
    count = 0
    for row in rows:
        start_order_simulator(str(row["id"]))
        count += 1
    return count


async def shutdown_simulators() -> None:
    """Gracefully cancel all active simulator tasks on server shutdown."""
    tasks = list(_active_tasks.values())
    _active_tasks.clear()
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


async def get_order_for_user(order_id: str, user_id: str | UUID) -> Optional[dict[str, Any]]:
    """Fetch a single order owned by user_id."""
    import json

    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT o.id, o.user_id, o.restaurant_id, r.name AS restaurant_name,
                   o.items, o.total_amount, o.delivery_address, o.status,
                   o.eta_minutes, o.created_at, o.updated_at
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.id = $1 AND o.user_id = $2
            """,
            order_id,
            UUID(str(user_id)),
        )
    if not row:
        return None
    items = row["items"]
    if isinstance(items, str):
        items = json.loads(items)
    return {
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


def make_placed_event(order: dict[str, Any]) -> dict[str, Any]:
    """Build initial SSE payload for a newly placed order."""
    return {
        "order_id": order["order_id"],
        "status": order["status"],
        "eta_minutes": order["eta_minutes"],
        "total_amount": order["total_amount"],
        "updated_at": order.get("updated_at") or datetime.now(timezone.utc).isoformat(),
        "terminal": False,
    }
