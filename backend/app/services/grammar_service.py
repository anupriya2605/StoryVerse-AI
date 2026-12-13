from __future__ import annotations

import difflib
import html
import json
import re
from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag

from ..utils.sanitizer import html_to_plain_paragraphs, plain_text_to_html, sanitize_story_html
from .ai_engine import LANGUAGE_INSTRUCTIONS, AIProviderError, _extract_json, invoke_llm

LANG_DISPLAY_NAMES: dict[str, str] = {
    "en": "English",
    "ta": "Tamil (தமிழ்)",
    "hi": "Hindi (हिन्दी)",
    "te": "Telugu (తెలుగు)",
    "ml": "Malayalam (മലയാളം)",
}

INLINE_FORMATTING_TAGS = {"strong", "b", "em", "i", "u", "s", "mark", "span"}
TagChain = tuple[tuple[str, tuple[tuple[str, str], ...]], ...]


@dataclass
class InlineSegmentSpec:
    seg_id: int
    mode: str  # "plain" | "uniform" | "mixed"
    plain_text: str
    word_chains: list[tuple[str, TagChain]]
    uniform_chain: TagChain = ()


def _norm_attrs(tag: Tag) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for k, v in (tag.attrs or {}).items():
        val = " ".join(v) if isinstance(v, list) else str(v)
        if val:
            pairs.append((str(k), val))
    pairs.sort()
    return tuple(pairs)


def _format_open_attrs(attrs: tuple[tuple[str, str], ...] | dict[str, Any]) -> str:
    items = attrs.items() if isinstance(attrs, dict) else attrs
    out: list[str] = []
    for k, v in items:
        val = " ".join(v) if isinstance(v, list) else str(v)
        out.append(f'{k}="{html.escape(val, quote=True)}"')
    return (" " + " ".join(out)) if out else ""


def _wrap_with_chain(escaped_inner: str, chain: TagChain) -> str:
    res = escaped_inner
    for tag_name, attrs in reversed(chain):
        attr_str = _format_open_attrs(attrs)
        res = f"<{tag_name}{attr_str}>{res}</{tag_name}>"
    return res


def _walk_inline_runs(
    node: Tag,
    cur_chain: TagChain,
    segments: list[list[tuple[str, TagChain, str]]],
) -> None:
    """
    Collect flattened inline runs split cleanly on <br>, preserving inline marks and any unexpected nested figures/imgs.
    Each item in a segment is (text, chain, raw_html_passthrough).
    """
    for child in node.children:
        if isinstance(child, NavigableString):
            txt = str(child)
            if txt:
                segments[-1].append((txt, cur_chain, ""))
        elif isinstance(child, Tag):
            if child.name == "br":
                segments.append([])
            elif child.name in ("figure", "img", "figcaption"):
                segments[-1].append(("", (), str(child)))
            elif child.name in INLINE_FORMATTING_TAGS:
                next_chain = cur_chain + ((child.name, _norm_attrs(child)),)
                _walk_inline_runs(child, next_chain, segments)
            else:
                _walk_inline_runs(child, cur_chain, segments)


def _tokenize_with_chains(runs: list[tuple[str, TagChain, str]]) -> list[tuple[str, TagChain]]:
    """
    Split inline runs into whitespace-separated word tokens paired with their TagChain.
    Merges adjacent inline pieces within the same word cleanly.
    """
    tokens: list[tuple[str, TagChain]] = []
    cur_word = ""
    cur_chain: TagChain | None = None

    for txt, chain, raw_ht in runs:
        if raw_ht or not txt:
            continue
        for part in re.split(r"(\s+)", txt):
            if not part:
                continue
            if part.isspace():
                if cur_word:
                    tokens.append((cur_word, cur_chain or ()))
                    cur_word = ""
                    cur_chain = None
            else:
                if not cur_word:
                    cur_word = part
                    cur_chain = chain
                else:
                    cur_word += part
                    if not cur_chain and chain:
                        cur_chain = chain
    if cur_word:
        tokens.append((cur_word, cur_chain or ()))
    return tokens


def _build_segment_spec(runs: list[tuple[str, TagChain, str]], seg_id: int) -> tuple[InlineSegmentSpec | None, list[str]]:
    raw_extras = [r[2] for r in runs if r[2]]
    word_chains = _tokenize_with_chains(runs)
    if not word_chains:
        return None, raw_extras

    plain = " ".join(w for w, _ in word_chains).strip()
    distinct = {c for _, c in word_chains}
    if len(distinct) <= 1:
        sole_chain = next(iter(distinct), ())
        if not sole_chain:
            return (
                InlineSegmentSpec(
                    seg_id=seg_id,
                    mode="plain",
                    plain_text=plain,
                    word_chains=word_chains,
                ),
                raw_extras,
            )
        return (
            InlineSegmentSpec(
                seg_id=seg_id,
                mode="uniform",
                plain_text=plain,
                word_chains=word_chains,
                uniform_chain=sole_chain,
            ),
            raw_extras,
        )

    return (
        InlineSegmentSpec(
            seg_id=seg_id,
            mode="mixed",
            plain_text=plain,
            word_chains=word_chains,
        ),
        raw_extras,
    )


def _project_formatting_via_diff(word_chains: list[tuple[str, TagChain]], corrected: str) -> str:
    """
    Align original styled words to corrected words deterministically via SequenceMatcher
    so inline bold, italic, underline, colors, highlights, and font sizes are preserved
    across spelling/grammar edits without exposing markup tokens to the LLM.
    """
    corr_words = re.split(r"\s+", corrected.strip())
    corr_words = [w for w in corr_words if w]
    if not corr_words:
        return ""

    orig_words = [w for w, _ in word_chains]
    orig_norm = [w.lower() for w in orig_words]
    corr_norm = [w.lower() for w in corr_words]

    sm = difflib.SequenceMatcher(None, orig_norm, corr_norm, autojunk=False)
    assigned_chains: list[TagChain] = [() for _ in corr_words]

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for offset in range(j2 - j1):
                assigned_chains[j1 + offset] = word_chains[i1 + offset][1]
        elif tag == "replace":
            orig_len = i2 - i1
            corr_len = j2 - j1
            if orig_len == corr_len:
                for offset in range(corr_len):
                    assigned_chains[j1 + offset] = word_chains[i1 + offset][1]
            else:
                slice_chains = [word_chains[k][1] for k in range(i1, i2)]
                non_empty = [c for c in slice_chains if c]
                if len(set(slice_chains)) == 1:
                    for j in range(j1, j2):
                        assigned_chains[j] = slice_chains[0]
                elif len(set(non_empty)) == 1:
                    sole = non_empty[0]
                    for j in range(j1, j2):
                        assigned_chains[j] = sole
                else:
                    for offset in range(corr_len):
                        mapped_idx = i1 + min(orig_len - 1, (offset * orig_len) // max(1, corr_len))
                        assigned_chains[j1 + offset] = word_chains[mapped_idx][1]
        elif tag == "insert":
            # Inherit style if inserted word falls strictly inside a continuously styled phrase
            left_c = word_chains[i1 - 1][1] if i1 > 0 else ()
            right_c = word_chains[i1][1] if i1 < len(word_chains) else ()
            fill_c = left_c if (left_c and left_c == right_c) else ()
            for j in range(j1, j2):
                assigned_chains[j] = fill_c

    # Group contiguous corrected words that share identical TagChain into minimal clean HTML spans
    grouped: list[tuple[list[str], TagChain]] = []
    for word, chain in zip(corr_words, assigned_chains):
        if grouped and grouped[-1][1] == chain:
            grouped[-1][0].append(word)
        else:
            grouped.append(([word], chain))

    out_parts: list[str] = []
    for idx, (words, chain) in enumerate(grouped):
        if idx > 0:
            out_parts.append(" ")
        chunk_txt = html.escape(" ".join(words))
        out_parts.append(_wrap_with_chain(chunk_txt, chain) if chain else chunk_txt)
    return "".join(out_parts)


def _render_corrected_segment(spec: InlineSegmentSpec, corrected: str) -> str:
    text = re.sub(r"\s+", " ", (corrected or "").strip())
    if not text:
        text = spec.plain_text

    if spec.mode == "plain":
        return html.escape(text)
    if spec.mode == "uniform":
        return _wrap_with_chain(html.escape(text), spec.uniform_chain)
    return _project_formatting_via_diff(spec.word_chains, text)


def _extract_node_tree(el: Tag, specs: list[InlineSegmentSpec]) -> dict[str, Any]:
    """Build a structured HTML template tree referencing editable InlineSegmentSpecs by id."""
    if el.name in ("figure", "img"):
        return {"kind": "raw", "html": str(el)}

    if el.name in ("ul", "ol"):
        children_nodes = []
        for ch in el.children:
            if isinstance(ch, Tag) and ch.name == "li":
                children_nodes.append(_extract_node_tree(ch, specs))
            elif isinstance(ch, Tag):
                children_nodes.append({"kind": "raw", "html": str(ch)})
        return {"kind": "container", "tag": el.name, "attrs": dict(el.attrs or {}), "children": children_nodes}

    if el.name == "li" and any(isinstance(c, Tag) and c.name in ("p", "ul", "ol") for c in el.children):
        children_nodes = []
        for ch in el.children:
            if isinstance(ch, Tag):
                children_nodes.append(_extract_node_tree(ch, specs))
            elif isinstance(ch, NavigableString) and str(ch).strip():
                spec_id = len(specs)
                s = re.sub(r"\s+", " ", str(ch)).strip()
                specs.append(
                    InlineSegmentSpec(
                        seg_id=spec_id,
                        mode="plain",
                        plain_text=s,
                        word_chains=[(w, ()) for w in s.split()],
                    )
                )
                children_nodes.append({"kind": "leaf_text", "spec_id": spec_id})
        return {"kind": "container", "tag": "li", "attrs": dict(el.attrs or {}), "children": children_nodes}

    raw_segments: list[list[tuple[str, TagChain, str]]] = [[]]
    _walk_inline_runs(el, (), raw_segments)
    seg_entries: list[tuple[InlineSegmentSpec | None, list[str]]] = []
    has_editable = False
    for raw_seg in raw_segments:
        spec, extras = _build_segment_spec(raw_seg, len(specs))
        if spec is not None:
            specs.append(spec)
            has_editable = True
        seg_entries.append((spec, extras))

    if not has_editable:
        return {"kind": "raw", "html": str(el)}

    return {
        "kind": "editable_block",
        "tag": el.name,
        "attrs": dict(el.attrs or {}),
        "segments": seg_entries,
    }


def _reconstruct_node_tree(node: dict[str, Any], corrected_map: dict[int, str]) -> str:
    kind = node["kind"]
    if kind == "raw":
        return node["html"]
    if kind == "leaf_text":
        sid = node["spec_id"]
        return html.escape(corrected_map.get(sid, ""))
    if kind == "container":
        attrs = _format_open_attrs(node["attrs"])
        inner = "".join(_reconstruct_node_tree(ch, corrected_map) for ch in node["children"])
        return f"<{node['tag']}{attrs}>{inner}</{node['tag']}>"

    attrs = _format_open_attrs(node["attrs"])
    seg_htmls: list[str] = []
    for spec, extras in node["segments"]:
        part = ""
        if spec is not None:
            part += _render_corrected_segment(spec, corrected_map.get(spec.seg_id, spec.plain_text))
        if extras:
            part += "".join(extras)
        seg_htmls.append(part)
    inner = "<br/>".join(seg_htmls)
    return f"<{node['tag']}{attrs}>{inner}</{node['tag']}>"


def run_grammar_and_writing_check(
    *,
    content_html: str = "",
    content: str = "",
    language: str = "en",
    mode: str = "grammar",
    chapter_title: str = "",
    genre: str = "Drama",
    writing_style: str = "",
) -> dict[str, Any]:
    """
    Analyze and correct/improve chapter content via the configured AI provider while
    strictly preserving rich-text headings, paragraphs, lists, styling, and image nodes.
    """
    raw_input_html = (content_html or "").strip()
    if not raw_input_html or ("<" not in raw_input_html and ">" not in raw_input_html):
        raw_input_html = plain_text_to_html(content or raw_input_html)

    clean_original_html = sanitize_story_html(raw_input_html)
    original_plain = html_to_plain_paragraphs(clean_original_html)

    if not original_plain.strip():
        raise ValueError("Please write some chapter text before running the AI grammar checker.")

    soup = BeautifulSoup(clean_original_html, "html.parser")
    root = soup.body if soup.body else soup

    specs: list[InlineSegmentSpec] = []
    doc_nodes: list[dict[str, Any]] = []
    for child in root.children:
        if isinstance(child, NavigableString):
            txt = re.sub(r"\s+", " ", str(child)).strip()
            if txt:
                sid = len(specs)
                specs.append(
                    InlineSegmentSpec(
                        seg_id=sid,
                        mode="plain",
                        plain_text=txt,
                        word_chains=[(w, ()) for w in txt.split()],
                    )
                )
                doc_nodes.append(
                    {
                        "kind": "editable_block",
                        "tag": "p",
                        "attrs": {},
                        "segments": [(specs[sid], [])],
                    }
                )
        elif isinstance(child, Tag):
            doc_nodes.append(_extract_node_tree(child, specs))

    if not specs:
        raise ValueError("Please add chapter text before checking grammar.")

    lang_rule = LANGUAGE_INSTRUCTIONS.get(language, LANGUAGE_INSTRUCTIONS["en"])
    lang_name = LANG_DISPLAY_NAMES.get(language, "English")

    if mode == "improve":
        task_instruction = (
            "MODE: IMPROVE WRITING & CLARITY.\n"
            "- Fix all grammar, spelling, punctuation, tense, and structural mistakes.\n"
            "- Gently polish phrasing, sentence flow, rhythm, and clarity for better readability.\n"
            "- Strictly preserve the original meaning, plot events, characters, dialogue intent, emotional tone, and style.\n"
            "- Keep the exact block count and never add new plot points or omit ideas."
        )
        temp = 0.45
    else:
        task_instruction = (
            "MODE: GRAMMAR, SPELLING, PUNCTUATION & TENSE CORRECTION.\n"
            "- Detect and fix ONLY genuine grammar mistakes, spelling errors, punctuation errors, wrong verb tense, subject-verb mismatches, and awkward/broken sentence structure.\n"
            "- Strictly preserve original meaning, character names, events, dialogue, writing style, and tone.\n"
            "- Do NOT rewrite, embellish, paraphrase, or expand sentences that are already grammatically correct."
        )
        temp = 0.2

    system_prompt = (
        f"You are an expert multilingual copy editor and literary proofreader for StoryVerse AI.\n"
        f"{lang_rule}\n"
        f"{task_instruction}\n"
        f"- CRITICAL: Keep ALL output text strictly in {lang_name} (matching the original story language and script). Never translate to another language.\n"
        "Return ONLY valid JSON."
    )

    batches: list[list[InlineSegmentSpec]] = []
    cur_batch: list[InlineSegmentSpec] = []
    cur_chars = 0
    for spec in specs:
        slen = len(spec.plain_text)
        if cur_batch and (len(cur_batch) >= 8 or cur_chars + slen > 1800):
            batches.append(cur_batch)
            cur_batch = []
            cur_chars = 0
        cur_batch.append(spec)
        cur_chars += slen
    if cur_batch:
        batches.append(cur_batch)

    corrected_map: dict[int, str] = {s.seg_id: s.plain_text for s in specs}
    summaries: list[str] = []
    used_provider = ""
    used_model = ""

    for b_idx, batch in enumerate(batches, start=1):
        items_payload = [{"id": s.seg_id, "text": s.plain_text} for s in batch]
        batch_chars = sum(len(s.plain_text) for s in batch)
        user_prompt = f"""Chapter Context:
- Genre: {genre}
- Story Language: {lang_name} ({language})
- Chapter Title: {chapter_title or 'Untitled'}
{f'- Style: {writing_style}' if writing_style else ''}

Proofread batch {b_idx}/{len(batches)} containing {len(batch)} numbered text blocks.
Return ONLY valid JSON matching:
{{
  "blocks": [
    {{"id": 0, "text": "corrected text here"}}
  ],
  "summary": "Brief 1-2 sentence summary of issues fixed or clarity improvements made (or 'No issues found.')."
}}

Input blocks JSON:
{json.dumps(items_payload, ensure_ascii=False)}
"""
        budget = min(2200, max(450, int(batch_chars * 1.45) + 220))
        raw_out, used_provider, used_model = invoke_llm(
            system_prompt,
            user_prompt,
            json_mode=True,
            max_tokens=budget,
            temperature=temp,
        )
        try:
            parsed = _extract_json(raw_out)
        except Exception as exc:
            raise AIProviderError(f"AI returned an unreadable grammar-check payload: {exc}") from exc

        blocks_out = parsed.get("blocks")
        if not isinstance(blocks_out, list):
            raise AIProviderError("AI grammar response was missing corrected blocks.")

        for entry in blocks_out:
            if not isinstance(entry, dict) or "id" not in entry:
                continue
            try:
                bid = int(entry["id"])
            except (TypeError, ValueError):
                continue
            if bid in corrected_map and isinstance(entry.get("text"), str) and entry["text"].strip():
                corrected_map[bid] = re.sub(r"\s+", " ", entry["text"]).strip()

        b_sum = str(parsed.get("summary") or "").strip()
        if b_sum:
            summaries.append(b_sum)

    corrected_raw_html = "".join(_reconstruct_node_tree(node, corrected_map) for node in doc_nodes)
    clean_corrected_html = sanitize_story_html(corrected_raw_html)
    corrected_plain = html_to_plain_paragraphs(clean_corrected_html)

    block_diffs: list[dict[str, Any]] = []
    changed_blocks = 0
    for spec in specs:
        orig_clean = re.sub(r"\s+", " ", spec.plain_text).strip()
        corr_clean = re.sub(r"\s+", " ", corrected_map.get(spec.seg_id, spec.plain_text)).strip()
        is_changed = orig_clean != corr_clean
        if is_changed:
            changed_blocks += 1
        block_diffs.append(
            {
                "id": spec.seg_id,
                "original": orig_clean,
                "corrected": corr_clean,
                "changed": is_changed,
            }
        )

    has_changes = changed_blocks > 0 or original_plain != corrected_plain
    if not has_changes:
        summary_text = (
            "No grammar, spelling, punctuation, or tense issues detected — your chapter already reads cleanly."
            if mode == "grammar"
            else "Your chapter already reads smoothly with strong clarity."
        )
    else:
        summary_text = " ".join(summaries).strip() or (
            f"Refined {changed_blocks} text section{'s' if changed_blocks != 1 else ''} while preserving formatting and images."
        )

    return {
        "mode": mode,
        "language": language,
        "original_html": clean_original_html,
        "corrected_html": clean_corrected_html,
        "original_text": original_plain,
        "corrected_text": corrected_plain,
        "summary": summary_text,
        "changes_count": changed_blocks,
        "has_changes": has_changes,
        "block_diffs": block_diffs,
        "provider": used_provider,
        "model": used_model,
    }
