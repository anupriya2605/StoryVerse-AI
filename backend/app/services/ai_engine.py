from __future__ import annotations

import json
import logging
import random
import re
import time
from typing import Any, Iterator, Optional

import httpx

from ..config import (
    DEFAULT_AI_PROVIDER,
    DEFAULT_GEMINI_KEY,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    DEFAULT_OPENAI_BASE_URL,
    DEFAULT_OPENAI_KEY,
    DEFAULT_OPENAI_MODEL,
)
from ..database import db_session, utc_now

logger = logging.getLogger(__name__)

_GEMINI_MAX_ATTEMPTS = 3
_GEMINI_BASE_DELAY_SECONDS = 1.5
_GEMINI_NON_RETRYABLE_CODES = {400, 401, 403, 404}
_GEMINI_NON_RETRYABLE_STATUSES = {"UNAUTHENTICATED", "PERMISSION_DENIED", "INVALID_ARGUMENT", "NOT_FOUND"}
_GEMINI_RETRYABLE_CODES = {429, 503}
_GEMINI_RETRYABLE_STATUSES = {"RESOURCE_EXHAUSTED", "UNAVAILABLE"}
_GEMINI_NON_RETRYABLE_PHRASES = (
    "api key not valid",
    "api_key_invalid",
    "invalid api key",
    "unauthenticated",
    "permission denied",
    "permission_denied",
    "unauthorized",
    "not_found",
    "is not found",
    "no longer available",
    "invalid model",
)

LANGUAGE_INSTRUCTIONS = {
    "en": "Write naturally and expressively in English.",
    "ta": "Write naturally, idiomatically, and fluently in Tamil using Tamil script (தமிழ் எழுத்து). Do NOT transliterate into Latin letters; write genuine literary Tamil.",
    "hi": "Write naturally, idiomatically, and fluently in Hindi using Devanagari script (हिन्दी देवनागरी). Do NOT write Hinglish unless quoting dialogue; write genuine literary Hindi.",
    "te": "Write naturally, idiomatically, and fluently in Telugu using Telugu script (తెలుగు లిపి). Write genuine literary Telugu.",
    "ml": "Write naturally, idiomatically, and fluently in Malayalam using Malayalam script (മലയാളം ലിപി). Write genuine literary Malayalam.",
}

LENGTH_WORDS = {
    "short": "280-400 words per chapter",
    "medium": "450-650 words per chapter",
    "long": "750-1050 words per chapter",
}


class AIProviderError(RuntimeError):
    pass


class GeminiTemporaryError(AIProviderError):
    """Raised when Gemini fails with temporary 503 or repeated 429 errors after retries."""
    pass


def _get_settings_dict() -> dict[str, str]:
    with db_session() as conn:
        rows = conn.execute("SELECT key, value FROM system_settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def save_ai_settings(updates: dict[str, str]) -> None:
    now = utc_now()
    with db_session() as conn:
        for key, val in updates.items():
            conn.execute(
                """
                INSERT INTO system_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, val, now),
            )


def get_ai_runtime_config() -> dict[str, Any]:
    db_cfg = _get_settings_dict()
    provider = db_cfg.get("ai_provider") or DEFAULT_AI_PROVIDER
    ollama_url = db_cfg.get("ollama_url") or DEFAULT_OLLAMA_URL
    ollama_model = db_cfg.get("ollama_model") or DEFAULT_OLLAMA_MODEL
    gemini_key = db_cfg.get("gemini_api_key") or DEFAULT_GEMINI_KEY
    gemini_model = db_cfg.get("gemini_model") or DEFAULT_GEMINI_MODEL
    openai_key = db_cfg.get("openai_api_key") or DEFAULT_OPENAI_KEY
    openai_base_url = db_cfg.get("openai_base_url") or DEFAULT_OPENAI_BASE_URL
    openai_model = db_cfg.get("openai_model") or DEFAULT_OPENAI_MODEL

    ollama_models: list[str] = []
    ollama_online = False
    try:
        resp = httpx.get(f"{ollama_url.rstrip('/')}/api/tags", timeout=2.5)
        if resp.status_code == 200:
            ollama_online = True
            ollama_models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
            if ollama_models and ollama_model not in ollama_models:
                for candidate in ("qwen3.5:2b", "llama3.2:latest", "qwen3:1.7b", "qwen3.5:4b"):
                    if candidate in ollama_models:
                        ollama_model = candidate
                        break
                else:
                    ollama_model = ollama_models[0]
    except Exception:
        ollama_online = False

    resolved = provider
    if resolved == "auto":
        if gemini_key:
            resolved = "gemini"
        elif openai_key:
            resolved = "openai"
        elif ollama_online:
            resolved = "ollama"
        else:
            resolved = "none"

    return {
        "configured_provider": provider,
        "active_provider": resolved,
        "ollama_online": ollama_online,
        "ollama_url": ollama_url,
        "ollama_model": ollama_model,
        "ollama_models": ollama_models,
        "gemini_configured": bool(gemini_key),
        "gemini_model": gemini_model,
        "openai_configured": bool(openai_key),
        "openai_base_url": openai_base_url,
        "openai_model": openai_model,
        "_secrets": {
            "gemini_key": gemini_key,
            "openai_key": openai_key,
        },
    }


def _call_ollama(
    url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    max_tokens: int = 1600,
    temperature: Optional[float] = None,
) -> str:
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "think": False,
        "keep_alive": "15m",
        "options": {
            "temperature": 0.78 if temperature is None else temperature,
            "num_predict": max_tokens,
        },
    }
    if json_mode:
        payload["format"] = "json"

    try:
        resp = httpx.post(f"{url.rstrip('/')}/api/chat", json=payload, timeout=180.0)
        if resp.status_code != 200:
            raise AIProviderError(f"Ollama returned status {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        content = (data.get("message", {}).get("content", "") or "").strip()
        if not content:
            raise AIProviderError("Ollama returned an empty response. Please check your local model configuration and retry.")
        return content
    except httpx.TimeoutException as exc:
        raise AIProviderError("AI generation timed out waiting for Ollama. Try fewer chapters or a shorter story length.") from exc
    except httpx.HTTPError as exc:
        raise AIProviderError(f"Could not connect to local Ollama at {url}: {exc}") from exc


def redact_secret_text(text: str, *extra_secrets: str) -> str:
    """Scrub API keys, bearer tokens, and key query parameters from log or error messages."""
    out = str(text or "")
    for secret in sorted({s for s in extra_secrets if s and len(s) >= 4}, key=len, reverse=True):
        out = out.replace(secret, "[REDACTED]")
    out = re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[REDACTED_API_KEY]", out)
    out = re.sub(r"([?&]key=)[^&\s\"']+", r"\1[REDACTED]", out, flags=re.IGNORECASE)
    out = re.sub(r"(Bearer\s+)[^\s\"']+", r"\1[REDACTED]", out, flags=re.IGNORECASE)
    out = re.sub(r"(x-goog-api-key['\":\s=]+)[^\s\"',}]+", r"\1[REDACTED]", out, flags=re.IGNORECASE)
    return out


def _extract_gemini_error_info(exc: Exception) -> tuple[Optional[int], str]:
    """Extract numeric HTTP status code and normalized status name from a Gemini SDK exception."""
    raw_code = getattr(exc, "code", None)
    if raw_code is None:
        raw_code = getattr(exc, "status_code", None)
    if raw_code is None:
        resp = getattr(exc, "response", None)
        raw_code = getattr(resp, "status_code", None) if resp is not None else None
    code: Optional[int] = None
    try:
        if raw_code is not None:
            code = int(raw_code)
    except (TypeError, ValueError):
        code = None
    status = str(getattr(exc, "status", "") or "").strip().upper()
    return code, status


def _is_retryable_gemini_error(exc: Exception) -> bool:
    """Return True only for temporary Gemini 429/503 errors; never retry auth or invalid model errors."""
    code, status = _extract_gemini_error_info(exc)
    if code in _GEMINI_NON_RETRYABLE_CODES or status in _GEMINI_NON_RETRYABLE_STATUSES:
        return False

    msg_lower = str(exc).lower()
    if any(phrase in msg_lower for phrase in _GEMINI_NON_RETRYABLE_PHRASES):
        return False

    if code in _GEMINI_RETRYABLE_CODES or status in _GEMINI_RETRYABLE_STATUSES:
        return True

    if code is None and (
        re.search(r"\b(429|503)\b", msg_lower)
        or "resource_exhausted" in msg_lower
        or "unavailable" in msg_lower
        or "high demand" in msg_lower
    ):
        return True

    return False


def _call_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    temperature: Optional[float] = None,
) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    cfg_kwargs: dict[str, Any] = {
        "system_instruction": system_prompt,
        "temperature": 0.8 if temperature is None else temperature,
    }
    if json_mode:
        cfg_kwargs["response_mime_type"] = "application/json"
    gen_config = types.GenerateContentConfig(**cfg_kwargs)

    last_exc: Optional[Exception] = None
    for attempt in range(1, _GEMINI_MAX_ATTEMPTS + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=user_prompt,
                config=gen_config,
            )
            text = (getattr(response, "text", None) or "").strip()
            if not text:
                raise AIProviderError("Gemini returned an empty response.")
            return text
        except AIProviderError:
            raise
        except Exception as exc:
            last_exc = exc
            if _is_retryable_gemini_error(exc) and attempt < _GEMINI_MAX_ATTEMPTS:
                code, status = _extract_gemini_error_info(exc)
                delay = _GEMINI_BASE_DELAY_SECONDS * (2 ** (attempt - 1)) + random.uniform(0.0, 0.35)
                logger.warning(
                    "Gemini temporary error (attempt %d/%d, model=%s, code=%s, status=%s); retrying in %.2fs",
                    attempt,
                    _GEMINI_MAX_ATTEMPTS,
                    model,
                    code,
                    status or "UNKNOWN",
                    delay,
                )
                time.sleep(delay)
                continue
            safe_msg = redact_secret_text(str(exc), api_key)
            logger.error("Gemini API request failed (attempt %d/%d, model=%s): %s", attempt, _GEMINI_MAX_ATTEMPTS, model, safe_msg)
            if _is_retryable_gemini_error(exc):
                raise GeminiTemporaryError(f"Gemini API request failed: {safe_msg}") from exc
            raise AIProviderError(f"Gemini API request failed: {safe_msg}") from exc

    safe_msg = redact_secret_text(str(last_exc or "Unknown error"), api_key)
    if last_exc and _is_retryable_gemini_error(last_exc):
        raise GeminiTemporaryError(f"Gemini API request failed: {safe_msg}") from last_exc
    raise AIProviderError(f"Gemini API request failed: {safe_msg}") from last_exc


def _call_openai(
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    max_tokens: int = 1600,
    temperature: Optional[float] = None,
) -> str:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.8 if temperature is None else temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        resp = httpx.post(f"{base_url.rstrip('/')}/chat/completions", headers=headers, json=payload, timeout=120.0)
        if resp.status_code != 200:
            raise AIProviderError(f"OpenAI-compatible API error ({resp.status_code}): {resp.text[:300]}")
        data = resp.json()
        text = (data["choices"][0]["message"]["content"] or "").strip()
        if not text:
            raise AIProviderError("OpenAI-compatible API returned an empty response.")
        return text
    except httpx.TimeoutException as exc:
        raise AIProviderError("OpenAI-compatible API request timed out.") from exc
    except httpx.HTTPError as exc:
        raise AIProviderError(f"OpenAI API network error: {exc}") from exc


def _resolve_ollama_fallback_model(cfg: dict[str, Any]) -> Optional[str]:
    """Verify Ollama is online and has a usable installed model before falling back."""
    if not cfg.get("ollama_online"):
        return None
    installed = [m for m in (cfg.get("ollama_models") or []) if m]
    if not installed:
        return None
    preferred = (cfg.get("ollama_model") or "").strip()
    if preferred and preferred in installed:
        return preferred
    return installed[0]


def invoke_llm(
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    max_tokens: int = 1600,
    provider_override: Optional[str] = None,
    model_override: Optional[str] = None,
    temperature: Optional[float] = None,
) -> tuple[str, str, str]:
    cfg = get_ai_runtime_config()
    provider = provider_override or cfg["active_provider"]
    if provider == "auto":
        provider = cfg["active_provider"]

    secrets = cfg["_secrets"]
    if provider == "gemini":
        if not secrets["gemini_key"]:
            raise AIProviderError("Gemini API key is not configured.")
        model = model_override or cfg["gemini_model"]
        try:
            text = _call_gemini(
                secrets["gemini_key"],
                model,
                system_prompt,
                user_prompt,
                json_mode=json_mode,
                temperature=temperature,
            )
            return text, "gemini", model
        except GeminiTemporaryError as gemini_exc:
            fallback_model = _resolve_ollama_fallback_model(cfg)
            if not fallback_model:
                logger.warning(
                    "Gemini temporarily unavailable and no local Ollama fallback is ready: %s",
                    redact_secret_text(str(gemini_exc), secrets["gemini_key"]),
                )
                raise AIProviderError(
                    "AI service is temporarily busy due to high Gemini demand, and local Ollama fallback is unavailable. Please retry in a moment."
                ) from gemini_exc

            logger.warning(
                "Gemini temporarily unavailable (%s); falling back to local Ollama model=%s",
                redact_secret_text(str(gemini_exc), secrets["gemini_key"]),
                fallback_model,
            )
            try:
                text = _call_ollama(
                    cfg["ollama_url"],
                    fallback_model,
                    system_prompt,
                    user_prompt,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
                return text, "ollama", fallback_model
            except AIProviderError as ollama_exc:
                logger.warning("Local Ollama fallback failed (model=%s): %s", fallback_model, ollama_exc)
                raise AIProviderError(
                    "AI service is temporarily busy (Gemini is experiencing high demand and local Ollama fallback could not complete the request). Please retry in a moment."
                ) from ollama_exc

    if provider == "openai":
        if not secrets["openai_key"]:
            raise AIProviderError("OpenAI API key is not configured.")
        model = model_override or cfg["openai_model"]
        text = _call_openai(secrets["openai_key"], cfg["openai_base_url"], model, system_prompt, user_prompt, json_mode=json_mode, max_tokens=max_tokens, temperature=temperature)
        return text, "openai", model

    if provider == "ollama" or cfg["ollama_online"]:
        fallback_model = model_override or _resolve_ollama_fallback_model(cfg)
        if not fallback_model:
            raise AIProviderError("Local Ollama is unavailable or has no models installed. Please start Ollama and retry.")
        text = _call_ollama(cfg["ollama_url"], fallback_model, system_prompt, user_prompt, json_mode=json_mode, max_tokens=max_tokens, temperature=temperature)
        return text, "ollama", fallback_model

    raise AIProviderError(
        "No AI provider is active. Start local Ollama or configure a Gemini / OpenAI API key in AI Writer settings."
    )


def _extract_json(raw: str) -> dict[str, Any]:
    """Robustly parse JSON from LLM output, repairing common truncation or newline issues."""
    cleaned = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*)\s*```", cleaned, re.DOTALL)
    if fenced:
        cleaned = fenced.group(1).strip()
    else:
        start = cleaned.find("{")
        if start != -1:
            cleaned = cleaned[start:]

    # Try strict first, then non-strict (allows unescaped control chars)
    for strict in (True, False):
        try:
            obj = json.loads(cleaned, strict=strict)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass

    # Trim trailing text past last brace and remove trailing commas
    end = cleaned.rfind("}")
    if end != -1:
        candidate = re.sub(r",\s*([}\]])", r"\1", cleaned[: end + 1])
        try:
            obj = json.loads(candidate, strict=False)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass

    # Repair truncated JSON (strip incomplete trailing field, close quotes/brackets/braces cleanly)
    repaired = cleaned.rstrip()
    # Fix unescaped inner newlines/tabs cleanly if present inside strings
    if repaired.count('"') % 2 == 1:
        repaired += '"'
    repaired = re.sub(r",\s*\"[^\"]*\":\s*\"[^\"]*$", "", repaired)
    repaired = re.sub(r",\s*$", "", repaired)
    open_sq = repaired.count("[") - repaired.count("]")
    open_curly = repaired.count("{") - repaired.count("}")
    # Close inner object before array if needed
    if open_sq > 0 and open_curly > 1:
        repaired += "}"
        open_curly -= 1
    repaired += "]" * max(0, open_sq) + "}" * max(0, open_curly)
    repaired = re.sub(r",\s*([}\]])", r"\1", repaired)

    obj = json.loads(repaired, strict=False)
    if not isinstance(obj, dict):
        raise ValueError("Parsed output is not a JSON object.")
    return obj


def _generate_blueprint_only(
    *,
    genre: str,
    language: str,
    title: str,
    incident: str,
    description: str,
    num_chapters: int,
    writing_style: str,
    provider: Optional[str],
    model: Optional[str],
) -> tuple[dict[str, Any], str, str]:
    lang_rule = LANGUAGE_INSTRUCTIONS.get(language, LANGUAGE_INSTRUCTIONS["en"])
    system_prompt = (
        "You are an acclaimed multilingual novelist for StoryVerse AI. "
        f"{lang_rule} Return ONLY valid compact JSON."
    )
    prompt = f"""
Plan an original fictional story based on:
- Genre: {genre}
- Language: {language}
- Requested Title: {title or 'Create an evocative title'}
- Incident / Idea: {incident}
- Author Notes: {description or 'Expand naturally around the incident'}
- Number of Chapters: {num_chapters}
- Writing Style: {writing_style}

Return ONLY valid JSON:
{{
  "title": "Story title",
  "short_description": "2-3 sentence summary",
  "tags": ["tag1", "tag2", "tag3", "tag4"],
  "main_characters": [
    {{"name": "Name", "role": "Protagonist/Ally/Antagonist", "trait": "Brief character sketch"}}
  ],
  "story_beginning": "How the story opens",
  "main_conflict": "Core struggle and tension",
  "climax": "Peak turning point",
  "ending": "Story resolution",
  "chapter_outlines": [
    {{"chapter_number": 1, "title": "Chapter title", "beat": "1-2 sentence plot beat"}}
  ]
}}
Include exactly {num_chapters} items in "chapter_outlines".
"""
    last_exc: Exception | None = None
    bp: dict[str, Any] | None = None
    used_provider = ""
    used_model = ""
    for _attempt in range(2):
        raw, used_provider, used_model = invoke_llm(
            system_prompt,
            prompt,
            json_mode=True,
            max_tokens=950,
            provider_override=provider,
            model_override=model,
        )
        try:
            bp = _extract_json(raw)
            break
        except Exception as exc:
            last_exc = exc
    if bp is None:
        raise AIProviderError(f"AI could not produce a valid story plan. Please try again. ({last_exc})") from last_exc

    story_title = (bp.get("title") or title or "Untitled Story").strip()
    outlines = bp.get("chapter_outlines") or []
    normalized_bp = {
        "title": story_title,
        "short_description": (bp.get("short_description") or f"{bp.get('story_beginning', '')} {bp.get('main_conflict', '')}").strip(),
        "tags": bp.get("tags") or [genre.lower(), language],
        "main_characters": bp.get("main_characters") or [],
        "story_beginning": (bp.get("story_beginning") or "").strip(),
        "main_conflict": (bp.get("main_conflict") or "").strip(),
        "climax": (bp.get("climax") or "").strip(),
        "ending": (bp.get("ending") or "").strip(),
        "chapter_outlines": outlines,
    }
    return normalized_bp, used_provider, used_model


def generate_story_stream(
    *,
    genre: str,
    language: str,
    title: str,
    incident: str,
    description: str,
    num_chapters: int,
    story_length: str,
    writing_style: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Iterator[dict[str, Any]]:
    """Yield incremental blueprint and chapter events so UI displays generated content immediately."""
    yield {"event": "status", "message": "Crafting story title, characters, and plot outline..."}

    bp, used_provider, used_model = _generate_blueprint_only(
        genre=genre,
        language=language,
        title=title,
        incident=incident,
        description=description,
        num_chapters=num_chapters,
        writing_style=writing_style,
        provider=provider,
        model=model,
    )

    yield {
        "event": "blueprint",
        "provider": used_provider,
        "model": used_model,
        **bp,
    }

    outlines = bp["chapter_outlines"]
    chars_summary = "; ".join(
        f"{c.get('name', 'Character')} ({c.get('role', 'Role')}): {c.get('trait', '')}"
        for c in bp["main_characters"][:4]
        if isinstance(c, dict)
    )
    prev_summary = f"Opening premise: {bp['story_beginning']}"
    chapters: list[dict[str, Any]] = []

    for ch_idx in range(1, num_chapters + 1):
        yield {"event": "status", "message": f"Writing Chapter {ch_idx} of {num_chapters}..."}
        outline = outlines[ch_idx - 1] if len(outlines) >= ch_idx and isinstance(outlines[ch_idx - 1], dict) else {}
        ch_title_hint = (outline.get("title") or f"Chapter {ch_idx}").strip()
        ch_beat = (
            outline.get("beat")
            or (bp["story_beginning"] if ch_idx == 1 else (bp["ending"] if ch_idx == num_chapters else bp["main_conflict"]))
        )
        ch_data = generate_single_chapter(
            story_title=bp["title"],
            genre=genre,
            language=language,
            writing_style=writing_style,
            story_length=story_length,
            chapter_number=ch_idx,
            chapter_title=ch_title_hint,
            previous_summary=(
                f"Characters: {chars_summary}\n"
                f"Overall Conflict: {bp['main_conflict']}\n"
                f"Prior Events: {prev_summary}\n"
                f"This Chapter Beat: {ch_beat}\n"
                f"Climax/Ending Arc: {bp['climax']} -> {bp['ending']}"
            ),
            guidance=f"Write Chapter {ch_idx} of {num_chapters} with engaging scenes, dialogue, and sensory detail.",
            mode="generate",
            provider=used_provider,
            model=used_model,
        )
        ch_provider = ch_data.pop("provider", None)
        ch_model = ch_data.pop("model", None)
        if ch_provider:
            used_provider = ch_provider
        if ch_model:
            used_model = ch_model
        chapters.append(ch_data)
        prev_summary = f"{prev_summary}\nCh {ch_idx}: {ch_data['summary']}"[-900:]
        yield {"event": "chapter", "chapter": ch_data}

    yield {
        "event": "complete",
        **bp,
        "chapters": chapters,
        "provider": used_provider,
        "model": used_model,
    }


def generate_structured_story(
    *,
    genre: str,
    language: str,
    title: str,
    incident: str,
    description: str,
    num_chapters: int,
    story_length: str,
    writing_style: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> dict[str, Any]:
    final_payload: Optional[dict[str, Any]] = None
    for item in generate_story_stream(
        genre=genre,
        language=language,
        title=title,
        incident=incident,
        description=description,
        num_chapters=num_chapters,
        story_length=story_length,
        writing_style=writing_style,
        provider=provider,
        model=model,
    ):
        if item.get("event") == "complete":
            final_payload = dict(item)
            final_payload.pop("event", None)
    if not final_payload:
        raise AIProviderError("AI story generation did not return any story content.")
    return final_payload


def generate_single_chapter(
    *,
    story_title: str,
    genre: str,
    language: str,
    writing_style: str,
    story_length: str,
    chapter_number: int,
    chapter_title: str = "",
    previous_summary: str = "",
    guidance: str = "",
    existing_content: str = "",
    mode: str = "generate",
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> dict[str, Any]:
    lang_rule = LANGUAGE_INSTRUCTIONS.get(language, LANGUAGE_INSTRUCTIONS["en"])
    length_desc = LENGTH_WORDS.get(story_length, LENGTH_WORDS["medium"])

    system_prompt = (
        f"You are an acclaimed multilingual fiction author. {lang_rule} "
        "Write vivid, complete narrative prose with character dialogue and clear paragraph breaks."
    )

    action_desc = {
        "generate": "Write a complete, immersive new chapter.",
        "regenerate": "Reimagine and rewrite this chapter with fresh vivid prose while respecting the plot beat.",
        "continue": "Seamlessly continue the narrative right after the previous text, advancing character arcs and tension.",
    }.get(mode, "Write a complete, immersive chapter.")

    user_prompt = f"""
Task: {action_desc}
Story Title: {story_title or 'Untitled'}
Genre: {genre}
Style: {writing_style}
Target Length: {length_desc}
Chapter Number: {chapter_number}
Suggested Chapter Title: {chapter_title or f'Chapter {chapter_number}'}
Context & Beat: {previous_summary or 'Advance the main story naturally.'}
Author Guidance: {guidance or 'Maintain strong pacing, dialogue, and sensory imagery.'}
{f'Previous / Existing Chapter Text:{chr(10)}{existing_content[:2200]}' if existing_content else ''}

Format your response clearly as:
TITLE: <chapter title in target language>
SUMMARY: <1-2 sentence summary>
CONTENT:
<full chapter prose separated by blank lines>
"""
    ch_tokens = {"short": 360, "medium": 620, "long": 960}.get(story_length, 620)
    raw, used_provider, used_model = invoke_llm(
        system_prompt,
        user_prompt,
        json_mode=False,
        max_tokens=ch_tokens,
        provider_override=provider,
        model_override=model,
    )

    title_out = (chapter_title or f"Chapter {chapter_number}").strip()
    summary_out = ""
    content_out = raw.strip()

    # Extract structured header markers cleanly (or JSON if model returned JSON)
    if content_out.startswith("{"):
        try:
            parsed = _extract_json(content_out)
            title_out = (parsed.get("title") or title_out).strip()
            summary_out = (parsed.get("summary") or "").strip()
            content_out = (parsed.get("content") or content_out).strip()
        except Exception:
            pass
    else:
        title_match = re.search(r"(?im)^TITLE:\s*(.+)$", content_out)
        summary_match = re.search(r"(?im)^SUMMARY:\s*(.+)$", content_out)
        content_match = re.search(r"(?is)CONTENT:\s*(.+)$", content_out)
        if title_match:
            title_out = title_match.group(1).strip().strip('"')
        if summary_match:
            summary_out = summary_match.group(1).strip()
        if content_match:
            content_out = content_match.group(1).strip()
        else:
            # Strip TITLE/SUMMARY prefix lines if CONTENT header was omitted
            content_out = re.sub(r"(?im)^(?:TITLE|SUMMARY):.*\n?", "", content_out).strip()

    if not content_out:
        raise AIProviderError("AI returned empty chapter text. Please try regenerating this chapter.")

    if not summary_out:
        summary_out = content_out.splitlines()[0][:180]

    return {
        "chapter_number": chapter_number,
        "title": title_out,
        "summary": summary_out,
        "content": content_out,
        "provider": used_provider,
        "model": used_model,
    }


def translate_text(
    *,
    target_language: str,
    text: str,
    genre: str = "Drama",
    context: str = "",
) -> dict[str, Any]:
    lang_rule = LANGUAGE_INSTRUCTIONS.get(target_language, LANGUAGE_INSTRUCTIONS["en"])
    system_prompt = (
        f"You are an expert literary translator for StoryVerse AI. "
        f"{lang_rule} "
        f"Preserve the emotional tone, imagery, dialogue, and paragraph breaks within the {genre} genre."
    )
    user_prompt = (
        f"Translate the following story text faithfully and naturally into language code '{target_language}'.\n"
        "Return ONLY the translated text without commentary or notes.\n"
        f"{f'Context:{chr(10)}{context[:600]}{chr(10)}' if context else ''}"
        f"Text:\n{text}"
    )

    budget = min(1300, max(220, int(len(text) * 1.15) + 120))
    output_text, used_provider, used_model = invoke_llm(system_prompt, user_prompt, json_mode=False, max_tokens=budget)
    return {
        "output_text": output_text.strip(),
        "provider": used_provider,
        "model": used_model,
    }


def translate_story_metadata(*, target_language: str, title: str, description: str, genre: str) -> tuple[str, str]:
    """Translate story title and short description in a single compact LLM request."""
    lang_rule = LANGUAGE_INSTRUCTIONS.get(target_language, LANGUAGE_INSTRUCTIONS["en"])
    system_prompt = f"You are a concise literary translator. {lang_rule}"
    user_prompt = (
        f"Translate both lines into language '{target_language}' (genre: {genre}).\n"
        "Format strictly as:\nTITLE: <translated title>\nDESCRIPTION: <translated description>\n\n"
        f"TITLE: {title}\nDESCRIPTION: {description}"
    )
    raw, _, _ = invoke_llm(system_prompt, user_prompt, json_mode=False, max_tokens=260)
    t_match = re.search(r"(?im)^TITLE:\s*(.+)$", raw)
    d_match = re.search(r"(?is)DESCRIPTION:\s*(.+)$", raw)
    out_title = (t_match.group(1).strip() if t_match else raw.splitlines()[0].strip()) or title
    out_desc = (d_match.group(1).strip() if d_match else description) or description
    return out_title[:190], out_desc[:1900]


def translate_chapter_bundle(*, target_language: str, chapter_title: str, content: str, genre: str, story_title: str) -> tuple[str, str]:
    """Translate a chapter title and body in a single LLM request."""
    lang_rule = LANGUAGE_INSTRUCTIONS.get(target_language, LANGUAGE_INSTRUCTIONS["en"])
    system_prompt = f"You are a fluent literary translator. {lang_rule} Genre: {genre}. Story: {story_title}."
    user_prompt = (
        f"Translate cleanly into language '{target_language}'. Keep paragraph breaks.\n"
        "Format strictly as:\nTITLE: <translated chapter title>\nCONTENT:\n<translated chapter prose>\n\n"
        f"TITLE: {chapter_title}\nCONTENT:\n{content[:2600]}"
    )
    budget = min(850, max(280, int(len(content) * 0.85) + 120))
    raw, _, _ = invoke_llm(system_prompt, user_prompt, json_mode=False, max_tokens=budget)
    t_match = re.search(r"(?im)^TITLE:\s*(.+)$", raw)
    c_match = re.search(r"(?is)CONTENT:\s*(.+)$", raw)
    out_title = (t_match.group(1).strip() if t_match else chapter_title) or chapter_title
    out_content = (c_match.group(1).strip() if c_match else re.sub(r"(?im)^TITLE:.*\n?", "", raw).strip()) or content
    return out_title[:190], out_content
