"""Unit tests for OpenCV Zero-Shot Competitor Frame Detector."""

import os
import subprocess
import tempfile
import unittest

import cv2
import numpy as np

from shared.core.frame_detector import (
    analyze_audio_continuity,
    cross_check_have_frame,
    detect_competitor_frame_timeline,
    resolve_frame_end_sec,
)
from shared.core.ffmpeg_utils import ffmpeg_command


def _make_test_video(path: str, mode: str, dur: int = 12, fps: int = 20) -> None:
    w, h = 360, 640
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out = cv2.VideoWriter(path, fourcc, fps, (w, h))
    rng = np.random.default_rng(123)
    for f in range(dur * fps):
        t = f / fps
        img = np.zeros((h, w, 3), dtype=np.uint8)
        cx = int((w / 2) + 80 * np.sin(t * 2.5))
        cy = int((h / 2) + 120 * np.cos(t * 1.9))
        img[:, :, 0] = (40 + int(30 * np.sin(t))) % 255
        img[:, :, 1] = (70 + int(40 * np.cos(t * 1.3))) % 255
        img[:, :, 2] = (100 + int(50 * np.sin(t * 0.7))) % 255
        cv2.circle(img, (cx, cy), 90, (220, 180, 60), -1)
        cv2.rectangle(
            img,
            (max(0, cx - 100), max(0, cy - 40)),
            (min(w, cx + 60), min(h, cy + 80)),
            (50, 90, 210),
            -1,
        )
        noise = rng.integers(0, 25, size=(h, w, 3), dtype=np.uint8)
        img = cv2.add(img, noise)

        # Persistent small corner logo (top-left, 0s -> end) in ALL scenarios
        cv2.rectangle(img, (20, 40), (110, 75), (255, 255, 255), -1)
        cv2.putText(img, "28NEWS", (25, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)

        if mode == "intro_5s" and t < 5.0:
            img[int(h * 0.55) :, :] = (70, 175, 45)
            cv2.putText(img, "TOAN CANH CAU", (30, int(h * 0.72)), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        elif mode == "full_frame":
            img[: int(h * 0.22), :] = (30, 30, 190)
            img[int(h * 0.78) :, :] = (30, 30, 190)

        out.write(img)
    out.release()


class TestFrameDetector(unittest.TestCase):
    def test_interlaced_source_is_normalized_before_bgr_sampling(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "interlaced.mp4")
            command = ffmpeg_command(
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=360x640:rate=20:duration=3",
                "-vf",
                "tinterlace=mode=interleave_top",
                "-flags",
                "+ilme+ildct",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-y",
                path,
            )
            subprocess.run(command, check=True, capture_output=True, timeout=30)

            result = detect_competitor_frame_timeline(path)

            self.assertGreater(result.duration_sec, 2.5)
            self.assertNotEqual(result.reason, "Video quá ngắn để phân tích frame")

    def test_intro_frame_with_persistent_corner_logo(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "intro_5s.mp4")
            _make_test_video(p, "intro_5s")
            res = detect_competitor_frame_timeline(p)
            self.assertTrue(res.has_frame)
            self.assertFalse(res.full_frame_mode)
            self.assertIsNotNone(res.intro_frame_end_sec)
            self.assertAlmostEqual(res.intro_frame_end_sec, 5.0, delta=0.5)

            resolved, _ = resolve_frame_end_sec(p, ai_have_frame=True, ai_frame_end_sec=9.5)
            self.assertIsNotNone(resolved)
            self.assertAlmostEqual(resolved, 5.0, delta=0.5)

    def test_persistent_corner_logo_only_is_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "logo_only.mp4")
            _make_test_video(p, "logo_only")
            res = detect_competitor_frame_timeline(p)
            self.assertFalse(res.has_frame)
            self.assertEqual(res.intervals, [])

    def test_full_duration_competitor_frame(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "full_frame.mp4")
            _make_test_video(p, "full_frame")
            res = detect_competitor_frame_timeline(p)
            self.assertTrue(res.has_frame)
            self.assertTrue(res.full_frame_mode)

            resolved, _ = resolve_frame_end_sec(p, ai_have_frame=True, ai_frame_end_sec=4.0)
            self.assertIsNone(resolved)

    def test_cross_check_2way_overrides_ai_mistakes(self):
        with tempfile.TemporaryDirectory() as td:
            # Case 1: AI missed clear intro frame (ai=False) -> OpenCV overrides to True with 5.0s
            p_intro = os.path.join(td, "intro_5s.mp4")
            _make_test_video(p_intro, "intro_5s")
            hf, end_sec, _, tag = cross_check_have_frame(p_intro, ai_have_frame=False, ai_frame_end_sec=None)
            self.assertTrue(hf)
            self.assertEqual(tag, "cv_override_to_true")
            self.assertAlmostEqual(end_sec, 5.0, delta=0.5)

            # Case 2: Both agree on full frame -> True, end=None
            p_full = os.path.join(td, "full_frame.mp4")
            _make_test_video(p_full, "full_frame")
            hf2, end_sec2, _, tag2 = cross_check_have_frame(p_full, ai_have_frame=True, ai_frame_end_sec=3.0)
            self.assertTrue(hf2)
            self.assertIsNone(end_sec2)
            self.assertEqual(tag2, "agreed_true")

            # Case 2b: A full-duration static-looking result is ambiguous. If
            # AI/Vision says no frame, OpenCV must not create a false positive.
            hf2b, end_sec2b, cv2b, tag2b = cross_check_have_frame(
                p_full,
                ai_have_frame=False,
                ai_frame_end_sec=None,
            )
            self.assertTrue(cv2b.full_frame_mode)
            self.assertFalse(hf2b)
            self.assertIsNone(end_sec2b)
            self.assertEqual(tag2b, "kept_ai_full_duration_unconfirmed")

            # Case 3: Logo-only video where AI says False -> both agree False
            p_logo = os.path.join(td, "logo_only.mp4")
            _make_test_video(p_logo, "logo_only")
            hf3, end_sec3, _, tag3 = cross_check_have_frame(p_logo, ai_have_frame=False, ai_frame_end_sec=None)
            self.assertFalse(hf3)
            self.assertEqual(tag3, "agreed_false")

            # Case 4: Safety-first regression — when AI says True (e.g. semi-transparent 60s red overlay),
            # OpenCV MUST NEVER override True -> False and leak competitor frame!
            hf4, end_sec4, _, tag4 = cross_check_have_frame(p_logo, ai_have_frame=True, ai_frame_end_sec=None)
            self.assertTrue(hf4)
            self.assertIsNone(end_sec4)
            self.assertEqual(tag4, "kept_ai")

    def test_audio_continuity_same_vs_different_voice(self):
        import wave

        sr = 16000
        dur = 10
        t = np.linspace(0, dur, sr * dur, endpoint=False)

        def write_wav(path: str, sig: np.ndarray) -> None:
            pcm = np.clip(sig * 32767.0, -32768, 32767).astype(np.int16)
            with wave.open(path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(pcm.tobytes())

        with tempfile.TemporaryDirectory() as td:
            # 1) Same continuous voice tone (male narrator formant ~150Hz + 450Hz + 1200Hz) throughout 0..10s
            same_sig = (
                0.35 * np.sin(2 * np.pi * 150 * t)
                + 0.25 * np.sin(2 * np.pi * 450 * t)
                + 0.15 * np.sin(2 * np.pi * 1200 * t)
            )
            p_same = os.path.join(td, "same_voice.wav")
            write_wav(p_same, same_sig)
            res_same = analyze_audio_continuity(p_same, cut_time_sec=5.0)
            self.assertTrue(res_same.same_voice, res_same.reason)

            # 2) Two different voice tones: deep narrator (0..5s) -> higher-pitched outdoor/female voice (5..10s)
            diff_sig = np.where(
                t < 5.0,
                0.35 * np.sin(2 * np.pi * 140 * t) + 0.25 * np.sin(2 * np.pi * 420 * t),
                0.30 * np.sin(2 * np.pi * 280 * t)
                + 0.25 * np.sin(2 * np.pi * 1800 * t)
                + 0.20 * np.sin(2 * np.pi * 3200 * t),
            )
            p_diff = os.path.join(td, "diff_voice.wav")
            write_wav(p_diff, diff_sig)
            res_diff = analyze_audio_continuity(p_diff, cut_time_sec=5.0)
            self.assertFalse(res_diff.same_voice, res_diff.reason)


if __name__ == "__main__":
    unittest.main()
