from __future__ import annotations

import hashlib
import html
import io
import uuid
from pathlib import Path
from typing import Any, Tuple

from PIL import Image, ImageOps

from ..config import AVATARS_DIR, COVERS_DIR, STORY_IMAGES_DIR

GENRE_PALETTES: dict[str, Tuple[str, str, str]] = {
    "Romance": ("#3b0764", "#be185d", "#fda4af"),
    "Horror": ("#090d16", "#7f1d1d", "#fca5a5"),
    "Thriller": ("#0f172a", "#1e3a8a", "#38bdf8"),
    "Mystery": ("#111827", "#4c1d95", "#c4b5fd"),
    "Fantasy": ("#1e1b4b", "#6d28d9", "#fbbf24"),
    "Science Fiction": ("#042f2e", "#0e7490", "#67e8f9"),
    "Adventure": ("#1c1917", "#b45309", "#fcd34d"),
    "Comedy": ("#1e1b4b", "#d97706", "#fde047"),
    "Drama": ("#1f122b", "#9d174d", "#f9a8d4"),
    "Crime": ("#0f172a", "#334155", "#f87171"),
    "Historical Fiction": ("#291d14", "#78350f", "#f59e0b"),
    "Mythology": ("#1a1033", "#9a3412", "#fbbf24"),
    "Family Stories": ("#172554", "#0369a1", "#fed7aa"),
    "Emotional Stories": ("#1e1b4b", "#831843", "#fbcfe8"),
    "Motivational": ("#0c1a2e", "#047857", "#6ee7b7"),
    "Children's Stories": ("#1e293b", "#2563eb", "#fde047"),
    "Suspense": ("#09090b", "#312e81", "#fb7185"),
    "Supernatural": ("#13092b", "#5b21b6", "#2dd4bf"),
}

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024

GENRE_PHOTO_SLUGS: dict[str, str] = {
    "romance": "romance",
    "horror": "horror",
    "thriller": "thriller",
    "mystery": "mystery",
    "fantasy": "fantasy",
    "science fiction": "science-fiction",
    "science-fiction": "science-fiction",
    "adventure": "adventure",
    "comedy": "comedy",
    "drama": "drama",
    "crime": "crime",
    "historical fiction": "historical-fiction",
    "historical-fiction": "historical-fiction",
    "mythology": "mythology",
    "family stories": "family-stories",
    "family-stories": "family-stories",
    "emotional stories": "emotional-stories",
    "emotional-stories": "emotional-stories",
    "motivational": "motivational",
    "children's stories": "childrens-stories",
    "childrens stories": "childrens-stories",
    "childrens-stories": "childrens-stories",
    "suspense": "suspense",
    "supernatural": "supernatural",
}


def get_genre_cover_url(genre: str) -> str:
    """Return the curated real photographic cover URL for a genre, with reliable fallback."""
    key = (genre or "").strip().lower()
    slug = GENRE_PHOTO_SLUGS.get(key)
    if slug and (COVERS_DIR / "genres" / f"{slug}.webp").exists():
        return f"/storage/covers/genres/{slug}.webp"
    return "/storage/covers/genres/default.webp"


def _genre_artwork(genre: str, c1: str, c2: str, accent: str) -> str:
    """Return bespoke layered SVG vector artwork tailored to each of the 18 genres."""
    g = (genre or "").strip().lower()
    if g == "romance":
        return f"""
  <circle cx="295" cy="145" r="46" fill="{accent}" fill-opacity="0.22"/>
  <circle cx="305" cy="138" r="32" fill="{accent}" fill-opacity="0.32"/>
  <!-- Overlapping romantic hearts -->
  <path d="M210 250 C210 250 132 198 132 148 C132 118 158 102 184 114 C198 121 206 133 210 144 C214 133 222 121 236 114 C262 102 288 118 288 148 C288 198 210 250 210 250 Z" fill="{accent}" fill-opacity="0.28" stroke="{accent}" stroke-width="2.4"/>
  <path d="M242 268 C242 268 186 232 186 198 C186 177 204 166 222 175 C232 180 238 188 242 196 C246 188 252 180 262 175 C280 166 298 177 298 198 C298 232 242 268 242 268 Z" fill="#fff1f2" fill-opacity="0.16" stroke="#fda4af" stroke-width="1.6"/>
  <!-- Delicate blossoms / sparkles -->
  <circle cx="96" cy="180" r="5" fill="{accent}" fill-opacity="0.7"/>
  <circle cx="118" cy="240" r="3.5" fill="#fff" fill-opacity="0.6"/>
  <circle cx="332" cy="212" r="4.5" fill="{accent}" fill-opacity="0.65"/>
  <circle cx="155" cy="285" r="3" fill="#fecdd3" fill-opacity="0.75"/>
"""
    if g == "horror":
        return f"""
  <!-- Pale blood moon -->
  <circle cx="300" cy="150" r="52" fill="{accent}" fill-opacity="0.22"/>
  <circle cx="300" cy="150" r="36" fill="#fef2f2" fill-opacity="0.75"/>
  <!-- Haunted manor silhouette -->
  <path d="M85 305 L85 215 L125 182 L152 198 L178 135 L204 196 L246 172 L272 204 L305 185 L335 218 L335 305 Z" fill="#05070e" stroke="rgba(255,255,255,0.14)" stroke-width="1.4"/>
  <rect x="171" y="164" width="14" height="22" rx="3" fill="{accent}" fill-opacity="0.88"/>
  <rect x="236" y="210" width="14" height="20" rx="2" fill="{accent}" fill-opacity="0.68"/>
  <rect x="115" y="232" width="14" height="22" rx="2" fill="rgba(254,202,202,0.4)"/>
  <!-- Gnarled branch & spectral wisp -->
  <path d="M40 305 Q78 240 62 175 Q92 152 108 122 M62 175 Q46 150 38 128" fill="none" stroke="#04050a" stroke-width="5" stroke-linecap="round"/>
  <path d="M210 285 Q196 248 214 226 Q230 248 216 285 Z" fill="#f8fafc" fill-opacity="0.22"/>
  <ellipse cx="210" cy="296" rx="140" ry="18" fill="rgba(255,255,255,0.06)"/>
"""
    if g == "thriller":
        return f"""
  <!-- Sweeping searchlight cones -->
  <polygon points="80,305 190,95 255,95" fill="{accent}" fill-opacity="0.16"/>
  <polygon points="340,305 170,105 225,105" fill="#fff" fill-opacity="0.08"/>
  <!-- Urban noir skyline -->
  <path d="M36 305 V225 H74 V188 H116 V242 H148 V162 H198 V215 H232 V146 H286 V206 H328 V178 H384 V305 Z" fill="#060b16" fill-opacity="0.92"/>
  <!-- Heartbeat / tension ECG pulse -->
  <polyline points="42,272 130,272 146,246 164,296 184,218 202,286 218,262 246,272 378,272" fill="none" stroke="{accent}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="184" cy="218" r="5" fill="#f8fafc"/>
"""
    if g == "mystery":
        return f"""
  <!-- Secret arched doorway in haze -->
  <path d="M168 302 V190 C168 150 252 150 252 190 V302 Z" fill="rgba(15,23,42,0.75)" stroke="{accent}" stroke-width="2" stroke-opacity="0.7"/>
  <circle cx="210" cy="214" r="10" fill="{accent}" fill-opacity="0.85"/>
  <path d="M204 222 L216 222 L219 246 L201 246 Z" fill="{accent}" fill-opacity="0.85"/>
  <!-- Detective magnifying glass -->
  <circle cx="188" cy="196" r="64" fill="rgba(255,255,255,0.06)" stroke="{accent}" stroke-width="4.5"/>
  <circle cx="188" cy="196" r="52" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="1.2" stroke-dasharray="4 5"/>
  <line x1="234" y1="242" x2="294" y2="300" stroke="{accent}" stroke-width="11" stroke-linecap="round"/>
  <!-- Footsteps / clue dots -->
  <circle cx="100" cy="272" r="4" fill="#c4b5fd" fill-opacity="0.55"/>
  <circle cx="122" cy="256" r="4" fill="#c4b5fd" fill-opacity="0.55"/>
  <circle cx="305" cy="150" r="3" fill="#fff" fill-opacity="0.6"/>
"""
    if g == "fantasy":
        return f"""
  <!-- Arcane moon & runes halo -->
  <circle cx="210" cy="182" r="84" fill="{accent}" fill-opacity="0.16" stroke="{accent}" stroke-opacity="0.45" stroke-width="1.5"/>
  <circle cx="210" cy="182" r="64" fill="none" stroke="rgba(255,255,255,0.25)" stroke-dasharray="6 5" stroke-width="1.4"/>
  <!-- Spired wizard castle silhouette -->
  <path d="M98 302 V240 L122 240 V192 L138 158 L154 192 V224 L182 224 V168 L210 112 L238 168 V224 L266 224 V186 L284 152 L302 186 V240 H322 V302 Z" fill="#0d0a24" stroke="{accent}" stroke-opacity="0.5" stroke-width="1.5"/>
  <!-- Dragon wing silhouette gliding past moon -->
  <path d="M262 146 Q296 116 340 132 Q314 146 318 164 Q292 152 262 162 Q242 152 248 140 Z" fill="{accent}" fill-opacity="0.88"/>
  <!-- Floating magic sparkles -->
  <path d="M112 135 L116 146 L127 150 L116 154 L112 165 L108 154 L97 150 L108 146 Z" fill="{accent}"/>
  <circle cx="318" cy="205" r="3.5" fill="#fef08a"/>
"""
    if g == "science fiction":
        return f"""
  <!-- Ringed exoplanet -->
  <circle cx="275" cy="150" r="46" fill="{accent}" fill-opacity="0.28" stroke="{accent}" stroke-width="1.8"/>
  <ellipse cx="275" cy="152" rx="88" ry="18" transform="rotate(-18 275 152)" fill="none" stroke="{accent}" stroke-width="2.5" stroke-opacity="0.72"/>
  <!-- Futurist megacity towers -->
  <path d="M46 305 V248 H84 V196 L104 146 L124 196 V236 H162 V168 L178 118 L194 168 V240 H238 V212 H274 V252 H374 V305 Z" fill="#021418" stroke="{accent}" stroke-opacity="0.45" stroke-width="1.3"/>
  <!-- Starship & neon beam -->
  <line x1="70" y1="210" x2="215" y2="128" stroke="{accent}" stroke-width="2.4" stroke-dasharray="8 4"/>
  <polygon points="222,124 202,129 211,140" fill="#f8fafc"/>
"""
    if g == "adventure":
        return f"""
  <!-- Golden sunrise & compass -->
  <circle cx="210" cy="196" r="58" fill="{accent}" fill-opacity="0.26"/>
  <circle cx="210" cy="148" r="32" fill="{accent}" fill-opacity="0.14" stroke="{accent}" stroke-opacity="0.55" stroke-width="1.4"/>
  <polygon points="210,122 216,146 210,142 204,146" fill="{accent}"/>
  <polygon points="210,174 216,150 210,154 204,150" fill="rgba(255,255,255,0.6)"/>
  <!-- Layered mountain ranges -->
  <polygon points="36,305 126,188 212,276 286,168 384,305" fill="#18120e" stroke="{accent}" stroke-opacity="0.4" stroke-width="1.4"/>
  <polygon points="78,305 182,212 264,292 346,222 384,305" fill="#0c0907" fill-opacity="0.92"/>
  <path d="M126 188 L142 212 L126 205 L110 214 Z" fill="#fef3c7" fill-opacity="0.6"/>
  <path d="M286 168 L305 196 L284 188 L266 198 Z" fill="#fef3c7" fill-opacity="0.65"/>
"""
    if g == "comedy":
        return f"""
  <!-- Spotlight stage cones -->
  <polygon points="110,92 180,305 40,305" fill="{accent}" fill-opacity="0.12"/>
  <polygon points="310,92 380,305 240,305" fill="#fde047" fill-opacity="0.12"/>
  <!-- Cheerful smiling sun/stage medallion + confetti streamers -->
  <circle cx="210" cy="186" r="56" fill="{accent}" fill-opacity="0.24" stroke="{accent}" stroke-width="3"/>
  <circle cx="190" cy="176" r="6" fill="#fef08a"/>
  <circle cx="230" cy="176" r="6" fill="#fef08a"/>
  <path d="M180 198 Q210 226 240 198" fill="none" stroke="#fef08a" stroke-width="4.5" stroke-linecap="round"/>
  <!-- Playful confetti bursts -->
  <rect x="92" y="138" width="14" height="7" rx="3" transform="rotate(-24 92 138)" fill="#f472b6"/>
  <rect x="312" y="152" width="16" height="7" rx="3" transform="rotate(28 312 152)" fill="#38bdf8"/>
  <circle cx="116" cy="242" r="6" fill="#fde047" fill-opacity="0.8"/>
  <circle cx="308" cy="238" r="5" fill="#fb7185" fill-opacity="0.8"/>
  <path d="M142 122 L147 132 L157 135 L147 138 L142 148 L137 138 L127 135 L137 132 Z" fill="#fde047"/>
"""
    if g == "drama":
        return f"""
  <!-- Velvet theater curtain swoops -->
  <path d="M36 96 Q116 146 84 302 H36 Z" fill="#4c0519" fill-opacity="0.72"/>
  <path d="M384 96 Q304 146 336 302 H384 Z" fill="#4c0519" fill-opacity="0.72"/>
  <!-- Spotlight & reflective ripples -->
  <circle cx="210" cy="172" r="52" fill="{accent}" fill-opacity="0.24"/>
  <ellipse cx="210" cy="272" rx="95" ry="16" fill="none" stroke="{accent}" stroke-opacity="0.5" stroke-width="1.8"/>
  <ellipse cx="210" cy="272" rx="58" ry="9" fill="none" stroke="#fff" stroke-opacity="0.35" stroke-width="1.4"/>
  <path d="M182 256 C182 214 238 214 238 256 Z" fill="#090d1a" stroke="{accent}" stroke-opacity="0.6" stroke-width="1.5"/>
  <circle cx="210" cy="196" r="18" fill="#090d1a" stroke="{accent}" stroke-opacity="0.6" stroke-width="1.5"/>
"""
    if g == "crime":
        return f"""
  <!-- Noir venetian blind diagonal light beams -->
  <polygon points="60,115 360,165 360,185 60,135" fill="rgba(255,255,255,0.06)"/>
  <polygon points="60,160 360,210 360,230 60,180" fill="rgba(255,255,255,0.06)"/>
  <polygon points="60,205 360,255 360,275 60,225" fill="rgba(255,255,255,0.06)"/>
  <!-- Evidence target reticle & silhouette fedora -->
  <circle cx="210" cy="192" r="64" fill="none" stroke="{accent}" stroke-opacity="0.55" stroke-width="2" stroke-dasharray="10 6"/>
  <path d="M150 206 H270 L254 192 H166 Z" fill="#050811" stroke="{accent}" stroke-width="1.5"/>
  <path d="M178 192 L188 158 L210 165 L232 158 L242 192 Z" fill="#050811" stroke="{accent}" stroke-width="1.5"/>
  <path d="M168 274 C168 232 252 232 252 274" fill="#050811"/>
  <circle cx="210" cy="192" r="6" fill="{accent}"/>
"""
    if g == "historical fiction":
        return f"""
  <!-- Ornate heritage palace arch & dome silhouette -->
  <path d="M78 302 V210 H108 V182 Q210 92 312 182 V210 H342 V302 Z" fill="rgba(24,14,8,0.68)" stroke="{accent}" stroke-opacity="0.45" stroke-width="1.6"/>
  <path d="M148 302 V215 C148 172 272 172 272 215 V302 Z" fill="{accent}" fill-opacity="0.16" stroke="{accent}" stroke-width="2"/>
  <!-- Unrolled scroll & quill feather -->
  <rect x="164" y="216" width="92" height="58" rx="6" fill="#fef3c7" fill-opacity="0.16" stroke="{accent}" stroke-width="1.5"/>
  <path d="M236 250 Q268 196 296 172 Q278 214 252 248 Z" fill="{accent}" fill-opacity="0.88"/>
  <line x1="224" y1="262" x2="294" y2="174" stroke="#fffbeb" stroke-width="2"/>
"""
    if g == "mythology":
        return f"""
  <!-- Celestial mandala sun & temple rays -->
  <circle cx="210" cy="172" r="62" fill="{accent}" fill-opacity="0.22" stroke="{accent}" stroke-width="2"/>
  <circle cx="210" cy="172" r="42" fill="none" stroke="#fef08a" stroke-dasharray="4 4" stroke-width="1.8"/>
  <circle cx="210" cy="172" r="18" fill="{accent}" fill-opacity="0.65"/>
  <!-- Sacred lotus petals & temple base -->
  <path d="M210 206 C192 226 190 256 210 270 C230 256 228 226 210 206 Z" fill="{accent}" fill-opacity="0.82"/>
  <path d="M210 270 C176 266 154 242 162 218 C184 228 198 248 210 270 Z" fill="{accent}" fill-opacity="0.58"/>
  <path d="M210 270 C244 266 266 242 258 218 C236 228 222 248 210 270 Z" fill="{accent}" fill-opacity="0.58"/>
  <line x1="90" y1="286" x2="330" y2="286" stroke="{accent}" stroke-opacity="0.55" stroke-width="2"/>
"""
    if g == "family stories":
        return f"""
  <!-- Warm cottage & protective tree canopy -->
  <circle cx="152" cy="174" r="56" fill="{accent}" fill-opacity="0.18"/>
  <circle cx="204" cy="152" r="64" fill="{accent}" fill-opacity="0.22"/>
  <circle cx="258" cy="176" r="50" fill="{accent}" fill-opacity="0.18"/>
  <rect x="196" y="200" width="18" height="100" rx="6" fill="#0f172a"/>
  <!-- Warm glowing home house -->
  <polygon points="145,244 210,196 275,244" fill="#0c1a36" stroke="{accent}" stroke-width="2"/>
  <rect x="160" y="244" width="100" height="58" fill="#0c1a36" stroke="{accent}" stroke-opacity="0.65" stroke-width="1.5"/>
  <rect x="194" y="264" width="32" height="38" rx="4" fill="{accent}" fill-opacity="0.88"/>
  <circle cx="210" cy="224" r="9" fill="#fef08a" fill-opacity="0.9"/>
"""
    if g == "emotional stories":
        return f"""
  <!-- Glowing sky lanterns ascending above calm water -->
  <ellipse cx="210" cy="276" rx="132" ry="12" fill="{accent}" fill-opacity="0.14"/>
  <path d="M188 192 L232 192 L224 236 L196 236 Z" fill="{accent}" fill-opacity="0.45" stroke="{accent}" stroke-width="2"/>
  <ellipse cx="210" cy="192" rx="22" ry="7" fill="{accent}" fill-opacity="0.72"/>
  <circle cx="210" cy="222" r="9" fill="#fef08a"/>
  <path d="M124 148 L148 148 L143 174 L129 174 Z" fill="{accent}" fill-opacity="0.32" stroke="#fbcfe8" stroke-width="1.4"/>
  <path d="M276 132 L298 132 L294 156 L280 156 Z" fill="{accent}" fill-opacity="0.32" stroke="#fbcfe8" stroke-width="1.4"/>
  <line x1="88" y1="274" x2="332" y2="274" stroke="rgba(255,255,255,0.28)" stroke-width="1.4"/>
"""
    if g == "motivational":
        return f"""
  <!-- Radiant sunrise & summit pinnacle -->
  <circle cx="210" cy="176" r="56" fill="{accent}" fill-opacity="0.28"/>
  <polygon points="82,302 210,148 338,302" fill="#06221e" stroke="{accent}" stroke-width="2"/>
  <polygon points="210,148 232,188 210,178 188,188" fill="#ecfdf5" fill-opacity="0.75"/>
  <!-- Soaring phoenix / eagle wings -->
  <path d="M210 132 Q165 102 122 122 Q162 128 210 144 Q258 128 298 122 Q255 102 210 132 Z" fill="{accent}" fill-opacity="0.92"/>
  <line x1="210" y1="92" x2="210" y2="112" stroke="{accent}" stroke-width="2.5" stroke-linecap="round"/>
"""
    if g == "children's stories":
        return f"""
  <!-- Storybook smiling crescent & pastel hot-air balloon -->
  <circle cx="118" cy="146" r="24" fill="#fde047" fill-opacity="0.82"/>
  <circle cx="128" cy="140" r="20" fill="{c2}"/>
  <circle cx="298" cy="128" r="5" fill="#fde047"/>
  <circle cx="322" cy="164" r="4" fill="#fff"/>
  <circle cx="210" cy="178" r="54" fill="{accent}" fill-opacity="0.35" stroke="#fde047" stroke-width="2.5"/>
  <path d="M174 138 Q210 178 194 226 M246 138 Q210 178 226 226 M210 124 V230" fill="none" stroke="rgba(255,255,255,0.45)" stroke-width="2"/>
  <rect x="194" y="242" width="32" height="22" rx="5" fill="#f59e0b" stroke="#fff" stroke-width="1.5"/>
  <line x1="186" y1="224" x2="196" y2="242" stroke="#fff" stroke-width="1.5"/>
  <line x1="234" y1="224" x2="224" y2="242" stroke="#fff" stroke-width="1.5"/>
  <!-- Fluffy cloud -->
  <path d="M78 286 Q90 256 120 264 Q142 246 168 266 Q188 264 192 286 Z" fill="rgba(255,255,255,0.2)"/>
"""
    if g == "suspense":
        return f"""
  <!-- Door ajar with dramatic blade of light & watch ticks -->
  <circle cx="210" cy="190" r="82" fill="none" stroke="{accent}" stroke-opacity="0.28" stroke-width="1.5" stroke-dasharray="2 8"/>
  <rect x="172" y="128" width="76" height="172" fill="#050509" stroke="rgba(255,255,255,0.22)" stroke-width="1.5"/>
  <polygon points="212,128 248,128 248,300 112,300" fill="{accent}" fill-opacity="0.3"/>
  <rect x="172" y="128" width="40" height="172" fill="#090910" stroke="{accent}" stroke-opacity="0.65" stroke-width="1.5"/>
  <circle cx="204" cy="216" r="4" fill="{accent}"/>
"""
    # Supernatural / default mystical fallback
    return f"""
  <!-- Mystic eclipse portal & levitating crystal shards -->
  <circle cx="210" cy="184" r="68" fill="{accent}" fill-opacity="0.16" stroke="{accent}" stroke-width="2"/>
  <circle cx="210" cy="184" r="44" fill="#090617" stroke="#c4b5fd" stroke-width="1.8"/>
  <polygon points="210,122 228,184 210,246 192,184" fill="{accent}" fill-opacity="0.45" stroke="#f8fafc" stroke-width="1.2"/>
  <polygon points="122,162 136,192 122,222 108,192" fill="{accent}" fill-opacity="0.65"/>
  <polygon points="298,162 312,192 298,222 284,192" fill="{accent}" fill-opacity="0.65"/>
  <circle cx="152" cy="130" r="4" fill="{accent}"/>
  <circle cx="272" cy="244" r="4" fill="{accent}"/>
"""


def generate_cover_svg(
    title: str,
    author_name: str,
    genre: str,
    language: str = "en",
    filename_prefix: str = "cover",
) -> str:
    """Create a rich typographic + genre-illustrated SVG cover file on disk and return its public URL path."""
    c1, c2, accent = GENRE_PALETTES.get(genre, ("#111827", "#4c1d95", "#f59e0b"))
    seed_bytes = hashlib.sha256(f"{title}:{author_name}:{genre}".encode("utf-8")).digest()
    orb_x = 150 + (seed_bytes[0] % 120)
    orb_y = 140 + (seed_bytes[1] % 90)

    safe_title = html.escape((title or "Untitled Story")[:64])
    safe_author = html.escape((author_name or "StoryVerse Author")[:40])
    safe_genre = html.escape((genre or "Fiction").upper())
    lang_badge = html.escape(language.upper())

    # Split title into 1-3 readable lines
    words = safe_title.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= 16 or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
        if len(lines) == 3:
            break
    if current and len(lines) < 3:
        lines.append(current)
    if not lines:
        lines = ["StoryVerse"]

    title_tspans = "".join(
        f'<tspan x="44" dy="{0 if idx == 0 else 44}">{line}</tspan>'
        for idx, line in enumerate(lines)
    )
    artwork = _genre_artwork(genre, c1, c2, accent)

    svg = f"""<!-- sv-art-v2 -->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 600" width="420" height="600">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{c1}"/>
      <stop offset="55%" stop-color="{c2}"/>
      <stop offset="100%" stop-color="#090d1a"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="titleScrim" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#090d1a" stop-opacity="0"/>
      <stop offset="45%" stop-color="#090d1a" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="#090d1a" stop-opacity="0.95"/>
    </linearGradient>
  </defs>
  <rect width="420" height="600" rx="22" fill="url(#bg)"/>
  <circle cx="{orb_x}" cy="{orb_y}" r="185" fill="url(#glow)"/>
  <g id="genreArt">
{artwork}
  </g>
  <rect x="0" y="290" width="420" height="310" rx="22" fill="url(#titleScrim)"/>
  <rect x="28" y="28" width="364" height="544" rx="16" fill="none" stroke="rgba(255,255,255,0.18)" stroke-width="1"/>
  <rect x="44" y="48" width="154" height="28" rx="14" fill="rgba(15,23,42,0.72)" stroke="{accent}" stroke-opacity="0.65"/>
  <text x="121" y="66" text-anchor="middle" fill="{accent}" font-family="system-ui, -apple-system, sans-serif" font-size="11" font-weight="700" letter-spacing="1.4">{safe_genre}</text>
  <rect x="332" y="48" width="44" height="28" rx="14" fill="rgba(15,23,42,0.72)" stroke="rgba(255,255,255,0.2)"/>
  <text x="354" y="66" text-anchor="middle" fill="#f8fafc" font-family="system-ui, -apple-system, sans-serif" font-size="11" font-weight="700">{lang_badge}</text>
  <path d="M44 334 H128" stroke="{accent}" stroke-width="3" stroke-linecap="round"/>
  <text x="44" y="378" fill="#ffffff" font-family="Georgia, 'Times New Roman', serif" font-size="33" font-weight="700">{title_tspans}</text>
  <text x="44" y="528" fill="rgba(248,250,252,0.74)" font-family="system-ui, -apple-system, sans-serif" font-size="12" letter-spacing="1.2">WRITTEN BY</text>
  <text x="44" y="552" fill="#ffffff" font-family="system-ui, -apple-system, sans-serif" font-size="17" font-weight="600">{safe_author}</text>
</svg>
"""
    filename = f"{filename_prefix}_{uuid.uuid4().hex[:10]}.svg"
    target = COVERS_DIR / filename
    target.write_text(svg, encoding="utf-8")
    return f"/storage/covers/{filename}"


ALLOWED_STORY_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_PIL_STORY_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_STORY_IMAGE_BYTES = 8 * 1024 * 1024


def save_story_image(raw_bytes: bytes, original_name: str, max_bytes: int = MAX_STORY_IMAGE_BYTES) -> dict[str, Any]:
    """Validate (JPG/JPEG/PNG/WebP & size), strip EXIF orientation/metadata, and store a story image safely."""
    if not raw_bytes or len(raw_bytes) > max_bytes:
        raise ValueError("Image must be non-empty and under 8 MB.")

    suffix = Path(original_name or "image.png").suffix.lower()
    if suffix not in ALLOWED_STORY_IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image format. Please upload JPG, JPEG, PNG, or WebP.")

    try:
        image = Image.open(io.BytesIO(raw_bytes))
        fmt = (image.format or "").upper()
        if fmt not in ALLOWED_PIL_STORY_FORMATS:
            raise ValueError("Invalid image file format. Supported formats: JPG, JPEG, PNG, WebP.")
        image.verify()
        image = Image.open(io.BytesIO(raw_bytes))
        image = ImageOps.exif_transpose(image)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Invalid or corrupted image file.") from exc

    image.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.mode else "RGB")

    out_name = f"img_{uuid.uuid4().hex[:14]}.webp"
    out_path = STORY_IMAGES_DIR / out_name
    image.save(out_path, format="WEBP", quality=88)
    w, h = image.size
    return {
        "image_url": f"/storage/story_images/{out_name}",
        "width": w,
        "height": h,
        "mime_type": "image/webp",
        "file_size": out_path.stat().st_size,
    }


def save_uploaded_image(raw_bytes: bytes, original_name: str, kind: str = "covers") -> str:
    """Validate, optionally optimize, and save an uploaded image under storage/covers or storage/avatars."""
    if not raw_bytes or len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Image must be non-empty and under 5 MB.")

    suffix = Path(original_name or "upload.png").suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image format. Please upload PNG, JPG, WEBP, or GIF.")

    target_dir = AVATARS_DIR if kind == "avatars" else COVERS_DIR
    try:
        image = Image.open(io.BytesIO(raw_bytes))
        image.verify()
        image = Image.open(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise ValueError("Invalid or corrupted image file.") from exc

    max_size = (512, 512) if kind == "avatars" else (900, 1280)
    image.thumbnail(max_size, Image.Resampling.LANCZOS)

    out_name = f"{kind[:-1]}_{uuid.uuid4().hex[:12]}.webp"
    out_path = target_dir / out_name
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.mode else "RGB")
    image.save(out_path, format="WEBP", quality=88)
    return f"/storage/{kind}/{out_name}"
