import { Node, mergeAttributes } from "@tiptap/core";
import { Selection } from "@tiptap/pm/state";
import { NodeViewProps, NodeViewWrapper, ReactNodeViewRenderer } from "@tiptap/react";
import { AlignCenter, AlignLeft, AlignRight, RefreshCw, Replace, Trash2 } from "lucide-react";
import { ChangeEvent, useRef, useState } from "react";

declare module "@tiptap/core" {
  interface Commands<ReturnType> {
    storyImage: {
      setStoryImage: (attrs: {
        src: string;
        alt?: string;
        caption?: string;
        align?: "left" | "center" | "right";
        width?: number;
        source?: "upload" | "ai_generated";
        prompt?: string;
      }) => ReturnType;
      insertStoryImageAt: (
        attrs: {
          src: string;
          alt?: string;
          caption?: string;
          align?: "left" | "center" | "right";
          width?: number;
          source?: "upload" | "ai_generated";
          prompt?: string;
        },
        pos: number
      ) => ReturnType;
    };
  }
}

export interface StoryImageActions {
  onUploadReplace?: (file: File) => Promise<string>;
  onRegenerateAI?: (prompt: string, caption: string) => Promise<string | null>;
}

function StoryImageNodeView(props: NodeViewProps) {
  const { node, updateAttributes, deleteNode, selected, extension } = props;
  const { src, alt, caption, align, width, source, prompt } = node.attrs as {
    src: string;
    alt: string;
    caption: string;
    align: "left" | "center" | "right";
    width: number;
    source: "upload" | "ai_generated";
    prompt: string;
  };

  const actions = (extension.options as { actions?: StoryImageActions })?.actions || {};
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState(false);

  const safeWidth = Math.max(25, Math.min(100, Number(width) || 85));
  const safeAlign = align === "left" || align === "right" ? align : "center";

  const handleReplaceFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !actions.onUploadReplace) return;
    setBusy(true);
    try {
      const nextUrl = await actions.onUploadReplace(file);
      if (nextUrl) {
        updateAttributes({ src: nextUrl, source: "upload" });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleRegen = async () => {
    if (!actions.onRegenerateAI) return;
    setBusy(true);
    try {
      const nextUrl = await actions.onRegenerateAI(prompt || caption || alt || "Story scene illustration", caption || "");
      if (nextUrl) {
        updateAttributes({ src: nextUrl, source: "ai_generated" });
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <NodeViewWrapper
      as="figure"
      className={`sv-editor-figure sv-align-${safeAlign} ${selected ? "is-selected" : ""}`}
      data-type="story-image"
      data-align={safeAlign}
      data-width={safeWidth}
    >
      <div className="sv-editor-figure-box" style={{ width: `${safeWidth}%` }}>
        <img
          src={src}
          alt={alt || caption || "Story illustration"}
          className="sv-editor-img"
          draggable={false}
        />

        <div className="sv-image-controls" contentEditable={false}>
          <div className="sv-image-ctrl-row">
            <div className="sv-image-ctrl-group" role="group" aria-label="Image alignment">
              <button
                type="button"
                className={`sv-tb-btn ${safeAlign === "left" ? "active" : ""}`}
                title="Align left"
                aria-label="Align image left"
                onClick={() => updateAttributes({ align: "left" })}
              >
                <AlignLeft size={14} />
              </button>
              <button
                type="button"
                className={`sv-tb-btn ${safeAlign === "center" ? "active" : ""}`}
                title="Align center"
                aria-label="Align image center"
                onClick={() => updateAttributes({ align: "center" })}
              >
                <AlignCenter size={14} />
              </button>
              <button
                type="button"
                className={`sv-tb-btn ${safeAlign === "right" ? "active" : ""}`}
                title="Align right"
                aria-label="Align image right"
                onClick={() => updateAttributes({ align: "right" })}
              >
                <AlignRight size={14} />
              </button>
            </div>

            <div className="sv-image-ctrl-group">
              <label style={{ fontSize: "0.72rem", color: "var(--text-muted)", display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                <span>{safeWidth}%</span>
                <input
                  type="range"
                  aria-label="Image width percentage"
                  min={25}
                  max={100}
                  step={5}
                  value={safeWidth}
                  onChange={(e) => updateAttributes({ width: Number(e.target.value) })}
                  style={{ inlineSize: "86px", accentColor: "#f59e0b" }}
                />
              </label>
            </div>

            <div className="sv-image-ctrl-group">
              <button
                type="button"
                className="sv-tb-btn"
                disabled={busy}
                title="Replace image"
                onClick={() => fileInputRef.current?.click()}
              >
                <Replace size={13} /> <span className="sv-btn-txt">Replace</span>
              </button>
              {(source === "ai_generated" || Boolean(prompt)) && actions.onRegenerateAI && (
                <button
                  type="button"
                  className="sv-tb-btn"
                  disabled={busy}
                  title="Regenerate AI image"
                  onClick={handleRegen}
                >
                  <RefreshCw size={13} className={busy ? "sv-spin" : ""} /> <span className="sv-btn-txt">Regenerate</span>
                </button>
              )}
              <button
                type="button"
                className="sv-tb-btn danger"
                disabled={busy}
                title="Remove image"
                aria-label="Remove image"
                onClick={() => deleteNode()}
              >
                <Trash2 size={13} />
              </button>
            </div>
          </div>

          <input
            type="text"
            className="sv-caption-input"
            aria-label="Image caption"
            placeholder="Add an optional caption for this scene..."
            value={caption || ""}
            onChange={(e) => updateAttributes({ caption: e.target.value, alt: e.target.value || alt })}
          />
          <input
            ref={fileInputRef}
            type="file"
            accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
            className="visually-hidden"
            onChange={handleReplaceFile}
          />
        </div>
      </div>
    </NodeViewWrapper>
  );
}

export const StoryImageExtension = Node.create<{ actions?: StoryImageActions }>({
  name: "storyImage",
  group: "block",
  atom: true,
  draggable: true,

  addOptions() {
    return {
      actions: {},
    };
  },

  addAttributes() {
    return {
      src: { default: "" },
      alt: { default: "" },
      caption: { default: "" },
      align: { default: "center" },
      width: { default: 85 },
      source: { default: "upload" },
      prompt: { default: "" },
    };
  },

  parseHTML() {
    return [
      {
        tag: 'figure[data-type="story-image"]',
        getAttrs: (el) => {
          if (typeof el === "string") return false;
          const img = el.querySelector("img");
          const cap = el.querySelector("figcaption");
          const wAttr = el.getAttribute("data-width") || img?.getAttribute("data-width") || "85";
          return {
            src: img?.getAttribute("src") || "",
            alt: img?.getAttribute("alt") || "",
            caption: cap?.textContent || img?.getAttribute("data-caption") || "",
            align: el.getAttribute("data-align") || "center",
            width: Math.max(25, Math.min(100, Number(wAttr) || 85)),
            source: el.getAttribute("data-source") || img?.getAttribute("data-source") || "upload",
            prompt: el.getAttribute("data-prompt") || "",
          };
        },
      },
      {
        tag: "img[src]",
        getAttrs: (el) => {
          if (typeof el === "string") return false;
          return {
            src: el.getAttribute("src") || "",
            alt: el.getAttribute("alt") || "",
            caption: el.getAttribute("data-caption") || "",
            align: el.getAttribute("data-align") || "center",
            width: Math.max(25, Math.min(100, Number(el.getAttribute("data-width")) || 85)),
            source: el.getAttribute("data-source") || "upload",
          };
        },
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    const src = HTMLAttributes.src || "";
    const alt = HTMLAttributes.alt || HTMLAttributes.caption || "Story illustration";
    const caption = (HTMLAttributes.caption || "").trim();
    const align = HTMLAttributes.align || "center";
    const width = Math.max(25, Math.min(100, Number(HTMLAttributes.width) || 85));
    const source = HTMLAttributes.source || "upload";
    const prompt = HTMLAttributes.prompt || "";

    const figAttrs = mergeAttributes({
      class: `sv-story-figure sv-align-${align}`,
      "data-type": "story-image",
      "data-align": align,
      "data-width": String(width),
      "data-source": source,
      ...(prompt ? { "data-prompt": prompt } : {}),
    });

    const imgAttrs = {
      src,
      alt,
      "data-align": align,
      "data-width": String(width),
      ...(caption ? { "data-caption": caption } : {}),
      "data-source": source,
      style: `width: ${width}%`,
    };

    if (caption) {
      return ["figure", figAttrs, ["img", imgAttrs], ["figcaption", {}, caption]];
    }
    return ["figure", figAttrs, ["img", imgAttrs]];
  },

  addCommands() {
    return {
      setStoryImage:
        (attrs) =>
        ({ state, tr, dispatch }) => {
          const nodeType = state.schema.nodes[this.name];
          const paraType = state.schema.nodes.paragraph;
          if (!nodeType) return false;

          const figNode = nodeType.create(attrs);
          const sel = state.selection as any;

          // Never overwrite an already-selected storyImage when inserting a new image
          let insertPos: number;
          if (sel?.node?.type?.name === this.name) {
            insertPos = sel.to;
          } else {
            insertPos = sel.$to.after(Math.min(1, sel.$to.depth));
            if (sel.$to.depth === 0) {
              insertPos = sel.to;
            }
          }
          insertPos = Math.max(0, Math.min(insertPos, tr.doc.content.size));

          if (dispatch) {
            const isAtEnd = insertPos >= tr.doc.content.size;
            if (isAtEnd && paraType) {
              tr.insert(insertPos, [figNode, paraType.create()]);
              const cursorPos = Math.min(tr.doc.content.size, insertPos + figNode.nodeSize + 1);
              tr.setSelection(Selection.near(tr.doc.resolve(cursorPos)));
            } else {
              tr.insert(insertPos, figNode);
              const cursorPos = Math.min(tr.doc.content.size, insertPos + figNode.nodeSize);
              tr.setSelection(Selection.near(tr.doc.resolve(cursorPos)));
            }
          }
          return true;
        },

      insertStoryImageAt:
        (attrs, targetPos) =>
        ({ state, tr, dispatch }) => {
          const nodeType = state.schema.nodes[this.name];
          const paraType = state.schema.nodes.paragraph;
          if (!nodeType) return false;

          const figNode = nodeType.create(attrs);
          const safePos = Math.max(0, Math.min(targetPos, tr.doc.content.size));

          if (dispatch) {
            const isAtEnd = safePos >= tr.doc.content.size;
            if (isAtEnd && paraType) {
              tr.insert(safePos, [figNode, paraType.create()]);
              const cursorPos = Math.min(tr.doc.content.size, safePos + figNode.nodeSize + 1);
              tr.setSelection(Selection.near(tr.doc.resolve(cursorPos)));
            } else {
              tr.insert(safePos, figNode);
              const cursorPos = Math.min(tr.doc.content.size, safePos + figNode.nodeSize);
              tr.setSelection(Selection.near(tr.doc.resolve(cursorPos)));
            }
          }
          return true;
        },
    };
  },

  addNodeView() {
    return ReactNodeViewRenderer(StoryImageNodeView);
  },
});
