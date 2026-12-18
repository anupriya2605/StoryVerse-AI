from __future__ import annotations

import logging
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from google.genai.errors import ClientError, ServerError


def _make_api_error(cls, code: int, status: str, message: str):
    return cls(code, {"error": {"code": code, "status": status, "message": message}})


class GeminiReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory()
        cls._prev_db = os.environ.get("STORYVERSE_DB_PATH")
        os.environ["STORYVERSE_DB_PATH"] = str(Path(cls._tmp_dir.name) / "test_storyverse.db")

        from backend.app.database import init_db  # noqa: WPS433
        from backend.app.main import app  # noqa: WPS433
        from backend.app.services import ai_engine  # noqa: WPS433

        init_db()
        cls.app = app
        cls.ai_engine = ai_engine

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._prev_db is None:
            os.environ.pop("STORYVERSE_DB_PATH", None)
        else:
            os.environ["STORYVERSE_DB_PATH"] = cls._prev_db
        cls._tmp_dir.cleanup()

    def _gemini_cfg(
        self,
        key: str = "AIzaTestFakeSecretKey1234567890",
        model: str = "gemini-3.5-flash-lite",
        ollama_online: bool = False,
        ollama_models: list[str] | None = None,
        ollama_model: str = "qwen3.5:2b",
    ) -> dict:
        return {
            "configured_provider": "gemini",
            "active_provider": "gemini",
            "ollama_online": ollama_online,
            "ollama_url": "http://127.0.0.1:11434",
            "ollama_model": ollama_model,
            "ollama_models": [] if ollama_models is None else ollama_models,
            "gemini_configured": True,
            "gemini_model": model,
            "openai_configured": False,
            "openai_base_url": "https://api.openai.com/v1",
            "openai_model": "gpt-4o-mini",
            "_secrets": {"gemini_key": key, "openai_key": ""},
        }

    def test_retry_on_503_succeeds_within_3_attempts_with_exponential_backoff(self) -> None:
        attempts = {"count": 0}
        sleeps: list[float] = []

        class FakeModels:
            def generate_content(self, **kwargs):
                attempts["count"] += 1
                if attempts["count"] < 3:
                    raise _make_api_error(ServerError, 503, "UNAVAILABLE", "High demand temporary spike.")
                return SimpleNamespace(text="TITLE: Recovered\nSUMMARY: Back online.\nCONTENT:\nStory text.")

        class FakeClient:
            def __init__(self, api_key: str):
                self.models = FakeModels()

        with (
            patch("google.genai.Client", FakeClient),
            patch.object(self.ai_engine.time, "sleep", side_effect=sleeps.append),
        ):
            out = self.ai_engine._call_gemini("AIzaFakeSecretKey999999999", "gemini-3.5-flash-lite", "sys", "usr")

        self.assertIn("Story text.", out)
        self.assertEqual(attempts["count"], 3)
        self.assertEqual(len(sleeps), 2)
        self.assertGreaterEqual(sleeps[0], 1.5)
        self.assertGreaterEqual(sleeps[1], 3.0)
        self.assertGreater(sleeps[1], sleeps[0])

    def test_retry_on_429_stops_after_3_attempts_and_redacts_secrets(self) -> None:
        attempts = {"count": 0}
        sleeps: list[float] = []
        fake_key = "AIzaSecretUnitTestKeyABC123456789"

        class FakeModels:
            def generate_content(self, **kwargs):
                attempts["count"] += 1
                raise _make_api_error(
                    ClientError,
                    429,
                    "RESOURCE_EXHAUSTED",
                    f"Rate limited on https://example.test?key={fake_key} with Bearer tok_secret_xyz",
                )

        class FakeClient:
            def __init__(self, api_key: str):
                self.models = FakeModels()

        with (
            patch("google.genai.Client", FakeClient),
            patch.object(self.ai_engine.time, "sleep", side_effect=sleeps.append),
            self.assertLogs(self.ai_engine.logger, level=logging.WARNING) as captured_logs,
        ):
            with self.assertRaises(self.ai_engine.AIProviderError) as ctx:
                self.ai_engine._call_gemini(fake_key, "gemini-3.5-flash-lite", "sys", "usr")

        self.assertEqual(attempts["count"], 3)
        self.assertEqual(len(sleeps), 2)
        err_msg = str(ctx.exception)
        self.assertNotIn(fake_key, err_msg)
        self.assertNotIn("tok_secret_xyz", err_msg)
        joined_logs = "\n".join(captured_logs.output)
        self.assertNotIn(fake_key, joined_logs)
        self.assertNotIn("tok_secret_xyz", joined_logs)

    def test_no_retry_on_auth_or_invalid_model_errors(self) -> None:
        cases = [
            (_make_api_error(ClientError, 401, "UNAUTHENTICATED", "API key not valid: AIzaBadSecretKey12345"), "401"),
            (_make_api_error(ClientError, 403, "PERMISSION_DENIED", "Permission denied."), "403"),
            (_make_api_error(ClientError, 404, "NOT_FOUND", "models/bad-model is not found."), "404"),
        ]
        for exc_obj, expected_code in cases:
            attempts = {"count": 0}
            sleeps: list[float] = []

            class FakeModels:
                def generate_content(self, **kwargs):
                    attempts["count"] += 1
                    raise exc_obj

            class FakeClient:
                def __init__(self, api_key: str):
                    self.models = FakeModels()

            with (
                patch("google.genai.Client", FakeClient),
                patch.object(self.ai_engine.time, "sleep", side_effect=sleeps.append),
                self.assertRaises(self.ai_engine.AIProviderError) as ctx,
            ):
                self.ai_engine._call_gemini("AIzaBadSecretKey12345", "bad-model", "sys", "usr")

            self.assertEqual(attempts["count"], 1, f"Should not retry HTTP {expected_code}")
            self.assertEqual(sleeps, [])
            self.assertNotIn("AIzaBadSecretKey12345", str(ctx.exception))

    def test_stream_and_chapter_endpoint_preserve_contract_and_avoid_duplicates(self) -> None:
        from fastapi.testclient import TestClient  # noqa: WPS433

        call_counter = {"n": 0}

        class FakeModels:
            def generate_content(self, **kwargs):
                call_counter["n"] += 1
                # Fail first attempt of blueprint with 503, succeed on retry; then chapter 1 succeeds
                if call_counter["n"] == 1:
                    raise _make_api_error(ServerError, 503, "UNAVAILABLE", "Temporary overload")
                if call_counter["n"] == 2:
                    return SimpleNamespace(
                        text=(
                            '{"title": "Starlit Harbor", "short_description": "A brief sea mystery.", '
                            '"tags": ["mystery"], "main_characters": [{"name": "Nila", "role": "Keeper", "trait": "Brave"}], '
                            '"story_beginning": "Rain hit the pier.", "main_conflict": "Missing beacon.", '
                            '"climax": "Signal restored.", "ending": "Safe dawn.", '
                            '"chapter_outlines": [{"chapter_number": 1, "title": "First Light", "beat": "Beacon flickers."}]}'
                        )
                    )
                return SimpleNamespace(
                    text="TITLE: Signal in the Fog\nSUMMARY: Nila finds the brass dial.\nCONTENT:\nThe harbor lamp flared against the dark tide."
                )

        class FakeClient:
            def __init__(self, api_key: str):
                self.models = FakeModels()

        with (
            patch.object(self.ai_engine, "get_ai_runtime_config", return_value=self._gemini_cfg()),
            patch("google.genai.Client", FakeClient),
            patch.object(self.ai_engine.time, "sleep", return_value=None),
        ):
            events = list(
                self.ai_engine.generate_story_stream(
                    genre="Mystery",
                    language="en",
                    title="",
                    incident="A harbor keeper finds a signal lantern.",
                    description="",
                    num_chapters=1,
                    story_length="short",
                    writing_style="Cinematic & Vivid",
                )
            )

        event_types = [e["event"] for e in events]
        self.assertEqual(event_types.count("blueprint"), 1)
        self.assertEqual(event_types.count("chapter"), 1)
        self.assertEqual(event_types.count("complete"), 1)
        chapter_evt = next(e for e in events if e["event"] == "chapter")
        self.assertEqual(set(chapter_evt["chapter"].keys()), {"chapter_number", "title", "summary", "content"})
        complete_evt = next(e for e in events if e["event"] == "complete")
        self.assertEqual(complete_evt["provider"], "gemini")
        self.assertEqual(complete_evt["model"], "gemini-3.5-flash-lite")

        # Verify /api/ai/writer/chapter returns provider and model alongside chapter without duplicating DB rows
        from backend.app.database import db_session  # noqa: WPS433

        with TestClient(self.app) as client:
            with db_session() as conn:
                before_stories = conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
                before_chapters = conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]

            signup = client.post(
                "/api/auth/signup",
                json={
                    "email": "unitwriter@example.test",
                    "username": "unitwriter",
                    "display_name": "Unit Writer",
                    "password": "UnitPassword123!",
                    "role": "writer",
                    "preferred_language": "en",
                },
            )
            self.assertEqual(signup.status_code, 201)
            tok = signup.json()["access_token"]

            ch_calls = {"n": 0}

            class FakeChapterModels:
                def generate_content(self, **kwargs):
                    ch_calls["n"] += 1
                    if ch_calls["n"] == 1:
                        raise _make_api_error(ServerError, 503, "UNAVAILABLE", "Temporary 503")
                    return SimpleNamespace(
                        text="TITLE: Harbor Echo\nSUMMARY: Nila opens the vault.\nCONTENT:\nSalt spray hissed on the stone steps."
                    )

            class FakeChapterClient:
                def __init__(self, api_key: str):
                    self.models = FakeChapterModels()

            with (
                patch.object(self.ai_engine, "get_ai_runtime_config", return_value=self._gemini_cfg()),
                patch("google.genai.Client", FakeChapterClient),
                patch.object(self.ai_engine.time, "sleep", return_value=None),
            ):
                resp = client.post(
                    "/api/ai/writer/chapter",
                    headers={"Authorization": f"Bearer {tok}"},
                    json={
                        "story_title": "Starlit Harbor",
                        "genre": "Mystery",
                        "language": "en",
                        "writing_style": "Cinematic & Vivid",
                        "story_length": "short",
                        "chapter_number": 2,
                        "previous_summary": "Nila found the brass dial.",
                        "mode": "continue",
                    },
                )

            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["provider"], "gemini")
            self.assertEqual(body["model"], "gemini-3.5-flash-lite")
            self.assertEqual(body["chapter"]["chapter_number"], 2)
            self.assertEqual(body["chapter"]["title"], "Harbor Echo")

            with db_session() as conn:
                after_stories = conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
                after_chapters = conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]
            self.assertEqual(after_stories, before_stories)
            self.assertEqual(after_chapters, before_chapters)

    def test_ai_image_generation_endpoints_and_status_removed(self) -> None:
        from fastapi.testclient import TestClient  # noqa: WPS433

        registered_paths = {getattr(route, "path", "") for route in self.app.routes}
        self.assertNotIn("/api/ai/writer/generate-image", registered_paths)
        self.assertNotIn("/api/ai/writer/analyze-scenes", registered_paths)

        with TestClient(self.app) as client:
            status_resp = client.get("/api/ai/status")
            self.assertEqual(status_resp.status_code, 200)
            self.assertNotIn("image_provider_status", status_resp.json())

            gen_resp = client.post("/api/ai/writer/generate-image", json={"prompt": "test scene"})
            self.assertIn(gen_resp.status_code, (404, 405))

            scenes_resp = client.post("/api/ai/writer/analyze-scenes", json={"chapters": []})
            self.assertIn(scenes_resp.status_code, (404, 405))

    def test_gemini_503_and_429_fall_back_to_ollama_across_all_ai_features(self) -> None:
        from backend.app.services import grammar_service  # noqa: WPS433

        for exc_obj in (
            _make_api_error(ServerError, 503, "UNAVAILABLE", "High demand temporary spike"),
            _make_api_error(ClientError, 429, "RESOURCE_EXHAUSTED", "Rate limit reached"),
        ):
            gemini_attempts = {"count": 0}
            ollama_calls: list[str] = []

            class FailingModels:
                def generate_content(self, **kwargs):
                    gemini_attempts["count"] += 1
                    raise exc_obj

            class FailingClient:
                def __init__(self, api_key: str):
                    self.models = FailingModels()

            def fake_ollama(url, model, system_prompt, user_prompt, json_mode=False, max_tokens=1600, temperature=None):
                ollama_calls.append(model)
                if json_mode and '"blocks"' in user_prompt:
                    return '{"blocks": [{"id": 0, "text": "She went home."}], "summary": "Fixed verb tense."}'
                if json_mode and '"chapter_outlines"' in user_prompt:
                    return (
                        '{"title": "Fallback Lantern", "short_description": "A lighthouse tale.", '
                        '"tags": ["mystery"], "main_characters": [{"name": "Mira", "role": "Keeper", "trait": "Calm"}], '
                        '"story_beginning": "Fog rolled in.", "main_conflict": "Signal dark.", '
                        '"climax": "Lamp lit.", "ending": "Dawn broke.", '
                        '"chapter_outlines": [{"chapter_number": 1, "title": "Fog", "beat": "Mira checks lamp."}]}'
                    )
                if "TITLE:" in user_prompt and "CONTENT:" in user_prompt:
                    return "TITLE: Fog Over the Pier\nSUMMARY: Mira climbs the tower.\nCONTENT:\nThe brass lamp caught the wind."
                return "கலங்கரை விளக்கம் ஒளிர்ந்தது."

            cfg = self._gemini_cfg(ollama_online=True, ollama_models=["qwen3.5:2b", "llama3.2:latest"], ollama_model="qwen3.5:2b")
            with (
                patch.object(self.ai_engine, "get_ai_runtime_config", return_value=cfg),
                patch("google.genai.Client", FailingClient),
                patch.object(self.ai_engine, "_call_ollama", side_effect=fake_ollama),
                patch.object(self.ai_engine.time, "sleep", return_value=None),
            ):
                # 1. Story Writer stream
                events = list(
                    self.ai_engine.generate_story_stream(
                        genre="Mystery",
                        language="en",
                        title="",
                        incident="A lighthouse lantern flickers at dusk.",
                        description="",
                        num_chapters=1,
                        story_length="short",
                        writing_style="Cinematic & Vivid",
                    )
                )
                complete_evt = next(e for e in events if e["event"] == "complete")
                self.assertEqual(complete_evt["provider"], "ollama")
                self.assertEqual(complete_evt["model"], "qwen3.5:2b")

                # 2. Chapter continuation
                ch = self.ai_engine.generate_single_chapter(
                    story_title="Fallback Lantern",
                    genre="Mystery",
                    language="en",
                    writing_style="Cinematic & Vivid",
                    story_length="short",
                    chapter_number=2,
                    mode="continue",
                    provider="gemini",
                    model="gemini-3.5-flash-lite",
                )
                self.assertEqual(ch["provider"], "ollama")
                self.assertEqual(ch["model"], "qwen3.5:2b")

                # 3. Grammar checker
                gr = grammar_service.run_grammar_and_writing_check(content="She go home.", language="en")
                self.assertEqual(gr["provider"], "ollama")
                self.assertEqual(gr["model"], "qwen3.5:2b")
                self.assertEqual(gr["corrected_text"], "She went home.")

                # 4. Translation
                tr = self.ai_engine.translate_text(target_language="ta", text="The lighthouse shone.")
                self.assertEqual(tr["provider"], "ollama")
                self.assertEqual(tr["model"], "qwen3.5:2b")
                self.assertIn("கலங்கரை", tr["output_text"])

            # Story Writer chapter 1 reuses fallen-back ollama provider after blueprint fails over, so 4 Gemini-primary calls * 3 attempts = 12 (blueprint + continue + grammar + translate)
            self.assertEqual(gemini_attempts["count"], 4 * 3)
            self.assertEqual(len(ollama_calls), 5)
            self.assertTrue(all(m == "qwen3.5:2b" for m in ollama_calls))

    def test_auth_error_does_not_fall_back_to_ollama(self) -> None:
        ollama_called = {"flag": False}

        class AuthFailModels:
            def generate_content(self, **kwargs):
                raise _make_api_error(ClientError, 401, "UNAUTHENTICATED", "API key not valid: AIzaBadSecret99999")

        class AuthFailClient:
            def __init__(self, api_key: str):
                self.models = AuthFailModels()

        def fake_ollama(*args, **kwargs):
            ollama_called["flag"] = True
            return "should not run"

        cfg = self._gemini_cfg(key="AIzaBadSecret99999", ollama_online=True, ollama_models=["qwen3.5:2b"])
        with (
            patch.object(self.ai_engine, "get_ai_runtime_config", return_value=cfg),
            patch("google.genai.Client", AuthFailClient),
            patch.object(self.ai_engine, "_call_ollama", side_effect=fake_ollama),
            self.assertRaises(self.ai_engine.AIProviderError) as ctx,
        ):
            self.ai_engine.invoke_llm("sys", "usr")

        self.assertFalse(ollama_called["flag"])
        self.assertNotIn("AIzaBadSecret99999", str(ctx.exception))

    def test_both_gemini_and_ollama_unavailable_returns_friendly_retry_message(self) -> None:
        from fastapi.testclient import TestClient  # noqa: WPS433

        fake_key = "AIzaSecretHiddenKey777777"

        class BusyModels:
            def generate_content(self, **kwargs):
                raise _make_api_error(ServerError, 503, "UNAVAILABLE", f"High demand ?key={fake_key}")

        class BusyClient:
            def __init__(self, api_key: str):
                self.models = BusyModels()

        # Case A: Ollama offline; Case B: Ollama online but zero models installed; Case C: Ollama call fails
        scenarios = [
            (self._gemini_cfg(key=fake_key, ollama_online=False, ollama_models=[]), False),
            (self._gemini_cfg(key=fake_key, ollama_online=True, ollama_models=[]), False),
            (self._gemini_cfg(key=fake_key, ollama_online=True, ollama_models=["qwen3.5:2b"]), True),
        ]

        for cfg, should_call_ollama in scenarios:
            ollama_called = {"flag": False}

            def failing_ollama(*args, **kwargs):
                ollama_called["flag"] = True
                raise self.ai_engine.AIProviderError("Could not connect to local Ollama")

            with (
                patch.object(self.ai_engine, "get_ai_runtime_config", return_value=cfg),
                patch("google.genai.Client", BusyClient),
                patch.object(self.ai_engine, "_call_ollama", side_effect=failing_ollama),
                patch.object(self.ai_engine.time, "sleep", return_value=None),
                self.assertRaises(self.ai_engine.AIProviderError) as ctx,
            ):
                self.ai_engine.invoke_llm("sys", "usr")

            self.assertEqual(ollama_called["flag"], should_call_ollama)
            msg = str(ctx.exception)
            self.assertIn("temporarily busy", msg.lower())
            self.assertIn("retry", msg.lower())
            self.assertNotIn(fake_key, msg)

        # Verify HTTP endpoint returns 503 with friendly message instead of crashing 500
        with TestClient(self.app) as client:
            signup = client.post(
                "/api/auth/signup",
                json={
                    "email": "fallback_err@example.test",
                    "username": "fallback_err_u",
                    "display_name": "Fallback Error Tester",
                    "password": "StrongPassword123!",
                    "role": "writer",
                    "preferred_language": "en",
                },
            )
            self.assertEqual(signup.status_code, 201)
            tok = signup.json()["access_token"]
            with (
                patch.object(self.ai_engine, "get_ai_runtime_config", return_value=scenarios[0][0]),
                patch("google.genai.Client", BusyClient),
                patch.object(self.ai_engine.time, "sleep", return_value=None),
            ):
                resp = client.post(
                    "/api/ai/translate",
                    headers={"Authorization": f"Bearer {tok}"},
                    json={"language": "ta", "genre": "Mystery", "text": "The lantern glowed."},
                )
            self.assertEqual(resp.status_code, 503)
            detail = resp.json().get("detail", "")
            self.assertIn("temporarily busy", detail.lower())
            self.assertIn("retry", detail.lower())
            self.assertNotIn(fake_key, detail)


if __name__ == "__main__":
    unittest.main()
