"""Tests for per-edit-mode customization, custom edit mode presets, and FFmpeg renderer wiring."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from apps.creator_article import final_video
from apps.creator_facebook.facebook_pipeline import config as fb_config
from apps.creator_facebook.facebook_pipeline import render_stage as fb_render_stage
from apps.creator_facebook.facebook_pipeline.source_config import normalize_edit_mode
from shared.core.video.edit_mode_config import (
    BUILTIN_EDIT_MODE_DEFAULTS,
    resolve_effective_edit_mode,
    sanitize_edit_mode_config_payload,
)


class EditModeConfigResolutionTests(unittest.TestCase):
    def test_all_seven_builtin_modes_have_defaults_and_no_override_by_default(self):
        self.assertEqual(len(BUILTIN_EDIT_MODE_DEFAULTS), 7)
        for mode_id, expected in BUILTIN_EDIT_MODE_DEFAULTS.items():
            resolved = resolve_effective_edit_mode("TestChannel", mode_id, raw_config={})
            self.assertEqual(resolved["mode_id"], mode_id)
            self.assertEqual(resolved["base_mode"], mode_id)
            self.assertFalse(resolved["is_custom"])
            self.assertFalse(resolved["has_override"])
            for key, val in expected.items():
                self.assertEqual(resolved[key], val, f"{mode_id}.{key}")

    def test_per_mode_overrides_are_independent_between_modes(self):
        raw_cfg = {
            "text_y1": 0.73,
            "text_size": 50,
            "sub_color": "#00ffff",
            "edit_mode_overrides": {
                "full_ai_voiceover": {
                    "body_subtitle_enabled": True,
                    "bgm_enabled": False,
                    "voice_speed": 1.12,
                    "text_y1": 0.62,
                    "text_size": 58,
                    "sub_color": "#ffff00",
                },
                "hook_then_original": {
                    "delogo_enabled": False,
                    "text_y1": 0.80,
                    "text_color": "#ffdd00",
                },
            },
        }

        full_ai = resolve_effective_edit_mode("ChA", "full_ai_voiceover", raw_config=raw_cfg)
        hook_orig = resolve_effective_edit_mode("ChA", "hook_then_original", raw_config=raw_cfg)
        article = resolve_effective_edit_mode("ChA", "article_news", raw_config=raw_cfg)

        self.assertTrue(full_ai["has_override"])
        self.assertTrue(full_ai["body_subtitle_enabled"])
        self.assertFalse(full_ai["bgm_enabled"])
        self.assertEqual(full_ai["voice_speed"], 1.12)
        self.assertEqual(full_ai["text_y1"], 0.62)
        self.assertEqual(full_ai["sub_color"], "#ffff00")

        self.assertTrue(hook_orig["has_override"])
        self.assertFalse(hook_orig["delogo_enabled"])
        self.assertEqual(hook_orig["text_y1"], 0.80)
        self.assertEqual(hook_orig["text_color"], "#ffdd00")
        self.assertFalse(hook_orig["body_subtitle_enabled"])

        # Untouched mode still uses flat channel defaults
        self.assertFalse(article["has_override"])
        self.assertEqual(article["text_y1"], 0.73)
        self.assertEqual(article["text_size"], 50)
        self.assertEqual(article["sub_color"], "#00ffff")

    def test_custom_edit_mode_resolution_and_sanitization(self):
        payload = {
            "voice_speed": 1.05,
            "edit_mode_overrides": {
                "full_ai_voiceover": {
                    "body_subtitle_enabled": True,
                    "voice_speed": 9.99,  # out of range -> fallback 1.03
                    "unknown_junk": "ignored",
                }
            },
            "custom_edit_modes": [
                {
                    "id": "Tin Nóng Karaoke",
                    "name": "Tin Nóng Karaoke",
                    "base_mode": "intro_frame_body_clean_ai_voice",
                    "summary": "Thân sạch chạy phụ đề vàng",
                    "accent_color": "#7c3aed",
                    "overrides": {
                        "body_subtitle_enabled": True,
                        "body_logo_enabled": False,
                        "voice_speed": 1.15,
                        "sub_highlight_color": "#ff3366",
                    },
                },
                {
                    "id": "bad_empty_name",
                    "name": "   ",
                    "base_mode": "full_ai_voiceover",
                },
            ],
        }

        sanitized = sanitize_edit_mode_config_payload(payload)
        self.assertEqual(len(sanitized["custom_edit_modes"]), 1)
        custom = sanitized["custom_edit_modes"][0]
        self.assertTrue(custom["id"].startswith("custom_"))
        self.assertEqual(sanitized["edit_mode_overrides"]["full_ai_voiceover"]["voice_speed"], 1.03)
        self.assertNotIn("unknown_junk", sanitized["edit_mode_overrides"]["full_ai_voiceover"])

        resolved = resolve_effective_edit_mode("ChB", custom["id"], raw_config=sanitized)
        self.assertTrue(resolved["is_custom"])
        self.assertTrue(resolved["has_override"])
        self.assertEqual(resolved["base_mode"], "intro_frame_body_clean_ai_voice")
        self.assertFalse(resolved["body_frame_enabled"])
        self.assertTrue(resolved["body_subtitle_enabled"])
        self.assertFalse(resolved["body_logo_enabled"])
        self.assertEqual(resolved["voice_speed"], 1.15)
        self.assertEqual(resolved["sub_highlight_color"], "#ff3366")

        # source_config also accepts custom_* mode IDs cleanly
        self.assertEqual(normalize_edit_mode(custom["id"], "group"), custom["id"])


class FacebookRendererWiringTests(unittest.TestCase):
    def test_resolve_text_settings_applies_per_mode_typography(self):
        fake_cfg = {
            "text_y1": 0.73,
            "text_size": 45,
            "edit_mode_overrides": {
                "hook_then_original": {
                    "text_y1": 0.61,
                    "text_size": 60,
                    "text_color": "#ffeb3b",
                }
            },
        }
        with patch.object(fb_config, "load_channel_text_config", return_value=fake_cfg):
            res_hook = fb_config.resolve_text_settings(
                {"edit_mode": "hook_then_original"}, "ChFB"
            )
            res_full = fb_config.resolve_text_settings(
                {"edit_mode": "full_ai_voiceover"}, "ChFB"
            )
        self.assertEqual(res_hook["text_y1"], 0.61)
        self.assertEqual(res_hook["text_size"], 60)
        self.assertEqual(res_hook["text_color"], "#ffeb3b")
        self.assertEqual(res_full["text_y1"], 0.73)
        self.assertEqual(res_full["text_size"], 45)

    def test_synthesize_fb_voices_honors_custom_voice_speed(self):
        tts_calls = []

        def fake_tts(**kwargs):
            tts_calls.append(kwargs)
            p = os.path.join(kwargs["save_dir"], kwargs["filename"])
            with open(p, "wb") as fh:
                fh.write(b"wav")
            return p

        lifecycle = MagicMock()
        with tempfile.TemporaryDirectory() as tmpdir:
            with (
                patch.object(fb_render_stage, "create_voice_full_pipeline", side_effect=fake_tts),
                patch.object(fb_render_stage, "probe_audio_duration", return_value=2.0),
            ):
                fb_render_stage.synthesize_fb_voices(
                    lifecycle=lifecycle,
                    ai_result={"tone": "Trung tính"},
                    hook="Hook mẫu",
                    script_voice="Kịch bản mẫu",
                    target_tiktok_id="ChFB",
                    work_dir=tmpdir,
                    job_id="j1",
                    pass_through=False,
                    have_frame=True,
                    title_script=False,
                    intro_frame_clean_ai=False,
                    hook_then_original=False,
                    title_only=False,
                    mode_cfg={
                        "has_override": True,
                        "is_custom": False,
                        "voice_speed": 1.18,
                        "intro_audio": "voice_ai",
                        "body_audio": "voice_ai",
                    },
                )
        self.assertEqual(len(tts_calls), 2)
        self.assertTrue(all(call["speed"] == 1.18 for call in tts_calls))

    def test_dispatch_passes_override_kwargs_only_when_customized(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            final_mp4 = os.path.join(tmpdir, "out.mp4")
            with open(final_mp4, "wb") as fh:
                fh.write(b"mp4")

            fake_qa = SimpleNamespace(passed=True, final_decision="PASS", blocking_errors=[], to_dict=lambda: {"ok": True})
            lifecycle = MagicMock()

            # 1) Untouched mode: no override kwargs injected
            edit_with_frame = MagicMock(return_value={"final_path": final_mp4})
            edit_no_frame = MagicMock(return_value={"final_path": final_mp4})
            with (
                patch.object(fb_render_stage, "run_video_qa", return_value=fake_qa),
                patch.object(fb_render_stage, "apply_source_credit", return_value=final_mp4),
            ):
                fb_render_stage.dispatch_fb_render_and_qa(
                    lifecycle=lifecycle,
                    dl={"path": "/tmp/src.mp4"},
                    video={"url": "https://fb.com/v/1"},
                    source={"source_name": "S1"},
                    ai_result={"beats": []},
                    hook="Hook",
                    script_voice="Script",
                    title="Title",
                    tone="Trung tính",
                    hook_voice_path="/tmp/h.wav",
                    script_voice_path="/tmp/s.wav",
                    work_dir=tmpdir,
                    job_id="j1",
                    target_tiktok_id="ChFB",
                    quality_score=8,
                    pass_through=False,
                    title_script=False,
                    intro_frame_clean_ai=False,
                    have_frame=True,
                    channel_force_frame=False,
                    detected_competitor_frame=False,
                    cv_frame_detected=False,
                    hook_then_original=False,
                    title_only=False,
                    edit_with_frame_fn=edit_with_frame,
                    edit_no_frame_fn=edit_no_frame,
                    mode_cfg={"has_override": False, "is_custom": False},
                )
            self.assertEqual(edit_with_frame.call_count, 1)
            untouched_kwargs = edit_with_frame.call_args.kwargs
            self.assertNotIn("enable_subtitles", untouched_kwargs)
            self.assertNotIn("disable_music", untouched_kwargs)

            # 2) Customized mode: enables subtitles, disables BGM & delogo, hides body title
            edit_with_frame.reset_mock()
            with (
                patch.object(fb_render_stage, "run_video_qa", return_value=fake_qa),
                patch.object(fb_render_stage, "apply_source_credit", return_value=final_mp4),
            ):
                fb_render_stage.dispatch_fb_render_and_qa(
                    lifecycle=lifecycle,
                    dl={"path": "/tmp/src.mp4"},
                    video={"url": "https://fb.com/v/2"},
                    source={"source_name": "S1"},
                    ai_result={"beats": []},
                    hook="Hook",
                    script_voice="Script",
                    title="Title",
                    tone="Trung tính",
                    hook_voice_path="/tmp/h.wav",
                    script_voice_path="/tmp/s.wav",
                    work_dir=tmpdir,
                    job_id="j2",
                    target_tiktok_id="ChFB",
                    quality_score=8,
                    pass_through=False,
                    title_script=False,
                    intro_frame_clean_ai=False,
                    have_frame=True,
                    channel_force_frame=False,
                    detected_competitor_frame=False,
                    cv_frame_detected=False,
                    hook_then_original=False,
                    title_only=False,
                    edit_with_frame_fn=edit_with_frame,
                    edit_no_frame_fn=edit_no_frame,
                    mode_cfg={
                        "mode_id": "full_ai_voiceover",
                        "has_override": True,
                        "is_custom": False,
                        "intro_frame_enabled": True,
                        "intro_title_enabled": True,
                        "body_frame_enabled": True,
                        "body_title_enabled": False,
                        "body_subtitle_enabled": True,
                        "body_logo_enabled": True,
                        "body_audio": "voice_ai",
                        "bgm_enabled": False,
                        "delogo_enabled": False,
                    },
                )
            self.assertEqual(edit_with_frame.call_count, 1)
            kw = edit_with_frame.call_args.kwargs
            self.assertTrue(kw["enable_subtitles"])
            self.assertTrue(kw["disable_music"])
            self.assertFalse(kw["show_body_title"])
            self.assertFalse(kw["enable_delogo"])
            self.assertTrue(kw["enable_logo"])
            self.assertEqual(kw["edit_mode_id"], "full_ai_voiceover")


class ArticleOverlayWiringTests(unittest.TestCase):
    def test_article_overlay_config_honors_article_news_overrides_and_custom_preset(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ch_dir = os.path.join(tmpdir, "assets", "channels", "DemoArt")
            os.makedirs(ch_dir, exist_ok=True)
            for fname in ("frame_intro.png", "frame_content.png", "logo.png"):
                with open(os.path.join(ch_dir, fname), "wb") as fh:
                    fh.write(b"png")

            cfg = {
                "text_y1": 0.73,
                "text_size": 50,
                "default_edit_mode": "custom_art_clean",
                "custom_edit_modes": [
                    {
                        "id": "custom_art_clean",
                        "name": "Báo không khung thân",
                        "base_mode": "article_news",
                        "overrides": {
                            "intro_frame_enabled": True,
                            "body_frame_enabled": False,
                            "body_logo_enabled": False,
                            "body_subtitle_enabled": False,
                            "bgm_enabled": False,
                            "voice_speed": 1.11,
                            "text_y1": 0.64,
                            "text_size": 56,
                            "sub_color": "#ffaa00",
                        },
                    }
                ],
            }
            with open(os.path.join(ch_dir, "config.json"), "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            with patch.object(final_video, "PROJECT_ROOT", tmpdir):
                overlay = final_video.resolve_channel_overlay_config("DemoArt")

            self.assertTrue(overlay["edit_mode_has_override"])
            self.assertEqual(overlay["edit_mode_id"], "custom_art_clean")
            self.assertTrue(overlay["frame_intro_path"].endswith("frame_intro.png"))
            self.assertEqual(overlay["frame_content_path"], "")
            self.assertEqual(overlay["logo_path"], "")
            self.assertFalse(overlay["body_subtitle_enabled"])
            self.assertFalse(overlay["bgm_enabled"])
            self.assertEqual(overlay["voice_speed"], 1.11)
            self.assertEqual(overlay["text_y1"], 0.64)
            self.assertEqual(overlay["text_size"], 56)
            self.assertEqual(overlay["sub_color"], "#ffaa00")


class EditModeApiRoundTripTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from adsup_central_hub.backend.core import auth_service
        from adsup_central_hub.backend.main import app

        self._tmp = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get("HUB_USERS_DB_PATH")
        self._old_secret = os.environ.get("HUB_AUTH_SECRET_PATH")
        os.environ["HUB_USERS_DB_PATH"] = os.path.join(self._tmp.name, "hub_users.json")
        os.environ["HUB_AUTH_SECRET_PATH"] = os.path.join(self._tmp.name, ".hub_auth_secret")
        auth_service.ensure_auth_store()
        self.client = TestClient(app)

    def tearDown(self):
        for key, old in (
            ("HUB_USERS_DB_PATH", self._old_db),
            ("HUB_AUTH_SECRET_PATH", self._old_secret),
        ):
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self._tmp.cleanup()

    def test_save_and_get_channel_config_roundtrip_with_sanitization(self):
        from adsup_central_hub.backend.routers import article as article_router

        login = self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        with (
            patch.object(article_router, "PROJECT_ROOT", self._tmp.name),
            patch.object(article_router, "supabase_client", None),
        ):
            save_resp = self.client.post(
                "/api/article/config/CustomDemoCh",
                headers=headers,
                json={
                    "default_edit_mode": "custom_tin_nong",
                    "voice_speed": 1.08,
                    "edit_mode_overrides": {
                        "full_ai_voiceover": {
                            "body_subtitle_enabled": True,
                            "bgm_enabled": False,
                            "text_y1": 0.66,
                        }
                    },
                    "custom_edit_modes": [
                        {
                            "id": "custom_tin_nong",
                            "name": "Tin Nóng Tự Chế",
                            "base_mode": "hook_then_original",
                            "summary": "Intro 4s + thân sạch chạy phụ đề",
                            "accent_color": "#dc2626",
                            "overrides": {
                                "body_subtitle_enabled": True,
                                "delogo_enabled": False,
                                "voice_speed": 1.14,
                            },
                        }
                    ],
                },
            )
            self.assertEqual(save_resp.status_code, 200, save_resp.text)

            get_resp = self.client.get(
                "/api/article/config/CustomDemoCh",
                headers=headers,
            )
            self.assertEqual(get_resp.status_code, 200, get_resp.text)
            body = get_resp.json()
            self.assertEqual(body["default_edit_mode"], "custom_tin_nong")
            self.assertEqual(body["voice_speed"], 1.08)
            self.assertTrue(body["edit_mode_overrides"]["full_ai_voiceover"]["body_subtitle_enabled"])
            self.assertFalse(body["edit_mode_overrides"]["full_ai_voiceover"]["bgm_enabled"])
            self.assertEqual(len(body["custom_edit_modes"]), 1)
            self.assertEqual(body["custom_edit_modes"][0]["id"], "custom_tin_nong")
            self.assertEqual(body["custom_edit_modes"][0]["overrides"]["voice_speed"], 1.14)

    def test_edit_mode_usage_endpoint_returns_by_tool_and_by_mode(self):
        from adsup_central_hub.backend.routers import article as article_router

        login = self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        fake_tables = {
            "article_sources": [
                {"id": 1, "id_tiktok": "UsageDemo", "category_url": "https://kenh14.vn/doi-song.chn", "is_active": True},
                {"id": 2, "id_tiktok": "UsageDemo", "category_url": "https://vnexpress.net/thoi-su", "is_active": True},
            ],
            "facebook_sources": [
                {"id": 10, "id_tiktok": "UsageDemo", "source_name": "Page Tin Nhanh", "is_active": True},
            ],
            "facebook_group_sources": [
                {"id": 20, "id_tiktok": "UsageDemo", "source_name": "Nhóm Xe 24h", "edit_mode": "hook_then_original", "is_active": True},
            ],
            "accounts": [
                {
                    "tiktok_id": "UsageDemo",
                    "channels": [
                        {"url": "https://tiktok.com/@nguon1", "render_settings": {"edit_mode": "Có Frame Full (Tiktok)"}},
                        {"url": "https://tiktok.com/@nguon2", "render_settings": {"edit_mode": "Frame Intro + Gốc (Giống FB)"}},
                    ],
                }
            ],
        }

        class _FakeTable:
            def __init__(self, rows):
                self._rows = rows

            def select(self, *_a):
                return self

            def execute(self):
                return SimpleNamespace(data=self._rows)

        class _FakeSupabase:
            def table(self, name):
                return _FakeTable(fake_tables.get(name, []))

        with (
            patch.object(article_router, "PROJECT_ROOT", self._tmp.name),
            patch.object(article_router, "supabase_client", _FakeSupabase()),
        ):
            resp = self.client.get("/api/article/edit-mode-usage/UsageDemo", headers=headers)

        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["channel_id"], "UsageDemo")
        tool_counts = {t["tool_id"]: t["count"] for t in data["by_tool"]}
        self.assertEqual(tool_counts["article"], 2)
        self.assertEqual(tool_counts["facebook_page"], 1)
        self.assertEqual(tool_counts["facebook_group"], 1)
        self.assertEqual(tool_counts["tiktok"], 2)
        self.assertIn("article_news", data["by_mode"])
        self.assertIn("full_ai_voiceover", data["by_mode"])
        self.assertIn("hook_then_original", data["by_mode"])
        hook_tools = {entry["tool_id"]: entry["count"] for entry in data["by_mode"]["hook_then_original"]}
        self.assertEqual(hook_tools["facebook_group"], 1)
        self.assertEqual(hook_tools["tiktok"], 1)

    def test_apply_edit_mode_to_specific_sources_and_tools(self):
        from adsup_central_hub.backend.routers import article as article_router
        from apps.creator_article import final_video
        from apps.creator_facebook.facebook_pipeline import config as fb_cfg
        from shared.core.tiktok_pipeline import config as tt_cfg

        login = self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        # Seed a custom mode on channel AssignCh
        ch_dir = os.path.join(self._tmp.name, "assets", "channels", "AssignCh")
        os.makedirs(ch_dir, exist_ok=True)
        seed_cfg = {
            "default_edit_mode": "full_ai_voiceover",
            "custom_edit_modes": [
                {
                    "id": "custom_clean_sub",
                    "name": "Thân Sạch + Sub",
                    "base_mode": "full_ai_voiceover",
                    "overrides": {
                        "body_frame_enabled": False,
                        "body_subtitle_enabled": True,
                        "bgm_enabled": False,
                    },
                }
            ],
        }
        with open(os.path.join(ch_dir, "config.json"), "w", encoding="utf-8") as fh:
            json.dump(seed_cfg, fh)

        fake_tables = {
            "article_sources": [
                {"id": 1, "id_tiktok": "AssignCh", "category_url": "https://kenh14.vn/doi-song.chn", "is_active": True},
            ],
            "facebook_sources": [
                {"id": 10, "id_tiktok": "AssignCh", "source_name": "Page A", "is_active": True},
                {"id": 11, "id_tiktok": "AssignCh", "source_name": "Page B", "is_active": True},
            ],
            "facebook_group_sources": [
                {"id": 20, "id_tiktok": "AssignCh", "source_name": "Group Xe", "edit_mode": "hook_then_original", "is_active": True},
                {"id": 21, "id_tiktok": "AssignCh", "source_name": "Group Tin", "edit_mode": "hook_then_original", "is_active": True},
            ],
            "accounts": [
                {
                    "tiktok_id": "AssignCh",
                    "channels": [
                        {"url": "https://tiktok.com/@src1", "render_settings": {"edit_mode": "Có Frame Full (Tiktok)"}},
                        {"url": "https://tiktok.com/@src2", "render_settings": {"edit_mode": "Có Frame Full (Tiktok)"}},
                    ],
                }
            ],
        }

        class _FakeTable:
            def __init__(self, rows):
                self._rows = rows
                self._pending_update = None
                self._filters = []

            def select(self, *_a):
                return self

            def update(self, payload):
                self._pending_update = dict(payload)
                return self

            def eq(self, col, val):
                self._filters.append((col, val))
                return self

            def execute(self):
                if self._pending_update is not None:
                    updated = []
                    for row in self._rows:
                        if all(row.get(c) == v for c, v in self._filters):
                            row.update(self._pending_update)
                            updated.append(row)
                    return SimpleNamespace(data=updated)
                return SimpleNamespace(data=self._rows)

        class _FakeStorageBucket:
            def upload(self, *_a, **_kw):
                return None

            def update(self, *_a, **_kw):
                return None

        class _FakeStorage:
            def from_(self, _bucket):
                return _FakeStorageBucket()

        class _FakeSupabase:
            storage = _FakeStorage()

            def table(self, name):
                return _FakeTable(fake_tables.get(name, []))

        fake_sb = _FakeSupabase()

        with (
            patch.object(article_router, "PROJECT_ROOT", self._tmp.name),
            patch.object(article_router, "supabase_client", fake_sb),
        ):
            # 1) Apply custom mode ONLY to FB Page #10 (Page #11 must stay full_ai_voiceover)
            r1 = self.client.post(
                "/api/article/apply-edit-mode/AssignCh",
                headers=headers,
                json={"mode_id": "custom_clean_sub", "targets": [{"tool_id": "facebook_page", "source_id": "10"}]},
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            body1 = r1.json()
            fb_page_tool = next(t for t in body1["usage"]["by_tool"] if t["tool_id"] == "facebook_page")
            page_modes = {s["source_id"]: s["mode_id"] for s in fb_page_tool["sources"]}
            self.assertEqual(page_modes["10"], "custom_clean_sub")
            self.assertEqual(page_modes["11"], "full_ai_voiceover")

            # 2) Apply custom mode ONLY to FB Group #20 -> updates Supabase row #20, leaves #21 untouched
            r2 = self.client.post(
                "/api/article/apply-edit-mode/AssignCh",
                headers=headers,
                json={"mode_id": "custom_clean_sub", "targets": [{"tool_id": "facebook_group", "source_id": "20"}]},
            )
            self.assertEqual(r2.status_code, 200, r2.text)
            self.assertEqual(fake_tables["facebook_group_sources"][0]["edit_mode"], "custom_clean_sub")
            self.assertEqual(fake_tables["facebook_group_sources"][1]["edit_mode"], "hook_then_original")

            # 3) Apply hook_then_original ONLY to TikTok source #0 -> updates accounts.channels[0].render_settings
            r3 = self.client.post(
                "/api/article/apply-edit-mode/AssignCh",
                headers=headers,
                json={"mode_id": "hook_then_original", "targets": [{"tool_id": "tiktok", "source_id": "0"}]},
            )
            self.assertEqual(r3.status_code, 200, r3.text)
            ch0_rs = fake_tables["accounts"][0]["channels"][0]["render_settings"]
            ch1_rs = fake_tables["accounts"][0]["channels"][1]["render_settings"]
            self.assertEqual(ch0_rs["studio_edit_mode"], "hook_then_original")
            self.assertEqual(ch0_rs["edit_mode"], "Frame Intro + Gốc (Giống FB)")
            self.assertNotIn("studio_edit_mode", ch1_rs)

            # 4) Apply custom_clean_sub to Article tool and VNE-GO tool
            r4 = self.client.post(
                "/api/article/apply-edit-mode/AssignCh",
                headers=headers,
                json={
                    "mode_id": "custom_clean_sub",
                    "targets": [
                        {"tool_id": "article", "source_id": "all"},
                        {"tool_id": "vnego", "source_id": "all"},
                    ],
                },
            )
            self.assertEqual(r4.status_code, 200, r4.text)
            self.assertEqual(r4.json()["tool_edit_modes"]["article"], "custom_clean_sub")
            self.assertEqual(r4.json()["tool_edit_modes"]["vnego"], "custom_clean_sub")

            # 5) Telegram target is rejected with 400
            r_tele = self.client.post(
                "/api/article/apply-edit-mode/AssignCh",
                headers=headers,
                json={"mode_id": "full_ai_voiceover", "targets": [{"tool_id": "telegram", "source_id": "all"}]},
            )
            self.assertEqual(r_tele.status_code, 400)

            # 6) Saving channel config WITHOUT tool_edit_modes/source_edit_modes preserves existing assignments
            r_save = self.client.post(
                "/api/article/config/AssignCh",
                headers=headers,
                json={"default_edit_mode": "full_ai_voiceover", "custom_edit_modes": seed_cfg["custom_edit_modes"]},
            )
            self.assertEqual(r_save.status_code, 200, r_save.text)

        # 7) Verify real FFmpeg pipeline resolvers honor the saved per-source & per-tool assignments
        with (
            patch.object(fb_cfg, "PROJECT_ROOT", self._tmp.name),
            patch.object(tt_cfg, "WORKSPACE_ROOT", self._tmp.name),
            patch.object(final_video, "PROJECT_ROOT", self._tmp.name),
        ):
            page10 = fb_cfg.resolve_channel_edit_mode(
                {"id": 10, "source_type": "page", "edit_mode": "full_ai_voiceover"}, "AssignCh"
            )
            page11 = fb_cfg.resolve_channel_edit_mode(
                {"id": 11, "source_type": "page", "edit_mode": "full_ai_voiceover"}, "AssignCh"
            )
            vnego = fb_cfg.resolve_channel_edit_mode(
                {"source_type": "vnego", "edit_mode": "intro_frame_body_clean_ai_voice"}, "AssignCh"
            )
            tt0 = tt_cfg.resolve_tiktok_studio_edit_mode("AssignCh", ch0_rs)
            tt1 = tt_cfg.resolve_tiktok_studio_edit_mode("AssignCh", ch1_rs)
            art_cfg = final_video.resolve_channel_overlay_config("AssignCh")

        self.assertEqual(page10["mode_id"], "custom_clean_sub")
        self.assertFalse(page10["body_frame_enabled"])
        self.assertTrue(page10["body_subtitle_enabled"])
        self.assertEqual(page11["mode_id"], "full_ai_voiceover")
        self.assertEqual(vnego["mode_id"], "custom_clean_sub")
        self.assertEqual(tt0["mode_id"], "hook_then_original")
        self.assertEqual(tt1["mode_id"], "full_ai_voiceover")
        self.assertEqual(art_cfg["edit_mode_id"], "custom_clean_sub")
        self.assertEqual(art_cfg["frame_content_path"], "")
        self.assertFalse(art_cfg["bgm_enabled"])

    def test_quick_add_source_for_all_tools_binds_selected_edit_mode(self):
        from adsup_central_hub.backend.routers import article as article_router
        from apps.creator_facebook.facebook_pipeline import source_config as fb_sc

        login = self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        fake_tables = {
            "article_sources": [
                {"id": 1, "id_tiktok": "OtherCh", "category_url": "https://tuoitre.vn/the-gioi.htm", "is_active": True},
            ],
            "facebook_sources": [
                {"id": 2, "id_tiktok": "OtherCh", "source_name": "BeatVN", "source_url": "https://www.facebook.com/beatvn", "is_active": True},
            ],
            "facebook_group_sources": [
                {"id": 3, "id_tiktok": "OtherCh", "source_name": "Otofun", "source_url": "https://www.facebook.com/groups/otofun", "edit_mode": "hook_then_original", "is_active": True},
            ],
            "accounts": [
                {
                    "tiktok_id": "OtherCh",
                    "channels": [
                        {"url": "https://www.tiktok.com/@xe_hay_24h", "render_settings": {"edit_mode": "Có Frame Full (Tiktok)"}},
                    ],
                }
            ],
        }
        next_id = {"val": 100}

        class _FakeTable:
            def __init__(self, rows):
                self._rows = rows
                self._pending_update = None
                self._pending_insert = None
                self._filters = []

            def select(self, *_a):
                return self

            def insert(self, payload):
                self._pending_insert = dict(payload)
                return self

            def update(self, payload):
                self._pending_update = dict(payload)
                return self

            def eq(self, col, val):
                self._filters.append((col, val))
                return self

            def execute(self):
                if self._pending_insert is not None:
                    row = dict(self._pending_insert)
                    if "id" not in row:
                        next_id["val"] += 1
                        row["id"] = next_id["val"]
                    self._rows.append(row)
                    return SimpleNamespace(data=[row])
                if self._pending_update is not None:
                    updated = []
                    for row in self._rows:
                        if all(row.get(c) == v for c, v in self._filters):
                            row.update(self._pending_update)
                            updated.append(row)
                    return SimpleNamespace(data=updated)
                return SimpleNamespace(data=self._rows)

        class _FakeStorageBucket:
            def upload(self, *_a, **_kw):
                return None

            def update(self, *_a, **_kw):
                return None

        class _FakeStorage:
            def from_(self, _bucket):
                return _FakeStorageBucket()

        class _FakeSupabase:
            storage = _FakeStorage()

            def table(self, name):
                return _FakeTable(fake_tables.setdefault(name, []))

        temp_page_map = os.path.join(self._tmp.name, "page_source_channels.json")

        with (
            patch.object(article_router, "PROJECT_ROOT", self._tmp.name),
            patch.object(article_router, "supabase_client", _FakeSupabase()),
            patch.object(fb_sc, "PAGE_CHANNEL_MAP_PATH", fb_sc.Path(temp_page_map)),
        ):
            # 0) Verify existing sources from other channels appear in available_sources for 1-click picking
            usage_init = self.client.get("/api/article/edit-mode-usage/QuickCh", headers=headers)
            self.assertEqual(usage_init.status_code, 200)
            by_tool_init = {t["tool_id"]: t for t in usage_init.json()["by_tool"]}
            self.assertEqual([s["name"] for s in by_tool_init["article"]["available_sources"]], ["tuoitre.vn/the-gioi.htm"])
            self.assertEqual([s["name"] for s in by_tool_init["facebook_page"]["available_sources"]], ["BeatVN"])
            self.assertEqual([s["name"] for s in by_tool_init["facebook_group"]["available_sources"]], ["Otofun"])
            self.assertEqual([s["name"] for s in by_tool_init["tiktok"]["available_sources"]], ["@xe_hay_24h"])

            # 1) Add article source (auto-prepends https://) + apply mode
            r_art = self.client.post(
                "/api/article/quick-add-source/QuickCh",
                headers=headers,
                json={
                    "tool_id": "article",
                    "url": "vnexpress.net/kinh-doanh",
                    "mode_id": "article_news",
                    "apply_current_mode": True,
                },
            )
            self.assertEqual(r_art.status_code, 200, r_art.text)
            self.assertEqual(len(fake_tables["article_sources"]), 2)
            self.assertEqual(fake_tables["article_sources"][1]["category_url"], "https://vnexpress.net/kinh-doanh")

            # Duplicate article URL rejected cleanly
            r_art_dup = self.client.post(
                "/api/article/quick-add-source/QuickCh",
                headers=headers,
                json={"tool_id": "article", "url": "https://vnexpress.net/kinh-doanh"},
            )
            self.assertEqual(r_art_dup.status_code, 400)

            # 2) Pick existing Facebook Page source from available_sources + bind hook_then_original
            r_page = self.client.post(
                "/api/article/quick-add-source/QuickCh",
                headers=headers,
                json={
                    "tool_id": "facebook_page",
                    "url": "https://www.facebook.com/beatvn",
                    "name": "BeatVN",
                    "mode_id": "hook_then_original",
                    "apply_current_mode": True,
                },
            )
            self.assertEqual(r_page.status_code, 200, r_page.text)
            self.assertEqual(len(fake_tables["facebook_sources"]), 2)
            fb_page_tool = next(t for t in r_page.json()["usage"]["by_tool"] if t["tool_id"] == "facebook_page")
            self.assertEqual(fb_page_tool["count"], 1)
            self.assertEqual(fb_page_tool["sources"][0]["mode_id"], "hook_then_original")
            # BeatVN is now attached to QuickCh, so no longer in available_sources!
            self.assertEqual(fb_page_tool["available_sources"], [])

            # Group URL rejected inside Facebook Page card
            r_wrong = self.client.post(
                "/api/article/quick-add-source/QuickCh",
                headers=headers,
                json={"tool_id": "facebook_page", "url": "https://facebook.com/groups/999"},
            )
            self.assertEqual(r_wrong.status_code, 400)

            # 3) Pick existing Facebook Group source + bind full_ai_voiceover
            r_grp = self.client.post(
                "/api/article/quick-add-source/QuickCh",
                headers=headers,
                json={
                    "tool_id": "facebook_group",
                    "url": "https://www.facebook.com/groups/otofun",
                    "name": "Otofun",
                    "mode_id": "full_ai_voiceover",
                    "apply_current_mode": True,
                },
            )
            self.assertEqual(r_grp.status_code, 200, r_grp.text)
            self.assertEqual(len(fake_tables["facebook_group_sources"]), 2)
            self.assertEqual(fake_tables["facebook_group_sources"][1]["edit_mode"], "full_ai_voiceover")

            # 4) Pick existing TikTok Matrix source when QuickCh has NO accounts row yet -> auto-creates account & binds mode!
            r_tt = self.client.post(
                "/api/article/quick-add-source/QuickCh",
                headers=headers,
                json={
                    "tool_id": "tiktok",
                    "url": "https://www.tiktok.com/@xe_hay_24h",
                    "mode_id": "hook_then_original",
                    "apply_current_mode": True,
                },
            )
            self.assertEqual(r_tt.status_code, 200, r_tt.text)
            self.assertEqual(len(fake_tables["accounts"]), 2)
            tt_ch0 = fake_tables["accounts"][1]["channels"][0]
            self.assertEqual(tt_ch0["url"], "https://www.tiktok.com/@xe_hay_24h")
            self.assertEqual(tt_ch0["render_settings"]["studio_edit_mode"], "hook_then_original")
            self.assertEqual(tt_ch0["render_settings"]["edit_mode"], "Frame Intro + Gốc (Giống FB)")
            tt_tool = next(t for t in r_tt.json()["usage"]["by_tool"] if t["tool_id"] == "tiktok")
            self.assertEqual(tt_tool["count"], 1)
            self.assertEqual(tt_tool["sources"][0]["name"], "@xe_hay_24h")
            self.assertEqual(tt_tool["sources"][0]["mode_id"], "hook_then_original")
            self.assertEqual(tt_tool["available_sources"], [])


class TikTokAndArticleFallbackSyncTests(unittest.TestCase):
    def test_article_ffmpeg_get_channel_config_honors_studio_overrides(self):
        from apps.creator_article import article_ffmpeg

        with tempfile.TemporaryDirectory() as tmpdir:
            ch_dir = os.path.join(tmpdir, "assets", "channels", "ArtSyncCh")
            os.makedirs(ch_dir, exist_ok=True)
            for fname in ("frame_intro.png", "frame_content.png", "logo.png"):
                with open(os.path.join(ch_dir, fname), "wb") as fh:
                    fh.write(b"png")

            cfg = {
                "text_y1": 0.73,
                "edit_mode_overrides": {
                    "article_news": {
                        "intro_frame_enabled": True,
                        "body_frame_enabled": False,
                        "body_logo_enabled": False,
                        "body_subtitle_enabled": False,
                        "bgm_enabled": False,
                        "intro_title_enabled": False,
                        "voice_speed": 1.16,
                        "text_y1": 0.58,
                        "sub_margin_v": 900,
                    }
                },
            }
            with open(os.path.join(ch_dir, "config.json"), "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            with (
                patch.object(article_ffmpeg, "PROJECT_ROOT", tmpdir),
                patch.object(article_ffmpeg, "CHANNELS_DIR", os.path.join(tmpdir, "assets", "channels")),
                patch.object(article_ffmpeg, "sync_channel_assets", lambda _ch: None),
            ):
                resolved = article_ffmpeg.get_channel_config("ArtSyncCh")

            self.assertTrue(resolved["edit_mode_has_override"])
            self.assertTrue(resolved["frame_intro_path"].endswith("frame_intro.png"))
            self.assertEqual(resolved["frame_content_path"], "")
            self.assertEqual(resolved["logo_path"], "")
            self.assertFalse(resolved["body_subtitle_enabled"])
            self.assertFalse(resolved["bgm_enabled"])
            self.assertFalse(resolved["intro_title_enabled"])
            self.assertEqual(resolved["voice_speed"], 1.16)
            self.assertEqual(resolved["text_y1"], 0.58)
            self.assertEqual(resolved["sub_margin_v"], 900)

    def test_tiktok_render_settings_syncs_studio_overrides_and_custom_presets(self):
        from shared.core.tiktok_pipeline import config as tt_config

        with tempfile.TemporaryDirectory() as tmpdir:
            ch_dir = os.path.join(tmpdir, "assets", "channels", "TikSyncCh")
            os.makedirs(ch_dir, exist_ok=True)
            cfg = {
                "default_edit_mode": "custom_tt_sub",
                "custom_edit_modes": [
                    {
                        "id": "custom_tt_sub",
                        "name": "TikTok Thân Sạch + Sub",
                        "base_mode": "full_ai_voiceover",
                        "overrides": {
                            "body_frame_enabled": False,
                            "body_subtitle_enabled": True,
                            "bgm_enabled": False,
                            "delogo_enabled": True,
                            "voice_speed": 1.12,
                            "text_y1": 0.62,
                            "text_size": 56,
                            "sub_margin_v": 460,
                            "sub_color": "#00ffcc",
                            "sub_highlight_color": "#ffee00",
                            "text_position_mode": "manual",
                        },
                    }
                ],
            }
            with open(os.path.join(ch_dir, "config.json"), "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            with patch.object(tt_config, "WORKSPACE_ROOT", tmpdir):
                merged, mode_cfg = tt_config.apply_studio_edit_mode_to_tiktok_render_settings(
                    "TikSyncCh", {"edit_mode": "Có Frame Full (Tiktok)"}
                )

            self.assertTrue(mode_cfg["is_custom"])
            self.assertEqual(mode_cfg["voice_speed"], 1.12)
            self.assertEqual(merged["edit_mode"], "Có Frame Full (Tiktok)")
            self.assertTrue(merged["remove_source_watermark"])
            self.assertEqual(merged["text_overlay_settings"]["box_y_start"], 0.62)
            self.assertEqual(merged["text_overlay_settings"]["font_size"], 56)
            self.assertEqual(merged["subtitle_settings"]["margin_v"], 460)
            self.assertEqual(merged["subtitle_settings"]["hex_color"], "#00ffcc")
            self.assertEqual(merged["subtitle_settings"]["highlight_color"], "#ffee00")
            self.assertEqual(merged["_studio_edit_mode"]["body_subtitle_enabled"], True)
            self.assertEqual(merged["_studio_edit_mode"]["bgm_enabled"], False)


if __name__ == "__main__":
    unittest.main()
