import unittest

from shared.core.production.state_machine import PipelineStageError
from shared.core.video.video_qa import evaluate_video_qa


def _valid_probe():
    return {
        "format": {
            "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
            "duration": "30.0",
            "size": "1000000",
        },
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1080,
                "height": 1920,
                "pix_fmt": "yuv420p",
                "avg_frame_rate": "30/1",
            },
            {
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "48000",
                "channels": 2,
            },
        ],
    }


class VideoQaContextTests(unittest.TestCase):
    def test_unplanned_long_freeze_blocks_and_reports_interval(self):
        result = evaluate_video_qa(
            _valid_probe(),
            analysis_log=(
                "freeze_start: 4.250\n"
                "freeze_duration: 10.500\n"
                "freeze_end: 14.750\n"
                "I: -14.0 LUFS\n"
            ),
        )

        self.assertFalse(result.passed)
        self.assertIn("FREEZE_FRAME_DETECTED", result.blocking_errors)
        self.assertEqual(result.max_freeze_seconds, 10.5)
        self.assertEqual(result.freeze_intervals[0]["start_sec"], 4.25)
        self.assertEqual(result.freeze_intervals[0]["end_sec"], 14.75)

    def test_planned_static_frame_is_warning_not_blocking_error(self):
        result = evaluate_video_qa(
            _valid_probe(),
            analysis_log=(
                "freeze_start: 0.000\n"
                "freeze_duration: 30.000\n"
                "freeze_end: 30.000\n"
                "I: -14.0 LUFS\n"
            ),
            intentional_static_video=True,
        )

        self.assertTrue(result.passed)
        self.assertNotIn("FREEZE_FRAME_DETECTED", result.blocking_errors)
        self.assertIn("INTENTIONAL_STATIC_VIDEO", result.warnings)
        self.assertTrue(result.freeze_frame_ok)

    def test_freeze_running_to_end_of_file_is_closed_at_media_duration(self):
        result = evaluate_video_qa(
            _valid_probe(),
            analysis_log="freeze_start: 5.000\nI: -14.0 LUFS\n",
        )

        self.assertFalse(result.passed)
        self.assertEqual(result.max_freeze_seconds, 25.0)
        self.assertEqual(result.freeze_intervals[0]["end_sec"], 30.0)

    def test_static_overlap_after_delogo_is_evidence_not_watermark(self):
        result = evaluate_video_qa(
            _valid_probe(),
            analysis_log="I: -14.0 LUFS\n",
            watermark_detected=False,
            watermark_details={
                "delogo_requested": True,
                "delogo_applied": True,
                "legacy_static_overlap": True,
            },
        )

        self.assertTrue(result.passed)
        self.assertIn("WATERMARK_STATIC_OVERLAP_UNCERTAIN", result.warnings)

    def test_confirmed_watermark_still_blocks_without_retry(self):
        result = evaluate_video_qa(
            _valid_probe(),
            analysis_log="I: -14.0 LUFS\n",
            watermark_detected=True,
        )
        error = PipelineStageError("qa_passed", result.error_code, "blocked")

        self.assertFalse(result.passed)
        self.assertEqual(result.error_code, "WATERMARK_DETECTED")
        self.assertFalse(error.retryable)

    def test_confirmed_freeze_is_non_retryable(self):
        error = PipelineStageError("qa_passed", "FREEZE_FRAME_DETECTED", "blocked")
        self.assertFalse(error.retryable)


if __name__ == "__main__":
    unittest.main()
