from __future__ import annotations

import html
import json
import re
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag

ALLOWED_TAGS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "mark",
    "span",
    "ul",
    "ol",
    "li",
    "blockquote",
    "br",
    "figure",
    "figcaption",
    "img",
}

DROP_SUBTREE_TAGS = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "svg",
    "math",
    "form",
    "input",
    "button",
    "textarea",
    "select",
    "link",
    "meta",
    "base",
}

ALLOWED_STYLE_PROPS = {
    "color",
    "background-color",
    "font-family",
    "font-size",
    "text-align",
    "font-weight",
    "font-style",
    "text-decoration",
    "line-height",
    "width",
    "max-width",
}

_CSS_UNSAFE_RE = re.compile(r"(url\s*\(|expression\s*\(|javascript:|vbscript:|behavior\s*:|[{}<>])", re.IGNORECASE)
_IMAGE_SRC_RE = re.compile(r"^(/storage/[a-zA-Z0-9_./-]+|https?://[^\s\"'<>]+)$")


def is_safe_image_src(src: str) -> bool:
    s = (src or "").strip()
    if not s:
        return False
    # Explicitly forbid temporary local filesystem / blob / data-script URLs
    low = s.lower()
    if low.startswith(("blob:", "data:", "file:", "javascript:", "vbscript:")):
        return False
    if re.match(r"^[a-zA-Z]:\\", s):
        return False
    return bool(_IMAGE_SRC_RE.match(s))


def _sanitize_style(raw_style: str, extra_allowed: set[str] | None = None) -> str:
    if not raw_style:
        return ""
    allowed = ALLOWED_STYLE_PROPS | (extra_allowed or set())
    safe_parts: list[str] = []
    for decl in raw_style.split(";"):
        if ":" not in decl:
            continue
        prop, val = decl.split(":", 1)
        p_clean = prop.strip().lower()
        v_clean = val.strip()
        if p_clean not in allowed or not v_clean:
            continue
        if _CSS_UNSAFE_RE.search(v_clean):
            continue
        # Only safe characters in CSS value
        if not re.match(r"^[a-zA-Z0-9\s#(),.%'\"_+-]+$", v_clean):
            continue
        safe_parts.append(f"{p_clean}: {v_clean}")
    return "; ".join(safe_parts)


def sanitize_story_html(raw_html: str) -> str:
    """Sanitize rich-text story HTML, preserving safe formatting and valid story images while preventing XSS."""
    raw = (raw_html or "").strip()
    if not raw:
        return ""

    # If input looks like plain text without tags, convert cleanly to paragraphs
    if "<" not in raw and ">" not in raw:
        return plain_text_to_html(raw)

    soup = BeautifulSoup(raw, "html.parser")

    # Remove comments safely
    for comment in soup.find_all(string=lambda text: isinstance(text, NavigableString) and type(text).__name__ == "Comment"):
        comment.extract()

    # Completely drop dangerous subtrees
    for bad in soup.find_all(list(DROP_SUBTREE_TAGS)):
        bad.decompose()

    # Walk all tags in bottom-up copy order so unwrapping nested tags works cleanly
    for tag in list(soup.find_all(True)):
        if tag.name not in ALLOWED_TAGS:
            tag.unwrap()
            continue

        # Normalize tag attributes strictly by allowlist
        old_attrs = dict(tag.attrs or {})
        new_attrs: dict[str, Any] = {}

        if "style" in old_attrs:
            clean_style = _sanitize_style(str(old_attrs["style"]))
            if clean_style:
                new_attrs["style"] = clean_style

        if "class" in old_attrs:
            cls_list = old_attrs["class"] if isinstance(old_attrs["class"], list) else str(old_attrs["class"]).split()
            safe_cls = [c for c in cls_list if re.match(r"^[a-zA-Z0-9_-]{1,40}$", c)]
            if safe_cls:
                new_attrs["class"] = " ".join(safe_cls)

        if tag.name == "img":
            src = str(old_attrs.get("src") or "").strip()
            if not is_safe_image_src(src):
                tag.decompose()
                continue
            new_attrs["src"] = src
            new_attrs["alt"] = str(old_attrs.get("alt") or "")[:300]
            align = str(old_attrs.get("data-align") or "center").lower()
            new_attrs["data-align"] = align if align in ("left", "center", "right") else "center"
            try:
                w_pct = max(20, min(100, int(str(old_attrs.get("data-width") or old_attrs.get("width") or "100").replace("%", ""))))
            except ValueError:
                w_pct = 100
            new_attrs["data-width"] = str(w_pct)
            if "data-caption" in old_attrs:
                new_attrs["data-caption"] = str(old_attrs["data-caption"])[:400]
            if "data-source" in old_attrs:
                src_type = str(old_attrs["data-source"])
                if src_type in ("upload", "ai_generated"):
                    new_attrs["data-source"] = src_type
        elif tag.name == "figure":
            align = str(old_attrs.get("data-align") or "center").lower()
            new_attrs["data-align"] = align if align in ("left", "center", "right") else "center"
            try:
                w_pct = max(20, min(100, int(str(old_attrs.get("data-width") or "100").replace("%", ""))))
            except ValueError:
                w_pct = 100
            new_attrs["data-width"] = str(w_pct)
            if old_attrs.get("data-type") == "story-image":
                new_attrs["data-type"] = "story-image"
            if old_attrs.get("data-source") in ("upload", "ai_generated"):
                new_attrs["data-source"] = str(old_attrs["data-source"])
            if old_attrs.get("data-prompt"):
                new_attrs["data-prompt"] = str(old_attrs["data-prompt"])[:600]
        elif tag.name == "mark":
            dc = str(old_attrs.get("data-color") or "").strip()
            if dc and re.match(r"^#[0-9a-fA-F]{3,8}$", dc):
                new_attrs["data-color"] = dc
                if "style" not in new_attrs:
                    new_attrs["style"] = f"background-color: {dc}"

        tag.attrs = new_attrs

    # Drop any <figure> shells that lost their <img> (e.g., stripped blob: or unsafe src)
    for fig in list(soup.find_all("figure")):
        if not fig.find("img"):
            fig.decompose()

    return str(soup).strip()


def sanitize_story_json_str(raw_json: str) -> str:
    """Validate and clean TipTap JSON content so unsafe image URLs are never persisted."""
    raw = (raw_json or "").strip()
    if not raw:
        return ""
    try:
        doc = json.loads(raw)
        if not isinstance(doc, dict):
            return ""
    except Exception:
        return ""

    def _clean_node(node: Any) -> Any:
        if not isinstance(node, dict):
            return None
        ntype = node.get("type")
        if ntype in ("storyImage", "image"):
            attrs = dict(node.get("attrs") or {})
            src = str(attrs.get("src") or "").strip()
            if not is_safe_image_src(src):
                return None
            attrs["src"] = src
            node = {**node, "attrs": attrs}
        if isinstance(node.get("content"), list):
            cleaned_children = []
            for ch in node["content"]:
                c = _clean_node(ch)
                if c is not None:
                    cleaned_children.append(c)
            node = {**node, "content": cleaned_children}
        return node

    cleaned = _clean_node(doc)
    return json.dumps(cleaned, ensure_ascii=False) if cleaned else ""


def _inline_text_only(el: Tag) -> str:
    parts: list[str] = []
    for child in el.children:
        if isinstance(child, NavigableString):
            parts.append(str(child))
        elif isinstance(child, Tag):
            if child.name == "br":
                parts.append("\n")
            elif child.name in ("figure", "figcaption", "img"):
                continue
            else:
                parts.append(_inline_text_only(child))
    return re.sub(r"[ \t]+", " ", "".join(parts)).strip()


def html_to_plain_paragraphs(sanitized_html: str) -> str:
    """
    Extract clean narrative paragraphs for TTS audio narration and search excerpts.
    Excludes <figure> and <figcaption> blocks completely so audio never reads image URLs or captions.
    """
    raw = (sanitized_html or "").strip()
    if not raw:
        return ""
    if "<" not in raw and ">" not in raw:
        return raw

    soup = BeautifulSoup(raw, "html.parser")
    for fig in soup.find_all(["figure", "figcaption", "img", *DROP_SUBTREE_TAGS]):
        fig.decompose()

    paragraphs: list[str] = []
    root = soup.body if soup.body else soup

    for child in root.children:
        if isinstance(child, NavigableString):
            txt = re.sub(r"\s+", " ", str(child)).strip()
            if txt:
                paragraphs.append(txt)
        elif isinstance(child, Tag):
            if child.name in ("ul", "ol"):
                for li in child.find_all("li", recursive=True):
                    txt = _inline_text_only(li)
                    if txt:
                        paragraphs.append(txt)
            else:
                txt = _inline_text_only(child)
                if txt:
                    # Preserve double-newline breaks if <br><br> appeared inside block
                    sub = [re.sub(r"\s+", " ", s).strip() for s in re.split(r"\n+", txt) if s.strip()]
                    paragraphs.extend(sub)

    if not paragraphs:
        fallback = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
        return fallback
    return "\n\n".join(paragraphs)


def plain_text_to_html(plain: str) -> str:
    """Convert plain-text chapters cleanly into TipTap-ready <p> HTML."""
    paras = [p.strip() for p in re.split(r"\n{2,}", (plain or "").replace("\r\n", "\n")) if p.strip()]
    if not paras:
        return "<p></p>"
    out = []
    for p in paras:
        escaped = html.escape(p).replace("\n", "<br>")
        out.append(f"<p>{escaped}</p>")
    return "".join(out)


def extract_image_refs(clean_html: str) -> list[dict[str, Any]]:
    """Extract positioned story image references and metadata from sanitized chapter HTML."""
    refs: list[dict[str, Any]] = []
    if not clean_html or "/storage/" not in clean_html:
        return refs
    soup = BeautifulSoup(clean_html, "html.parser")
    seen: set[str] = set()
    for img in soup.find_all("img"):
        src = str(img.get("src") or "").strip()
        if not re.match(r"^/storage/(?:story_images|illustrations)/[a-zA-Z0-9_.-]+$", src) or src in seen:
            continue
        seen.add(src)
        fig = img.find_parent("figure")
        cap_tag = fig.find("figcaption") if fig else None
        caption = (cap_tag.get_text(" ", strip=True) if cap_tag else str(img.get("data-caption") or "")).strip()[:400]
        align = str((fig.get("data-align") if fig else None) or img.get("data-align") or "center").lower()
        if align not in ("left", "center", "right"):
            align = "center"
        try:
            width = max(25, min(100, int(str((fig.get("data-width") if fig else None) or img.get("data-width") or "85").replace("%", ""))))
        except ValueError:
            width = 85
        refs.append({"image_url": src, "caption": caption, "align": align, "width_percent": width})
    return refs
