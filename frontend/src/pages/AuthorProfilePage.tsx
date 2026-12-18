import { FormEvent, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Activity, BookOpen, CheckCircle2, FolderPlus, Layers, Plus, Trash2, UserPlus } from "lucide-react";
import { api, buildApiUrl } from "../api/client";
import { StoryCard } from "../components/StoryCard";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { useToast } from "../context/ToastContext";
import { LANGUAGE_LABELS, LanguageCode } from "../i18n/translations";
import { Story } from "../types";

interface AuthorDetailResponse {
  author: {
    id: number;
    username: string;
    display_name: string;
    role: string;
    bio: string;
    avatar_url: string;
    preferred_language: string;
    is_verified_author: boolean;
    total_published_stories: number;
    total_views: number;
    total_likes: number;
    total_followers: number;
    total_following: number;
    is_following: boolean;
    created_at: string;
  };
  collections: {
    id: number;
    title: string;
    description: string;
    created_at: string;
    stories: Story[];
  }[];
  popular_stories: Story[];
  recent_stories: Story[];
  other_language_originals?: Story[];
  activity: {
    type: string;
    title: string;
    subtitle: string;
    story_id: number;
    timestamp: string;
  }[];
}

export function AuthorProfilePage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const { language, t, tg } = useLanguage();
  const { notify } = useToast();

  const [data, setData] = useState<AuthorDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [colTitle, setColTitle] = useState("");
  const [colDesc, setColDesc] = useState("");
  const [selectedCollectionId, setSelectedCollectionId] = useState<string>("");

  const loadAuthor = () => {
    if (!id) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    api
      .get<AuthorDetailResponse>(`/api/authors/${id}?language=${encodeURIComponent(language)}`)
      .then((res) => {
        if (!res?.author || typeof res.author !== "object") {
          throw new Error("Author profile data is unavailable.");
        }
        const normalized: AuthorDetailResponse = {
          ...res,
          collections: Array.isArray(res.collections) ? res.collections : [],
          popular_stories: Array.isArray(res.popular_stories) ? res.popular_stories : [],
          recent_stories: Array.isArray(res.recent_stories) ? res.recent_stories : [],
          other_language_originals: Array.isArray(res.other_language_originals) ? res.other_language_originals : [],
          activity: Array.isArray(res.activity) ? res.activity : [],
        };
        setData(normalized);
        if (normalized.collections.length && !selectedCollectionId) {
          setSelectedCollectionId(String(normalized.collections[0].id));
        }
      })
      .catch((err) => {
        setData(null);
        const msg = err?.message || "Could not load author profile.";
        setError(msg);
        notify(msg, "error");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAuthor();
  }, [id, user?.id, language]);

  if (loading) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "2rem" }}>
        <div className="skeleton" style={{ blockSize: "340px" }} />
      </main>
    );
  }

  if (error || !data || !data.author) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "620px" }}>
        <div className="panel" role="alert" style={{ borderColor: "var(--accent-coral)", display: "grid", gap: "0.75rem" }}>
          <h1 style={{ fontFamily: "var(--font-serif)" }}>Unable to load author profile</h1>
          <p style={{ color: "var(--text-secondary)" }}>{error || "Author profile not found."}</p>
          <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
            <button type="button" className="btn btn-primary btn-sm" onClick={loadAuthor}>
              {t("btn_retry")}
            </button>
            <Link to="/" className="btn btn-secondary btn-sm">
              Back Home
            </Link>
          </div>
        </div>
      </main>
    );
  }

  const {
    author,
    collections = [],
    popular_stories = [],
    recent_stories = [],
    other_language_originals = [],
    activity = [],
  } = data;
  const isOwner = user && user.id === author.id;
  const activeLangLabel = LANGUAGE_LABELS[language as LanguageCode]?.name || language.toUpperCase();

  const handleFollow = async () => {
    if (!user) {
      notify("Please log in to follow authors.", "info");
      return;
    }
    const res = await api.post<{ is_following: boolean; followers_count: number }>(`/api/authors/${author.id}/follow`);
    setData((prev) =>
      prev ? { ...prev, author: { ...prev.author, is_following: res.is_following, total_followers: res.followers_count } } : prev
    );
  };

  const createCollection = async (e: FormEvent) => {
    e.preventDefault();
    if (!colTitle.trim()) return;
    try {
      await api.post("/api/authors/collections", { title: colTitle, description: colDesc });
      setColTitle("");
      setColDesc("");
      notify("Story collection created!", "success");
      loadAuthor();
    } catch (err: any) {
      notify(err?.message || "Failed to create collection.", "error");
    }
  };

  const assignToCollection = async (storyId: number) => {
    if (!selectedCollectionId) return;
    try {
      const res = await api.post<{ added: boolean }>(`/api/authors/collections/${selectedCollectionId}/stories/${storyId}`);
      notify(res.added ? "Added story to collection!" : "Removed story from collection.", "success");
      loadAuthor();
    } catch (err: any) {
      notify(err?.message || "Collection update failed.", "error");
    }
  };

  const deleteStory = async (storyId: number) => {
    await api.del(`/api/stories/${storyId}`);
    notify("Story removed.", "success");
    loadAuthor();
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2rem", display: "grid", gap: "2rem" }}>
      {/* Author Banner */}
      <section className="hero-banner" style={{ display: "grid", gap: "1.2rem" }}>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "1.2rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "1.2rem", flexWrap: "wrap" }}>
            {author.avatar_url ? (
              <img src={buildApiUrl(author.avatar_url)} alt={author.display_name} style={{ inlineSize: "92px", blockSize: "92px", borderRadius: "50%", objectFit: "cover", border: "3px solid var(--accent-amber)" }} />
            ) : (
              <div style={{ inlineSize: "92px", blockSize: "92px", borderRadius: "50%", background: "linear-gradient(135deg, var(--accent-purple), var(--accent-amber))", color: "#090d1a", display: "grid", placeItems: "center", fontWeight: 800, fontSize: "1.8rem" }}>
                {(author.display_name || author.username || "A").slice(0, 2).toUpperCase()}
              </div>
            )}

            <div style={{ display: "grid", gap: "0.35rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(1.6rem, 1.3rem + 1vw, 2.3rem)" }}>
                  {author.display_name}
                </h1>
                {author.is_verified_author && (
                  <span className="badge badge-emerald"><CheckCircle2 size={12} /> {t("badge_verified_author")}</span>
                )}
                {author.role === "admin" && <span className="badge">{t("nav_admin")}</span>}
              </div>
              <p style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>@{author.username}</p>
              <p style={{ color: "var(--text-secondary)", maxInlineSize: "62ch" }}>
                {author.bio || t("default_author_bio")}
              </p>
            </div>
          </div>

          <div style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap" }}>
            {isOwner ? (
              <>
                <Link to="/profile-setup" className="btn btn-secondary">{t("btn_edit_profile")}</Link>
                <Link to="/ai-writer" className="btn btn-amber">{t("library_write_new")}</Link>
              </>
            ) : (
              <button type="button" className={`btn ${author.is_following ? "btn-secondary" : "btn-primary"}`} onClick={handleFollow}>
                <UserPlus size={17} /> {author.is_following ? t("following") : t("follow_author")}
              </button>
            )}
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: "0.75rem", paddingTop: "1rem", borderTop: "1px solid var(--border-subtle)" }}>
          <div className="panel" style={{ padding: "0.8rem" }}>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{t("author_pub_stories")}</div>
            <div style={{ fontSize: "1.45rem", fontWeight: 800 }}>{author.total_published_stories}</div>
          </div>
          <div className="panel" style={{ padding: "0.8rem" }}>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{t("author_followers")}</div>
            <div style={{ fontSize: "1.45rem", fontWeight: 800 }}>{author.total_followers ?? 0}</div>
          </div>
          <div className="panel" style={{ padding: "0.8rem" }}>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{t("author_total_reads")}</div>
            <div style={{ fontSize: "1.45rem", fontWeight: 800 }}>{Number(author.total_views || 0).toLocaleString()}</div>
          </div>
          <div className="panel" style={{ padding: "0.8rem" }}>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{t("author_story_likes")}</div>
            <div style={{ fontSize: "1.45rem", fontWeight: 800 }}>{Number(author.total_likes || 0).toLocaleString()}</div>
          </div>
        </div>
      </section>

      {/* Story Collections */}
      <section aria-labelledby="col-heading" style={{ display: "grid", gap: "1rem" }}>
        <div className="section-head">
          <h2 id="col-heading" className="section-title"><Layers size={20} color="#f59e0b" /> {t("author_collections")} ({collections.length})</h2>
        </div>

        {isOwner && (
          <form onSubmit={createCollection} className="panel" style={{ display: "flex", flexWrap: "wrap", gap: "0.7rem", alignItems: "end" }}>
            <div style={{ flex: "1 1 200px" }}>
              <label htmlFor="col-title" className="field-label">Collection Title</label>
              <input id="col-title" className="input" required value={colTitle} onChange={(e) => setColTitle(e.target.value)} placeholder="e.g. Monsoon Chronicles" />
            </div>
            <div style={{ flex: "2 1 260px" }}>
              <label htmlFor="col-desc" className="field-label">Description</label>
              <input id="col-desc" className="input" value={colDesc} onChange={(e) => setColDesc(e.target.value)} placeholder="Series theme or reading order..." />
            </div>
            <button type="submit" className="btn btn-primary"><FolderPlus size={16} /> Create Collection</button>
          </form>
        )}

        {collections.length === 0 ? (
          <p className="panel" style={{ color: "var(--text-muted)" }}>{t("author_no_collections")}</p>
        ) : (
          <div style={{ display: "grid", gap: "1rem" }}>
            {collections.map((col) => (
              <article key={col.id} className="panel" style={{ display: "grid", gap: "0.85rem" }}>
                <div>
                  <h3 style={{ fontFamily: "var(--font-serif)", fontSize: "1.3rem" }}>{col.title}</h3>
                  <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem" }}>{col.description}</p>
                </div>
                {col.stories.length > 0 ? (
                  <div className="story-rail">
                    {col.stories.map((st) => <StoryCard key={st.id} story={st} />)}
                  </div>
                ) : (
                  <p style={{ color: "var(--text-muted)", fontSize: "0.85rem" }}>{t("empty_stories")}</p>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      {/* Popular Stories */}
      <section aria-labelledby="pop-heading">
        <h2 id="pop-heading" className="section-title" style={{ marginBottom: "1rem" }}><BookOpen size={20} color="#a78bfa" /> {t("author_popular_stories")}</h2>
        {popular_stories.length ? (
          <div className="story-grid">
            {popular_stories.map((s) => <StoryCard key={s.id} story={s} />)}
          </div>
        ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_published")}</p>}
      </section>

      {/* Recent Stories + Owner Management */}
      <section aria-labelledby="rec-heading" style={{ display: "grid", gap: "1rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
          <h2 id="rec-heading" className="section-title">{t("author_recent_stories")}</h2>
          {isOwner && collections.length > 0 && (
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>{t("author_collections")}:</span>
              <select className="select" style={{ minBlockSize: "36px", inlineSize: "auto" }} value={selectedCollectionId} onChange={(e) => setSelectedCollectionId(e.target.value)}>
                {collections.map((c) => <option key={c.id} value={String(c.id)}>{c.title}</option>)}
              </select>
            </div>
          )}
        </div>

        <div style={{ display: "grid", gap: "0.8rem" }}>
          {recent_stories.map((s) => (
            <article key={s.id} className="panel" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
              <div style={{ display: "grid", gap: "0.25rem" }}>
                <span className="badge" style={{ justifySelf: "start" }}>{tg(s.genre)} · {LANGUAGE_LABELS[s.language as LanguageCode]?.native || (s.language || "en").toUpperCase()}</span>
                <h3 style={{ fontFamily: "var(--font-serif)", fontSize: "1.2rem" }}><Link to={`/stories/${s.id}`}>{s.title}</Link></h3>
                <p style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                  {s.views_count ?? 0} {t("lbl_reads")} · {s.likes_count ?? 0} {t("lbl_likes")} · {(s.ratings_count || 0) > 0 ? `${Number(s.avg_rating || 0).toFixed(1)}★` : t("badge_new_unrated")}
                </p>
              </div>
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                <Link to={`/stories/${s.id}`} className="btn btn-secondary btn-sm">{t("read_short")}</Link>
                {isOwner && (
                  <>
                    <Link to={`/ai-writer?storyId=${s.id}`} className="btn btn-primary btn-sm">{t("btn_edit")}</Link>
                    {collections.length > 0 && (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => assignToCollection(s.id)}>
                        <Plus size={14} />
                      </button>
                    )}
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => deleteStory(s.id)}>
                      <Trash2 size={14} />
                    </button>
                  </>
                )}
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* Preserved Originals in Other Languages */}
      {other_language_originals.length > 0 && (
        <section aria-labelledby="orig-other-heading" style={{ display: "grid", gap: "0.9rem" }}>
          <div>
            <h2 id="orig-other-heading" className="section-title">{t("author_other_originals")}</h2>
            <p style={{ fontSize: "0.85rem", color: "var(--text-muted)" }}>
              {author.display_name} · {activeLangLabel}
            </p>
          </div>
          <div style={{ display: "grid", gap: "0.75rem" }}>
            {other_language_originals.map((s) => (
              <article key={s.id} className="panel" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
                <div style={{ display: "grid", gap: "0.25rem" }}>
                  <span className="badge badge-amber" style={{ justifySelf: "start" }}>
                    {tg(s.genre)} · {t("badge_original")}: {LANGUAGE_LABELS[s.language as LanguageCode]?.native || s.language.toUpperCase()}
                  </span>
                  <h3 style={{ fontFamily: "var(--font-serif)", fontSize: "1.15rem" }}>
                    <Link to={`/stories/${s.id}`}>{s.title}</Link>
                  </h3>
                  <p style={{ fontSize: "0.84rem", color: "var(--text-secondary)" }}>{s.description}</p>
                </div>
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  <Link to={`/stories/${s.id}`} className="btn btn-secondary btn-sm">{t("read_now")}</Link>
                  {isOwner && (
                    <Link to={`/ai-writer?storyId=${s.id}`} className="btn btn-primary btn-sm">{t("btn_edit")}</Link>
                  )}
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      {/* Author Activity */}
      <section aria-labelledby="act-heading">
        <h2 id="act-heading" className="section-title" style={{ marginBottom: "0.9rem" }}><Activity size={20} color="#34d399" /> {t("author_activity")}</h2>
        <div className="panel" style={{ display: "grid", gap: "0.75rem" }}>
          {activity.length === 0 ? (
            <p style={{ color: "var(--text-muted)" }}>{t("author_no_activity")}</p>
          ) : (
            activity.map((ev, idx) => (
              <div key={idx} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "1rem", paddingBottom: "0.6rem", borderBottom: idx < activity.length - 1 ? "1px solid var(--border-subtle)" : "none" }}>
                <div>
                  <Link to={`/stories/${ev.story_id}`} style={{ fontWeight: 600 }}>{ev.title}</Link>
                  <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>{ev.subtitle}</div>
                </div>
                <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{new Date(ev.timestamp).toLocaleDateString()}</span>
              </div>
            ))
          )}
        </div>
      </section>
    </main>
  );
}
