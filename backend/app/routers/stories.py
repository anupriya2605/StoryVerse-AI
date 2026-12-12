from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from ..database import db_session, utc_now
from ..deps import get_current_user, get_optional_user
from ..schemas import (
    ChapterPayload,
    CommentRequest,
    FeedbackRequest,
    ReadingProgressRequest,
    ReportRequest,
    ReviewRequest,
    StoryCreateRequest,
    StoryTranslateRequest,
    StoryUpdateRequest,
)
from ..services.ai_engine import AIProviderError, translate_chapter_bundle, translate_story_metadata
from ..services.recommendations import get_personalized_recommendations, semantic_search_scores
from ..utils.covers import get_genre_cover_url, save_story_image, save_uploaded_image
from ..utils.sanitizer import (
    extract_image_refs,
    html_to_plain_paragraphs,
    plain_text_to_html,
    sanitize_story_html,
    sanitize_story_json_str,
)

router = APIRouter(prefix="/api", tags=["Stories & Discovery"])


def _slugify(text: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in text)
    parts = [p for p in cleaned.split("-") if p]
    return ("-".join(parts) or "story")[:52]


def _serialize_story(row: Any, include_user_state: Optional[dict] = None, conn: Any = None) -> dict[str, Any]:
    ai_meta = {}
    try:
        ai_meta = json.loads(row["ai_metadata"] or "{}")
    except Exception:
        ai_meta = {}

    tags = []
    try:
        tags = json.loads(row["tags"] or "[]")
    except Exception:
        tags = []

    data: dict[str, Any] = {
        "id": row["id"],
        "author_id": row["author_id"],
        "author_name": row["author_name"] if "author_name" in row.keys() else "",
        "author_username": row["author_username"] if "author_username" in row.keys() else "",
        "author_avatar": row["author_avatar"] if "author_avatar" in row.keys() else "",
        "title": row["title"],
        "slug": row["slug"],
        "description": row["description"],
        "genre": row["genre"],
        "language": row["language"],
        "cover_url": row["cover_url"],
        "tags": tags,
        "status": row["status"],
        "is_featured": bool(row["is_featured"]),
        "is_ai_generated": bool(row["is_ai_generated"]),
        "ai_metadata": ai_meta,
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
        "audio_ready": bool(row["audio_ready"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "published_at": row["published_at"],
    }

    if include_user_state and conn:
        uid = include_user_state["id"]
        sid = row["id"]
        data["is_bookmarked"] = (
            conn.execute("SELECT 1 FROM bookmarks WHERE user_id = ? AND story_id = ?", (uid, sid)).fetchone() is not None
        )
        data["is_liked"] = (
            conn.execute("SELECT 1 FROM story_likes WHERE user_id = ? AND story_id = ?", (uid, sid)).fetchone() is not None
        )
        data["is_following_author"] = (
            conn.execute("SELECT 1 FROM follows WHERE follower_id = ? AND author_id = ?", (uid, row["author_id"])).fetchone()
            is not None
        )
        prog = conn.execute("SELECT * FROM reading_progress WHERE user_id = ? AND story_id = ?", (uid, sid)).fetchone()
        data["reading_progress"] = (
            {
                "chapter_id": prog["chapter_id"],
                "chapter_number": prog["chapter_number"],
                "progress_percent": prog["progress_percent"],
                "scroll_position": prog["scroll_position"],
                "last_read_at": prog["last_read_at"],
            }
            if prog
            else None
        )

    return data


def _serialize_chapter(row: Any) -> dict[str, Any]:
    keys = row.keys()
    return {
        "id": row["id"],
        "story_id": row["story_id"],
        "chapter_number": row["chapter_number"],
        "title": row["title"],
        "content": row["content"],
        "content_html": row["content_html"] if "content_html" in keys else "",
        "content_json": row["content_json"] if "content_json" in keys else "",
        "summary": row["summary"],
        "word_count": row["word_count"],
        "reading_time_minutes": row["reading_time_minutes"],
        "is_published": bool(row["is_published"]),
        "audio_url": row["audio_url"],
        "audio_voice": row["audio_voice"],
        "audio_duration_seconds": row["audio_duration_seconds"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _prepare_chapter_fields(ch: ChapterPayload) -> tuple[str, str, str, int, int]:
    """Sanitize rich-text HTML/JSON while keeping derived plain-text paragraphs in sync for audio & search."""
    raw_html = (ch.content_html or "").strip()
    raw_plain = (ch.content or "").strip()
    if raw_html:
        clean_html = sanitize_story_html(raw_html)
        derived_plain = html_to_plain_paragraphs(clean_html)
        plain = derived_plain or raw_plain
    else:
        plain = raw_plain
        clean_html = plain_text_to_html(plain) if plain else ""
    clean_json = sanitize_story_json_str(ch.content_json or "")
    wc = len(plain.split())
    read_mins = max(1, round(wc / 180))
    return plain, clean_html, clean_json, wc, read_mins


def _sync_chapter_story_images(conn: Any, story_id: int, chapter_number: int, user_id: int, clean_html: str) -> None:
    for ref in extract_image_refs(clean_html):
        conn.execute(
            """
            UPDATE story_images
            SET story_id = ?,
                chapter_number = ?,
                caption = ?,
                align = ?,
                width_percent = ?
            WHERE image_url = ? AND (user_id = ? OR story_id IS NULL)
            """,
            (
                story_id,
                chapter_number,
                ref["caption"],
                ref["align"],
                ref["width_percent"],
                ref["image_url"],
                user_id,
            ),
        )


def _recalculate_story_metrics(conn: Any, story_id: int) -> None:
    stats = conn.execute(
        "SELECT COALESCE(SUM(word_count), 0) AS words, COUNT(*) AS ch_count FROM chapters WHERE story_id = ?",
        (story_id,),
    ).fetchone()
    words = stats["words"] or 0
    ch_count = stats["ch_count"] or 1
    read_mins = max(2, round(words / 180) + ch_count)

    rev_stats = conn.execute(
        "SELECT COALESCE(AVG(rating), 0) AS avg_r, COUNT(*) AS cnt FROM reviews WHERE story_id = ?",
        (story_id,),
    ).fetchone()
    likes_cnt = conn.execute("SELECT COUNT(*) FROM story_likes WHERE story_id = ?", (story_id,)).fetchone()[0]
    bmarks_cnt = conn.execute("SELECT COUNT(*) FROM bookmarks WHERE story_id = ?", (story_id,)).fetchone()[0]
    comm_cnt = conn.execute("SELECT COUNT(*) FROM comments WHERE story_id = ? AND is_hidden = 0", (story_id,)).fetchone()[0]

    # Always compute authentic ratings & review counts directly from real review rows
    avg_r = round(float(rev_stats["avg_r"] or 0.0), 2) if rev_stats["cnt"] > 0 else 0.0
    conn.execute(
        """
        UPDATE stories
        SET reading_time_minutes = ?,
            avg_rating = ?,
            ratings_count = ?,
            comments_count = ?,
            likes_count = CASE WHEN ? > likes_count THEN ? ELSE likes_count END,
            bookmarks_count = CASE WHEN ? > bookmarks_count THEN ? ELSE bookmarks_count END
        WHERE id = ?
        """,
        (
            read_mins,
            avg_r,
            rev_stats["cnt"],
            comm_cnt,
            likes_cnt,
            likes_cnt,
            bmarks_cnt,
            bmarks_cnt,
            story_id,
        ),
    )


MAX_STORIES_PER_GENRE = 10


def _collect_story_genres(primary_genre: str, extra_genres: Optional[list[str]] = None) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in [primary_genre, *(extra_genres or [])]:
        clean = (raw or "").strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            ordered.append(clean)
    return ordered


def _count_published_in_genre(conn: Any, genre_name: str, exclude_story_id: Optional[int] = None) -> int:
    return conn.execute(
        """
        SELECT COUNT(*)
        FROM stories s
        WHERE s.status = 'published'
          AND (? IS NULL OR s.id != ?)
          AND (
            LOWER(s.genre) = LOWER(?)
            OR (
              json_valid(s.ai_metadata)
              AND json_type(s.ai_metadata, '$.secondary_genres') = 'array'
              AND EXISTS (
                SELECT 1 FROM json_each(s.ai_metadata, '$.secondary_genres') je
                WHERE LOWER(je.value) = LOWER(?)
              )
            )
          )
        """,
        (exclude_story_id, exclude_story_id, genre_name, genre_name),
    ).fetchone()[0]


def _enforce_genre_publish_limit(
    conn: Any,
    *,
    genres_to_check: list[str],
    title: str,
    language: str,
    user: dict,
    exclude_story_id: Optional[int] = None,
    replace_story_id: Optional[int] = None,
) -> None:
    """Enforce max 10 published stories independently per genre and prevent same-title duplicates."""
    now = utc_now()
    if replace_story_id is not None:
        rep = conn.execute("SELECT id, author_id, status FROM stories WHERE id = ?", (replace_story_id,)).fetchone()
        if not rep:
            raise HTTPException(status_code=404, detail="Replacement target story not found.")
        if rep["author_id"] != user["id"] and user.get("role") != "admin":
            raise HTTPException(status_code=403, detail="You can only replace your own published story.")
        conn.execute("UPDATE stories SET status = 'archived', updated_at = ? WHERE id = ?", (now, replace_story_id))

    for g_name in genres_to_check:
        dup = conn.execute(
            """
            SELECT id FROM stories
            WHERE status = 'published'
              AND (? IS NULL OR id != ?)
              AND LOWER(title) = LOWER(?)
              AND LOWER(genre) = LOWER(?)
              AND LOWER(language) = LOWER(?)
            LIMIT 1
            """,
            (exclude_story_id, exclude_story_id, title.strip(), g_name, language),
        ).fetchone()
        if dup:
            raise HTTPException(
                status_code=409,
                detail=f"A published story titled '{title.strip()}' already exists in '{g_name}' ({language}).",
            )

        current_cnt = _count_published_in_genre(conn, g_name, exclude_story_id=exclude_story_id)
        if current_cnt >= MAX_STORIES_PER_GENRE:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Genre '{g_name}' already has the maximum of {MAX_STORIES_PER_GENRE} published stories. "
                    "Remove or replace an existing published story first, or save as a draft."
                ),
            )


def _dedupe_cap_per_genre(items: list[dict[str, Any]], max_per_genre: int = MAX_STORIES_PER_GENRE, max_total: Optional[int] = None) -> list[dict[str, Any]]:
    seen_ids: set[int] = set()
    genre_counts: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for st in items:
        sid = st["id"]
        if sid in seen_ids:
            continue
        gkey = (st.get("genre") or "").strip().lower()
        if genre_counts.get(gkey, 0) >= max_per_genre:
            continue
        seen_ids.add(sid)
        genre_counts[gkey] = genre_counts.get(gkey, 0) + 1
        out.append(st)
        if max_total is not None and len(out) >= max_total:
            break
    return out


@router.get("/genres")
def list_genres(language: Optional[str] = None) -> dict:
    with db_session() as conn:
        if language and language.lower() != "all":
            rows = conn.execute(
                """
                SELECT g.*, (
                    SELECT MIN(?, COUNT(*))
                    FROM stories s
                    WHERE s.status = 'published' AND LOWER(s.language) = ? AND (
                        LOWER(s.genre) = LOWER(g.name)
                        OR (json_valid(s.ai_metadata) AND json_type(s.ai_metadata, '$.secondary_genres') = 'array'
                            AND EXISTS (SELECT 1 FROM json_each(s.ai_metadata, '$.secondary_genres') je WHERE LOWER(je.value) = LOWER(g.name)))
                    )
                ) AS story_count
                FROM genres g
                WHERE g.is_active = 1
                ORDER BY g.sort_order ASC, g.name ASC
                """,
                (MAX_STORIES_PER_GENRE, language.strip().lower()),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT g.*, (
                    SELECT MIN(?, COUNT(*))
                    FROM stories s
                    WHERE s.status = 'published' AND (
                        LOWER(s.genre) = LOWER(g.name)
                        OR (json_valid(s.ai_metadata) AND json_type(s.ai_metadata, '$.secondary_genres') = 'array'
                            AND EXISTS (SELECT 1 FROM json_each(s.ai_metadata, '$.secondary_genres') je WHERE LOWER(je.value) = LOWER(g.name)))
                    )
                ) AS story_count
                FROM genres g
                WHERE g.is_active = 1
                ORDER BY g.sort_order ASC, g.name ASC
                """,
                (MAX_STORIES_PER_GENRE,),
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
                "story_count": r["story_count"],
            }
            for r in rows
        ]
    }


@router.get("/home")
def get_home_feed(
    genre: Optional[str] = None,
    language: Optional[str] = None,
    current_user: Optional[dict] = Depends(get_optional_user),
) -> dict:
    active_genre = genre.strip() if genre and genre.strip() and genre.strip().lower() != "all" else None
    active_lang = language.strip().lower() if language and language.strip() and language.strip().lower() != "all" else None

    with db_session() as conn:
        base = """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar
            FROM stories s
            JOIN users u ON u.id = s.author_id
            WHERE s.status = 'published'
        """
        filters: list[str] = []
        params: list[Any] = []
        if active_genre:
            filters.append(
                "(LOWER(s.genre) = ? OR (json_valid(s.ai_metadata) AND json_type(s.ai_metadata, '$.secondary_genres') = 'array' "
                "AND EXISTS (SELECT 1 FROM json_each(s.ai_metadata, '$.secondary_genres') je WHERE LOWER(je.value) = ?)))"
            )
            params.extend([active_genre.lower(), active_genre.lower()])
        if active_lang:
            filters.append("LOWER(s.language) = ?")
            params.append(active_lang)

        where_extra = (" AND " + " AND ".join(filters)) if filters else ""

        genre_stories_rows = []
        if active_genre:
            genre_stories_rows = conn.execute(
                base + where_extra + " ORDER BY COALESCE(s.published_at, s.created_at) DESC, s.is_featured DESC, s.avg_rating DESC, s.views_count DESC LIMIT 10",
                params,
            ).fetchall()

        featured = conn.execute(
            base + where_extra + " AND s.is_featured = 1 ORDER BY s.views_count DESC, COALESCE(s.published_at, s.created_at) DESC LIMIT 10",
            params,
        ).fetchall()
        if not featured:
            featured = conn.execute(base + where_extra + " ORDER BY s.views_count DESC LIMIT 10", params).fetchall()

        trending = conn.execute(
            base + where_extra + " ORDER BY (s.likes_count * 3 + s.views_count * 0.25 + s.comments_count * 5) DESC LIMIT 16",
            params,
        ).fetchall()

        recent = conn.execute(
            base + where_extra + " ORDER BY COALESCE(s.published_at, s.created_at) DESC LIMIT 16",
            params,
        ).fetchall()

        popular = conn.execute(
            base + where_extra + " ORDER BY s.views_count DESC, s.avg_rating DESC LIMIT 16",
            params,
        ).fetchall()

        ai_latest = conn.execute(
            base + where_extra + " AND s.is_ai_generated = 1 ORDER BY COALESCE(s.published_at, s.created_at) DESC LIMIT 16",
            params,
        ).fetchall()

        # Continue reading for logged in user (respecting active genre & language filters!)
        continue_reading = []
        if current_user:
            cr_sql = """
                SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar,
                       rp.chapter_id AS rp_chapter_id, rp.chapter_number AS rp_chapter_number,
                       rp.progress_percent AS rp_progress_percent, rp.last_read_at AS rp_last_read_at
                FROM reading_progress rp
                JOIN stories s ON s.id = rp.story_id
                JOIN users u ON u.id = s.author_id
                WHERE rp.user_id = ? AND s.status = 'published'
            """ + where_extra + " ORDER BY rp.last_read_at DESC LIMIT 10"
            cr_rows = conn.execute(cr_sql, (current_user["id"], *params)).fetchall()
            for r in cr_rows:
                st = _serialize_story(r)
                st["reading_progress"] = {
                    "chapter_id": r["rp_chapter_id"],
                    "chapter_number": r["rp_chapter_number"],
                    "progress_percent": r["rp_progress_percent"],
                    "last_read_at": r["rp_last_read_at"],
                }
                continue_reading.append(st)

        # New / active authors (prefer authors who have stories in the active language if set)
        author_rows = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.role, u.bio, u.avatar_url, u.preferred_language, u.is_verified_author,
                   (SELECT COUNT(*) FROM stories s WHERE s.author_id = u.id AND s.status = 'published') AS stories_count,
                   (SELECT COUNT(*) FROM follows f WHERE f.author_id = u.id) AS followers_count
            FROM users u
            WHERE u.is_active = 1 AND (u.role IN ('writer', 'author', 'content_creator', 'admin') OR EXISTS (SELECT 1 FROM stories s2 WHERE s2.author_id = u.id AND s2.status = 'published'))
            ORDER BY u.created_at DESC, stories_count DESC
            LIMIT 8
            """
        ).fetchall()

        followed_ids: set[int] = set()
        if current_user:
            followed_ids = {
                r["author_id"]
                for r in conn.execute("SELECT author_id FROM follows WHERE follower_id = ?", (current_user["id"],)).fetchall()
            }

        new_authors = [
            {
                "id": a["id"],
                "username": a["username"],
                "display_name": a["display_name"],
                "role": a["role"],
                "bio": a["bio"],
                "avatar_url": a["avatar_url"],
                "preferred_language": a["preferred_language"],
                "is_verified_author": bool(a["is_verified_author"]),
                "published_stories_count": a["stories_count"],
                "followers_count": a["followers_count"],
                "is_following": a["id"] in followed_ids,
            }
            for a in author_rows
        ]

    recommended = get_personalized_recommendations(
        current_user,
        limit=10,
        genre=active_genre,
        language=active_lang,
    )

    return {
        "active_genre": active_genre or "All",
        "active_language": active_lang or "all",
        "genre_stories": _dedupe_cap_per_genre([_serialize_story(r) for r in genre_stories_rows], max_total=10),
        "featured": _dedupe_cap_per_genre([_serialize_story(r) for r in featured], max_total=8),
        "trending": _dedupe_cap_per_genre([_serialize_story(r) for r in trending], max_total=10),
        "recently_published": _dedupe_cap_per_genre([_serialize_story(r) for r in recent], max_total=10),
        "most_popular": _dedupe_cap_per_genre([_serialize_story(r) for r in popular], max_total=10),
        "recommended": _dedupe_cap_per_genre(recommended, max_total=10),
        "continue_reading": _dedupe_cap_per_genre(continue_reading, max_total=8),
        "new_authors": new_authors,
        "latest_ai_stories": _dedupe_cap_per_genre([_serialize_story(r) for r in ai_latest], max_total=10),
    }


@router.get("/stories/discover")
def discover_stories(
    q: str = "",
    genre: str = "",
    language: str = "",
    author: str = "",
    min_rating: float = 0.0,
    min_views: int = 0,
    timeframe: str = "all",
    ai_only: Optional[bool] = None,
    sort: str = "relevance",
    limit: int = Query(default=30, ge=1, le=100),
) -> dict:
    with db_session() as conn:
        sql = """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar,
                   (SELECT COALESCE(GROUP_CONCAT(c.title || ' ' || substr(c.content, 1, 240), ' '), '')
                    FROM chapters c WHERE c.story_id = s.id) AS chapter_excerpt
            FROM stories s
            JOIN users u ON u.id = s.author_id
            WHERE s.status = 'published'
        """
        params: list[Any] = []
        if genre and genre.lower() != "all":
            sql += (
                " AND (LOWER(s.genre) = ? OR (json_valid(s.ai_metadata) AND json_type(s.ai_metadata, '$.secondary_genres') = 'array' "
                "AND EXISTS (SELECT 1 FROM json_each(s.ai_metadata, '$.secondary_genres') je WHERE LOWER(je.value) = ?)))"
            )
            params.extend([genre.strip().lower(), genre.strip().lower()])
        if language and language.lower() != "all":
            sql += " AND LOWER(s.language) = ?"
            params.append(language.strip().lower())
        if author.strip():
            term = f"%{author.strip().lower()}%"
            sql += " AND (LOWER(u.display_name) LIKE ? OR LOWER(u.username) LIKE ?)"
            params.extend([term, term])
        if min_rating > 0:
            sql += " AND s.avg_rating >= ?"
            params.append(min_rating)
        if min_views > 0:
            sql += " AND s.views_count >= ?"
            params.append(min_views)
        if ai_only is True:
            sql += " AND s.is_ai_generated = 1"
        elif ai_only is False:
            sql += " AND s.is_ai_generated = 0"
        if timeframe == "7d":
            cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            sql += " AND COALESCE(s.published_at, s.created_at) >= ?"
            params.append(cutoff)
        elif timeframe == "30d":
            cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
            sql += " AND COALESCE(s.published_at, s.created_at) >= ?"
            params.append(cutoff)

        rows = conn.execute(sql + " ORDER BY COALESCE(s.published_at, s.created_at) DESC", params).fetchall()

    stories = []
    for r in rows:
        item = _serialize_story(r)
        item["chapter_excerpt"] = r["chapter_excerpt"] or ""
        stories.append(item)

    if q.strip():
        scores = semantic_search_scores(q, stories)
        # Filter weak matches unless all are weak, keeping positive relevance matches first
        scored = [(scores.get(st["id"], 0.0), st) for st in stories]
        positive = [pair for pair in scored if pair[0] > 0.05]
        selected = positive if positive else scored
        if sort in ("relevance", "trending"):
            selected.sort(
                key=lambda pair: (
                    pair[0],
                    pair[1]["likes_count"] * 2 + pair[1]["views_count"] * 0.1,
                ),
                reverse=True,
            )
            stories = [pair[1] for pair in selected]
        else:
            stories = [pair[1] for pair in selected]
    else:
        scores = {st["id"]: 0.0 for st in stories}

    if sort == "trending" and not q.strip():
        stories.sort(key=lambda s: s["likes_count"] * 3 + s["views_count"] * 0.25 + s["comments_count"] * 5, reverse=True)
    elif sort == "recent":
        stories.sort(key=lambda s: s["published_at"] or s["created_at"], reverse=True)
    elif sort == "popular":
        stories.sort(key=lambda s: (s["views_count"], s["likes_count"]), reverse=True)
    elif sort == "rating":
        stories.sort(key=lambda s: (s["avg_rating"], s["ratings_count"]), reverse=True)

    for st in stories:
        st.pop("chapter_excerpt", None)
        st["relevance_score"] = round(scores.get(st["id"], 0.0), 3)

    capped = _dedupe_cap_per_genre(stories, max_per_genre=MAX_STORIES_PER_GENRE, max_total=limit)
    return {"stories": capped, "total": len(capped)}


@router.post("/stories/upload-cover")
async def upload_story_cover(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
) -> dict:
    raw = await file.read()
    try:
        cover_url = save_uploaded_image(raw, file.filename or "cover.png", kind="covers")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"cover_url": cover_url}


@router.post("/stories/upload-image")
async def upload_inline_story_image(
    file: UploadFile = File(...),
    story_id: Optional[int] = Form(default=None),
    chapter_number: int = Form(default=1),
    caption: str = Form(default=""),
    align: str = Form(default="center"),
    width_percent: int = Form(default=100),
    user: dict = Depends(get_current_user),
) -> dict:
    raw = await file.read()
    try:
        saved = save_story_image(raw, file.filename or "image.png")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    safe_align = align.strip().lower() if align and align.strip().lower() in ("left", "center", "right") else "center"
    safe_width = max(20, min(100, int(width_percent or 100)))
    now = utc_now()
    with db_session() as conn:
        if story_id is not None:
            st = conn.execute("SELECT author_id FROM stories WHERE id = ?", (story_id,)).fetchone()
            if not st:
                raise HTTPException(status_code=404, detail="Story not found.")
            if st["author_id"] != user["id"] and user.get("role") != "admin":
                raise HTTPException(status_code=403, detail="You can only attach images to your own stories.")
        cur = conn.execute(
            """
            INSERT INTO story_images (
                user_id, story_id, chapter_number, image_url, source_type,
                caption, prompt, align, width_percent, mime_type, file_size, created_at
            ) VALUES (?, ?, ?, ?, 'upload', ?, '', ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                story_id,
                max(1, chapter_number),
                saved["image_url"],
                caption.strip()[:400],
                safe_align,
                safe_width,
                saved["mime_type"],
                saved["file_size"],
                now,
            ),
        )
        img_id = cur.lastrowid

    return {
        "image_id": img_id,
        "image_url": saved["image_url"],
        "width": saved["width"],
        "height": saved["height"],
        "mime_type": saved["mime_type"],
        "file_size": saved["file_size"],
        "source_type": "upload",
    }


@router.get("/stories/{story_id}/images")
def list_story_images(story_id: int) -> dict:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM story_images WHERE story_id = ? ORDER BY chapter_number ASC, id ASC",
            (story_id,),
        ).fetchall()
    return {
        "images": [
            {
                "id": r["id"],
                "story_id": r["story_id"],
                "chapter_number": r["chapter_number"],
                "image_url": r["image_url"],
                "source_type": r["source_type"],
                "caption": r["caption"],
                "prompt": r["prompt"],
                "align": r["align"],
                "width_percent": r["width_percent"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


@router.post("/stories", status_code=status.HTTP_201_CREATED)
def create_story(
    payload: StoryCreateRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    now = utc_now()
    cover_url = (payload.cover_url or "").strip()
    if not cover_url:
        cover_url = get_genre_cover_url(payload.genre)

    published_at = now if payload.status == "published" else None
    slug = f"{_slugify(payload.title)}-{uuid.uuid4().hex[:6]}"
    translation_group_id = (payload.translation_group_id or "").strip() or f"grp-{uuid.uuid4().hex[:10]}"

    all_genres = _collect_story_genres(payload.genre, payload.genres)
    ai_meta = dict(payload.ai_metadata or {})
    if len(all_genres) > 1:
        ai_meta["secondary_genres"] = all_genres[1:]

    with db_session() as conn:
        if payload.status == "published":
            _enforce_genre_publish_limit(
                conn,
                genres_to_check=all_genres,
                title=payload.title,
                language=payload.language,
                user=user,
                replace_story_id=payload.replace_story_id,
            )

        cur = conn.execute(
            """
            INSERT INTO stories (
                author_id, title, slug, description, genre, language, cover_url, tags,
                status, is_featured, is_ai_generated, ai_metadata, translation_group_id,
                source_story_id, original_language, reading_time_minutes,
                created_at, updated_at, published_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, 3, ?, ?, ?)
            """,
            (
                user["id"],
                payload.title.strip(),
                slug,
                payload.description.strip(),
                all_genres[0],
                payload.language,
                cover_url,
                json.dumps([t.strip() for t in payload.tags if t.strip()]),
                payload.status,
                1 if payload.is_ai_generated else 0,
                json.dumps(ai_meta),
                translation_group_id,
                payload.source_story_id,
                payload.language,
                now,
                now,
                published_at,
            ),
        )
        story_id = cur.lastrowid

        for idx, ch in enumerate(payload.chapters, start=1):
            ch_num = ch.chapter_number or idx
            plain, clean_html, clean_json, wc, read_mins = _prepare_chapter_fields(ch)
            conn.execute(
                """
                INSERT INTO chapters (
                    story_id, chapter_number, title, content, content_html, content_json,
                    summary, word_count, reading_time_minutes, is_published, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    story_id,
                    ch_num,
                    ch.title.strip(),
                    plain,
                    clean_html,
                    clean_json,
                    (ch.summary or plain[:140]).strip(),
                    wc,
                    read_mins,
                    1 if ch.is_published else 0,
                    now,
                    now,
                ),
            )
            _sync_chapter_story_images(conn, story_id, ch_num, user["id"], clean_html)

        _recalculate_story_metrics(conn, story_id)

        if payload.status == "published":
            followers = conn.execute("SELECT follower_id FROM follows WHERE author_id = ?", (user["id"],)).fetchall()
            for f in followers:
                conn.execute(
                    """
                    INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
                    VALUES (?, 'publish', 'New Story Published!', ?, ?, 0, ?)
                    """,
                    (
                        f["follower_id"],
                        f"{user['display_name']} published \"{payload.title.strip()}\".",
                        f"/stories/{story_id}",
                        now,
                    ),
                )

        story_row = conn.execute(
            "SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar FROM stories s JOIN users u ON u.id = s.author_id WHERE s.id = ?",
            (story_id,),
        ).fetchone()
        chapter_rows = conn.execute(
            "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
            (story_id,),
        ).fetchall()

    return {
        "story": _serialize_story(story_row),
        "chapters": [_serialize_chapter(c) for c in chapter_rows],
    }


@router.get("/stories/my-library")
def get_my_library(user: dict = Depends(get_current_user)) -> dict:
    uid = user["id"]
    with db_session() as conn:
        base = """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar
            FROM stories s
            JOIN users u ON u.id = s.author_id
        """
        bookmarked = conn.execute(
            base + " JOIN bookmarks b ON b.story_id = s.id WHERE b.user_id = ? ORDER BY b.created_at DESC",
            (uid,),
        ).fetchall()

        history_rows = conn.execute(
            base
            + """
            JOIN reading_progress rp ON rp.story_id = s.id
            WHERE rp.user_id = ?
            ORDER BY rp.last_read_at DESC
            """,
            (uid,),
        ).fetchall()

        continue_reading = []
        reading_history = []
        for r in history_rows:
            prog = conn.execute("SELECT * FROM reading_progress WHERE user_id = ? AND story_id = ?", (uid, r["id"])).fetchone()
            st = _serialize_story(r)
            st["reading_progress"] = {
                "chapter_id": prog["chapter_id"],
                "chapter_number": prog["chapter_number"],
                "progress_percent": prog["progress_percent"],
                "last_read_at": prog["last_read_at"],
            }
            reading_history.append(st)
            if prog["progress_percent"] < 99.0:
                continue_reading.append(st)

        drafts = conn.execute(
            base + " WHERE s.author_id = ? AND s.status = 'draft' ORDER BY s.updated_at DESC",
            (uid,),
        ).fetchall()

        published = conn.execute(
            base + " WHERE s.author_id = ? AND s.status = 'published' ORDER BY COALESCE(s.published_at, s.created_at) DESC",
            (uid,),
        ).fetchall()

        followed_authors = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.role, u.bio, u.avatar_url, u.preferred_language,
                   (SELECT COUNT(*) FROM stories s WHERE s.author_id = u.id AND s.status = 'published') AS published_stories_count,
                   (SELECT COUNT(*) FROM follows f2 WHERE f2.author_id = u.id) AS followers_count
            FROM follows f
            JOIN users u ON u.id = f.author_id
            WHERE f.follower_id = ?
            ORDER BY f.created_at DESC
            """,
            (uid,),
        ).fetchall()

        audio_rows = conn.execute(
            """
            SELECT ah.*, s.title AS story_title, s.cover_url, s.genre, s.language,
                   u.display_name AS author_name, c.title AS chapter_title, c.chapter_number
            FROM audio_history ah
            JOIN stories s ON s.id = ah.story_id
            JOIN users u ON u.id = s.author_id
            LEFT JOIN chapters c ON c.id = ah.chapter_id
            WHERE ah.user_id = ?
            ORDER BY ah.last_listened_at DESC
            """,
            (uid,),
        ).fetchall()

    return {
        "bookmarked": [_serialize_story(r) for r in bookmarked],
        "reading_history": reading_history,
        "continue_reading": continue_reading,
        "drafts": [_serialize_story(r) for r in drafts],
        "published": [_serialize_story(r) for r in published],
        "followed_authors": [
            {
                "id": a["id"],
                "username": a["username"],
                "display_name": a["display_name"],
                "role": a["role"],
                "bio": a["bio"],
                "avatar_url": a["avatar_url"],
                "preferred_language": a["preferred_language"],
                "published_stories_count": a["published_stories_count"],
                "followers_count": a["followers_count"],
                "is_following": True,
            }
            for a in followed_authors
        ],
        "audio_history": [
            {
                "story_id": a["story_id"],
                "story_title": a["story_title"],
                "cover_url": a["cover_url"],
                "genre": a["genre"],
                "language": a["language"],
                "author_name": a["author_name"],
                "chapter_id": a["chapter_id"],
                "chapter_title": a["chapter_title"],
                "chapter_number": a["chapter_number"],
                "position_seconds": a["position_seconds"],
                "duration_seconds": a["duration_seconds"],
                "playback_rate": a["playback_rate"],
                "voice": a["voice"],
                "last_listened_at": a["last_listened_at"],
            }
            for a in audio_rows
        ],
    }


@router.get("/stories/{story_id}")
def get_story_detail(
    story_id: int,
    increment_view: bool = False,
    preferred_language: Optional[str] = None,
    current_user: Optional[dict] = Depends(get_optional_user),
) -> dict:
    pref_lang = preferred_language.strip().lower() if preferred_language and preferred_language.strip() else None
    with db_session() as conn:
        story_row = conn.execute(
            """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar,
                   u.bio AS author_bio, u.role AS author_role
            FROM stories s
            JOIN users u ON u.id = s.author_id
            WHERE s.id = ?
            """,
            (story_id,),
        ).fetchone()
        if not story_row:
            raise HTTPException(status_code=404, detail="Story not found.")

        is_owner = current_user and (current_user["id"] == story_row["author_id"] or current_user["role"] == "admin")
        if story_row["status"] != "published" and not is_owner:
            raise HTTPException(status_code=403, detail="This story is currently a private draft.")

        group_id = story_row["translation_group_id"] or f"grp-{story_row['id']}"
        sibling_rows = conn.execute(
            """
            SELECT id, language, title, source_story_id, original_language, status, author_id
            FROM stories
            WHERE translation_group_id = ? AND (status = 'published' OR author_id = ?)
            ORDER BY CASE WHEN source_story_id IS NULL THEN 0 ELSE 1 END ASC, id ASC
            """,
            (group_id, current_user["id"] if current_user else -1),
        ).fetchall()

        available_translations = [
            {
                "id": sr["id"],
                "language": sr["language"],
                "title": sr["title"],
                "is_original": sr["source_story_id"] is None,
            }
            for sr in sibling_rows
        ]

        requested_language_available = True
        resolved_row = story_row
        if pref_lang and pref_lang != (story_row["language"] or "").lower():
            match = next((sr for sr in sibling_rows if (sr["language"] or "").lower() == pref_lang), None)
            if match:
                resolved_row = conn.execute(
                    """
                    SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar,
                           u.bio AS author_bio, u.role AS author_role
                    FROM stories s
                    JOIN users u ON u.id = s.author_id
                    WHERE s.id = ?
                    """,
                    (match["id"],),
                ).fetchone()
            else:
                requested_language_available = False

        active_story_id = resolved_row["id"]
        is_owner = current_user and (current_user["id"] == resolved_row["author_id"] or current_user["role"] == "admin")

        if increment_view and resolved_row["status"] == "published" and requested_language_available:
            conn.execute("UPDATE stories SET views_count = views_count + 1 WHERE id = ?", (active_story_id,))
            resolved_row = conn.execute(
                """
                SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar,
                       u.bio AS author_bio, u.role AS author_role
                FROM stories s
                JOIN users u ON u.id = s.author_id
                WHERE s.id = ?
                """,
                (active_story_id,),
            ).fetchone()

        chapter_rows = conn.execute(
            "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
            (active_story_id,),
        ).fetchall()

        reviews_rows = conn.execute(
            """
            SELECT rv.*, u.display_name, u.username, u.avatar_url
            FROM reviews rv
            JOIN users u ON u.id = rv.user_id
            WHERE rv.story_id = ?
            ORDER BY rv.created_at DESC
            """,
            (active_story_id,),
        ).fetchall()

        comments_rows = conn.execute(
            """
            SELECT c.*, u.display_name, u.username, u.avatar_url, u.role
            FROM comments c
            JOIN users u ON u.id = c.user_id
            WHERE c.story_id = ? AND c.is_hidden = 0
            ORDER BY c.created_at DESC
            """,
            (active_story_id,),
        ).fetchall()

        liked_comment_ids: set[int] = set()
        if current_user:
            liked_comment_ids = {
                r["comment_id"]
                for r in conn.execute("SELECT comment_id FROM comment_likes WHERE user_id = ?", (current_user["id"],)).fetchall()
            }

        author_followers = conn.execute("SELECT COUNT(*) FROM follows WHERE author_id = ?", (resolved_row["author_id"],)).fetchone()[0]
        story_data = _serialize_story(resolved_row, include_user_state=current_user, conn=conn)
        story_data["author_bio"] = resolved_row["author_bio"]
        story_data["author_role"] = resolved_row["author_role"]
        story_data["author_followers_count"] = author_followers

    return {
        "story": story_data,
        "requested_language": pref_lang or story_data["language"],
        "requested_language_available": requested_language_available,
        "available_translations": available_translations,
        "chapters": [_serialize_chapter(c) for c in chapter_rows],
        "reviews": [
            {
                "id": rv["id"],
                "user_id": rv["user_id"],
                "display_name": rv["display_name"],
                "username": rv["username"],
                "avatar_url": rv["avatar_url"],
                "rating": rv["rating"],
                "title": rv["title"],
                "review_text": rv["review_text"],
                "feedback_tags": json.loads(rv["feedback_tags"] or "[]"),
                "helpful_count": rv["helpful_count"],
                "created_at": rv["created_at"],
            }
            for rv in reviews_rows
        ],
        "comments": [
            {
                "id": c["id"],
                "story_id": c["story_id"],
                "chapter_id": c["chapter_id"],
                "parent_id": c["parent_id"],
                "user_id": c["user_id"],
                "display_name": c["display_name"],
                "username": c["username"],
                "avatar_url": c["avatar_url"],
                "role": c["role"],
                "content": c["content"],
                "likes_count": c["likes_count"],
                "is_liked": c["id"] in liked_comment_ids,
                "created_at": c["created_at"],
            }
            for c in comments_rows
        ],
    }


@router.post("/stories/{story_id}/translate")
def create_story_translation(
    story_id: int,
    payload: StoryTranslateRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    target_lang = payload.target_language.strip().lower()
    with db_session() as conn:
        src = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not src:
            raise HTTPException(status_code=404, detail="Original story not found.")
        if src["status"] != "published" and src["author_id"] != user["id"] and user["role"] != "admin":
            raise HTTPException(status_code=403, detail="Cannot translate another author's private draft.")

        group_id = src["translation_group_id"] or f"grp-{src['id']}"
        existing_sibling = conn.execute(
            "SELECT id FROM stories WHERE translation_group_id = ? AND LOWER(language) = ?",
            (group_id, target_lang),
        ).fetchone()
        if existing_sibling:
            row = conn.execute(
                "SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar FROM stories s JOIN users u ON u.id = s.author_id WHERE s.id = ?",
                (existing_sibling["id"],),
            ).fetchone()
            chs = conn.execute("SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC", (existing_sibling["id"],)).fetchall()
            return {"story": _serialize_story(row), "chapters": [_serialize_chapter(c) for c in chs], "already_existed": True}

        src_chapters = conn.execute(
            "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
            (story_id,),
        ).fetchall()
        author_row = conn.execute("SELECT display_name FROM users WHERE id = ?", (src["author_id"],)).fetchone()
        author_display = author_row["display_name"] if author_row else user["display_name"]

    if src["language"].lower() == target_lang:
        raise HTTPException(status_code=400, detail="Story is already in the selected language.")

    try:
        t_title, t_desc = translate_story_metadata(
            target_language=target_lang,
            title=src["title"],
            description=src["description"] or src["title"],
            genre=src["genre"],
        )
        translated_chapters = []
        for ch in src_chapters:
            ch_title, ch_content = translate_chapter_bundle(
                target_language=target_lang,
                chapter_title=ch["title"],
                content=ch["content"],
                genre=src["genre"],
                story_title=t_title,
            )
            translated_chapters.append(
                {
                    "chapter_number": ch["chapter_number"],
                    "title": ch_title[:190],
                    "content": ch_content,
                    "summary": ch_content[:140],
                }
            )
    except AIProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    now = utc_now()
    # Keep custom cover image if uploaded; otherwise use real genre photograph
    cover_url = src["cover_url"] or ""
    if not cover_url or cover_url.endswith(".svg") or "/storage/covers/genres/" in cover_url:
        cover_url = get_genre_cover_url(src["genre"])

    orig_lang = src["original_language"] or src["language"]
    slug = f"{_slugify(t_title)}-{target_lang}-{uuid.uuid4().hex[:6]}"
    with db_session() as conn:
        if src["status"] == "published":
            _enforce_genre_publish_limit(
                conn,
                genres_to_check=[src["genre"]],
                title=t_title,
                language=target_lang,
                user=user,
            )
        if not src["translation_group_id"]:
            conn.execute("UPDATE stories SET translation_group_id = ?, original_language = ? WHERE id = ?", (group_id, orig_lang, story_id))
        cur = conn.execute(
            """
            INSERT INTO stories (
                author_id, title, slug, description, genre, language, cover_url, tags,
                status, is_featured, is_ai_generated, ai_metadata, translation_group_id,
                source_story_id, original_language, reading_time_minutes,
                created_at, updated_at, published_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, 3, ?, ?, ?)
            """,
            (
                src["author_id"],
                t_title,
                slug,
                t_desc,
                src["genre"],
                target_lang,
                cover_url,
                src["tags"],
                src["status"],
                src["is_ai_generated"],
                src["ai_metadata"],
                group_id,
                story_id,
                orig_lang,
                now,
                now,
                now if src["status"] == "published" else None,
            ),
        )
        new_id = cur.lastrowid
        for ch in translated_chapters:
            ch_plain = (ch["content"] or "").strip()
            ch_html = plain_text_to_html(ch_plain)
            wc = len(ch_plain.split())
            conn.execute(
                """
                INSERT INTO chapters (
                    story_id, chapter_number, title, content, content_html, content_json,
                    summary, word_count, reading_time_minutes, is_published, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, 1, ?, ?)
                """,
                (
                    new_id,
                    ch["chapter_number"],
                    ch["title"],
                    ch_plain,
                    ch_html,
                    ch["summary"],
                    wc,
                    max(1, round(wc / 180)),
                    now,
                    now,
                ),
            )
        _recalculate_story_metrics(conn, new_id)
        row = conn.execute(
            "SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar FROM stories s JOIN users u ON u.id = s.author_id WHERE s.id = ?",
            (new_id,),
        ).fetchone()
        chs = conn.execute("SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC", (new_id,)).fetchall()

    return {"story": _serialize_story(row), "chapters": [_serialize_chapter(c) for c in chs], "already_existed": False}


@router.put("/stories/{story_id}")
def update_story(
    story_id: int,
    payload: StoryUpdateRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    now = utc_now()
    with db_session() as conn:
        existing = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Story not found.")
        if existing["author_id"] != user["id"] and user["role"] != "admin":
            raise HTTPException(status_code=403, detail="You can only edit your own stories.")

        title = payload.title.strip() if payload.title is not None else existing["title"]
        desc = payload.description.strip() if payload.description is not None else existing["description"]
        genre = payload.genre.strip() if payload.genre is not None else existing["genre"]
        lang = payload.language if payload.language is not None else existing["language"]
        cover = payload.cover_url.strip() if payload.cover_url is not None else existing["cover_url"]
        if not cover or cover.endswith(".svg") or (payload.genre is not None and cover.startswith("/storage/covers/genres/")):
            cover = get_genre_cover_url(genre)
        tags = json.dumps(payload.tags) if payload.tags is not None else existing["tags"]
        status_val = payload.status if payload.status is not None else existing["status"]
        try:
            existing_meta = json.loads(existing["ai_metadata"] or "{}")
        except Exception:
            existing_meta = {}
        ai_meta_dict = dict(payload.ai_metadata) if payload.ai_metadata is not None else existing_meta
        if payload.genres is not None:
            all_genres = _collect_story_genres(genre, payload.genres)
            ai_meta_dict["secondary_genres"] = all_genres[1:]
        else:
            all_genres = _collect_story_genres(genre, ai_meta_dict.get("secondary_genres") or [])
        ai_meta = json.dumps(ai_meta_dict)

        if status_val == "published":
            _enforce_genre_publish_limit(
                conn,
                genres_to_check=all_genres,
                title=title,
                language=lang,
                user=user,
                exclude_story_id=story_id,
                replace_story_id=payload.replace_story_id,
            )

        published_at = existing["published_at"]
        newly_published = False
        if status_val == "published" and not published_at:
            published_at = now
            newly_published = True

        conn.execute(
            """
            UPDATE stories
            SET title = ?, description = ?, genre = ?, language = ?, cover_url = ?, tags = ?,
                status = ?, ai_metadata = ?, updated_at = ?, published_at = ?
            WHERE id = ?
            """,
            (title, desc, genre, lang, cover, tags, status_val, ai_meta, now, published_at, story_id),
        )

        if payload.chapters is not None:
            conn.execute("DELETE FROM chapters WHERE story_id = ?", (story_id,))
            for idx, ch in enumerate(payload.chapters, start=1):
                ch_num = idx
                plain, clean_html, clean_json, wc, read_mins = _prepare_chapter_fields(ch)
                conn.execute(
                    """
                    INSERT INTO chapters (
                        story_id, chapter_number, title, content, content_html, content_json,
                        summary, word_count, reading_time_minutes, is_published, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        story_id,
                        ch_num,
                        ch.title.strip(),
                        plain,
                        clean_html,
                        clean_json,
                        (ch.summary or plain[:140]).strip(),
                        wc,
                        read_mins,
                        1 if ch.is_published else 0,
                        now,
                        now,
                    ),
                )
                _sync_chapter_story_images(conn, story_id, ch_num, user["id"], clean_html)

        _recalculate_story_metrics(conn, story_id)

        if newly_published:
            followers = conn.execute("SELECT follower_id FROM follows WHERE author_id = ?", (existing["author_id"],)).fetchall()
            for f in followers:
                conn.execute(
                    """
                    INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
                    VALUES (?, 'publish', 'New Story Published!', ?, ?, 0, ?)
                    """,
                    (f["follower_id"], f"{user['display_name']} published \"{title}\".", f"/stories/{story_id}", now),
                )

        row = conn.execute(
            "SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar FROM stories s JOIN users u ON u.id = s.author_id WHERE s.id = ?",
            (story_id,),
        ).fetchone()
        chapters = conn.execute("SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC", (story_id,)).fetchall()

    return {"story": _serialize_story(row), "chapters": [_serialize_chapter(c) for c in chapters]}


@router.delete("/stories/{story_id}")
def delete_story(story_id: int, user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        existing = conn.execute("SELECT author_id FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Story not found.")
        if existing["author_id"] != user["id"] and user["role"] != "admin":
            raise HTTPException(status_code=403, detail="You do not have permission to delete this story.")
        conn.execute("DELETE FROM stories WHERE id = ?", (story_id,))
    return {"deleted": True, "story_id": story_id}


@router.post("/stories/{story_id}/bookmark")
def toggle_bookmark(story_id: int, user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        story = conn.execute("SELECT id, bookmarks_count FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")
        exists = conn.execute(
            "SELECT 1 FROM bookmarks WHERE user_id = ? AND story_id = ?",
            (user["id"], story_id),
        ).fetchone()
        if exists:
            conn.execute("DELETE FROM bookmarks WHERE user_id = ? AND story_id = ?", (user["id"], story_id))
            conn.execute("UPDATE stories SET bookmarks_count = MAX(0, bookmarks_count - 1) WHERE id = ?", (story_id,))
            bookmarked = False
        else:
            conn.execute("INSERT INTO bookmarks (user_id, story_id, created_at) VALUES (?, ?, ?)", (user["id"], story_id, utc_now()))
            conn.execute("UPDATE stories SET bookmarks_count = bookmarks_count + 1 WHERE id = ?", (story_id,))
            bookmarked = True
        count = conn.execute("SELECT bookmarks_count FROM stories WHERE id = ?", (story_id,)).fetchone()[0]
    return {"is_bookmarked": bookmarked, "bookmarks_count": count}


@router.post("/stories/{story_id}/like")
def toggle_like(story_id: int, user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        story = conn.execute("SELECT id, author_id, title FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")
        exists = conn.execute(
            "SELECT 1 FROM story_likes WHERE user_id = ? AND story_id = ?",
            (user["id"], story_id),
        ).fetchone()
        if exists:
            conn.execute("DELETE FROM story_likes WHERE user_id = ? AND story_id = ?", (user["id"], story_id))
            conn.execute("UPDATE stories SET likes_count = MAX(0, likes_count - 1) WHERE id = ?", (story_id,))
            liked = False
        else:
            now = utc_now()
            conn.execute("INSERT INTO story_likes (user_id, story_id, created_at) VALUES (?, ?, ?)", (user["id"], story_id, now))
            conn.execute("UPDATE stories SET likes_count = likes_count + 1 WHERE id = ?", (story_id,))
            if story["author_id"] != user["id"]:
                conn.execute(
                    """
                    INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
                    VALUES (?, 'like', 'Story liked', ?, ?, 0, ?)
                    """,
                    (story["author_id"], f"{user['display_name']} liked \"{story['title']}\".", f"/stories/{story_id}", now),
                )
            liked = True
        count = conn.execute("SELECT likes_count FROM stories WHERE id = ?", (story_id,)).fetchone()[0]
    return {"is_liked": liked, "likes_count": count}


@router.post("/stories/{story_id}/progress")
def save_reading_progress(story_id: int, payload: ReadingProgressRequest, user: dict = Depends(get_current_user)) -> dict:
    now = utc_now()
    with db_session() as conn:
        story = conn.execute("SELECT id FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")
        conn.execute(
            """
            INSERT INTO reading_progress (user_id, story_id, chapter_id, chapter_number, progress_percent, scroll_position, last_read_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, story_id) DO UPDATE SET
                chapter_id = excluded.chapter_id,
                chapter_number = excluded.chapter_number,
                progress_percent = excluded.progress_percent,
                scroll_position = excluded.scroll_position,
                last_read_at = excluded.last_read_at
            """,
            (user["id"], story_id, payload.chapter_id, payload.chapter_number, payload.progress_percent, payload.scroll_position, now),
        )
    return {"ok": True, "last_read_at": now}


@router.post("/stories/{story_id}/reviews")
def submit_review(story_id: int, payload: ReviewRequest, user: dict = Depends(get_current_user)) -> dict:
    now = utc_now()
    with db_session() as conn:
        story = conn.execute("SELECT id, author_id, title FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")
        conn.execute(
            """
            INSERT INTO reviews (user_id, story_id, rating, title, review_text, feedback_tags, helpful_count, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            ON CONFLICT(user_id, story_id) DO UPDATE SET
                rating = excluded.rating,
                title = excluded.title,
                review_text = excluded.review_text,
                feedback_tags = excluded.feedback_tags,
                updated_at = excluded.updated_at
            """,
            (
                user["id"],
                story_id,
                payload.rating,
                payload.title.strip(),
                payload.review_text.strip(),
                json.dumps(payload.feedback_tags),
                now,
                now,
            ),
        )
        rev_stats = conn.execute(
            "SELECT AVG(rating) AS avg_r, COUNT(*) AS cnt FROM reviews WHERE story_id = ?",
            (story_id,),
        ).fetchone()
        conn.execute(
            "UPDATE stories SET avg_rating = ?, ratings_count = ? WHERE id = ?",
            (round(float(rev_stats["avg_r"] or 0.0), 2), rev_stats["cnt"], story_id),
        )
        if story["author_id"] != user["id"]:
            conn.execute(
                """
                INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
                VALUES (?, 'rating', 'New review received', ?, ?, 0, ?)
                """,
                (
                    story["author_id"],
                    f"{user['display_name']} rated \"{story['title']}\" {payload.rating}★.",
                    f"/stories/{story_id}",
                    now,
                ),
            )
    return {
        "avg_rating": round(float(rev_stats["avg_r"] or 0.0), 2),
        "ratings_count": rev_stats["cnt"],
    }


@router.post("/stories/{story_id}/comments", status_code=status.HTTP_201_CREATED)
def add_comment(story_id: int, payload: CommentRequest, user: dict = Depends(get_current_user)) -> dict:
    now = utc_now()
    with db_session() as conn:
        story = conn.execute("SELECT id, author_id, title FROM stories WHERE id = ?", (story_id,)).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")

        cur = conn.execute(
            """
            INSERT INTO comments (story_id, chapter_id, user_id, parent_id, content, likes_count, is_hidden, created_at)
            VALUES (?, ?, ?, ?, ?, 0, 0, ?)
            """,
            (story_id, payload.chapter_id, user["id"], payload.parent_id, payload.content.strip(), now),
        )
        comment_id = cur.lastrowid
        conn.execute("UPDATE stories SET comments_count = comments_count + 1 WHERE id = ?", (story_id,))
        if story["author_id"] != user["id"]:
            conn.execute(
                """
                INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
                VALUES (?, 'comment', 'New comment on your story', ?, ?, 0, ?)
                """,
                (
                    story["author_id"],
                    f"{user['display_name']} commented on \"{story['title']}\".",
                    f"/stories/{story_id}",
                    now,
                ),
            )

    return {
        "comment": {
            "id": comment_id,
            "story_id": story_id,
            "chapter_id": payload.chapter_id,
            "parent_id": payload.parent_id,
            "user_id": user["id"],
            "display_name": user["display_name"],
            "username": user["username"],
            "avatar_url": user["avatar_url"],
            "role": user["role"],
            "content": payload.content.strip(),
            "likes_count": 0,
            "is_liked": False,
            "created_at": now,
        }
    }


@router.post("/comments/{comment_id}/like")
def toggle_comment_like(comment_id: int, user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        comment = conn.execute("SELECT id FROM comments WHERE id = ? AND is_hidden = 0", (comment_id,)).fetchone()
        if not comment:
            raise HTTPException(status_code=404, detail="Comment not found.")
        exists = conn.execute(
            "SELECT 1 FROM comment_likes WHERE user_id = ? AND comment_id = ?",
            (user["id"], comment_id),
        ).fetchone()
        if exists:
            conn.execute("DELETE FROM comment_likes WHERE user_id = ? AND comment_id = ?", (user["id"], comment_id))
            conn.execute("UPDATE comments SET likes_count = MAX(0, likes_count - 1) WHERE id = ?", (comment_id,))
            liked = False
        else:
            conn.execute("INSERT INTO comment_likes (user_id, comment_id, created_at) VALUES (?, ?, ?)", (user["id"], comment_id, utc_now()))
            conn.execute("UPDATE comments SET likes_count = likes_count + 1 WHERE id = ?", (comment_id,))
            liked = True
        likes = conn.execute("SELECT likes_count FROM comments WHERE id = ?", (comment_id,)).fetchone()[0]
    return {"is_liked": liked, "likes_count": likes}


@router.post("/reports", status_code=status.HTTP_201_CREATED)
def submit_report(payload: ReportRequest, user: dict = Depends(get_current_user)) -> dict:
    now = utc_now()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO reports (reporter_id, target_type, target_id, reason, details, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (user["id"], payload.target_type, payload.target_id, payload.reason.strip(), payload.details.strip(), now),
        )
        report_id = cur.lastrowid
    return {"id": report_id, "message": "Report submitted for moderator review."}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_feedback(payload: FeedbackRequest, current_user: Optional[dict] = Depends(get_optional_user)) -> dict:
    now = utc_now()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO platform_feedback (user_id, story_id, category, rating, message, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'open', ?)
            """,
            (
                current_user["id"] if current_user else None,
                payload.story_id,
                payload.category.strip(),
                payload.rating,
                payload.message.strip(),
                now,
            ),
        )
        fid = cur.lastrowid
    return {"id": fid, "message": "Thank you! Your feedback has been recorded."}
