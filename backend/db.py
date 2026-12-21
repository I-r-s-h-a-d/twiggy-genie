"""Database connection pool and schema initialization for Twiggy Genie."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import asyncpg
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
SCHEMA_PATH = BASE_DIR / "schema.sql"

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BASE_DIR / ".env", override=False)

_pool: Optional[asyncpg.Pool] = None


def get_database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Set it in your environment or .env file."
        )
    # Normalize SQLAlchemy-style prefixes for raw asyncpg
    for prefix in ("postgresql+asyncpg://", "postgres://"):
        if url.startswith(prefix):
            url = "postgresql://" + url[len(prefix) :]
    return url


async def init_pool(min_size: int = 1, max_size: int = 10) -> asyncpg.Pool:
    """Create and cache the asyncpg connection pool."""
    global _pool
    if _pool is None:
        dsn = get_database_url()
        _pool = await asyncpg.create_pool(
            dsn=dsn,
            min_size=min_size,
            max_size=max_size,
            statement_cache_size=0,  # Safe with PgBouncer / Supabase / Neon poolers
        )
    return _pool


async def get_pool() -> asyncpg.Pool:
    """Return the active pool, initializing it if necessary."""
    if _pool is None:
        return await init_pool()
    return _pool


async def close_pool() -> None:
    """Close the global asyncpg pool if open."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def apply_schema(pool: Optional[asyncpg.Pool] = None) -> None:
    """Execute backend/schema.sql idempotently."""
    target_pool = pool or await get_pool()
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    async with target_pool.acquire() as conn:
        await conn.execute(sql)
