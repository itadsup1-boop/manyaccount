import os
import shutil
import subprocess
import tempfile
import unittest

from shared.core.video.safe_zone import validate_element_box
from shared.core.video.source_credit import (
    SOURCE_CREDIT_BOX,
    apply_source_credit,
    format_source_credit,
)


class SourceCreditUnitTests(unittest.TestCase):
    def test_blank_source_name_is_noop(self):
        self.assertEqual(apply_source_credit("missing.mp4", "   "), "missing.mp4")

    def test_credit_text_is_normalized_and_truncated(self):
        self.assertEqual(format_source_credit("  Tin   nhanh 3 phút  "), "Nguồn: Tin nhanh 3 phút")
        credit = format_source_credit("K" * 100)
        self.assertTrue(credit.startswith("Nguồn: "))
        self.assertTrue(credit.endswith("…"))

    def test_credit_box_is_inside_tiktok_safe_zone(self):
        result = validate_element_box("content_safe", SOURCE_CREDIT_BOX)
        self.assertTrue(result.passed, result.errors)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "cần FFmpeg/FFprobe")
class SourceCreditRenderTests(unittest.TestCase):
    def test_render_credit_preserves_valid_video_and_audio(self):
        with tempfile.TemporaryDirectory(prefix="source_credit_") as temp_dir:
            source_path = os.path.join(temp_dir, "source.mp4")
            output_path = os.path.join(temp_dir, "credited.mp4")
            subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=0x1d4ed8:s=1080x1920:r=30:d=1",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", source_path,
                ],
                check=True,
            )

            rendered = apply_source_credit(
                source_path,
                "Tin nhanh 3 phút",
                output_path=output_path,
            )

            self.assertEqual(rendered, output_path)
            self.assertTrue(os.path.isfile(output_path))
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-show_entries",
                    "stream=codec_type,codec_name,width,height,sample_rate,channels",
                    "-of", "default=noprint_wrappers=1", output_path,
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            self.assertIn("codec_name=h264", probe)
            self.assertIn("width=1080", probe)
            self.assertIn("height=1920", probe)
            self.assertIn("codec_name=aac", probe)
            self.assertIn("sample_rate=48000", probe)
            self.assertIn("channels=2", probe)


if __name__ == "__main__":
    unittest.main()

