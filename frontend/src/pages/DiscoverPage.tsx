import { FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Filter, Search, Sparkles, X } from "lucide-react";
import { api } from "../api/client";
import { StoryCard } from "../components/StoryCard";
import { useLanguage } from "../context/LanguageContext";
import { LANGUAGE_LABELS } from "../i18n/translations";
import { Genre, Story } from "../types";

const EXAMPLE_QUERIES = [
  "An emotional friendship story between two school students.",
  "A tiger escaped from a zoo in the middle of a busy city.",
  "Mystery train stopped in mountain fog",
  "Clockwork lotus magic fantasy",
];

export function DiscoverPage() {
  const { language, t, tg } = useLanguage();
  const [searchParams, setSearchParams] = useSearchParams();

  const [genres, setGenres] = useState<Genre[]>([]);
  const [q, setQ] = useState(searchParams.get("q") || "");
  const [genre, setGenre] = useState(searchParams.get("genre") || "All");
  const [author, setAuthor] = useState(searchParams.get("author") || "");
  const [minRating, setMinRating] = useState(searchParams.get("min_rating") || "0");
  const [minViews, setMinViews] = useState(searchParams.get("min_views") || "0");
  const [timeframe, setTimeframe] = useState(searchParams.get("timeframe") || "all");
  const [aiFilter, setAiFilter] = useState(searchParams.get("ai") || "all");
  const [sort, setSort] = useState(searchParams.get("sort") || "relevance");

  const [stories, setStories] = useState<Story[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .get<{ genres: Genre[] }>(`/api/genres?language=${encodeURIComponent(language)}`)
      .then((r) => setGenres(Array.isArray(r?.genres) ? r.genres : []))
      .catch(() => setGenres([]));
  }, [language]);

  const fetchDiscover = async (queryOverride?: string) => {
    setLoading(true);
    setError("");
    const activeQ = queryOverride !== undefined ? queryOverride : q;
    const params = new URLSearchParams();
    if (activeQ.trim()) params.set("q", activeQ.trim());
    if (genre && genre !== "All") params.set("genre", genre);
    params.set("language", language);
    if (author.trim()) params.set("author", author.trim());
    if (Number(minRating) > 0) params.set("min_rating", minRating);
    if (Number(minViews) > 0) params.set("min_views", minViews);
    if (timeframe !== "all") params.set("timeframe", timeframe);
    if (aiFilter === "ai") params.set("ai_only", "true");
    if (aiFilter === "human") params.set("ai_only", "false");
    params.set("sort", sort);

    try {
      const res = await api.get<{ stories: Story[]; total: number }>(`/api/stories/discover?${params.toString()}`);
      setStories(Array.isArray(res?.stories) ? res.stories : []);
    } catch (err: any) {
      setStories([]);
      setError(err?.message || "Failed to search stories.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDiscover();
  }, [genre, language, minRating, minViews, timeframe, aiFilter, sort]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const next = new URLSearchParams();
    if (q.trim()) next.set("q", q.trim());
    if (genre !== "All") next.set("genre", genre);
    setSearchParams(next);
    fetchDiscover();
  };

  const resetFilters = () => {
    setQ("");
    setGenre("All");
    setAuthor("");
    setMinRating("0");
    setMinViews("0");
    setTimeframe("all");
    setAiFilter("all");
    setSort("relevance");
    setSearchParams({});
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2rem", display: "grid", gap: "1.5rem" }}>
      <header style={{ display: "grid", gap: "0.55rem" }}>
        <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(1.75rem, 1.3rem + 1.5vw, 2.5rem)" }}>
          {t("discover_title")}
        </h1>
        <p style={{ color: "var(--text-secondary)", maxInlineSize: "68ch" }}>
          {t("discover_subtitle")}
        </p>
      </header>

      <section className="panel" aria-label="Story Search and Filters">
        <search>
          <form onSubmit={handleSubmit} style={{ display: "grid", gap: "1rem" }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem" }}>
              <div style={{ flex: "1 1 340px", position: "relative" }}>
                <label htmlFor="discover-query" className="visually-hidden">
                  Search stories
                </label>
                <input
                  id="discover-query"
                  type="search"
                  className="input"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder={t("discover_placeholder")}
                  style={{ paddingInlineStart: "2.65rem" }}
                />
                <Search
                  size={18}
                  aria-hidden="true"
                  style={{ position: "absolute", insetInlineStart: "0.9rem", insetBlockStart: "50%", transform: "translateY(-50%)", color: "var(--text-muted)" }}
                />
              </div>
              <button type="submit" className="btn btn-primary">
                <Search size={17} aria-hidden="true" /> {t("btn_search_stories")}
              </button>
              <button type="button" className="btn btn-secondary" onClick={resetFilters}>
                <X size={16} aria-hidden="true" /> {t("btn_reset")}
              </button>
            </div>

            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.45rem" }}>
              <span style={{ fontSize: "0.78rem", color: "var(--text-muted)", display: "inline-flex", alignItems: "center", gap: "0.3rem" }}>
                <Sparkles size={13} color="#f59e0b" /> {t("lbl_try_examples")}
              </span>
              {EXAMPLE_QUERIES.map((sample) => (
                <button
                  key={sample}
                  type="button"
                  className="genre-pill"
                  style={{ minBlockSize: "30px", fontSize: "0.76rem", padding: "0.2rem 0.65rem" }}
                  onClick={() => {
                    setQ(sample);
                    fetchDiscover(sample);
                  }}
                >
                  “{sample}”
                </button>
              ))}
            </div>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(165px, 1fr))",
                gap: "0.75rem",
                paddingTop: "0.5rem",
                borderTop: "1px solid var(--border-subtle)",
              }}
            >
              <div>
                <label htmlFor="f-genre" className="field-label">{t("filter_genre")}</label>
                <select id="f-genre" className="select" value={genre} onChange={(e) => setGenre(e.target.value)}>
                  <option value="All">{t("all_genres")}</option>
                  {genres.map((g) => (
                    <option key={g.id} value={g.name}>{tg(g.name)}</option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="f-author" className="field-label">{t("filter_author")}</label>
                <input
                  id="f-author"
                  type="text"
                  className="input"
                  placeholder={t("filter_author_ph")}
                  value={author}
                  onChange={(e) => setAuthor(e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="f-rating" className="field-label">{t("filter_min_rating")}</label>
                <select id="f-rating" className="select" value={minRating} onChange={(e) => setMinRating(e.target.value)}>
                  <option value="0">{t("filter_any_rating")}</option>
                  <option value="4.5">{t("filter_rating_45plus")}</option>
                  <option value="4">{t("filter_rating_4plus")}</option>
                  <option value="3">3.0+ ★</option>
                </select>
              </div>

              <div>
                <label htmlFor="f-pop" className="field-label">{t("filter_popularity")}</label>
                <select id="f-pop" className="select" value={minViews} onChange={(e) => setMinViews(e.target.value)}>
                  <option value="0">{t("filter_all_reads")}</option>
                  <option value="500">500+ {t("lbl_reads")}</option>
                  <option value="1500">{t("filter_popular_1000")}</option>
                </select>
              </div>

              <div>
                <label htmlFor="f-time" className="field-label">{t("filter_published")}</label>
                <select id="f-time" className="select" value={timeframe} onChange={(e) => setTimeframe(e.target.value)}>
                  <option value="all">{t("filter_all_time")}</option>
                  <option value="7d">{t("filter_last_7_days")}</option>
                  <option value="30d">{t("filter_last_30_days")}</option>
                </select>
              </div>

              <div>
                <label htmlFor="f-ai" className="field-label">{t("filter_origin")}</label>
                <select id="f-ai" className="select" value={aiFilter} onChange={(e) => setAiFilter(e.target.value)}>
                  <option value="all">{t("filter_all_stories")}</option>
                  <option value="ai">{t("filter_ai_stories")}</option>
                  <option value="human">{t("filter_human_authors")}</option>
                </select>
              </div>

              <div>
                <label htmlFor="f-sort" className="field-label">{t("filter_sort_by")}</label>
                <select id="f-sort" className="select" value={sort} onChange={(e) => setSort(e.target.value)}>
                  <option value="relevance">{t("sort_recommended")}</option>
                  <option value="trending">{t("sort_trending")}</option>
                  <option value="recent">{t("sort_recent")}</option>
                  <option value="popular">{t("sort_popular")}</option>
                  <option value="rating">{t("sort_rating")}</option>
                </select>
              </div>
            </div>
          </form>
        </search>
      </section>

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem", color: "var(--text-secondary)", fontSize: "0.92rem" }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
          <Filter size={16} aria-hidden="true" />
          {t("showing_prefix")} <strong>{stories.length}</strong> {t("matching_stories_suffix")}
        </span>
        <span className="badge">
          {t("lbl_language_colon")} {LANGUAGE_LABELS[language].native} ({LANGUAGE_LABELS[language].name})
        </span>
      </div>

      {error && (
        <div className="panel" role="alert" style={{ borderColor: "var(--accent-coral)" }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="story-grid">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="skeleton" style={{ blockSize: "340px" }} />
          ))}
        </div>
      ) : stories.length === 0 ? (
        <div className="panel" style={{ textAlign: "center", paddingBlock: "3rem" }}>
          <p style={{ fontSize: "1.08rem", fontWeight: 600 }}>{t("empty_stories")}</p>
          <p style={{ color: "var(--text-muted)", marginTop: "0.4rem" }}>
            {t("discover_empty_hint")}
          </p>
        </div>
      ) : (
        <div className="story-grid">
          {stories.map((story) => (
            <StoryCard key={story.id} story={story} />
          ))}
        </div>
      )}
    </main>
  );
}
