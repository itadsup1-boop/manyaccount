"""Regression tests for P0 items A01 (Ledger/Analytics), A03 (Vision/Media Honesty), and A04 (QA/Publish Gate)."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from apps.creator_article import media_planner
from apps.creator_facebook.facebook_pipeline.hook_mode import filter_qa_blocking_errors
from shared.application.publish_video.commands import PublishRenderedVideoCommand
from shared.application.publish_video.handlers import PublishVideoHandlers
from shared.core.learning.metrics_collector import load_synced_metrics, normalize_analytics_videos
from shared.core.media.brief_builder import build_visual_search_brief
from shared.core.media.photo_filter import check_context_match
from shared.core.media.readiness import evaluate_job_media_readiness
from shared.core.quality.quality_log import (
    append_quality_event,
    reconcile_production_and_quality_logs,
)
from shared.core.runtime.production_ledger import (
    make_stable_content_id,
    record_production_item,
)
from shared.core.video.video_qa import (
    VideoQAResult,
    compare_source_vs_output_freeze,
    resolve_qa_upload_decision,
)


class _DummyPublishingService:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def publish_rendered_video(self, **kwargs) -> dict:
        self.calls.append(kwargs["local_video_path"])
        return {
            "status": "uploaded",
            "drive_link": f"https://drive.google.com/file/d/mock_{len(self.calls)}/view",
            "sheet_row": 42,
        }


class TestA01LedgerAndMetrics(unittest.TestCase):
    def test_stable_content_id_dedup_and_separate_have_frame_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = Path(tmpdir) / "production_ledger.jsonl"
            cid = make_stable_content_id(
                channel_id="Adsupnews",
                source_type="facebook_page",
                source_url="https://fb.com/video/123",
                title="Cứu 2 ngư dân trên tàu cá",
            )
            self.assertEqual(len(cid), 16)
            row1 = record_production_item(
                channel_id="Adsupnews",
                source_type="facebook_page",
                source_url="https://fb.com/video/123",
                title_tiktok="Cứu 2 ngư dân trên tàu cá",
                have_frame=True,
                have_frame_ai=False,
                have_frame_opencv=True,
                frame_intervals=[[0.0, 4.5]],
                content_id=cid,
                drive_link="https://drive.google.com/file/d/abc/view",
                path=ledger_path,
            )
            row2 = record_production_item(
                channel_id="Adsupnews",
                source_type="facebook_page",
                source_url="https://fb.com/video/123",
                title_tiktok="Cứu 2 ngư dân trên tàu cá",
                have_frame=True,
                have_frame_ai=False,
                have_frame_opencv=True,
                content_id=cid,
                drive_link="https://drive.google.com/file/d/abc/view",
                path=ledger_path,
            )
            self.assertEqual(row1["content_id"], cid)
            self.assertFalse(row1["have_frame_ai"])
            self.assertTrue(row1["have_frame_opencv"])
            self.assertEqual(row1["frame_intervals"], [[0.0, 4.5]])
            self.assertEqual(row2["content_id"], cid)
            lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1, "Duplicate content_id must be idempotent in production ledger")

    def test_reconcile_production_and_quality_logs_detects_exact_deltas(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = os.path.join(tmpdir, "ledger.jsonl")
            qlog_path = os.path.join(tmpdir, "quality_log.jsonl")
            cid1 = make_stable_content_id(
                channel_id="Adsupnews", source_type="youtube", source_url="https://yt/1", title="Bài 1"
            )
            cid2 = make_stable_content_id(
                channel_id="Adsupnews", source_type="facebook_page", source_url="https://fb/2", title="Bài 2"
            )
            record_production_item(
                channel_id="Adsupnews",
                source_type="youtube",
                source_url="https://yt/1",
                title_tiktok="Bài 1",
                content_id=cid1,
                path=ledger_path,
            )
            # Duplicate retry upload for cid1 + orphan failed-after-upload for cid2 + QA failed upload
            append_quality_event(
                "facebook", "YT", 8, "uploaded", item_id="https://yt/1", content_id=cid1, qa={"passed": True}, log_path=qlog_path
            )
            append_quality_event(
                "facebook", "YT", 8, "uploaded", item_id="https://yt/1", content_id=cid1, qa={"passed": True}, log_path=qlog_path
            )
            append_quality_event(
                "facebook", "FB", 7, "uploaded", item_id="https://fb/2", content_id=cid2, qa={"passed": False}, log_path=qlog_path
            )
            append_quality_event(
                "facebook", "FB", 7, "failed", item_id="https://fb/2", content_id=cid2, log_path=qlog_path
            )
            report = reconcile_production_and_quality_logs(
                ledger_path=ledger_path,
                quality_log_path=qlog_path,
            )
            self.assertEqual(report["ledger_total_rows"], 1)
            self.assertEqual(report["quality_uploaded_rows"], 3)
            self.assertEqual(report["row_delta"], 2)
            self.assertEqual(report["duplicate_uploaded_retries"], 1)
            self.assertEqual(report["failed_after_drive_upload"], 1)
            self.assertEqual(report["orphan_uploaded_without_ledger"], 1)
            self.assertEqual(report["qa_failed_but_uploaded"], 1)

    def test_metrics_collector_exact_vs_fuzzy_honest_none_and_staleness(self) -> None:
        ledger = [
            {
                "content_id": "cid_exact_001",
                "video_id": "tt_999",
                "title_tiktok": "Giá vàng tăng mạnh hôm nay vượt mốc lịch sử",
                "hook": "Giá vàng tăng mạnh hôm nay",
                "source_type": "facebook_page",
                "playbook_version": 3,
            },
            {
                "content_id": "cid_fuzzy_002",
                "title_tiktok": "Tuyển Việt Nam thắng kịch tính trên sân vận động Mỹ Đình",
                "hook": "Tuyển Việt Nam thắng kịch tính",
                "source_type": "tiktok",
                "playbook_version": 2,
            },
        ]
        raw_videos = [
            {
                "id": "tt_999",
                "title": "Caption khác hẳn tiêu đề gốc",
                "latestSnapshot": {"viewCount": 5000, "likeCount": 200, "commentCount": 15, "shareCount": 30},
            },
            {
                "id": "tt_888",
                "title": "Tuyển Việt Nam thắng kịch tính trên sân vận động Mỹ Đình mới nhất",
                "latestSnapshot": {"viewCount": 3000, "likeCount": 100, "commentCount": 5, "shareCount": 10},
            },
        ]
        normalized = normalize_analytics_videos(raw_videos, "Adsupnews", ledger)
        by_id = {v["video_id"]: v for v in normalized}
        self.assertEqual(by_id["tt_999"]["match_method"], "exact_id")
        self.assertEqual(by_id["tt_999"]["prompt_attribution"], "ledger_exact_id")
        self.assertEqual(by_id["tt_888"]["match_method"], "fuzzy_title")
        self.assertEqual(by_id["tt_888"]["prompt_attribution"], "ledger_fuzzy_title")
        # Absent per-video metrics MUST remain None (never coerced to 0)
        self.assertIsNone(by_id["tt_999"]["saves"])
        self.assertIsNone(by_id["tt_999"]["retention_6s"])
        self.assertIn("retention_6s", by_id["tt_999"]["missing_fields"])
        self.assertIn("saves", by_id["tt_999"]["missing_fields"])

        # Staleness > 24h warning
        with tempfile.TemporaryDirectory() as tmpdir:
            snap_path = Path(tmpdir) / "synced.json"
            old_ts = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat(timespec="seconds")
            snap_path.write_text(json.dumps({"synced_at": old_ts, "channels": {}, "errors": []}), encoding="utf-8")
            loaded = load_synced_metrics(snap_path, stale_after_hours=24.0)
            self.assertTrue(loaded["is_stale"])
            self.assertGreaterEqual(loaded["sync_age_hours"], 47.0)
            self.assertTrue(bool(loaded["stale_warning"]))

    def test_metrics_template_csv_includes_linkage_columns(self) -> None:
        csv_path = Path(__file__).resolve().parents[2] / "config" / "tiktok_metrics_template.csv"
        with open(csv_path, "r", encoding="utf-8", newline="") as fh:
            header = next(csv.reader(fh))
        for col in ("content_id", "production_job_id", "source_id", "prompt_version", "template_version"):
            self.assertIn(col, header)


class TestA03VisionAndMediaHonesty(unittest.TestCase):
    def test_vision_verify_never_returns_100_or_passed_when_disabled_or_missing_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = os.path.join(tmpdir, "sample.jpg")
            with open(img_path, "wb") as fh:
                fh.write(b"\xff\xd8\xff\xe0" + b"0" * 64)
            with patch.dict(os.environ, {"MEDIA_VISION_VERIFY": "off"}, clear=False):
                res_disabled = media_planner._verify_image_matches_beat_vision(
                    img_path,
                    article_title="Cứu ngư dân tại Quảng Bình",
                    visual_query="rescue fishing boat",
                )
            self.assertFalse(res_disabled["passed"])
            self.assertFalse(res_disabled["verified"])
            self.assertEqual(res_disabled["status"], "unverified")
            self.assertIsNone(res_disabled["score"])

            with patch.dict(os.environ, {"MEDIA_VISION_VERIFY": "on"}, clear=False):
                with patch.object(media_planner, "_load_gemini_vision_key", return_value=""):
                    res_nokey = media_planner._verify_image_matches_beat_vision(
                        img_path,
                        article_title="Cứu ngư dân tại Quảng Bình",
                        visual_query="rescue fishing boat",
                    )
            self.assertFalse(res_nokey["passed"])
            self.assertFalse(res_nokey["verified"])
            self.assertIsNone(res_nokey["score"])
            self.assertNotEqual(res_nokey["score"], 100)

    def test_photo_filter_and_readiness_block_unverified_vision_assets(self) -> None:
        fake_unverified = {
            "passed": False,
            "verified": False,
            "skipped": True,
            "status": "unverified",
            "score": None,
            "reason": "vision_api_unavailable",
        }
        ctx_res = check_context_match(
            {"title": "rescue ship", "description": "coast guard"},
            {"country": "Vietnam", "location": "Quảng Bình", "subject": "tàu cá"},
            vision_check=fake_unverified,
        )
        self.assertFalse(ctx_res["passed"])
        self.assertFalse(ctx_res["verified"])
        self.assertTrue(any("unverified" in r.lower() for r in ctx_res["reasons"]))

        readiness = evaluate_job_media_readiness(
            {"beats": [{"beat_number": 1, "asset_id": "asset_1"}]},
            storyboard={"beats": [{"beat_number": 1, "text": "Câu 1"}]},
            manifest=[
                {
                    "asset_id": "asset_1",
                    "local_path": "/tmp/fake.jpg",
                    "filter_passed": True,
                    "vision_check": fake_unverified,
                }
            ],
        )
        self.assertFalse(readiness["ready_to_render"])

    def test_brief_builder_does_not_fabricate_vietnam_for_international_news(self) -> None:
        brief = build_visual_search_brief(
            {
                "visual_query": "Nvidia AI chip keynote California",
                "voice_over": "Nvidia công bố kiến trúc GPU thế hệ mới tại hội nghị công nghệ toàn cầu.",
            },
            article_context="Tập đoàn Mỹ ra mắt kiến trúc GPU mới cho trung tâm dữ liệu toàn cầu.",
        )
        self.assertNotEqual(brief.get("country"), "Vietnam")


def _make_qa(**overrides) -> VideoQAResult:
    base = dict(
        container_valid=True,
        video_codec="h264",
        resolution="1080x1920",
        aspect_ratio="9:16",
        pixel_format="yuv420p",
        fps=30.0,
        audio_codec="aac",
        audio_sample_rate=44100,
        audio_channels=2,
        decode_ok=True,
        safe_zone_ok=True,
        black_frame_ok=True,
        freeze_frame_ok=True,
        silence_ok=True,
        loudness_ok=True,
        watermark_ok=True,
        passed=True,
        blocking_errors=(),
        warnings=(),
    )
    base.update(overrides)
    return VideoQAResult(**base)


class TestA04QAGateAndSourceStaticCheck(unittest.TestCase):
    def test_facebook_qa_filter_never_ignores_watermark_or_unverified_freeze(self) -> None:
        qa_wm = _make_qa(
            passed=False,
            blocking_errors=("WATERMARK_DETECTED",),
            watermark_ok=False,
        )
        real_wm, downgraded_wm = filter_qa_blocking_errors(
            qa_wm.blocking_errors, preserve_original_audio=True
        )
        self.assertEqual(real_wm, ["WATERMARK_DETECTED"])
        self.assertEqual(downgraded_wm, [])
        self.assertEqual(resolve_qa_upload_decision(qa_wm).final_decision, "REVIEW")

        qa_freeze_unverified = _make_qa(
            passed=False,
            freeze_frame_ok=False,
            blocking_errors=("FREEZE_FRAME_DETECTED",),
            max_freeze_seconds=6.5,
            freeze_intervals=({"start_sec": 2.0, "end_sec": 8.5, "duration_sec": 6.5},),
            source_comparison={"source_static_verified": False},
        )
        real_frz, downgraded_frz = filter_qa_blocking_errors(
            qa_freeze_unverified.blocking_errors, preserve_original_audio=True
        )
        self.assertEqual(real_frz, ["FREEZE_FRAME_DETECTED"])
        self.assertEqual(downgraded_frz, [])
        self.assertEqual(resolve_qa_upload_decision(qa_freeze_unverified).final_decision, "REVIEW")

        qa_freeze_verified_static = _make_qa(
            passed=False,
            freeze_frame_ok=False,
            blocking_errors=("FREEZE_FRAME_DETECTED",),
            max_freeze_seconds=6.5,
            freeze_intervals=({"start_sec": 2.0, "end_sec": 8.5, "duration_sec": 6.5},),
            source_comparison={"source_static_verified": True},
        )
        real_static, downgraded_static = filter_qa_blocking_errors(
            qa_freeze_verified_static.blocking_errors,
            preserve_original_audio=True,
            source_static_verified=True,
        )
        self.assertEqual(real_static, [])
        self.assertEqual(downgraded_static, ["FREEZE_FRAME_DETECTED"])
        self.assertEqual(resolve_qa_upload_decision(qa_freeze_verified_static).final_decision, "PASS")

    def test_compare_source_vs_output_freeze_distinguishes_static_vs_moving_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            static_src = os.path.join(tmpdir, "static_src.mp4")
            moving_src = os.path.join(tmpdir, "moving_src.mp4")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=navy:s=160x160:d=5:r=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", static_src,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=160x160:d=5:r=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", moving_src,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            cmp_static = compare_source_vs_output_freeze(
                static_src, static_src, [{"start_sec": 0.5, "end_sec": 4.5, "duration_sec": 4.0}]
            )
            cmp_moving = compare_source_vs_output_freeze(
                moving_src, moving_src, [{"start_sec": 0.5, "end_sec": 4.5, "duration_sec": 4.0}]
            )
            self.assertTrue(cmp_static["source_static_verified"])
            self.assertFalse(cmp_moving["source_static_verified"])

    def test_publish_handler_blocks_qa_review_reject_and_duplicate_content_id(self) -> None:
        pub_svc = _DummyPublishingService()
        handler = PublishVideoHandlers(publishing_service=pub_svc)

        with tempfile.TemporaryDirectory() as tmpdir:
            mp4 = os.path.join(tmpdir, "out.mp4")
            with open(mp4, "wb") as fh:
                fh.write(b"\x00\x00\x00\x18ftypmp42" + b"0" * 128)

            from unittest.mock import patch
            ocr = patch("shared.core.editorial.domestic_scope.extract_onscreen_text_from_video",
                        return_value=("", False))
            ocr.start()
            self.addCleanup(ocr.stop)
            # 1. Blocked on REVIEW
            res_review = handler.handle_publish_rendered_video(
                PublishRenderedVideoCommand(
                    local_video_path=mp4,
                    ai_result={"title_tiktok": "Gia đình Hà Nội đi chợ 150.000 đồng nấu bữa cơm 4 món"},
                    source_url="https://example.com/v1",
                    channel_id="Adsupnews",
                    content_id="cid_test_001",
                    qa_decision="REVIEW",
                )
            )
            self.assertEqual(res_review["status"], "qa_review")
            self.assertFalse(res_review["uploaded"])
            self.assertEqual(len(pub_svc.calls), 0)

            # 2. Allowed on PASS, then duplicate content_id blocked
            res_ok = handler.handle_publish_rendered_video(
                PublishRenderedVideoCommand(
                    local_video_path=mp4,
                    ai_result={"title_tiktok": "Gia đình Hà Nội đi chợ 150.000 đồng nấu bữa cơm 4 món"},
                    source_url="https://example.com/v1",
                    channel_id="Adsupnews",
                    content_id="cid_test_001",
                    qa_decision="PASS",
                    qa_result={"final_decision": "PASS", "passed": True},
                )
            )
            self.assertTrue(bool(res_ok.get("drive_link")))
            self.assertEqual(len(pub_svc.calls), 1)

            res_dup = handler.handle_publish_rendered_video(
                PublishRenderedVideoCommand(
                    local_video_path=mp4,
                    ai_result={"title_tiktok": "Gia đình Hà Nội đi chợ 150.000 đồng nấu bữa cơm 4 món"},
                    source_url="https://example.com/v1",
                    channel_id="Adsupnews",
                    content_id="cid_test_001",
                    qa_decision="PASS",
                    qa_result={"final_decision": "PASS", "passed": True},
                )
            )
            self.assertTrue(res_dup.get("duplicate_prevented"))
            self.assertEqual(len(pub_svc.calls), 1, "Duplicate content_id must not re-upload to Drive")


if __name__ == "__main__":
    unittest.main()
