import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BookMarked, BookOpen, Edit3, FileText, Headphones, History, Trash2, Users } from "lucide-react";
import { api } from "../api/client";
import { StoryCard } from "../components/StoryCard";
import { useAudio } from "../context/AudioContext";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { useToast } from "../context/ToastContext";
import { LANGUAGE_LABELS, LanguageCode } from "../i18n/translations";
import { AuthorCard, Chapter, Story } from "../types";

interface LibraryData {
  bookmarked: Story[];
  reading_history: Story[];
  continue_reading: Story[];
  drafts: Story[];
  published: Story[];
  followed_authors: AuthorCard[];
  audio_history: {
    story_id: number;
    story_title: string;
    cover_url: string;
    genre: string;
    language: string;
    author_name: string;
    chapter_id: number;
    chapter_title: string;
    chapter_number: number;
    position_seconds: number;
    duration_seconds: number;
    playback_rate: number;
    voice: string;
    last_listened_at: string;
  }[];
}

type LibTab = "continue" | "bookmarks" | "history" | "drafts" | "published" | "authors" | "audio";

const asArray = <T,>(val: unknown): T[] => (Array.isArray(val) ? val : []);

function normalizeLibraryData(raw: any): LibraryData {
  return {
    bookmarked: asArray<Story>(raw?.bookmarked),
    reading_history: asArray<Story>(raw?.reading_history),
    continue_reading: asArray<Story>(raw?.continue_reading),
    drafts: asArray<Story>(raw?.drafts),
    published: asArray<Story>(raw?.published),
    followed_authors: asArray<AuthorCard>(raw?.followed_authors),
    audio_history: asArray<LibraryData["audio_history"][number]>(raw?.audio_history),
  };
}

export function LibraryPage() {
  const { user } = useAuth();
  const { t, tg } = useLanguage();
  const { notify } = useToast();
  const { playStoryChapter } = useAudio();

  const [tab, setTab] = useState<LibTab>("continue");
  const [data, setData] = useState<LibraryData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadLibrary = () => {
    if (!user) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    api
      .get<LibraryData>("/api/stories/my-library")
      .then((res) => setData(normalizeLibraryData(res)))
      .catch((err) => {
        setData(null);
        const msg = err?.message || "Could not load library.";
        setError(msg);
        notify(msg, "error");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadLibrary();
  }, [user?.id]);

  if (!user) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "580px" }}>
        <div className="panel" style={{ textAlign: "center", display: "grid", gap: "0.8rem", justifyItems: "center" }}>
          <BookMarked size={34} color="#f59e0b" />
          <h1 style={{ fontFamily: "var(--font-serif)" }}>{t("library_signin_title")}</h1>
          <p style={{ color: "var(--text-secondary)" }}>
            {t("library_signin_desc")}
          </p>
          <div style={{ display: "flex", gap: "0.75rem" }}>
            <Link to="/login" className="btn btn-primary">{t("nav_login")}</Link>
            <Link to="/signup" className="btn btn-secondary">{t("nav_signup")}</Link>
          </div>
        </div>
      </main>
    );
  }

  const handleDeleteStory = async (storyId: number) => {
    try {
      await api.del(`/api/stories/${storyId}`);
      notify("Story deleted.", "success");
      loadLibrary();
    } catch (err: any) {
      notify(err?.message || "Delete failed.", "error");
    }
  };

  const resumeAudio = async (item: LibraryData["audio_history"][number]) => {
    try {
      const detail = await api.get<{ story: Story; chapters: Chapter[] }>(`/api/stories/${item.story_id}`);
      const chapters = Array.isArray(detail?.chapters) ? detail.chapters : [];
      if (!detail?.story || chapters.length === 0) {
        notify("Audio chapters are unavailable for this story.", "error");
        return;
      }
      const chIdx = Math.max(0, chapters.findIndex((c) => c.id === item.chapter_id));
      await playStoryChapter(detail.story, chapters, chIdx, item.voice || undefined, item.position_seconds);
    } catch (err: any) {
      notify(err?.message || "Could not resume audio.", "error");
    }
  };

  const tabs: { id: LibTab; label: string; count?: number; icon: any }[] = [
    { id: "continue", label: t("lib_tab_continue"), count: data?.continue_reading.length, icon: BookOpen },
    { id: "bookmarks", label: t("lib_tab_bookmarks"), count: data?.bookmarked.length, icon: BookMarked },
    { id: "history", label: t("lib_tab_history"), count: data?.reading_history.length, icon: History },
    { id: "drafts", label: t("lib_tab_drafts"), count: data?.drafts.length, icon: FileText },
    { id: "published", label: t("lib_tab_published"), count: data?.published.length, icon: Edit3 },
    { id: "authors", label: t("lib_tab_authors"), count: data?.followed_authors.length, icon: Users },
    { id: "audio", label: t("lib_tab_audio"), count: data?.audio_history.length, icon: Headphones },
  ];

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2rem", display: "grid", gap: "1.5rem" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
        <div>
          <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(1.75rem, 1.3rem + 1.4vw, 2.4rem)" }}>
            {t("library_title")}
          </h1>
          <p style={{ color: "var(--text-secondary)" }}>{t("library_subtitle")}</p>
        </div>
        <Link to="/ai-writer" className="btn btn-amber btn-sm">{t("library_write_new")}</Link>
      </header>

      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }} role="tablist" aria-label="Library Sections">
        {tabs.map((tb) => {
          const Icon = tb.icon;
          return (
            <button
              key={tb.id}
              type="button"
              role="tab"
              aria-selected={tab === tb.id}
              className={`genre-pill ${tab === tb.id ? "active" : ""}`}
              onClick={() => setTab(tb.id)}
            >
              <Icon size={15} />
              <span>{tb.label}</span>
              {tb.count !== undefined && <span style={{ opacity: 0.8 }}>({tb.count})</span>}
            </button>
          );
        })}
      </div>

      {loading ? (
        <div className="story-grid">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="skeleton" style={{ blockSize: "300px" }} />
          ))}
        </div>
      ) : error || !data ? (
        <div className="panel" role="alert" style={{ borderColor: "var(--accent-coral)" }}>
          <p>{error || "Could not load library."}</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadLibrary} style={{ marginTop: "0.6rem" }}>
            {t("btn_retry")}
          </button>
        </div>
      ) : (
        <section>
          {tab === "continue" && (
            data.continue_reading.length ? (
              <div className="story-grid">
                {data.continue_reading.map((s) => <StoryCard key={s.id} story={s} showProgress />)}
              </div>
            ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_continue")}</p>
          )}

          {tab === "bookmarks" && (
            data.bookmarked.length ? (
              <div className="story-grid">
                {data.bookmarked.map((s) => <StoryCard key={s.id} story={s} />)}
              </div>
            ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_bookmarks")}</p>
          )}

          {tab === "history" && (
            data.reading_history.length ? (
              <div className="story-grid">
                {data.reading_history.map((s) => <StoryCard key={s.id} story={s} showProgress />)}
              </div>
            ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_history")}</p>
          )}

          {tab === "drafts" && (
            data.drafts.length ? (
              <div style={{ display: "grid", gap: "0.85rem" }}>
                {data.drafts.map((d) => (
                  <article key={d.id} className="panel" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
                    <div>
                      <span className="badge badge-amber">{tg(d.genre)} · {LANGUAGE_LABELS[d.language as LanguageCode]?.native || d.language.toUpperCase()} · {t("badge_draft")}</span>
                      <h2 style={{ fontFamily: "var(--font-serif)", fontSize: "1.25rem", marginTop: "0.35rem" }}>{d.title}</h2>
                      <p style={{ color: "var(--text-muted)", fontSize: "0.86rem" }}>{d.description}</p>
                    </div>
                    <div style={{ display: "flex", gap: "0.5rem" }}>
                      <Link to={`/ai-writer?storyId=${d.id}`} className="btn btn-primary btn-sm">{t("btn_resume_publish")}</Link>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => handleDeleteStory(d.id)}>
                        <Trash2 size={14} /> {t("btn_delete")}
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_drafts")}</p>
          )}

          {tab === "published" && (
            data.published.length ? (
              <div style={{ display: "grid", gap: "0.85rem" }}>
                {data.published.map((s) => (
                  <article key={s.id} className="panel" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
                    <div>
                      <span className="badge badge-emerald">
                        {tg(s.genre)} · {LANGUAGE_LABELS[s.language as LanguageCode]?.native || (s.language || "en").toUpperCase()} · {s.source_story_id ? t("badge_translated") : t("badge_original")} · {t("badge_published")}
                      </span>
                      <h2 style={{ fontFamily: "var(--font-serif)", fontSize: "1.25rem", marginTop: "0.35rem" }}>
                        <Link to={`/stories/${s.id}`}>{s.title}</Link>
                      </h2>
                      <p style={{ color: "var(--text-muted)", fontSize: "0.84rem" }}>
                        {s.views_count ?? 0} {t("lbl_reads")} · {s.likes_count ?? 0} {t("lbl_likes")} · {(s.ratings_count || 0) > 0 ? `${Number(s.avg_rating || 0).toFixed(1)}★` : t("badge_new_unrated")}
                      </p>
                    </div>
                    <div style={{ display: "flex", gap: "0.5rem" }}>
                      <Link to={`/stories/${s.id}`} className="btn btn-secondary btn-sm">{t("read_short")}</Link>
                      <Link to={`/ai-writer?storyId=${s.id}`} className="btn btn-primary btn-sm">{t("btn_edit")}</Link>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => handleDeleteStory(s.id)}>
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_published")}</p>
          )}

          {tab === "authors" && (
            data.followed_authors.length ? (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(250px, 1fr))", gap: "1rem" }}>
                {data.followed_authors.map((a) => (
                  <article key={a.id} className="panel" style={{ display: "grid", gap: "0.5rem" }}>
                    <h3 style={{ fontWeight: 700 }}><Link to={`/authors/${a.id}`}>{a.display_name}</Link></h3>
                    <p style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>@{a.username} · {a.published_stories_count} {t("lbl_stories")} · {a.followers_count} {t("lbl_followers")}</p>
                    <p style={{ fontSize: "0.86rem", color: "var(--text-secondary)" }}>{a.bio}</p>
                    <Link to={`/authors/${a.id}`} className="btn btn-secondary btn-sm">{t("btn_visit_author")}</Link>
                  </article>
                ))}
              </div>
            ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_authors")}</p>
          )}

          {tab === "audio" && (
            data.audio_history.length ? (
              <div style={{ display: "grid", gap: "0.8rem" }}>
                {data.audio_history.map((item) => (
                  <article key={item.story_id} className="panel" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
                    <div>
                      <h3 style={{ fontFamily: "var(--font-serif)", fontSize: "1.18rem" }}>{item.story_title}</h3>
                      <p style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                        {t("lbl_chapter_short")} {item.chapter_number}: {item.chapter_title} · {Math.floor(item.position_seconds)}s · {item.voice || ""}
                      </p>
                    </div>
                    <button type="button" className="btn btn-amber btn-sm" onClick={() => resumeAudio(item)}>
                      <Headphones size={15} /> {t("btn_resume_audio")}
                    </button>
                  </article>
                ))}
              </div>
            ) : <p className="panel" style={{ color: "var(--text-muted)" }}>{t("lib_empty_audio")}</p>
          )}
        </section>
      )}
    </main>
  );
}
