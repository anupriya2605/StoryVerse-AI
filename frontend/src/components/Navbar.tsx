import { useEffect, useState } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import {
  Bell,
  BookMarked,
  Compass,
  Feather,
  Home,
  Menu,
  ShieldCheck,
  Sparkles,
  User as UserIcon,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { LANGUAGE_LABELS, LanguageCode } from "../i18n/translations";

export function Navbar() {
  const { user, isAdmin } = useAuth();
  const { language, setLanguage, t } = useLanguage();
  const [unreadCount, setUnreadCount] = useState(0);
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    if (!user) {
      setUnreadCount(0);
      return;
    }
    api
      .get<{ unread_count: number }>("/api/notifications")
      .then((res) => setUnreadCount(res.unread_count || 0))
      .catch(() => {});
  }, [user]);

  const navItems = [
    { to: "/", label: t("nav_home"), icon: Home },
    { to: "/discover", label: t("nav_discover"), icon: Compass },
    { to: "/ai-writer", label: t("nav_ai_writer"), icon: Feather },
    { to: "/library", label: t("nav_library"), icon: BookMarked },
    { to: user ? `/authors/${user.id}` : "/login", label: t("nav_profile"), icon: UserIcon },
  ];

  return (
    <header className="site-header">
      <div className="container navbar-inner">
        <Link to="/" className="brand-logo" aria-label="StoryVerse AI Home">
          <span className="brand-mark" aria-hidden="true">
            <Sparkles size={20} />
          </span>
          <span>
            StoryVerse <span className="brand-ai">AI</span>
          </span>
        </Link>

        <nav className="nav-links" aria-label="Primary">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
              >
                <Icon size={16} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
          {isAdmin && (
            <NavLink to="/admin" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
              <ShieldCheck size={16} aria-hidden="true" />
              <span>{t("nav_admin")}</span>
            </NavLink>
          )}
        </nav>

        <div className="nav-actions">
          <label htmlFor="ui-lang-select" className="visually-hidden">
            Interface Language
          </label>
          <select
            id="ui-lang-select"
            className="lang-select"
            value={language}
            onChange={(e) => setLanguage(e.target.value as LanguageCode)}
          >
            {(Object.keys(LANGUAGE_LABELS) as LanguageCode[]).map((code) => (
              <option key={code} value={code}>
                {LANGUAGE_LABELS[code].native}
              </option>
            ))}
          </select>

          {user ? (
            <>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("nav_notifications")}
                onClick={() => navigate("/notifications")}
              >
                <Bell size={18} aria-hidden="true" />
                {unreadCount > 0 && <span className="badge-dot">{unreadCount > 9 ? "9+" : unreadCount}</span>}
              </button>
              <Link
                to="/profile-setup"
                className="btn btn-secondary btn-sm"
                style={{ maxInlineSize: "140px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
              >
                {user.display_name.split(" ")[0]}
              </Link>
            </>
          ) : (
            <>
              <Link to="/login" className="btn btn-secondary btn-sm">
                {t("nav_login")}
              </Link>
              <Link to="/signup" className="btn btn-primary btn-sm">
                {t("nav_signup")}
              </Link>
            </>
          )}

          <button
            type="button"
            className="icon-btn mobile-menu-btn"
            aria-label={mobileOpen ? "Close menu" : "Open menu"}
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((prev) => !prev)}
          >
            {mobileOpen ? <X size={19} /> : <Menu size={19} />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <nav className="mobile-drawer" aria-label="Mobile Navigation">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
                onClick={() => setMobileOpen(false)}
              >
                <Icon size={17} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
          {user && (
            <NavLink to="/notifications" className="nav-link" onClick={() => setMobileOpen(false)}>
              <Bell size={17} aria-hidden="true" />
              <span>{t("nav_notifications")}</span>
            </NavLink>
          )}
          {isAdmin && (
            <NavLink to="/admin" className="nav-link" onClick={() => setMobileOpen(false)}>
              <ShieldCheck size={17} aria-hidden="true" />
              <span>{t("nav_admin")}</span>
            </NavLink>
          )}
        </nav>
      )}
    </header>
  );
}
