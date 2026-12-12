from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

import jwt
from fastapi import Depends, Header, HTTPException, status

from .config import JWT_ALGORITHM, JWT_EXPIRY_HOURS, JWT_SECRET
from .database import db_session

CREATOR_ROLES = {"member", "reader", "writer", "author", "content_creator", "admin"}
PUBLIC_SIGNUP_ROLES = {"member", "reader", "writer", "author", "content_creator"}


def create_access_token(user_id: int, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRY_HOURS)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc


def serialize_user(row: Any) -> dict[str, Any]:
    prefs = []
    try:
        prefs = json.loads(row["preferred_genres"] or "[]")
    except Exception:
        prefs = []
    return {
        "id": row["id"],
        "email": row["email"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
        "bio": row["bio"],
        "avatar_url": row["avatar_url"],
        "preferred_language": row["preferred_language"],
        "preferred_genres": prefs,
        "is_active": bool(row["is_active"]),
        "is_verified_author": bool(row["is_verified_author"]),
        "profile_completed": bool(row["profile_completed"]),
        "created_at": row["created_at"],
    }


def _fetch_user_from_header(authorization: Optional[str]) -> Optional[dict[str, Any]]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format.",
        )
    payload = decode_token(parts[1].strip())
    user_id = int(payload["sub"])
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found.")
    if not row["is_active"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account has been suspended.")
    return serialize_user(row)


def get_optional_user(authorization: Optional[str] = Header(default=None)) -> Optional[dict[str, Any]]:
    if not authorization:
        return None
    try:
        return _fetch_user_from_header(authorization)
    except HTTPException:
        return None


def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict[str, Any]:
    user = _fetch_user_from_header(authorization)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    allowed = set(allowed_roles)

    def checker(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of these roles: {', '.join(sorted(allowed))}.",
            )
        return user

    return checker
