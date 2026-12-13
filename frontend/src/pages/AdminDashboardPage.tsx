import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BarChart3, BookOpen, Flag, MessageSquare, ShieldAlert, ShieldCheck, Sparkles, Tag, Trash2, Users } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { useToast } from "../context/ToastContext";

type AdminTab = "analytics" | "users" | "stories" | "genres" | "reports" | "feedback";

export function AdminDashboardPage() {
  const { user, isAdmin } = useAuth();
  const { t, tg, tgd } = useLanguage();
  const { notify } = useToast();

  const [tab, setTab] = useState<AdminTab>("analytics");
  const [overview, setOverview] = useState<any>(null);
  const [users, setUsers] = useState<any[]>([]);
  const [stories, setStories] = useState<any[]>([]);
  const [aiOnly, setAiOnly] = useState(false);
  const [genres, setGenres] = useState<any[]>([]);
  const [reports, setReports] = useState<any[]>([]);
  const [feedback, setFeedback] = useState<any[]>([]);

  const [newGenreName, setNewGenreName] = useState("");
  const [newGenreDesc, setNewGenreDesc] = useState("");
  const [newGenreColor, setNewGenreColor] = useState("#7C3AED");

  const loadAll = () => {
    if (!isAdmin) return;
    api.get("/api/admin/overview").then((r) => setOverview(r && typeof r === "object" ? r : null)).catch(() => {});
    api.get<{ users: any[] }>("/api/admin/users").then((r) => setUsers(Array.isArray(r?.users) ? r.users : [])).catch(() => setUsers([]));
    api.get<{ stories: any[] }>(`/api/admin/stories${aiOnly ? "?ai_only=true" : ""}`).then((r) => setStories(Array.isArray(r?.stories) ? r.stories : [])).catch(() => setStories([]));
    api.get<{ genres: any[] }>("/api/admin/genres").then((r) => setGenres(Array.isArray(r?.genres) ? r.genres : [])).catch(() => setGenres([]));
    api.get<{ reports: any[] }>("/api/admin/reports").then((r) => setReports(Array.isArray(r?.reports) ? r.reports : [])).catch(() => setReports([]));
    api.get<{ feedback: any[] }>("/api/admin/feedback").then((r) => setFeedback(Array.isArray(r?.feedback) ? r.feedback : [])).catch(() => setFeedback([]));
  };

  useEffect(() => {
    loadAll();
  }, [isAdmin, aiOnly]);

  if (!user || !isAdmin) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "580px" }}>
        <div className="panel" style={{ textAlign: "center", display: "grid", gap: "0.8rem", justifyItems: "center" }}>
          <ShieldAlert size={36} color="#fb7185" />
          <h1 style={{ fontFamily: "var(--font-serif)" }}>Admin Access Required</h1>
          <p style={{ color: "var(--text-secondary)" }}>
            This moderation & analytics workspace is restricted to StoryVerse AI administrators.
          </p>
          <Link to="/login" className="btn btn-primary">Sign In as Admin</Link>
        </div>
      </main>
    );
  }

  const updateUser = async (id: number, patch: Record<string, any>) => {
    await api.patch(`/api/admin/users/${id}`, patch);
    notify("User updated.", "success");
    loadAll();
  };

  const updateStory = async (id: number, patch: Record<string, any>) => {
    await api.patch(`/api/admin/stories/${id}`, patch);
    notify("Story updated.", "success");
    loadAll();
  };

  const deleteStory = async (id: number) => {
    await api.del(`/api/stories/${id}`);
    notify("Story deleted.", "success");
    loadAll();
  };

  const addGenre = async (e: FormEvent) => {
    e.preventDefault();
    if (!newGenreName.trim()) return;
    try {
      await api.post("/api/admin/genres", {
        name: newGenreName,
        description: newGenreDesc,
        accent_color: newGenreColor,
      });
      setNewGenreName("");
      setNewGenreDesc("");
      notify("Genre added!", "success");
      loadAll();
    } catch (err: any) {
      notify(err?.message || "Could not create genre.", "error");
    }
  };

  const resolveReport = async (id: number, status: string, hideTarget: boolean) => {
    await api.patch(`/api/admin/reports/${id}`, { status, hide_target: hideTarget, admin_note: `Marked ${status} by admin` });
    notify("Moderation decision saved.", "success");
    loadAll();
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2rem", display: "grid", gap: "1.5rem" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
        <div>
          <span className="badge badge-amber"><ShieldCheck size={13} /> Platform Governance</span>
          <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "clamp(1.7rem, 1.3rem + 1.2vw, 2.3rem)", marginTop: "0.35rem" }}>
            {t("admin_title")}
          </h1>
        </div>
      </header>

      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }} role="tablist">
        {[
          { id: "analytics", label: t("admin_tab_analytics"), icon: BarChart3 },
          { id: "users", label: `${t("admin_tab_users")} (${users.length})`, icon: Users },
          { id: "stories", label: `${t("admin_tab_stories")} (${stories.length})`, icon: BookOpen },
          { id: "genres", label: `${t("admin_tab_genres")} (${genres.length})`, icon: Tag },
          { id: "reports", label: `${t("admin_tab_reports")} (${reports.filter((r) => r.status === "pending").length})`, icon: Flag },
          { id: "feedback", label: `${t("admin_tab_feedback")} (${feedback.length})`, icon: MessageSquare },
        ].map((tb) => {
          const Icon = tb.icon;
          return (
            <button key={tb.id} type="button" className={`genre-pill ${tab === tb.id ? "active" : ""}`} onClick={() => setTab(tb.id as AdminTab)}>
              <Icon size={15} /> {tb.label}
            </button>
          );
        })}
      </div>

      {tab === "analytics" && overview && (
        <section style={{ display: "grid", gap: "1.3rem" }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))", gap: "0.85rem" }}>
            {Object.entries(overview.totals).map(([k, v]) => (
              <div key={k} className="panel" style={{ padding: "1rem" }}>
                <div style={{ fontSize: "0.78rem", color: "var(--text-muted)", textTransform: "capitalize" }}>
                  {k.replace(/_/g, " ")}
                </div>
                <div style={{ fontSize: "1.6rem", fontWeight: 800, marginTop: "0.2rem" }}>
                  {Number(v).toLocaleString()}
                </div>
              </div>
            ))}
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "1.1rem" }}>
            <div className="panel" style={{ display: "grid", gap: "0.75rem" }}>
              <h2 style={{ fontSize: "1.1rem", fontWeight: 700 }}>Stories by Language</h2>
              {overview.by_language.map((row: any) => (
                <div key={row.language} style={{ display: "grid", gap: "0.25rem" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.86rem" }}>
                    <span>{row.language.toUpperCase()}</span>
                    <span>{row.count} stories · {row.views} reads</span>
                  </div>
                  <div className="progress-track">
                    <div className="progress-fill" style={{ width: `${Math.min(100, (row.count / Math.max(1, overview.totals.published_stories)) * 100)}%` }} />
                  </div>
                </div>
              ))}
            </div>

            <div className="panel" style={{ display: "grid", gap: "0.75rem" }}>
              <h2 style={{ fontSize: "1.1rem", fontWeight: 700 }}>Top Genres</h2>
              {overview.by_genre.map((row: any) => (
                <div key={row.genre} style={{ display: "flex", justifyContent: "space-between", fontSize: "0.86rem", paddingBottom: "0.35rem", borderBottom: "1px solid var(--border-subtle)" }}>
                  <span>{tg(row.genre)}</span>
                  <span>{row.count} {t("lbl_stories")} · {row.views} {t("lbl_reads")}</span>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}

      {tab === "users" && (
        <section className="panel" style={{ overflowX: "auto" }}>
          <table style={{ inlineSize: "100%", borderCollapse: "collapse", fontSize: "0.88rem" }}>
            <thead>
              <tr style={{ textAlign: "left", borderBottom: "1px solid var(--border-subtle)", color: "var(--text-muted)" }}>
                <th style={{ padding: "0.65rem" }}>User</th>
                <th style={{ padding: "0.65rem" }}>Role</th>
                <th style={{ padding: "0.65rem" }}>Stories</th>
                <th style={{ padding: "0.65rem" }}>Verified</th>
                <th style={{ padding: "0.65rem" }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id} style={{ borderBottom: "1px solid var(--border-subtle)" }}>
                  <td style={{ padding: "0.65rem" }}>
                    <div style={{ fontWeight: 700 }}>{u.display_name}</div>
                    <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{u.email} (@{u.username})</div>
                  </td>
                  <td style={{ padding: "0.65rem" }}>
                    <select className="select" style={{ minBlockSize: "34px", inlineSize: "auto" }} value={u.role} onChange={(e) => updateUser(u.id, { role: e.target.value })}>
                      {["member", "reader", "writer", "author", "content_creator", "admin"].map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </select>
                  </td>
                  <td style={{ padding: "0.65rem" }}>{u.published_count} / {u.total_stories}</td>
                  <td style={{ padding: "0.65rem" }}>
                    <button type="button" className={`btn btn-sm ${u.is_verified_author ? "btn-primary" : "btn-secondary"}`} onClick={() => updateUser(u.id, { is_verified_author: !u.is_verified_author })}>
                      {u.is_verified_author ? "Verified" : "Verify"}
                    </button>
                  </td>
                  <td style={{ padding: "0.65rem" }}>
                    <button type="button" className={`btn btn-sm ${u.is_active ? "btn-secondary" : "btn-danger"}`} onClick={() => updateUser(u.id, { is_active: !u.is_active })}>
                      {u.is_active ? "Active" : "Suspended"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {tab === "stories" && (
        <section style={{ display: "grid", gap: "1rem" }}>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <button type="button" className={`genre-pill ${!aiOnly ? "active" : ""}`} onClick={() => setAiOnly(false)}>All Stories</button>
            <button type="button" className={`genre-pill ${aiOnly ? "active" : ""}`} onClick={() => setAiOnly(true)}>
              <Sparkles size={14} /> AI-Generated Only
            </button>
          </div>
          <div className="panel" style={{ overflowX: "auto" }}>
            <table style={{ inlineSize: "100%", borderCollapse: "collapse", fontSize: "0.88rem" }}>
              <thead>
                <tr style={{ textAlign: "left", borderBottom: "1px solid var(--border-subtle)", color: "var(--text-muted)" }}>
                  <th style={{ padding: "0.65rem" }}>Story</th>
                  <th style={{ padding: "0.65rem" }}>Author</th>
                  <th style={{ padding: "0.65rem" }}>Status</th>
                  <th style={{ padding: "0.65rem" }}>Featured</th>
                  <th style={{ padding: "0.65rem" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {stories.map((s) => (
                  <tr key={s.id} style={{ borderBottom: "1px solid var(--border-subtle)" }}>
                    <td style={{ padding: "0.65rem" }}>
                      <Link to={`/stories/${s.id}`} style={{ fontWeight: 700 }}>{s.title}</Link>
                      <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                        {s.genre} · {s.language.toUpperCase()} {s.is_ai_generated ? "· AI" : ""}
                      </div>
                    </td>
                    <td style={{ padding: "0.65rem" }}>{s.author_name}</td>
                    <td style={{ padding: "0.65rem" }}>
                      <select className="select" style={{ minBlockSize: "34px", inlineSize: "auto" }} value={s.status} onChange={(e) => updateStory(s.id, { status: e.target.value })}>
                        <option value="published">published</option>
                        <option value="draft">draft</option>
                        <option value="archived">archived</option>
                      </select>
                    </td>
                    <td style={{ padding: "0.65rem" }}>
                      <button type="button" className={`btn btn-sm ${s.is_featured ? "btn-amber" : "btn-secondary"}`} onClick={() => updateStory(s.id, { is_featured: !s.is_featured })}>
                        {s.is_featured ? "Featured" : "Feature"}
                      </button>
                    </td>
                    <td style={{ padding: "0.65rem" }}>
                      <button type="button" className="btn btn-danger btn-sm" aria-label="Delete story" onClick={() => deleteStory(s.id)}>
                        <Trash2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === "genres" && (
        <section style={{ display: "grid", gap: "1rem" }}>
          <form onSubmit={addGenre} className="panel" style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", alignItems: "end" }}>
            <div style={{ flex: "1 1 180px" }}>
              <label htmlFor="ng-name" className="field-label">Genre Name</label>
              <input id="ng-name" className="input" required value={newGenreName} onChange={(e) => setNewGenreName(e.target.value)} placeholder="e.g. Cyberpunk" />
            </div>
            <div style={{ flex: "2 1 260px" }}>
              <label htmlFor="ng-desc" className="field-label">Description</label>
              <input id="ng-desc" className="input" value={newGenreDesc} onChange={(e) => setNewGenreDesc(e.target.value)} placeholder="Short genre tagline..." />
            </div>
            <div>
              <label htmlFor="ng-col" className="field-label">Accent</label>
              <input id="ng-col" type="color" value={newGenreColor} onChange={(e) => setNewGenreColor(e.target.value)} style={{ inlineSize: "48px", blockSize: "46px", border: 0, background: "transparent" }} />
            </div>
            <button type="submit" className="btn btn-primary">Add Genre</button>
          </form>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: "0.8rem" }}>
            {genres.map((g) => (
              <div key={g.id} className="panel" style={{ display: "grid", gap: "0.45rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong>{tg(g.name)}</strong>
                  <button type="button" className={`btn btn-sm ${g.is_active ? "btn-secondary" : "btn-danger"}`} onClick={async () => { await api.patch(`/api/admin/genres/${g.id}`, { is_active: !g.is_active }); loadAll(); }}>
                    {g.is_active ? "Active" : "Disabled"}
                  </button>
                </div>
                <p style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>{tgd(g.name, g.description)}</p>
                <span style={{ fontSize: "0.78rem", color: "#c4b5fd" }}>{g.story_count} {t("lbl_stories")}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {tab === "reports" && (
        <section style={{ display: "grid", gap: "0.85rem" }}>
          {reports.length === 0 ? (
            <p className="panel" style={{ color: "var(--text-muted)" }}>No content reports submitted yet.</p>
          ) : (
            reports.map((r) => (
              <article key={r.id} className="panel" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
                <div>
                  <span className={`badge ${r.status === "pending" ? "badge-coral" : "badge-emerald"}`}>
                    {r.status} · {r.target_type} #{r.target_id}
                  </span>
                  <h2 style={{ fontSize: "1.05rem", marginTop: "0.35rem" }}>{r.reason}</h2>
                  <p style={{ fontSize: "0.86rem", color: "var(--text-secondary)" }}>{r.details}</p>
                  <span style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>Reported by {r.reporter_name}</span>
                </div>
                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => resolveReport(r.id, "resolved", true)}>
                    Hide Content & Resolve
                  </button>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => resolveReport(r.id, "dismissed", false)}>
                    Dismiss
                  </button>
                </div>
              </article>
            ))
          )}
        </section>
      )}

      {tab === "feedback" && (
        <section style={{ display: "grid", gap: "0.85rem" }}>
          {feedback.length === 0 ? (
            <p className="panel" style={{ color: "var(--text-muted)" }}>No feedback messages yet.</p>
          ) : (
            feedback.map((f) => (
              <article key={f.id} className="panel" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
                <div>
                  <span className={`badge ${f.status === "open" ? "badge-amber" : "badge-emerald"}`}>{f.status} · {f.category}</span>
                  <p style={{ marginTop: "0.35rem" }}>{f.message}</p>
                  <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                    From {f.user_name} {f.story_title ? `on "${f.story_title}"` : ""}
                  </span>
                </div>
                {f.status === "open" && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={async () => { await api.patch(`/api/admin/feedback/${f.id}`, { status: "reviewed" }); loadAll(); }}>
                    Mark Reviewed
                  </button>
                )}
              </article>
            ))
          )}
        </section>
      )}
    </main>
  );
}
