import { Component, ErrorInfo, ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
  resetKey?: string;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = {
    hasError: false,
    errorMessage: "",
  };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error?.message || "An unexpected error occurred while rendering this page.",
    };
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false, errorMessage: "" });
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("StoryVerse UI ErrorBoundary caught:", error, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "640px" }}>
          <section className="panel" role="alert" style={{ display: "grid", gap: "0.85rem", textAlign: "center" }}>
            <h1 style={{ fontFamily: "var(--font-serif)", fontSize: "1.6rem" }}>
              Something went wrong
            </h1>
            <p style={{ color: "var(--text-secondary)", fontSize: "0.95rem" }}>
              {this.state.errorMessage}
            </p>
            <div style={{ display: "flex", gap: "0.75rem", justifyContent: "center", flexWrap: "wrap", marginTop: "0.4rem" }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => this.setState({ hasError: false, errorMessage: "" })}
              >
                Try Again
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => window.location.assign("/")}
              >
                Go Home
              </button>
            </div>
          </section>
        </main>
      );
    }

    return this.props.children;
  }
}
