import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  BookOpen,
  Compass,
  Feather,
  Flame,
  HeartHandshake,
  Sparkles,
  Star,
  TrendingUp,
  UserPlus,
  Users,
} from "lucide-react";
import { api, buildApiUrl } from "../api/client";
import { StoryCard } from "../components/StoryCard";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { useToast } from "../context/ToastContext";
import { LANGUAGE_LABELS } from "../i18n/translations";
import { AuthorCard, Genre, Story } from "../types";

interface HomeFeed {
  active_genre?: string;
  active_language?: string;
  genre_stories?: Story[];
  featured: Story[];
  trending: Story[];
  recently_published: Story[];
  most_popular: Story[];
  recommended: Story[];
  continue_reading: Story[];
  new_authors: AuthorCard[];
  latest_ai_stories: Story[];
}

const asArray = <T,>(val: unknown): T[] => (Array.isArray(val) ? val : []);

function normalizeHomeFeed(raw: any): HomeFeed {
  return {
    active_genre: typeof raw?.active_genre === "string" ? raw.active_genre : undefined,
    active_language: typeof raw?.active_language === "string" ? raw.active_language : undefined,
    genre_stories: asArray<Story>(raw?.genre_stories),
    featured: asArray<Story>(raw?.featured),
    trending: asArray<Story>(raw?.trending),
    recently_published: asArray<Story>(raw?.recently_published),
    most_popular: asArray<Story>(raw?.most_popular),
    recommended: asArray<Story>(raw?.recommended),
    continue_reading: asArray<Story>(raw?.continue_reading),
    new_authors: asArray<AuthorCard>(raw?.new_authors),
    latest_ai_stories: asArray<Story>(raw?.latest_ai_stories),
  };
}

export function HomePage() {
  const { user } = useAuth();
  const { language, t, tg, tgd } = useLanguage();
  const { notify } = useToast();
  const navigate = useNavigate();

  const [genres, setGenres] = useState<Genre[]>([]);
  const [selectedGenre, setSelectedGenre] = useState<string>("All");
  const [feed, setFeed] = useState<HomeFeed | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>("");

  useEffect(() => {
    api
      .get<{ genres: Genre[] }>(`/api/genres?language=${encodeURIComponent(language)}`)
      .then((res) => setGenres(Array.isArray(res?.genres) ? res.genres : []))
      .catch(() => setGenres([]));
  }, [language]);

  const loadFeed = (genreFilter: string, langFilter: string) => {
    setLoading(true);
    setError("");
    const params = new URLSearchParams();
    params.set("language", langFilter);
    if (genreFilter && genreFilter !== "All") {
      params.set("genre", genreFilter);
    }
    api
      .get<HomeFeed>(`/api/home?${params.toString()}`)
      .then((data) => setFeed(normalizeHomeFeed(data)))
      .catch((err) => {
        setFeed(null);
        setError(err?.message || "Could not load stories.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadFeed(selectedGenre, language);
  }, [selectedGenre, language, user?.id]);

  const handleFollowToggle = async (authorId: number) => {
    if (!user) {
      notify("Please log in to follow authors.", "info");
      navigate("/login");
      return;
    }
    try {
      const res = await api.post<{ is_following: boolean; followers_count: number }>(`/api/authors/${authorId}/follow`);
      setFeed((prev) =>
        prev
          ? {
              ...prev,
              new_authors: prev.new_authors.map((a) =>
                a.id === authorId ? { ...a, is_following: res.is_following, followers_count: res.followers_count } : a
              ),
            }
          : prev
      );
      notify(res.is_following ? "Author followed!" : "Unfollowed author.", "success");
    } catch (err: any) {
      notify(err?.message || "Action failed.", "error");
    }
  };

  const spotlight = feed?.featured?.[0];

  return (
    <div>
      {/* Genre Navigation Panel */}
      <div className="genre-rail-wrap">
        <div className="container">
          <nav className="genre-rail" aria-label="Story Genres">
            <button
              type="button"
              className={`genre-pill ${selectedGenre === "All" ? "active" : ""}`}
              onClick={() => setSelectedGenre("All")}
            >
              <span>{t("all_genres")}</span>
            </button>
            {genres.map((g) => (
              <button
                key={g.id}
                type="button"
                className={`genre-pill ${selectedGenre === g.name ? "active" : ""}`}
                onClick={() => setSelectedGenre(g.name)}
              >
                <span
                  aria-hidden="true"
                  style={{
                    inlineSize: "8px",
                    blockSize: "8px",
                    borderRadius: "50%",
                    backgroundColor: g.accent_color,
                  }}
                />
                <span>{tg(g.name)}</span>
              </button>
            ))}
          </nav>
        </div>
      </div>

      <main id="main-content" className="container" style={{ paddingBlock: "1.6rem", display: "flex", flexDirection: "column", gap: "2.4rem" }}>
        {/* Hero Spotlight */}
        <section className="hero-banner" aria-label="StoryVerse Spotlight">
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(min(280px, 100%), 1fr))",
              gap: "2rem",
              alignItems: "center",
            }}
          >
            <div style={{ display: "grid", gap: "1rem" }}>
              <span className="badge badge-amber" style={{ justifySelf: "start" }}>
                <Sparkles size={13} aria-hidden="true" />
                {t("hero_eyebrow")}
              </span>
              <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(2rem, 1.4rem + 2.4vw, 3.25rem)", lineHeight: 1.12 }}>
                {t("hero_title")}
              </h1>
              <p style={{ color: "var(--text-secondary)", fontSize: "1.03rem", maxInlineSize: "58ch" }}>
                {t("hero_subtitle")}
              </p>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", marginTop: "0.35rem" }}>
                <Link to="/ai-writer" className="btn btn-amber">
                  <Feather size={18} aria-hidden="true" />
                  {t("hero_cta_write")}
                </Link>
                <Link to="/discover" className="btn btn-secondary">
                  <Compass size={18} aria-hidden="true" />
                  {t("hero_cta_discover")}
                </Link>
              </div>
            </div>

            {spotlight && (
              <article
                className="panel"
                style={{
                  display: "grid",
                  gridTemplateColumns: "96px minmax(0, 1fr)",
                  gap: "1rem",
                  alignItems: "center",
                  background: "rgba(11, 16, 33, 0.78)",
                  borderColor: "var(--border-strong)",
                }}
              >
                <img
                  src={buildApiUrl(spotlight.cover_url || "/storage/covers/genres/default.webp")}
                  alt={`${spotlight.title} cover`}
                  style={{ inlineSize: "96px", aspectRatio: "7 / 10", objectFit: "cover", borderRadius: "12px" }}
                  onError={(e) => {
                    const img = e.currentTarget;
                    if (!img.dataset.fallbackApplied) {
                      img.dataset.fallbackApplied = "1";
                      img.src = buildApiUrl("/storage/covers/genres/default.webp");
                    }
                  }}
                />
                <div style={{ display: "grid", gap: "0.45rem", minInlineSize: 0 }}>
                  <span className="badge" style={{ justifySelf: "start" }}>
                    {t("badge_featured")} · {tg(spotlight.genre)}
                  </span>
                  <h2 style={{ fontFamily: "var(--font-serif)", fontSize: "1.25rem", lineHeight: 1.25 }}>
                    {spotlight.title}
                  </h2>
                  <p style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                    {t("by_author")} {spotlight.author_name} · ★ {spotlight.ratings_count > 0 ? Number(spotlight.avg_rating || 0).toFixed(1) : t("badge_new_unrated")}
                  </p>
                  <p
                    style={{
                      fontSize: "0.85rem",
                      color: "var(--text-secondary)",
                      display: "-webkit-box",
                      WebkitLineClamp: 2,
                      WebkitBoxOrient: "vertical",
                      overflow: "hidden",
                    }}
                  >
                    {spotlight.description}
                  </p>
                  <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.25rem" }}>
                    <Link to={`/stories/${spotlight.id}`} className="btn btn-primary btn-sm">
                      <BookOpen size={14} /> {t("read_now")}
                    </Link>
                  </div>
                </div>
              </article>
            )}
          </div>
        </section>

        {error && (
          <div className="panel" role="alert" style={{ borderColor: "var(--accent-coral)" }}>
            <p>{error}</p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => loadFeed(selectedGenre, language)} style={{ marginTop: "0.6rem" }}>
              {t("btn_retry")}
            </button>
          </div>
        )}

        {loading && (
          <div className="story-grid" aria-busy="true">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="skeleton" style={{ blockSize: "340px" }} />
            ))}
          </div>
        )}

        {!loading && feed && (
          <>
            {selectedGenre !== "All" && (
              <section aria-labelledby="sec-genre-active">
                <div className="section-head" style={{ alignItems: "flex-start" }}>
                  <div>
                    <h2 id="sec-genre-active" className="section-title">
                      <Sparkles size={20} color="#f59e0b" />
                      {tg(selectedGenre)} {t("stories_suffix")} ({LANGUAGE_LABELS[language].native})
                    </h2>
                    <p style={{ fontSize: "0.86rem", color: "var(--text-muted)", marginTop: "0.25rem" }}>
                      {tgd(selectedGenre, genres.find((g) => g.name === selectedGenre)?.description || "")}
                    </p>
                  </div>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedGenre("All")}>
                    {t("clear_filter")}
                  </button>
                </div>
                {feed.genre_stories && feed.genre_stories.length > 0 ? (
                  <div className="story-grid">
                    {feed.genre_stories.map((story) => (
                      <StoryCard key={story.id} story={story} />
                    ))}
                  </div>
                ) : (
                  <p className="panel" style={{ color: "var(--text-muted)" }}>
                    {t("no_genre_stories_yet")}
                  </p>
                )}
              </section>
            )}
            {/* Continue Reading */}
            {feed.continue_reading.length > 0 && (
              <section aria-labelledby="sec-continue">
                <div className="section-head">
                  <h2 id="sec-continue" className="section-title">
                    <BookOpen size={20} color="#f59e0b" />
                    {t("sec_continue")}
                  </h2>
                  <Link to="/library" className="btn btn-ghost btn-sm">
                    {t("link_view_library")} →
                  </Link>
                </div>
                <div className="story-rail">
                  {feed.continue_reading.map((story) => (
                    <StoryCard key={story.id} story={story} showProgress />
                  ))}
                </div>
              </section>
            )}

            {/* Recommended For You */}
            <section aria-labelledby="sec-recommended">
              <div className="section-head">
                <h2 id="sec-recommended" className="section-title">
                  <HeartHandshake size={20} color="#a78bfa" />
                  {t("sec_recommended")}
                </h2>
                <Link to="/discover?sort=rating" className="btn btn-ghost btn-sm">
                  {t("link_personalize_profile")} →
                </Link>
              </div>
              {feed.recommended.length ? (
                <div className="story-rail">
                  {feed.recommended.map((story) => (
                    <StoryCard key={story.id} story={story} showReason />
                  ))}
                </div>
              ) : (
                <p className="panel" style={{ color: "var(--text-muted)" }}>{t("empty_stories")}</p>
              )}
            </section>

            {/* Featured Stories */}
            <section aria-labelledby="sec-featured">
              <div className="section-head">
                <h2 id="sec-featured" className="section-title">
                  <Star size={20} color="#f59e0b" />
                  {t("sec_featured")}
                </h2>
                <Link to="/discover" className="btn btn-ghost btn-sm">
                  {t("link_see_all")} →
                </Link>
              </div>
              {feed.featured.length ? (
                <div className="story-rail">
                  {feed.featured.map((story) => (
                    <StoryCard key={story.id} story={story} />
                  ))}
                </div>
              ) : (
                <p className="panel" style={{ color: "var(--text-muted)" }}>{t("empty_stories")}</p>
              )}
            </section>

            {/* Trending Stories */}
            <section aria-labelledby="sec-trending">
              <div className="section-head">
                <h2 id="sec-trending" className="section-title">
                  <Flame size={20} color="#fb7185" />
                  {t("sec_trending")}
                </h2>
                <Link to="/discover?sort=trending" className="btn btn-ghost btn-sm">
                  {t("link_explore_trending")} →
                </Link>
              </div>
              {feed.trending.length ? (
                <div className="story-rail">
                  {feed.trending.map((story) => (
                    <StoryCard key={story.id} story={story} />
                  ))}
                </div>
              ) : (
                <p className="panel" style={{ color: "var(--text-muted)" }}>{t("empty_stories")}</p>
              )}
            </section>

            {/* Latest AI Generated Stories */}
            <section aria-labelledby="sec-ai">
              <div className="section-head">
                <h2 id="sec-ai" className="section-title">
                  <Sparkles size={20} color="#f59e0b" />
                  {t("sec_ai_latest")}
                </h2>
                <Link to="/ai-writer" className="btn btn-secondary btn-sm">
                  {t("link_create_ai")} →
                </Link>
              </div>
              {feed.latest_ai_stories.length ? (
                <div className="story-rail">
                  {feed.latest_ai_stories.map((story) => (
                    <StoryCard key={story.id} story={story} />
                  ))}
                </div>
              ) : (
                <p className="panel" style={{ color: "var(--text-muted)" }}>{t("empty_stories")}</p>
              )}
            </section>

            {/* Recently Published */}
            <section aria-labelledby="sec-recent">
              <div className="section-head">
                <h2 id="sec-recent" className="section-title">
                  <TrendingUp size={20} color="#34d399" />
                  {t("sec_recent")}
                </h2>
                <Link to="/discover?sort=recent" className="btn btn-ghost btn-sm">
                  {t("link_browse_newest")} →
                </Link>
              </div>
              {feed.recently_published.length ? (
                <div className="story-rail">
                  {feed.recently_published.map((story) => (
                    <StoryCard key={story.id} story={story} />
                  ))}
                </div>
              ) : (
                <p className="panel" style={{ color: "var(--text-muted)" }}>{t("empty_stories")}</p>
              )}
            </section>

            {/* Most Popular */}
            <section aria-labelledby="sec-popular">
              <div className="section-head">
                <h2 id="sec-popular" className="section-title">
                  <BookOpen size={20} color="#60a5fa" />
                  {t("sec_popular")}
                </h2>
                <Link to="/discover?sort=popular" className="btn btn-ghost btn-sm">
                  {t("link_most_popular")} →
                </Link>
              </div>
              {feed.most_popular.length ? (
                <div className="story-rail">
                  {feed.most_popular.map((story) => (
                    <StoryCard key={story.id} story={story} />
                  ))}
                </div>
              ) : (
                <p className="panel" style={{ color: "var(--text-muted)" }}>{t("empty_stories")}</p>
              )}
            </section>

            {/* New & Featured Authors */}
            <section aria-labelledby="sec-authors">
              <div className="section-head">
                <h2 id="sec-authors" className="section-title">
                  <Users size={20} color="#c084fc" />
                  {t("sec_new_authors")}
                </h2>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: "1rem" }}>
                {feed.new_authors.map((author) => (
                  <article key={author.id} className="panel" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
                      {author.avatar_url ? (
                        <img
                          src={buildApiUrl(author.avatar_url)}
                          alt={author.display_name}
                          style={{ inlineSize: "48px", blockSize: "48px", borderRadius: "50%", objectFit: "cover" }}
                        />
                      ) : (
                        <div
                          style={{
                            inlineSize: "48px",
                            blockSize: "48px",
                            borderRadius: "50%",
                            background: "linear-gradient(135deg, var(--accent-purple), var(--accent-amber))",
                            color: "#090d1a",
                            display: "grid",
                            placeItems: "center",
                            fontWeight: 800,
                          }}
                        >
                          {(author.display_name || author.username || "A").slice(0, 2).toUpperCase()}
                        </div>
                      )}
                      <div style={{ minInlineSize: 0 }}>
                        <h3 style={{ fontSize: "1rem", fontWeight: 700 }}>
                          <Link to={`/authors/${author.id}`}>{author.display_name}</Link>
                        </h3>
                        <p style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                          @{author.username} · {author.published_stories_count} {t("lbl_stories")}
                        </p>
                      </div>
                    </div>
                    <p style={{ fontSize: "0.84rem", color: "var(--text-secondary)", flex: 1 }}>
                      {author.bio || t("default_author_bio")}
                    </p>
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: "0.8rem", color: "var(--text-muted)" }}>
                      <span>{author.published_stories_count} {t("lbl_stories")}</span>
                      <span>{author.followers_count} {t("lbl_followers")}</span>
                    </div>
                    <div style={{ display: "flex", gap: "0.5rem" }}>
                      <Link to={`/authors/${author.id}`} className="btn btn-secondary btn-sm" style={{ flex: 1 }}>
                        {t("btn_view_profile")}
                      </Link>
                      {(!user || user.id !== author.id) && (
                        <button
                          type="button"
                          className={`btn btn-sm ${author.is_following ? "btn-secondary" : "btn-primary"}`}
                          onClick={() => handleFollowToggle(author.id)}
                        >
                          <UserPlus size={14} />
                          {author.is_following ? t("following") : t("follow")}
                        </button>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            </section>
          </>
        )}
      </main>
    </div>
  );
}
