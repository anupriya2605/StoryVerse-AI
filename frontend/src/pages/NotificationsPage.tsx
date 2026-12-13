import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bell, CheckCheck } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { NotificationItem } from "../types";

export function NotificationsPage() {
  const { user } = useAuth();
  const { t } = useLanguage();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = () => {
    if (!user) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    api
      .get<{ notifications: NotificationItem[] }>("/api/notifications")
      .then((res) => setItems(Array.isArray(res?.notifications) ? res.notifications : []))
      .catch((err) => {
        setItems([]);
        setError(err?.message || "Could not load notifications.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, [user?.id]);

  if (!user) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "520px" }}>
        <div className="panel" style={{ textAlign: "center" }}>
          <h1>{t("notif_title")}</h1>
          <p style={{ color: "var(--text-muted)", marginBlock: "0.75rem" }}>{t("notif_subtitle")}</p>
          <Link to="/login" className="btn btn-primary">{t("nav_login")}</Link>
        </div>
      </main>
    );
  }

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2rem", maxInlineSize: "820px", display: "grid", gap: "1.25rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
        <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "1.95rem", display: "flex", alignItems: "center", gap: "0.55rem" }}>
          <Bell size={22} color="#f59e0b" /> {t("notif_title")}
        </h1>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={async () => {
            try {
              await api.post("/api/notifications/read-all");
              setItems((prev) => prev.map((x) => ({ ...x, is_read: true })));
            } catch (err: any) {
              setError(err?.message || "Could not update notifications.");
            }
          }}
        >
          <CheckCheck size={15} /> {t("notif_mark_read")}
        </button>
      </div>

      {error && (
        <div className="panel" role="alert" style={{ borderColor: "var(--accent-coral)" }}>
          <p>{error}</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load} style={{ marginTop: "0.5rem" }}>
            {t("btn_retry")}
          </button>
        </div>
      )}

      {loading ? (
        <div className="skeleton" style={{ blockSize: "240px" }} />
      ) : items.length === 0 ? (
        <div className="panel" style={{ color: "var(--text-muted)" }}>{t("notif_empty")}</div>
      ) : (
        <div style={{ display: "grid", gap: "0.7rem" }}>
          {items.map((n) => (
            <article
              key={n.id}
              className="panel"
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "1rem",
                borderColor: n.is_read ? undefined : "var(--accent-amber)",
                background: n.is_read ? undefined : "rgba(245, 158, 11, 0.08)",
              }}
            >
              <div>
                <div style={{ fontWeight: 700 }}>{n.title}</div>
                <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem" }}>{n.message}</p>
                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>{new Date(n.created_at).toLocaleString()}</span>
              </div>
              <div style={{ display: "flex", gap: "0.5rem" }}>
                {n.link && (
                  <Link
                    to={n.link}
                    className="btn btn-secondary btn-sm"
                    onClick={() => api.post(`/api/notifications/${n.id}/read`).catch(() => {})}
                  >
                    {t("notif_open")}
                  </Link>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </main>
  );
}
