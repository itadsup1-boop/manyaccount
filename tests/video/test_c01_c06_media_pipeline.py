"""Comprehensive unit tests for C01-C06 media quality, visual understanding, layout, 1-pass encode, sync & QA."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from apps.creator_facebook.facebook_pipeline.dash_download import select_dash_tracks
from shared.core.video.ab_inspector import generate_ab_comparison_frames, inspect_video_quality_100
from shared.core.video.beat_timeline import align_beats_to_scenes_and_speech
from shared.core.video.frame_detector import detect_competitor_frame_timeline
from shared.core.video.layout_planner import (
    build_layout_video_filter_chain,
    compute_safe_overlay_positions,
    plan_video_layout,
)
from shared.core.video.scene_analyzer import (
    analyze_video_scenes,
    detect_subjects_and_faces,
    detect_text_regions,
    map_source_box_to_output,
)
from shared.core.video.source_credit import build_source_credit_drawtext_filter
from shared.core.video.source_quality import probe_source_quality, select_best_source_candidate
from shared.core.video.video_qa import verify_audio_subtitle_sync


def _make_test_video(
    out_path: str,
    *,
    width: int = 1280,
    height: int = 720,
    duration: float = 6.0,
    fps: int = 24,
    pattern: str = "testsrc2",
) -> str:
    sep = ":" if "=" in pattern else "="
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"{pattern}{sep}s={width}x{height}:d={duration}:r={fps}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            out_path,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out_path


class TestC01SourceQualityAndSelection(unittest.TestCase):
    def test_probe_source_quality_measures_real_metrics_and_rejects_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hd_path = _make_test_video(os.path.join(tmpdir, "hd.mp4"), width=1280, height=720, duration=4.0)
            rep = probe_source_quality(hd_path)
            self.assertTrue(rep.exists)
            self.assertTrue(rep.decode_ok)
            self.assertEqual(rep.width, 1280)
            self.assertEqual(rep.height, 720)
            self.assertEqual(rep.orientation, "horizontal")
            self.assertTrue(rep.has_audio)
            self.assertGreater(rep.sharpness_laplacian, 20.0)
            self.assertIn(rep.decision, {"PASS", "WARN"})

            bad_path = os.path.join(tmpdir, "bad.mp4")
            Path(bad_path).write_bytes(b"not a real mp4 file" * 100)
            bad_rep = probe_source_quality(bad_path)
            self.assertFalse(bad_rep.decode_ok)
            self.assertEqual(bad_rep.decision, "REJECT")

    def test_dash_track_selector_prefers_hd_over_360p_and_rejects_mismatched_audio(self) -> None:
        tracks = [
            {"id": "v360", "types": ["video"], "width": 640, "height": 360, "duration": 45.0},
            {"id": "v1080", "types": ["video"], "width": 1920, "height": 1080, "duration": 45.2},
            {"id": "a_match", "types": ["audio"], "duration": 45.1},
            {"id": "a_wrong", "types": ["audio"], "duration": 12.0},
        ]
        vid, aud = select_dash_tracks(tracks, target_metrics={"width": 640, "height": 360, "duration": 45.0})
        self.assertEqual(vid["id"], "v1080", "Must pick 1080p DASH track instead of penalizing against 360p ABR size")
        self.assertEqual(aud["id"], "a_match")

        vid2, aud2 = select_dash_tracks(
            [
                {"id": "v1080", "types": ["video"], "width": 1920, "height": 1080, "duration": 45.0},
                {"id": "a_bad", "types": ["audio"], "duration": 5.0},
            ],
            target_metrics={"duration": 45.0},
        )
        self.assertEqual(vid2["id"], "v1080")
        self.assertIsNone(aud2, "Severely mismatched audio duration must be rejected")

    def test_select_best_source_candidate_prefers_clean_highest_res(self) -> None:
        best = select_best_source_candidate(
            [
                {"id": "wm_1080", "width": 1080, "height": 1920, "has_watermark": True, "bitrate_kbps": 4000},
                {"id": "clean_720", "width": 720, "height": 1280, "has_watermark": False, "bitrate_kbps": 1800},
                {"id": "clean_1080", "width": 1080, "height": 1920, "has_watermark": False, "bitrate_kbps": 3200},
            ]
        )
        self.assertEqual(best["id"], "clean_1080")


class TestC02VisualUnderstandingAndFrameDetector(unittest.TestCase):
    def test_detect_text_regions_and_subjects_and_coordinate_mapping(self) -> None:
        # Synthetic 1080x1920 frame with burned-in top-left credit + bottom banner
        img = np.full((960, 540, 3), 40, dtype=np.uint8)
        cv2.putText(img, "VIDEO: PULAICHAUTRAVEL1", (25, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2)
        cv2.rectangle(img, (20, 760), (520, 840), (15, 15, 15), -1)
        cv2.putText(img, "28 ENTERTAINMENT NEWS", (45, 815), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 3)
        # Add bright central focal subject
        cv2.circle(img, (270, 440), 75, (140, 175, 225), -1)

        tboxes = detect_text_regions(img)
        self.assertTrue(len(tboxes) >= 1, "Must detect burned-in text regions locally")
        subj = detect_subjects_and_faces(img)
        self.assertGreaterEqual(subj["subject_count"], 1)

        mapped = map_source_box_to_output(
            (0.05, 0.05, 0.55, 0.12),
            src_w=1080,
            src_h=1920,
            crop_rect_px=(0, 0, 1080, 1920),
            dst_rect_px=(0, 0, 1080, 1920),
        )
        self.assertEqual(mapped, (54, 96, 594, 230))

    def test_frame_detector_static_guard_and_memoization(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            static_mp4 = _make_test_video(
                os.path.join(tmpdir, "static.mp4"),
                width=360,
                height=640,
                duration=4.0,
                fps=12,
                pattern="color=c=0x223344",
            )
            res1 = detect_competitor_frame_timeline(static_mp4)
            res2 = detect_competitor_frame_timeline(static_mp4)
            self.assertFalse(res1.has_frame, "Pure static video must not be misclassified as competitor frame")
            self.assertEqual(res1.frame_mode, "none")
            self.assertIs(res1, res2, "Second scan on unchanged file must hit memoization cache")


class TestC03C05C06LayoutSyncAndInspector(unittest.TestCase):
    def test_layout_planner_avoids_blur_and_shifts_colliding_overlays(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            horiz = _make_test_video(os.path.join(tmpdir, "wide.mp4"), width=1280, height=720, duration=14.0, fps=20)
            plan = plan_video_layout(horiz, hook_duration=3.0, body_start_sec=0.0, channel_id="Adsupnews")
            self.assertIn(plan.strategy, {"editorial_framed_wide", "smart_crop_single_subject"})
            self.assertEqual(plan.blur_area_ratio, 0.0)
            self.assertGreaterEqual(plan.main_visual_area_ratio, 0.31)
            self.assertTrue(plan.duplicate_opening_avoided)
            chain = build_layout_video_filter_chain(plan)
            self.assertTrue(any("lanczos" in step for step in chain))
            self.assertFalse(any("boxblur" in step for step in chain))

        # Test collision avoidance on vertical source with top-left credit + bottom banner
        placement = compute_safe_overlay_positions(
            occupied_output_boxes=[
                (40, 140, 560, 225),    # occupies default source_credit (70, 165)
                (40, 1220, 1020, 1440), # occupies default subtitle zone (y=1240..1390, like 28 ENTERTAINMENT)
            ],
            stage_rect=(0, 0, 1080, 1920),
            strategy="vertical_native_clean",
        )
        self.assertTrue(placement.source_credit_shifted, "Credit must shift away from occupied top-left text")
        self.assertTrue(placement.subtitle_shifted, "Subtitle must shift upward away from occupied lower-third banner")
        self.assertGreater(placement.subtitle_margin_v, 530)
        self.assertEqual(placement.collision_count, 0)

    def test_c03_fused_credit_filter_and_audio_subtitle_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            txt_p = os.path.join(tmpdir, "credit.txt")
            flt = build_source_credit_drawtext_filter("Tuổi Trẻ", txt_p, x=520, y=165)
            self.assertIn("drawtext=", flt)
            self.assertIn("x=520:y=165", flt)
            self.assertTrue(os.path.isfile(txt_p))

            good_ass = os.path.join(tmpdir, "good.ass")
            Path(good_ass).write_text(
                "[Events]\n"
                "Dialogue: 0,0:00:00.50,0:00:03.20,Default,,0,0,0,,Cau mot\n"
                "Dialogue: 0,0:00:03.30,0:00:06.10,Default,,0,0,0,,Cau hai\n",
                encoding="utf-8",
            )
            ok_sync = verify_audio_subtitle_sync(6.5, good_ass)
            self.assertTrue(ok_sync["sync_ok"])
            self.assertEqual(ok_sync["dialogue_count"], 2)

            bad_ass = os.path.join(tmpdir, "bad.ass")
            Path(bad_ass).write_text(
                "[Events]\n"
                "Dialogue: 0,0:00:01.00,0:00:05.00,Default,,0,0,0,,Overlap A\n"
                "Dialogue: 0,0:00:03.00,0:00:09.00,Default,,0,0,0,,Overshoot B\n",
                encoding="utf-8",
            )
            bad_sync = verify_audio_subtitle_sync(6.5, bad_ass)
            self.assertFalse(bad_sync["sync_ok"])
            self.assertGreaterEqual(bad_sync["overlap_count"], 1)

    def test_pause_alignment_is_contiguous_and_respects_intro(self):
        result = align_beats_to_scenes_and_speech(
            [{"role": "hook"}, {"role": "development"}, {"role": "development"}],
            audio_duration_sec=10, hook_duration=2, scenes=[], pauses=[2.2, 6.3],
        )
        rows = result["beats"]
        self.assertEqual(result["timing_source"], "audio_pauses")
        self.assertEqual([row["end_sec"] for row in rows], [2, 6.3, 10])
        self.assertEqual([row["start_sec"] for row in rows], [0, 2, 6.3])

    def test_c06_beat_scene_alignment_quantizes_30fps_and_avoids_scene_repeats(self) -> None:
        aligned = align_beats_to_scenes_and_speech(
            [
                {"role": "hook", "voice_over": "Cứu 2 ngư dân gặp nạn"},
                {"role": "context", "voice_over": "Tàu cá bị sóng đánh chìm"},
                {"role": "evidence", "voice_over": "Biên phòng điều ca nô ứng cứu"},
                {"role": "payoff", "voice_over": "Cả hai ngư dân được đưa vào bờ an toàn"},
            ],
            scenes=[
                {"index": 0, "start_sec": 0.0, "end_sec": 8.0, "visual_interest_score": 45.0},
                {"index": 1, "start_sec": 8.0, "end_sec": 18.0, "visual_interest_score": 60.0},
                {"index": 2, "start_sec": 18.0, "end_sec": 30.0, "visual_interest_score": 88.0},
                {"index": 3, "start_sec": 30.0, "end_sec": 45.0, "visual_interest_score": 70.0},
            ],
            audio_duration_sec=16.0,
            source_duration_sec=45.0,
            fps=30,
        )
        self.assertLessEqual(aligned["max_frame_drift_sec"], 1.0 / 30.0 + 1e-4)
        self.assertFalse(aligned["loop_required"])
        self.assertEqual(aligned["distinct_scene_count"], 4)
        # Hook must pick the highest-interest scene (index 2, score 88.0)
        self.assertEqual(aligned["beats"][0]["source_scene"]["scene_index"], 2)

    def test_c04_inspector_and_ab_sheet_generator(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            v_a = _make_test_video(os.path.join(tmpdir, "a.mp4"), width=1080, height=1920, duration=4.0, fps=30)
            v_b = _make_test_video(os.path.join(tmpdir, "b.mp4"), width=1080, height=1920, duration=4.0, fps=30)
            rep = inspect_video_quality_100(v_b, encode_passes=1)
            self.assertGreaterEqual(rep.total_score, 0)
            self.assertLessEqual(rep.total_score, 100)
            self.assertIn(rep.decision, {"PASS", "REVIEW", "REJECT"})

            out_dir = os.path.join(tmpdir, "sheets")
            sheets = generate_ab_comparison_frames(
                v_a, v_b, [("open", 1.0), ("mid", 2.5)], out_dir, prefix="unit_ab"
            )
            self.assertEqual(len(sheets["pairs"]), 2)
            self.assertTrue(os.path.isfile(sheets["contact_sheet"]))

    def test_competitor_intro_frame_is_automatically_stripped_by_layout_planner_and_caught_by_qa(self) -> None:
        from unittest.mock import patch
        from shared.core.video.frame_detector import FrameDetectionResult

        fake_fd = FrameDetectionResult(
            has_frame=True,
            intro_frame_end_sec=6.5,
            intervals=[(0.0, 6.5)],
            coverage_ratio=0.24,
            full_frame_mode=False,
            duration_sec=27.0,
            confidence=0.92,
            frame_mode="intro_only",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _make_test_video(os.path.join(tmpdir, "src_comp.mp4"), width=720, height=1280, duration=20.0, fps=20)
            with patch("shared.core.video.layout_planner.detect_competitor_frame_timeline", return_value=fake_fd):
                plan = plan_video_layout(src, hook_duration=4.0, body_start_sec=0.0, channel_id="Adsupnews")
            self.assertTrue(plan.competitor_frame_detected)
            self.assertEqual(plan.competitor_frame_mode, "intro_only")
            self.assertGreaterEqual(plan.recommended_body_start_sec, 6.6)
            self.assertGreaterEqual(plan.intro_start_sec, plan.recommended_body_start_sec)

            # QA inspector MUST reject if body_start_sec < intro_frame_end_sec OR empty vague clickbait copy
            with patch("shared.core.video.ab_inspector.detect_competitor_frame_timeline", return_value=fake_fd):
                leaked = inspect_video_quality_100(
                    src,
                    source_video_path=src,
                    body_start_sec=0.0,
                    hook_duration_sec=4.0,
                    hook_text="KHOẢNH KHẮC ĐÁNG CHÚ Ý ĐANG GÂY XÔN XAO MẠNG XÃ HỘI",
                    script_text="Đoạn clip ghi lại diễn biến bất ngờ thu hút hàng trăm nghìn lượt xem.",
                )
                clean = inspect_video_quality_100(
                    src,
                    source_video_path=src,
                    body_start_sec=6.65,
                    hook_duration_sec=4.0,
                    hook_text="MÂY VÀNG PHỦ KÍN ĐỈNH NÚI LÚC HOÀNG HÔN TẠI THÀNH PHỐ LAI CHÂU",
                    script_text="Khung cảnh mây núi hòa quyện ánh nắng cuối ngày tại thành phố Lai Châu.",
                )
            self.assertEqual(leaked.decision, "REJECT")
            self.assertTrue(leaked.metrics["competitor_frame_leaked"])
            self.assertTrue(any(d["code"] == "COMPETITOR_FRAME_LEAKED" for d in leaked.defects))
            self.assertTrue(any(d["code"] == "VAGUE_EMPTY_HOOK_COPY" for d in leaked.defects))
            self.assertFalse(clean.metrics["competitor_frame_leaked"])
            self.assertEqual(clean.metrics["vague_copy_hits"], [])




class TestEditorialCut(unittest.TestCase):
    def test_exact_script_across_beats_and_no_overlap(self):
        from pathlib import Path
        from shared.core.video.editorial_cut import write_script_captions
        from shared.core.video.video_qa import verify_audio_subtitle_sync

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vi.ass"
            beats = [{"voice_over": "Sáu chiếc Ford Mustang Mach-E."},
                     {"voice_over": "Những người khác cũng tới giúp. Đoạn phim dừng ở đó."}]
            write_script_captions(beats, path, [2.88, 3.2])
            data = path.read_text()
            self.assertIn("Mach-E", data)
            self.assertIn("0:00:02.88", data)
            self.assertTrue(verify_audio_subtitle_sync(6.08, path)["sync_ok"])
            self.assertEqual(verify_audio_subtitle_sync(6.08, path)["max_end_sec"], 6.08)

    def test_caption_groups_keep_all_words_and_limit_lines(self):
        from shared.core.video.editorial_cut import caption_groups

        text = "Chỉ vài giây sau cú ngã, nhiều người đã chạy đến giữa ngã tư."
        groups = caption_groups(text)
        self.assertEqual(" ".join(line for group in groups for line in group), text)
        self.assertTrue(all(len(group) <= 2 and len(" ".join(group).split()) >= 4 for group in groups))

    def test_article_input_is_not_overwritten(self):
        from pathlib import Path
        from PIL import Image
        from shared.core.video.editorial_cut import _panel

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "chart.png"
            chart = Image.new("RGB", (900, 400), "white")
            chart.paste("red", (0, 0, 15, 400))
            chart.paste("blue", (885, 0, 900, 400))
            chart.save(p)
            original = p.read_bytes()
            panel = _panel({}, 0, 1, "Nguồn", "Ô tô", p)
            self.assertEqual(p.read_bytes(), original)
            self.assertEqual(panel.getpixel((30, 827)), (255, 0, 0))
            self.assertEqual(panel.getpixel((1047, 827)), (0, 0, 255))

    def test_overlap_blocks_video_qa(self):
        from pathlib import Path
        from shared.core.video.video_qa import evaluate_video_qa

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.ass"
            p.write_text("Dialogue: 0,0:00:01.00,0:00:02.12,Default,,0,0,0,,a\n"
                         "Dialogue: 0,0:00:02.10,0:00:03.00,Default,,0,0,0,,b\n")
            result = evaluate_video_qa({}, analysis_log="", decode_ok=True, subtitle_ass_path=str(p))
            self.assertIn("SUBTITLE_TIMING_INVALID", result.blocking_errors)


if __name__ == "__main__":
    unittest.main()
