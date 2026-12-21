"""Authentication, password hashing, JWT helpers, and city centroids for Twiggy Genie."""

from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status

from db import get_pool

JWT_SECRET = os.getenv("JWT_SECRET", "").strip() or "twiggy-genie-dev-secret-change-in-prod"
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256").strip() or "HS256"
JWT_EXPIRE_HOURS = int(os.getenv("JWT_EXPIRE_HOURS", "24"))

VALID_DIETS = frozenset({"veg", "jain", "eggetarian", "nonveg"})

# Exact centroids computed from data/restaurants.json (R001-R120)
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.96801, 77.58710),
    "bangalore": (12.96801, 77.58710),
    "chennai": (13.06893, 80.27467),
    "delhi": (28.62248, 77.21457),
    "new delhi": (28.62248, 77.21457),
    "hyderabad": (17.38923, 78.48036),
    "mumbai": (19.05897, 72.87822),
    "pune": (18.51159, 73.87447),
}

DEFAULT_CENTROID = (12.96801, 77.58710)  # Bengaluru fallback


def get_city_centroid(city: str) -> tuple[float, float]:
    """Return (lat, lng) centroid for a given city name."""
    key = (city or "").strip().lower()
    return CITY_CENTROIDS.get(key, DEFAULT_CENTROID)


def normalize_city(city: str) -> str:
    """Normalize city name casing for consistent matching."""
    cleaned = (city or "").strip()
    lower = cleaned.lower()
    if lower in ("bangalore", "bengaluru"):
        return "Bengaluru"
    if lower in ("new delhi", "delhi"):
        return "Delhi"
    canonical = {
        "chennai": "Chennai",
        "hyderabad": "Hyderabad",
        "mumbai": "Mumbai",
        "pune": "Pune",
    }
    return canonical.get(lower, cleaned or "Bengaluru")


def normalize_allergens(allergens: Optional[list[str]]) -> list[str]:
    """Lowercase, strip, deduplicate allergens while preserving order."""
    if not allergens:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for item in allergens:
        cleaned = str(item).strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against its bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(
    user_id: str | UUID,
    email: str,
    is_eval: bool = False,
    expires_hours: Optional[int] = None,
) -> str:
    """Create a signed JWT usable for REST API and MCP Bearer auth."""
    now = datetime.now(timezone.utc)
    ttl_hours = expires_hours if expires_hours is not None else JWT_EXPIRE_HOURS
    payload = {
        "sub": str(user_id),
        "email": email,
        "is_eval": bool(is_eval),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=ttl_hours)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT. Raises ValueError on invalid or expired token."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError(f"Invalid token: {exc}") from exc

    sub = payload.get("sub")
    if not sub:
        raise ValueError("Token missing subject claim")
    # Ensure sub is a valid UUID string
    try:
        UUID(str(sub))
    except ValueError as exc:
        raise ValueError("Token subject is not a valid UUID") from exc
    return payload


def extract_bearer_token(authorization_header: Optional[str]) -> str:
    """Extract raw Bearer token from an Authorization header value."""
    if not authorization_header:
        raise ValueError("Missing Authorization header")
    parts = authorization_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise ValueError("Authorization header must be 'Bearer <token>'")
    return parts[1].strip()


def serialize_user_row(row: Any) -> dict[str, Any]:
    """Convert an asyncpg user record into a safe JSON-serializable profile dict."""
    return {
        "id": str(row["id"]),
        "email": row["email"],
        "diet": row["diet"],
        "allergens": list(row["allergens"] or []),
        "city": row["city"],
        "address": row["address"],
        "lat": float(row["lat"]),
        "lng": float(row["lng"]),
        "default_budget": int(row["default_budget"]),
        "is_eval": bool(row["is_eval"]),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
    }


async def get_user_by_id(user_id: str | UUID) -> Optional[dict[str, Any]]:
    """Load a user profile dict from PostgreSQL by UUID."""
    pool = await get_pool()
    uid = UUID(str(user_id))
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, email, diet, allergens, city, address, lat, lng,
                   default_budget, is_eval, created_at
            FROM users
            WHERE id = $1
            """,
            uid,
        )
    if not row:
        return None
    return serialize_user_row(row)


async def get_user_from_token(token: str) -> dict[str, Any]:
    """Verify JWT and return the corresponding user dict from PostgreSQL."""
    payload = decode_access_token(token)
    user = await get_user_by_id(payload["sub"])
    if not user:
        raise ValueError("User for token does not exist")
    return user


async def get_current_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency extracting and authenticating the Bearer token user."""
    auth_header = request.headers.get("Authorization")
    try:
        token = extract_bearer_token(auth_header)
        return await get_user_from_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def generate_eval_email() -> str:
    """Generate a unique synthetic email for isolated eval users."""
    return f"eval-{secrets.token_hex(8)}@eval.twiggy-genie.local"


def generate_eval_password_hash() -> str:
    """Generate a random unguessable password hash for eval users."""
    return hash_password(secrets.token_urlsafe(24))
