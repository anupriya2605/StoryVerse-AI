from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

# Load .env if present in backend or project root
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
STORAGE_DIR = BASE_DIR / "storage"
COVERS_DIR = STORAGE_DIR / "covers"
AVATARS_DIR = STORAGE_DIR / "avatars"
AUDIO_DIR = STORAGE_DIR / "audio"
STORY_IMAGES_DIR = STORAGE_DIR / "story_images"
ILLUSTRATIONS_DIR = STORAGE_DIR / "illustrations"

for directory in (DATA_DIR, STORAGE_DIR, COVERS_DIR, AVATARS_DIR, AUDIO_DIR, STORY_IMAGES_DIR, ILLUSTRATIONS_DIR):
    directory.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.getenv("STORYVERSE_DB_PATH", str(DATA_DIR / "storyverse.db")))

JWT_SECRET = os.getenv("STORYVERSE_JWT_SECRET", "storyverse-ai-dev-secret-change-in-production-2026")
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = int(os.getenv("STORYVERSE_JWT_EXPIRY_HOURS", "168"))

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
DEFAULT_IMAGE_PROVIDER = os.getenv("STORYVERSE_IMAGE_PROVIDER", "auto")
DEFAULT_SD_WEBUI_URL = os.getenv("SD_WEBUI_URL", "")
DEFAULT_HF_API_KEY = os.getenv("HF_API_KEY") or os.getenv("HUGGINGFACE_API_KEY") or ""
