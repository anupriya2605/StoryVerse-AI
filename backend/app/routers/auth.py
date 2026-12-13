from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from ..config import ALLOW_DEV_RESET_TOKEN
from ..database import db_session, utc_now
from ..deps import create_access_token, get_current_user, serialize_user
from ..schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    ResetPasswordRequest,
    SignupRequest,
)
from ..utils.covers import save_uploaded_image

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest) -> dict:
    email = payload.email.strip().lower()
    username = payload.username.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    password_hash = bcrypt.hashpw(payload.password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    now = utc_now()

    with db_session() as conn:
        existing = conn.execute(
            "SELECT id, email, username FROM users WHERE email = ? OR username = ?",
            (email, username),
        ).fetchone()
        if existing:
            if existing["email"] == email:
                raise HTTPException(status_code=409, detail="An account with this email already exists.")
            raise HTTPException(status_code=409, detail="This username is already taken.")

        cur = conn.execute(
            """
            INSERT INTO users (
                email, username, display_name, password_hash, role, bio, avatar_url,
                preferred_language, preferred_genres, is_active, is_verified_author,
                profile_completed, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, '', '', ?, '[]', 1, 0, 0, ?, ?)
            """,
            (
                email,
                username,
                payload.display_name.strip(),
                password_hash,
                "member",
                payload.preferred_language,
                now,
                now,
            ),
        )
        user_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
            VALUES (?, 'system', 'Welcome to StoryVerse AI!', 'Complete your profile preferences to receive personalized story recommendations.', '/profile-setup', 0, ?)
            """,
            (user_id, now),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    user = serialize_user(row)
    token = create_access_token(user["id"], user["role"])
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.post("/login")
def login(payload: LoginRequest) -> dict:
    ident = payload.identifier.strip().lower()
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = ? OR LOWER(username) = ?",
            (ident, ident),
        ).fetchone()

    if not row or not bcrypt.checkpw(payload.password.encode("utf-8"), row["password_hash"].encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid email/username or password.")
    if not row["is_active"]:
        raise HTTPException(status_code=403, detail="Your account is suspended. Contact support.")

    user = serialize_user(row)
    token = create_access_token(user["id"], user["role"])
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest) -> dict:
    email = payload.email.strip().lower()
    neutral_msg = "If an account exists with that email, password reset instructions have been processed."
    with db_session() as conn:
        user = conn.execute("SELECT id, email FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        if not user:
            if ALLOW_DEV_RESET_TOKEN:
                return {
                    "message": "If an account exists with that email, a password reset code has been generated.",
                    "dev_reset_token": None,
                }
            return {"message": neutral_msg}

        token = secrets.token_hex(4).upper()
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(minutes=30)).isoformat()
        conn.execute(
            "INSERT INTO password_reset_tokens (user_id, token, expires_at, used, created_at) VALUES (?, ?, ?, 0, ?)",
            (user["id"], token, expires_at, now.isoformat()),
        )

    if ALLOW_DEV_RESET_TOKEN:
        return {
            "message": "Password reset verification code generated (valid for 30 minutes).",
            "dev_reset_token": token,
        }
    return {"message": neutral_msg}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest) -> dict:
    token = payload.token.strip().upper()
    with db_session() as conn:
        record = conn.execute(
            "SELECT * FROM password_reset_tokens WHERE token = ? AND used = 0 ORDER BY id DESC LIMIT 1",
            (token,),
        ).fetchone()
        if not record:
            raise HTTPException(status_code=400, detail="Invalid or already used reset code.")

        expires_at = datetime.fromisoformat(record["expires_at"])
        if datetime.now(timezone.utc) > expires_at:
            raise HTTPException(status_code=400, detail="Reset code has expired. Please request a new one.")

        new_hash = bcrypt.hashpw(payload.new_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        conn.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?", (new_hash, utc_now(), record["user_id"]))
        conn.execute("UPDATE password_reset_tokens SET used = 1 WHERE id = ?", (record["id"],))

    return {"message": "Password updated successfully. You can now log in."}


@router.get("/me")
def get_me(user: dict = Depends(get_current_user)) -> dict:
    return {"user": user}


@router.put("/profile")
def update_profile(payload: ProfileUpdateRequest, user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        current = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        display_name = payload.display_name.strip() if payload.display_name else current["display_name"]
        bio = payload.bio.strip() if payload.bio is not None else current["bio"]
        pref_lang = payload.preferred_language or current["preferred_language"]
        pref_genres = json.dumps(payload.preferred_genres) if payload.preferred_genres is not None else current["preferred_genres"]

        # Keep non-admin role as standard member unless managed by admin
        next_role = current["role"]
        conn.execute(
            """
            UPDATE users
            SET display_name = ?, bio = ?, preferred_language = ?, preferred_genres = ?,
                role = ?, profile_completed = 1, updated_at = ?
            WHERE id = ?
            """,
            (display_name, bio, pref_lang, pref_genres, next_role, utc_now(), user["id"]),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()

    updated_user = serialize_user(updated)
    token = create_access_token(updated_user["id"], updated_user["role"])
    return {"user": updated_user, "access_token": token}


@router.post("/avatar")
async def upload_avatar(file: UploadFile = File(...), user: dict = Depends(get_current_user)) -> dict:
    raw = await file.read()
    try:
        avatar_url = save_uploaded_image(raw, file.filename or "avatar.png", kind="avatars")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with db_session() as conn:
        conn.execute(
            "UPDATE users SET avatar_url = ?, updated_at = ? WHERE id = ?",
            (avatar_url, utc_now(), user["id"]),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()

    return {"avatar_url": avatar_url, "user": serialize_user(updated)}
