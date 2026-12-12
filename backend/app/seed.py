from __future__ import annotations

import json
from datetime import timedelta, datetime, timezone

import bcrypt

from .database import db_session, init_db, utc_now
from .seed_catalog import EXTRA_STORIES_CATALOG
from .utils.covers import get_genre_cover_url

GENRES_DATA = [
    ("Romance", "romance", "Love stories of longing, second chances, and tender connections.", "#e11d48", "heart"),
    ("Horror", "horror", "Spine-chilling tales of dread, shadows, and haunted corners.", "#dc2626", "ghost"),
    ("Thriller", "thriller", "High-stakes suspense, relentless chases, and breathless twists.", "#2563eb", "zap"),
    ("Mystery", "mystery", "Clever whodunits, hidden clues, and secrets waiting to surface.", "#7c3aed", "search"),
    ("Fantasy", "fantasy", "Enchanted realms, ancient magic, and epic quests.", "#9333ea", "sparkles"),
    ("Science Fiction", "science-fiction", "Near-future worlds, cosmic voyages, and bold technology.", "#0891b2", "rocket"),
    ("Adventure", "adventure", "Daring journeys across untamed landscapes and sudden perils.", "#d97706", "compass"),
    ("Comedy", "comedy", "Witty banter, joyful mishaps, and heartwarming laughs.", "#eab308", "smile"),
    ("Drama", "drama", "Deep human conflict, family crossroads, and emotional truth.", "#db2777", "theater"),
    ("Crime", "crime", "Noir investigations, heists, and moral gray zones.", "#475569", "shield"),
    ("Historical Fiction", "historical-fiction", "Vivid journeys through bygone eras and forgotten empires.", "#b45309", "landmark"),
    ("Mythology", "mythology", "Timeless legends, divine lore, and cultural epics reimagined.", "#ea580c", "flame"),
    ("Family Stories", "family-stories", "Generational bonds, kitchen-table warmth, and shared roots.", "#0284c7", "home"),
    ("Emotional Stories", "emotional-stories", "Moving portraits of friendship, healing, and quiet courage.", "#ec4899", "feather"),
    ("Motivational", "motivational", "Inspiring journeys of resilience, purpose, and breakthroughs.", "#059669", "sun"),
    ("Children's Stories", "childrens-stories", "Playful wonder, animal friends, and gentle bedtime magic.", "#3b82f6", "star"),
    ("Suspense", "suspense", "Slow-burn tension where every silence hides a motive.", "#4f46e5", "eye"),
    ("Supernatural", "supernatural", "Unexplained phenomena, spirit echoes, and eerie crossroads.", "#14b8a6", "moon"),
]


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _slugify(text: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in text)
    parts = [p for p in cleaned.split("-") if p]
    return "-".join(parts) or "story"


def _refresh_svg_covers(conn) -> None:
    """Replace legacy SVG genre/seed covers with curated real genre photographs without touching custom uploads."""
    rows = conn.execute(
        """
        SELECT s.id, s.genre, s.cover_url
        FROM stories s
        WHERE s.cover_url IS NULL OR s.cover_url = '' OR s.cover_url LIKE '/storage/covers/%.svg'
        """
    ).fetchall()
    from pathlib import Path
    from .config import COVERS_DIR

    for r in rows:
        url = r["cover_url"] or ""
        new_url = get_genre_cover_url(r["genre"])
        conn.execute("UPDATE stories SET cover_url = ? WHERE id = ?", (new_url, r["id"]))
        if url.endswith(".svg"):
            fname = Path(url).name
            existing_file = COVERS_DIR / fname
            if fname and (
                fname.startswith("seed_")
                or fname.startswith("cat_")
                or fname.startswith("story_")
                or fname.startswith("tr_")
                or fname.startswith("v2_")
            ) and existing_file.exists():
                try:
                    existing_file.unlink()
                except Exception:
                    pass


def _sync_multilingual_genre_catalog(conn) -> None:
    """Idempotently ensure every genre x language has distinct rich stories (up to max 10 per genre) & v2 covers."""
    author_rows = conn.execute("SELECT id, username, display_name FROM users").fetchall()
    author_by_user = {r["username"]: r for r in author_rows}
    fallback_author = author_rows[0] if author_rows else None
    if not fallback_author:
        return

    # Clean stale /studio welcome notifications from older seed
    conn.execute(
        """
        UPDATE notifications
        SET link = '/ai-writer',
            message = 'Explore stories in 5 languages, listen with neural voices, or launch AI Writer.'
        WHERE link = '/studio'
        """
    )

    now = datetime.now(timezone.utc)
    for idx, item in enumerate(EXTRA_STORIES_CATALOG):
        genre = item["genre"]
        lang = item["language"]
        tgroup = item.get("translation_group_id", "")
        orig_lang = item.get("original_language", lang)

        chapters = [
            (item["ch1"][0], item["ch1"][1]),
            (item["ch2"][0], item["ch2"][1]),
        ]

        # If this catalog story already exists, ensure linked translation group & richer seeded chapters stay synced
        existing_title = conn.execute("SELECT id, cover_url, translation_group_id FROM stories WHERE title = ?", (item["title"],)).fetchone()
        if existing_title:
            sid = existing_title["id"]
            if tgroup and existing_title["translation_group_id"] != tgroup:
                conn.execute(
                    "UPDATE stories SET translation_group_id = ?, original_language = ? WHERE id = ?",
                    (tgroup, orig_lang, sid),
                )
            cur_cover = existing_title["cover_url"] or ""
            if "/storage/covers/seed_" in cur_cover or "/storage/covers/cat_" in cur_cover or "/storage/covers/v2_" in cur_cover:
                for ch_num, (ch_title, ch_body) in enumerate(chapters, start=1):
                    existing_ch = conn.execute(
                        "SELECT id, LENGTH(content) AS clen FROM chapters WHERE story_id = ? AND chapter_number = ?",
                        (sid, ch_num),
                    ).fetchone()
                    if existing_ch and existing_ch["clen"] < len(ch_body):
                        wc = len(ch_body.split())
                        conn.execute(
                            """
                            UPDATE chapters
                            SET title = ?, content = ?, summary = ?, word_count = ?, reading_time_minutes = ?
                            WHERE id = ?
                            """,
                            (ch_title, ch_body, ch_body[:140] + "...", wc, max(2, round(wc / 160)), existing_ch["id"]),
                        )
            continue

        genre_total = conn.execute(
            "SELECT COUNT(*) FROM stories WHERE LOWER(genre) = LOWER(?) AND status = 'published'",
            (genre,),
        ).fetchone()[0]
        if genre_total >= 10:
            continue

        # Skip non-translation duplicate per (genre, language) unless explicitly part of a translation group
        if not tgroup:
            existing_pair = conn.execute(
                "SELECT id FROM stories WHERE LOWER(genre) = LOWER(?) AND LOWER(language) = LOWER(?) AND status = 'published'",
                (genre, lang),
            ).fetchone()
            if existing_pair:
                continue

        source_story_id = None
        if tgroup and lang != orig_lang:
            orig_row = conn.execute(
                "SELECT id FROM stories WHERE translation_group_id = ? AND LOWER(language) = LOWER(?) LIMIT 1",
                (tgroup, orig_lang),
            ).fetchone()
            if orig_row:
                source_story_id = orig_row["id"]

        author_row = author_by_user.get(item["author"], fallback_author)
        cover_url = get_genre_cover_url(genre)
        pub_dt = (now - timedelta(days=(idx % 12) + 1, hours=idx % 24)).isoformat()
        total_words = sum(len(c[1].split()) for c in chapters)
        read_mins = max(3, round(total_words / 160) + 2)
        slug = f"{_slugify(item['title'])[:44]}-{lang}-{idx+101}"

        cur = conn.execute(
            """
            INSERT INTO stories (
                author_id, title, slug, description, genre, language, cover_url, tags,
                status, is_featured, is_ai_generated, ai_metadata, translation_group_id,
                source_story_id, original_language, reading_time_minutes,
                views_count, likes_count, bookmarks_count, comments_count,
                avg_rating, ratings_count, audio_ready, created_at, updated_at, published_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'published', ?, ?, '{}', ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 1, ?, ?, ?)
            """,
            (
                author_row["id"],
                item["title"],
                slug,
                item["description"],
                genre,
                lang,
                cover_url,
                json.dumps(item["tags"]),
                item.get("featured", 0),
                item.get("ai", 0),
                tgroup or "",
                source_story_id,
                orig_lang,
                read_mins,
                214 + (idx * 73) % 900,
                32 + (idx * 19) % 140,
                8 + (idx * 7) % 40,
                0.0,
                0,
                pub_dt,
                pub_dt,
                pub_dt,
            ),
        )
        sid = cur.lastrowid
        if not tgroup:
            conn.execute("UPDATE stories SET translation_group_id = ? WHERE id = ?", (f"grp-{sid}", sid))
        for ch_num, (ch_title, ch_body) in enumerate(chapters, start=1):
            wc = len(ch_body.split())
            conn.execute(
                """
                INSERT INTO chapters (
                    story_id, chapter_number, title, content, summary,
                    word_count, reading_time_minutes, is_published, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (sid, ch_num, ch_title, ch_body, ch_body[:140] + "...", wc, max(2, round(wc / 160)), pub_dt, pub_dt),
            )

    # Also ensure core seed stories in existing databases have rich multi-paragraph chapters (Ch 1 & Ch 2)
    for item in _get_core_stories_seed():
        row = conn.execute("SELECT id, cover_url FROM stories WHERE title = ?", (item["title"],)).fetchone()
        if not row:
            continue
        cur_cover = row["cover_url"] or ""
        if not ("/storage/covers/seed_" in cur_cover or "/storage/covers/v2_" in cur_cover or "/storage/covers/genres/" in cur_cover):
            continue
        sid = row["id"]
        ts = utc_now()
        for ch_num, (ch_title, ch_body) in enumerate(item["chapters"], start=1):
            wc = len(ch_body.split())
            ex = conn.execute(
                "SELECT id, LENGTH(content) AS clen FROM chapters WHERE story_id = ? AND chapter_number = ?",
                (sid, ch_num),
            ).fetchone()
            if ex is None:
                conn.execute(
                    """
                    INSERT INTO chapters (
                        story_id, chapter_number, title, content, summary,
                        word_count, reading_time_minutes, is_published, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (sid, ch_num, ch_title, ch_body, ch_body[:140] + "...", wc, max(2, round(wc / 175)), ts, ts),
                )
            elif ex["clen"] < len(ch_body):
                conn.execute(
                    """
                    UPDATE chapters
                    SET title = ?, content = ?, summary = ?, word_count = ?, reading_time_minutes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (ch_title, ch_body, ch_body[:140] + "...", wc, max(2, round(wc / 175)), ts, ex["id"]),
                )
        total_words = sum(len(c[1].split()) for c in item["chapters"])
        conn.execute(
            "UPDATE stories SET reading_time_minutes = ? WHERE id = ?",
            (max(2, round(total_words / 180) + len(item["chapters"]) * 2), sid),
        )

    # Link flagship stories cleanly into translation groups if seeded previously
    conn.execute(
        "UPDATE stories SET translation_group_id = 'grp-school-friendship', original_language = 'en', source_story_id = NULL WHERE title = 'Two Umbrellas at Platform Four'"
    )
    conn.execute(
        "UPDATE stories SET translation_group_id = 'grp-tiger-rescue', original_language = 'en', source_story_id = NULL WHERE title = 'Stripes in the Rush Hour'"
    )
    orig_fr = conn.execute("SELECT id FROM stories WHERE translation_group_id = 'grp-school-friendship' AND language = 'en' LIMIT 1").fetchone()
    if orig_fr:
        conn.execute(
            "UPDATE stories SET source_story_id = ? WHERE translation_group_id = 'grp-school-friendship' AND language != 'en'",
            (orig_fr["id"],),
        )
    orig_tg = conn.execute("SELECT id FROM stories WHERE translation_group_id = 'grp-tiger-rescue' AND language = 'en' LIMIT 1").fetchone()
    if orig_tg:
        conn.execute(
            "UPDATE stories SET source_story_id = ? WHERE translation_group_id = 'grp-tiger-rescue' AND language != 'en'",
            (orig_tg["id"],),
        )
    # Also enforce authentic DB rating metrics and clear AI provenance metadata
    _sync_authentic_metrics(conn)
    _refresh_svg_covers(conn)


def _sync_authentic_metrics(conn) -> None:
    """Recompute avg_rating/ratings_count strictly from actual review rows and populate AI source attribution."""
    conn.execute(
        """
        UPDATE stories
        SET ratings_count = (SELECT COUNT(*) FROM reviews r WHERE r.story_id = stories.id),
            avg_rating = COALESCE((SELECT ROUND(AVG(r.rating), 2) FROM reviews r WHERE r.story_id = stories.id), 0.0)
        """
    )
    conn.execute(
        """
        UPDATE stories
        SET ai_metadata = '{"model":"StoryVerse AI Curated Sample","source":"StoryVerse AI Writer"}'
        WHERE is_ai_generated = 1 AND (ai_metadata IS NULL OR TRIM(ai_metadata) IN ('', '{}'))
        """
    )


def _get_core_stories_seed() -> list[dict]:
    return [
            {
                "author": "meera_writes",
                "title": "Two Umbrellas at Platform Four",
                "genre": "Emotional Stories",
                "language": "en",
                "featured": 1,
                "ai": 0,
                "tags": ["friendship", "school", "students", "emotional", "rain", "youth", "coming-of-age"],
                "description": "An emotional friendship story between two high school students—Karthik, a quiet scholarship student afraid of failing physics, and Dev, a transfer student hiding his family's sudden crisis—whose shared evening walks after class change both of their lives forever.",
                "views": 1840,
                "likes": 294,
                "days_ago": 6,
                "chapters": [
                    (
                        "The Broken Cycle Bell",
                        "The October monsoon always arrived in Chennai at precisely three-thirty, just as the final school bell echoed across the courtyard. Karthik stood under the tin awning by the bicycle stand, staring at his soaked shoes and the crumpled physics quiz in his pocket. Beside him, Dev—new to Section B, carrying a faded canvas satchel and an umbrella with one bent rib—held out half of the battered canopy without asking.\n\n'You live near Mylapore Tank, right?' Dev asked, raising his voice above the drumbeat of rain on galvanized sheets. 'My bus stops two streets before yours.'\n\nFor weeks, neither boy spoke much beyond homework notes and bus numbers. Yet every afternoon when thunder rolled over the banyan trees outside their school gates, they fell into step together, sharing one crooked umbrella and discovering how easy silence becomes when someone beside you is carrying an unspoken weight too."
                    ),
                    (
                        "Notes Margin to Margin",
                        "By November, the library corner near the dusty almirah became their unspoken sanctuary. Dev could untangle electromagnetic diagrams in ten minutes flat, while Karthik patiently rewrote Dev's messy literature essays and listened without judgment when Dev admitted his father's small workshop had closed.\n\nOn the eve of the pre-board exams, power flickered out across half the neighborhood. Karthik arrived at Dev's doorstep drenched, holding a rechargeable study lamp and two thermos flasks of hot ginger tea. They sat on the veranda steps under yellow streetlamp mist until midnight, quizzing each other until formulas felt less like walls and more like stepping stones.\n\nYears later, when both stood on different railway platforms with admission letters in hand, Karthik still kept that bent umbrella rib tucked inside his trunk—a quiet reminder that two school friends had once held up the sky for each other."
                    ),
                ],
            },
            {
                "author": "arjun_chronicles",
                "title": "Stripes in the Rush Hour",
                "genre": "Adventure",
                "language": "en",
                "featured": 1,
                "ai": 1,
                "tags": ["tiger", "zoo", "city", "rescue", "adventure", "wildlife", "escape"],
                "description": "When an old iron lock snaps during a morning storm and a Bengal tiger wanders from the botanical zoo into the heart of a bustling metropolis, a junior veterinarian and a traffic constable must guide the terrified beast safely home before panic turns deadly.",
                "ai_metadata": {
                    "incident": "A tiger escaped from a zoo in the middle of a busy city.",
                    "writing_style": "Cinematic & Vivid",
                    "story_length": "Medium",
                    "main_characters": ["Dr. Tara Nair (Junior Zoo Vet)", "Constable Vikram Rao", "Raja (The Bengal Tiger)"],
                    "beginning": "Storm-weakened zoo gate snaps open at 8:40 AM rush hour.",
                    "main_conflict": "Containing urban panic while keeping the disoriented tiger calm amid blaring horns.",
                    "climax": "Luring Raja off a crowded metro overpass using scent trails and gentle voice cues.",
                    "ending": "Safe tranquilization inside an abandoned courtyard and safe return to the sanctuary.",
                },
                "views": 2410,
                "likes": 362,
                "days_ago": 3,
                "chapters": [
                    (
                        "Gate Seven at 8:40 AM",
                        "Nobody expects orange-and-black stripes beside a city flower stall at Tuesday morning rush hour. Dr. Tara Nair was still buckling her helmet inside the zoo clinic when the perimeter radio crackled to life with frantic static: Gate Seven had buckled under a fallen gulmohar branch.\n\nOutside on Station Road, auto-rickshaws skidded to a halt as commuters froze mid-step. Raja, a six-year-old Bengal tiger raised in captivity and suddenly overwhelmed by diesel fumes and neon signboards, trotted swiftly into the pedestrian underpass, his ears pinned back in confusion.\n\nTara grabbed her tranquilizer case and a canvas bag of familiar cedarwood bedding. 'Don't fire,' she shouted into her radio as sirens wailed two blocks away. 'He isn't hunting—he's lost. Give me clear streets and quiet horns!'"
                    ),
                    (
                        "The Overpass Standoff",
                        "By nine-fifteen, Constable Vikram Rao had cleared three intersections with calm hand signals, turning chaos into an eerie, hushed corridor. Raja crouched atop a concrete planter beneath the elevated metro pillar, tail twitching as rain misted his fur.\n\nSlowly, Tara stepped forward alone, dragging the familiar cedar scent cloth across the asphalt. Speaking in the low, rhythmic cadence Raja recognized from feeding hours, she closed the gap ten measured paces at a time. When the dart finally hissed softly through the humid air, Vikram stood ready with rescue nets, catching the giant cat before he could tumble onto the road.\n\nAs the ambulance van pulled back toward the sanctuary gates, applause rippled across balconies three stories high—for the vet who trusted patience over fear, and for a city that chose mercy over panic."
                    ),
                ],
            },
            {
                "author": "meera_writes",
                "title": "மழை நின்ற பின்னும் (Even After the Rain Stops)",
                "genre": "Emotional Stories",
                "language": "ta",
                "featured": 1,
                "ai": 0,
                "tags": ["tamil", "friendship", "family", "chennai", "memories", "emotional"],
                "description": "கடற்கரை நகரத்தின் பழைய புத்தகக் கடையில் சந்திக்கும் இரு நண்பர்களின் வாழ்வையும், மறக்கப்பட்ட கடிதங்களின் வழியே மலரும் நம்பிக்கையையும் சொல்லும் நெகிழ்ச்சியான தமிழ் கதை.",
                "views": 1520,
                "likes": 248,
                "days_ago": 5,
                "chapters": [
                    (
                        "அத்தியாயம் 1: பழைய புத்தகப் பெட்டி",
                        "மெரினா சாலையின் ஓரத்தில் இருந்த சிறிய மரக் கடையில் மழைச்சாரல் ஜன்னல் வழியே உள்ளே விழுந்து கொண்டிருந்தது. அருண் பழைய தமிழ் நாவல்களைத் தூசி தட்டி அடுக்கிக் கொண்டிருந்தபோது, மஞ்சள் நிறக் கடிதம் ஒன்று பக்கங்களுக்கு இடையிலிருந்து நழுவி விழுந்தது.\n\nஅந்தக் கடிதத்தில் 'அன்புள்ள இனியா, நீ மீண்டும் இந்த ஊருக்கு வரும்போது உனக்காக ஒரு பாடல் காத்திருக்கும்' என்ற வரிகள் மங்கிய மையால் எழுதப்பட்டிருந்தன. கடையின் மூலையில் தேநீர் குடித்துக் கொண்டிருந்த இளையராஜா பாட்டி அந்தப் பெயரைக் கேட்டதும் ஒரு கணம் மெளனமானார்.\n\nமழை சற்று ஓயத் தொடங்கிய அந்த மாலையில், இருபது ஆண்டுகள் பழமையான ஒரு நட்பின் சுவடு மீண்டும் உயிர் பெறத் தொடங்கியது."
                    ),
                    (
                        "அத்தியாயம் 2: கடற்கரை விளக்குகள்",
                        "மறுநாள் காலை அருணும் இனியாவும் கலங்கரை விளக்கத்தின் அருகே மீண்டும் சந்தித்தனர். வார்த்தைகள் முதலில் தயங்கினாலும், பழைய பள்ளி நாட்களின் நினைவுகள் காற்றில் கலந்ததும் இருவரின் முகத்திலும் புன்னகை மலர்ந்தது.\n\nவாழ்க்கையின் ஓட்டத்தில் தொலைந்து போன கனவுகளை மீண்டும் கையில் எடுக்கும் துணிச்சல், அந்தச் சந்திப்பின் மூலம் அவர்களுக்குக் கிடைத்தது."
                    ),
                ],
            },
            {
                "author": "arjun_chronicles",
                "title": "कोहरे के पार आखिरी ट्रेन (The Last Train Beyond the Fog)",
                "genre": "Mystery",
                "language": "hi",
                "featured": 1,
                "ai": 1,
                "tags": ["hindi", "mystery", "train", "station", "detective", "suspense"],
                "description": "शिमला की बर्फीली रात में एक बंद पड़े रेलवे स्टेशन पर रुकी आखिरी ट्रेन और उसमें मौजूद एक लापता यात्री के रहस्य की रोमांचक हिंदी कहानी।",
                "ai_metadata": {
                    "incident": "A mountain train makes an unscheduled stop at an abandoned snowed-in station where one passenger's suitcase remains without its owner.",
                    "writing_style": "Atmospheric Mystery",
                    "story_length": "Medium",
                },
                "views": 1930,
                "likes": 311,
                "days_ago": 2,
                "chapters": [
                    (
                        "अध्याय 1: सन्नाटे का प्लेटफॉर्म",
                        "जनवरी की धुंध इतनी घनी थी कि पहाड़ी रेल की पीली रोशनी भी दस कदम आगे जाकर खो जाती थी। रात ग्यारह बजकर चालीस मिनट पर जब इंजन की सीटी अचानक थमी, तो डिब्बे में बैठे यात्री खिड़कियों से बाहर झांकने लगे।\n\nबाहर लकड़ी का एक पुराना बोर्ड हवा में झूल रहा था—'देवदार हॉल्ट'। नक्शे के मुताबिक यह स्टेशन पंद्रह साल पहले बंद हो चुका था। लेकिन सबसे अजीब बात यह थी कि सीट नंबर सात पर रखा चमड़े का नीला बैग वहीं था, जबकि उस पर बैठा यात्री गायब था।\n\nरिटायर्ड पत्रकार राघव ने अपनी टॉर्च जलाई और बर्फ पर बने ताज़ा कदमों के निशानों की ओर देखा, जो सीधे पुराने टिकट घर के बंद दरवाजे तक जाते थे।"
                    ),
                    (
                        "अध्याय 2: घड़ी की टिक-टिक",
                        "टिकट घर के अंदर धूल जमी मेज़ पर एक पीतल की जेब घड़ी अब भी चल रही थी। राघव ने जैसे ही बैग में मिली पुरानी तस्वीर को पलटा, पंद्रह साल पहले हुई एक चोरी और एक निर्दोष स्टेशन मास्टर की सच्चाई सामने आने लगी।\n\nकोहरा छंटने से पहले राघव को तय करना था कि वह सच दुनिया के सामने लाएगा या इस पहाड़ी रात के हवाले कर देगा।"
                    ),
                ],
            },
            {
                "author": "rohan_tales",
                "title": "గోదావరి తీరంలో దీపం (A Lamp on the Banks of Godavari)",
                "genre": "Family Stories",
                "language": "te",
                "featured": 0,
                "ai": 0,
                "tags": ["telugu", "family", "godavari", "village", "heritage", "warmth"],
                "description": "గోదావరి ఒడ్డున ఉన్న ఒక చిన్న ఊరిలో మూడు తరాల జ్ఞాపకాలను కలిపే ఒక పురాతన ఇల్లు, ఆ ఇంటికి తిరిగి వచ్చిన మనవరాలి హృద్యమైన తెలుగు కథ.",
                "views": 1120,
                "likes": 195,
                "days_ago": 8,
                "chapters": [
                    (
                        "అధ్యాయం 1: తులసి కోట దగ్గర",
                        "సంక్రాంతి వెలుతురులో గోదావరి అలలు బంగారు రంగులో మెరుస్తున్నాయి. పదేళ్ల తర్వాత బెంగళూరు నగరం నుండి పల్లెకు తిరిగి వచ్చిన సింధు, చిన్ననాడు తాతయ్య కట్టిన ఆ పెంకుటింటి గుమ్మం ముందు భావోద్వేగంతో నిలబడింది. వరుసగా నాలుగు గదులు, మధ్యలో ఆకాశం కనిపించే మండువా, పెరట్లో కొబ్బరి చెట్లు అన్నీ పాత జ్ఞాపకాలను ఒక్కసారిగా కళ్లముందు నిలిపాయి.\n\nలోపల నుండి నానమ్మ వేయించిన నువ్వుల లడ్డూలు, అరిసెల సువాసన చల్లని గాలిలో తేలివస్తూ ఆమెను ఆత్మీయంగా ఆహ్వానించింది. రాతి అరుగు మీద కూర్చున్న తాతయ్య చేతిలో ఉన్న పాత డైరీలో సింధు చిన్నప్పుడు రాసిన అక్షరాల పేజీ ఇంకా తెరిచే ఉండటం చూసి ఆమె కళ్లు చెమర్చాయి.\n\nనగరంలోని వేగవంతమైన జీవితంలో కోల్పోయిన ప్రశాంతత ఆ తులసి కోట దగ్గరే దాగి ఉందని ఆమెకు అర్థమైంది."
                    ),
                    (
                        "అధ్యాయం 2: మట్టి దీపాల వెలుగు",
                        "సాయంత్రం గోదావరి పాయ దగ్గర మట్టి దీపాలు వదులుతున్నప్పుడు, పాత ఇంటిని అమ్మేయాలన్న కుటుంబ ఆలోచనను సింధు సున్నితంగా మార్చేసింది. తన రిమోట్ టెక్ ఉద్యోగాన్ని ఈ ప్రశాంతమైన గ్రామం నుండే కొనసాగిస్తూ, తాతయ్య జ్ఞాపకాలను కాపాడుతానని ఆమె మాట ఇచ్చింది.\n\nనానమ్మ ఆనందంతో సింధును హత్తుకోగా, ఆ రాత్రి ఇంటి దీపాల వెలుగు గోదావరి నీళ్లలో నక్షత్రాల్లా మెరిసింది."
                    ),
                ],
            },
            {
                "author": "kavya_cosmos",
                "title": "നക്ഷത്രങ്ങളുടെ കാവൽക്കാരൻ (Keeper of the Starlight)",
                "genre": "Science Fiction",
                "language": "ml",
                "featured": 0,
                "ai": 1,
                "tags": ["malayalam", "sci-fi", "space", "kerala", "ai", "future"],
                "description": "2095-ൽ അറബിക്കടലിന് മുകളിൽ ഒഴുകുന്ന ഒരു ഗവേഷണ നിലയത്തിൽ, മറന്നുപോയ ഭൂമിയിലെ ഗാനങ്ങൾ തിരയുന്ന ഒരു യുവ ശാസ്ത്രജ്ഞയുടെയും അവളുടെ എ.ഐ സഹായിയുടെയും മലയാളം സയൻസ് ഫിക്ഷൻ കഥ.",
                "ai_metadata": {
                    "incident": "An orbital archive librarian off the Malabar coast discovers an unindexed human lullaby that unlocks lost climate memories.",
                    "writing_style": "Poetic & Reflective",
                },
                "views": 980,
                "likes": 176,
                "days_ago": 4,
                "chapters": [
                    (
                        "അധ്യായം 1: മേഘങ്ങൾക്കപ്പുറം",
                        "അറബിക്കടലിന് മുപ്പത് കിലോമീറ്റർ ഉയരത്തിൽ സ്ട്രാറ്റോസ്ഫിയറിൽ തൂങ്ങിക്കിടക്കുന്ന 'തരംഗം-4' ഗവേഷണ നിലയത്തിൽ രാത്രികൾക്ക് എപ്പോഴും ആഴമുള്ള നീല നിറമായിരുന്നു. ഭൂമിയുടെ കാലാവസ്ഥാ മാറ്റങ്ങളും നഷ്ടപ്പെട്ട തീരദേശ സംസ്കാരങ്ങളും രേഖപ്പെടുത്തുന്ന ശാസ്ത്രജ്ഞയായ മീര, തന്റെ ഡിജിറ്റൽ സ്ലേറ്റിൽ പഴയ മഴപ്പാട്ടുകളുടെ തരംഗരേഖകൾ സൂക്ഷ്മമായി പരിശോധിക്കുകയായിരുന്നു.\n\nപെട്ടെന്ന് എ.ഐ അസിസ്റ്റന്റായ 'താര' പ്രധാന സ്ക്രീനിൽ ഒരു അജ്ഞാത ശബ്ദരേഖ തെളിച്ചു. നൂറ്റാണ്ടുകൾക്ക് മുമ്പ് മലബാർ തീരത്തെ പഴയൊരു റേഡിയോ ടവറിൽ നിന്ന് അന്തരീക്ഷത്തിലേക്ക് പ്രസരിച്ചിരുന്ന ഒരു താരാട്ടുപാട്ടായിരുന്നു അത്—മഴയുടെ താളവും തെങ്ങിൻതോപ്പുകളിലെ കാറ്റും നിറഞ്ഞ ഒരു അമൂല്യ ഓർമ്മ.\n\nഈ ശബ്ദരേഖയുടെ സ്രോതസ്സ് കണ്ടെത്താൻ മീര സൗരയൂഥ ആർക്കൈവ് ഡാറ്റാബേസ് തുറന്നു."
                    ),
                    (
                        "അധ്യായം 2: ഭൂമിയിലേക്കുള്ള സന്ദേശം",
                        "താരാട്ടുപാട്ടിന്റെ ശബ്ദതരംഗങ്ങളിൽ ഒളിപ്പിച്ചിരുന്ന പഴയ വിത്തുബാങ്കുകളുടെ രഹസ്യ കോഓർഡിനേറ്റുകൾ മീരയും എ.ഐ താരയും ചേർന്ന് വേർതിരിച്ചെടുത്തു. അറബിക്കടലിനടിയിലെ പഴയ ഗവേഷണ കേന്ദ്രത്തിൽ ഇന്നും ജീവനുള്ള പുരാതന നെൽവിത്തുകൾ സൂക്ഷിച്ചിട്ടുണ്ടെന്ന് അതിലൂടെ തെളിഞ്ഞു.\n\nഭൂമിയിലെ കൃഷി പുനരുജ്ജീവിപ്പിക്കാനുള്ള ഈ മഹത്തായ കണ്ടെത്തൽ കൺട്രോൾ സെന്ററിലേക്ക് അയച്ചപ്പോൾ, മേഘങ്ങൾക്ക് മുകളിലുള്ള ആ ചെറിയ നിലയം പ്രത്യാശയുടെ നക്ഷത്രമായി തിളങ്ങി."
                    ),
                ],
            },
            {
                "author": "kavya_cosmos",
                "title": "The Clockwork Lotus of Indraprastha",
                "genre": "Fantasy",
                "language": "en",
                "featured": 1,
                "ai": 1,
                "tags": ["fantasy", "mythology", "clockwork", "magic", "alchemy", "kingdom"],
                "description": "Beneath a floating observatory of brass astrolabes and monsoon-powered gears, an apprentice horologist discovers a lotus mechanism that can rewind a single spoken regret—at the cost of a memory.",
                "ai_metadata": {
                    "incident": "An apprentice discovers an ancient brass lotus in a royal observatory that trades spoken regrets for forgotten memories.",
                    "writing_style": "Mythic Fantasy",
                },
                "views": 1680,
                "likes": 289,
                "days_ago": 1,
                "chapters": [
                    (
                        "The Thirteenth Petal",
                        "Every dawn in the upper floating citadels of Indraprastha began with the serene hum of collected rainwater turning copper astrolabe waterwheels. Apprentice horologist Zoya wiped soot smudges from her spectacles and leaned cautiously over the velvet-lined drawer her master had strictly forbidden anyone to unlatch.\n\nInside rested a palm-sized mechanical lotus forged from pale lunar bronze, each hinged petal delicately inlaid with silver astronomical numerals that glinted smoothly when breathed upon. Watching through frosted glass above, giant monsoon gears cast revolving lattice shadows across the flagstones.\n\nAs Zoya softly whispered the name of her long-vanished twin brother lost in the cloud-storms below, the thirteenth petal clicked open with warm melodic resonance—and a single levitating sphere of starlight rose above her palm."
                    ),
                    (
                        "Price of the Golden Spring",
                        "Warned by ancient observatory inscriptions that every minute turned backward exacted a treasured recollection in exchange, Zoya held her breath as shimmering scenes of twilight courtyards swirled before her eyes. She realized turning back time to undo her brother's flight would erase every moment she spent learning horology—including the friend who helped her survive.\n\nChoosing hope over erasure, Zoya gently closed the thirteenth petal and used the lotus's compass needle instead—illuminating the living sky-dock coordinates where her brother's lost airship still waited safely beyond the monsoon mist."
                    ),
                ],
            },
            {
                "author": "rohan_tales",
                "title": "The Whispering Banyan of Shadow Lane",
                "genre": "Horror",
                "language": "en",
                "featured": 0,
                "ai": 0,
                "tags": ["horror", "supernatural", "haunted", "banyan", "night", "folklore"],
                "description": "Whenever the neighborhood streetlights flicker off after midnight on Shadow Lane, the roots of the ancient banyan tree echo footsteps that belong to no living passerby.",
                "views": 1340,
                "likes": 205,
                "days_ago": 9,
                "chapters": [
                    (
                        "Midnight Roots",
                        "Every lifelong resident along fog-draped Shadow Lane recited two unspoken survival rules to newcomers before unpacking their boxes: never park beneath the crooked eastern banyan after eleven, and never turn around if someone calls your childhood nickname out of motionless garden shadows.\n\nWhen investigative podcast producer Kabir rented the ivy-choked corner bungalow to finish writing his haunted-folklore manuscript, he dismissed both superstitions as charming suburban theatre—until his parabolic field microphone captured steady, deliberate footsteps circling inside the locked garden gate.\n\nPlaying back the raw waveform at 2:14 AM through studio headphones, Kabir froze as three distinct rhythmic knocks answered directly from inside the ancient tree's hollow bark."
                    ),
                    (
                        "Behind the Pale Bark",
                        "Shining his heavy inspection lantern across twisting aerial roots slick with midnight mist, Kabir traced fresh scratch marks along an overgrown brick archway buried beneath five decades of soil. Cold air seeped silently from below like an unsealed cellar.\n\nWhen a shadowy silhouette stepped calmly out beneath the lower boughs clutching a rusted station lamp—and cast zero reflection across puddles at its feet—Kabir abandoned his recorder on the gravel and sprinted down the lane, leaving the ancient banyan humming softly behind locked shutters until dawn."
                    ),
                ],
            },
            {
                "author": "meera_writes",
                "title": "Letters Before the Monsoon",
                "genre": "Romance",
                "language": "en",
                "featured": 0,
                "ai": 0,
                "tags": ["romance", "bookstore", "letters", "coffee", "second-chance", "love"],
                "description": "Two rival bookshop restorers accidentally start trading anonymous margin notes inside rare poetry editions—unaware they argue face-to-face every Tuesday morning.",
                "views": 2190,
                "likes": 398,
                "days_ago": 7,
                "chapters": [
                    (
                        "Margin Note #14",
                        "Nandini disliked precisely two things in life: careless ceramic coffee rings left across rare linen-bound poetry, and Siddharth Menon—the impossibly charming heritage architect next door who kept pitching municipal plans to replace her sleepy courtyard alley with a glass-walled espresso pavilion.\n\nEvery Tuesday morning they traded crisp polite arguments over zoning setbacks across dusty veranda railings, carefully hiding how often both lingered longer than required. What neither suspected was why someone kept leaving warm penciled replies inside a shared library restoration copy of Rabindranath Tagore.\n\nEach Friday evening, Nandini traced clever marginalia in clean architectural lettering debating rain imagery and quiet loyalty."
                    ),
                    (
                        "Under the Bookshop Awning",
                        "When an unexpected June downpour drenched the courtyard mid-restoration, Siddharth hurried under Nandini's torn canvas awning carrying two glasses of hot cardamom masala chai—and instinctively pulled the exact blue Tagore anthology dry from his leather satchel.\n\nSpotting his familiar architectural script along page forty-two, Nandini gasped before bursting into warm, helpless laughter—realizing the sharp rival across her veranda had been writing letters straight to her heart all season long."
                    ),
                ],
            },
            {
                "author": "arjun_chronicles",
                "title": "Code Red at Sector Nine",
                "genre": "Thriller",
                "language": "en",
                "featured": 0,
                "ai": 1,
                "tags": ["thriller", "cyber", "crime", "suspense", "heist", "night"],
                "description": "An audio forensics analyst uncovers an encrypted distress signal hidden inside a live classical concert broadcast—giving her ninety minutes to stop a citywide grid blackout.",
                "ai_metadata": {
                    "incident": "An audio engineer detects an SOS Morse sequence woven beneath a televised symphony.",
                    "writing_style": "Fast-Paced Thriller",
                },
                "views": 1490,
                "likes": 231,
                "days_ago": 2,
                "chapters": [
                    (
                        "Frequency 19.4 kHz",
                        "Most listeners closed their eyes during the soaring adagio when three hundred symphony strings swelled inside National Auditorium. Audio forensics engineer Maya only frowned harder at her spectral waterfall monitor, isolating an unnatural razor-thin 19.4 kilohertz tone pulsing three crisp dots, three dashes, three dots beneath the cello harmonies.\n\nSwitching on automatic harmonic decryption, her screen flashed an emergency coordinates sequence pointing straight toward High-Voltage Substation Nine across the dark river district—alongside a live countdown ticking swiftly beneath sixty minutes.\n\nMinutes after alerting operations chief Vikram, her studio landline went suspiciously dead—someone inside broadcast control didn't want that message traced."
                    ),
                    (
                        "Manual Override",
                        "Dodging blocked expressway traffic along flooded service alleys, Maya reached Sector Nine's perimeter fence moments before lockdown relays engaged. Inside the turbine control room, an inside contractor had spliced a timed firmware spike directly into city hospital backup transformers.\n\nWorking strictly off analog schematics while sirens closed outside, Maya bypassed the sabotaged router and isolated the rogue bus line with nineteen seconds remaining—leaving the metropolis glowing safely under monsoon clouds."
                    ),
                ],
            },
            {
                "author": "kavya_cosmos",
                "title": "Barnaby Bear's Moonlit Picnic",
                "genre": "Children's Stories",
                "language": "en",
                "featured": 0,
                "ai": 1,
                "tags": ["children", "bedtime", "animals", "magic", "kindness", "friendship"],
                "description": "A gentle bedtime adventure about a sleepy bear cub and a curious firefly who bake honey-oat biscuits for every woodland creature who forgot to look at the moon.",
                "ai_metadata": {
                    "incident": "A little bear cub organizes a surprise midnight picnic for forest neighbors.",
                    "writing_style": "Children's Warmth",
                },
                "views": 890,
                "likes": 164,
                "days_ago": 10,
                "chapters": [
                    (
                        "The Silver Blanket",
                        "Barnaby Bear tied his sunny polka-dot apron slightly crookedly around his fuzzy tummy and carefully counted six warm clover-honey biscuits cooling on Grandmother's maple windowsill. Outside his round oak cottage window, Pip the Firefly blinked twice like a friendly pocket lantern floating through blue pine needles.\n\n'Is everyone in Whispering Woods tucked in already?' Barnaby whispered gently into his teacup. 'Not the snowy owls, nor Hazel Hedgehog, nor the little meadow mice who worked all afternoon gathering acorns,' Pip twinkled warmly back, dancing gentle loops in the cool evening breeze.\n\nSo Barnaby folded a soft patchwork quilt into his wicker basket and tip-toed politely down the mossy path."
                    ),
                    (
                        "Stars in the Jam Jar",
                        "Soon enough, a cheerful circle of sleepy woodland friends sat giggling softly atop clover hill, nibbling crunchy biscuits and sipping warm chamomile milk beneath silver starlight. Pip gathered three firefly cousins to illuminate gentle shadow-puppets against smooth pine bark while owls hummed soft velvet lullabies overhead.\n\nWalking back beneath bright starlight after sharing every last crumb, Barnaby realized kindness tasted far sweeter than honey."
                    ),
                ],
            },
            {
                "author": "rohan_tales",
                "title": "Rise of the Dawn Runners",
                "genre": "Motivational",
                "language": "en",
                "featured": 0,
                "ai": 0,
                "tags": ["motivational", "sports", "perseverance", "friendship", "students", "coach"],
                "description": "After an injury sidelines a small-town sprinter, she rallies five overlooked college freshmen to train at 5 AM every morning for the state relay championship.",
                "views": 1245,
                "likes": 218,
                "days_ago": 4,
                "chapters": [
                    (
                        "Five O'Clock Track",
                        "The uneven red cinder track behind Town Municipal College was always freezing before five-thirty sunrise—which was precisely why no varsity recruit ever bothered unlocking the rusting iron gate that early. Former state sprinter Sana adjusted her battered digital stopwatch with chapped fingers while five sleepy, mismatched freshmen jogged clumsily out of curling valley mist.\n\nTwo wore torn canvas sneakers, another struggled with steady breathing past lap two, and nobody believed their ragtag district relay squad could outrun elite academy champions twelve weeks later.\n\n'You don't need carbon-plated shoes to outwork yesterday's clock,' Sana called steadily, clicking lap zero while dawn broke orange behind the stands."
                    ),
                    (
                        "Final Baton",
                        "Week after grueling week through pre-monsoon drizzle and blistering track heat, those early mornings forged quiet grit nobody inside grandstands could measure on paper. Every missed handoff became twenty clean baton drills; every stitch taught calm rhythm under pressure.\n\nAt the roaring state stadium finals, as anchor sprinter Diya blurred across Lane Seven to snag bronze by three hundredths of a second, Sana lifted her crutches triumphantly—celebrating six ordinary students who refused to stay overlooked."
                    ),
                ],
            },
        ]


def seed_database() -> None:
    init_db()
    with db_session() as conn:
        genre_count = conn.execute("SELECT COUNT(*) FROM genres").fetchone()[0]
        if genre_count == 0:
            for idx, (name, slug, desc, color, icon) in enumerate(GENRES_DATA):
                conn.execute(
                    """
                    INSERT INTO genres (name, slug, description, accent_color, icon, is_active, sort_order)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                    """,
                    (name, slug, desc, color, icon, idx + 1),
                )

        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count > 0:
            _sync_multilingual_genre_catalog(conn)
            _sync_authentic_metrics(conn)
            return

        now = datetime.now(timezone.utc)
        users_seed = [
            (
                "admin@storyverse.ai",
                "storyverse_admin",
                "Aria Vance (Admin)",
                "Admin@123",
                "admin",
                "Platform curator and chief editor at StoryVerse AI.",
                "en",
                ["Fantasy", "Mystery", "Emotional Stories"],
                1,
            ),
            (
                "meera@storyverse.ai",
                "meera_writes",
                "Meera Ramanathan",
                "Story@123",
                "author",
                "Bilingual Tamil and English novelist writing about monsoon cities, school friendships, and human resilience.",
                "ta",
                ["Emotional Stories", "Drama", "Romance"],
                1,
            ),
            (
                "arjun@storyverse.ai",
                "arjun_chronicles",
                "Arjun Deshmukh",
                "Story@123",
                "writer",
                "Thriller & Adventure storyteller fascinated by urban chaos, hidden tunnels, and impossible escapes.",
                "hi",
                ["Adventure", "Thriller", "Mystery"],
                1,
            ),
            (
                "kavya@storyverse.ai",
                "kavya_cosmos",
                "Kavya Narayanan",
                "Story@123",
                "content_creator",
                "AI-assisted speculative fiction creator exploring coastal mythology and future science.",
                "ml",
                ["Science Fiction", "Fantasy", "Mythology"],
                1,
            ),
            (
                "rohan@storyverse.ai",
                "rohan_tales",
                "Rohan Reddy",
                "Story@123",
                "author",
                "Telugu & English dramatist crafting family sagas and suspense mysteries.",
                "te",
                ["Family Stories", "Suspense", "Historical Fiction"],
                1,
            ),
            (
                "reader@storyverse.ai",
                "ananya_reads",
                "Ananya Sharma",
                "Story@123",
                "reader",
                "Avid late-night reader across Tamil, Hindi, and English audio stories.",
                "en",
                ["Emotional Stories", "Mystery", "Adventure"],
                0,
            ),
        ]

        user_ids: dict[str, int] = {}
        for idx, (email, username, display_name, pwd, role, bio, lang, prefs, verified) in enumerate(users_seed):
            ts = (now - timedelta(days=30 - idx * 3)).isoformat()
            cur = conn.execute(
                """
                INSERT INTO users (
                    email, username, display_name, password_hash, role, bio,
                    avatar_url, preferred_language, preferred_genres,
                    is_active, is_verified_author, profile_completed, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, 1, ?, 1, ?, ?)
                """,
                (email, username, display_name, _hash_password(pwd), role, bio, lang, json.dumps(prefs), verified, ts, ts),
            )
            user_ids[username] = cur.lastrowid

        stories_seed = _get_core_stories_seed()

        story_ids: list[int] = []
        for idx, item in enumerate(stories_seed):
            author_id = user_ids[item["author"]]
            cover_url = get_genre_cover_url(item["genre"])
            pub_dt = (now - timedelta(days=item["days_ago"], hours=idx)).isoformat()
            total_words = sum(len(c[1].split()) for c in item["chapters"])
            total_read_mins = max(2, round(total_words / 180) + len(item["chapters"]) * 2)
            slug = f"{_slugify(item['title'])[:48]}-{idx + 1}"

            cur = conn.execute(
                """
                INSERT INTO stories (
                    author_id, title, slug, description, genre, language, cover_url, tags,
                    status, is_featured, is_ai_generated, ai_metadata, reading_time_minutes,
                    views_count, likes_count, bookmarks_count, comments_count,
                    avg_rating, ratings_count, audio_ready, created_at, updated_at, published_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'published', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    author_id,
                    item["title"],
                    slug,
                    item["description"],
                    item["genre"],
                    item["language"],
                    cover_url,
                    json.dumps(item["tags"]),
                    item["featured"],
                    item["ai"],
                    json.dumps(item.get("ai_metadata", {})),
                    total_read_mins,
                    item["views"],
                    item["likes"],
                    18 + idx * 4,
                    0,
                    0.0,
                    0,
                    pub_dt,
                    pub_dt,
                    pub_dt,
                ),
            )
            sid = cur.lastrowid
            story_ids.append(sid)

            for ch_idx, (ch_title, ch_body) in enumerate(item["chapters"], start=1):
                wc = len(ch_body.split())
                conn.execute(
                    """
                    INSERT INTO chapters (
                        story_id, chapter_number, title, content, summary,
                        word_count, reading_time_minutes, is_published, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        sid,
                        ch_idx,
                        ch_title,
                        ch_body,
                        ch_body[:140] + "...",
                        wc,
                        max(2, round(wc / 175)),
                        pub_dt,
                        pub_dt,
                    ),
                )

        # Seed a few genuine reviews, comments, bookmarks, reading progress, follows, collections, and notifications
        reader_id = user_ids["ananya_reads"]
        meera_id = user_ids["meera_writes"]
        arjun_id = user_ids["arjun_chronicles"]

        # Collections
        col_cur = conn.execute(
            """
            INSERT INTO collections (author_id, title, description, cover_url, created_at)
            VALUES (?, ?, ?, '', ?)
            """,
            (
                meera_id,
                "Monsoon Heartbeats",
                "Stories set under rain-soaked skies about quiet courage and enduring bonds.",
                utc_now(),
            ),
        )
        col_id = col_cur.lastrowid
        conn.execute(
            "INSERT INTO collection_stories (collection_id, story_id, sort_order) VALUES (?, ?, 1)",
            (col_id, story_ids[0]),
        )
        conn.execute(
            "INSERT INTO collection_stories (collection_id, story_id, sort_order) VALUES (?, ?, 2)",
            (col_id, story_ids[8]),
        )

        # Follow, bookmark, reading progress for demo reader
        conn.execute(
            "INSERT INTO follows (follower_id, author_id, created_at) VALUES (?, ?, ?)",
            (reader_id, meera_id, utc_now()),
        )
        conn.execute(
            "INSERT INTO bookmarks (user_id, story_id, created_at) VALUES (?, ?, ?)",
            (reader_id, story_ids[0], utc_now()),
        )
        conn.execute(
            "INSERT INTO bookmarks (user_id, story_id, created_at) VALUES (?, ?, ?)",
            (reader_id, story_ids[1], utc_now()),
        )
        first_ch = conn.execute(
            "SELECT id FROM chapters WHERE story_id = ? ORDER BY chapter_number LIMIT 1",
            (story_ids[0],),
        ).fetchone()
        if first_ch:
            conn.execute(
                """
                INSERT INTO reading_progress (user_id, story_id, chapter_id, chapter_number, progress_percent, scroll_position, last_read_at)
                VALUES (?, ?, ?, 1, 55.0, 0.55, ?)
                """,
                (reader_id, story_ids[0], first_ch["id"], utc_now()),
            )

        # Reviews & comments on top stories
        sample_reviews = [
            (reader_id, story_ids[0], 5, "Unforgettable school friendship", "The monsoon walks and quiet solidarity between Karthik and Dev felt deeply genuine.", ["Emotional Depth", "Memorable Characters"]),
            (arjun_id, story_ids[0], 5, "Warm & cinematic", "Every detail of the rain and library notebooks brought me right back to school days.", ["Vivid Setting", "Heartfelt"]),
            (reader_id, story_ids[1], 5, "Edge-of-seat rescue!", "Such a compassionate twist on an urban tiger escape—fast pacing without losing heart.", ["Gripping Plot", "Compassionate"]),
            (meera_id, story_ids[3], 5, "Eerie and atmospheric", "Shimla fog and the abandoned station mystery pulled me in from paragraph one.", ["Suspenseful", "Rich Atmosphere"]),
        ]
        for uid, sid, rating, title, text, tags in sample_reviews:
            conn.execute(
                """
                INSERT INTO reviews (user_id, story_id, rating, title, review_text, feedback_tags, helpful_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 3, ?, ?)
                """,
                (uid, sid, rating, title, text, json.dumps(tags), utc_now(), utc_now()),
            )

        sample_comments = [
            (story_ids[0], reader_id, "That moment when Karthik brings the study lamp and ginger tea gave me goosebumps!", 14),
            (story_ids[0], arjun_id, "Beautifully written friendship story—honest and grounded.", 9),
            (story_ids[1], reader_id, "Love how Dr. Tara calmed Raja with cedar scent instead of force.", 18),
        ]
        for sid, uid, content, likes in sample_comments:
            conn.execute(
                """
                INSERT INTO comments (story_id, user_id, content, likes_count, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (sid, uid, content, likes, utc_now()),
            )

        # Initial notification
        conn.execute(
            """
            INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
            VALUES (?, 'system', 'Welcome to StoryVerse AI', 'Explore stories in 5 languages, listen with neural voices, or launch AI Writer.', '/ai-writer', 0, ?)
            """,
            (reader_id, utc_now()),
        )
        conn.execute(
            """
            INSERT INTO notifications (user_id, type, title, message, link, is_read, created_at)
            VALUES (?, 'follow', 'New follower!', 'Ananya Sharma started following your stories.', '/profile', 0, ?)
            """,
            (meera_id, utc_now()),
        )
        _sync_multilingual_genre_catalog(conn)
        _sync_authentic_metrics(conn)
