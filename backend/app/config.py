from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

# Load .env if present in backend or project root
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BASE_DIR / ".env")

ENVIRONMENT = (
    os.getenv("STORYVERSE_ENV")
    or os.getenv("ENV")
    or os.getenv("ENVIRONMENT")
    or "development"
).strip().lower()

_CLOUD_ENV_HINTS = (
    "RENDER",
    "RAILWAY_ENVIRONMENT",
    "FLY_APP_NAME",
    "KOYEB_PUBLIC_DOMAIN",
    "SPACE_ID",
    "HEROKU_APP_NAME",
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "VERCEL",
)
IS_PRODUCTION = ENVIRONMENT in {"production", "prod"} or any(bool(os.getenv(k)) for k in _CLOUD_ENV_HINTS)

DATA_DIR = BASE_DIR / "data"
_DEFAULT_STORAGE_DIR = BASE_DIR / "storage"
_storage_override = os.getenv("STORYVERSE_STORAGE_DIR", "").strip()
STORAGE_DIR = Path(_storage_override).expanduser() if _storage_override else _DEFAULT_STORAGE_DIR
COVERS_DIR = STORAGE_DIR / "covers"
AVATARS_DIR = STORAGE_DIR / "avatars"
AUDIO_DIR = STORAGE_DIR / "audio"
STORY_IMAGES_DIR = STORAGE_DIR / "story_images"
ILLUSTRATIONS_DIR = STORAGE_DIR / "illustrations"

DB_PATH = Path(os.getenv("STORYVERSE_DB_PATH", str(DATA_DIR / "storyverse.db"))).expanduser()

for directory in (
    DATA_DIR,
    DB_PATH.parent,
    STORAGE_DIR,
    COVERS_DIR,
    COVERS_DIR / "genres",
    AVATARS_DIR,
    AUDIO_DIR,
    STORY_IMAGES_DIR,
    ILLUSTRATIONS_DIR,
):
    directory.mkdir(parents=True, exist_ok=True)

# If using a custom persistent storage directory, copy bundled curated genre covers if missing (never overwriting)
_BUNDLED_GENRE_COVERS = _DEFAULT_STORAGE_DIR / "covers" / "genres"
if STORAGE_DIR.resolve() != _DEFAULT_STORAGE_DIR.resolve() and _BUNDLED_GENRE_COVERS.is_dir():
    target_genres_dir = COVERS_DIR / "genres"
    for src_asset in _BUNDLED_GENRE_COVERS.iterdir():
        if src_asset.is_file():
            dst_asset = target_genres_dir / src_asset.name
            if not dst_asset.exists():
                shutil.copy2(src_asset, dst_asset)

_DEV_JWT_FALLBACK = "storyverse-ai-dev-secret-change-in-production-2026"
_WEAK_JWT_SECRETS = {
    "",
    _DEV_JWT_FALLBACK,
    "changeme",
    "change-me",
    "secret",
    "dev-secret",
    "default",
    "replace-with-strong-secret",
}
_env_jwt_secret = os.getenv("STORYVERSE_JWT_SECRET", "").strip()
if IS_PRODUCTION:
    if _env_jwt_secret.lower() in _WEAK_JWT_SECRETS or len(_env_jwt_secret) < 32 or len(set(_env_jwt_secret)) < 8:
        raise RuntimeError(
            "STORYVERSE_JWT_SECRET must be set to a strong, unique secret (at least 32 characters) in production."
        )
    JWT_SECRET = _env_jwt_secret
else:
    if _env_jwt_secret:
        JWT_SECRET = _env_jwt_secret
    else:
        logger.warning("STORYVERSE_JWT_SECRET not set; using development fallback JWT secret.")
        JWT_SECRET = _DEV_JWT_FALLBACK

JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = int(os.getenv("STORYVERSE_JWT_EXPIRY_HOURS", "168"))

ALLOW_DEV_RESET_TOKEN = (
    not IS_PRODUCTION
    and os.getenv("STORYVERSE_ALLOW_DEV_RESET_TOKEN", "true").strip().lower() in {"1", "true", "yes"}
)

_DEFAULT_DEV_CORS_ORIGINS = (
    "https://storyverse-ai-7ut.pages.dev,"
    "http://localhost:5173,"
    "http://127.0.0.1:5173,"
    "http://localhost:8000,"
    "http://127.0.0.1:8000"
)
_raw_cors_origins = os.getenv(
    "STORYVERSE_CORS_ORIGINS",
    "https://storyverse-ai-7ut.pages.dev" if IS_PRODUCTION else _DEFAULT_DEV_CORS_ORIGINS,
)
CORS_ORIGINS = [
    origin.strip().rstrip("/") if origin.strip() != "*" else "*"
    for origin in _raw_cors_origins.split(",")
    if origin.strip()
]
if IS_PRODUCTION:
    if "*" in CORS_ORIGINS:
        logger.warning("Wildcard '*' CORS origin is disallowed in production and has been removed.")
    CORS_ORIGINS = [origin for origin in CORS_ORIGINS if origin != "*"]
if not CORS_ORIGINS:
    CORS_ORIGINS = ["https://storyverse-ai-7ut.pages.dev"]
CORS_ORIGIN_REGEX = os.getenv("STORYVERSE_CORS_ORIGIN_REGEX", "").strip() or None

SUPPORTED_LANGUAGES = {
    "en": {"name": "English", "native": "English", "locale": "en-US"},
    "ta": {"name": "Tamil", "native": "தமிழ்", "locale": "ta-IN"},
    "hi": {"name": "Hindi", "native": "हिन्दी", "locale": "hi-IN"},
    "te": {"name": "Telugu", "native": "తెలుగు", "locale": "te-IN"},
    "ml": {"name": "Malayalam", "native": "മലയാളം", "locale": "ml-IN"},
}

DEFAULT_AI_PROVIDER = os.getenv("STORYVERSE_AI_PROVIDER", "auto")
DEFAULT_OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
DEFAULT_OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:2b")
DEFAULT_GEMINI_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DEFAULT_OPENAI_KEY = os.getenv("OPENAI_API_KEY", "")
DEFAULT_OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
DEFAULT_OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
