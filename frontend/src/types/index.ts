import { LanguageCode } from "../i18n/translations";

export type UserRole = "member" | "reader" | "writer" | "author" | "content_creator" | "admin";

export interface User {
  id: number;
  email: string;
  username: string;
  display_name: string;
  role: UserRole;
  bio: string;
  avatar_url: string;
  preferred_language: LanguageCode;
  preferred_genres: string[];
  is_active: boolean;
  is_verified_author: boolean;
  profile_completed: boolean;
  created_at: string;
}

export interface Genre {
  id: number;
  name: string;
  slug: string;
  description: string;
  accent_color: string;
  icon: string;
  story_count?: number;
}

export interface ReadingProgress {
  chapter_id?: number;
  chapter_number: number;
  progress_percent: number;
  scroll_position?: number;
  last_read_at: string;
}

export interface Story {
  id: number;
  author_id: number;
  author_name: string;
  author_username: string;
  author_avatar: string;
  author_bio?: string;
  author_role?: string;
  author_followers_count?: number;
  title: string;
  slug: string;
  description: string;
  genre: string;
  language: LanguageCode;
  cover_url: string;
  tags: string[];
  status: "draft" | "published" | "archived";
  is_featured: boolean;
  is_ai_generated: boolean;
  ai_metadata?: Record<string, any>;
  translation_group_id?: string;
  source_story_id?: number | null;
  original_language?: LanguageCode;
  reading_time_minutes: number;
  views_count: number;
  likes_count: number;
  bookmarks_count: number;
  comments_count: number;
  avg_rating: number;
  ratings_count: number;
  audio_ready?: boolean;
  created_at: string;
  updated_at?: string;
  published_at?: string;
  recommendation_reason?: string;
  relevance_score?: number;
  is_bookmarked?: boolean;
  is_liked?: boolean;
  is_following_author?: boolean;
  reading_progress?: ReadingProgress | null;
}

export interface Chapter {
  id?: number;
  story_id?: number;
  chapter_number: number;
  title: string;
  content: string;
  content_html?: string;
  content_json?: string;
  summary?: string;
  word_count?: number;
  reading_time_minutes?: number;
  is_published?: boolean;
  audio_url?: string;
  audio_voice?: string;
  audio_duration_seconds?: number;
}

export interface SceneSuggestion {
  chapter_number: number;
  insert_after_paragraph: number;
  scene_title: string;
  visual_prompt: string;
  caption: string;
  image_url?: string;
  provider?: string;
  generating?: boolean;
  error?: string;
}

export interface ImageProviderStatus {
  configured_image_provider: string;
  active_image_provider: string;
  available: boolean;
  sd_configured: boolean;
  hf_configured: boolean;
  gemini_configured: boolean;
  openai_configured: boolean;
  reason: string;
}

export interface GrammarBlockDiff {
  id: number;
  original: string;
  corrected: string;
  changed: boolean;
}

export interface GrammarCheckResult {
  mode: "grammar" | "improve";
  language: LanguageCode;
  original_html: string;
  corrected_html: string;
  original_text: string;
  corrected_text: string;
  summary: string;
  changes_count: number;
  has_changes: boolean;
  block_diffs: GrammarBlockDiff[];
  provider: string;
  model: string;
}

export interface Review {
  id: number;
  user_id: number;
  display_name: string;
  username: string;
  avatar_url: string;
  rating: number;
  title: string;
  review_text: string;
  feedback_tags: string[];
  helpful_count: number;
  created_at: string;
}

export interface StoryComment {
  id: number;
  story_id: number;
  chapter_id?: number | null;
  parent_id?: number | null;
  user_id: number;
  display_name: string;
  username: string;
  avatar_url: string;
  role: string;
  content: string;
  likes_count: number;
  is_liked: boolean;
  created_at: string;
}

export interface AuthorCard {
  id: number;
  username: string;
  display_name: string;
  role: UserRole;
  bio: string;
  avatar_url: string;
  preferred_language: LanguageCode;
  is_verified_author?: boolean;
  published_stories_count: number;
  followers_count: number;
  total_views?: number;
  is_following: boolean;
}

export interface NotificationItem {
  id: number;
  type: string;
  title: string;
  message: string;
  link: string;
  is_read: boolean;
  created_at: string;
}

export interface VoiceOption {
  id: string;
  label: string;
  gender: string;
  locale: string;
}

export interface WordTiming {
  s: number;
  e: number;
  sec: string;
  ch: number;
  p: number;
  w: number;
}
