from __future__ import annotations

import base64
import hashlib
import io
import re
import uuid
from abc import ABC, abstractmethod
from typing import Any, Optional

import httpx
from PIL import Image, ImageOps

from ..config import (
    DEFAULT_GEMINI_KEY,
    DEFAULT_HF_API_KEY,
    DEFAULT_IMAGE_PROVIDER,
    DEFAULT_OPENAI_BASE_URL,
    DEFAULT_OPENAI_KEY,
    DEFAULT_SD_WEBUI_URL,
    ILLUSTRATIONS_DIR,
)
from ..database import db_session, utc_now
from .ai_engine import _extract_json, _get_settings_dict, invoke_llm

GENRE_VISUAL_TONE: dict[str, str] = {
    "romance": "warm golden-hour cinematic photography mood, soft atmospheric depth, tender emotion",
    "horror": "moody chiaroscuro lighting, eerie fog, atmospheric shadows, gothic suspense film still",
    "thriller": "high-contrast noir cinematic lighting, dramatic rain-slicked surfaces, tense atmosphere",
    "mystery": "atmospheric lantern light, vintage details, misty architectural textures, investigative mood",
    "fantasy": "ethereal volumetric sunbeams, mythic landscape painting, rich textured fantasy cinema still",
    "science fiction": "sleek futuristic illumination, atmospheric nebula/horizon, crisp sci-fi film cinematography",
    "adventure": "sweeping natural vistas, vibrant expedition sunlight, dynamic wide-angle film still",
    "comedy": "bright expressive daylight, playful lively environment, warm storybook film still",
    "drama": "intimate natural window light, expressive emotional depth, realist cinema still",
    "crime": "gritty neo-noir shadows, wet city reflections, moody detective atmosphere",
    "historical fiction": "authentic period textures, warm candlelight and dusty sunbeams, painterly cinema frame",
    "mythology": "reverent ancient temple architecture, golden cosmic twilight, classic epic mural lighting",
    "family stories": "warm home golden light, natural heartfelt candid scene, gentle film tone",
    "emotional stories": "soft overcast monsoon haze, poignant quiet intimacy, delicate cinema still",
    "motivational": "crisp dawn horizon light, inspiring expansive vista, uplifting film frame",
    "children's stories": "charming storybook gouache & sunlit whimsy, safe wonder-filled scenery",
    "suspense": "low-key twilight shadows, half-lit doorway, quiet tension cinematography",
    "supernatural": "spectral twilight mist, bioluminescent aurora glow, mysterious surreal realism",
}


class ImageGenerationProvider(ABC):
    name: str = "none"

    @abstractmethod
    async def generate(self, prompt: str, aspect_ratio: str = "16:9") -> bytes:
        raise NotImplementedError


class GeminiImagenProvider(ImageGenerationProvider):
    name = "gemini-imagen"

    def __init__(self, api_key: str, model: str = "imagen-3.0-generate-002"):
        self.api_key = api_key
        self.model = model

    async def generate(self, prompt: str, aspect_ratio: str = "16:9") -> bytes:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.api_key)
        response = client.models.generate_images(
            model=self.model,
            prompt=prompt,
            config=types.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio=aspect_ratio,
                output_mime_type="image/png",
            ),
        )
        imgs = getattr(response, "generated_images", None) or []
        if not imgs or not getattr(imgs[0], "image", None) or not getattr(imgs[0].image, "image_bytes", None):
            raise RuntimeError("Gemini Imagen returned no image bytes.")
        return imgs[0].image.image_bytes


class OpenAIImageProvider(ImageGenerationProvider):
    name = "openai-images"

    def __init__(self, api_key: str, base_url: str, model: str = "gpt-image-1"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def generate(self, prompt: str, aspect_ratio: str = "16:9") -> bytes:
        size = "1536x1024" if aspect_ratio == "16:9" else "1024x1024"
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                f"{self.base_url}/images/generations",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "prompt": prompt, "n": 1, "size": size},
            )
            if resp.status_code != 200:
                raise RuntimeError(f"OpenAI image endpoint returned {resp.status_code}: {resp.text[:240]}")
            data = resp.json().get("data") or []
            if not data:
                raise RuntimeError("OpenAI image endpoint returned empty data.")
            first = data[0]
            if first.get("b64_json"):
                return base64.b64decode(first["b64_json"])
            if first.get("url"):
                r_img = await client.get(first["url"], timeout=45.0)
                r_img.raise_for_status()
                return r_img.content
        raise RuntimeError("OpenAI image response had neither b64_json nor url.")


class StableDiffusionWebUIProvider(ImageGenerationProvider):
    """Connects to Automatic1111 / Forge / compatible local WebUI (/sdapi/v1/txt2img)."""
    name = "sd-webui"

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    async def generate(self, prompt: str, aspect_ratio: str = "16:9") -> bytes:
        w, h = (960, 544) if aspect_ratio == "16:9" else (768, 768)
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{self.base_url}/sdapi/v1/txt2img",
                json={
                    "prompt": prompt,
                    "negative_prompt": "text, watermark, signature, blurry, deformed, collage",
                    "width": w,
                    "height": h,
                    "steps": 20,
                    "cfg_scale": 7.0,
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Local Stable Diffusion returned {resp.status_code}: {resp.text[:240]}")
            images = resp.json().get("images") or []
            if not images:
                raise RuntimeError("Local Stable Diffusion returned no image frames.")
            b64_str = images[0].split(",", 1)[-1]
            return base64.b64decode(b64_str)


class HuggingFaceImageProvider(ImageGenerationProvider):
    name = "huggingface-flux"

    def __init__(self, api_key: str, model: str = "black-forest-labs/FLUX.1-schnell"):
        self.api_key = api_key
        self.model = model

    async def generate(self, prompt: str, aspect_ratio: str = "16:9") -> bytes:
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                f"https://api-inference.huggingface.co/models/{self.model}",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"inputs": prompt},
            )
            if resp.status_code != 200:
                raise RuntimeError(f"HuggingFace inference returned {resp.status_code}: {resp.text[:240]}")
            return resp.content


def get_image_provider_status() -> dict[str, Any]:
    """Resolve active image-generation backend without ever exposing secret API credentials."""
    db_cfg = _get_settings_dict()
    configured = (db_cfg.get("image_provider") or DEFAULT_IMAGE_PROVIDER).strip().lower()
    gemini_key = db_cfg.get("gemini_api_key") or DEFAULT_GEMINI_KEY
    openai_key = db_cfg.get("openai_api_key") or DEFAULT_OPENAI_KEY
    openai_base = db_cfg.get("openai_base_url") or DEFAULT_OPENAI_BASE_URL
    sd_url = (db_cfg.get("sd_webui_url") or DEFAULT_SD_WEBUI_URL).strip()
    hf_key = (db_cfg.get("hf_api_key") or DEFAULT_HF_API_KEY).strip()

    resolved = "none"
    if configured == "auto":
        if gemini_key:
            resolved = "gemini"
        elif openai_key:
            resolved = "openai"
        elif sd_url:
            resolved = "sd_webui"
        elif hf_key:
            resolved = "huggingface"
    elif configured in ("gemini", "openai", "sd_webui", "huggingface", "none"):
        resolved = configured

    available = False
    if resolved == "gemini" and gemini_key:
        available = True
    elif resolved == "openai" and openai_key:
        available = True
    elif resolved == "sd_webui" and sd_url:
        available = True
    elif resolved == "huggingface" and hf_key:
        available = True
    else:
        resolved = "none"

    reason = (
        ""
        if available
        else (
            "No AI image-generation provider is configured on the backend. "
            "Configure GEMINI_API_KEY, OPENAI_API_KEY, HF_API_KEY, or a local SD_WEBUI_URL in backend .env/settings, "
            "or upload your own custom images directly into any scene."
        )
    )

    return {
        "configured_image_provider": configured,
        "active_image_provider": resolved,
        "available": available,
        "sd_configured": bool(sd_url),
        "hf_configured": bool(hf_key),
        "gemini_configured": bool(gemini_key),
        "openai_configured": bool(openai_key),
        "openai_base_url": openai_base,
        "reason": reason,
    }


def _resolve_provider_instance() -> tuple[Optional[ImageGenerationProvider], dict[str, Any]]:
    status = get_image_provider_status()
    if not status["available"]:
        return None, status

    db_cfg = _get_settings_dict()
    prov = status["active_image_provider"]
    if prov == "gemini":
        return GeminiImagenProvider(db_cfg.get("gemini_api_key") or DEFAULT_GEMINI_KEY), status
    if prov == "openai":
        return OpenAIImageProvider(
            db_cfg.get("openai_api_key") or DEFAULT_OPENAI_KEY,
            db_cfg.get("openai_base_url") or DEFAULT_OPENAI_BASE_URL,
        ), status
    if prov == "sd_webui":
        return StableDiffusionWebUIProvider((db_cfg.get("sd_webui_url") or DEFAULT_SD_WEBUI_URL).strip()), status
    if prov == "huggingface":
        return HuggingFaceImageProvider((db_cfg.get("hf_api_key") or DEFAULT_HF_API_KEY).strip()), status
    return None, status


def analyze_story_visual_scenes(
    *,
    story_title: str,
    genre: str,
    language: str,
    chapters: list[dict[str, Any]],
    characters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Identify 1-2 key visual scene transitions per chapter, keeping character consistency
    and building language-independent visual image prompts + native-language captions.
    """
    status = get_image_provider_status()
    clean_chapters = []
    for idx, ch in enumerate(chapters, start=1):
        raw_txt = (ch.get("content") or "").strip()
        paras = [p.strip() for p in re.split(r"\n{2,}", raw_txt) if p.strip()]
        if paras:
            clean_chapters.append(
                {
                    "chapter_number": int(ch.get("chapter_number") or idx),
                    "title": (ch.get("title") or f"Chapter {idx}").strip(),
                    "paragraphs": paras,
                }
            )

    if not clean_chapters:
        return {
            "character_style_guide": "",
            "scenes": [],
            "image_provider_status": status,
        }

    char_notes = "; ".join(
        f"{c.get('name', '')} ({c.get('role', '')}): {c.get('trait', '')}"
        for c in (characters or [])[:5]
        if isinstance(c, dict)
    )
    tone = GENRE_VISUAL_TONE.get((genre or "").strip().lower(), "cinematic atmospheric film still, rich detail")

    excerpt_lines = []
    for ch in clean_chapters[:4]:
        excerpt_lines.append(f"CHAPTER {ch['chapter_number']}: {ch['title']} (paragraphs: {len(ch['paragraphs'])})")
        for p_idx, p in enumerate(ch["paragraphs"][:6]):
            excerpt_lines.append(f"  [P{p_idx}] {p[:180]}")

    system_prompt = (
        "You are a film storyboard director. Analyze the story and select ONLY 1-2 pivotal visual scene transitions "
        "per chapter (never after every paragraph). Always write 'character_style_guide' and 'visual_prompt' in concise, "
        "vivid ENGLISH suitable for an AI image generator, matching the same character appearance across every scene. "
        f"Write 'caption' naturally in language code '{language}'. Return ONLY valid JSON briefly."
    )
    user_prompt = f"""
Story Title: {story_title}
Genre: {genre} (Visual style: {tone})
Story Language: {language}
Known Characters: {char_notes or 'Derive visual traits from the story text.'}

Chapters:
{chr(10).join(excerpt_lines)}

Return ONLY valid JSON:
{{
  "character_style_guide": "Consistent appearance description (clothing, age, signature colors, props)",
  "scenes": [
    {{
      "chapter_number": 1,
      "insert_after_paragraph": 0,
      "scene_title": "Short scene label",
      "visual_prompt": "Detailed cinematic English scene description including consistent character details, setting, action, and atmosphere (no embedded text)",
      "caption": "Brief reader-facing caption in language '{language}'"
    }}
  ]
}}
"""

    parsed: dict[str, Any] = {}
    try:
        raw, _, _ = invoke_llm(system_prompt, user_prompt, json_mode=True, max_tokens=450)
        parsed = _extract_json(raw)
    except Exception:
        parsed = {}

    guide = str(parsed.get("character_style_guide") or "").strip()
    if not guide and char_notes:
        guide = f"Consistent characters: {char_notes}"

    raw_scenes = parsed.get("scenes") if isinstance(parsed.get("scenes"), list) else []
    chapter_map = {c["chapter_number"]: c for c in clean_chapters}
    validated_scenes: list[dict[str, Any]] = []
    per_ch_count: dict[int, int] = {}

    for item in raw_scenes:
        if not isinstance(item, dict):
            continue
        ch_num = int(item.get("chapter_number") or 1)
        ch_info = chapter_map.get(ch_num)
        if not ch_info:
            continue
        if per_ch_count.get(ch_num, 0) >= 2:
            continue
        max_p = max(0, len(ch_info["paragraphs"]) - 1)
        after_p = max(0, min(max_p, int(item.get("insert_after_paragraph") or 0)))
        vprompt = str(item.get("visual_prompt") or "").strip()
        if not vprompt:
            continue
        full_prompt = f"{vprompt}. {guide}. Style: {tone}. No text or watermarks." if guide else f"{vprompt}. Style: {tone}. No text or watermarks."
        validated_scenes.append(
            {
                "chapter_number": ch_num,
                "insert_after_paragraph": after_p,
                "scene_title": str(item.get("scene_title") or ch_info["title"])[:90],
                "visual_prompt": full_prompt[:750],
                "caption": str(item.get("caption") or item.get("scene_title") or ch_info["title"])[:220],
            }
        )
        per_ch_count[ch_num] = per_ch_count.get(ch_num, 0) + 1

    # Guarantee one meaningful scene per chapter up to 3 chapters if LLM returned empty list
    if not validated_scenes:
        for ch in clean_chapters[:3]:
            mid_idx = max(0, (len(ch["paragraphs"]) - 1) // 2)
            snippet = ch["paragraphs"][mid_idx][:220]
            prompt = f"Storybook scene illustration for '{ch['title']}': {snippet}. {guide}. Style: {tone}. No text or watermarks."
            validated_scenes.append(
                {
                    "chapter_number": ch["chapter_number"],
                    "insert_after_paragraph": mid_idx,
                    "scene_title": ch["title"][:90],
                    "visual_prompt": prompt[:750],
                    "caption": ch["title"][:220],
                }
            )

    return {
        "character_style_guide": guide,
        "scenes": validated_scenes,
        "image_provider_status": status,
    }


async def generate_and_cache_scene_image(
    *,
    user_id: int,
    prompt: str,
    character_style: str = "",
    genre: str = "Drama",
    caption: str = "",
    story_id: Optional[int] = None,
    chapter_number: int = 1,
    aspect_ratio: str = "16:9",
    force_regenerate: bool = False,
) -> dict[str, Any]:
    """
    Generate and cache a genuine AI scene illustration via configured provider.
    Never claims success or writes a fake placeholder if the provider fails or is unconfigured.
    """
    provider_obj, status = _resolve_provider_instance()
    if provider_obj is None:
        return {
            "generated": False,
            "available": False,
            "provider": "none",
            "reason": status["reason"],
            "prompt": prompt,
        }

    tone = GENRE_VISUAL_TONE.get((genre or "").strip().lower(), "cinematic atmospheric film still")
    composed_prompt = prompt.strip()
    if character_style.strip() and character_style.strip().lower() not in composed_prompt.lower():
        composed_prompt = f"{composed_prompt}. {character_style.strip()}"
    if tone.split(",")[0] not in composed_prompt.lower():
        composed_prompt = f"{composed_prompt}. {tone}"

    cache_key = hashlib.sha256(
        f"v1:{provider_obj.name}:{aspect_ratio}:{composed_prompt}".encode("utf-8")
    ).hexdigest()[:16]
    out_name = (
        f"scene_{cache_key}_{uuid.uuid4().hex[:6]}.webp"
        if force_regenerate
        else f"scene_{cache_key}.webp"
    )
    out_path = ILLUSTRATIONS_DIR / out_name
    image_url = f"/storage/illustrations/{out_name}"

    if not force_regenerate and out_path.exists() and out_path.stat().st_size > 2048:
        with Image.open(out_path) as im:
            w, h = im.size
        return {
            "generated": True,
            "available": True,
            "cached": True,
            "provider": provider_obj.name,
            "image_url": image_url,
            "width": w,
            "height": h,
            "prompt": composed_prompt,
            "caption": caption,
        }

    try:
        raw_bytes = await provider_obj.generate(composed_prompt, aspect_ratio=aspect_ratio)
        im = Image.open(io.BytesIO(raw_bytes))
        im.verify()
        im = Image.open(io.BytesIO(raw_bytes))
        im = ImageOps.exif_transpose(im)
        im.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        im.save(out_path, format="WEBP", quality=88)
        w, h = im.size
        file_size = out_path.stat().st_size
    except Exception as exc:
        return {
            "generated": False,
            "available": True,
            "provider": provider_obj.name,
            "reason": f"Image generation failed ({provider_obj.name}): {exc}",
            "prompt": composed_prompt,
        }

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO story_images (
                user_id, story_id, chapter_number, image_url, source_type,
                caption, prompt, align, width_percent, mime_type, file_size, created_at
            ) VALUES (?, ?, ?, ?, 'ai_generated', ?, ?, 'center', 90, 'image/webp', ?, ?)
            """,
            (
                user_id,
                story_id,
                max(1, chapter_number),
                image_url,
                caption.strip()[:400],
                composed_prompt[:800],
                file_size,
                utc_now(),
            ),
        )
        image_id = cur.lastrowid

    return {
        "generated": True,
        "available": True,
        "cached": False,
        "provider": provider_obj.name,
        "image_id": image_id,
        "image_url": image_url,
        "width": w,
        "height": h,
        "prompt": composed_prompt,
        "caption": caption,
    }
