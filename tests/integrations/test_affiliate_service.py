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
                def __init__(self, user_data_dir: str) -> None:
                    self.user_data_dir = user_data_dir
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
                qsvc.enqueue_job({"image_file": "model.png", "video_engine": "flow", "prompt": "Scene A"})
                qsvc.enqueue_job({"image_file": "model.png", "video_engine": "flow", "prompt": "Scene B"})
                qsvc._run_loop()

                self.assertEqual(len(created_sessions), 1)
                self.assertEqual(len(seen_sessions), 2)
                self.assertIs(seen_sessions[0], seen_sessions[1])
                self.assertTrue(created_sessions[0].closed)


if __name__ == "__main__":
    unittest.main()
