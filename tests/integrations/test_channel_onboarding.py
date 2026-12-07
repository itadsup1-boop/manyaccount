"""Tests for unified multi-source channel onboarding & dynamic routing."""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from adsup_central_hub.backend.services.channel_onboarding import register_channel_bundle
from apps.creator_vnego import channel_router, config as vnego_config


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str):
        self._store = store
        self._table = table
        self._filters: list[tuple[str, object]] = []
        self._op = "select"
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = dict(payload)
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def limit(self, _n):
        return self

    def execute(self):
        rows = self._store.setdefault(self._table, [])
        if self._op == "insert":
            new_row = dict(self._payload)
            new_row.setdefault("id", len(rows) + 1)
            rows.append(new_row)
            return type("Resp", (), {"data": [new_row]})()
        if self._op == "update":
            updated = []
            for row in rows:
                if all(row.get(c) == v for c, v in self._filters):
                    row.update(self._payload)
                    updated.append(dict(row))
            return type("Resp", (), {"data": updated})()
        matched = [
            dict(row)
            for row in rows
            if all(row.get(c) == v for c, v in self._filters)
        ]
        return type("Resp", (), {"data": matched})()


class _FakeSupabase:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {}

    def table(self, name: str):
        return _FakeQuery(self.tables, name)

    @property
    def storage(self):
        class _Bucket:
            def upload(self, *_a, **_kw):
                return None

            def update(self, *_a, **_kw):
                return None

        class _Storage:
            def from_(self, _name):
                return _Bucket()

        return _Storage()


class ChannelOnboardingTests(unittest.TestCase):
    def test_register_channel_bundle_provisions_all_four_sources_and_assets(self):
        tiny_png = (
            "data:image/png;base64,"
            + base64.b64encode(b"\x89PNG\r\n\x1a\nfake-png-bytes").decode("ascii")
        )
        fake_sb = _FakeSupabase()
        vnego_state = {"enabled_channels": ["Adsupnews"]}

        def _load_vnego():
            return dict(vnego_state)

        def _save_vnego(updates):
            vnego_state.update(updates)
            return dict(vnego_state)

        with tempfile.TemporaryDirectory() as tmpdir:
            editorial_path = os.path.join(tmpdir, "config", "channel_editorial_profiles.json")
            routing_path = os.path.join(tmpdir, "config", "channel_routing_rules.json")

            payload = {
                "channel_id": "@congnghe24h",
                "identity": {
                    "email": "tech@adsup.vn",
                    "machine_id": "2",
                    "video_limit_per_run": 4,
                    "hide_chrome": True,
                    "active": True,
                },
                "content_profile": {
                    "channel_name": "Công Nghệ 24h",
                    "topic": "AI, smartphone, chip xử lý và thiết bị số",
                    "audience": "Người yêu công nghệ Việt Nam",
                    "primary_goal": "retention",
                    "custom_instruction": "Luôn nêu thông số chính xác và giá quy đổi.",
                },
                "routing": {
                    "enabled": True,
                    "label": "Công Nghệ 24h",
                    "categories": "công nghệ, số hóa",
                    "strong_keywords": "nvidia, chip ai, smartphone gập",
                    "medium_keywords": "ứng dụng, phần mềm",
                },
                "voice_config": {
                    "Tích cực": "voice-tech-1",
                    "Trung tính": "voice-tech-2",
                    "Cảnh báo": "voice-tech-3",
                    "Đồng cảm": "voice-tech-4",
                },
                "visual_config": {
                    "voice_speed": 1.05,
                    "text_font": "RobotoCondensed-Bold.ttf",
                    "text_size": 58,
                    "frame_intro_name": "tech_intro.png",
                    "frame_content_disabled": True,
                },
                "uploads": {
                    "frame_intro_base64": tiny_png,
                },
                "sources": {
                    "tiktok": {
                        "enabled": True,
                        "limit_per_channel": 3,
                        "urls": "https://www.tiktok.com/@tinhte\nhttps://www.tiktok.com/@vatvo",
                    },
                    "facebook": {
                        "enabled": True,
                        "max_video_age_hours": 48,
                        "delogo": "x=10:y=10:w=100:h=40",
                        "urls": (
                            "https://www.facebook.com/tinhtevn/reels\n"
                            "https://www.facebook.com/groups/congngheviet"
                        ),
                    },
                    "article": {
                        "enabled": True,
                        "video_limit": 4,
                        "urls": "https://vnexpress.net/so-hoa\nhttps://dantri.com.vn/suc-manh-so.htm",
                    },
                    "vnego": {"enabled": True},
                },
            }

            with patch(
                "adsup_central_hub.backend.services.channel_onboarding.save_tiktok_content_profile"
            ):
                res = register_channel_bundle(
                    payload,
                    fake_sb,
                    project_root=tmpdir,
                    editorial_config_path=editorial_path,
                    routing_rules_path=routing_path,
                    vnego_loader=_load_vnego,
                    vnego_saver=_save_vnego,
                )

            self.assertEqual(res["status"], "success")
            self.assertEqual(res["channel_id"], "congnghe24h")
            self.assertTrue(all(st["status"] == "ok" for st in res["steps"]))

            # Verify local assets & frames synced
            ch_dir = Path(tmpdir) / "assets" / "channels" / "congnghe24h"
            self.assertTrue((ch_dir / "config.json").is_file())
            self.assertTrue((ch_dir / "voice_config.json").is_file())
            self.assertTrue((ch_dir / "frame_intro.png").is_file())
            self.assertTrue((Path(tmpdir) / "assets" / "frame" / "tech_intro.png").is_file())
            self.assertTrue((Path(tmpdir) / "shared" / "assets" / "frame" / "tech_intro.png").is_file())

            saved_voice = json.loads((ch_dir / "voice_config.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_voice["Trung tính"], "voice-tech-2")

            saved_ed = json.loads(Path(editorial_path).read_text(encoding="utf-8"))
            self.assertIn("congnghe24h", saved_ed)
            self.assertEqual(saved_ed["congnghe24h"]["content_profile"]["channel_name"], "Công Nghệ 24h")

            saved_rules = json.loads(Path(routing_path).read_text(encoding="utf-8"))
            self.assertIn("congnghe24h", saved_rules)
            self.assertIn("nvidia", saved_rules["congnghe24h"]["strong_keywords"])

            # Verify all 4 source targets & canonical unified schemas
            self.assertEqual(len(fake_sb.tables["accounts"]), 1)
            self.assertEqual(len(fake_sb.tables["accounts"][0]["channels"]), 2)
            tk_rs = fake_sb.tables["accounts"][0]["channels"][0]["render_settings"]
            self.assertEqual(tk_rs["text_overlay_settings"]["font_filename"], "RobotoCondensed-Bold.ttf")
            self.assertEqual(tk_rs["text_overlay_settings"]["font_size"], 58)
            self.assertIn("box_y_start", tk_rs["text_overlay_settings"])
            self.assertIn("hex_color", tk_rs["subtitle_settings"])

            self.assertEqual(len(fake_sb.tables["facebook_sources"]), 1)
            self.assertEqual(len(fake_sb.tables["facebook_group_sources"]), 1)
            fb_row = fake_sb.tables["facebook_sources"][0]
            self.assertEqual(fb_row["max_video_age_hours"], 48)
            self.assertEqual(fb_row["delogo"], "x=10:y=10:w=100:h=40")
            self.assertTrue(fb_row["hide_chrome"])
            self.assertNotIn("edit_mode", fb_row)
            self.assertNotIn("max_video_duration", fb_row)

            self.assertEqual(len(fake_sb.tables["article_sources"]), 2)
            self.assertIn("congnghe24h", vnego_state["enabled_channels"])

            # Verify dynamic channel router routes matching headlines to custom channel
            with patch.object(vnego_config, "ROUTING_RULES_PATH", routing_path), patch.object(
                vnego_config, "PROJECT_ROOT", tmpdir
            ):
                all_chs = vnego_config.get_all_target_channels()
                self.assertIn("congnghe24h", all_chs)
                decision = channel_router.route_vnego_video(
                    title="NVIDIA ra mắt chip AI mới và smartphone gập thế hệ mới",
                    category="Số hóa",
                    use_ai=False,
                )
                self.assertEqual(decision["channel_id"], "congnghe24h")

    def test_register_channel_rejects_invalid_id(self):
        with self.assertRaises(ValueError):
            register_channel_bundle({"channel_id": "kênh có dấu!!!"}, None)

    def test_channels_api_routes_respond(self):
        from fastapi.testclient import TestClient
        from adsup_central_hub.backend.main import app
        from adsup_central_hub.backend.core.auth_service import (
            create_session_token,
            ensure_auth_store,
        )

        ensure_auth_store()
        headers = {"Authorization": f"Bearer {create_session_token('admin')}"}
        client = TestClient(app)
        opt_resp = client.get("/api/channels/onboarding/options", headers=headers)
        self.assertEqual(opt_resp.status_code, 200)
        opt_data = opt_resp.json()
        self.assertIn("existing_channels", opt_data)
        self.assertIn("available_fonts", opt_data)

        reg_resp = client.get("/api/channels/registered", headers=headers)
        self.assertEqual(reg_resp.status_code, 200)
        reg_data = reg_resp.json()
        self.assertIn("items", reg_data)
        self.assertGreaterEqual(reg_data["total"], 6)


if __name__ == "__main__":
    unittest.main()
