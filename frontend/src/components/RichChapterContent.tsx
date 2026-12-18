import { CSSProperties, Fragment, ReactNode, useEffect, useMemo, useState } from "react";
import { buildApiUrl } from "../api/client";

export interface ActiveWordRef {
  sec: string;
  ch: number;
  p: number;
  w: number;
}

interface RichChapterContentProps {
  htmlContent?: string | null;
  plainContent: string;
  translatedText?: string;
  chapterIdx: number;
  isAudioSyncedStory: boolean;
  activeWord: ActiveWordRef | null;
  fontSize: number;
}

interface HighlightCursor {
  pCursor: number;
  keySeq: number;
}

interface BlockWordState {
  baseP: number;
  lineOffset: number;
  lineHasWord: boolean;
  wIdx: number;
  inWord: boolean;
}

const CSS_PROP_MAP: Record<string, keyof CSSProperties> = {
  color: "color",
  "background-color": "backgroundColor",
  "font-family": "fontFamily",
  "font-size": "fontSize",
  "text-align": "textAlign",
  "font-weight": "fontWeight",
  "font-style": "fontStyle",
  "text-decoration": "textDecoration",
  "line-height": "lineHeight",
};

function isSafeSrc(src: string): boolean {
  const s = (src || "").trim();
  if (!s) return false;
  const low = s.toLowerCase();
  if (low.startsWith("blob:") || low.startsWith("data:") || low.startsWith("file:") || low.startsWith("javascript:")) {
    return false;
  }
  return s.startsWith("/storage/") || s.startsWith("https://") || s.startsWith("http://");
}

function isLightBgHex(hex: string): boolean {
  const m = (hex || "").trim().match(/^#([0-9a-fA-F]{6})$/);
  if (!m) return false;
  const n = parseInt(m[1], 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.62;
}

function parseSafeStyle(el: Element): CSSProperties | undefined {
  const raw = el.getAttribute("style");
  const isMark = el.tagName.toLowerCase() === "mark";
  const dataColor = isMark ? el.getAttribute("data-color") : null;
  const result: CSSProperties = {};
  let hasAny = false;

  if (raw) {
    for (const decl of raw.split(";")) {
      const idx = decl.indexOf(":");
      if (idx <= 0) continue;
      const prop = decl.slice(0, idx).trim().toLowerCase();
      const val = decl.slice(idx + 1).trim();
      const reactKey = CSS_PROP_MAP[prop];
      if (!reactKey || !val) continue;
      if (/url\s*\(|expression\s*\(|javascript:|vbscript:|[{}<>]/i.test(val)) continue;
      (result as Record<string, string>)[reactKey as string] = val;
      hasAny = true;
    }
  }

  if (isMark && dataColor && /^#[0-9a-fA-F]{3,8}$/.test(dataColor) && !result.backgroundColor) {
    result.backgroundColor = dataColor;
    hasAny = true;
  }

  // Ensure highlighted text remains readable across dark jewel and light pastel highlights
  if (isMark && result.backgroundColor && !result.color) {
    result.color = isLightBgHex(String(result.backgroundColor)) ? "#0f172a" : "#f8fafc";
    hasAny = true;
  }

  return hasAny ? result : undefined;
}

function ReaderFigure({
  src,
  alt,
  caption,
  align,
  width,
}: {
  src: string;
  alt: string;
  caption: string;
  align: "left" | "center" | "right";
  width: number;
}) {
  const [broken, setBroken] = useState(false);

  useEffect(() => {
    setBroken(false);
  }, [src]);

  if (!isSafeSrc(src) || broken) {
    return null;
  }

  const safeWidth = Math.max(25, Math.min(100, width || 85));
  return (
    <figure
      className={`sv-story-figure sv-align-${align}`}
      data-type="story-image"
      data-align={align}
      data-width={safeWidth}
    >
      <img
        src={buildApiUrl(src)}
        alt={alt || caption || "Story illustration"}
        loading="lazy"
        style={{ width: `${safeWidth}%`, maxWidth: "100%", height: "auto" }}
        onError={() => setBroken(true)}
      />
      {caption ? <figcaption>{caption}</figcaption> : null}
    </figure>
  );
}

function renderFigureFromElement(el: Element, key: string): ReactNode {
  const tag = el.tagName.toLowerCase();
  const img = tag === "img" ? el : el.querySelector("img");
  if (!img) return null;

  const src = (img.getAttribute("src") || "").trim();
  if (!isSafeSrc(src)) return null;

  const rawAlign = (el.getAttribute("data-align") || img.getAttribute("data-align") || "center").toLowerCase();
  const align: "left" | "center" | "right" =
    rawAlign === "left" || rawAlign === "right" ? rawAlign : "center";

  const widthRaw = Number(el.getAttribute("data-width") || img.getAttribute("data-width") || "85");
  const width = Number.isFinite(widthRaw) ? Math.max(25, Math.min(100, widthRaw)) : 85;

  const capEl = el.querySelector("figcaption");
  const caption = (capEl?.textContent || img.getAttribute("data-caption") || "").trim();
  const alt = (img.getAttribute("alt") || caption || "Story illustration").trim();

  return <ReaderFigure key={key} src={src} alt={alt} caption={caption} align={align} width={width} />;
}

function countNonEmptyLines(el: Element): number {
  const clone = el.cloneNode(true) as HTMLElement;
  clone.querySelectorAll("figure, figcaption, img, script, style").forEach((n) => n.remove());
  clone.querySelectorAll("br").forEach((br) => br.replaceWith("\n"));
  const text = (clone.textContent || "").trim();
  if (!text) return 0;
  return text
    .split(/\n+/)
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter(Boolean).length;
}

export function RichChapterContent({
  htmlContent,
  plainContent,
  translatedText,
  chapterIdx,
  isAudioSyncedStory,
  activeWord,
  fontSize,
}: RichChapterContentProps) {
  const parsedBody = useMemo(() => {
    const raw = (htmlContent || "").trim();
    if (!raw || (!raw.includes("<") && !raw.includes(">"))) return null;
    if (typeof DOMParser === "undefined") return null;
    const doc = new DOMParser().parseFromString(raw, "text/html");
    return doc.body;
  }, [htmlContent]);

  const renderPlainHighlighted = (text: string, sec: string, ch: number, p: number): ReactNode => {
    const tokens = text.trim().split(/\s+/).filter(Boolean);
    if (!tokens.length) return null;
    const matchSec =
      isAudioSyncedStory &&
      activeWord &&
      activeWord.sec === sec &&
      activeWord.ch === ch &&
      activeWord.p === p;

    return tokens.map((tok, wIdx) => {
      const active = Boolean(matchSec && activeWord!.w === wIdx);
      return (
        <Fragment key={wIdx}>
          {wIdx > 0 ? " " : ""}
          <span
            className={active ? "tts-word-active" : undefined}
            data-tts-active={active ? "true" : undefined}
            data-tts-loc={`${sec}-${ch}-${p}-${wIdx}`}
          >
            {tok}
          </span>
        </Fragment>
      );
    });
  };

  if (translatedText) {
    return (
      <div className="reader-prose" style={{ fontSize: `${fontSize}px` }}>
        {translatedText
          .replace(/\r\n/g, "\n")
          .split(/\n{2,}/)
          .filter((p) => p.trim().length > 0)
          .map((para, idx) => (
            <p key={idx}>{para}</p>
          ))}
      </div>
    );
  }

  if (!parsedBody) {
    return (
      <div className="reader-prose" style={{ fontSize: `${fontSize}px` }}>
        {(plainContent || "")
          .replace(/\r\n/g, "\n")
          .split(/\n{2,}/)
          .filter((p) => p.trim().length > 0)
          .map((para, idx) => (
            <p key={idx}>{renderPlainHighlighted(para, "ch_body", chapterIdx, idx)}</p>
          ))}
      </div>
    );
  }

  const renderInlineNodes = (
    parent: Node,
    cursor: HighlightCursor,
    wState: BlockWordState | null
  ): ReactNode[] => {
    const out: ReactNode[] = [];

    parent.childNodes.forEach((node) => {
      if (node.nodeType === Node.TEXT_NODE) {
        const text = node.textContent || "";
        if (!text) return;

        if (!wState) {
          out.push(text);
          return;
        }

        const parts = text.split(/(\s+)/);
        parts.forEach((part) => {
          if (!part) return;
          if (/^\s+$/.test(part)) {
            wState.inWord = false;
            out.push(" ");
          } else {
            if (!wState.inWord) {
              wState.wIdx += 1;
              wState.inWord = true;
            }
            wState.lineHasWord = true;
            const curP = wState.baseP + wState.lineOffset;
            const curW = wState.wIdx;
            const isActive = Boolean(
              isAudioSyncedStory &&
                activeWord &&
                activeWord.sec === "ch_body" &&
                activeWord.ch === chapterIdx &&
                activeWord.p === curP &&
                activeWord.w === curW
            );
            const k = `w-${cursor.keySeq++}`;
            out.push(
              <span
                key={k}
                className={isActive ? "tts-word-active" : undefined}
                data-tts-active={isActive ? "true" : undefined}
                data-tts-loc={`ch_body-${chapterIdx}-${curP}-${curW}`}
              >
                {part}
              </span>
            );
          }
        });
        return;
      }

      if (node.nodeType !== Node.ELEMENT_NODE) return;
      const el = node as Element;
      const tag = el.tagName.toLowerCase();

      if (tag === "figure" || tag === "figcaption" || tag === "img") {
        // Figures nested inside paragraphs are extracted outside inline text so TTS stays unaffected
        return;
      }

      if (tag === "br") {
        const k = `br-${cursor.keySeq++}`;
        if (wState && wState.lineHasWord) {
          wState.lineOffset += 1;
          wState.lineHasWord = false;
          wState.wIdx = -1;
          wState.inWord = false;
        }
        out.push(<br key={k} />);
        return;
      }

      const inlineStyle = parseSafeStyle(el);
      const children = renderInlineNodes(el, cursor, wState);
      const k = `in-${cursor.keySeq++}`;

      switch (tag) {
        case "strong":
        case "b":
          out.push(<strong key={k} style={inlineStyle}>{children}</strong>);
          break;
        case "em":
        case "i":
          out.push(<em key={k} style={inlineStyle}>{children}</em>);
          break;
        case "u":
          out.push(<u key={k} style={inlineStyle}>{children}</u>);
          break;
        case "s":
          out.push(<s key={k} style={inlineStyle}>{children}</s>);
          break;
        case "mark":
          out.push(<mark key={k} style={inlineStyle}>{children}</mark>);
          break;
        case "p":
          // When TipTap wraps <li><p>...</p></li>, render inline within <li>
          out.push(<Fragment key={k}>{children}</Fragment>);
          break;
        case "span":
        default:
          out.push(<span key={k} style={inlineStyle}>{children}</span>);
          break;
      }
    });

    return out;
  };

  const renderBlockElement = (el: Element, cursor: HighlightCursor): ReactNode[] => {
    const tag = el.tagName.toLowerCase();

    if (tag === "figure" || tag === "img") {
      const fig = renderFigureFromElement(el, `fig-${cursor.keySeq++}`);
      return fig ? [fig] : [];
    }

    if (tag === "ul" || tag === "ol") {
      const listStyle = parseSafeStyle(el);
      const listKey = `list-${cursor.keySeq++}`;
      const listItems: ReactNode[] = [];
      el.childNodes.forEach((child) => {
        if (child.nodeType !== Node.ELEMENT_NODE) return;
        const li = child as Element;
        if (li.tagName.toLowerCase() !== "li") return;
        const lines = countNonEmptyLines(li);
        const wState: BlockWordState | null =
          lines > 0
            ? { baseP: cursor.pCursor, lineOffset: 0, lineHasWord: false, wIdx: -1, inWord: false }
            : null;
        if (lines > 0) {
          cursor.pCursor += 1;
        }
        const liStyle = parseSafeStyle(li);
        listItems.push(
          <li key={`li-${cursor.keySeq++}`} style={liStyle}>
            {renderInlineNodes(li, cursor, wState)}
          </li>
        );
      });
      return [
        tag === "ul" ? (
          <ul key={listKey} style={listStyle}>
            {listItems}
          </ul>
        ) : (
          <ol key={listKey} style={listStyle}>
            {listItems}
          </ol>
        ),
      ];
    }

    // Collect any unexpected nested figures/images inside block elements
    const nestedFigs: ReactNode[] = [];
    el.querySelectorAll("figure, img").forEach((subEl) => {
      if (subEl.tagName.toLowerCase() === "img" && subEl.closest("figure")) return;
      const fig = renderFigureFromElement(subEl, `nfig-${cursor.keySeq++}`);
      if (fig) nestedFigs.push(fig);
    });

    const lineCount = countNonEmptyLines(el);
    const wState: BlockWordState | null =
      lineCount > 0
        ? { baseP: cursor.pCursor, lineOffset: 0, lineHasWord: false, wIdx: -1, inWord: false }
        : null;
    if (lineCount > 0) {
      cursor.pCursor += lineCount;
    }

    const blockStyle = parseSafeStyle(el);
    const blockClass = el.getAttribute("class") || undefined;
    const inlineChildren = renderInlineNodes(el, cursor, wState);
    const k = `blk-${cursor.keySeq++}`;

    let renderedBlock: ReactNode;
    if (tag === "h1") renderedBlock = <h1 key={k} className={blockClass} style={blockStyle}>{inlineChildren}</h1>;
    else if (tag === "h2") renderedBlock = <h2 key={k} className={blockClass} style={blockStyle}>{inlineChildren}</h2>;
    else if (tag === "h3") renderedBlock = <h3 key={k} className={blockClass} style={blockStyle}>{inlineChildren}</h3>;
    else if (tag === "h4") renderedBlock = <h4 key={k} className={blockClass} style={blockStyle}>{inlineChildren}</h4>;
    else if (tag === "blockquote")
      renderedBlock = <blockquote key={k} className={blockClass} style={blockStyle}>{inlineChildren}</blockquote>;
    else
      renderedBlock = (
        <p key={k} className={blockClass} style={blockStyle}>
          {inlineChildren.length ? inlineChildren : "\u00A0"}
        </p>
      );

    return lineCount > 0 || nestedFigs.length === 0 ? [renderedBlock, ...nestedFigs] : nestedFigs;
  };

  const cursor: HighlightCursor = { pCursor: 0, keySeq: 0 };
  const blocks: ReactNode[] = [];

  parsedBody.childNodes.forEach((node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      const txt = (node.textContent || "").replace(/\s+/g, " ").trim();
      if (txt) {
        const pIdx = cursor.pCursor++;
        blocks.push(<p key={`tp-${cursor.keySeq++}`}>{renderPlainHighlighted(txt, "ch_body", chapterIdx, pIdx)}</p>);
      }
    } else if (node.nodeType === Node.ELEMENT_NODE) {
      blocks.push(...renderBlockElement(node as Element, cursor));
    }
  });

  return (
    <div className="reader-prose" style={{ fontSize: `${fontSize}px` }}>
      {blocks}
    </div>
  );
}
