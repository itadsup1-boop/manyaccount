from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from apps.creator_youtube.youtube_crawler import cleanup_youtube_download_artifacts
from shared.core.runtime.context import AccountContext


class TemporaryArtifactCleanupTests(unittest.TestCase):
    def test_youtube_cleanup_removes_complete_and_partial_files_for_one_video(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            removable = (
                "yt_video-123.mp4",
                "yt_video-123.webm.part",
                "yt_video-123.mp4.ytdl",
            )
            preserved = ("yt_other-video.mp4", "notes.txt")
            for name in removable + preserved:
                with open(os.path.join(temp_dir, name), "wb") as file_handle:
                    file_handle.write(b"test")

            removed = cleanup_youtube_download_artifacts(temp_dir, "video-123")

            self.assertEqual(removed, len(removable))
            self.assertTrue(all(not os.path.exists(os.path.join(temp_dir, name)) for name in removable))
            self.assertTrue(all(os.path.isfile(os.path.join(temp_dir, name)) for name in preserved))

    def test_account_cleanup_removes_nested_render_directories(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            nested_dir = os.path.join(temp_dir, "remix_job", "frames")
            os.makedirs(nested_dir)
            with open(os.path.join(nested_dir, "frame.jpg"), "wb") as file_handle:
                file_handle.write(b"frame")
            with open(os.path.join(temp_dir, "source.mp4"), "wb") as file_handle:
                file_handle.write(b"video")

            context = AccountContext.__new__(AccountContext)
            context.temp_dir = temp_dir
            context.logger = MagicMock()
            context.cleanup_temp()

            self.assertEqual(os.listdir(temp_dir), [])
            context.logger.warning.assert_not_called()

    def test_facebook_job_cleans_download_when_later_stage_raises(self):
        from apps.creator_facebook.fb_pipeline import FBNewsPipeline

        with tempfile.TemporaryDirectory() as temp_dir:
            source_path = os.path.join(temp_dir, "downloaded-source.mp4")
            with open(source_path, "wb") as file_handle:
                file_handle.write(b"video")
            video = {"url": "https://example.test/video", "video_id": "cleanup-test"}

            def fail_after_download(video_arg, *_args, **_kwargs):
                video_arg["_runtime_download_path"] = source_path
                raise RuntimeError("downstream stage failed")

            engine = FBNewsPipeline.__new__(FBNewsPipeline)
            with (
                patch("apps.creator_facebook.fb_pipeline.TEMP_DIR", temp_dir),
                patch(
                    "apps.creator_facebook.fb_pipeline.download_dedup_and_transcribe_fb",
                    side_effect=fail_after_download,
                ),
            ):
                result = engine._process_one_video(
                    video=video,
                    source={"source_type": "page", "source_name": "test", "is_telegram_bot": True},
                    rights={},
                )

            self.assertFalse(result)
            self.assertFalse(os.path.exists(source_path))
            self.assertNotIn("_runtime_download_path", video)
            self.assertFalse(any(name.startswith("job_") for name in os.listdir(temp_dir)))


if __name__ == "__main__":
    unittest.main()
