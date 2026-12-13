from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..database import db_session
from ..deps import get_current_user
from ..schemas import (
    AIAnalyzeScenesRequest,
    AIChapterRequest,
    AIGenerateSceneImageRequest,
    AIGrammarCheckRequest,
    AITranslateRequest,
    AIWriterGenerateRequest,
)
from ..services.grammar_service import run_grammar_and_writing_check
from ..services.ai_engine import (
    AIProviderError,
    generate_single_chapter,
    generate_story_stream,
    generate_structured_story,
    get_ai_runtime_config,
    save_ai_settings,
    translate_text,
)
from ..services.image_gen import (
    analyze_story_visual_scenes,
    generate_and_cache_scene_image,
    get_image_provider_status,
)

router = APIRouter(prefix="/api/ai", tags=["AI Writer"])


class AIConfigUpdate(BaseModel):
    ai_provider: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: Optional[str] = None
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_base_url: Optional[str] = None
    openai_model: Optional[str] = None
    image_provider: Optional[str] = None
    sd_webui_url: Optional[str] = None
    hf_api_key: Optional[str] = None


@router.get("/status")
def get_ai_status() -> dict[str, Any]:
    cfg = get_ai_runtime_config()
    cfg.pop("_secrets", None)
    cfg["image_provider_status"] = get_image_provider_status()
    return cfg


@router.put("/config")
def update_ai_config(payload: AIConfigUpdate, user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can update backend AI and image provider credentials.")
    updates: dict[str, str] = {}
    for field in (
        "ai_provider",
        "ollama_url",
        "ollama_model",
        "gemini_model",
        "openai_base_url",
        "openai_model",
        "image_provider",
        "sd_webui_url",
    ):
        val = getattr(payload, field)
        if val is not None:
            updates[field] = val.strip()
    if payload.gemini_api_key is not None and payload.gemini_api_key.strip():
        updates["gemini_api_key"] = payload.gemini_api_key.strip()
    if payload.openai_api_key is not None and payload.openai_api_key.strip():
        updates["openai_api_key"] = payload.openai_api_key.strip()
    if payload.hf_api_key is not None and payload.hf_api_key.strip():
        updates["hf_api_key"] = payload.hf_api_key.strip()

    if updates:
        save_ai_settings(updates)
    cfg = get_ai_runtime_config()
    cfg.pop("_secrets", None)
    cfg["image_provider_status"] = get_image_provider_status()
    return cfg


@router.post("/writer/generate")
def ai_writer_generate(
    payload: AIWriterGenerateRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        result = generate_structured_story(
            genre=payload.genre,
            language=payload.language,
            title=payload.title or "",
            incident=payload.incident,
            description=payload.description or "",
            num_chapters=payload.num_chapters,
            story_length=payload.story_length,
            writing_style=payload.writing_style,
            provider=payload.provider,
            model=payload.model,
        )
        return result
    except AIProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/writer/generate-stream")
def ai_writer_generate_stream(
    payload: AIWriterGenerateRequest,
    user: dict = Depends(get_current_user),
):
    def event_stream():
        try:
            for item in generate_story_stream(
                genre=payload.genre,
                language=payload.language,
                title=payload.title or "",
                incident=payload.incident,
                description=payload.description or "",
                num_chapters=payload.num_chapters,
                story_length=payload.story_length,
                writing_style=payload.writing_style,
                provider=payload.provider,
                model=payload.model,
            ):
                yield json.dumps(item, ensure_ascii=False) + "\n"
        except AIProviderError as exc:
            yield json.dumps({"event": "error", "detail": str(exc)}, ensure_ascii=False) + "\n"
        except Exception as exc:
            yield json.dumps({"event": "error", "detail": f"Unexpected generation error: {exc}"}, ensure_ascii=False) + "\n"

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


@router.post("/writer/chapter")
def ai_writer_chapter(
    payload: AIChapterRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        ch = generate_single_chapter(
            story_title=payload.story_title,
            genre=payload.genre,
            language=payload.language,
            writing_style=payload.writing_style,
            story_length=payload.story_length,
            chapter_number=payload.chapter_number,
            chapter_title=payload.chapter_title or "",
            previous_summary=payload.previous_summary or "",
            guidance=payload.guidance or "",
            existing_content=payload.existing_content or "",
            mode=payload.mode,
        )
        return {"chapter": ch}
    except AIProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/translate")
def translate_passage(
    payload: AITranslateRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        res = translate_text(
            target_language=payload.language,
            text=payload.text,
            genre=payload.genre,
            context=payload.context or "",
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "language": payload.language,
        "output_text": res["output_text"],
        "provider": res["provider"],
        "model": res["model"],
    }


@router.post("/writer/analyze-scenes")
def api_analyze_story_scenes(
    payload: AIAnalyzeScenesRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    chapters_data = [
        {"chapter_number": ch.chapter_number or idx, "title": ch.title, "content": ch.content}
        for idx, ch in enumerate(payload.chapters, start=1)
    ]
    return analyze_story_visual_scenes(
        story_title=payload.story_title,
        genre=payload.genre,
        language=payload.language,
        chapters=chapters_data,
        characters=payload.characters,
    )


@router.post("/writer/generate-image")
async def api_generate_scene_image(
    payload: AIGenerateSceneImageRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    return await generate_and_cache_scene_image(
        user_id=user["id"],
        prompt=payload.prompt,
        character_style=payload.character_style,
        genre=payload.genre,
        caption=payload.caption,
        story_id=payload.story_id,
        chapter_number=payload.chapter_number,
        aspect_ratio=payload.aspect_ratio,
        force_regenerate=payload.force_regenerate,
    )


@router.post("/writer/grammar-check")
def api_grammar_check(
    payload: AIGrammarCheckRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    if payload.story_id is not None:
        with db_session() as conn:
            story = conn.execute(
                "SELECT id, author_id, status FROM stories WHERE id = ?",
                (payload.story_id,),
            ).fetchone()
        if not story:
            raise HTTPException(status_code=404, detail="Story not found.")
        if story["author_id"] != user["id"] and user.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail="You can only run AI grammar checks on your own drafts or published stories.",
            )

    try:
        return run_grammar_and_writing_check(
            content_html=payload.content_html,
            content=payload.content,
            language=payload.language,
            mode=payload.mode,
            chapter_title=payload.chapter_title or "",
            genre=payload.genre,
            writing_style=payload.writing_style or "",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
