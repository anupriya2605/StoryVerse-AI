from __future__ import annotations

import asyncio
import importlib.metadata
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class DependencyAndTTSCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory()
        cls._tmp_db_path = Path(cls._tmp_dir.name) / "compat_test.db"
        cls._tmp_audio_dir = Path(cls._tmp_dir.name) / "storage" / "audio"
        cls._tmp_audio_dir.mkdir(parents=True, exist_ok=True)

        cls._prev_db_env = os.environ.get("STORYVERSE_DB_PATH")
        cls._prev_storage_env = os.environ.get("STORYVERSE_STORAGE_DIR")
        os.environ["STORYVERSE_DB_PATH"] = str(cls._tmp_db_path)
        os.environ["STORYVERSE_STORAGE_DIR"] = str(Path(cls._tmp_dir.name) / "storage")

        from backend.app import database  # noqa: WPS433
        from backend.app.main import app  # noqa: WPS433
        from backend.app.routers import audio as audio_router  # noqa: WPS433
        from backend.app.services import tts_service  # noqa: WPS433

        cls.database = database
        cls.app = app
        cls.audio_router = audio_router
        cls.tts_service = tts_service

        cls._prev_db_path = database.DB_PATH
        cls._prev_tts_audio_dir = tts_service.AUDIO_DIR
        cls._prev_router_audio_dir = audio_router.AUDIO_DIR

        database.DB_PATH = cls._tmp_db_path
        tts_service.AUDIO_DIR = cls._tmp_audio_dir
        audio_router.AUDIO_DIR = cls._tmp_audio_dir
        database.init_db()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.database.DB_PATH = cls._prev_db_path
        cls.tts_service.AUDIO_DIR = cls._prev_tts_audio_dir
        cls.audio_router.AUDIO_DIR = cls._prev_router_audio_dir
        if cls._prev_db_env is None:
            os.environ.pop("STORYVERSE_DB_PATH", None)
        else:
            os.environ["STORYVERSE_DB_PATH"] = cls._prev_db_env
        if cls._prev_storage_env is None:
            os.environ.pop("STORYVERSE_STORAGE_DIR", None)
        else:
            os.environ["STORYVERSE_STORAGE_DIR"] = cls._prev_storage_env
        cls._tmp_dir.cleanup()

    def test_requirements_txt_are_all_pinned_and_installed(self) -> None:
        req_path = Path(__file__).resolve().parent.parent / "requirements.txt"
        lines = [line.strip() for line in req_path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.strip().startswith("#")]
        self.assertEqual(len(lines), 14)
        for line in lines:
            match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^\s]+)", line)
            self.assertIsNotNone(match, f"Expected exact == pin in requirements.txt, got: {line}")
            pkg_name, pinned_ver = match.groups()
            self.assertEqual(importlib.metadata.version(pkg_name), pinned_ver)

    def test_linux_edge_tts_failure_skips_windows_sapi_and_hides_internal_errors(self) -> None:
        from fastapi.testclient import TestClient  # noqa: WPS433
        from backend.app.database import db_session, utc_now  # noqa: WPS433

        with db_session() as conn:
            now = utc_now()
            conn.execute(
                """
                INSERT INTO users (email, username, display_name, password_hash, role, bio, avatar_url, preferred_language, preferred_genres, is_active, is_verified_author, profile_completed, created_at, updated_at)
                VALUES ('tts_test@example.test', 'tts_tester', 'TTS Tester', 'hash', 'writer', '', '', 'en', '[]', 1, 0, 1, ?, ?)
                """,
                (now, now),
            )
            uid = conn.execute("SELECT id FROM users WHERE username = 'tts_tester'").fetchone()["id"]
            conn.execute(
                """
                INSERT INTO stories (author_id, title, slug, description, genre, language, cover_url, tags, status, is_featured, is_ai_generated, ai_metadata, reading_time_minutes, created_at, updated_at, published_at)
                VALUES (?, 'Linux TTS Test', 'linux-tts-test', 'Desc', 'Drama', 'en', '', '[]', 'published', 0, 0, '{}', 1, ?, ?, ?)
                """,
                (uid, now, now, now),
            )
            sid = conn.execute("SELECT id FROM stories WHERE slug = 'linux-tts-test'").fetchone()["id"]
            conn.execute(
                """
                INSERT INTO chapters (story_id, chapter_number, title, content, summary, word_count, reading_time_minutes, is_published, created_at, updated_at)
                VALUES (?, 1, 'Ch 1', 'A quiet harbor bell rang twice at dusk.', 'Bell', 9, 1, 1, ?, ?)
                """,
                (sid, now, now),
            )
            cid = conn.execute("SELECT id FROM chapters WHERE story_id = ?", (sid,)).fetchone()["id"]

        async def fail_edge(*args, **kwargs):
            raise RuntimeError("wss://speech.platform.bing.com internal socket secret_token=abc123")

        with (
            patch.object(self.tts_service.sys, "platform", "linux"),
            patch.object(self.tts_service, "_synth_or_load_chunk", side_effect=fail_edge),
            patch.object(self.tts_service, "_windows_sapi_fallback_chunks", side_effect=AssertionError("Must not call Windows SAPI on Linux")),
        ):
            with TestClient(self.app) as client:
                resp = client.post(
                    "/api/audio/synthesize-start",
                    json={"story_id": sid, "chapter_id": cid, "mode": "chapter"},
                )

        self.assertEqual(resp.status_code, 503)
        detail = resp.json()["detail"]
        self.assertIn("temporarily unavailable", detail.lower())
        self.assertNotIn("powershell", detail.lower())
        self.assertNotIn("secret_token", detail)
        self.assertNotIn("bing.com", detail)

    def test_windows_edge_tts_failure_preserves_windows_sapi_fallback(self) -> None:
        async def fail_edge(*args, **kwargs):
            raise RuntimeError("Temporary Edge TTS failure")

        def fake_sapi(chunks, wav_path):
            Path(wav_path).write_bytes(b"RIFFfakewavdata")
            return 2.5, [2.5 for _ in chunks]

        with (
            patch.object(self.tts_service.sys, "platform", "win32"),
            patch.object(self.tts_service, "_synth_or_load_chunk", side_effect=fail_edge),
            patch.object(self.tts_service, "_windows_sapi_fallback_chunks", side_effect=fake_sapi) as mock_sapi,
        ):
            res = asyncio.run(
                self.tts_service.synthesize_full_audio(
                    story_id=999,
                    chapter_id=1,
                    mode="chapter",
                    full_text="Rain fell softly across the courtyard.",
                    language="en",
                )
            )

        self.assertTrue(mock_sapi.called)
        self.assertEqual(res["engine"], "windows-sapi")
        self.assertEqual(res["duration_seconds"], 2.5)
        self.assertTrue(res["audio_url"].startswith("/api/audio/stream/"))

    def test_normal_edge_tts_success_unchanged_on_linux(self) -> None:
        async def ok_edge(text, slots, voice, rate, chunk_path, timings_path):
            return b"\xff\xfb" * 100, 1.2, [{"s": 0.1, "e": 0.4, "sec": "ch_body", "ch": 0, "p": 0, "w": 0}]

        with (
            patch.object(self.tts_service.sys, "platform", "linux"),
            patch.object(self.tts_service, "_synth_or_load_chunk", side_effect=ok_edge),
        ):
            res = asyncio.run(
                self.tts_service.synthesize_full_audio(
                    story_id=998,
                    chapter_id=1,
                    mode="chapter",
                    full_text="Rain fell across the stone harbor.",
                    language="en",
                )
            )

        self.assertEqual(res["engine"], "edge-tts")
        self.assertTrue(res["audio_url"].startswith("/api/audio/stream/"))

    def test_windows_sapi_helper_raises_safe_error_directly_on_linux(self) -> None:
        with (
            patch.object(self.tts_service.sys, "platform", "linux"),
            self.assertRaises(self.tts_service.TTSSynthesisError),
        ):
            self.tts_service._windows_sapi_fallback_chunks(["Hello world."], Path(self._tmp_dir.name) / "x.wav")
