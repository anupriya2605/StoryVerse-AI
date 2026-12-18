from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import subprocess
import sys
import tempfile
import unicodedata
import uuid
import wave
from pathlib import Path
from typing import Any

import edge_tts

from ..config import AUDIO_DIR

logger = logging.getLogger(__name__)
_USER_SAFE_TTS_ERROR = "Audio narration is temporarily unavailable. Please try again shortly."


class TTSSynthesisError(RuntimeError):
    """User-safe TTS error whose message does not leak internal details or secrets."""

LANGUAGE_VOICES: dict[str, list[dict[str, str]]] = {
    "en": [
        {"id": "en-IN-NeerjaNeural", "label": "Neerja (Indian English · Female)", "gender": "Female", "locale": "en-IN"},
        {"id": "en-IN-PrabhatNeural", "label": "Prabhat (Indian English · Male)", "gender": "Male", "locale": "en-IN"},
        {"id": "en-US-AriaNeural", "label": "Aria (US English · Female)", "gender": "Female", "locale": "en-US"},
        {"id": "en-GB-SoniaNeural", "label": "Sonia (British English · Female)", "gender": "Female", "locale": "en-GB"},
    ],
    "ta": [
        {"id": "ta-IN-PallaviNeural", "label": "Pallavi (தமிழ் · Female)", "gender": "Female", "locale": "ta-IN"},
        {"id": "ta-IN-ValluvarNeural", "label": "Valluvar (தமிழ் · Male)", "gender": "Male", "locale": "ta-IN"},
    ],
    "hi": [
        {"id": "hi-IN-SwaraNeural", "label": "Swara (हिन्दी · Female)", "gender": "Female", "locale": "hi-IN"},
        {"id": "hi-IN-MadhurNeural", "label": "Madhur (हिन्दी · Male)", "gender": "Male", "locale": "hi-IN"},
    ],
    "te": [
        {"id": "te-IN-ShrutiNeural", "label": "Shruti (తెలుగు · Female)", "gender": "Female", "locale": "te-IN"},
        {"id": "te-IN-MohanNeural", "label": "Mohan (తెలుగు · Male)", "gender": "Male", "locale": "te-IN"},
    ],
    "ml": [
        {"id": "ml-IN-SobhanaNeural", "label": "Sobhana (മലയാളം · Female)", "gender": "Female", "locale": "ml-IN"},
        {"id": "ml-IN-MidhunNeural", "label": "Midhun (മലയാളം · Male)", "gender": "Male", "locale": "ml-IN"},
    ],
}

LANGUAGE_CHAPTER_WORD: dict[str, str] = {
    "en": "Chapter",
    "ta": "அத்தியாயம்",
    "hi": "अध्याय",
    "te": "అధ్యాయం",
    "ml": "അധ്യായം",
}

_AI_META_PREFIX_RE = re.compile(
    r"^\s*(?:[*_#>`\s]*)"
    r"(?:STORY[\s_-]*TITLE|SHORT[\s_-]*DESCRIPTION|DESCRIPTION|SUMMARY|"
    r"MAIN[\s_-]*CHARACTERS|BEGINNING|MAIN[\s_-]*CONFLICT|CLIMAX|ENDING|"
    r"GENERATED[\s_-]*STORY|CHAPTER[\s_-]*(?:SUMMARY|NOTE|CONTENT|IDEA)|"
    r"TITLE|SCENE[\s_-]*BREAK|METADATA|PROMPT|SYSTEM[\s_-]*NOTE|AI[\s_-]*NOTE|INSTRUCTIONS?)"
    r"\s*:\s*",
    re.IGNORECASE,
)

_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9-]{0,18}(?:\s[^<>]*)?/?>")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://|/)[^)]+\)")
_DECORATIVE_RE = re.compile(r"[`~✦❖★☆◆◇■□●○※•]+|={2,}|-{3,}|_{2,}|#{1,6}|\*+")


def get_voices_for_language(language: str) -> list[dict[str, str]]:
    return LANGUAGE_VOICES.get(language, LANGUAGE_VOICES["en"])


def default_voice_for_language(language: str) -> str:
    voices = get_voices_for_language(language)
    return voices[0]["id"]


def _is_word_char(ch: str) -> bool:
    if not ch:
        return False
    cat = unicodedata.category(ch)
    return bool(cat) and cat[0] in ("L", "N", "M")


def _norm_for_match(text: str) -> str:
    """Normalize any Latin or Indic token down to lowercase letters, digits, and Indic combining marks."""
    if not text:
        return ""
    # Strip markdown/html before extracting word characters
    s = _HTML_TAG_RE.sub("", text)
    s = _MD_LINK_RE.sub(r"\1", s)
    s = s.replace("*", "").replace("#", "").replace("`", "")
    chars = [ch.lower() for ch in s if _is_word_char(ch)]
    return "".join(chars)


def _clean_display_token(raw_tok: str) -> str:
    """Clean one whitespace-delimited display token for natural TTS speech while keeping meaningful punctuation."""
    tok = raw_tok.strip()
    if not tok:
        return ""

    tok = _MD_LINK_RE.sub(r"\1", tok)
    tok = _HTML_TAG_RE.sub("", tok)
    # Remove bracketed technical stage markers like [PAUSE], [SFX], [SCENE]
    if re.fullmatch(r"\[[A-Z0-9_\s-]{2,24}\]", tok):
        return ""
    # Strip code fences & markdown emphasis markers without deleting attached real punctuation
    tok = tok.replace("```", "").replace("`", "")
    tok = re.sub(r"^#{1,6}$", "", tok)
    tok = re.sub(r"^#+(?=[A-Za-z0-9\u0900-\u0D7F])", "", tok)
    tok = re.sub(r"\*+", "", tok)
    tok = re.sub(r"~{2,}", "", tok)
    tok = re.sub(r"_{2,}", "", tok)
    # Strip single leading/trailing markdown underscore wrappers (_word_)
    if len(tok) > 1 and tok.startswith("_"):
        tok = tok[1:]
    if len(tok) > 1 and tok.endswith("_"):
        tok = tok[:-1]
    # Strip decorative bullet/star glyphs
    tok = re.sub(r"[✦❖★☆◆◇■□●○※•]+", "", tok)
    # Strip pure separator/blockquote runs (---, ***, >, ===)
    if re.fullmatch(r"[-_=*#>·|\\/]+", tok):
        return ""
    # Keep token only if it has at least one speakable letter/digit
    if not _norm_for_match(tok):
        return ""
    return tok.strip()


def clean_text_for_tts(raw: str, *, is_heading: bool = False) -> str:
    """Return a natural spoken version of formatted story text with Markdown, HTML, and AI metadata stripped."""
    if not raw or not raw.strip():
        return ""
    lines_out: list[str] = []
    normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
    normalized = re.sub(r"(?i)<br\s*/?>", "\n", normalized)
    normalized = _HTML_TAG_RE.sub(" ", normalized)
    normalized = _MD_LINK_RE.sub(r"\1", normalized)

    for line in normalized.split("\n"):
        s = line.strip()
        if not s:
            continue
        # Drop pure decorative/code-fence lines
        if re.fullmatch(r"```.*", s) or re.fullmatch(r"[*\-_=~•✦❖★☆◆◇#\s]{2,}", s):
            continue
        # Strip leading AI generation metadata prefix (e.g., **TITLE: ..., CLIMAX: ...)
        s = _AI_META_PREFIX_RE.sub("", s)
        # Convert Markdown heading lines into clean heading text with natural speech pause
        is_md_heading = bool(re.match(r"^\s*#{1,6}\s+", s))
        s = re.sub(r"^\s*#{1,6}\s*", "", s)
        s = re.sub(r"\s*#+\s*$", "", s)
        tokens = [t for t in re.split(r"\s+", s) if t]
        cleaned_tokens = [_clean_display_token(t) for t in tokens]
        cleaned_line = " ".join(t for t in cleaned_tokens if t).strip()
        if cleaned_line:
            if is_md_heading and cleaned_line[-1] not in ".!?।॥:":
                cleaned_line = f"{cleaned_line}."
            lines_out.append(cleaned_line)

    joined = " ".join(lines_out).strip()
    joined = re.sub(r"\s+", " ", joined)
    if is_heading and joined and joined[-1] not in ".!?।॥:":
        joined = f"{joined}."
    return joined


def _tokenize_section_slots(sec: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """
    Convert one display section (story_title, story_desc, ch_num, ch_title, ch_body)
    into clean speakable text AND mapped display slots `{sec, ch, p, w, spoken, norm}`
    where `w` is the exact whitespace token index rendered by StoryReaderPage.
    """
    raw = (sec.get("raw") or "").strip()
    if not raw:
        return "", []

    sec_type = str(sec.get("sec") or "b")
    ch_idx = int(sec.get("ch", -1))
    p_idx = int(sec.get("p", 0))
    is_heading = bool(sec.get("is_heading", False))
    speak_only_text = (sec.get("speak_text") or "").strip()

    raw_cleaned_breaks = re.sub(r"(?i)<br\s*/?>", "\n", raw.replace("\r\n", "\n").replace("\r", "\n"))
    raw_tokens = [t for t in re.split(r"\s+", raw.strip()) if t]

    # Identify any leading AI metadata label tokens (e.g. '**TITLE:', 'MAIN CONFLICT:') to exclude from speech
    skip_prefix_count = 0
    m_meta = _AI_META_PREFIX_RE.match(raw_cleaned_breaks)
    if m_meta and m_meta.end() > 0:
        prefix_str = raw[: m_meta.end()].strip()
        if prefix_str:
            skip_prefix_count = len([t for t in re.split(r"\s+", prefix_str) if t])

    slots: list[dict[str, Any]] = []
    spoken_words: list[str] = []

    if speak_only_text:
        # Used for e.g. localized chapter number announcement ("Chapter 1.") matching chapter badge (w=0,1)
        for w_idx, tok in enumerate(re.split(r"\s+", speak_only_text)):
            norm = _norm_for_match(tok)
            if not norm:
                continue
            spoken_words.append(tok)
            slots.append(
                {
                    "sec": sec_type,
                    "ch": ch_idx,
                    "p": p_idx,
                    "w": w_idx,
                    "spoken": tok,
                    "norm": norm,
                    "weight": max(1, len(norm)),
                }
            )
    else:
        for w_idx, raw_tok in enumerate(raw_tokens):
            if w_idx < skip_prefix_count:
                continue
            cleaned_tok = _clean_display_token(raw_tok)
            norm = _norm_for_match(cleaned_tok)
            if not cleaned_tok or not norm:
                continue
            spoken_words.append(cleaned_tok)
            slots.append(
                {
                    "sec": sec_type,
                    "ch": ch_idx,
                    "p": p_idx,
                    "w": w_idx,
                    "spoken": cleaned_tok,
                    "norm": norm,
                    "weight": max(1, len(norm)),
                }
            )

    if not spoken_words:
        return "", []
    speak_str = " ".join(spoken_words)
    if is_heading and speak_str[-1] not in ".!?।॥:":
        speak_str = f"{speak_str}."
    return speak_str, slots


def _split_speak_sentences(speak_str: str, slots: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Split a cleaned section string into sentence-level `(text, slot_slice)` pairs with 1:1 token fidelity."""
    if not speak_str or not slots:
        return []
    words = speak_str.split(" ")
    if len(words) != len(slots):
        return [(speak_str, slots)]

    sentences: list[tuple[str, list[dict[str, Any]]]] = []
    cur_words: list[str] = []
    cur_slots: list[dict[str, Any]] = []
    for w, sl in zip(words, slots):
        cur_words.append(w)
        cur_slots.append(sl)
        if re.search(r"[.!?।॥]+[\"'”’)]*$", w):
            sentences.append((" ".join(cur_words), cur_slots))
            cur_words = []
            cur_slots = []
    if cur_words:
        sentences.append((" ".join(cur_words), cur_slots))
    return sentences


def split_sections_progressive(
    sections: list[dict[str, Any]],
    first_chunk_chars: int = 360,
    max_chars: int = 480,
) -> list[dict[str, Any]]:
    """
    Build progressive TTS chunks `<= 480` chars (fast <=360 char Chunk 0) while preserving
    exact per-chunk display token slots `{sec, ch, p, w, spoken, norm}` for zero-drift highlighting.
    """
    sentence_items: list[tuple[str, list[dict[str, Any]]]] = []
    for sec in sections:
        speak_str, slots = _tokenize_section_slots(sec)
        if not speak_str or not slots:
            continue
        sentence_items.extend(_split_speak_sentences(speak_str, slots))

    if not sentence_items:
        return []

    chunks: list[dict[str, Any]] = []
    cur_parts: list[str] = []
    cur_slots: list[dict[str, Any]] = []
    cur_len = 0

    def _limit() -> int:
        return first_chunk_chars if not chunks else max_chars

    for sent_text, sent_slots in sentence_items:
        limit = _limit()
        if len(sent_text) > limit:
            # Break long sentence cleanly word-by-word so no Indic TTS chunk exceeds 480 chars
            for word, sl in zip(sent_text.split(" "), sent_slots):
                add_len = len(word) + (1 if cur_parts else 0)
                if cur_parts and cur_len + add_len > _limit():
                    chunks.append({"text": " ".join(cur_parts), "slots": cur_slots})
                    cur_parts = []
                    cur_slots = []
                    cur_len = 0
                cur_parts.append(word)
                cur_slots.append(sl)
                cur_len += len(word) + (1 if len(cur_parts) > 1 else 0)
        else:
            add_len = len(sent_text) + (1 if cur_parts else 0)
            if cur_parts and cur_len + add_len > limit:
                chunks.append({"text": " ".join(cur_parts), "slots": cur_slots})
                cur_parts = []
                cur_slots = []
                cur_len = 0
            cur_parts.append(sent_text)
            cur_slots.extend(sent_slots)
            cur_len += len(sent_text) + (1 if len(cur_parts) > 1 else 0)

    if cur_parts:
        chunks.append({"text": " ".join(cur_parts), "slots": cur_slots})
    return chunks


def _clean_text(raw: str) -> str:
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n+", raw.replace("\r", "\n"))]
    return "\n".join(p for p in paragraphs if p)


def split_text_for_tts(text: str, max_chars: int = 1800) -> list[str]:
    """Split plain text into sentence-aligned chunks without skipping or repeating any sentence."""
    cleaned = clean_text_for_tts(text) or _clean_text(text)
    if not cleaned:
        return []

    paragraphs = cleaned.split("\n")
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?।॥])\s+", para) if s.strip()]
        if not sentences:
            continue

        for sent in sentences:
            if len(sent) > max_chars:
                for w in sent.split(" "):
                    candidate = f"{current} {w}".strip() if current else w
                    if len(candidate) <= max_chars:
                        current = candidate
                    else:
                        if current:
                            chunks.append(current)
                        current = w
            else:
                candidate = f"{current} {sent}".strip() if current else sent
                if len(candidate) <= max_chars:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    current = sent

        if current and len(current) >= max_chars * 0.75:
            chunks.append(current)
            current = ""

    if current:
        chunks.append(current)
    return chunks


def split_text_progressive(text: str, first_chunk_chars: int = 360, max_chars: int = 480) -> list[str]:
    first_pass = split_text_for_tts(text, max_chars=first_chunk_chars)
    if len(first_pass) <= 1:
        return first_pass
    head = first_pass[0]
    remainder = " ".join(first_pass[1:])
    tail_chunks = split_text_for_tts(remainder, max_chars=max_chars)
    return [head, *tail_chunks]


def _min_expected_duration(text: str) -> float:
    clean_len = len(re.sub(r"\s+", " ", text or "").strip())
    if clean_len <= 25:
        return 0.4
    return max(0.8, round(clean_len / 30.0, 2))


def align_wb_to_slots(
    slots: list[dict[str, Any]],
    wb_events: list[dict[str, Any]],
    chunk_duration: float,
) -> list[dict[str, Any]]:
    """
    Two-pointer alignment mapping native Edge-TTS WordBoundary timestamps onto exact chunk word slots.
    Handles merged multi-word WB tokens ('Chapter 1', '8:40 AM'), split hyphen/Indic tokens ('8:40-ന്'),
    and abbreviation substitutions ('Dr.' -> 'Doctor', '5' -> 'five') with proportional fallback ONLY when needed.
    """
    if not slots:
        return []

    filtered_wb: list[dict[str, Any]] = []
    for ev in wb_events:
        norm = _norm_for_match(str(ev.get("text") or ""))
        if not norm:
            continue
        s_t = max(0.0, float(ev["s"]))
        e_t = max(s_t + 0.04, float(ev["e"]))
        filtered_wb.append({"s": s_t, "e": e_t, "norm": norm})

    if not filtered_wb:
        # Proportional fallback only when TTS provider returned zero WordBoundary frames (e.g. SAPI offline)
        total_w = sum(sl["weight"] for sl in slots) or len(slots)
        usable_dur = max(0.3, chunk_duration * 0.94)
        cur = 0.02
        out: list[dict[str, Any]] = []
        for sl in slots:
            dur = (sl["weight"] / total_w) * usable_dur
            out.append(
                {
                    "s": round(cur, 3),
                    "e": round(cur + dur, 3),
                    "sec": sl["sec"],
                    "ch": sl["ch"],
                    "p": sl["p"],
                    "w": sl["w"],
                }
            )
            cur += dur
        return out

    m = len(slots)
    w_len = len(filtered_wb)
    assigned: list[tuple[float, float] | None] = [None] * m
    i = 0
    j = 0

    while i < m and j < w_len:
        s_norm = slots[i]["norm"]
        wb_norm = filtered_wb[j]["norm"]

        if s_norm == wb_norm:
            assigned[i] = (filtered_wb[j]["s"], filtered_wb[j]["e"])
            i += 1
            j += 1
            continue

        # Case 2: Multiple consecutive display slots merged into one WordBoundary event (e.g. 'Chapter' + '1')
        if len(s_norm) < len(wb_norm) and wb_norm.startswith(s_norm):
            acc = s_norm
            end_i = i
            while end_i + 1 < m and end_i - i < 4 and len(acc) < len(wb_norm):
                acc += slots[end_i + 1]["norm"]
                end_i += 1
                if acc == wb_norm:
                    break
            if acc == wb_norm or wb_norm.startswith(acc):
                span_s = filtered_wb[j]["s"]
                span_e = filtered_wb[j]["e"]
                total_weight = sum(slots[k]["weight"] for k in range(i, end_i + 1)) or 1
                t_cur = span_s
                for k in range(i, end_i + 1):
                    frac = slots[k]["weight"] / total_weight
                    t_nxt = t_cur + (span_e - span_s) * frac
                    assigned[k] = (t_cur, t_nxt)
                    t_cur = t_nxt
                i = end_i + 1
                j += 1
                continue

        # Case 3: Single display slot split into multiple WordBoundary events (e.g. '8:40-ന്' -> '8:40' + 'ന്')
        if len(wb_norm) < len(s_norm) and s_norm.startswith(wb_norm):
            acc = wb_norm
            end_j = j
            while end_j + 1 < w_len and end_j - j < 4 and len(acc) < len(s_norm):
                acc += filtered_wb[end_j + 1]["norm"]
                end_j += 1
                if acc == s_norm:
                    break
            if acc == s_norm or s_norm.startswith(acc):
                assigned[i] = (filtered_wb[j]["s"], filtered_wb[end_j]["e"])
                i += 1
                j = end_j + 1
                continue

        # Case 4: Resync lookahead for spoken numerals / abbreviations ('5' -> 'five', 'Dr.' -> 'Doctor')
        found_match: tuple[int, int] | None = None
        for dist in range(2, 9):
            for di in range(0, min(5, dist + 1)):
                dj = dist - di
                if dj < 0 or dj > 4 or i + di >= m or j + dj >= w_len:
                    continue
                if slots[i + di]["norm"] == filtered_wb[j + dj]["norm"]:
                    found_match = (di, dj)
                    break
            if found_match:
                break

        if found_match:
            di, dj = found_match
            if di == 0 and dj > 0:
                # Extra WB token; advance j
                j += dj
                continue
            span_s = filtered_wb[j]["s"]
            span_e = filtered_wb[max(j, j + dj - 1)]["e"] if dj > 0 else max(span_s + 0.05, filtered_wb[j]["s"])
            gap_weight = sum(slots[k]["weight"] for k in range(i, i + di)) or di
            t_cur = span_s
            for k in range(i, i + di):
                t_nxt = t_cur + max(0.04, (span_e - span_s) * (slots[k]["weight"] / gap_weight))
                assigned[k] = (t_cur, t_nxt)
                t_cur = t_nxt
            i += di
            j += dj
            continue

        # Single mismatch token fallback without drifting next token
        assigned[i] = (filtered_wb[j]["s"], filtered_wb[j]["e"])
        i += 1
        j += 1

    # Smooth any trailing unmatched slots cleanly before chunk ends
    last_end = 0.0
    for k in range(m):
        if assigned[k] is not None:
            last_end = max(last_end, assigned[k][1])
    if i < m:
        tail_count = m - i
        rem_start = last_end
        rem_end = max(rem_start + 0.08 * tail_count, chunk_duration - 0.04)
        total_tw = sum(slots[k]["weight"] for k in range(i, m)) or tail_count
        t_cur = rem_start
        for k in range(i, m):
            dur = (slots[k]["weight"] / total_tw) * (rem_end - rem_start)
            assigned[k] = (t_cur, t_cur + dur)
            t_cur += dur

    out: list[dict[str, Any]] = []
    for sl, span in zip(slots, assigned):
        s_t, e_t = span if span else (0.0, 0.05)
        out.append(
            {
                "s": round(s_t, 3),
                "e": round(max(s_t + 0.03, e_t), 3),
                "sec": sl["sec"],
                "ch": sl["ch"],
                "p": sl["p"],
                "w": sl["w"],
            }
        )
    return out


async def _collect_edge_audio(chunk_text: str, voice: str, rate: str) -> tuple[bytes, float, list[dict[str, Any]]]:
    comm = edge_tts.Communicate(chunk_text, voice, rate=rate, boundary="WordBoundary")
    audio_buf = bytearray()
    wb_events: list[dict[str, Any]] = []

    async for msg in comm.stream():
        mtype = msg.get("type")
        if mtype == "audio":
            audio_buf.extend(msg.get("data", b""))
        elif mtype == "WordBoundary":
            offset = msg.get("offset", 0)
            dur = msg.get("duration", 0)
            s_sec = offset / 10_000_000.0
            e_sec = (offset + dur) / 10_000_000.0
            wb_events.append({"s": s_sec, "e": e_sec, "text": msg.get("text", "")})

    raw_bytes = bytes(audio_buf)
    if not raw_bytes:
        raise RuntimeError("Edge TTS produced zero audio bytes for chunk.")

    # Edge-TTS delivers 48 kbps CBR MP3 (exactly 6000 bytes/sec, 0 ID3 header).
    # Using exact byte_duration preserves millisecond offset accuracy across concatenated chunks.
    byte_duration = len(raw_bytes) / 6000.0
    min_req = _min_expected_duration(chunk_text)
    if byte_duration < min_req:
        raise RuntimeError(
            f"Edge TTS stream truncated for chunk ({len(chunk_text)} chars -> {byte_duration:.2f}s < min {min_req:.2f}s)."
        )
    return raw_bytes, round(byte_duration, 3), wb_events


async def _synthesize_edge_chunk(chunk_text: str, voice: str, rate: str) -> tuple[bytes, float, list[dict[str, Any]]]:
    """Synthesize a single chunk using Edge Neural TTS with timeout, retry, WordBoundary marks, and duration validation."""
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            return await asyncio.wait_for(_collect_edge_audio(chunk_text, voice, rate), timeout=24.0)
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(0.35 * (attempt + 1))
    raise RuntimeError(f"Edge TTS failed for chunk: {last_exc}")


def _windows_sapi_fallback_chunks(chunks: list[str], wav_path: Path) -> tuple[float, list[float]]:
    """Offline fallback using Windows System.Speech across ALL chunks, concatenating WAV PCM frames seamlessly."""
    if sys.platform != "win32":
        raise TTSSynthesisError(_USER_SAFE_TTS_ERROR)
    with tempfile.TemporaryDirectory() as tmpdir:
        part_paths: list[Path] = []
        part_durs: list[float] = []
        for idx, chunk in enumerate(chunks):
            part = Path(tmpdir) / f"part_{idx}.wav"
            safe_txt = chunk.replace("'", "''")
            ps_script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.SetOutputToWaveFile('{str(part)}'); "
                f"$s.Speak('{safe_txt}'); "
                "$s.Dispose()"
            )
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=90,
            )
            if proc.returncode != 0 or not part.exists():
                raise RuntimeError(f"Offline TTS chunk {idx+1} failed: {proc.stderr}")
            part_paths.append(part)

        if not part_paths:
            raise RuntimeError("No audio chunks to synthesize.")

        total_frames = 0
        with wave.open(str(part_paths[0]), "rb") as first_wf:
            params = first_wf.getparams()
            frame_rate = params.framerate or 22050

        with wave.open(str(wav_path), "wb") as out_wf:
            out_wf.setparams(params)
            for p in part_paths:
                with wave.open(str(p), "rb") as in_wf:
                    n_frames = in_wf.getnframes()
                    out_wf.writeframes(in_wf.readframes(n_frames))
                    total_frames += n_frames
                    part_durs.append(round(n_frames / float(frame_rate), 3))

        return round(total_frames / float(frame_rate), 2), part_durs


_AUDIO_JOBS: dict[str, dict[str, Any]] = {}
_INFLIGHT_BY_MP3: dict[str, tuple[str, asyncio.Task]] = {}
_CHUNK_SEM: asyncio.Semaphore | None = None


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def _write_json_atomic(path: Path, payload: Any) -> None:
    _write_atomic(path, json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _get_chunk_semaphore() -> asyncio.Semaphore:
    global _CHUNK_SEM
    if _CHUNK_SEM is None:
        _CHUNK_SEM = asyncio.Semaphore(3)
    return _CHUNK_SEM


async def _synth_or_load_chunk(
    chunk_text: str,
    slots: list[dict[str, Any]],
    voice: str,
    rate: str,
    chunk_path: Path,
    timings_path: Path,
) -> tuple[bytes, float, list[dict[str, Any]]]:
    min_req = _min_expected_duration(chunk_text)
    if chunk_path.exists() and timings_path.exists() and (chunk_path.stat().st_size / 6000.0) >= min_req:
        raw = chunk_path.read_bytes()
        t_data = json.loads(timings_path.read_text(encoding="utf-8"))
        return raw, round(len(raw) / 6000.0, 3), t_data.get("words", [])

    async with _get_chunk_semaphore():
        if chunk_path.exists() and timings_path.exists() and (chunk_path.stat().st_size / 6000.0) >= min_req:
            raw = chunk_path.read_bytes()
            t_data = json.loads(timings_path.read_text(encoding="utf-8"))
            return raw, round(len(raw) / 6000.0, 3), t_data.get("words", [])
        raw_bytes, dur, wb_events = await _synthesize_edge_chunk(chunk_text, voice, rate)
        aligned_words = align_wb_to_slots(slots, wb_events, dur)
    _write_atomic(chunk_path, raw_bytes)
    _write_json_atomic(timings_path, {"byte_duration": dur, "words": aligned_words})
    return raw_bytes, round(dur, 3), aligned_words


def _flatten_global_timings(
    chunk_words_list: list[list[dict[str, Any]]],
    chunk_durs: list[float],
) -> list[dict[str, Any]]:
    """Shift per-chunk local timestamps by exact concatenated MP3 byte durations for full-file playback."""
    flat: list[dict[str, Any]] = []
    offset = 0.0
    for words, cdur in zip(chunk_words_list, chunk_durs):
        for w in words:
            flat.append(
                {
                    "s": round(offset + float(w["s"]), 3),
                    "e": round(offset + float(w["e"]), 3),
                    "sec": w["sec"],
                    "ch": w["ch"],
                    "p": w["p"],
                    "w": w["w"],
                }
            )
        offset += cdur
    return flat


async def _finish_progressive_job(
    job_id: str,
    chunk_items: list[dict[str, Any]],
    chosen_voice: str,
    rate: str,
    text_hash: str,
    chunk0_bytes: bytes,
    chunk0_dur: float,
    chunk0_words: list[dict[str, Any]],
    mp3_path: Path,
    full_timings_path: Path,
    mp3_name: str,
) -> None:
    job = _AUDIO_JOBS[job_id]
    try:
        tasks = []
        for idx, citem in enumerate(chunk_items[1:], start=1):
            cname = f"chunk_{text_hash}_{idx}.mp3"
            tname = f"timings_{text_hash}_{idx}.json"
            tasks.append(
                _synth_or_load_chunk(
                    citem["text"],
                    citem["slots"],
                    chosen_voice,
                    rate,
                    AUDIO_DIR / cname,
                    AUDIO_DIR / tname,
                )
            )

        results = await asyncio.gather(*tasks)
        combined = bytearray(chunk0_bytes)
        urls = [job["chunk_urls"][0]]
        durs = [chunk0_dur]
        chunk_timings = [chunk0_words]

        for idx, (cbytes, cdur, cwords) in enumerate(results, start=1):
            cname = f"chunk_{text_hash}_{idx}.mp3"
            urls.append(f"/api/audio/stream/{cname}")
            durs.append(cdur)
            chunk_timings.append(cwords)
            combined.extend(cbytes)

        flat_words = _flatten_global_timings(chunk_timings, durs)
        _write_atomic(mp3_path, bytes(combined))
        byte_dur = round(len(combined) / 6000.0, 2)
        total_dur = round(max(sum(durs), byte_dur), 2)
        _write_json_atomic(full_timings_path, {"total_duration": total_dur, "words": flat_words})

        job["chunk_urls"] = urls
        job["durations"] = durs
        job["chunk_timings"] = chunk_timings
        job["full_timings"] = flat_words
        job["completed_chunks"] = len(chunk_items)
        job["total_duration"] = total_dur
        job["full_audio_url"] = f"/api/audio/stream/{mp3_name}"
        job["status"] = "ready"
    except Exception as exc:
        logger.warning("Progressive audio synthesis failed (%s)", type(exc).__name__)
        job["status"] = "error"
        job["error"] = _USER_SAFE_TTS_ERROR
    finally:
        _INFLIGHT_BY_MP3.pop(mp3_name, None)


def get_audio_job_status(job_id: str) -> dict[str, Any] | None:
    return _AUDIO_JOBS.get(job_id)


async def start_progressive_audio(
    *,
    story_id: int,
    chapter_id: int | None,
    mode: str,
    full_text: str,
    language: str,
    voice: str | None = None,
    rate: str = "+0%",
    sections: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return immediate playback URL & synchronized word timings while remaining chunks synthesize concurrently."""
    chosen_voice = voice or default_voice_for_language(language)
    valid_ids = {v["id"] for vs in LANGUAGE_VOICES.values() for v in vs}
    if chosen_voice not in valid_ids:
        chosen_voice = default_voice_for_language(language)

    if sections:
        chunk_items = split_sections_progressive(sections)
    else:
        plain_chunks = split_text_progressive(full_text)
        chunk_items = [{"text": ch, "slots": []} for ch in plain_chunks]

    if not chunk_items:
        raise ValueError("Story or chapter has no speakable text content to synthesize.")

    joined_clean = " ".join(c["text"] for c in chunk_items)
    scope_tag = f"story_{story_id}_full" if mode == "story" else f"story_{story_id}_ch_{chapter_id or 0}"
    sig_parts = [
        f"{c['text']}@{len(c['slots'])}:{c['slots'][0]['sec'] if c['slots'] else ''}:{c['slots'][-1]['w'] if c['slots'] else 0}"
        for c in chunk_items
    ]
    text_hash = hashlib.sha256(f"v2:{mode}:{'||'.join(sig_parts)}:{chosen_voice}:{rate}".encode("utf-8")).hexdigest()[:14]
    mp3_name = f"{scope_tag}_{chosen_voice}_{text_hash}.mp3"
    mp3_path = AUDIO_DIR / mp3_name
    full_timings_path = AUDIO_DIR / f"timings_{scope_tag}_{chosen_voice}_{text_hash}.json"

    # Fast persistent full-file + word-timings cache hit
    min_full_req = _min_expected_duration(joined_clean)
    if mp3_path.exists() and full_timings_path.exists() and (mp3_path.stat().st_size / 6000.0) >= min_full_req:
        dur = round(mp3_path.stat().st_size / 6000.0, 2)
        t_data = json.loads(full_timings_path.read_text(encoding="utf-8"))
        words = t_data.get("words", [])
        full_url = f"/api/audio/stream/{mp3_name}"
        return {
            "job_id": None,
            "status": "ready",
            "audio_url": full_url,
            "full_audio_url": full_url,
            "chunk_urls": [full_url],
            "durations": [dur],
            "chunk_timings": [words],
            "full_timings": words,
            "total_duration": dur,
            "total_chunks": 1,
            "completed_chunks": 1,
            "voice": chosen_voice,
            "available_voices": get_voices_for_language(language),
            "engine": "edge-tts-cached",
            "cached": True,
        }

    est_total_dur = round(max(4.0, len(joined_clean) / 13.0), 1)
    c0_name = f"chunk_{text_hash}_0.mp3"
    c0_path = AUDIO_DIR / c0_name
    c0_timings_path = AUDIO_DIR / f"timings_{text_hash}_0.json"

    try:
        c0_bytes, c0_dur, c0_words = await _synth_or_load_chunk(
            chunk_items[0]["text"],
            chunk_items[0]["slots"],
            chosen_voice,
            rate,
            c0_path,
            c0_timings_path,
        )
    except Exception:
        fallback = await synthesize_full_audio(
            story_id=story_id,
            chapter_id=chapter_id,
            mode=mode,
            full_text=joined_clean,
            language=language,
            voice=chosen_voice,
            rate=rate,
            sections=sections,
        )
        return {
            "job_id": None,
            "status": "ready",
            "audio_url": fallback["audio_url"],
            "full_audio_url": fallback["audio_url"],
            "chunk_urls": [fallback["audio_url"]],
            "durations": [fallback["duration_seconds"]],
            "chunk_timings": [fallback.get("full_timings", [])],
            "full_timings": fallback.get("full_timings", []),
            "total_duration": fallback["duration_seconds"],
            "total_chunks": 1,
            "completed_chunks": 1,
            "voice": fallback["voice"],
            "available_voices": get_voices_for_language(language),
            "engine": fallback["engine"],
            "cached": False,
        }

    c0_url = f"/api/audio/stream/{c0_name}"
    if len(chunk_items) == 1:
        _write_atomic(mp3_path, c0_bytes)
        _write_json_atomic(full_timings_path, {"total_duration": c0_dur, "words": c0_words})
        full_url = f"/api/audio/stream/{mp3_name}"
        return {
            "job_id": None,
            "status": "ready",
            "audio_url": full_url,
            "full_audio_url": full_url,
            "chunk_urls": [full_url],
            "durations": [c0_dur],
            "chunk_timings": [c0_words],
            "full_timings": c0_words,
            "total_duration": c0_dur,
            "total_chunks": 1,
            "completed_chunks": 1,
            "voice": chosen_voice,
            "available_voices": get_voices_for_language(language),
            "engine": "edge-tts",
            "cached": False,
        }

    existing_job = _INFLIGHT_BY_MP3.get(mp3_name)
    if existing_job and not existing_job[1].done():
        ex_job_id, _ = existing_job
        ex_job = _AUDIO_JOBS.get(ex_job_id)
        if ex_job:
            return {
                "job_id": ex_job_id,
                "status": ex_job["status"],
                "audio_url": ex_job["chunk_urls"][0],
                "full_audio_url": ex_job["full_audio_url"],
                "chunk_urls": ex_job["chunk_urls"],
                "durations": ex_job["durations"],
                "chunk_timings": ex_job["chunk_timings"],
                "full_timings": ex_job.get("full_timings", []),
                "total_duration": ex_job["total_duration"],
                "total_chunks": ex_job["total_chunks"],
                "completed_chunks": ex_job["completed_chunks"],
                "voice": chosen_voice,
                "available_voices": get_voices_for_language(language),
                "engine": "edge-tts-progressive",
                "cached": False,
            }

    job_id = uuid.uuid4().hex[:12]
    _AUDIO_JOBS[job_id] = {
        "job_id": job_id,
        "status": "processing",
        "chunk_urls": [c0_url],
        "durations": [c0_dur],
        "chunk_timings": [c0_words],
        "full_timings": [],
        "completed_chunks": 1,
        "total_chunks": len(chunk_items),
        "total_duration": est_total_dur,
        "full_audio_url": None,
        "error": None,
    }
    task = asyncio.create_task(
        _finish_progressive_job(
            job_id=job_id,
            chunk_items=chunk_items,
            chosen_voice=chosen_voice,
            rate=rate,
            text_hash=text_hash,
            chunk0_bytes=c0_bytes,
            chunk0_dur=c0_dur,
            chunk0_words=c0_words,
            mp3_path=mp3_path,
            full_timings_path=full_timings_path,
            mp3_name=mp3_name,
        )
    )
    _INFLIGHT_BY_MP3[mp3_name] = (job_id, task)
    return {
        "job_id": job_id,
        "status": "processing",
        "audio_url": c0_url,
        "full_audio_url": None,
        "chunk_urls": [c0_url],
        "durations": [c0_dur],
        "chunk_timings": [c0_words],
        "full_timings": [],
        "total_duration": est_total_dur,
        "total_chunks": len(chunk_items),
        "completed_chunks": 1,
        "voice": chosen_voice,
        "available_voices": get_voices_for_language(language),
        "engine": "edge-tts-progressive",
        "cached": False,
    }


async def synthesize_full_audio(
    *,
    story_id: int,
    chapter_id: int | None,
    mode: str,
    full_text: str,
    language: str,
    voice: str | None = None,
    rate: str = "+0%",
    sections: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    chosen_voice = voice or default_voice_for_language(language)
    valid_ids = {v["id"] for vs in LANGUAGE_VOICES.values() for v in vs}
    if chosen_voice not in valid_ids:
        chosen_voice = default_voice_for_language(language)

    if sections:
        chunk_items = split_sections_progressive(sections)
    else:
        plain_chunks = split_text_progressive(full_text)
        chunk_items = [{"text": ch, "slots": []} for ch in plain_chunks]

    if not chunk_items:
        raise ValueError("Story or chapter has no speakable text content to synthesize.")

    joined_clean = " ".join(c["text"] for c in chunk_items)
    scope_tag = f"story_{story_id}_full" if mode == "story" else f"story_{story_id}_ch_{chapter_id or 0}"
    sig_parts = [
        f"{c['text']}@{len(c['slots'])}:{c['slots'][0]['sec'] if c['slots'] else ''}:{c['slots'][-1]['w'] if c['slots'] else 0}"
        for c in chunk_items
    ]
    text_hash = hashlib.sha256(f"v2:{mode}:{'||'.join(sig_parts)}:{chosen_voice}:{rate}".encode("utf-8")).hexdigest()[:14]
    mp3_name = f"{scope_tag}_{chosen_voice}_{text_hash}.mp3"
    mp3_path = AUDIO_DIR / mp3_name
    full_timings_path = AUDIO_DIR / f"timings_{scope_tag}_{chosen_voice}_{text_hash}.json"

    inflight = _INFLIGHT_BY_MP3.get(mp3_name)
    if inflight and not inflight[1].done():
        await inflight[1]

    min_full_req = _min_expected_duration(joined_clean)
    if mp3_path.exists() and full_timings_path.exists() and (mp3_path.stat().st_size / 6000.0) >= min_full_req:
        duration = round(mp3_path.stat().st_size / 6000.0, 2)
        t_data = json.loads(full_timings_path.read_text(encoding="utf-8"))
        words = t_data.get("words", [])
        return {
            "audio_url": f"/api/audio/stream/{mp3_name}",
            "voice": chosen_voice,
            "duration_seconds": duration,
            "chunks_count": len(chunk_items),
            "engine": "edge-tts-cached",
            "available_voices": get_voices_for_language(language),
            "full_timings": words,
        }

    try:
        tasks = [
            _synth_or_load_chunk(
                citem["text"],
                citem["slots"],
                chosen_voice,
                rate,
                AUDIO_DIR / f"chunk_{text_hash}_{idx}.mp3",
                AUDIO_DIR / f"timings_{text_hash}_{idx}.json",
            )
            for idx, citem in enumerate(chunk_items)
        ]
        results = await asyncio.gather(*tasks)
        combined_mp3 = bytearray()
        durs: list[float] = []
        chunk_words_list: list[list[dict[str, Any]]] = []
        for cbytes, cdur, cwords in results:
            combined_mp3.extend(cbytes)
            durs.append(cdur)
            chunk_words_list.append(cwords)

        flat_words = _flatten_global_timings(chunk_words_list, durs)
        _write_atomic(mp3_path, bytes(combined_mp3))
        byte_dur = round(len(combined_mp3) / 6000.0, 2)
        final_dur = round(max(sum(durs), byte_dur), 2)
        _write_json_atomic(full_timings_path, {"total_duration": final_dur, "words": flat_words})
        return {
            "audio_url": f"/api/audio/stream/{mp3_name}",
            "voice": chosen_voice,
            "duration_seconds": final_dur,
            "chunks_count": len(chunk_items),
            "engine": "edge-tts",
            "available_voices": get_voices_for_language(language),
            "full_timings": flat_words,
        }
    except Exception as edge_exc:
        if mp3_path.exists():
            mp3_path.unlink(missing_ok=True)
        logger.warning("Edge TTS synthesis failed on %s (%s)", sys.platform, type(edge_exc).__name__)
        if sys.platform != "win32":
            raise TTSSynthesisError(_USER_SAFE_TTS_ERROR) from edge_exc

    # Real offline WAV fallback on Windows across ALL chunks with proportional word timings
    wav_name = f"{scope_tag}_{text_hash}.wav"
    wav_path = AUDIO_DIR / wav_name
    wav_timings_path = AUDIO_DIR / f"timings_{scope_tag}_{text_hash}_wav.json"
    if wav_path.exists() and wav_timings_path.exists() and wav_path.stat().st_size > 1024:
        with wave.open(str(wav_path), "rb") as wf:
            duration = round(wf.getnframes() / float(wf.getframerate() or 22050), 2)
        words = json.loads(wav_timings_path.read_text(encoding="utf-8")).get("words", [])
        return {
            "audio_url": f"/api/audio/stream/{wav_name}",
            "voice": "Microsoft Zira Desktop (Offline Fallback)",
            "duration_seconds": duration,
            "chunks_count": len(chunk_items),
            "engine": "windows-sapi-cached",
            "full_timings": words,
        }

    plain_list = [c["text"] for c in chunk_items]
    try:
        duration, part_durs = _windows_sapi_fallback_chunks(plain_list, wav_path)
    except TTSSynthesisError:
        raise
    except Exception as sapi_exc:
        logger.warning("Windows SAPI fallback failed (%s)", type(sapi_exc).__name__)
        raise TTSSynthesisError(_USER_SAFE_TTS_ERROR) from sapi_exc
    chunk_words_list = [
        align_wb_to_slots(citem["slots"], [], pdur)
        for citem, pdur in zip(chunk_items, part_durs)
    ]
    flat_words = _flatten_global_timings(chunk_words_list, part_durs)
    _write_json_atomic(wav_timings_path, {"total_duration": duration, "words": flat_words})
    return {
        "audio_url": f"/api/audio/stream/{wav_name}",
        "voice": "Microsoft Zira Desktop (Offline Fallback)",
        "duration_seconds": duration,
        "chunks_count": len(chunk_items),
        "engine": "windows-sapi",
        "full_timings": flat_words,
    }
