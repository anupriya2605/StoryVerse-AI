from __future__ import annotations

import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..database import db_session, utc_now
from ..deps import require_roles

router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])


class AdminUserUpdate(BaseModel):
    role: Optional[Literal["member", "reader", "writer", "author", "content_creator", "admin"]] = None
    is_active: Optional[bool] = None
    is_verified_author: Optional[bool] = None


class AdminStoryUpdate(BaseModel):
    status: Optional[Literal["draft", "published", "archived"]] = None
    is_featured: Optional[bool] = None


class AdminGenreCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str = Field(default="", max_length=300)
    accent_color: str = Field(default="#7C3AED", max_length=24)
    icon: str = Field(default="book", max_length=32)


class AdminGenreUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    accent_color: Optional[str] = None
    is_active: Optional[bool] = None


class AdminReportResolve(BaseModel):
    status: Literal["pending", "reviewed", "resolved", "dismissed"]
    admin_note: str = ""
    hide_target: bool = False


class AdminFeedbackUpdate(BaseModel):
    status: Literal["open", "reviewed"]


@router.get("/overview")
def admin_overview(admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        totals = {
            "total_users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "total_authors": conn.execute("SELECT COUNT(DISTINCT author_id) FROM stories WHERE status = 'published'").fetchone()[0],
            "published_stories": conn.execute("SELECT COUNT(*) FROM stories WHERE status = 'published'").fetchone()[0],
            "draft_stories": conn.execute("SELECT COUNT(*) FROM stories WHERE status = 'draft'").fetchone()[0],
            "ai_generated_stories": conn.execute("SELECT COUNT(*) FROM stories WHERE is_ai_generated = 1").fetchone()[0],
            "total_chapters": conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0],
            "total_views": conn.execute("SELECT COALESCE(SUM(views_count), 0) FROM stories").fetchone()[0],
            "total_likes": conn.execute("SELECT COALESCE(SUM(likes_count), 0) FROM stories").fetchone()[0],
            "total_reviews": conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0],
            "total_comments": conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0],
            "audio_sessions": conn.execute("SELECT COUNT(*) FROM audio_history").fetchone()[0],
            "pending_reports": conn.execute("SELECT COUNT(*) FROM reports WHERE status = 'pending'").fetchone()[0],
            "open_feedback": conn.execute("SELECT COUNT(*) FROM platform_feedback WHERE status = 'open'").fetchone()[0],
        }

        by_language = [
            {"language": r["language"], "count": r["cnt"], "views": r["views"]}
            for r in conn.execute(
                "SELECT language, COUNT(*) AS cnt, COALESCE(SUM(views_count), 0) AS views FROM stories GROUP BY language ORDER BY cnt DESC"
            ).fetchall()
        ]

        by_genre = [
            {"genre": r["genre"], "count": r["cnt"], "views": r["views"]}
            for r in conn.execute(
                "SELECT genre, COUNT(*) AS cnt, COALESCE(SUM(views_count), 0) AS views FROM stories GROUP BY genre ORDER BY cnt DESC LIMIT 12"
            ).fetchall()
        ]

        by_role = [
            {"role": r["role"], "count": r["cnt"]}
            for r in conn.execute("SELECT role, COUNT(*) AS cnt FROM users GROUP BY role ORDER BY cnt DESC").fetchall()
        ]

    return {
        "totals": totals,
        "by_language": by_language,
        "by_genre": by_genre,
        "by_role": by_role,
    }


@router.get("/users")
def admin_list_users(admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT u.*,
                   (SELECT COUNT(*) FROM stories s WHERE s.author_id = u.id AND s.status = 'published') AS published_count,
                   (SELECT COUNT(*) FROM stories s WHERE s.author_id = u.id) AS total_stories
            FROM users u
            ORDER BY u.created_at DESC
            """
        ).fetchall()
    return {
        "users": [
            {
                "id": r["id"],
                "email": r["email"],
                "username": r["username"],
                "display_name": r["display_name"],
                "role": r["role"],
                "preferred_language": r["preferred_language"],
                "is_active": bool(r["is_active"]),
                "is_verified_author": bool(r["is_verified_author"]),
                "published_count": r["published_count"],
                "total_stories": r["total_stories"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


@router.patch("/users/{user_id}")
def admin_update_user(user_id: int, payload: AdminUserUpdate, admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")
        role = payload.role if payload.role is not None else row["role"]
        is_active = (1 if payload.is_active else 0) if payload.is_active is not None else row["is_active"]
        verified = (1 if payload.is_verified_author else 0) if payload.is_verified_author is not None else row["is_verified_author"]
        conn.execute(
            "UPDATE users SET role = ?, is_active = ?, is_verified_author = ?, updated_at = ? WHERE id = ?",
            (role, is_active, verified, utc_now(), user_id),
        )
    return {"ok": True}


@router.get("/stories")
def admin_list_stories(ai_only: Optional[bool] = None, admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        sql = """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username
            FROM stories s
            JOIN users u ON u.id = s.author_id
        """
        if ai_only is True:
            sql += " WHERE s.is_ai_generated = 1"
        sql += " ORDER BY s.created_at DESC"
        rows = conn.execute(sql).fetchall()

    return {
        "stories": [
            {
                "id": r["id"],
                "title": r["title"],
                "author_id": r["author_id"],
                "author_name": r["author_name"],
                "genre": r["genre"],
                "language": r["language"],
                "status": r["status"],
                "is_featured": bool(r["is_featured"]),
                "is_ai_generated": bool(r["is_ai_generated"]),
                "views_count": r["views_count"],
                "likes_count": r["likes_count"],
                "avg_rating": round(float(r["avg_rating"] or 0.0), 2),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


@router.patch("/stories/{story_id}")
def admin_update_story(story_id: int, payload: AdminStoryUpdate, admin: dict = Depends(require_roles("admin"))) -> dict:
    from .stories import _collect_story_genres, _enforce_genre_publish_limit

    with db_session() as conn:
        row = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Story not found.")
        status_val = payload.status if payload.status is not None else row["status"]
        if status_val == "published" and row["status"] != "published":
            import json
            try:
                sec = (json.loads(row["ai_metadata"] or "{}")).get("secondary_genres") or []
            except Exception:
                sec = []
            _enforce_genre_publish_limit(
                conn,
                genres_to_check=_collect_story_genres(row["genre"], sec),
                title=row["title"],
                language=row["language"],
                user=admin,
                exclude_story_id=story_id,
            )
        featured = (1 if payload.is_featured else 0) if payload.is_featured is not None else row["is_featured"]
        pub_at = row["published_at"] or (utc_now() if status_val == "published" else None)
        conn.execute(
            "UPDATE stories SET status = ?, is_featured = ?, published_at = ?, updated_at = ? WHERE id = ?",
            (status_val, featured, pub_at, utc_now(), story_id),
        )
    return {"ok": True}


@router.get("/genres")
def admin_list_genres(admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT g.*, (SELECT COUNT(*) FROM stories s WHERE s.genre = g.name) AS story_count
            FROM genres g ORDER BY g.sort_order ASC, g.name ASC
            """
        ).fetchall()
    return {
        "genres": [
            {
                "id": r["id"],
                "name": r["name"],
                "slug": r["slug"],
                "description": r["description"],
                "accent_color": r["accent_color"],
                "icon": r["icon"],
                "is_active": bool(r["is_active"]),
                "story_count": r["story_count"],
            }
            for r in rows
        ]
    }


@router.post("/genres")
def admin_create_genre(payload: AdminGenreCreate, admin: dict = Depends(require_roles("admin"))) -> dict:
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in payload.name.strip()).strip("-")
    with db_session() as conn:
        exists = conn.execute("SELECT id FROM genres WHERE LOWER(name) = ? OR slug = ?", (payload.name.strip().lower(), slug)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="Genre already exists.")
        sort_order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM genres").fetchone()[0]
        cur = conn.execute(
            "INSERT INTO genres (name, slug, description, accent_color, icon, is_active, sort_order) VALUES (?, ?, ?, ?, ?, 1, ?)",
            (payload.name.strip(), slug, payload.description.strip(), payload.accent_color, payload.icon, sort_order),
        )
        gid = cur.lastrowid
    return {"id": gid, "name": payload.name.strip(), "slug": slug}


@router.patch("/genres/{genre_id}")
def admin_update_genre(genre_id: int, payload: AdminGenreUpdate, admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM genres WHERE id = ?", (genre_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Genre not found.")
        name = payload.name.strip() if payload.name else row["name"]
        desc = payload.description.strip() if payload.description is not None else row["description"]
        color = payload.accent_color if payload.accent_color else row["accent_color"]
        active = (1 if payload.is_active else 0) if payload.is_active is not None else row["is_active"]
        conn.execute(
            "UPDATE genres SET name = ?, description = ?, accent_color = ?, is_active = ? WHERE id = ?",
            (name, desc, color, active, genre_id),
        )
    return {"ok": True}


@router.get("/reports")
def admin_list_reports(admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT r.*, u.display_name AS reporter_name, u.username AS reporter_username
            FROM reports r
            JOIN users u ON u.id = r.reporter_id
            ORDER BY CASE WHEN r.status = 'pending' THEN 0 ELSE 1 END, r.created_at DESC
            """
        ).fetchall()
    return {
        "reports": [
            {
                "id": r["id"],
                "reporter_id": r["reporter_id"],
                "reporter_name": r["reporter_name"],
                "target_type": r["target_type"],
                "target_id": r["target_id"],
                "reason": r["reason"],
                "details": r["details"],
                "status": r["status"],
                "admin_note": r["admin_note"],
                "created_at": r["created_at"],
                "resolved_at": r["resolved_at"],
            }
            for r in rows
        ]
    }


@router.patch("/reports/{report_id}")
def admin_resolve_report(report_id: int, payload: AdminReportResolve, admin: dict = Depends(require_roles("admin"))) -> dict:
    now = utc_now()
    with db_session() as conn:
        rep = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if not rep:
            raise HTTPException(status_code=404, detail="Report not found.")

        conn.execute(
            "UPDATE reports SET status = ?, admin_note = ?, resolved_at = ? WHERE id = ?",
            (payload.status, payload.admin_note.strip(), now, report_id),
        )

        if payload.hide_target:
            if rep["target_type"] == "story":
                conn.execute("UPDATE stories SET status = 'archived', updated_at = ? WHERE id = ?", (now, rep["target_id"]))
            elif rep["target_type"] == "comment":
                conn.execute("UPDATE comments SET is_hidden = 1 WHERE id = ?", (rep["target_id"],))
            elif rep["target_type"] == "user":
                conn.execute("UPDATE users SET is_active = 0, updated_at = ? WHERE id = ?", (now, rep["target_id"]))

    return {"ok": True}


@router.get("/feedback")
def admin_list_feedback(admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT f.*, u.display_name AS user_name, s.title AS story_title
            FROM platform_feedback f
            LEFT JOIN users u ON u.id = f.user_id
            LEFT JOIN stories s ON s.id = f.story_id
            ORDER BY f.created_at DESC
            """
        ).fetchall()
    return {
        "feedback": [
            {
                "id": r["id"],
                "user_name": r["user_name"] or "Guest Reader",
                "story_id": r["story_id"],
                "story_title": r["story_title"],
                "category": r["category"],
                "rating": r["rating"],
                "message": r["message"],
                "status": r["status"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


@router.patch("/feedback/{feedback_id}")
def admin_update_feedback(feedback_id: int, payload: AdminFeedbackUpdate, admin: dict = Depends(require_roles("admin"))) -> dict:
    with db_session() as conn:
        conn.execute("UPDATE platform_feedback SET status = ? WHERE id = ?", (payload.status, feedback_id))
    return {"ok": True}
