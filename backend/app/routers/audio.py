from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from ..config import AUDIO_DIR
from ..database import db_session, utc_now
from ..deps import get_current_user, get_optional_user
from ..schemas import AudioProgressRequest, AudioSynthesizeRequest
from ..services.tts_service import (
    LANGUAGE_CHAPTER_WORD,
    LANGUAGE_VOICES,
    TTSSynthesisError,
    clean_text_for_tts,
    get_audio_job_status,
    get_voices_for_language,
    start_progressive_audio,
    synthesize_full_audio,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/audio", tags=["Audio Stories"])
MAX_STORIES_PER_GENRE = 10


def _raise_synthesis_error(exc: Exception) -> None:
    if isinstance(exc, TTSSynthesisError):
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    logger.warning("Audio synthesis endpoint failed (%s)", type(exc).__name__)
    raise HTTPException(
        status_code=500,
        detail="Audio narration is temporarily unavailable. Please try again shortly.",
    ) from exc


@router.get("/voices")
def list_voices(language: Optional[str] = None) -> dict:
    if language:
        return {"language": language, "voices": get_voices_for_language(language)}
    return {"voices_by_language": LANGUAGE_VOICES}


@router.get("/library")
def get_audio_library(
    language: str = "",
    genre: str = "",
    q: str = "",
    current_user: Optional[dict] = Depends(get_optional_user),
) -> dict:
    with db_session() as conn:
        sql = """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar,
                   (SELECT COUNT(*) FROM chapters c WHERE c.story_id = s.id) AS chapter_count,
                   (SELECT COALESCE(SUM(c.word_count), 0) FROM chapters c WHERE c.story_id = s.id) AS total_words
            FROM stories s
            JOIN users u ON u.id = s.author_id
            WHERE s.status = 'published'
        """
        params: list = []
        if language and language.lower() != "all":
            sql += " AND LOWER(s.language) = ?"
            params.append(language.strip().lower())
        if genre and genre.lower() != "all":
            sql += " AND LOWER(s.genre) = ?"
            params.append(genre.strip().lower())
        if q.strip():
            term = f"%{q.strip().lower()}%"
            sql += " AND (LOWER(s.title) LIKE ? OR LOWER(s.description) LIKE ? OR LOWER(u.display_name) LIKE ?)"
            params.extend([term, term, term])
        sql += " ORDER BY s.views_count DESC, COALESCE(s.published_at, s.created_at) DESC"

        rows = conn.execute(sql, params).fetchall()

        history_map = {}
        if current_user:
            hrows = conn.execute("SELECT * FROM audio_history WHERE user_id = ?", (current_user["id"],)).fetchall()
            for h in hrows:
                history_map[h["story_id"]] = {
                    "chapter_id": h["chapter_id"],
                    "position_seconds": h["position_seconds"],
                    "duration_seconds": h["duration_seconds"],
                    "playback_rate": h["playback_rate"],
                    "voice": h["voice"],
                    "last_listened_at": h["last_listened_at"],
                }

    items = []
    seen_ids: set[int] = set()
    genre_counts: dict[str, int] = {}

    for r in rows:
        sid = r["id"]
        if sid in seen_ids:
            continue
        gkey = (r["genre"] or "").strip().lower()
        if genre_counts.get(gkey, 0) >= MAX_STORIES_PER_GENRE:
            continue
        seen_ids.add(sid)
        genre_counts[gkey] = genre_counts.get(gkey, 0) + 1

        words = r["total_words"] or 250
        est_minutes = max(1, round(words / 135))
        items.append(
            {
                "id": r["id"],
                "title": r["title"],
                "description": r["description"],
                "genre": r["genre"],
                "language": r["language"],
                "cover_url": r["cover_url"],
                "author_id": r["author_id"],
                "author_name": r["author_name"],
                "chapter_count": r["chapter_count"],
                "estimated_audio_minutes": est_minutes,
                "avg_rating": round(float(r["avg_rating"] or 0.0), 2),
                "views_count": r["views_count"],
                "is_ai_generated": bool(r["is_ai_generated"]),
                "available_voices": get_voices_for_language(r["language"]),
                "resume_state": history_map.get(r["id"]),
            }
        )
    return {"stories": items}


def _split_display_paragraphs(content: str) -> list[str]:
    """Match frontend paragraph splitting `(content.split(/\\n{2,}/).filter(p => p.trim()))` exactly."""
    normalized = (content or "").replace("\r\n", "\n")
    return [p for p in re.split(r"\n{2,}", normalized) if p.strip()]


def _load_story_audio_text(payload: AudioSynthesizeRequest) -> tuple[str, str, str, list[dict[str, Any]]]:
    with db_session() as conn:
        story = conn.execute(
            "SELECT id, title, description, language FROM stories WHERE id = ?",
            (payload.story_id,),
        ).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")

        chapters = conn.execute(
            "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
            (payload.story_id,),
        ).fetchall()
        if not chapters:
            raise HTTPException(status_code=404, detail="This story has no chapters.")

        lang = story["language"] or "en"
        chapter_word = LANGUAGE_CHAPTER_WORD.get(lang, "Chapter")
        mode = "story" if payload.mode == "story" or payload.chapter_id is None else "chapter"
        sections: list[dict[str, Any]] = []

        if mode == "chapter":
            target_idx = next((idx for idx, c in enumerate(chapters) if c["id"] == payload.chapter_id), -1)
            if target_idx < 0:
                raise HTTPException(status_code=404, detail="Chapter not found.")
            target_chapter = chapters[target_idx]
            sections.append(
                {
                    "sec": "ch_title",
                    "ch": target_idx,
                    "p": 0,
                    "raw": target_chapter["title"],
                    "is_heading": True,
                }
            )
            for p_idx, para in enumerate(_split_display_paragraphs(target_chapter["content"])):
                sections.append(
                    {
                        "sec": "ch_body",
                        "ch": target_idx,
                        "p": p_idx,
                        "raw": para,
                        "is_heading": False,
                    }
                )
            full_text = f"{clean_text_for_tts(target_chapter['title'], is_heading=True)}\n\n{clean_text_for_tts(target_chapter['content'])}"
        else:
            sections.append(
                {
                    "sec": "story_title",
                    "ch": -1,
                    "p": 0,
                    "raw": story["title"],
                    "is_heading": True,
                }
            )
            parts = [clean_text_for_tts(story["title"], is_heading=True)]
            if story["description"] and story["description"].strip():
                sections.append(
                    {
                        "sec": "story_desc",
                        "ch": -1,
                        "p": 0,
                        "raw": story["description"],
                        "is_heading": False,
                    }
                )
                parts.append(clean_text_for_tts(story["description"]))
            for ch_idx, c in enumerate(chapters):
                sections.append(
                    {
                        "sec": "ch_num",
                        "ch": ch_idx,
                        "p": 0,
                        "raw": f"{chapter_word} {c['chapter_number']}.",
                        "speak_text": f"{chapter_word} {c['chapter_number']}.",
                        "is_heading": True,
                    }
                )
                sections.append(
                    {
                        "sec": "ch_title",
                        "ch": ch_idx,
                        "p": 0,
                        "raw": c["title"],
                        "is_heading": True,
                    }
                )
                for p_idx, para in enumerate(_split_display_paragraphs(c["content"])):
                    sections.append(
                        {
                            "sec": "ch_body",
                            "ch": ch_idx,
                            "p": p_idx,
                            "raw": para,
                            "is_heading": False,
                        }
                    )
                parts.append(
                    f"{chapter_word} {c['chapter_number']}: {clean_text_for_tts(c['title'], is_heading=True)}\n"
                    f"{clean_text_for_tts(c['content'])}"
                )
            full_text = "\n\n".join(p for p in parts if p)

    return mode, lang, full_text, sections


@router.post("/synthesize-start")
async def synthesize_audio_start(payload: AudioSynthesizeRequest) -> dict:
    mode, lang, full_text, sections = _load_story_audio_text(payload)
    try:
        result = await start_progressive_audio(
            story_id=payload.story_id,
            chapter_id=payload.chapter_id,
            mode=mode,
            full_text=full_text,
            language=lang,
            voice=payload.voice,
            rate=payload.rate,
            sections=sections,
        )
    except Exception as exc:
        _raise_synthesis_error(exc)

    return {
        "story_id": payload.story_id,
        "chapter_id": payload.chapter_id,
        "mode": mode,
        "language": lang,
        **result,
    }


@router.get("/job/{job_id}")
def get_synthesis_job(job_id: str) -> dict:
    job = get_audio_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Audio job not found.")
    return job


@router.post("/synthesize")
async def synthesize_audio(payload: AudioSynthesizeRequest) -> dict:
    mode, lang, full_text, sections = _load_story_audio_text(payload)

    try:
        result = await synthesize_full_audio(
            story_id=payload.story_id,
            chapter_id=payload.chapter_id,
            mode=mode,
            full_text=full_text,
            language=lang,
            voice=payload.voice,
            rate=payload.rate,
            sections=sections,
        )
    except Exception as exc:
        _raise_synthesis_error(exc)

    if mode == "chapter" and payload.chapter_id is not None:
        with db_session() as conn:
            conn.execute(
                """
                UPDATE chapters
                SET audio_url = ?, audio_voice = ?, audio_duration_seconds = ?
                WHERE id = ?
                """,
                (result["audio_url"], result["voice"], result["duration_seconds"], payload.chapter_id),
            )

    return {
        "story_id": payload.story_id,
        "chapter_id": payload.chapter_id,
        "mode": mode,
        "language": lang,
        **result,
    }


@router.get("/stream/{filename}")
def stream_audio_file(filename: str, request: Request):
    safe_name = Path(filename).name
    file_path = AUDIO_DIR / safe_name
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Audio file not found.")

    media_type = "audio/wav" if safe_name.lower().endswith(".wav") else "audio/mpeg"
    file_size = file_path.stat().st_size
    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(str(file_path), media_type=media_type, headers={"Accept-Ranges": "bytes"})

    try:
        units, rng = range_header.strip().split("=", 1)
        if units != "bytes":
            return FileResponse(str(file_path), media_type=media_type, headers={"Accept-Ranges": "bytes"})
        start_str, end_str = rng.split("-", 1)
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1
        end = min(end, file_size - 1)
        if start > end or start >= file_size:
            raise HTTPException(status_code=416, detail="Requested range not satisfiable")
    except ValueError:
        return FileResponse(str(file_path), media_type=media_type, headers={"Accept-Ranges": "bytes"})

    chunk_len = end - start + 1

    def iterfile():
        with open(file_path, "rb") as f:
            f.seek(start)
            remaining = chunk_len
            while remaining > 0:
                buf = f.read(min(65536, remaining))
                if not buf:
                    break
                remaining -= len(buf)
                yield buf

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(chunk_len),
        "Cache-Control": "public, max-age=86400",
    }
    return StreamingResponse(iterfile(), status_code=206, media_type=media_type, headers=headers)


@router.post("/progress")
def save_audio_progress(payload: AudioProgressRequest, user: dict = Depends(get_current_user)) -> dict:
    now = utc_now()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO audio_history (
                user_id, story_id, chapter_id, position_seconds, duration_seconds, playback_rate, voice, last_listened_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, story_id) DO UPDATE SET
                chapter_id = excluded.chapter_id,
                position_seconds = excluded.position_seconds,
                duration_seconds = CASE WHEN excluded.duration_seconds > 0 THEN excluded.duration_seconds ELSE audio_history.duration_seconds END,
                playback_rate = excluded.playback_rate,
                voice = CASE WHEN excluded.voice != '' THEN excluded.voice ELSE audio_history.voice END,
                last_listened_at = excluded.last_listened_at
            """,
            (
                user["id"],
                payload.story_id,
                payload.chapter_id,
                payload.position_seconds,
                payload.duration_seconds,
                payload.playback_rate,
                payload.voice,
                now,
            ),
        )
    return {"ok": True, "last_listened_at": now}
