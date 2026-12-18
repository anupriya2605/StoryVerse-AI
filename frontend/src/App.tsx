import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { AudioDock } from "./components/AudioDock";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Navbar } from "./components/Navbar";
import { AudioProvider } from "./context/AudioContext";
import { AuthProvider } from "./context/AuthContext";
import { LanguageProvider } from "./context/LanguageContext";
import { ToastProvider } from "./context/ToastContext";
import { AdminDashboardPage } from "./pages/AdminDashboardPage";
import { AIWriterPage } from "./pages/AIWriterPage";
import { AuthorProfilePage } from "./pages/AuthorProfilePage";
import { ForgotPasswordPage, LoginPage, ProfileSetupPage, SignupPage } from "./pages/AuthPages";
import { DiscoverPage } from "./pages/DiscoverPage";
import { HomePage } from "./pages/HomePage";
import { LibraryPage } from "./pages/LibraryPage";
import { NotificationsPage } from "./pages/NotificationsPage";
import { StoryReaderPage } from "./pages/StoryReaderPage";

function NotFoundPage() {
  return (
    <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "620px" }}>
      <section className="panel" style={{ display: "grid", gap: "0.85rem", textAlign: "center" }}>
        <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "1.75rem" }}>Page Not Found</h1>
        <p style={{ color: "var(--text-secondary)", fontSize: "0.95rem" }}>
          The StoryVerse page you are looking for does not exist or may have moved.
        </p>
        <div style={{ display: "flex", gap: "0.75rem", justifyContent: "center", flexWrap: "wrap", marginTop: "0.35rem" }}>
          <Link to="/" className="btn btn-primary">Back Home</Link>
          <Link to="/discover" className="btn btn-secondary">Discover Stories</Link>
        </div>
      </section>
    </main>
  );
}

function AppRoutes() {
  const location = useLocation();
  return (
    <ErrorBoundary resetKey={location.pathname}>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/discover" element={<DiscoverPage />} />
        <Route path="/ai-writer" element={<AIWriterPage />} />
        <Route path="/library" element={<LibraryPage />} />
        <Route path="/stories/:id" element={<StoryReaderPage />} />
        <Route path="/authors/:id" element={<AuthorProfilePage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/admin" element={<AdminDashboardPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/profile-setup" element={<ProfileSetupPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </ErrorBoundary>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <LanguageProvider>
        <ToastProvider>
          <AuthProvider>
            <AudioProvider>
              <div className="app-shell">
                <a href="#main-content" className="skip-link visually-hidden">
                  Skip to main content
                </a>
                <Navbar />
                <AppRoutes />
                <AudioDock />
              </div>
            </AudioProvider>
          </AuthProvider>
        </ToastProvider>
      </LanguageProvider>
    </BrowserRouter>
  );
}

export default App;
