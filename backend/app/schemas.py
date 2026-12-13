from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

LanguageCode = Literal["en", "ta", "hi", "te", "ml"]
SignupRole = Literal["member", "reader", "writer", "author", "content_creator"]


class SignupRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    display_name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=6, max_length=128)
    role: Optional[SignupRole] = "member"
    preferred_language: LanguageCode = "en"


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=6, max_length=120)
    new_password: str = Field(min_length=6, max_length=128)


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    bio: Optional[str] = Field(default=None, max_length=800)
    preferred_language: Optional[LanguageCode] = None
    preferred_genres: Optional[list[str]] = None
    role: Optional[SignupRole] = None


class ChapterPayload(BaseModel):
    id: Optional[int] = None
    chapter_number: Optional[int] = None
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="")
    content_html: Optional[str] = None
    content_json: Optional[str] = None
    summary: Optional[str] = ""
    is_published: bool = True


class StoryCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    genre: str = Field(min_length=1, max_length=80)
    language: LanguageCode = "en"
    cover_url: Optional[str] = ""
    tags: list[str] = Field(default_factory=list)
    status: Literal["draft", "published"] = "draft"
    is_ai_generated: bool = False
    ai_metadata: dict[str, Any] = Field(default_factory=dict)
    translation_group_id: Optional[str] = None
    source_story_id: Optional[int] = None
    genres: list[str] = Field(default_factory=list)
    replace_story_id: Optional[int] = None
    chapters: list[ChapterPayload] = Field(default_factory=list)


class StoryUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    genre: Optional[str] = None
    genres: Optional[list[str]] = None
    language: Optional[LanguageCode] = None
    cover_url: Optional[str] = None
    tags: Optional[list[str]] = None
    status: Optional[Literal["draft", "published", "archived"]] = None
    ai_metadata: Optional[dict[str, Any]] = None
    replace_story_id: Optional[int] = None
    chapters: Optional[list[ChapterPayload]] = None


class ReadingProgressRequest(BaseModel):
    chapter_id: Optional[int] = None
    chapter_number: int = Field(default=1, ge=1)
    progress_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    scroll_position: float = Field(default=0.0, ge=0.0, le=1.0)


class ReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: str = Field(default="", max_length=150)
    review_text: str = Field(default="", max_length=2500)
    feedback_tags: list[str] = Field(default_factory=list)


class CommentRequest(BaseModel):
    chapter_id: Optional[int] = None
    parent_id: Optional[int] = None
    content: str = Field(min_length=1, max_length=2000)


class ReportRequest(BaseModel):
    target_type: Literal["story", "comment", "review", "user"]
    target_id: int
    reason: str = Field(min_length=3, max_length=200)
    details: str = Field(default="", max_length=1500)


class FeedbackRequest(BaseModel):
    story_id: Optional[int] = None
    category: str = Field(default="story", max_length=50)
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    message: str = Field(min_length=3, max_length=2000)


class CollectionCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=140)
    description: str = Field(default="", max_length=800)


class AIWriterGenerateRequest(BaseModel):
    genre: str = Field(min_length=1, max_length=80)
    language: LanguageCode = "en"
    title: Optional[str] = ""
    incident: str = Field(min_length=5, max_length=2500)
    description: Optional[str] = ""
    num_chapters: int = Field(default=3, ge=1, le=10)
    story_length: Literal["short", "medium", "long"] = "medium"
    writing_style: str = Field(default="Cinematic & Vivid", max_length=80)
    provider: Optional[str] = None
    model: Optional[str] = None


class AIChapterRequest(BaseModel):
    story_id: Optional[int] = None
    story_title: str = ""
    genre: str = "Drama"
    language: LanguageCode = "en"
    writing_style: str = "Cinematic & Vivid"
    story_length: Literal["short", "medium", "long"] = "medium"
    chapter_number: int = Field(default=1, ge=1)
    chapter_title: Optional[str] = ""
    previous_summary: Optional[str] = ""
    guidance: Optional[str] = ""
    existing_content: Optional[str] = ""
    mode: Literal["generate", "regenerate", "continue"] = "generate"


class AITranslateRequest(BaseModel):
    language: LanguageCode = "en"
    genre: str = "Drama"
    text: str = Field(min_length=2, max_length=12000)
    context: Optional[str] = ""


class StoryTranslateRequest(BaseModel):
    target_language: LanguageCode


class AudioSynthesizeRequest(BaseModel):
    story_id: int
    chapter_id: Optional[int] = None
    mode: Literal["chapter", "story"] = "chapter"
    voice: Optional[str] = None
    rate: str = "+0%"


class AudioProgressRequest(BaseModel):
    story_id: int
    chapter_id: Optional[int] = None
    position_seconds: float = Field(ge=0.0)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    playback_rate: float = Field(default=1.0, ge=0.5, le=2.5)
    voice: str = ""


class AIAnalyzeScenesRequest(BaseModel):
    story_title: str = ""
    genre: str = "Drama"
    language: LanguageCode = "en"
    characters: list[dict[str, Any]] = Field(default_factory=list)
    chapters: list[ChapterPayload] = Field(default_factory=list)


class AIGenerateSceneImageRequest(BaseModel):
    story_id: Optional[int] = None
    chapter_number: int = Field(default=1, ge=1)
    prompt: str = Field(min_length=4, max_length=1200)
    character_style: str = ""
    genre: str = "Drama"
    caption: str = ""
    aspect_ratio: str = "16:9"
    force_regenerate: bool = False


class AIGrammarCheckRequest(BaseModel):
    story_id: Optional[int] = None
    chapter_number: int = Field(default=1, ge=1)
    chapter_title: Optional[str] = ""
    content: str = Field(default="", max_length=60000)
    content_html: str = Field(default="", max_length=150000)
    language: LanguageCode = "en"
    genre: str = Field(default="Drama", max_length=80)
    writing_style: str = Field(default="", max_length=80)
    mode: Literal["grammar", "improve"] = "grammar"
