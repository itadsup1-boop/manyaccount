"""Unit tests for dual-engine (Google Flow + Grok AI) Affiliate service & Flow bot helpers."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from adsup_central_hub.backend.services import affiliate_service as svc


class TestAffiliateService(unittest.TestCase):
    def test_parse_scene_prompts_multi_and_single(self) -> None:
        multi = "Header\n--- CẢNH 1 ---\nWalk forward.\n--- CẢNH 2 ---\nTurn around."
        self.assertEqual(svc.parse_scene_prompts(multi), ["Walk forward.", "Turn around."])

        single = svc.parse_scene_prompts("Slow pan around model", outfit="Áo blazer đen")
        self.assertEqual(len(single), 1)
        self.assertIn("Slow pan around model", single[0])
        self.assertIn("Áo blazer đen", single[0])

    def test_safe_join_under_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ok = svc.safe_join_under(tmp, "sample.mp4")
            self.assertTrue(ok.startswith(os.path.abspath(tmp)))
            with self.assertRaises(ValueError):
                svc.safe_join_under(tmp, "../etc/passwd")

    def test_settings_roundtrip_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = os.path.join(tmp, "settings.json")
            with patch.object(svc, "SETTINGS_PATH", settings_path):
                default = svc.load_affiliate_settings()
                self.assertEqual(default["video_engine"], "flow")

                updated = svc.save_affiliate_settings(
                    {
                        "video_engine": "grok",
                        "flow_url": "https://labs.google/fx/tools/flow/project/abc-123",
                        "flow_mode": "frames_to_video",
                        "flow_aspect_ratio": "16:9",
                        "use_nano_banana": True,
                    }
                )
                self.assertEqual(updated["video_engine"], "grok")
                self.assertEqual(updated["flow_url"], "https://labs.google/fx/tools/flow/project/abc-123")
                self.assertEqual(updated["flow_mode"], "frames_to_video")
                self.assertEqual(updated["flow_aspect_ratio"], "16:9")
                self.assertTrue(updated["use_nano_banana"])

                # Invalid engine is ignored
                still_grok = svc.save_affiliate_settings({"video_engine": "invalid"})
                self.assertEqual(still_grok["video_engine"], "grok")

    def test_flow_custom_project_url_detection(self) -> None:
        svc._ensure_affiliate_on_syspath()
        from modules.automation.flow_video_bot import _is_custom_project_url

        self.assertFalse(_is_custom_project_url("https://labs.google/fx/tools/flow"))
        self.assertFalse(_is_custom_project_url("https://labs.google/fx/tools/flow/"))
        self.assertTrue(_is_custom_project_url("https://labs.google/fx/tools/flow/project/my-tool-123"))

    def test_queue_dispatches_flow_and_grok_independently(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inputs_dir = os.path.join(tmp, "inputs")
            downloads_dir = os.path.join(tmp, "downloads")
            os.makedirs(os.path.join(inputs_dir, "images"), exist_ok=True)
            os.makedirs(os.path.join(inputs_dir, "videos"), exist_ok=True)
            os.makedirs(os.path.join(inputs_dir, "audios"), exist_ok=True)
            os.makedirs(downloads_dir, exist_ok=True)

            img_path = os.path.join(inputs_dir, "images", "model.png")
            with open(img_path, "wb") as f:
                f.write(b"fake-png")

            queue_path = os.path.join(tmp, "queue.json")
            settings_path = os.path.join(tmp, "settings.json")

            def _fake_flow_bot(**kwargs):
                out = os.path.join(downloads_dir, kwargs["base_output_name"])
                with open(out, "wb") as f:
                    f.write(b"0" * 2048)
                return {"status": "success", "files": [out]}

            def _fake_grok_bot(**kwargs):
                out = os.path.join(downloads_dir, kwargs["base_output_name"])
                with open(out, "wb") as f:
                    f.write(b"1" * 2048)
                return {"status": "success", "files": [out]}

            fake_flow_mod = MagicMock(generate_flow_video_batch=MagicMock(side_effect=_fake_flow_bot))
            fake_grok_mod = MagicMock(generate_veo_video_batch=MagicMock(side_effect=_fake_grok_bot))

            with (
                patch.object(svc, "AFFILIATE_INPUTS_DIR", inputs_dir),
                patch.object(svc, "AFFILIATE_DOWNLOADS_DIR", downloads_dir),
                patch.object(svc, "QUEUE_PATH", queue_path),
                patch.object(svc, "SETTINGS_PATH", settings_path),
                patch.dict(
                    sys.modules,
                    {
                        "modules.automation.flow_video_bot": fake_flow_mod,
                        "modules.automation.grok_bot": fake_grok_mod,
                    },
                ),
            ):
                qsvc = svc.AffiliateQueueService()
                flow_job = qsvc.enqueue_job(
                    {
                        "image_file": "model.png",
                        "video_engine": "flow",
                        "flow_url": "https://labs.google/fx/tools/flow/project/demo",
                        "flow_mode": "custom_project",
                        "prompt": "Model smiles and turns smoothly",
                    }
                )
                grok_job = qsvc.enqueue_job(
                    {
                        "image_file": "model.png",
                        "video_engine": "grok",
                        "prompt": "Model waves to camera",
                    }
                )

                qsvc._execute_job(flow_job)
                qsvc._execute_job(grok_job)

                self.assertEqual(fake_flow_mod.generate_flow_video_batch.call_count, 1)
                flow_kwargs = fake_flow_mod.generate_flow_video_batch.call_args.kwargs
                self.assertEqual(flow_kwargs["flow_url"], "https://labs.google/fx/tools/flow/project/demo")
                self.assertEqual(flow_kwargs["image_src"], img_path)

                self.assertEqual(fake_grok_mod.generate_veo_video_batch.call_count, 1)
                grok_kwargs = fake_grok_mod.generate_veo_video_batch.call_args.kwargs
                self.assertEqual(grok_kwargs["image_src"], img_path)

                status = qsvc.get_status()
                self.assertEqual([j["status"] for j in status["queue"]], ["completed", "completed"])
                self.assertTrue(status["queue"][0]["output_file"].startswith("Output_Flow_"))
                self.assertTrue(status["queue"][1]["output_file"].startswith("Output_Grok_"))

                cleared = qsvc.clear_finished()
                self.assertEqual(cleared, 2)
                self.assertEqual(len(qsvc.get_status()["queue"]), 0)

    def test_run_loop_reuses_single_flow_session_across_consecutive_flow_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inputs_dir = os.path.join(tmp, "inputs")
            downloads_dir = os.path.join(tmp, "downloads")
            os.makedirs(os.path.join(inputs_dir, "images"), exist_ok=True)
            os.makedirs(os.path.join(inputs_dir, "videos"), exist_ok=True)
            os.makedirs(os.path.join(inputs_dir, "audios"), exist_ok=True)
            os.makedirs(downloads_dir, exist_ok=True)

            img_path = os.path.join(inputs_dir, "images", "model.png")
            with open(img_path, "wb") as f:
                f.write(b"fake-png")

            created_sessions = []

            class _FakeSession:
                def __init__(self, user_data_dir: str, browser_engine: str = "chrome", zoom: float = 1.0) -> None:
                    self.user_data_dir = user_data_dir
                    self.browser_engine = browser_engine
                    self.zoom = zoom
                    self.closed = False
                    created_sessions.append(self)

                def close(self) -> None:
                    self.closed = True

            seen_sessions = []

            def _fake_flow_bot(**kwargs):
                seen_sessions.append(kwargs.get("session"))
                out = os.path.join(downloads_dir, kwargs["base_output_name"])
                with open(out, "wb") as f:
                    f.write(b"0" * 2048)
                return {"status": "success", "files": [out]}

            fake_flow_mod = MagicMock(
                FlowBrowserSession=_FakeSession,
                generate_flow_video_batch=MagicMock(side_effect=_fake_flow_bot),
            )

            with (
                patch.object(svc, "AFFILIATE_INPUTS_DIR", inputs_dir),
                patch.object(svc, "AFFILIATE_DOWNLOADS_DIR", downloads_dir),
                patch.object(svc, "QUEUE_PATH", os.path.join(tmp, "queue.json")),
                patch.object(svc, "SETTINGS_PATH", os.path.join(tmp, "settings.json")),
                patch.dict(sys.modules, {"modules.automation.flow_video_bot": fake_flow_mod}),
            ):
                qsvc = svc.AffiliateQueueService()
                qsvc.enqueue_job(
                    {
                        "image_file": "model.png",
                        "video_engine": "flow",
                        "flow_mode": "custom_project",
                        "prompt": "Scene A",
                    }
                )
                qsvc.enqueue_job(
                    {
                        "image_file": "model.png",
                        "video_engine": "flow",
                        "flow_mode": "custom_project",
                        "prompt": "Scene B",
                    }
                )
                qsvc._run_loop()

                self.assertEqual(len(created_sessions), 1)
                self.assertEqual(len(seen_sessions), 2)
                self.assertIs(seen_sessions[0], seen_sessions[1])
                self.assertTrue(created_sessions[0].closed)

    def test_batch_enqueue_cooldown_and_15s_clip_seconds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            queue_path = os.path.join(tmp, "queue.json")
            settings_path = os.path.join(tmp, "settings.json")
            with (
                patch.object(svc, "QUEUE_PATH", queue_path),
                patch.object(svc, "SETTINGS_PATH", settings_path),
            ):
                saved = svc.save_affiliate_settings({"job_cooldown_sec": 25, "flow_video_clip_seconds": 15})
                self.assertEqual(saved["job_cooldown_sec"], 25)
                self.assertEqual(saved["flow_video_clip_seconds"], 15)

                qsvc = svc.AffiliateQueueService()
                batch = qsvc.enqueue_batch(
                    [
                        {
                            "video_engine": "flow",
                            "flow_mode": "custom_main_flow",
                            "image_file": "models/m1.png",
                            "garment_images": ["garments/g1.png"],
                            "duration": "30s",
                            "flow_video_clip_seconds": 15,
                            "prompt": "ghép đồ",
                            "video_scene_prompts": ["Cảnh 1", "Cảnh 2"],
                        }
                    ]
                )
                self.assertEqual(len(batch), 1)
                self.assertEqual(batch[0]["flow_video_clip_seconds"], 15)
                self.assertEqual(batch[0]["video_scene_prompts"], ["Cảnh 1", "Cảnh 2"])

    def test_studio_ui_endpoint_serves_html_and_requires_admin(self) -> None:
        from fastapi.testclient import TestClient

        from adsup_central_hub.backend.core.auth_service import create_session_token, ensure_auth_store
        from adsup_central_hub.backend.main import app

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {
                    "HUB_USERS_DB_PATH": os.path.join(tmp, "hub_users.json"),
                    "HUB_AUTH_SECRET_PATH": os.path.join(tmp, ".hub_auth_secret"),
                    "ADMIN_USERNAME": "admin",
                },
            ):
                ensure_auth_store()
                client = TestClient(app)
                unauth = client.get("/api/affiliate/studio-ui")
                self.assertEqual(unauth.status_code, 401)

                admin_token = create_session_token("admin", role="admin", token_version=1)
                ok_resp = client.get(
                    "/api/affiliate/studio-ui",
                    headers={"Authorization": f"Bearer {admin_token}"},
                )
                self.assertEqual(ok_resp.status_code, 200)
                self.assertIn("text/html", ok_resp.headers.get("content-type", ""))
                self.assertIn("Tool Video Affiliate — Adsup Studio", ok_resp.text)
                self.assertIn("batchCooldownSec", ok_resp.text)
                self.assertIn("fashionAiTimeline", ok_resp.text)
                self.assertIn("batchAiTimeline", ok_resp.text)
                self.assertIn("garmentInfoPromptDialog", ok_resp.text)
                self.assertIn("fashionSpeechModeGroup", ok_resp.text)
                self.assertIn("fashionCharacterVoice", ok_resp.text)
                self.assertIn("/api/affiliate/ai/generate-prompts/stream", ok_resp.text)

    def test_web_hub_voice_presets_product_info_and_gemini_stream_api(self) -> None:
        import json

        from fastapi.testclient import TestClient

        from adsup_central_hub.backend.core.auth_service import (
            create_session_token,
            create_user_by_admin,
            ensure_auth_store,
        )
        from adsup_central_hub.backend.main import app

        with tempfile.TemporaryDirectory() as tmp:
            product_info_path = os.path.join(tmp, "product_info.json")
            with (
                patch.dict(
                    os.environ,
                    {
                        "HUB_USERS_DB_PATH": os.path.join(tmp, "hub_users.json"),
                        "HUB_AUTH_SECRET_PATH": os.path.join(tmp, ".hub_auth_secret"),
                        "ADMIN_USERNAME": "admin",
                    },
                ),
                patch.object(svc, "PRODUCT_INFO_PATH", product_info_path),
            ):
                ensure_auth_store()
                create_user_by_admin("staff_user", "Staff User", "secret1234", role="user")
                client = TestClient(app)
                admin_token = create_session_token("admin", role="admin", token_version=1)
                staff_token = create_session_token("staff_user", role="user", token_version=1)
                admin_hdr = {"Authorization": f"Bearer {admin_token}"}
                staff_hdr = {"Authorization": f"Bearer {staff_token}"}

                # RBAC: settings (with voice_presets) + Gemini stream require admin
                self.assertEqual(client.get("/api/affiliate/settings").status_code, 401)
                self.assertEqual(client.get("/api/affiliate/settings", headers=staff_hdr).status_code, 403)
                r_settings = client.get("/api/affiliate/settings", headers=admin_hdr)
                self.assertEqual(r_settings.status_code, 200)
                voices = r_settings.json().get("voice_presets") or []
                self.assertGreaterEqual(len(voices), 30)

                # Product info save + read roundtrip
                r_save = client.post(
                    "/api/affiliate/product-info",
                    json={"rel_path": "garments/ao_do.png", "info": "Áo thun đỏ đô cotton sớ gỗ, form suông"},
                    headers=admin_hdr,
                )
                self.assertEqual(r_save.status_code, 200)
                r_get = client.get("/api/affiliate/product-info", headers=admin_hdr)
                self.assertEqual(r_get.status_code, 200)
                self.assertIn("sớ gỗ", r_get.json()["items"]["garments/ao_do.png"]["info"])

                # Gemini NDJSON streaming endpoint with auto-voice (__none__) + spoken calibration
                crisp_scene = (
                    "Vertical 9:16, starting directly from the reference frame, the on-camera model talks directly "
                    "into the camera with accurate lip-sync and gently touches the chest fabric. "
                    "Audio: natural conversational young Vietnamese male voice, clear natural pacing with brief "
                    "breath pauses between sentences, no repeated words, no background music. "
                    'Spoken dialogue (Vietnamese): "Áo thun đỏ đô cotton sớ gỗ này mặc cực kỳ thoáng mát. '
                    'Chất vải mềm mịn, thấm hút mồ hôi tốt và lên form rất gọn gàng. '
                    'Độ co giãn nhẹ giúp vận động cả ngày vẫn thoải mái. '
                    'Anh em bấm ngay vào giỏ hàng góc trái để đặt mua hôm nay nhé."'
                )

                def _fake_gemini(*, contents, schema, purpose):
                    prompt_txt = "\n".join(c for c in contents if isinstance(c, str))
                    self.assertNotIn("Achernar", prompt_txt)
                    self.assertIn("on-camera direct speech", prompt_txt)
                    return {"image_prompt": "Ghép áo thun đỏ đô lên người mẫu.", "scenes": [crisp_scene]}

                with patch.object(svc, "_call_gemini_json", side_effect=_fake_gemini):
                    r_stream = client.post(
                        "/api/affiliate/ai/generate-prompts/stream",
                        json={
                            "garment_path": "garments/ao_do.png",
                            "clip_seconds": 15,
                            "scene_count": 1,
                            "speech_mode": "spoken",
                            "character_voice": "__none__",
                        },
                        headers=admin_hdr,
                    )
                self.assertEqual(r_stream.status_code, 200)
                self.assertIn("application/x-ndjson", r_stream.headers.get("content-type", ""))
                events = [json.loads(line) for line in r_stream.text.splitlines() if line.strip()]
                types_seen = [ev.get("type") for ev in events]
                self.assertIn("progress", types_seen)
                self.assertEqual(events[-1]["type"], "done")
                self.assertEqual(events[-1]["result"]["character_voice"], "")
                self.assertEqual(len(events[-1]["result"]["scenes"]), 1)


if __name__ == "__main__":
    unittest.main()
