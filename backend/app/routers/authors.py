from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from ..database import db_session, utc_now
from ..deps import CREATOR_ROLES, get_current_user, get_optional_user, require_roles
from ..schemas import CollectionCreateRequest

router = APIRouter(prefix="/api/authors", tags=["Authors"])


def _serialize_story_brief(row) -> dict:
    return {
        "id": row["id"],
        "author_id": row["author_id"],
        "author_name": row["author_name"],
        "author_username": row["author_username"],
        "author_avatar": row["author_avatar"],
        "title": row["title"],
        "slug": row["slug"],
        "description": row["description"],
        "genre": row["genre"],
        "language": row["language"],
        "cover_url": row["cover_url"],
        "tags": json.loads(row["tags"] or "[]"),
        "status": row["status"],
        "is_featured": bool(row["is_featured"]),
        "is_ai_generated": bool(row["is_ai_generated"]),
        "translation_group_id": row["translation_group_id"] if "translation_group_id" in row.keys() and row["translation_group_id"] else f"grp-{row['id']}",
        "source_story_id": row["source_story_id"] if "source_story_id" in row.keys() else None,
        "original_language": row["original_language"] if "original_language" in row.keys() and row["original_language"] else row["language"],
        "reading_time_minutes": row["reading_time_minutes"],
        "views_count": row["views_count"],
        "likes_count": row["likes_count"],
        "bookmarks_count": row["bookmarks_count"],
        "comments_count": row["comments_count"],
        "avg_rating": round(float(row["avg_rating"] or 0.0), 2),
        "ratings_count": row["ratings_count"],
        "published_at": row["published_at"],
        "created_at": row["created_at"],
    }


@router.get("")
def list_authors(q: str = "", limit: int = 20, current_user: Optional[dict] = Depends(get_optional_user)) -> dict:
    with db_session() as conn:
        params: list = []
        where = "WHERE u.is_active = 1 AND (u.role IN ('writer', 'author', 'content_creator', 'admin') OR EXISTS (SELECT 1 FROM stories s2 WHERE s2.author_id = u.id AND s2.status = 'published'))"
        if q.strip():
            where += " AND (LOWER(u.display_name) LIKE ? OR LOWER(u.username) LIKE ? OR LOWER(u.bio) LIKE ?)"
            term = f"%{q.strip().lower()}%"
            params.extend([term, term, term])

        rows = conn.execute(
            f"""
            SELECT
                u.id, u.username, u.display_name, u.role, u.bio, u.avatar_url,
                u.preferred_language, u.is_verified_author, u.created_at,
                (SELECT COUNT(*) FROM stories s WHERE s.author_id = u.id AND s.status = 'published') AS published_stories_count,
                (SELECT COUNT(*) FROM follows f WHERE f.author_id = u.id) AS followers_count,
                (SELECT COALESCE(SUM(s.views_count), 0) FROM stories s WHERE s.author_id = u.id AND s.status = 'published') AS total_views
            FROM users u
            {where}
            ORDER BY published_stories_count DESC, followers_count DESC, u.created_at DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()

        followed_ids: set[int] = set()
        if current_user:
            frows = conn.execute("SELECT author_id FROM follows WHERE follower_id = ?", (current_user["id"],)).fetchall()
            followed_ids = {r["author_id"] for r in frows}

    authors = [
        {
            "id": r["id"],
            "username": r["username"],
            "display_name": r["display_name"],
            "role": r["role"],
            "bio": r["bio"],
            "avatar_url": r["avatar_url"],
            "preferred_language": r["preferred_language"],
            "is_verified_author": bool(r["is_verified_author"]),
            "published_stories_count": r["published_stories_count"],
            "followers_count": r["followers_count"],
            "total_views": r["total_views"],
            "is_following": r["id"] in followed_ids,
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return {"authors": authors}


@router.get("/{author_id}")
def get_author_profile(
    author_id: int,
    language: Optional[str] = None,
    current_user: Optional[dict] = Depends(get_optional_user),
) -> dict:
    with db_session() as conn:
        user_row = conn.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (author_id,)).fetchone()
        if not user_row:
            raise HTTPException(status_code=404, detail="Author not found.")

        followers_count = conn.execute("SELECT COUNT(*) FROM follows WHERE author_id = ?", (author_id,)).fetchone()[0]
        following_count = conn.execute("SELECT COUNT(*) FROM follows WHERE follower_id = ?", (author_id,)).fetchone()[0]
        is_following = False
        if current_user:
            is_following = (
                conn.execute(
                    "SELECT 1 FROM follows WHERE follower_id = ? AND author_id = ?",
                    (current_user["id"], author_id),
                ).fetchone()
                is not None
            )

        base_select = """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar
            FROM stories s
            JOIN users u ON u.id = s.author_id
        """
        lang_clause = ""
        lang_params: list = [author_id]
        if language and language.strip().lower() != "all":
            lang_clause = " AND LOWER(s.language) = ?"
            lang_params.append(language.strip().lower())

        popular_rows = conn.execute(
            base_select + f" WHERE s.author_id = ? AND s.status = 'published'{lang_clause} ORDER BY s.likes_count DESC, s.views_count DESC LIMIT 10",
            lang_params,
        ).fetchall()
        recent_rows = conn.execute(
            base_select + f" WHERE s.author_id = ? AND s.status = 'published'{lang_clause} ORDER BY COALESCE(s.published_at, s.created_at) DESC LIMIT 10",
            lang_params,
        ).fetchall()

        all_pub_stats = conn.execute(
            """
            SELECT COUNT(*) AS cnt, COALESCE(SUM(views_count), 0) AS views, COALESCE(SUM(likes_count), 0) AS likes
            FROM stories WHERE author_id = ? AND status = 'published'
            """,
            (author_id,),
        ).fetchone()

        other_language_originals: list = []
        if language and language.strip().lower() != "all":
            req_lang = language.strip().lower()
            other_language_originals = conn.execute(
                base_select
                + """
                WHERE s.author_id = ? AND s.status = 'published'
                  AND LOWER(s.language) != ?
                  AND NOT EXISTS (
                      SELECT 1 FROM stories s2
                      WHERE s2.translation_group_id = s.translation_group_id
                        AND s2.status = 'published'
                        AND LOWER(s2.language) = ?
                  )
                  AND s.source_story_id IS NULL
                ORDER BY COALESCE(s.published_at, s.created_at) DESC
                LIMIT 12
                """,
                (author_id, req_lang, req_lang),
            ).fetchall()

        # Collections
        collection_rows = conn.execute(
            "SELECT * FROM collections WHERE author_id = ? ORDER BY created_at DESC",
            (author_id,),
        ).fetchall()
        collections = []
        for col in collection_rows:
            col_sql = (
                base_select
                + """
                JOIN collection_stories cs ON cs.story_id = s.id
                WHERE cs.collection_id = ? AND s.status = 'published'
                """
                + (" AND LOWER(s.language) = ?" if language and language.strip().lower() != "all" else "")
                + " ORDER BY cs.sort_order ASC"
            )
            col_params = [col["id"]] + ([language.strip().lower()] if language and language.strip().lower() != "all" else [])
            col_stories = conn.execute(col_sql, col_params).fetchall()
            collections.append(
                {
                    "id": col["id"],
                    "title": col["title"],
                    "description": col["description"],
                    "created_at": col["created_at"],
                    "stories": [_serialize_story_brief(sr) for sr in col_stories],
                }
            )

        # Author Activity
        activity = []
        for r in recent_rows[:5]:
            activity.append(
                {
                    "type": "story_published",
                    "title": f"Published \"{r['title']}\"",
                    "subtitle": f"{r['genre']} · {r['language'].upper()}",
                    "story_id": r["id"],
                    "timestamp": r["published_at"] or r["created_at"],
                }
            )
        review_rows = conn.execute(
            """
            SELECT rv.created_at, rv.rating, s.id AS story_id, s.title AS story_title, u.display_name AS reviewer_name
            FROM reviews rv
            JOIN stories s ON s.id = rv.story_id
            JOIN users u ON u.id = rv.user_id
            WHERE s.author_id = ?
            ORDER BY rv.created_at DESC
            LIMIT 5
            """,
            (author_id,),
        ).fetchall()
        for rv in review_rows:
            activity.append(
                {
                    "type": "review_received",
                    "title": f"{rv['reviewer_name']} rated \"{rv['story_title']}\" {rv['rating']}★",
                    "subtitle": "Reader review",
                    "story_id": rv["story_id"],
                    "timestamp": rv["created_at"],
                }
            )
        activity.sort(key=lambda item: item["timestamp"], reverse=True)

    return {
        "author": {
            "id": user_row["id"],
            "username": user_row["username"],
            "display_name": user_row["display_name"],
            "role": user_row["role"],
            "bio": user_row["bio"],
            "avatar_url": user_row["avatar_url"],
            "preferred_language": user_row["preferred_language"],
            "is_verified_author": bool(user_row["is_verified_author"]),
            "total_published_stories": all_pub_stats["cnt"],
            "total_views": all_pub_stats["views"],
            "total_likes": all_pub_stats["likes"],
            "total_followers": followers_count,
            "total_following": following_count,
            "is_following": is_following,
            "created_at": user_row["created_at"],
        },
        "collections": collections,
        "popular_stories": [_serialize_story_brief(r) for r in popular_rows],
        "recent_stories": [_serialize_story_brief(r) for r in recent_rows],
        "other_language_originals": [_serialize_story_brief(r) for r in other_language_originals],
        "activity": activity[:10],
    }


@router.post("/{author_id}/follow")
def toggle_follow(author_id: int, current_user: dict = Depends(get_current_user)) -> dict:
    if author_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="You cannot follow your own profile.")

    with db_session() as conn:
        target = conn.execute("SELECT id, display_name FROM users WHERE id = ? AND is_active = 1", (author_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Author not found.")

        existing = conn.execute(
            "SELECT 1 FROM follows WHERE follower_id = ? AND author_id = ?",
            (current_user["id"], author_id),
        ).fetchone()

        if existing:
            conn.execute(
                "DELETE FROM follows WHERE follower_id = ? AND author_id = ?",
                (current_user["id"], author_id),
            )
            following = False
        else:
            now = utc_now()
            conn.execute(
                "INSERT INTO follows (follower_id, author_id, created_at) VALUES (?, ?, ?)",
                (current_user["id"], author_id, now),
            )
            conn.execute(
                """
                INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
                VALUES (?, 'follow', 'New follower!', ?, ?, 0, ?)
                """,
                (
                    author_id,
                    f"{current_user['display_name']} started following your stories.",
                    f"/authors/{current_user['id']}",
                    now,
                ),
            )
            following = True

        followers_count = conn.execute("SELECT COUNT(*) FROM follows WHERE author_id = ?", (author_id,)).fetchone()[0]

    return {"is_following": following, "followers_count": followers_count}


@router.post("/collections")
def create_collection(
    payload: CollectionCreateRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    now = utc_now()
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO collections (author_id, title, description, cover_url, created_at) VALUES (?, ?, ?, '', ?)",
            (user["id"], payload.title.strip(), payload.description.strip(), now),
        )
        col_id = cur.lastrowid
        row = conn.execute("SELECT * FROM collections WHERE id = ?", (col_id,)).fetchone()
    return {
        "collection": {
            "id": row["id"],
            "title": row["title"],
            "description": row["description"],
            "created_at": row["created_at"],
            "stories": [],
        }
    }


@router.post("/collections/{collection_id}/stories/{story_id}")
def toggle_story_in_collection(
    collection_id: int,
    story_id: int,
    user: dict = Depends(get_current_user),
) -> dict:
    with db_session() as conn:
        col = conn.execute("SELECT * FROM collections WHERE id = ?", (collection_id,)).fetchone()
        if not col:
            raise HTTPException(status_code=404, detail="Collection not found.")
        if col["author_id"] != user["id"] and user["role"] != "admin":
            raise HTTPException(status_code=403, detail="You can only modify your own collections.")

        story = conn.execute("SELECT id, author_id FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")

        existing = conn.execute(
            "SELECT 1 FROM collection_stories WHERE collection_id = ? AND story_id = ?",
            (collection_id, story_id),
        ).fetchone()
        if existing:
            conn.execute(
                "DELETE FROM collection_stories WHERE collection_id = ? AND story_id = ?",
                (collection_id, story_id),
            )
            added = False
        else:
            count = conn.execute("SELECT COUNT(*) FROM collection_stories WHERE collection_id = ?", (collection_id,)).fetchone()[0]
            conn.execute(
                "INSERT INTO collection_stories (collection_id, story_id, sort_order) VALUES (?, ?, ?)",
                (collection_id, story_id, count + 1),
            )
            added = True

    return {"added": added, "collection_id": collection_id, "story_id": story_id}
