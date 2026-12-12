from __future__ import annotations

import json
import math
from typing import Any, Optional

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..database import db_session


def _story_corpus_text(story: dict[str, Any]) -> str:
    tags = story.get("tags") or []
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except Exception:
            tags = [tags]
    return " ".join(
        [
            str(story.get("title") or ""),
            str(story.get("genre") or ""),
            str(story.get("language") or ""),
            str(story.get("author_name") or ""),
            str(story.get("description") or ""),
            " ".join(str(t) for t in tags),
            str(story.get("chapter_excerpt") or ""),
        ]
    ).strip()


def semantic_search_scores(query: str, stories: list[dict[str, Any]]) -> dict[int, float]:
    """Combine word TF-IDF, char_wb TF-IDF (multilingual-friendly), and direct term boosts."""
    q = query.strip()
    if not q or not stories:
        return {s["id"]: 0.0 for s in stories}

    docs = [_story_corpus_text(s) for s in stories]
    scores = {s["id"]: 0.0 for s in stories}

    try:
        word_vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", min_df=1)
        w_matrix = word_vec.fit_transform([q] + docs)
        w_sims = cosine_similarity(w_matrix[0:1], w_matrix[1:]).flatten()
    except Exception:
        w_sims = [0.0] * len(stories)

    try:
        char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1)
        c_matrix = char_vec.fit_transform([q.lower()] + [d.lower() for d in docs])
        c_sims = cosine_similarity(c_matrix[0:1], c_matrix[1:]).flatten()
    except Exception:
        c_sims = [0.0] * len(stories)

    q_lower = q.lower()
    q_tokens = [tok for tok in q_lower.replace(".", " ").replace(",", " ").split() if len(tok) > 2]

    for idx, story in enumerate(stories):
        sid = story["id"]
        title_lower = (story.get("title") or "").lower()
        author_lower = (story.get("author_name") or "").lower()
        genre_lower = (story.get("genre") or "").lower()
        desc_lower = (story.get("description") or "").lower()
        tags_lower = " ".join(str(t).lower() for t in (story.get("tags") or []))

        direct_boost = 0.0
        if q_lower in title_lower:
            direct_boost += 2.5
        if q_lower in author_lower:
            direct_boost += 2.2
        if q_lower in genre_lower:
            direct_boost += 1.6
        if q_lower in desc_lower:
            direct_boost += 1.2

        for tok in q_tokens:
            if tok in title_lower:
                direct_boost += 0.45
            if tok in tags_lower:
                direct_boost += 0.35
            if tok in genre_lower:
                direct_boost += 0.3
            if tok in desc_lower:
                direct_boost += 0.25
            if tok in author_lower:
                direct_boost += 0.35

        combined = float(w_sims[idx]) * 3.0 + float(c_sims[idx]) * 1.4 + direct_boost
        scores[sid] = combined

    return scores


def get_personalized_recommendations(
    user: Optional[dict[str, Any]],
    limit: int = 8,
    genre: Optional[str] = None,
    language: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Rank published stories using user genres, history, likes, bookmarks, follows, ratings, and TF-IDF similarity."""
    with db_session() as conn:
        sql = """
            SELECT s.*, u.display_name AS author_name, u.username AS author_username, u.avatar_url AS author_avatar
            FROM stories s
            JOIN users u ON u.id = s.author_id
            WHERE s.status = 'published'
        """
        params: list[Any] = []
        if genre and genre != "All":
            g_low = genre.strip().lower()
            sql += (
                " AND (LOWER(s.genre) = ? OR (json_valid(s.ai_metadata) AND json_type(s.ai_metadata, '$.secondary_genres') = 'array' "
                "AND EXISTS (SELECT 1 FROM json_each(s.ai_metadata, '$.secondary_genres') je WHERE LOWER(je.value) = ?)))"
            )
            params.extend([g_low, g_low])
        if language and language != "all":
            sql += " AND LOWER(s.language) = ?"
            params.append(language.strip().lower())

        story_rows = conn.execute(sql, params).fetchall()

        if not story_rows:
            return []

        stories = []
        for r in story_rows:
            stories.append(
                {
                    "id": r["id"],
                    "author_id": r["author_id"],
                    "author_name": r["author_name"],
                    "author_username": r["author_username"],
                    "author_avatar": r["author_avatar"],
                    "title": r["title"],
                    "slug": r["slug"],
                    "description": r["description"],
                    "genre": r["genre"],
                    "language": r["language"],
                    "cover_url": r["cover_url"],
                    "tags": json.loads(r["tags"] or "[]"),
                    "status": r["status"],
                    "is_featured": bool(r["is_featured"]),
                    "is_ai_generated": bool(r["is_ai_generated"]),
                    "reading_time_minutes": r["reading_time_minutes"],
                    "views_count": r["views_count"],
                    "likes_count": r["likes_count"],
                    "bookmarks_count": r["bookmarks_count"],
                    "comments_count": r["comments_count"],
                    "avg_rating": round(float(r["avg_rating"] or 0.0), 2),
                    "ratings_count": r["ratings_count"],
                    "published_at": r["published_at"],
                    "created_at": r["created_at"],
                }
            )

        if not user:
            # Cold-start: balance rating quality + popularity + diversity
            scored = []
            for st in stories:
                pop_score = math.log1p(st["views_count"]) * 0.4 + math.log1p(st["likes_count"]) * 0.6
                qual_score = st["avg_rating"] * 0.8 + (0.3 if st["is_featured"] else 0.0)
                st_copy = dict(st)
                st_copy["recommendation_reason"] = f"Top rated in {st['genre']}"
                scored.append((pop_score + qual_score, st_copy))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            out: list[dict[str, Any]] = []
            genre_counts: dict[str, int] = {}
            for _, st_item in scored:
                gkey = st_item["genre"].lower()
                if genre_counts.get(gkey, 0) >= 10:
                    continue
                genre_counts[gkey] = genre_counts.get(gkey, 0) + 1
                out.append(st_item)
                if len(out) >= limit:
                    break
            return out

        uid = user["id"]
        pref_genres = set(g.lower() for g in (user.get("preferred_genres") or []))
        pref_lang = user.get("preferred_language") or "en"

        liked_ids = {r["story_id"] for r in conn.execute("SELECT story_id FROM story_likes WHERE user_id = ?", (uid,)).fetchall()}
        bookmarked_ids = {r["story_id"] for r in conn.execute("SELECT story_id FROM bookmarks WHERE user_id = ?", (uid,)).fetchall()}
        read_rows = conn.execute("SELECT story_id, progress_percent FROM reading_progress WHERE user_id = ?", (uid,)).fetchall()
        read_ids = {r["story_id"] for r in read_rows}
        followed_authors = {r["author_id"] for r in conn.execute("SELECT author_id FROM follows WHERE follower_id = ?", (uid,)).fetchall()}

    interacted_ids = liked_ids | bookmarked_ids | read_ids
    interacted_genres: dict[str, int] = {}
    interacted_texts: list[str] = []
    story_by_id = {s["id"]: s for s in stories}

    for sid in interacted_ids:
        st = story_by_id.get(sid)
        if st:
            interacted_genres[st["genre"].lower()] = interacted_genres.get(st["genre"].lower(), 0) + 1
            interacted_texts.append(_story_corpus_text(st))

    content_sim_map: dict[int, float] = {s["id"]: 0.0 for s in stories}
    if interacted_texts:
        try:
            profile_doc = " ".join(interacted_texts)
            docs = [_story_corpus_text(s) for s in stories]
            vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
            mat = vec.fit_transform([profile_doc] + docs)
            sims = cosine_similarity(mat[0:1], mat[1:]).flatten()
            for idx, st in enumerate(stories):
                content_sim_map[st["id"]] = float(sims[idx])
        except Exception:
            pass

    ranked: list[tuple[float, dict[str, Any]]] = []
    for st in stories:
        sid = st["id"]
        score = 0.0
        reasons: list[str] = []

        g_lower = st["genre"].lower()
        if g_lower in pref_genres:
            score += 2.6
            reasons.append(f"Matches your interest in {st['genre']}")
        if g_lower in interacted_genres:
            score += min(2.4, interacted_genres[g_lower] * 1.1)
            if not reasons:
                reasons.append(f"Because you enjoy {st['genre']}")
        if st["author_id"] in followed_authors:
            score += 3.0
            reasons.insert(0, f"By {st['author_name']}, whom you follow")
        if st["language"] == pref_lang:
            score += 1.2

        sim = content_sim_map.get(sid, 0.0)
        score += sim * 3.5
        if sim > 0.12 and not reasons:
            reasons.append("Similar to stories you liked or read")

        # Popularity + reader feedback boost
        score += math.log1p(st["views_count"]) * 0.25 + math.log1p(st["likes_count"]) * 0.45
        score += st["avg_rating"] * 0.55 + math.log1p(st["ratings_count"]) * 0.2

        # Slightly demote already-completed stories so fresh recommendations surface
        if sid in read_ids and sid not in bookmarked_ids:
            score -= 0.8

        st_copy = dict(st)
        st_copy["recommendation_reason"] = reasons[0] if reasons else f"Popular in {st['genre']}"
        ranked.append((score, st_copy))

    ranked.sort(key=lambda pair: pair[0], reverse=True)
    out: list[dict[str, Any]] = []
    genre_counts: dict[str, int] = {}
    for _, st_item in ranked:
        gkey = st_item["genre"].lower()
        if genre_counts.get(gkey, 0) >= 10:
            continue
        genre_counts[gkey] = genre_counts.get(gkey, 0) + 1
        out.append(st_item)
        if len(out) >= limit:
            break
    return out
