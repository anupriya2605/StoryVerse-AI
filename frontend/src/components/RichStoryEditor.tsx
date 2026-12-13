import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import TextAlign from "@tiptap/extension-text-align";
import Highlight from "@tiptap/extension-highlight";
import Placeholder from "@tiptap/extension-placeholder";
import { Color, FontSize, TextStyle } from "@tiptap/extension-text-style";
import {
  AlignCenter,
  AlignJustify,
  AlignLeft,
  AlignRight,
  Bold,
  Eraser,
  Highlighter,
  ImagePlus,
  Italic,
  List,
  ListOrdered,
  Palette,
  Redo2,
  Underline as UnderlineIcon,
  Undo2,
  Upload,
  X,
} from "lucide-react";
import { ChangeEvent, MutableRefObject, useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { useToast } from "../context/ToastContext";
import { StoryImageExtension } from "./StoryImageExtension";

export function plainTextToHtml(plain: string): string {
  const paras = (plain || "")
    .replace(/\r\n/g, "\n")
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);
  if (!paras.length) return "<p></p>";
  return paras
    .map((p) => {
      const esc = p
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/\n/g, "<br>");
      return `<p>${esc}</p>`;
    })
    .join("");
}

export function extractNarrativeTextFromHtml(rawHtml: string): string {
  if (!rawHtml || (!rawHtml.includes("<") && !rawHtml.includes(">"))) {
    return (rawHtml || "").trim();
  }
  const doc = new DOMParser().parseFromString(rawHtml, "text/html");
  doc.querySelectorAll("figure, figcaption, img, script, style").forEach((el) => el.remove());
  const paras: string[] = [];
  doc.body.childNodes.forEach((node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      const t = (node.textContent || "").replace(/\s+/g, " ").trim();
      if (t) paras.push(t);
    } else if (node instanceof HTMLElement) {
      if (node.tagName === "UL" || node.tagName === "OL") {
        node.querySelectorAll("li").forEach((li) => {
          const t = (li.textContent || "").replace(/\s+/g, " ").trim();
          if (t) paras.push(t);
        });
      } else {
        const clone = node.cloneNode(true) as HTMLElement;
        clone.querySelectorAll("br").forEach((br) => br.replaceWith("\n"));
        const t = (clone.textContent || "").trim();
        if (t) {
          t.split(/\n+/)
            .map((line) => line.replace(/\s+/g, " ").trim())
            .filter(Boolean)
            .forEach((line) => paras.push(line));
        }
      }
    }
  });
  return paras.join("\n\n");
}

const ALLOWED_IMAGE_MIME = new Set(["image/jpeg", "image/jpg", "image/png", "image/webp"]);
const ALLOWED_IMAGE_EXT = /\.(jpg|jpeg|png|webp)$/i;
const MAX_IMAGE_BYTES = 8 * 1024 * 1024;

const FONT_SIZES = ["14px", "16px", "18px", "20px", "22px", "26px", "32px"];

interface ImagePositionSlot {
  value: string;
  label: string;
  pos: number;
}

function getImagePositionSlots(ed: ReturnType<typeof useEditor>): ImagePositionSlot[] {
  if (!ed) return [];
  const doc = ed.state.doc;
  const slots: ImagePositionSlot[] = [
    { value: "cursor", label: "At current cursor position", pos: ed.state.selection.to },
    { value: "start", label: "Before Paragraph 1 (Top of chapter)", pos: 0 },
  ];

  // Collect top-level narrative blocks (excluding storyImage) and advance after any attached figures
  const children: { name: string; text: string; start: number; end: number }[] = [];
  doc.forEach((node, offset) => {
    children.push({
      name: node.type.name,
      text: node.textContent.replace(/\s+/g, " ").trim(),
      start: offset,
      end: offset + node.nodeSize,
    });
  });

  let paraNum = 0;
  for (let i = 0; i < children.length; i++) {
    const ch = children[i];
    if (ch.name === "storyImage") continue;
    if (!ch.text) continue;
    paraNum += 1;

    // Place right after this block and any existing images already trailing immediately after it
    let afterPos = ch.end;
    let j = i + 1;
    while (j < children.length && children[j].name === "storyImage") {
      afterPos = children[j].end;
      j += 1;
    }

    const snippet = ch.text.length > 44 ? `${ch.text.slice(0, 44)}…` : ch.text;
    slots.push({
      value: `after-${paraNum}`,
      label: `After Paragraph ${paraNum} — "${snippet}"`,
      pos: afterPos,
    });
  }

  slots.push({
    value: "end",
    label: "At end of chapter",
    pos: doc.content.size,
  });

  return slots;
}

const TEXT_COLORS = ["#f8fafc", "#cbd5e1", "#fbbf24", "#c4b5fd", "#fda4af", "#6ee7b7", "#60a5fa", "#f87171"];
const HIGHLIGHT_COLORS = ["", "#854d0e", "#5b21b6", "#166534", "#9f1239", "#1e40af"];

export interface RichStoryEditorHandle {
  applyHtml: (html: string) => void;
}

export interface RichStoryEditorProps {
  chapterKey: string;
  storyId: number | null;
  chapterNumber: number;
  initialHtml: string;
  initialPlainText: string;
  placeholder?: string;
  editable?: boolean;
  editorApiRef?: MutableRefObject<RichStoryEditorHandle | null>;
  onChange: (payload: { html: string; json: string; plain: string }) => void;
  onRegenerateAIImage?: (prompt: string, caption: string) => Promise<string | null>;
}

export function RichStoryEditor({
  chapterKey,
  storyId,
  chapterNumber,
  initialHtml,
  initialPlainText,
  placeholder,
  editable = true,
  editorApiRef,
  onChange,
  onRegenerateAIImage,
}: RichStoryEditorProps) {
  const { notify } = useToast();

  const [uploadingImage, setUploadingImage] = useState(false);
  const [imageDialogOpen, setImageDialogOpen] = useState(false);
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [previewObjectUrl, setPreviewObjectUrl] = useState("");
  const [imgCaption, setImgCaption] = useState("");
  const [imgAlign, setImgAlign] = useState<"left" | "center" | "right">("center");
  const [imgWidth, setImgWidth] = useState(85);
  const [imgPosition, setImgPosition] = useState("cursor");
  const [showColorMenu, setShowColorMenu] = useState(false);
  const [showHighlightMenu, setShowHighlightMenu] = useState(false);
  const [, setTick] = useState(0);

  const imageDialogRef = useRef<HTMLDialogElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const lastLoadedKeyRef = useRef<string>("");
  const editorRef = useRef<ReturnType<typeof useEditor>>(null);
  const savedSelectionRef = useRef<{ from: number; to: number } | null>(null);
  const uploadFnRef = useRef<(file: File, caption?: string, align?: "left" | "center" | "right", width?: number) => Promise<string>>(
    async () => ""
  );
  const regenFnRef = useRef<((prompt: string, caption: string) => Promise<string | null>) | undefined>(onRegenerateAIImage);

  const resolvedInitialHtml = initialHtml?.trim() ? initialHtml : plainTextToHtml(initialPlainText);

  const validateImageFile = (file: File): boolean => {
    const typeOk = ALLOWED_IMAGE_MIME.has(file.type.toLowerCase()) || ALLOWED_IMAGE_EXT.test(file.name);
    if (!typeOk) {
      notify("Unsupported image format. Please choose JPG, JPEG, PNG, or WebP.", "error");
      return false;
    }
    if (file.size > MAX_IMAGE_BYTES || file.size === 0) {
      notify("Image must be non-empty and under 8 MB.", "error");
      return false;
    }
    return true;
  };

  const uploadImageToServer = useCallback(
    async (file: File, caption = "", align: "left" | "center" | "right" = "center", width = 85): Promise<string> => {
      if (!validateImageFile(file)) return "";
      const fd = new FormData();
      fd.append("file", file);
      if (storyId) fd.append("story_id", String(storyId));
      fd.append("chapter_number", String(chapterNumber || 1));
      if (caption) fd.append("caption", caption);
      fd.append("align", align);
      fd.append("width_percent", String(width));

      setUploadingImage(true);
      try {
        const res = await api.post<{ image_url: string }>("/api/stories/upload-image", fd);
        return res.image_url;
      } catch (err: any) {
        notify(err?.message || "Image upload failed.", "error");
        return "";
      } finally {
        setUploadingImage(false);
      }
    },
    [storyId, chapterNumber, notify]
  );

  useEffect(() => {
    uploadFnRef.current = uploadImageToServer;
    regenFnRef.current = onRegenerateAIImage;
  }, [uploadImageToServer, onRegenerateAIImage]);

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
      }),
      TextAlign.configure({
        types: ["heading", "paragraph"],
      }),
      TextStyle,
      Color,
      FontSize,
      Highlight.configure({ multicolor: true }),
      Placeholder.configure({
        placeholder: placeholder || "Begin writing your scene, or click Generate Story with AI...",
      }),
      StoryImageExtension.configure({
        actions: {
          onUploadReplace: (file) => uploadFnRef.current(file),
          onRegenerateAI: (prompt, caption) =>
            regenFnRef.current ? regenFnRef.current(prompt, caption) : Promise.resolve(null),
        },
      }),
    ],
    content: resolvedInitialHtml,
    editorProps: {
      attributes: {
        class: "sv-tiptap-prose",
        "aria-label": "Rich Story Chapter Editor",
      },
      handleDrop: (view, event, _slice, moved) => {
        if (moved) return false;
        const files = Array.from(event.dataTransfer?.files || []);
        const imageFile = files.find((f) => f.type.startsWith("image/") || ALLOWED_IMAGE_EXT.test(f.name));
        if (!imageFile) return false;
        event.preventDefault();
        const coords = view.posAtCoords({ left: event.clientX, top: event.clientY });
        uploadFnRef.current(imageFile).then((url) => {
          const ed = editorRef.current;
          if (!url || !ed) return;
          if (coords?.pos !== undefined) {
            ed.chain().focus().setTextSelection(coords.pos).setStoryImage({ src: url, source: "upload", width: 85, align: "center" }).run();
          } else {
            ed.chain().focus().setStoryImage({ src: url, source: "upload", width: 85, align: "center" }).run();
          }
          notify("Image inserted at drop position!", "success");
        });
        return true;
      },
      handlePaste: (_view, event) => {
        const items = Array.from(event.clipboardData?.items || []);
        const imgItem = items.find((it) => it.type.startsWith("image/"));
        const file = imgItem?.getAsFile();
        if (!file) return false;
        event.preventDefault();
        uploadFnRef.current(file).then((url) => {
          const ed = editorRef.current;
          if (!url || !ed) return;
          ed.chain().focus().setStoryImage({ src: url, source: "upload", width: 85, align: "center" }).run();
          notify("Pasted image uploaded and inserted!", "success");
        });
        return true;
      },
    },
    onUpdate: ({ editor: ed }) => {
      const html = ed.getHTML();
      const json = JSON.stringify(ed.getJSON());
      const plain = extractNarrativeTextFromHtml(html);
      onChange({ html, json, plain });
    },
    onSelectionUpdate: ({ editor: ed }) => {
      savedSelectionRef.current = { from: ed.state.selection.from, to: ed.state.selection.to };
      setTick((n) => (n + 1) % 10000);
    },
    onTransaction: ({ editor: ed }) => {
      if (ed.isFocused) {
        savedSelectionRef.current = { from: ed.state.selection.from, to: ed.state.selection.to };
      }
      setTick((n) => (n + 1) % 10000);
    },
  });

  useEffect(() => {
    editorRef.current = editor;
    if (editor) {
      editor.setEditable(editable);
    }
    if (editorApiRef) {
      editorApiRef.current = editor
        ? {
            applyHtml: (nextHtml: string) => {
              editor.chain().focus().setContent(nextHtml, { emitUpdate: true }).run();
            },
          }
        : null;
    }
  }, [editor, editable, editorApiRef]);

  // Load new content only when switching chapters or receiving fresh AI generation/regeneration
  useEffect(() => {
    if (!editor) return;
    if (lastLoadedKeyRef.current !== chapterKey) {
      lastLoadedKeyRef.current = chapterKey;
      const nextHtml = initialHtml?.trim() ? initialHtml : plainTextToHtml(initialPlainText);
      editor.commands.setContent(nextHtml, { emitUpdate: false });
    }
  }, [chapterKey, editor, initialHtml, initialPlainText]);

  // Clean up modal local preview URL on unmount/close
  useEffect(() => {
    return () => {
      if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
    };
  }, [previewObjectUrl]);

  const openInsertImageModal = () => {
    if (editor) {
      savedSelectionRef.current = { from: editor.state.selection.from, to: editor.state.selection.to };
    }
    setPendingFile(null);
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      setPreviewObjectUrl("");
    }
    setImgCaption("");
    setImgAlign("center");
    setImgWidth(85);
    setImgPosition("cursor");
    setImageDialogOpen(true);
    setTimeout(() => imageDialogRef.current?.showModal(), 0);
  };

  const closeInsertImageModal = () => {
    imageDialogRef.current?.close();
    setImageDialogOpen(false);
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      setPreviewObjectUrl("");
    }
    setPendingFile(null);
  };

  const handleModalFileSelect = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !validateImageFile(file)) return;
    if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
    setPendingFile(file);
    setPreviewObjectUrl(URL.createObjectURL(file));
  };

  const confirmModalInsert = async () => {
    if (!pendingFile || !editor) return;
    const url = await uploadImageToServer(pendingFile, imgCaption.trim(), imgAlign, imgWidth);
    if (!url) return;

    const attrs = {
      src: url,
      alt: imgCaption.trim() || pendingFile.name,
      caption: imgCaption.trim(),
      align: imgAlign,
      width: imgWidth,
      source: "upload" as const,
    };

    const slots = getImagePositionSlots(editor);
    const chosenSlot = imgPosition !== "cursor" ? slots.find((s) => s.value === imgPosition) : undefined;

    if (chosenSlot) {
      editor.chain().focus().insertStoryImageAt(attrs, chosenSlot.pos).run();
    } else {
      const savedSel = savedSelectionRef.current;
      const chain = editor.chain().focus();
      if (savedSel) {
        chain.setTextSelection(savedSel);
      }
      chain.setStoryImage(attrs).run();
    }

    closeInsertImageModal();
    notify(
      chosenSlot ? `Image inserted (${chosenSlot.label.split(" — ")[0]})!` : "Image inserted into story!",
      "success"
    );
  };

  if (!editor) return null;

  const currentHeadingVal = editor.isActive("heading", { level: 1 })
    ? "title"
    : editor.isActive("heading", { level: 2 })
    ? "h1"
    : editor.isActive("heading", { level: 3 })
    ? "h2"
    : "p";

  const getActiveFontSize = (): string => {
    const { from, to, empty } = editor.state.selection;
    if (empty) {
      return (editor.getAttributes("textStyle")?.fontSize as string) || "";
    }
    const foundSizes = new Set<string>();
    editor.state.doc.nodesBetween(from, to, (node) => {
      if (!node.isText) return true;
      const mark = node.marks.find((m) => m.type.name === "textStyle");
      foundSizes.add((mark?.attrs?.fontSize as string) || "");
      return true;
    });
    if (foundSizes.size === 1) {
      return Array.from(foundSizes)[0] || "";
    }
    return "";
  };
  const currentFontSize = getActiveFontSize();
  const imagePositionSlots = imageDialogOpen ? getImagePositionSlots(editor) : [];

  const applyHeadingBlock = (val: string) => {
    if (val === "title") editor.chain().focus().setHeading({ level: 1 }).run();
    else if (val === "h1") editor.chain().focus().setHeading({ level: 2 }).run();
    else if (val === "h2") editor.chain().focus().setHeading({ level: 3 }).run();
    else editor.chain().focus().setParagraph().run();
  };

  return (
    <div className="sv-editor-shell">
      {/* Rich Formatting Toolbar (sticky, responsive wrap) */}
      <div className="sv-toolbar" role="toolbar" aria-label="Document formatting toolbar">
        {/* Heading / Style Selector */}
        <select
          aria-label="Text style"
          className="sv-tb-select"
          value={currentHeadingVal}
          onChange={(e) => applyHeadingBlock(e.target.value)}
        >
          <option value="p">Normal text</option>
          <option value="title">Title</option>
          <option value="h1">Heading 1</option>
          <option value="h2">Heading 2</option>
        </select>

        {/* Font Size Selector */}
        <select
          aria-label="Font size"
          title="Font size"
          className="sv-tb-select"
          style={{ minInlineSize: "84px" }}
          value={currentFontSize}
          onPointerDown={() => {
            savedSelectionRef.current = {
              from: editor.state.selection.from,
              to: editor.state.selection.to,
            };
          }}
          onChange={(e) => {
            const val = e.target.value;
            const savedSel = savedSelectionRef.current;
            const maxPos = editor.state.doc.content.size;
            const chain = editor.chain().focus();
            if (savedSel) {
              chain.setTextSelection({
                from: Math.max(0, Math.min(savedSel.from, maxPos)),
                to: Math.max(0, Math.min(savedSel.to, maxPos)),
              });
            }
            if (!val) chain.unsetFontSize().run();
            else chain.setFontSize(val).run();
          }}
        >
          <option value="">Default</option>
          {FONT_SIZES.map((sz) => (
            <option key={sz} value={sz}>
              {sz}
            </option>
          ))}
        </select>

        <span className="sv-tb-sep" aria-hidden="true" />

        {/* Marks: Bold, Italic, Underline */}
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive("bold") ? "active" : ""}`}
          title="Bold (Ctrl+B)"
          aria-label="Bold"
          aria-pressed={editor.isActive("bold")}
          onClick={() => editor.chain().focus().toggleBold().run()}
        >
          <Bold size={15} />
        </button>
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive("italic") ? "active" : ""}`}
          title="Italic (Ctrl+I)"
          aria-label="Italic"
          aria-pressed={editor.isActive("italic")}
          onClick={() => editor.chain().focus().toggleItalic().run()}
        >
          <Italic size={15} />
        </button>
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive("underline") ? "active" : ""}`}
          title="Underline (Ctrl+U)"
          aria-label="Underline"
          aria-pressed={editor.isActive("underline")}
          onClick={() => editor.chain().focus().toggleUnderline().run()}
        >
          <UnderlineIcon size={15} />
        </button>

        {/* Text Color */}
        <div className="sv-tb-popover-wrap">
          <button
            type="button"
            className="sv-tb-btn"
            title="Text color"
            aria-label="Text color"
            onClick={() => {
              setShowColorMenu((o) => !o);
              setShowHighlightMenu(false);
            }}
          >
            <Palette size={15} />
          </button>
          {showColorMenu && (
            <div className="sv-tb-popover" role="menu" aria-label="Text color palette">
              <div className="sv-swatch-grid">
                {TEXT_COLORS.map((hex) => (
                  <button
                    key={hex}
                    type="button"
                    aria-label={`Color ${hex}`}
                    className="sv-swatch"
                    style={{ backgroundColor: hex }}
                    onClick={() => {
                      editor.chain().focus().setColor(hex).run();
                      setShowColorMenu(false);
                    }}
                  />
                ))}
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginTop: "0.45rem" }}>
                <input
                  type="color"
                  aria-label="Custom text color"
                  onChange={(e) => {
                    editor.chain().focus().setColor(e.target.value).run();
                  }}
                />
                <button
                  type="button"
                  className="sv-tb-btn"
                  style={{ fontSize: "0.75rem", flex: 1 }}
                  onClick={() => {
                    editor.chain().focus().unsetColor().run();
                    setShowColorMenu(false);
                  }}
                >
                  Reset
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Highlight Color */}
        <div className="sv-tb-popover-wrap">
          <button
            type="button"
            className={`sv-tb-btn ${editor.isActive("highlight") ? "active" : ""}`}
            title="Highlight color"
            aria-label="Highlight color"
            onClick={() => {
              setShowHighlightMenu((o) => !o);
              setShowColorMenu(false);
            }}
          >
            <Highlighter size={15} />
          </button>
          {showHighlightMenu && (
            <div className="sv-tb-popover" role="menu" aria-label="Highlight palette">
              <div className="sv-swatch-grid">
                {HIGHLIGHT_COLORS.map((hex, i) => (
                  <button
                    key={i}
                    type="button"
                    aria-label={hex ? `Highlight ${hex}` : "Clear highlight"}
                    className="sv-swatch"
                    style={{
                      backgroundColor: hex || "transparent",
                      border: hex ? undefined : "1px dashed var(--text-muted)",
                    }}
                    onClick={() => {
                      if (!hex) editor.chain().focus().unsetHighlight().run();
                      else editor.chain().focus().setHighlight({ color: hex }).run();
                      setShowHighlightMenu(false);
                    }}
                  >
                    {!hex && <X size={11} />}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        <span className="sv-tb-sep" aria-hidden="true" />

        {/* Alignment: Left, Center, Right, Justify */}
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive({ textAlign: "left" }) ? "active" : ""}`}
          title="Align left"
          aria-label="Align left"
          onClick={() => editor.chain().focus().setTextAlign("left").run()}
        >
          <AlignLeft size={15} />
        </button>
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive({ textAlign: "center" }) ? "active" : ""}`}
          title="Align center"
          aria-label="Align center"
          onClick={() => editor.chain().focus().setTextAlign("center").run()}
        >
          <AlignCenter size={15} />
        </button>
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive({ textAlign: "right" }) ? "active" : ""}`}
          title="Align right"
          aria-label="Align right"
          onClick={() => editor.chain().focus().setTextAlign("right").run()}
        >
          <AlignRight size={15} />
        </button>
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive({ textAlign: "justify" }) ? "active" : ""}`}
          title="Justify"
          aria-label="Justify"
          onClick={() => editor.chain().focus().setTextAlign("justify").run()}
        >
          <AlignJustify size={15} />
        </button>

        <span className="sv-tb-sep" aria-hidden="true" />

        {/* Lists: Bulleted, Numbered */}
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive("bulletList") ? "active" : ""}`}
          title="Bulleted list"
          aria-label="Bulleted list"
          aria-pressed={editor.isActive("bulletList")}
          onClick={() => editor.chain().focus().toggleBulletList().run()}
        >
          <List size={15} />
        </button>
        <button
          type="button"
          className={`sv-tb-btn ${editor.isActive("orderedList") ? "active" : ""}`}
          title="Numbered list"
          aria-label="Numbered list"
          aria-pressed={editor.isActive("orderedList")}
          onClick={() => editor.chain().focus().toggleOrderedList().run()}
        >
          <ListOrdered size={15} />
        </button>

        <span className="sv-tb-sep" aria-hidden="true" />

        {/* Undo, Redo, Clear Formatting */}
        <button
          type="button"
          className="sv-tb-btn"
          title="Undo (Ctrl+Z)"
          aria-label="Undo"
          disabled={!editor.can().undo()}
          onClick={() => editor.chain().focus().undo().run()}
        >
          <Undo2 size={15} />
        </button>
        <button
          type="button"
          className="sv-tb-btn"
          title="Redo (Ctrl+Y)"
          aria-label="Redo"
          disabled={!editor.can().redo()}
          onClick={() => editor.chain().focus().redo().run()}
        >
          <Redo2 size={15} />
        </button>
        <button
          type="button"
          className="sv-tb-btn"
          title="Clear formatting"
          aria-label="Clear formatting"
          onClick={() => editor.chain().focus().unsetAllMarks().clearNodes().run()}
        >
          <Eraser size={15} />
        </button>

        <span className="sv-tb-sep" aria-hidden="true" />

        {/* Insert Image */}
        <button
          type="button"
          className="sv-tb-btn sv-tb-insert-img"
          title="Insert image at cursor (or drag-and-drop / paste PNG, JPG, WebP)"
          onClick={openInsertImageModal}
          disabled={uploadingImage}
        >
          <ImagePlus size={15} />
          <span>{uploadingImage ? "Uploading..." : "Insert Image"}</span>
        </button>
      </div>

      {/* Document Paper Surface (accepts drag-and-drop anywhere on paper) */}
      <div
        className="sv-editor-canvas"
        onDragOver={(e) => {
          if (e.dataTransfer?.types?.includes("Files")) {
            e.preventDefault();
          }
        }}
        onDrop={(e) => {
          if (e.defaultPrevented) return;
          const files = Array.from(e.dataTransfer?.files || []);
          const imageFile = files.find((f) => f.type.startsWith("image/") || ALLOWED_IMAGE_EXT.test(f.name));
          if (!imageFile) return;
          e.preventDefault();
          uploadFnRef.current(imageFile).then((url) => {
            const ed = editorRef.current;
            if (!url || !ed) return;
            ed.chain().focus().setStoryImage({ src: url, source: "upload", width: 85, align: "center" }).run();
            notify("Image inserted at drop position!", "success");
          });
        }}
      >
        <EditorContent editor={editor} />
      </div>

      {/* Insert Image Modal with Preview, Resize, Alignment, Caption */}
      <dialog ref={imageDialogRef} className="sv-dialog" closedby="any" aria-labelledby="insert-img-title">
        {imageDialogOpen && (
          <div className="sv-dialog-inner" style={{ maxInlineSize: "520px" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 id="insert-img-title" style={{ fontFamily: "var(--font-serif)", fontSize: "1.35rem" }}>
                Insert Story Image
              </h2>
              <button type="button" className="btn btn-secondary btn-sm" onClick={closeInsertImageModal}>
                <X size={15} /> Close
              </button>
            </div>

            <div style={{ display: "grid", gap: "0.9rem" }}>
              <label htmlFor="sv-img-upload-input" className="sv-dropzone" style={{ cursor: "pointer" }}>
                <Upload size={22} color="#fbbf24" />
                <span style={{ fontWeight: 600 }}>Choose JPG, JPEG, PNG, or WebP (max 8 MB)</span>
                <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                  Tip: You can also drag-and-drop or paste images directly into the editor.
                </span>
              </label>
              <input
                ref={fileInputRef}
                id="sv-img-upload-input"
                type="file"
                accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                className="visually-hidden"
                onChange={handleModalFileSelect}
              />

              {previewObjectUrl && (
                <div style={{ display: "grid", gap: "0.75rem", padding: "0.85rem", borderRadius: "12px", background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)" }}>
                  <div style={{ display: "flex", justifyContent: imgAlign === "left" ? "flex-start" : imgAlign === "right" ? "flex-end" : "center" }}>
                    <img
                      src={previewObjectUrl}
                      alt="Upload preview"
                      style={{ inlineSize: `${imgWidth}%`, maxBlockSize: "240px", objectFit: "contain", borderRadius: "10px" }}
                    />
                  </div>
                  {imgCaption.trim() && (
                    <p style={{ fontSize: "0.82rem", color: "var(--text-muted)", textAlign: imgAlign }}>
                      {imgCaption}
                    </p>
                  )}
                </div>
              )}

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.8rem" }}>
                <div className="field-group" style={{ margin: 0 }}>
                  <span className="field-label">Alignment</span>
                  <div style={{ display: "flex", gap: "0.4rem" }}>
                    {(["left", "center", "right"] as const).map((a) => (
                      <button
                        key={a}
                        type="button"
                        className={`btn btn-sm ${imgAlign === a ? "btn-primary" : "btn-secondary"}`}
                        onClick={() => setImgAlign(a)}
                      >
                        {a.charAt(0).toUpperCase() + a.slice(1)}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="field-group" style={{ margin: 0 }}>
                  <label htmlFor="sv-img-width" className="field-label">Width ({imgWidth}%)</label>
                  <input
                    id="sv-img-width"
                    type="range"
                    min={25}
                    max={100}
                    step={5}
                    value={imgWidth}
                    onChange={(e) => setImgWidth(Number(e.target.value))}
                    style={{ accentColor: "#f59e0b", marginTop: "0.45rem" }}
                  />
                </div>
              </div>

              <div className="field-group" style={{ margin: 0 }}>
                <label htmlFor="sv-img-position" className="field-label">Where to Place Image</label>
                <select
                  id="sv-img-position"
                  className="select"
                  style={{ minBlockSize: "40px" }}
                  value={imgPosition}
                  onChange={(e) => setImgPosition(e.target.value)}
                >
                  {imagePositionSlots.map((slot) => (
                    <option key={slot.value} value={slot.value}>
                      {slot.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field-group" style={{ margin: 0 }}>
                <label htmlFor="sv-img-caption" className="field-label">Caption (optional)</label>
                <input
                  id="sv-img-caption"
                  className="input"
                  placeholder="Describe what happens in this illustration..."
                  value={imgCaption}
                  onChange={(e) => setImgCaption(e.target.value)}
                />
              </div>

              <button
                type="button"
                className="btn btn-amber"
                disabled={!pendingFile || uploadingImage}
                onClick={confirmModalInsert}
              >
                <ImagePlus size={16} />{" "}
                {uploadingImage
                  ? "Uploading & Inserting..."
                  : imgPosition === "cursor"
                  ? "Insert Image at Cursor"
                  : "Insert Image at Selected Position"}
              </button>
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}
