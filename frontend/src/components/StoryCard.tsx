import { Link } from "react-router-dom";
import { BookOpen, Clock, Eye, Sparkles, Star } from "lucide-react";
import { buildApiUrl } from "../api/client";
import { LANGUAGE_LABELS } from "../i18n/translations";
import { Story } from "../types";
import { useLanguage } from "../context/LanguageContext";

interface StoryCardProps {
  story: Story;
  showProgress?: boolean;
  showReason?: boolean;
}

export function StoryCard({ story, showProgress, showReason }: StoryCardProps) {
  const { t, tg, tReason } = useLanguage();
  const langCode = story.language || "en";
  const langName = LANGUAGE_LABELS[langCode]?.native || langCode.toUpperCase();
  const aiModelLabel = story.ai_metadata?.model || story.ai_metadata?.provider || "";

  return (
    <div className="story-card-shell">
      <article className="story-card">
        <div className="story-cover-wrap">
          <Link to={`/stories/${story.id}`} aria-label={`${t("read_now")}: ${story.title}`}>
            <img
              src={buildApiUrl(story.cover_url || "/storage/covers/genres/default.webp")}
              alt={`${story.title}`}
              className="story-cover-img"
              decoding="async"
              onError={(e) => {
                const img = e.currentTarget;
                if (!img.dataset.fallbackApplied) {
                  img.dataset.fallbackApplied = "1";
                  img.src = buildApiUrl("/storage/covers/genres/default.webp");
                }
              }}
            />
          </Link>
          <div className="story-cover-badges">
            <span className="badge">{langName}</span>
            {story.is_ai_generated && (
              <span className="badge badge-amber" title={aiModelLabel ? `Model: ${aiModelLabel}` : t("badge_ai_full")}>
                <Sparkles size={11} aria-hidden="true" />
                {t("badge_ai")}
              </span>
            )}
          </div>
        </div>

        <div className="story-card-body">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.4rem" }}>
            <span style={{ fontSize: "0.75rem", fontWeight: 700, color: "#c4b5fd" }}>{tg(story.genre)}</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.22rem", fontSize: "0.78rem", color: "#fbbf24", fontWeight: 700 }}>
              <Star size={13} fill={(story.ratings_count || 0) > 0 ? "#fbbf24" : "none"} stroke="#fbbf24" aria-hidden="true" />
              {(story.ratings_count || 0) > 0 ? `${Number(story.avg_rating || 0).toFixed(1)} (${story.ratings_count})` : t("badge_new_unrated")}
            </span>
          </div>

          <h3 className="story-card-title">
            <Link to={`/stories/${story.id}`} style={{ color: "inherit" }}>
              {story.title}
            </Link>
          </h3>

          <Link
            to={`/authors/${story.author_id}`}
            style={{ fontSize: "0.82rem", color: "var(--text-secondary)", fontWeight: 500 }}
          >
            {t("by_author")} {story.author_name}
          </Link>

          <p className="story-card-desc">{story.description}</p>

          {showReason && story.recommendation_reason && (
            <p style={{ fontSize: "0.75rem", color: "#fcd34d", fontWeight: 600 }}>
              ✦ {tReason(story.recommendation_reason)}
            </p>
          )}

          {showProgress && story.reading_progress && (
            <div style={{ display: "grid", gap: "0.25rem", marginTop: "0.2rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.74rem", color: "var(--text-muted)" }}>
                <span>{t("lbl_chapter_short")} {story.reading_progress.chapter_number}</span>
                <span>{Math.round(story.reading_progress.progress_percent)}%</span>
              </div>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${story.reading_progress.progress_percent}%` }} />
              </div>
            </div>
          )}

          <div className="story-card-meta">
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.28rem" }}>
              <Clock size={13} aria-hidden="true" />
              {story.reading_time_minutes ?? 1} {t("min_read")}
            </span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.28rem" }}>
              <Eye size={13} aria-hidden="true" />
              {Number(story.views_count || 0).toLocaleString()}
            </span>
            <Link
              to={`/stories/${story.id}`}
              style={{ display: "inline-flex", alignItems: "center", gap: "0.25rem", color: "#fbbf24", fontWeight: 700 }}
            >
              <BookOpen size={13} aria-hidden="true" />
              {t("read_short")}
            </Link>
          </div>
        </div>
      </article>
    </div>
  );
}
