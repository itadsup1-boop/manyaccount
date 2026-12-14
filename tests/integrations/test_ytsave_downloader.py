from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from apps.creator_youtube.youtube_crawler import download_youtube_short
from apps.creator_youtube.ytsave_downloader import (
    parse_quality_height,
    select_best_quality_index,
)


class YTSaveQualitySelectionTests(unittest.TestCase):
    def test_parses_quality_from_complete_result_row(self) -> None:
        self.assertEqual(parse_quality_height("MP4 · 1080p · 84 MB\nTải về"), 1080)
        self.assertIsNone(parse_quality_height("MP3 · 320 kbps"))

    def test_selects_best_quality_not_above_1080(self) -> None:
        labels = ["2160p", "1440p", "720p", "1080p", "480p"]
        self.assertEqual(select_best_quality_index(labels, max_height=1080), 3)

    def test_uses_720_when_1080_is_unavailable(self) -> None:
        labels = ["2160p", "720p", "480p"]
        self.assertEqual(select_best_quality_index(labels, max_height=1080), 1)


class YouTubeDownloadFallbackTests(unittest.TestCase):
    @patch("apps.creator_youtube.youtube_crawler._probe_media_dimensions")
    @patch("apps.creator_youtube.youtube_crawler.download_via_ytsave")
    @patch("yt_dlp.YoutubeDL")
    def test_uses_ytsave_only_after_ytdlp_failure(
        self,
        youtube_dl: MagicMock,
        ytsave_download: MagicMock,
        probe_dimensions: MagicMock,
    ) -> None:
        youtube_dl.return_value.__enter__.return_value.extract_info.side_effect = RuntimeError(
            "Sign in to confirm you're not a bot"
        )
        probe_dimensions.return_value = (1080, 1920, 42.5)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "yt_abc123.mp4"

            def create_fallback(*_args, **_kwargs):
                output_path.write_bytes(b"0" * 40_000)
                return {
                    "path": str(output_path),
                    "provider": "ytsave",
                    "selected_height": 1080,
                }

            ytsave_download.side_effect = create_fallback

            result = download_youtube_short(
                {
                    "video_id": "abc123",
                    "url": "https://www.youtube.com/shorts/abc123",
                    "title": "Nguồn thử nghiệm",
                    "duration": 42.5,
                },
                temp_dir,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["provider"], "ytsave")
        self.assertEqual(result["width"], 1080)
        self.assertEqual(result["height"], 1920)
        ytsave_download.assert_called_once_with(
            "https://www.youtube.com/shorts/abc123",
            "abc123",
            temp_dir,
            max_height=1080,
        )

    @patch("apps.creator_youtube.youtube_crawler.download_via_ytsave")
    @patch("yt_dlp.YoutubeDL")
    def test_does_not_open_ytsave_when_ytdlp_succeeds(
        self,
        youtube_dl: MagicMock,
        ytsave_download: MagicMock,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "yt_ok.mp4"

            def create_download(*_args, **_kwargs):
                output_path.write_bytes(b"0" * 40_000)
                return {"title": "OK", "duration": 12, "width": 1080, "height": 1920}

            youtube_dl.return_value.__enter__.return_value.extract_info.side_effect = create_download
            with patch(
                "apps.creator_youtube.youtube_crawler._probe_media_dimensions",
                return_value=(1080, 1920, 12.0),
            ):
                result = download_youtube_short(
                    {"video_id": "ok", "url": "https://www.youtube.com/shorts/ok"},
                    temp_dir,
                )

        self.assertIsNotNone(result)
        self.assertEqual(result["provider"], "yt-dlp")
        ytsave_download.assert_not_called()


if __name__ == "__main__":
    unittest.main()
