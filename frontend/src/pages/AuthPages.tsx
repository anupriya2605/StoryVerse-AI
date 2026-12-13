import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Check, Eye, EyeOff, KeyRound, LogIn, Sparkles, Upload, UserPlus } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { useToast } from "../context/ToastContext";
import { LANGUAGE_LABELS, LanguageCode } from "../i18n/translations";
import { Genre, User } from "../types";

export function LoginPage() {
  const { login } = useAuth();
  const { t } = useLanguage();
  const { notify } = useToast();
  const navigate = useNavigate();

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const user = await login(identifier, password);
      notify(`Welcome back, ${user.display_name}!`, "success");
      navigate(user.profile_completed ? "/" : "/profile-setup");
    } catch (err: any) {
      setError(err?.message || "Invalid credentials.");
    } finally {
      setLoading(false);
    }
  };

  const quickDemo = async (email: string, pwd: string) => {
    setIdentifier(email);
    setPassword(pwd);
    setLoading(true);
    setError("");
    try {
      const user = await login(email, pwd);
      notify(`Signed in as ${user.display_name} (${user.role})`, "success");
      navigate("/");
    } catch (err: any) {
      setError(err?.message || "Demo sign-in failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2.5rem", maxInlineSize: "520px" }}>
      <section className="panel" aria-labelledby="login-heading">
        <div style={{ display: "grid", gap: "0.45rem", marginBottom: "1.4rem" }}>
          <span className="badge badge-amber" style={{ justifySelf: "start" }}>
            <Sparkles size={13} /> StoryVerse AI
          </span>
          <h1 id="login-heading" style={{ fontFamily: "var(--font-serif)", fontSize: "1.9rem" }}>
            {t("auth_welcome_back")}
          </h1>
          <p style={{ color: "var(--text-secondary)", fontSize: "0.92rem" }}>
            {t("auth_login_sub")}
          </p>
        </div>

        {error && (
          <div role="alert" style={{ padding: "0.8rem", borderRadius: "10px", background: "rgba(220,38,38,0.16)", border: "1px solid rgba(248,113,113,0.45)", marginBottom: "1rem", fontSize: "0.9rem" }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="field-group">
            <label htmlFor="login-ident" className="field-label">Email or Username</label>
            <input
              id="login-ident"
              type="text"
              className="input"
              required
              autoComplete="username"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="meera@storyverse.ai"
            />
          </div>

          <div className="field-group">
            <label htmlFor="login-pwd" className="field-label">Password</label>
            <div style={{ position: "relative" }}>
              <input
                id="login-pwd"
                type={showPwd ? "text" : "password"}
                className="input"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                style={{ paddingInlineEnd: "3rem" }}
              />
              <button
                type="button"
                aria-label={showPwd ? "Hide password" : "Show password"}
                aria-pressed={showPwd}
                onClick={() => setShowPwd((v) => !v)}
                style={{
                  position: "absolute",
                  insetInlineEnd: "0.4rem",
                  insetBlockStart: "50%",
                  transform: "translateY(-50%)",
                  background: "transparent",
                  border: 0,
                  cursor: "pointer",
                  padding: "0.45rem",
                  color: "var(--text-muted)",
                }}
              >
                {showPwd ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1.1rem" }}>
            <Link to="/forgot-password" style={{ fontSize: "0.86rem", color: "#c4b5fd" }}>
              {t("auth_forgot")}
            </Link>
            <Link to="/signup" style={{ fontSize: "0.86rem", color: "#fbbf24" }}>
              {t("auth_create_account")}
            </Link>
          </div>

          <button type="submit" className="btn btn-primary" style={{ inlineSize: "100%" }} disabled={loading}>
            <LogIn size={17} /> {loading ? "..." : t("nav_login")}
          </button>
        </form>

        <div style={{ marginTop: "1.5rem", paddingTop: "1.1rem", borderTop: "1px solid var(--border-subtle)" }}>
          <p style={{ fontSize: "0.8rem", color: "var(--text-muted)", marginBottom: "0.6rem" }}>
            Quick Test Accounts (seeded in SQLite):
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => quickDemo("reader@storyverse.ai", "Story@123")}>
              Member Demo (Asha)
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => quickDemo("meera@storyverse.ai", "Story@123")}>
              Author Demo (Meera)
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => quickDemo("kavya@storyverse.ai", "Story@123")}>
              Writer Demo (Kavya)
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => quickDemo("admin@storyverse.ai", "Admin@123")}>
              Admin Demo
            </button>
          </div>
        </div>
      </section>
    </main>
  );
}

export function SignupPage() {
  const { signup } = useAuth();
  const { t } = useLanguage();
  const { notify } = useToast();
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [preferredLanguage, setPreferredLanguage] = useState<LanguageCode>("en");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await signup({
        email,
        username,
        display_name: displayName,
        password,
        preferred_language: preferredLanguage,
      });
      notify("Account created! Let's personalize your profile.", "success");
      navigate("/profile-setup");
    } catch (err: any) {
      setError(err?.message || "Could not create account.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2.2rem", maxInlineSize: "640px" }}>
      <section className="panel" aria-labelledby="signup-heading">
        <h1 id="signup-heading" style={{ fontFamily: "var(--font-serif)", fontSize: "1.95rem", marginBottom: "0.35rem" }}>
          {t("auth_join_heading")}
        </h1>
        <p style={{ color: "var(--text-secondary)", marginBottom: "1.3rem", fontSize: "0.92rem" }}>
          {t("auth_join_sub")}
        </p>

        {error && (
          <div role="alert" style={{ padding: "0.8rem", borderRadius: "10px", background: "rgba(220,38,38,0.16)", border: "1px solid rgba(248,113,113,0.45)", marginBottom: "1rem" }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.9rem" }}>
            <div className="field-group">
              <label htmlFor="su-name" className="field-label">{t("auth_full_name")}</label>
              <input id="su-name" className="input" required value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="Aarav Krishnan" />
            </div>
            <div className="field-group">
              <label htmlFor="su-user" className="field-label">{t("auth_username")}</label>
              <input id="su-user" className="input" required pattern="^[a-zA-Z0-9_.-]+$" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="aarav_writes" />
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.9rem" }}>
            <div className="field-group">
              <label htmlFor="su-email" className="field-label">{t("auth_email")}</label>
              <input id="su-email" type="email" className="input" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
            </div>
            <div className="field-group">
              <label htmlFor="su-lang" className="field-label">{t("auth_primary_lang")}</label>
              <select id="su-lang" className="select" value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value as LanguageCode)}>
                {(Object.keys(LANGUAGE_LABELS) as LanguageCode[]).map((code) => (
                  <option key={code} value={code}>
                    {LANGUAGE_LABELS[code].native} ({LANGUAGE_LABELS[code].name})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="field-group">
            <label htmlFor="su-pwd" className="field-label">{t("auth_password")} (6+)</label>
            <input id="su-pwd" type="password" className="input" required minLength={6} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>

          <button type="submit" className="btn btn-primary" style={{ inlineSize: "100%" }} disabled={loading}>
            <UserPlus size={17} /> {loading ? "..." : t("auth_create_account")}
          </button>
        </form>

        <p style={{ marginTop: "1rem", fontSize: "0.88rem", color: "var(--text-secondary)", textAlign: "center" }}>
          Already registered? <Link to="/login" style={{ color: "#fbbf24", fontWeight: 600 }}>Log in</Link>
        </p>
      </section>
    </main>
  );
}

export function ForgotPasswordPage() {
  const { notify } = useToast();
  const navigate = useNavigate();

  const [step, setStep] = useState<"request" | "reset">("request");
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [devCode, setDevCode] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const requestReset = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api.post<{ message: string; dev_reset_token: string | null }>("/api/auth/forgot-password", { email });
      setDevCode(res.dev_reset_token);
      if (res.dev_reset_token) setToken(res.dev_reset_token);
      setStep("reset");
      notify(res.message, "success");
    } catch (err: any) {
      setError(err?.message || "Failed to initiate reset.");
    } finally {
      setLoading(false);
    }
  };

  const submitReset = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api.post<{ message: string }>("/api/auth/reset-password", { token, new_password: newPassword });
      notify(res.message, "success");
      navigate("/login");
    } catch (err: any) {
      setError(err?.message || "Reset failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2.5rem", maxInlineSize: "500px" }}>
      <section className="panel" aria-labelledby="fp-heading">
        <h1 id="fp-heading" style={{ fontFamily: "var(--font-serif)", fontSize: "1.8rem", marginBottom: "0.4rem" }}>
          Reset Password
        </h1>
        <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem", marginBottom: "1.2rem" }}>
          {step === "request"
            ? "Enter your account email to generate a secure verification code."
            : "Enter the verification code and choose a new password."}
        </p>

        {error && (
          <div role="alert" style={{ padding: "0.8rem", borderRadius: "10px", background: "rgba(220,38,38,0.16)", border: "1px solid rgba(248,113,113,0.45)", marginBottom: "1rem" }}>
            {error}
          </div>
        )}

        {devCode && step === "reset" && (
          <div style={{ padding: "0.8rem", borderRadius: "10px", background: "rgba(245,158,11,0.14)", border: "1px solid rgba(245,158,11,0.4)", marginBottom: "1rem", fontSize: "0.88rem" }}>
            Local Reset Verification Code: <strong>{devCode}</strong>
          </div>
        )}

        {step === "request" ? (
          <form onSubmit={requestReset}>
            <div className="field-group">
              <label htmlFor="fp-email" className="field-label">Account Email</label>
              <input id="fp-email" type="email" className="input" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary" style={{ inlineSize: "100%" }} disabled={loading}>
              <KeyRound size={16} /> {loading ? "Sending..." : "Send Verification Code"}
            </button>
          </form>
        ) : (
          <form onSubmit={submitReset}>
            <div className="field-group">
              <label htmlFor="fp-token" className="field-label">Verification Code</label>
              <input id="fp-token" className="input" required value={token} onChange={(e) => setToken(e.target.value)} />
            </div>
            <div className="field-group">
              <label htmlFor="fp-newpwd" className="field-label">New Password</label>
              <input id="fp-newpwd" type="password" className="input" required minLength={6} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary" style={{ inlineSize: "100%" }} disabled={loading}>
              Update Password
            </button>
          </form>
        )}
      </section>
    </main>
  );
}

export function ProfileSetupPage() {
  const { user, setUserDirect, logout } = useAuth();
  const { t, tg } = useLanguage();
  const { notify } = useToast();
  const navigate = useNavigate();

  const [genres, setGenres] = useState<Genre[]>([]);
  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [bio, setBio] = useState(user?.bio || "");
  const [preferredLanguage, setPreferredLanguage] = useState<LanguageCode>(user?.preferred_language || "en");
  const [preferredGenres, setPreferredGenres] = useState<string[]>(user?.preferred_genres || []);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api
      .get<{ genres: Genre[] }>("/api/genres")
      .then((r) => setGenres(Array.isArray(r?.genres) ? r.genres : []))
      .catch(() => setGenres([]));
  }, []);

  useEffect(() => {
    if (user) {
      setDisplayName(user.display_name);
      setBio(user.bio);
      setPreferredLanguage(user.preferred_language);
      setPreferredGenres(user.preferred_genres || []);
    }
  }, [user]);

  if (!user) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "540px" }}>
        <div className="panel" style={{ textAlign: "center" }}>
          <h1>Please log in</h1>
          <p style={{ color: "var(--text-muted)", marginBlock: "0.75rem" }}>Sign in to manage your StoryVerse profile.</p>
          <Link to="/login" className="btn btn-primary">Go to Login</Link>
        </div>
      </main>
    );
  }

  const toggleGenre = (name: string) => {
    setPreferredGenres((prev) => (prev.includes(name) ? prev.filter((g) => g !== name) : [...prev, name]));
  };

  const handleAvatarUpload = async (file?: File) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api.post<{ avatar_url: string; user: User }>("/api/auth/avatar", fd);
      setUserDirect(res.user);
      notify("Profile picture updated!", "success");
    } catch (err: any) {
      notify(err?.message || "Avatar upload failed.", "error");
    }
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload: Record<string, any> = {
        display_name: displayName,
        bio,
        preferred_language: preferredLanguage,
        preferred_genres: preferredGenres,
      };
      const res = await api.put<{ user: User; access_token: string }>("/api/auth/profile", payload);
      setUserDirect(res.user, res.access_token);
      notify("Profile preferences saved!", "success");
      navigate("/");
    } catch (err: any) {
      notify(err?.message || "Failed to save profile.", "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "2.2rem", maxInlineSize: "760px" }}>
      <section className="panel" aria-labelledby="ps-heading">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem", marginBottom: "1.4rem" }}>
          <div>
            <h1 id="ps-heading" style={{ fontFamily: "var(--font-serif)", fontSize: "1.95rem" }}>
              {t("auth_profile_heading")}
            </h1>
            <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem" }}>
              {t("auth_join_sub")}
            </p>
          </div>
          <button
            type="button"
            className="btn btn-danger btn-sm"
            onClick={() => {
              logout();
              navigate("/login");
            }}
          >
            {t("auth_logout")}
          </button>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "1rem", marginBottom: "1.5rem", flexWrap: "wrap" }}>
          {user.avatar_url ? (
            <img src={user.avatar_url} alt={user.display_name} style={{ inlineSize: "76px", blockSize: "76px", borderRadius: "50%", objectFit: "cover", border: "2px solid var(--accent-purple)" }} />
          ) : (
            <div style={{ inlineSize: "76px", blockSize: "76px", borderRadius: "50%", background: "linear-gradient(135deg, var(--accent-purple), var(--accent-amber))", color: "#090d1a", display: "grid", placeItems: "center", fontWeight: 800, fontSize: "1.4rem" }}>
              {user.display_name.slice(0, 2).toUpperCase()}
            </div>
          )}
          <div>
            <label htmlFor="avatar-upload" className="btn btn-secondary btn-sm" style={{ cursor: "pointer" }}>
              <Upload size={15} /> Upload Profile Picture
            </label>
            <input
              id="avatar-upload"
              type="file"
              accept="image/*"
              className="visually-hidden"
              onChange={(e) => handleAvatarUpload(e.target.files?.[0])}
            />
            <p style={{ fontSize: "0.78rem", color: "var(--text-muted)", marginTop: "0.35rem" }}>
              @{user.username} {user.role === "admin" ? "· Administrator" : "· StoryVerse Member"}
            </p>
          </div>
        </div>

        <form onSubmit={handleSave}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.9rem" }}>
            <div className="field-group">
              <label htmlFor="ps-name" className="field-label">Display Name</label>
              <input id="ps-name" className="input" required value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
            </div>
            <div className="field-group">
              <label htmlFor="ps-lang" className="field-label">Preferred Story Language</label>
              <select id="ps-lang" className="select" value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value as LanguageCode)}>
                {(Object.keys(LANGUAGE_LABELS) as LanguageCode[]).map((code) => (
                  <option key={code} value={code}>
                    {LANGUAGE_LABELS[code].name} ({LANGUAGE_LABELS[code].native})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="field-group">
            <label htmlFor="ps-bio" className="field-label">Author / Reader Bio</label>
            <textarea id="ps-bio" className="textarea" value={bio} onChange={(e) => setBio(e.target.value)} placeholder="Tell readers about your favorite genres or writing journey..." />
          </div>

          <div className="field-group">
            <span className="field-label">Favorite Genres (for Personalized Recommendations)</span>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
              {genres.map((g) => {
                const selected = preferredGenres.includes(g.name);
                return (
                  <button
                    key={g.id}
                    type="button"
                    className={`genre-pill ${selected ? "active" : ""}`}
                    onClick={() => toggleGenre(g.name)}
                  >
                    {selected && <Check size={14} />}
                    <span>{tg(g.name)}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div style={{ display: "flex", gap: "0.75rem", marginTop: "1rem" }}>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "..." : t("auth_save_profile")}
            </button>
            <Link to={`/authors/${user.id}`} className="btn btn-secondary">
              {t("btn_view_profile")}
            </Link>
          </div>
        </form>
      </section>
    </main>
  );
}
