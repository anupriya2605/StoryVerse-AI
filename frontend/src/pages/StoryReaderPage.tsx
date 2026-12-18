import { FormEvent, Fragment, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Bookmark,
  ChevronLeft,
  ChevronRight,
  Flag,
  Headphones,
  Heart,
  Languages,
  MessageCircle,
  Share2,
  Sparkles,
  Star,
  ThumbsUp,
  UserPlus,
  Volume2,
} from "lucide-react";
import { api, buildApiUrl } from "../api/client";
import { LANGUAGE_VOICES_MAP, useAudio } from "../context/AudioContext";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { useToast } from "../context/ToastContext";
import { LANGUAGE_LABELS, LanguageCode } from "../i18n/translations";
import { RichChapterContent } from "../components/RichChapterContent";
import { Chapter, Review, Story, StoryComment } from "../types";

type ReaderTheme = "dark-navy" | "midnight" | "sepia" | "paper";

const FEEDBACK_TAG_OPTIONS = [
  "Gripping Plot",
  "Emotional Depth",
  "Memorable Characters",
  "Rich Atmosphere",
  "Natural Language",
  "Fast Pacing",
];

export function StoryReaderPage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const { language, setLanguage, t, tg, tfTag } = useLanguage();
  const { playStoryChapter, playFullStory, stopAndClose, track, isSynthesizing, isPlaying, togglePlay, playbackRate, setPlaybackRate, startupMs, activeWord } = useAudio();
  const { notify } = useToast();
  const navigate = useNavigate();

  const [story, setStory] = useState<Story | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [comments, setComments] = useState<StoryComment[]>([]);
  const [chapterIdx, setChapterIdx] = useState(0);
  const [voiceModeOpen, setVoiceModeOpen] = useState(false);
  const [selectedVoice, setSelectedVoice] = useState<string>("");
  const [requestedLangAvailable, setRequestedLangAvailable] = useState(true);
  const [availableTranslations, setAvailableTranslations] = useState<
    { id: number; language: LanguageCode; title: string; is_original: boolean }[]
  >([]);
  const [creatingTranslation, setCreatingTranslation] = useState(false);
  const lastViewedIdRef = useRef<string | null>(null);

  const [fontSize, setFontSize] = useState(19);
  const [theme, setTheme] = useState<ReaderTheme>("dark-navy");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Optional on-demand translation
  const [translateTarget, setTranslateTarget] = useState<string>("");
  const [translatedText, setTranslatedText] = useState<string>("");
  const [translating, setTranslating] = useState(false);

  // Review / Feedback / Comment / Report state
  const [rating, setRating] = useState(5);
  const [reviewTitle, setReviewTitle] = useState("");
  const [reviewText, setReviewText] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [commentText, setCommentText] = useState("");

  const [reportTarget, setReportTarget] = useState<{ type: "story" | "comment"; id: number } | null>(null);
  const [reportReason, setReportReason] = useState("Inappropriate or offensive content");
  const [reportDetails, setReportDetails] = useState("");
  const reportDialogRef = useRef<HTMLDialogElement | null>(null);

  const [feedbackMsg, setFeedbackMsg] = useState("");

  const loadStory = async () => {
    if (!id) return;
    setLoading(true);
    setError("");
    const incView = lastViewedIdRef.current !== id;
    lastViewedIdRef.current = id;
    try {
      const res = await api.get<{
        story: Story;
        requested_language?: LanguageCode;
        requested_language_available?: boolean;
        available_translations?: { id: number; language: LanguageCode; title: string; is_original: boolean }[];
        chapters: Chapter[];
        reviews: Review[];
        comments: StoryComment[];
      }>(`/api/stories/${id}?increment_view=${incView ? "true" : "false"}&preferred_language=${encodeURIComponent(language)}`);

      if (!res?.story || typeof res.story !== "object") {
        throw new Error("Story data is unavailable.");
      }

      const safeChapters = Array.isArray(res.chapters) ? res.chapters : [];
      const isAvailable = res.requested_language_available !== false;
      setRequestedLangAvailable(isAvailable);
      setAvailableTranslations(Array.isArray(res.available_translations) ? res.available_translations : []);
      setStory(res.story);
      setReviews(Array.isArray(res.reviews) ? res.reviews : []);
      setComments(Array.isArray(res.comments) ? res.comments : []);
      setTranslatedText("");
      setTranslateTarget("");

      if (!isAvailable) {
        // Do not leave previous-language chapter text visible when unavailable in active language
        setChapters([]);
        if (track?.story.id === res.story.id && track.story.language !== language) {
          stopAndClose();
        }
        return;
      }

      if (res.story.id && String(res.story.id) !== id) {
        lastViewedIdRef.current = String(res.story.id);
        navigate(`/stories/${res.story.id}`, { replace: true });
      }
      if (track?.story && track.story.language !== res.story.language) {
        stopAndClose();
      }
      const voicesForStory = LANGUAGE_VOICES_MAP[res.story.language] || LANGUAGE_VOICES_MAP.en;
      setSelectedVoice(voicesForStory[0]?.id || "");

      setChapters(safeChapters);
      const savedCh = res.story.reading_progress?.chapter_number;
      if (savedCh && savedCh >= 1 && savedCh <= safeChapters.length) {
        setChapterIdx(savedCh - 1);
      } else {
        setChapterIdx(0);
      }
    } catch (err: any) {
      setError(err?.message || "Could not load story.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStory();
  }, [id, language]);

  const handleCreateLinkedTranslation = async (targetLang: LanguageCode) => {
    if (!story) return;
    if (!user) {
      navigate("/login");
      return;
    }
    setCreatingTranslation(true);
    try {
      const res = await api.post<{ story: Story; chapters: Chapter[] }>(
        `/api/stories/${story.id}/translate`,
        { target_language: targetLang },
        { timeoutMs: 300000 }
      );
      notify(`Created linked ${LANGUAGE_LABELS[targetLang].name} version (original preserved)!`, "success");
      lastViewedIdRef.current = String(res.story.id);
      navigate(`/stories/${res.story.id}`);
    } catch (err: any) {
      notify(err?.message || "Could not create translated edition.", "error");
    } finally {
      setCreatingTranslation(false);
    }
  };

  // Automatic reading progress save on chapter switch & scroll
  useEffect(() => {
    if (!user || !story || !chapters[chapterIdx]) return;
    const ch = chapters[chapterIdx];

    const saveProgress = (scrollRatio: number) => {
      const basePct = (chapterIdx / Math.max(1, chapters.length)) * 100;
      const chSlice = (1 / Math.max(1, chapters.length)) * 100 * scrollRatio;
      const pct = Math.min(100, Math.round((basePct + chSlice) * 10) / 10);
      api
        .post(`/api/stories/${story.id}/progress`, {
          chapter_id: ch.id,
          chapter_number: ch.chapter_number,
          progress_percent: Math.max(pct, 5),
          scroll_position: scrollRatio,
        })
        .catch(() => {});
    };

    saveProgress(0.25);

    let timer: number | undefined;
    const onScroll = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        const doc = document.documentElement;
        const maxScroll = Math.max(1, doc.scrollHeight - window.innerHeight);
        const ratio = Math.min(1, Math.max(0, window.scrollY / maxScroll));
        saveProgress(ratio);
      }, 1200);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.clearTimeout(timer);
    };
  }, [chapterIdx, chapters.length, story?.id, user?.id]);

  const currentChapter = chapters[chapterIdx];

  // Auto-switch visible chapter & scroll highlighted spoken word safely into view
  useEffect(() => {
    if (!track || !story || track.story.id !== story.id) return;
    if (track.mode === "story" && activeWord && activeWord.ch >= 0 && activeWord.ch < chapters.length && activeWord.ch !== chapterIdx) {
      setChapterIdx(activeWord.ch);
      setTranslatedText("");
      setTranslateTarget("");
    } else if (track.mode === "chapter" && track.currentChapterIndex !== chapterIdx && track.currentChapterIndex < chapters.length) {
      setChapterIdx(track.currentChapterIndex);
      setTranslatedText("");
      setTranslateTarget("");
    }
  }, [activeWord?.ch, track?.mode, track?.currentChapterIndex, track?.story?.id, story?.id, chapters.length]);

  useEffect(() => {
    if (!track || !story || track.story.id !== story.id || !activeWord || translatedText) return;
    const raf = requestAnimationFrame(() => {
      const el = document.querySelector('[data-tts-active="true"]') as HTMLElement | null;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      if (rect.top < 115 || rect.bottom > window.innerHeight - 135) {
        const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
      }
    });
    return () => cancelAnimationFrame(raf);
  }, [activeWord?.sec, activeWord?.ch, activeWord?.p, activeWord?.w, chapterIdx, track?.story?.id, story?.id, translatedText]);

  const isAudioSyncedStory = Boolean(track && story && track.story.id === story.id && !translatedText);

  const renderHighlightedWords = (text: string, sec: string, ch: number, p: number) => {
    const tokens = text.trim().split(/\s+/).filter(Boolean);
    if (!tokens.length) return null;
    const matchSec =
      isAudioSyncedStory &&
      activeWord &&
      activeWord.sec === sec &&
      activeWord.ch === ch &&
      activeWord.p === p;

    return tokens.map((tok, wIdx) => {
      const active = Boolean(matchSec && activeWord!.w === wIdx);
      return (
        <Fragment key={wIdx}>
          {wIdx > 0 ? " " : ""}
          <span
            className={active ? "tts-word-active" : undefined}
            data-tts-active={active ? "true" : undefined}
            data-tts-loc={`${sec}-${ch}-${p}-${wIdx}`}
          >
            {tok}
          </span>
        </Fragment>
      );
    });
  };

  const handleTranslate = async (lang: string) => {
    setTranslateTarget(lang);
    if (!lang || !currentChapter) {
      setTranslatedText("");
      return;
    }
    if (!user) {
      notify("Log in to use on-demand AI translation.", "info");
      return;
    }
    setTranslating(true);
    try {
      const res = await api.post<{ output_text: string }>(
        "/api/ai/translate",
        {
          language: lang,
          genre: story?.genre || "Fiction",
          text: `${currentChapter.title}\n\n${currentChapter.content}`,
        },
        { timeoutMs: 240000 }
      );
      setTranslatedText(res.output_text);
    } catch (err: any) {
      notify(err?.message || "Translation failed.", "error");
    } finally {
      setTranslating(false);
    }
  };

  const handleBookmark = async () => {
    if (!user || !story) {
      navigate("/login");
      return;
    }
    const res = await api.post<{ is_bookmarked: boolean; bookmarks_count: number }>(`/api/stories/${story.id}/bookmark`);
    setStory({ ...story, is_bookmarked: res.is_bookmarked, bookmarks_count: res.bookmarks_count });
    notify(res.is_bookmarked ? "Added to Bookmarks!" : "Removed from Bookmarks.", "success");
  };

  const handleLike = async () => {
    if (!user || !story) {
      navigate("/login");
      return;
    }
    const res = await api.post<{ is_liked: boolean; likes_count: number }>(`/api/stories/${story.id}/like`);
    setStory({ ...story, is_liked: res.is_liked, likes_count: res.likes_count });
  };

  const handleFollow = async () => {
    if (!user || !story) {
      navigate("/login");
      return;
    }
    const res = await api.post<{ is_following: boolean; followers_count: number }>(`/api/authors/${story.author_id}/follow`);
    setStory({ ...story, is_following_author: res.is_following, author_followers_count: res.followers_count });
    notify(res.is_following ? `Following ${story.author_name}` : "Unfollowed author", "success");
  };

  const handleShare = async () => {
    const shareUrl = window.location.href;
    if (navigator.share) {
      try {
        await navigator.share({ title: story?.title, text: story?.description, url: shareUrl });
        return;
      } catch {
        // fallback to clipboard
      }
    }
    await navigator.clipboard?.writeText(shareUrl);
    notify("Story link copied to clipboard!", "success");
  };

  const submitReview = async (e: FormEvent) => {
    e.preventDefault();
    if (!user || !story) {
      navigate("/login");
      return;
    }
    try {
      const res = await api.post<{ avg_rating: number; ratings_count: number }>(`/api/stories/${story.id}/reviews`, {
        rating,
        title: reviewTitle,
        review_text: reviewText,
        feedback_tags: selectedTags,
      });
      setStory({ ...story, avg_rating: res.avg_rating, ratings_count: res.ratings_count });
      setReviewTitle("");
      setReviewText("");
      setSelectedTags([]);
      notify("Review published! Thank you.", "success");
      loadStory();
    } catch (err: any) {
      notify(err?.message || "Could not submit review.", "error");
    }
  };

  const submitComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!user || !story) {
      navigate("/login");
      return;
    }
    if (!commentText.trim()) return;
    try {
      const res = await api.post<{ comment: StoryComment }>(`/api/stories/${story.id}/comments`, {
        chapter_id: currentChapter?.id || null,
        content: commentText,
      });
      setComments((prev) => [res.comment, ...prev]);
      setCommentText("");
      notify("Comment posted!", "success");
    } catch (err: any) {
      notify(err?.message || "Failed to post comment.", "error");
    }
  };

  const toggleCommentLike = async (commentId: number) => {
    if (!user) {
      navigate("/login");
      return;
    }
    const res = await api.post<{ is_liked: boolean; likes_count: number }>(`/api/comments/${commentId}/like`);
    setComments((prev) =>
      prev.map((c) => (c.id === commentId ? { ...c, is_liked: res.is_liked, likes_count: res.likes_count } : c))
    );
  };

  const submitReport = async (e: FormEvent) => {
    e.preventDefault();
    if (!user || !reportTarget) {
      navigate("/login");
      return;
    }
    try {
      await api.post("/api/reports", {
        target_type: reportTarget.type,
        target_id: reportTarget.id,
        reason: reportReason,
        details: reportDetails,
      });
      reportDialogRef.current?.close();
      setReportDetails("");
      notify("Report submitted to moderators.", "success");
    } catch (err: any) {
      notify(err?.message || "Failed to submit report.", "error");
    }
  };

  const submitStoryFeedback = async (e: FormEvent) => {
    e.preventDefault();
    if (!story || !feedbackMsg.trim()) return;
    try {
      await api.post("/api/feedback", {
        story_id: story.id,
        category: "story_feedback",
        rating,
        message: feedbackMsg,
      });
      setFeedbackMsg("");
      notify("Feedback sent! Thank you for helping authors improve.", "success");
    } catch (err: any) {
      notify(err?.message || "Failed to send feedback.", "error");
    }
  };

  if (loading) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "2.5rem", maxInlineSize: "920px" }}>
        <div className="skeleton" style={{ blockSize: "480px" }} />
      </main>
    );
  }

  if (error || !story) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "640px" }}>
        <div className="panel" role="alert">
          <h1>{t("reader_story_not_found")}</h1>
          <p style={{ color: "var(--text-secondary)", marginBlock: "0.75rem" }}>{error || t("reader_story_not_found")}</p>
          <Link to="/discover" className="btn btn-primary">{t("reader_explore_other")}</Link>
        </div>
      </main>
    );
  }

  if (!requestedLangAvailable) {
    const activeLangMeta = LANGUAGE_LABELS[language];
    const origLang = (story.original_language || story.language) as LanguageCode;
    const origLangMeta = LANGUAGE_LABELS[origLang] || { name: origLang.toUpperCase(), native: origLang.toUpperCase() };
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "2.8rem", maxInlineSize: "720px" }}>
        <section className="panel" role="status" style={{ display: "grid", gap: "1rem" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem" }}>
            <span className="badge">{tg(story.genre)}</span>
            <span className="badge badge-emerald">{t("reader_orig_lang_label")}: {origLangMeta.native} ({origLangMeta.name})</span>
          </div>
          <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(1.45rem, 1.2rem + 1vw, 2rem)" }}>
            {t("reader_unavailable_title")}
          </h1>
          <p style={{ color: "var(--text-secondary)", lineHeight: 1.6 }}>
            {t("reader_unavailable_desc")}
          </p>

          {availableTranslations.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", alignItems: "center" }}>
              <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>{t("reader_avail_editions")}:</span>
              {availableTranslations.map((tr) => (
                <button
                  key={tr.id}
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    setLanguage(tr.language);
                    navigate(`/stories/${tr.id}`);
                  }}
                >
                  {t("reader_read_in")} {LANGUAGE_LABELS[tr.language]?.native || tr.language.toUpperCase()}
                  {tr.is_original ? ` (${t("badge_original")})` : ""}
                </button>
              ))}
            </div>
          )}

          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", marginTop: "0.4rem" }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setLanguage(origLang)}
            >
              {t("reader_switch_back")} ({origLangMeta.native})
            </button>
            <button
              type="button"
              className="btn btn-amber"
              disabled={creatingTranslation}
              onClick={() => handleCreateLinkedTranslation(language)}
            >
              <Languages size={16} />
              {creatingTranslation ? t("reader_translating_save") : `${t("reader_translate_save")} (${activeLangMeta.native})`}
            </button>
            <Link to="/discover" className="btn btn-ghost">
              {t("reader_browse_selected")}
            </Link>
          </div>
        </section>
      </main>
    );
  }

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "1.8rem", maxInlineSize: "980px", display: "grid", gap: "1.6rem" }}>
      {/* Story Header */}
      <section className="panel" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "1.4rem", alignItems: "center" }}>
        <img
          src={buildApiUrl(story.cover_url || "/storage/covers/genres/default.webp")}
          alt={`${story.title} cover`}
          style={{ inlineSize: "100%", maxInlineSize: "210px", aspectRatio: "7 / 9", objectFit: "cover", borderRadius: "16px", justifySelf: "center" }}
          onError={(e) => {
            const img = e.currentTarget;
            if (!img.dataset.fallbackApplied) {
              img.dataset.fallbackApplied = "1";
              img.src = buildApiUrl("/storage/covers/genres/default.webp");
            }
          }}
        />

        <div style={{ display: "grid", gap: "0.7rem" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem", alignItems: "center" }}>
            <span className="badge">{tg(story.genre)}</span>
            <span className="badge badge-emerald">{LANGUAGE_LABELS[story.language]?.native}</span>
            {story.is_ai_generated && (
              <span className="badge badge-amber"><Sparkles size={12} /> {t("badge_ai_full")}</span>
            )}
            <span style={{ fontSize: "0.86rem", color: "#fbbf24", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: "0.25rem" }}>
              <Star size={14} fill={(story.ratings_count || 0) > 0 ? "#fbbf24" : "none"} stroke="#fbbf24" />{" "}
              {(story.ratings_count || 0) > 0 ? `${Number(story.avg_rating || 0).toFixed(1)} (${story.ratings_count})` : t("badge_new_unrated")}
            </span>
          </div>

          {availableTranslations.length > 1 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem", alignItems: "center" }}>
              <span style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>{t("reader_editions")}:</span>
              {availableTranslations.map((tr) => (
                <button
                  key={tr.id}
                  type="button"
                  className={`genre-pill ${tr.id === story.id ? "active" : ""}`}
                  style={{ minBlockSize: "26px", fontSize: "0.72rem" }}
                  onClick={() => {
                    setLanguage(tr.language);
                    if (tr.id !== story.id) navigate(`/stories/${tr.id}`);
                  }}
                >
                  {LANGUAGE_LABELS[tr.language]?.native || tr.language.toUpperCase()}
                  {tr.is_original ? ` · ${t("badge_original")}` : ""}
                </button>
              ))}
            </div>
          )}

          <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(1.65rem, 1.3rem + 1.4vw, 2.4rem)", lineHeight: 1.18 }}>
            {renderHighlightedWords(story.title, "story_title", -1, 0)}
          </h1>

          <p style={{ color: "var(--text-secondary)", fontSize: "0.95rem" }}>
            {renderHighlightedWords(story.description || "", "story_desc", -1, 0)}
          </p>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.75rem", paddingBlock: "0.3rem" }}>
            <Link to={`/authors/${story.author_id}`} style={{ fontWeight: 700, color: "#c4b5fd" }}>
              {story.is_ai_generated
                ? `${t("reader_ai_attribution")} ${story.author_name}${story.ai_metadata?.model || story.ai_metadata?.source ? ` (${story.ai_metadata?.model || story.ai_metadata?.source})` : ""}`
                : `${t("by_author")} ${story.author_name}${story.ai_metadata?.source ? ` · ${t("reader_source_label")}: ${story.ai_metadata.source}` : ""}`}
            </Link>
            {(!user || user.id !== story.author_id) && (
              <button type="button" className={`btn btn-sm ${story.is_following_author ? "btn-secondary" : "btn-primary"}`} onClick={handleFollow}>
                <UserPlus size={14} /> {story.is_following_author ? t("following") : t("follow_author")}
              </button>
            )}
            {user && (user.id === story.author_id || user.role === "admin") && (
              <Link to={`/ai-writer?storyId=${story.id}`} className="btn btn-secondary btn-sm">
                {t("reader_edit_story")}
              </Link>
            )}
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.55rem" }}>
            <button
              type="button"
              className="btn btn-amber btn-sm"
              disabled={isSynthesizing}
              onClick={() => {
                setTranslatedText("");
                setTranslateTarget("");
                playFullStory(story, chapters, selectedVoice || undefined);
              }}
            >
              <Headphones size={15} /> {isSynthesizing ? t("reader_starting_audio") : t("reader_listen_full")}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={isSynthesizing}
              onClick={() => {
                setTranslatedText("");
                setTranslateTarget("");
                playStoryChapter(story, chapters, chapterIdx, selectedVoice || undefined);
              }}
            >
              <Headphones size={15} /> {t("reader_listen_chapter")}
            </button>
            <button
              type="button"
              className={`btn btn-sm ${voiceModeOpen ? "btn-primary" : "btn-secondary"}`}
              aria-expanded={voiceModeOpen}
              onClick={() => {
                const nextOpen = !voiceModeOpen;
                setVoiceModeOpen(nextOpen);
                if (nextOpen && !track && chapters.length) {
                  setTranslatedText("");
                  setTranslateTarget("");
                  playStoryChapter(story, chapters, chapterIdx, selectedVoice || undefined);
                }
              }}
            >
              <Volume2 size={15} /> {t("reader_voice_mode")}
            </button>
            <button type="button" className={`btn btn-sm ${story.is_liked ? "btn-primary" : "btn-secondary"}`} onClick={handleLike}>
              <Heart size={15} fill={story.is_liked ? "currentColor" : "none"} /> {story.likes_count}
            </button>
            <button type="button" className={`btn btn-sm ${story.is_bookmarked ? "btn-primary" : "btn-secondary"}`} onClick={handleBookmark}>
              <Bookmark size={15} fill={story.is_bookmarked ? "currentColor" : "none"} /> {story.is_bookmarked ? t("bookmarked") : t("bookmark")}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleShare}>
              <Share2 size={15} /> {t("reader_share")}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => {
                setReportTarget({ type: "story", id: story.id });
                reportDialogRef.current?.showModal();
              }}
            >
              <Flag size={14} /> {t("reader_report")}
            </button>
          </div>
        </div>
      </section>

      {/* Reading Controls Bar */}
      {voiceModeOpen && (
        <section
          className="panel"
          aria-label="Voice Mode Controls"
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.85rem",
            padding: "0.95rem 1.25rem",
            borderColor: "var(--accent-amber)",
            background: "linear-gradient(135deg, rgba(245,158,11,0.12), rgba(139,92,246,0.12))",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
            <Volume2 size={18} color="#f59e0b" />
            <div>
              <strong style={{ fontSize: "0.92rem" }}>{t("reader_voice_active")}</strong>
              <span style={{ fontSize: "0.78rem", color: "var(--text-muted)", marginLeft: "0.55rem" }}>
                {isSynthesizing
                  ? t("reader_voice_preparing")
                  : track
                  ? `${track.completedChunks}/${track.totalChunks} ${t("reader_segments_ready")}${startupMs !== null ? ` · ${startupMs}ms` : ""}`
                  : t("reader_voice_instant")}
              </span>
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", flexWrap: "wrap" }}>
            <label htmlFor="vm-voice" className="visually-hidden">{t("reader_voice_mode")}</label>
            <select
              id="vm-voice"
              className="select"
              style={{ minBlockSize: "36px", inlineSize: "auto" }}
              value={selectedVoice}
              onChange={(e) => {
                const v = e.target.value;
                setSelectedVoice(v);
                if (track) {
                  playStoryChapter(story, chapters, chapterIdx, v);
                }
              }}
            >
              {(LANGUAGE_VOICES_MAP[story.language] || LANGUAGE_VOICES_MAP.en).map((v) => (
                <option key={v.id} value={v.id}>{v.label}</option>
              ))}
            </select>

            <label htmlFor="vm-speed" className="visually-hidden">{t("reader_speed")}</label>
            <select
              id="vm-speed"
              className="select"
              style={{ minBlockSize: "36px", inlineSize: "auto" }}
              value={playbackRate}
              onChange={(e) => setPlaybackRate(Number(e.target.value))}
            >
              {[0.75, 1, 1.25, 1.5, 1.75, 2].map((r) => (
                <option key={r} value={r}>{r}x {t("reader_speed")}</option>
              ))}
            </select>

            {track && track.story.id === story.id ? (
              <button type="button" className="btn btn-amber btn-sm" onClick={togglePlay}>
                {isPlaying ? t("reader_pause_voice") : t("reader_resume_voice")}
              </button>
            ) : (
              <button type="button" className="btn btn-amber btn-sm" onClick={() => playFullStory(story, chapters, selectedVoice)}>
                {t("reader_narrate_full")}
              </button>
            )}
          </div>
        </section>
      )}
      <section className="panel" aria-label="Reading Controls" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "0.85rem", padding: "0.9rem 1.2rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
          <label htmlFor="ch-select" className="field-label" style={{ margin: 0 }}>{t("reader_chapter_label")}:</label>
          <select
            id="ch-select"
            className="select"
            style={{ minBlockSize: "38px", inlineSize: "auto", maxInlineSize: "240px" }}
            value={chapterIdx}
            onChange={(e) => {
              setChapterIdx(Number(e.target.value));
              setTranslatedText("");
              setTranslateTarget("");
            }}
          >
            {chapters.map((c, idx) => (
              <option key={c.id || idx} value={idx}>
                {c.chapter_number}. {c.title}
              </option>
            ))}
          </select>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
          <span style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>{t("reader_size")}:</span>
          <button type="button" className="btn btn-secondary btn-sm" aria-label="Decrease font size" onClick={() => setFontSize((s) => Math.max(14, s - 2))}>A-</button>
          <span style={{ fontSize: "0.84rem", minInlineSize: "34px", textAlign: "center" }}>{fontSize}px</span>
          <button type="button" className="btn btn-secondary btn-sm" aria-label="Increase font size" onClick={() => setFontSize((s) => Math.min(28, s + 2))}>A+</button>

          <label htmlFor="reader-theme" className="visually-hidden">Reading Theme</label>
          <select id="reader-theme" className="select" style={{ minBlockSize: "36px", inlineSize: "auto" }} value={theme} onChange={(e) => setTheme(e.target.value as ReaderTheme)}>
            <option value="dark-navy">{t("reader_theme_navy")}</option>
            <option value="midnight">{t("reader_theme_midnight")}</option>
            <option value="sepia">{t("reader_theme_sepia")}</option>
            <option value="paper">{t("reader_theme_paper")}</option>
          </select>

          <label htmlFor="tr-lang" className="visually-hidden">Translate chapter</label>
          <select
            id="tr-lang"
            className="select"
            style={{ minBlockSize: "36px", inlineSize: "auto" }}
            value={translateTarget}
            onChange={(e) => handleTranslate(e.target.value)}
          >
            <option value="">{t("reader_tr_original")} ({LANGUAGE_LABELS[story.language]?.native})</option>
            {(Object.keys(LANGUAGE_LABELS) as LanguageCode[])
              .filter((code) => code !== story.language)
              .map((code) => (
                <option key={code} value={code}>
                  {t("reader_tr_to")} {LANGUAGE_LABELS[code].native}
                </option>
              ))}
          </select>
        </div>
      </section>

      {/* Main Reading Canvas */}
      {currentChapter && (
        <article className="reader-surface" data-theme={theme}>
          <header style={{ maxInlineSize: "66ch", marginInline: "auto", marginBottom: "1.6rem" }}>
            <div style={{ fontSize: "0.82rem", opacity: 0.72, fontWeight: 700, letterSpacing: "0.06em", textTransform: "uppercase" }}>
              <span className={isAudioSyncedStory && activeWord?.sec === "ch_num" && activeWord.ch === chapterIdx ? "tts-word-active" : undefined}>
                {t("reader_chapter_label")} {currentChapter.chapter_number}
              </span>{" "}
              {t("reader_of")} {chapters.length} · {currentChapter.reading_time_minutes || 3} {t("min_read")}
            </div>
            <h2 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(1.45rem, 1.2rem + 1vw, 2.05rem)", marginTop: "0.35rem" }}>
              {renderHighlightedWords(currentChapter.title, "ch_title", chapterIdx, 0)}
            </h2>
            {translating && (
              <p style={{ marginTop: "0.5rem", fontSize: "0.88rem", color: "#fbbf24" }}>
                <Languages size={15} style={{ display: "inline", verticalAlign: "-2px" }} /> {t("reader_translating_chapter")}
              </p>
            )}
          </header>

          <RichChapterContent
            htmlContent={currentChapter.content_html}
            plainContent={currentChapter.content}
            translatedText={translatedText}
            chapterIdx={chapterIdx}
            isAudioSyncedStory={isAudioSyncedStory}
            activeWord={activeWord}
            fontSize={fontSize}
          />

          <nav aria-label="Chapter Navigation" style={{ maxInlineSize: "66ch", marginInline: "auto", marginTop: "2.4rem", paddingTop: "1.2rem", borderTop: "1px solid rgba(148,163,184,0.25)", display: "flex", justifyContent: "space-between", gap: "1rem" }}>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={chapterIdx === 0}
              onClick={() => {
                setChapterIdx((i) => Math.max(0, i - 1));
                setTranslatedText("");
                setTranslateTarget("");
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
            >
              <ChevronLeft size={17} /> {t("reader_prev_chapter")}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={chapterIdx + 1 >= chapters.length}
              onClick={() => {
                setChapterIdx((i) => Math.min(chapters.length - 1, i + 1));
                setTranslatedText("");
                setTranslateTarget("");
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
            >
              {t("reader_next_chapter")} <ChevronRight size={17} />
            </button>
          </nav>
        </article>
      )}

      {/* Ratings, Reviews & Reader Feedback */}
      <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: "1.4rem" }} aria-label={t("reviews_list_heading")}>
        <div className="panel" style={{ display: "grid", gap: "1rem" }}>
          <h2 style={{ fontSize: "1.25rem", fontWeight: 700 }}>{t("review_heading")}</h2>
          <form onSubmit={submitReview} style={{ display: "grid", gap: "0.85rem" }}>
            <div>
              <span className="field-label">{t("review_your_rating")}</span>
              <div style={{ display: "flex", gap: "0.4rem", marginTop: "0.3rem" }}>
                {[1, 2, 3, 4, 5].map((star) => (
                  <button
                    key={star}
                    type="button"
                    aria-label={`${star} ${t("review_stars_label")}`}
                    onClick={() => setRating(star)}
                    style={{ background: "transparent", border: 0, cursor: "pointer", padding: "0.25rem" }}
                  >
                    <Star size={24} fill={star <= rating ? "#fbbf24" : "none"} stroke={star <= rating ? "#fbbf24" : "#64748b"} />
                  </button>
                ))}
              </div>
            </div>

            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
              {FEEDBACK_TAG_OPTIONS.map((tag) => {
                const active = selectedTags.includes(tag);
                return (
                  <button
                    key={tag}
                    type="button"
                    className={`genre-pill ${active ? "active" : ""}`}
                    style={{ minBlockSize: "30px", fontSize: "0.75rem" }}
                    onClick={() =>
                      setSelectedTags((prev) => (prev.includes(tag) ? prev.filter((x) => x !== tag) : [...prev, tag]))
                    }
                  >
                    {tfTag(tag)}
                  </button>
                );
              })}
            </div>

            <input className="input" placeholder={t("review_headline_ph")} value={reviewTitle} onChange={(e) => setReviewTitle(e.target.value)} />
            <textarea className="textarea" placeholder={t("review_body_ph")} value={reviewText} onChange={(e) => setReviewText(e.target.value)} />
            <button type="submit" className="btn btn-primary">{t("review_submit")}</button>
          </form>

          <form onSubmit={submitStoryFeedback} style={{ paddingTop: "0.9rem", borderTop: "1px solid var(--border-subtle)", display: "grid", gap: "0.6rem" }}>
            <label htmlFor="story-feedback" className="field-label">{t("review_feedback_label")}</label>
            <textarea id="story-feedback" className="textarea" style={{ minBlockSize: "72px" }} placeholder={t("review_feedback_ph")} value={feedbackMsg} onChange={(e) => setFeedbackMsg(e.target.value)} />
            <button type="submit" className="btn btn-secondary btn-sm">{t("review_feedback_btn")}</button>
          </form>
        </div>

        <div className="panel" style={{ display: "grid", gap: "1rem", alignContent: "start" }}>
          <h2 style={{ fontSize: "1.25rem", fontWeight: 700 }}>
            {t("reviews_list_heading")} ({reviews.length}) · {(story.ratings_count || 0) > 0 ? `${Number(story.avg_rating || 0).toFixed(1)}★` : t("badge_new_unrated")}
          </h2>
          {reviews.length === 0 ? (
            <p style={{ color: "var(--text-muted)" }}>{t("reviews_none")}</p>
          ) : (
            <div style={{ display: "grid", gap: "0.75rem", maxBlockSize: "430px", overflowY: "auto" }}>
              {reviews.map((rv) => (
                <article key={rv.id} style={{ padding: "0.85rem", borderRadius: "12px", background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong>{rv.display_name}</strong>
                    <span style={{ color: "#fbbf24", fontWeight: 700 }}>{rv.rating}★</span>
                  </div>
                  {rv.title && <div style={{ fontWeight: 700, marginTop: "0.25rem" }}>{rv.title}</div>}
                  <p style={{ fontSize: "0.88rem", color: "var(--text-secondary)", marginTop: "0.25rem" }}>{rv.review_text}</p>
                  {rv.feedback_tags.length > 0 && (
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginTop: "0.45rem" }}>
                      {rv.feedback_tags.map((tgItem) => (
                        <span key={tgItem} className="badge" style={{ fontSize: "0.68rem" }}>{tfTag(tgItem)}</span>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Comments Section */}
      <section className="panel" aria-label={t("comments_heading")} style={{ display: "grid", gap: "1rem" }}>
        <h2 style={{ fontSize: "1.25rem", fontWeight: 700, display: "flex", alignItems: "center", gap: "0.45rem" }}>
          <MessageCircle size={19} color="#a78bfa" /> {t("comments_heading")} ({comments.length})
        </h2>

        <form onSubmit={submitComment} style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap" }}>
          <input
            aria-label={t("comments_post")}
            className="input"
            style={{ flex: "1 1 280px" }}
            placeholder={t("comments_ph")}
            value={commentText}
            onChange={(e) => setCommentText(e.target.value)}
          />
          <button type="submit" className="btn btn-primary">{t("comments_post")}</button>
        </form>

        <div style={{ display: "grid", gap: "0.7rem" }}>
          {comments.map((c) => (
            <article key={c.id} style={{ padding: "0.85rem 1rem", borderRadius: "12px", background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)", display: "grid", gap: "0.45rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ fontWeight: 700, fontSize: "0.92rem" }}>
                  {c.display_name} <span style={{ color: "var(--text-muted)", fontWeight: 500, fontSize: "0.78rem" }}>@{c.username}</span>
                </span>
                <span style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
                  {new Date(c.created_at).toLocaleDateString()}
                </span>
              </div>
              <p style={{ color: "var(--text-secondary)", fontSize: "0.92rem" }}>{c.content}</p>
              <div style={{ display: "flex", gap: "0.65rem" }}>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleCommentLike(c.id)} style={{ color: c.is_liked ? "#fbbf24" : undefined }}>
                  <ThumbsUp size={14} /> {c.likes_count}
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => {
                    setReportTarget({ type: "comment", id: c.id });
                    reportDialogRef.current?.showModal();
                  }}
                >
                  <Flag size={13} /> {t("reader_report")}
                </button>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* Report Modal */}
      <dialog ref={reportDialogRef} className="sv-dialog" closedby="any" aria-labelledby="rep-title">
        <div className="sv-dialog-inner">
          <h1 id="rep-title" style={{ fontFamily: "var(--font-serif)", fontSize: "1.45rem" }}>{t("report_modal_title")}</h1>
          <form onSubmit={submitReport} style={{ display: "grid", gap: "0.85rem" }}>
            <div>
              <label htmlFor="rep-reason" className="field-label">{t("report_reason_label")}</label>
              <select id="rep-reason" className="select" value={reportReason} onChange={(e) => setReportReason(e.target.value)}>
                <option value="Inappropriate or offensive content">{t("report_r1")}</option>
                <option value="Spam or misleading content">{t("report_r2")}</option>
                <option value="Plagiarism or copyright issue">{t("report_r3")}</option>
                <option value="Harassment">{t("report_r4")}</option>
              </select>
            </div>
            <div>
              <label htmlFor="rep-details" className="field-label">{t("report_details_label")}</label>
              <textarea id="rep-details" className="textarea" value={reportDetails} onChange={(e) => setReportDetails(e.target.value)} placeholder={t("report_details_ph")} />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.6rem" }}>
              <button type="button" className="btn btn-secondary" onClick={() => reportDialogRef.current?.close()}>{t("report_cancel")}</button>
              <button type="submit" className="btn btn-danger">{t("report_submit")}</button>
            </div>
          </form>
        </div>
      </dialog>
    </main>
  );
}
