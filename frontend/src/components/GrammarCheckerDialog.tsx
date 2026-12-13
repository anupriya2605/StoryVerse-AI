import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Check, Columns2, Eye, RefreshCw, Sparkles, SpellCheck, Wand2, X } from "lucide-react";
import { LANGUAGE_LABELS } from "../i18n/translations";
import { GrammarCheckResult } from "../types";
import { RichChapterContent } from "./RichChapterContent";

interface DiffToken {
  type: "same" | "del" | "ins";
  text: string;
}

function computeWordDiff(original: string, corrected: string): DiffToken[] {
  const a = (original || "").trim().split(/\s+/).filter(Boolean);
  const b = (corrected || "").trim().split(/\s+/).filter(Boolean);

  if (a.length === 0 && b.length === 0) return [];
  if (a.length === 0) return [{ type: "ins", text: b.join(" ") }];
  if (b.length === 0) return [{ type: "del", text: a.join(" ") }];

  // Guard quadratic DP for extremely long paragraphs by falling back to whole-block replace
  if (a.length * b.length > 60000) {
    return original === corrected
      ? [{ type: "same", text: original }]
      : [
          { type: "del", text: original },
          { type: "ins", text: corrected },
        ];
  }

  const m = a.length;
  const n = b.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? 1 + dp[i + 1][j + 1] : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }

  const raw: DiffToken[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      raw.push({ type: "same", text: a[i] });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      raw.push({ type: "del", text: a[i] });
      i++;
    } else {
      raw.push({ type: "ins", text: b[j] });
      j++;
    }
  }
  while (i < m) {
    raw.push({ type: "del", text: a[i++] });
  }
  while (j < n) {
    raw.push({ type: "ins", text: b[j++] });
  }

  // Merge adjacent same-type tokens for crisp visual highlights
  const merged: DiffToken[] = [];
  for (const tok of raw) {
    const prev = merged[merged.length - 1];
    if (prev && prev.type === tok.type) {
      prev.text += " " + tok.text;
    } else {
      merged.push({ ...tok });
    }
  }
  return merged;
}

export interface GrammarCheckerDialogProps {
  open: boolean;
  chapterTitle: string;
  loading: boolean;
  activeMode: "grammar" | "improve";
  error: string;
  result: GrammarCheckResult | null;
  onRunMode: (mode: "grammar" | "improve") => void;
  onApplyChanges: (correctedHtml: string) => void;
  onCancel: () => void;
}

export function GrammarCheckerDialog({
  open,
  chapterTitle,
  loading,
  activeMode,
  error,
  result,
  onRunMode,
  onApplyChanges,
  onCancel,
}: GrammarCheckerDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [viewMode, setViewMode] = useState<"preview" | "compare">("preview");

  useEffect(() => {
    const el = dialogRef.current;
    if (!el) return;
    if (open && !el.open) {
      setViewMode("preview");
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  }, [open]);

  const diffsByBlock = useMemo(() => {
    if (!result?.block_diffs?.length) return [];
    return result.block_diffs.map((blk) => ({
      ...blk,
      tokens: blk.changed ? computeWordDiff(blk.original, blk.corrected) : [{ type: "same" as const, text: blk.original }],
    }));
  }, [result]);

  const langLabel = result?.language
    ? `${LANGUAGE_LABELS[result.language]?.native || result.language}`
    : "";

  return (
    <dialog
      ref={dialogRef}
      className="sv-dialog"
      aria-labelledby="grammar-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
    >
      {open && (
        <div className="sv-dialog-inner" style={{ maxInlineSize: "880px" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", flexWrap: "wrap" }}>
              <SpellCheck size={22} color="#fbbf24" />
              <h2 id="grammar-dialog-title" style={{ fontFamily: "var(--font-serif)", fontSize: "1.4rem" }}>
                AI Grammar Checker &amp; Improver
              </h2>
              {langLabel && <span className="badge">{langLabel}</span>}
              {result?.provider && (
                <span className="badge badge-amber" style={{ fontSize: "0.7rem" }}>
                  {result.provider.toUpperCase()} · {result.model}
                </span>
              )}
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={onCancel} aria-label="Close grammar assistant">
              <X size={15} /> Cancel
            </button>
          </div>

          <div className="sv-grammar-toolbar">
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem", alignItems: "center" }}>
              <button
                type="button"
                className={`btn btn-sm ${activeMode === "grammar" ? "btn-primary" : "btn-secondary"}`}
                disabled={loading}
                onClick={() => onRunMode("grammar")}
              >
                <SpellCheck size={14} /> Check Grammar
              </button>
              <button
                type="button"
                className={`btn btn-sm ${activeMode === "improve" ? "btn-primary" : "btn-secondary"}`}
                disabled={loading}
                onClick={() => onRunMode("improve")}
              >
                <Wand2 size={14} /> Improve Writing
              </button>
            </div>

            {result && !loading && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem" }} role="tablist" aria-label="Result view mode">
                <button
                  type="button"
                  role="tab"
                  aria-selected={viewMode === "preview"}
                  className={`btn btn-sm ${viewMode === "preview" ? "btn-amber" : "btn-secondary"}`}
                  onClick={() => setViewMode("preview")}
                >
                  <Eye size={14} /> Preview Corrected
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={viewMode === "compare"}
                  className={`btn btn-sm ${viewMode === "compare" ? "btn-amber" : "btn-secondary"}`}
                  onClick={() => setViewMode("compare")}
                >
                  <Columns2 size={14} /> Compare Original and Corrected Text
                </button>
              </div>
            )}
          </div>

          {loading && (
            <div
              role="status"
              style={{
                padding: "2rem 1.2rem",
                borderRadius: "14px",
                background: "var(--bg-elevated)",
                border: "1px solid var(--border-subtle)",
                display: "grid",
                justifyItems: "center",
                gap: "0.7rem",
                textAlign: "center",
              }}
            >
              <RefreshCw size={26} color="#fbbf24" className="sv-spin" />
              <div style={{ fontWeight: 700, fontSize: "1rem" }}>
                {activeMode === "improve"
                  ? "Improving writing flow and readability with AI..."
                  : "Checking grammar, spelling, punctuation, tense, and sentence structure..."}
              </div>
              <p style={{ fontSize: "0.84rem", color: "var(--text-muted)", maxInlineSize: "52ch" }}>
                Preserving your story meaning, dialogue, formatting, and illustrations. Your original chapter text stays untouched until you click Apply Changes.
              </p>
            </div>
          )}

          {!loading && error && (
            <div
              role="alert"
              style={{
                padding: "1rem",
                borderRadius: "12px",
                background: "rgba(220, 38, 38, 0.16)",
                border: "1px solid rgba(248, 113, 113, 0.45)",
                display: "grid",
                gap: "0.65rem",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontWeight: 700, color: "#fecaca" }}>
                <AlertTriangle size={17} /> AI Grammar Check Unavailable
              </div>
              <p style={{ fontSize: "0.9rem", color: "#fee2e2" }}>{error}</p>
              <div>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => onRunMode(activeMode)}>
                  <RefreshCw size={13} /> Retry
                </button>
              </div>
            </div>
          )}

          {!loading && !error && result && (
            <>
              <div className="sv-grammar-summary">
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.65rem", flexWrap: "wrap" }}>
                  <span style={{ fontWeight: 700, fontSize: "0.88rem", display: "inline-flex", alignItems: "center", gap: "0.4rem", color: "#fde68a" }}>
                    <Sparkles size={14} /> {result.mode === "improve" ? "Writing Enhancement Summary" : "Grammar Inspection Summary"}
                  </span>
                  <span className={`badge ${result.has_changes ? "badge-emerald" : ""}`}>
                    {result.has_changes
                      ? `${result.changes_count} section${result.changes_count === 1 ? "" : "s"} refined`
                      : "No changes needed"}
                  </span>
                </div>
                <p style={{ fontSize: "0.88rem", color: "var(--text-secondary)", lineHeight: 1.5 }}>{result.summary}</p>
              </div>

              <div style={{ maxBlockSize: "52dvh", overflowY: "auto", paddingInlineEnd: "0.3rem" }}>
                {viewMode === "preview" ? (
                  <article className="reader-surface" data-theme="dark-navy" aria-label="Corrected chapter preview">
                    {chapterTitle && (
                      <h3 style={{ fontFamily: "var(--font-serif)", fontSize: "1.35rem", marginBottom: "0.9rem", maxInlineSize: "66ch", marginInline: "auto" }}>
                        {chapterTitle}
                      </h3>
                    )}
                    <RichChapterContent
                      htmlContent={result.corrected_html}
                      plainContent={result.corrected_text}
                      chapterIdx={0}
                      isAudioSyncedStory={false}
                      activeWord={null}
                      fontSize={18}
                    />
                  </article>
                ) : (
                  <div style={{ display: "grid", gap: "0.85rem" }} aria-label="Side-by-side comparison">
                    {diffsByBlock.map((blk, idx) => (
                      <div
                        key={blk.id}
                        style={{
                          padding: "0.85rem",
                          borderRadius: "12px",
                          background: "var(--bg-elevated)",
                          border: blk.changed ? "1px solid rgba(245, 158, 11, 0.4)" : "1px solid var(--border-subtle)",
                          display: "grid",
                          gap: "0.6rem",
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.75rem", color: "var(--text-muted)" }}>
                          <span>Section {idx + 1}</span>
                          <span className={`badge ${blk.changed ? "badge-amber" : ""}`} style={{ fontSize: "0.68rem" }}>
                            {blk.changed ? "Updated" : "Unchanged"}
                          </span>
                        </div>
                        <div className="sv-compare-grid">
                          <div className="sv-compare-pane">
                            <div className="sv-compare-label">Original</div>
                            <p style={{ fontSize: "0.92rem", lineHeight: 1.65, color: "var(--text-secondary)" }}>{blk.original}</p>
                          </div>
                          <div className="sv-compare-pane">
                            <div className="sv-compare-label">Corrected</div>
                            <p style={{ fontSize: "0.92rem", lineHeight: 1.65 }}>
                              {blk.tokens.map((tok, tIdx) => (
                                <span key={tIdx}>
                                  {tIdx > 0 ? " " : ""}
                                  {tok.type === "del" ? (
                                    <del className="sv-diff-del">{tok.text}</del>
                                  ) : tok.type === "ins" ? (
                                    <ins className="sv-diff-ins">{tok.text}</ins>
                                  ) : (
                                    tok.text
                                  )}
                                </span>
                              ))}
                            </p>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.65rem", paddingTop: "0.35rem", borderTop: "1px solid var(--border-subtle)" }}>
            <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              Original text will not be overwritten unless you click Apply Changes.
            </span>
            <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
              <button type="button" className="btn btn-secondary" onClick={onCancel}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-amber"
                disabled={loading || Boolean(error) || !result?.has_changes}
                onClick={() => result && onApplyChanges(result.corrected_html)}
              >
                <Check size={16} /> Apply Changes
              </button>
            </div>
          </div>
        </div>
      )}
    </dialog>
  );
}
