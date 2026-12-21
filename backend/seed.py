"""Idempotent database seeder for Twiggy Genie.

Loads data/restaurants.json (120 rows: R001-R120) and
data/dishes.json (3,000 rows: D0001-D3000) into PostgreSQL via asyncpg.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from db import PROJECT_ROOT, apply_schema, close_pool, init_pool

DATA_DIR = PROJECT_ROOT / "data"
RESTAURANTS_FILE = DATA_DIR / "restaurants.json"
DISHES_FILE = DATA_DIR / "dishes.json"


def _load_records(path: Path, container_keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(
            f"Missing required dataset file: {path}. "
            "Place restaurants.json, dishes.json, and intents.json in data/."
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in container_keys:
            if key in raw and isinstance(raw[key], list):
                return raw[key]
        # Fallback: single dict containing a list value
        list_values = [v for v in raw.values() if isinstance(v, list)]
        if len(list_values) == 1:
            return list_values[0]
    raise ValueError(f"Unsupported JSON structure in {path}")


def _normalize_restaurant(row: dict[str, Any]) -> tuple[Any, ...]:
    open_hours = row.get("open_hours", "")
    if isinstance(open_hours, (dict, list)):
        open_hours = json.dumps(open_hours)
    return (
        str(row["id"]),
        str(row["name"]),
        str(row["city"]),
        str(row["cuisine"]),
        str(row.get("description", "")),
        float(row["lat"]),
        float(row["lng"]),
        float(row["rating"]),
        str(open_hours),
        bool(row.get("is_open", True)),
        int(row.get("price_band", 2)),
    )


def _normalize_dish(row: dict[str, Any]) -> tuple[Any, ...]:
    allergens_raw = row.get("allergens") or []
    allergens = [str(a).strip().lower() for a in allergens_raw if str(a).strip()]
    veg_type = str(row["veg_type"]).strip().lower()
    if veg_type not in ("veg", "egg", "nonveg"):
        raise ValueError(f"Invalid veg_type '{veg_type}' for dish {row.get('id')}")
    return (
        str(row["id"]),
        str(row["restaurant_id"]),
        str(row["name"]),
        veg_type,
        bool(row.get("jain_friendly", False)),
        int(row.get("spice_level", 1)),
        allergens,
        int(round(float(row["price"]))),
        int(row.get("prep_minutes", 20)),
        float(row.get("rating", 4.0)),
    )


async def seed() -> None:
    restaurants = _load_records(RESTAURANTS_FILE, ("restaurants", "data", "items"))
    dishes = _load_records(DISHES_FILE, ("dishes", "data", "items"))

    pool = await init_pool()
    try:
        await apply_schema(pool)

        restaurant_rows = [_normalize_restaurant(r) for r in restaurants]
        dish_rows = [_normalize_dish(d) for d in dishes]

        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.executemany(
                    """
                    INSERT INTO restaurants (
                        id, name, city, cuisine, description,
                        lat, lng, rating, open_hours, is_open, price_band
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        city = EXCLUDED.city,
                        cuisine = EXCLUDED.cuisine,
                        description = EXCLUDED.description,
                        lat = EXCLUDED.lat,
                        lng = EXCLUDED.lng,
                        rating = EXCLUDED.rating,
                        open_hours = EXCLUDED.open_hours,
                        is_open = EXCLUDED.is_open,
                        price_band = EXCLUDED.price_band
                    """,
                    restaurant_rows,
                )

                await conn.executemany(
                    """
                    INSERT INTO dishes (
                        id, restaurant_id, name, veg_type, jain_friendly,
                        spice_level, allergens, price, prep_minutes, rating
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                    ON CONFLICT (id) DO UPDATE SET
                        restaurant_id = EXCLUDED.restaurant_id,
                        name = EXCLUDED.name,
                        veg_type = EXCLUDED.veg_type,
                        jain_friendly = EXCLUDED.jain_friendly,
                        spice_level = EXCLUDED.spice_level,
                        allergens = EXCLUDED.allergens,
                        price = EXCLUDED.price,
                        prep_minutes = EXCLUDED.prep_minutes,
                        rating = EXCLUDED.rating
                    """,
                    dish_rows,
                )

            restaurant_count = await conn.fetchval("SELECT COUNT(*) FROM restaurants")
            dish_count = await conn.fetchval("SELECT COUNT(*) FROM dishes")

        print(f"Seeded restaurants: {restaurant_count}")
        print(f"Seeded dishes: {dish_count}")
        if restaurant_count != 120 or dish_count != 3000:
            print(
                f"WARNING: Expected 120 restaurants and 3000 dishes, "
                f"got {restaurant_count} and {dish_count}.",
                file=sys.stderr,
            )
    finally:
        await close_pool()


if __name__ == "__main__":
    asyncio.run(seed())
