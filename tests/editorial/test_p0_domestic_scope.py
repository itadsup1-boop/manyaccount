"""P0 Mandatory Editorial Scope Tests — Chỉ làm tin đời sống trong nước (Việt Nam).

Covers all required acceptance pairs, context disambiguation, >= 3 hidden-OOS cases
(in original audio transcript, on-screen OCR text, and main body/subtitles), preview vs
live execution parity (including keep_all, single-channel, skip_topic_filter=True),
auto-scan source filtering, Hermes/Scout/SourceRanker protection, and final publish gate.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from apps.creator_facebook.facebook_pipeline.hook_mode import prepare_hook_content
from apps.creator_facebook.facebook_pipeline.script_stage import analyze_and_validate_fb_script
from apps.creator_vnego.config import load_vnego_config
from apps.creator_vnego.tuoitre_crawler import TUOITRE_VIDEO_FEEDS
from apps.creator_youtube import youtube_pipeline as yt_pipe
from apps.creator_youtube.youtube_pipeline import preview_youtube_source
from shared.application.publish_video.commands import PublishRenderedVideoCommand
from shared.application.publish_video.handlers import PublishVideoHandlers
from shared.core.channels.router import route_vnego_video
from shared.core.editorial.domestic_scope import (
    evaluate_domestic_life_scope,
    evaluate_final_publish_scope,
    evaluate_source_category_scope,
)
from shared.core.learning.channel_learning import load_prompt_learning_bundle
from shared.core.learning.harvester.constants import DEFAULT_KNOWLEDGE_SOURCES
from shared.core.learning.harvester.scout import evaluate_competitor_market_fit
from shared.core.learning.self_learning_critic import (
    _sanitize_playbook_lessons,
    partition_videos_for_learning,
)
from shared.core.learning.source_ranker import score_candidate


class TestP0DomesticEverydayLifeScope(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Exact Accept vs Reject table + context-aware disambiguation
    # ------------------------------------------------------------------
    def test_final_scope_rejects_mixed_location_and_agency_variants(self):
        for title in ("UBND Hà Nội họp về giá rau", "CSGT Hà Nội kiểm tra nồng độ cồn",
                      "Ủy ban nhân dân Hà Nội họp về trường học", "Quoc hoi thao luan du thao luat",
                      "Gia đình Hà Nội du lịch tại Nhật Bản", "Cả nhà ăn sáng ở Paris"):
            with self.subTest(title=title):
                self.assertEqual(evaluate_final_publish_scope(title=title).decision, "REJECT")
        for title in ("Hôm nay có gì mới", "Gia đình đi chợ", "Tin mới tại Hà Nội"):
            self.assertEqual(evaluate_final_publish_scope(title=title).decision, "REVIEW")
        self.assertTrue(evaluate_final_publish_scope(title="Giá rau tại chợ Hà Nội").passed)

    def test_extra_fields_do_not_mask_each_other(self):
        for key in ("title_tiktok", "full_voice_over", "hook", "caption", "subtitle_text", "ocr_text"):
            ai = {"selected_hook": "Chuyện gia đình", key: "Quốc hội thảo luận dự thảo luật"}
            decision = evaluate_final_publish_scope(title="Giá rau tại chợ Hà Nội", ai_result=ai)
            self.assertEqual(decision.decision, "REJECT", key)

    def test_no_upload_without_consistent_qa(self):
        from unittest.mock import Mock
        publisher = Mock()
        handler = PublishVideoHandlers(publishing_service=publisher)
        for verdict, report in (("", None), ("PASS", None), ("UNKNOWN", None), ("PASS", {"passed": False}),
                                ("PASS", {"passed": True, "final_decision": "REJECT"}),
                                ("PASS", {"passed": True, "blocking_errors": ["WATERMARK_DETECTED"]})):
            cmd = PublishRenderedVideoCommand("x", {"title_tiktok": "Bữa cơm gia đình tại Hà Nội"},
                                              "", "news", qa_decision=verdict, qa_result=report)
            self.assertFalse(handler.handle_publish_rendered_video(cmd)["uploaded"])
        publisher.publish_rendered_video.assert_not_called()

    def test_ocr_samples_each_scene_and_regular_intervals(self):
        from shared.core.editorial.domestic_scope import extract_onscreen_text_from_video
        from unittest.mock import Mock
        import numpy as np

        cap = Mock()
        cap.read.return_value = (True, np.zeros((80, 160, 3), dtype=np.uint8))
        result = SimpleNamespace(returncode=0, stdout=b"normal text", stderr=b"")
        with (patch("cv2.VideoCapture", return_value=cap),
              patch("shared.core.video.scene_analyzer.detect_scene_cuts",
                    return_value=([(0, 0.7), (0.7, 12)], 12, 160, 80)),
              patch("shared.core.editorial.domestic_scope._ocr_runtime", return_value=("ocr", {})),
              patch("subprocess.run", return_value=result)):
            self.assertEqual(extract_onscreen_text_from_video("test.mp4"), ("normal text", False))
            self.assertEqual(cap.read.call_count, 7)
            cap.release.assert_called_once()

    def test_partial_ocr_stops_upload(self):
        with patch("shared.core.editorial.domestic_scope.extract_onscreen_text_from_video",
                   return_value=("Bữa cơm gia đình tại Hà Nội", True)) as scan:
            result = evaluate_final_publish_scope(video_path=__file__, ocr_text="Có chữ gốc")
            scan.assert_called_once()
            self.assertEqual(result.decision, "REVIEW")

    def test_required_accept_and_reject_pairs(self) -> None:
        accept_cases = [
            "Một gia đình đi chợ với 150.000 đồng chuẩn bị được những món gì",
            "Chi phí thực tế sau một năm nuôi xe gia đình",
            "Học sinh làm đồ dùng từ vật liệu tái chế",
            "Người trẻ cải tạo phòng trọ nhỏ",
            "Chuyện hậu trường một bộ phim Việt",
            "Luật chơi cầu lông cơ bản cho người mới tập cuối tuần",
        ]
        for title in accept_cases:
            with self.subTest(accept=title):
                dec = evaluate_domestic_life_scope(title=title, stage="pre_download")
                self.assertEqual(dec.decision, "ALLOW", msg=dec.to_dict())
                self.assertTrue(dec.passed)

        reject_cases = [
            "Quy định mới về giá hoặc trợ cấp",
            "Thay đổi mức phạt, đăng kiểm hoặc thủ tục sang tên",
            "Quyết định thay đổi học phí, tuyển sinh",
            "Tranh chấp hợp đồng thuê nhà và hướng dẫn kiện",
            "Phát ngôn chính trị, vụ kiện hoặc điều tra liên quan nghệ sĩ",
            "Mức phạt mới khi đi xe máy trong nội đô",
        ]
        for title in reject_cases:
            with self.subTest(reject=title):
                dec = evaluate_domestic_life_scope(title=title, stage="pre_download")
                self.assertEqual(dec.decision, "REJECT", msg=dec.to_dict())
                self.assertFalse(dec.passed)
                self.assertTrue(dec.evidence, msg="Phải ghi rõ bằng chứng loại")
                # Channel router MUST reject globally — NEVER reroute to Adsupnews!
                routed = route_vnego_video(title=title, use_ai=False)
                self.assertTrue(routed["should_skip"], msg=routed)
                self.assertEqual(routed["channel_id"], "")

    def test_context_exemption_badminton_rules_vs_traffic_fines(self) -> None:
        badminton = evaluate_domestic_life_scope(
            title="Giải thích luật chơi cầu lông đôi nam nữ phong trào cho người mới",
            stage="pre_render",
        )
        self.assertEqual(badminton.decision, "ALLOW", msg=badminton.to_dict())
        self.assertIn("luật chơi cầu lông", badminton.context_exemptions)

        fine = evaluate_domestic_life_scope(
            title="Mức phạt mới khi đi xe giúp người dân tránh mất tiền oan mỗi ngày",
            stage="pre_render",
        )
        self.assertEqual(fine.decision, "REJECT", msg=fine.to_dict())

    # ------------------------------------------------------------------
    # 2. >= 3 innocent-title cases where blocked content hides in:
    #    (a) original audio transcript, (b) on-screen OCR text, (c) main body/subtitles
    # ------------------------------------------------------------------
    def test_hidden_oos_in_audio_ocr_and_main_body_are_all_rejected(self) -> None:
        # Case A: Innocent title, blocked content hidden in original audio transcript
        hidden_audio = evaluate_domestic_life_scope(
            title="Một buổi sáng nhộn nhịp tại khu chợ dân sinh ở Hà Nội",
            transcript=(
                "Người bán hàng và khách đi chợ hôm nay bàn tán xôn xao về nghị định mới "
                "tăng mức phạt hành chính đối với người dừng đỗ xe sai nơi quy định."
            ),
            stage="pre_render",
        )
        self.assertEqual(hidden_audio.decision, "REJECT", msg=hidden_audio.to_dict())
        self.assertTrue(any(e["field"] == "transcript" for e in hidden_audio.evidence))

        # Case B: Innocent title, blocked content hidden in on-screen OCR text
        hidden_ocr = evaluate_domestic_life_scope(
            title="Khung cảnh trước cổng tòa nhà quen thuộc cuối tuần tại TP.HCM",
            transcript="Hôm nay thời tiết cuối tuần mát mẻ và nhiều người đi ngang qua.",
            ocr_text="KHẨN: CÔNG AN KHỞI TỐ VỤ ÁN LỪA ĐẢO CHIẾM ĐOẠT TÀI SẢN",
            stage="pre_render",
        )
        self.assertEqual(hidden_ocr.decision, "REJECT", msg=hidden_ocr.to_dict())
        self.assertTrue(any(e["field"] == "ocr_text" for e in hidden_ocr.evidence))

        # Case C: Innocent title, blocked content hidden in main body / subtitles
        hidden_body = evaluate_domestic_life_scope(
            title="Kinh nghiệm chọn phòng trọ nhỏ cho sinh viên mới nhập học",
            body=(
                "Khi phát sinh tranh chấp hợp đồng thuê nhà với chủ trọ, người thuê cần chuẩn bị "
                "đơn kiện và thực hiện hướng dẫn kiện ra tòa án nhân dân theo đúng thủ tục."
            ),
            stage="pre_render",
        )
        self.assertEqual(hidden_body.decision, "REJECT", msg=hidden_body.to_dict())
        self.assertTrue(any(e["field"] == "body" for e in hidden_body.evidence))

    def test_insufficient_data_unscanned_ocr_and_unverified_community_trigger_review(self) -> None:
        # Sparse title -> REVIEW (halt automatic publish)
        sparse = evaluate_domestic_life_scope(title="Clip mới", stage="pre_download")
        self.assertEqual(sparse.decision, "REVIEW")
        self.assertFalse(sparse.passed)

        # Unscanned burned-in text on video frame -> REVIEW
        unscanned = evaluate_domestic_life_scope(
            title="Một góc phố cuối tuần ở Đà Nẵng",
            transcript="Cảnh đường phố rất đông vui và nhiều quán ăn.",
            ocr_text="",
            has_unscanned_onscreen_text=True,
            stage="pre_render",
        )
        self.assertEqual(unscanned.decision, "REVIEW")
        self.assertFalse(unscanned.passed)

        # Unverified community group source -> REVIEW
        comm = evaluate_domestic_life_scope(
            title="Người trẻ cải tạo phòng trọ nhỏ 15m2 ở Hà Nội",
            transcript="Chi phí sơn lại tường và mua bàn gấp hết chưa tới hai triệu đồng.",
            source_type="group",
            is_community_source=True,
            verified_story=False,
            stage="pre_render",
        )
        self.assertEqual(comm.decision, "REVIEW")
        self.assertFalse(comm.passed)

    # ------------------------------------------------------------------
    # 3. Preview AND Live Run parity (including keep_all, skip_topic_filter, single-channel)
    # ------------------------------------------------------------------
    def test_youtube_preview_blocks_oos_even_in_round_robin_skip_topic_filter_single_channel(self) -> None:
        fake_crawl = {
            "channel_name": "Test Shorts",
            "shorts_url": "https://youtube.com/@test/shorts",
            "scanned_total": 3,
            "skipped_known_count": 0,
            "items": [
                {
                    "video_id": "v_ok",
                    "url": "https://youtube.com/shorts/v_ok",
                    "title": "Một gia đình đi chợ với 150.000 đồng chuẩn bị được những món gì",
                    "description": "",
                    "duration": 35,
                },
                {
                    "video_id": "v_reject",
                    "url": "https://youtube.com/shorts/v_reject",
                    "title": "Thay đổi mức phạt, đăng kiểm hoặc thủ tục sang tên xe",
                    "description": "",
                    "duration": 35,
                },
                {
                    "video_id": "v_review",
                    "url": "https://youtube.com/shorts/v_review",
                    "title": "Video mới",
                    "description": "",
                    "duration": 20,
                },
            ],
        }
        source = {
            "id": "yt_test",
            "channel_url": "https://youtube.com/@test",
            "distribution_mode": "round_robin",
            "skip_topic_filter": True,
            "target_channels": ["gbn.car.24h"],
            "max_videos_per_run": 5,
        }
        with (
            patch("apps.creator_youtube.youtube_pipeline.load_youtube_history", return_value=[]),
            patch("apps.creator_youtube.youtube_pipeline.crawl_youtube_shorts", return_value=fake_crawl),
        ):
            preview = preview_youtube_source(source)

        by_id = {it["video_id"]: it for it in preview["items"]}
        self.assertEqual(by_id["v_ok"]["status"], "ready")
        self.assertEqual(by_id["v_ok"]["planned_channels"], ["gbn.car.24h"])
        self.assertEqual(by_id["v_reject"]["status"], "scope_rejected")
        self.assertEqual(by_id["v_reject"]["planned_channels"], [])
        self.assertEqual(by_id["v_review"]["status"], "scope_review")
        self.assertEqual(by_id["v_review"]["planned_channels"], [])

    def test_keep_all_mode_still_blocks_hidden_oos_audio_before_render(self) -> None:
        lifecycle = SimpleNamespace(advance=lambda *_a, **_k: None)
        res = analyze_and_validate_fb_script(
            lifecycle=lifecycle,
            video={
                "url": "https://facebook.com/watch/?v=999",
                "caption": "Góc đường buổi sáng ở Sài Gòn",
            },
            source={
                "source_name": "Test Page",
                "source_type": "page",
                "id_tiktok": "Adsupnews",
                "edit_mode": "keep_all",
                "skip_topic_filter": True,
            },
            dl={"path": ""},
            caption="Góc đường buổi sáng ở Sài Gòn",
            whisper_transcript="Từ tháng sau áp dụng mức phạt mới khi đi xe máy không bật xi nhan.",
            rights=SimpleNamespace(passed=True),
        )
        self.assertEqual(res["status"], "skip")
        self.assertEqual(res["scope_decision"]["decision"], "REJECT")

    def test_final_publish_handler_stops_rejected_and_review_and_allows_domestic_life(self) -> None:
        class _FakePublisher:
            def __init__(self) -> None:
                self.calls = 0

            def publish_rendered_video(self, **_kwargs):
                self.calls += 1
                return {"drive_link": "https://drive.google.com/file/d/ok", "row": 1}

        from unittest.mock import patch
        scan = patch("shared.core.editorial.domestic_scope.extract_onscreen_text_from_video",
                     return_value=("", False))
        scan.start()
        self.addCleanup(scan.stop)
        pub = _FakePublisher()
        handler = PublishVideoHandlers(publishing_service=pub)

        # Hidden OOS inside subtitle_text -> BLOCKED before upload
        bad_cmd = PublishRenderedVideoCommand(
            local_video_path="/tmp/fake.mp4",
            ai_result={
                "title_tiktok": "Một buổi sáng đi làm ở Hà Nội",
                "hook": "Một buổi sáng đi làm ở Hà Nội",
                "script_voice": "Đường phố rất đông đúc.",
            },
            source_url="https://example.com/v1",
            channel_id="Adsupnews",
            qa_decision="PASS",
            qa_result={"final_decision": "PASS", "passed": True},
            metadata={
                "subtitle_text": "Cục CSGT thông báo tăng mức phạt nguội theo nghị định mới.",
            },
        )
        out_bad = handler.handle_publish_rendered_video(bad_cmd)
        self.assertFalse(out_bad["uploaded"])
        self.assertEqual(out_bad["status"], "scope_rejected")
        self.assertEqual(pub.calls, 0)

        # Insufficient text -> REVIEW (halted before auto-publish)
        thin_cmd = PublishRenderedVideoCommand(
            local_video_path="/tmp/fake.mp4",
            ai_result={"title_tiktok": "Clip hay", "hook": "", "script_voice": ""},
            source_url="https://example.com/v2",
            channel_id="Adsupnews",
            qa_decision="PASS",
            qa_result={"final_decision": "PASS", "passed": True},
        )
        out_thin = handler.handle_publish_rendered_video(thin_cmd)
        self.assertFalse(out_thin["uploaded"])
        self.assertEqual(out_thin["status"], "scope_review")
        self.assertEqual(pub.calls, 0)

        # Valid domestic everyday life -> PASSES scope gate & uploads
        good_cmd = PublishRenderedVideoCommand(
            local_video_path="/tmp/fake.mp4",
            ai_result={
                "title_tiktok": "Chi phí thực tế sau một năm nuôi xe gia đình tại Hà Nội",
                "hook": "Chi phí thực tế sau một năm nuôi xe gia đình tại Hà Nội",
                "script_voice": "Tổng tiền gửi xe, bảo dưỡng định kỳ và xăng dầu cả năm khoảng 48 triệu đồng.",
            },
            source_url="https://example.com/v3",
            channel_id="gbn.car.24h",
            qa_decision="PASS",
            qa_result={"final_decision": "PASS", "passed": True},
        )
        out_good = handler.handle_publish_rendered_video(good_cmd)
        self.assertTrue(out_good.get("drive_link"))
        self.assertEqual(pub.calls, 1)

    # ------------------------------------------------------------------
    # 4. Auto-scan source/category filters + Hermes / Scout / SourceRanker
    # ------------------------------------------------------------------
    def test_auto_scan_sources_exclude_politics_law_homepage_and_international(self) -> None:
        vnego_cfg = load_vnego_config()
        self.assertNotIn("discover", vnego_cfg["enabled_categories"])
        self.assertNotIn("quoc-te", vnego_cfg["enabled_categories"])

        tt_paths = [path for path, _label in TUOITRE_VIDEO_FEEDS]
        self.assertNotIn("/video/the-gioi.htm", tt_paths)
        self.assertNotIn("/video/moi-nhat.htm", tt_paths)
        self.assertNotIn("/video/tin-nong.htm", tt_paths)
        self.assertIn("/video/doi-thuong.htm", tt_paths)

        ks_urls = [s["url"] for s in DEFAULT_KNOWLEDGE_SOURCES]
        self.assertFalse(any("phap-luat" in u or "thoi-su" in u for u in ks_urls))

        self.assertFalse(evaluate_source_category_scope(url="https://vnexpress.net/").passed)
        self.assertFalse(evaluate_source_category_scope(url="https://tuoitre.vn/rss/phap-luat.rss").passed)
        self.assertFalse(evaluate_source_category_scope(url="https://baochinhphu.vn/tin-moi").passed)
        comm_cat = evaluate_source_category_scope(url="https://facebook.com/groups/123", source_type="group")
        self.assertTrue(comm_cat.community_discovery_only)

    def test_source_ranker_scout_and_hermes_block_oos_high_view_items(self) -> None:
        # SourceRanker: OOS rejected with score 0 even with 2M views
        ranked_bad = score_candidate(
            {
                "title": "Thay đổi mức phạt mới khi đi xe máy",
                "url": "https://example.com/1",
                "view_count": 2_000_000,
            },
            profile={"topic": "xe gia đình"},
            source_type="tiktok",
        )
        self.assertEqual(ranked_bad.status, "reject")
        self.assertEqual(ranked_bad.total_score, 0)

        # Scout / Harvester market-fit gate blocks OOS Vietnamese viral post
        fit_bad = evaluate_competitor_market_fit(
            channel_id="Adsupnews",
            url="https://www.tiktok.com/@test/video/123",
            title="Công an khởi tố vụ án lừa đảo chiếm đoạt tài sản",
            text="Cơ quan điều tra đã bắt tạm giam bị can.",
        )
        self.assertFalse(fit_bad["passed"])
        self.assertTrue(fit_bad["reason"].startswith("out_of_domestic_scope"))

        # Hermes Critic: drops OOS high-view videos from BOTH on_topic and off_topic_craft
        on_t, craft, dropped = partition_videos_for_learning(
            "Adsupnews",
            [
                {"title": "Xử phạt tài xế vượt đèn đỏ theo nghị định mới", "views": 500_000},
                {"title": "Một gia đình đi chợ với 150.000 đồng chuẩn bị được những món gì", "views": 12_000},
            ],
            enrich_scripts=False,
        )
        self.assertEqual(len(on_t), 1)
        self.assertEqual(len(craft), 0)
        self.assertEqual(dropped, 1)

        # Hermes sanitizer & ChannelLearningStore runtime filter strip OOS legacy lessons/hooks
        sanitized = _sanitize_playbook_lessons(
            "Adsupnews",
            [
                "Thay vì nói 'Xử phạt tài xế vượt đèn đỏ', hãy đổi tiêu đề thành đời sống",
                "Mở đầu bằng con số cụ thể từ bữa cơm gia đình 150.000 đồng",
            ],
        )
        self.assertEqual(len(sanitized), 1)
        self.assertIn("150.000", sanitized[0])

        with tempfile.TemporaryDirectory() as tmpdir:
            cl_path = Path(tmpdir) / "channel_learning.json"
            cl_path.write_text(
                json.dumps(
                    {
                        "Adsupnews": {
                            "channel_id": "Adsupnews",
                            "enabled": True,
                            "status": "ready",
                            "usable_sample_size": 40,
                            "operator_approved": True,
                            "prompt_lessons": [
                                "Thay vì nói 'Xử phạt tài xế', hãy đổi cách kể",
                                "Nêu rõ chi phí thực tế trong 2 giây đầu",
                            ],
                            "winning_hooks": [
                                "Lamborghini hư hỏng tại Ấn Độ, tài xế hối hận.",
                                "Một gia đình đi chợ với 150.000 đồng chuẩn bị được những món gì?",
                            ],
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            bundle = load_prompt_learning_bundle("Adsupnews", path=str(cl_path), enabled=True)
            self.assertEqual(bundle["prompt_lessons"], ["Nêu rõ chi phí thực tế trong 2 giây đầu"])
            self.assertEqual(
                bundle["winning_hooks"],
                ["Một gia đình đi chợ với 150.000 đồng chuẩn bị được những món gì?"],
            )

        # Hook mode rejects OOS hook
        hk = prepare_hook_content(
            {"hook": "Quyết định thay đổi học phí tuyển sinh năm học mới"},
            caption="",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1",
        )
        self.assertFalse(hk.report.passed)
        self.assertIn("DOMESTIC_SCOPE_REJECTED", {e.code for e in hk.report.errors})

    def test_live_youtube_and_vnego_preview_enforce_scope_parity(self) -> None:
        """Both preview and live run stop REJECT & REVIEW (even hidden in audio) and allow valid domestic life."""
        from apps.creator_facebook import fb_pipeline as fb_mod
        from apps.creator_vnego import vnego_pipeline as vnego_pipe
        from apps.creator_youtube import config as yt_cfg

        with tempfile.TemporaryDirectory() as tmpdir:
            sources_path = os.path.join(tmpdir, "youtube_sources.json")
            history_path = os.path.join(tmpdir, "youtube_history.json")
            temp_dir = os.path.join(tmpdir, "tmp")
            with open(sources_path, "w", encoding="utf-8") as fh:
                json.dump(
                    [
                        {
                            "id": "yt_live_test",
                            "name": "Test Shorts",
                            "channel_url": "https://www.youtube.com/@test/shorts",
                            "enabled": True,
                            "distribution_mode": "round_robin",
                            "target_channels": ["Adsupnews"],
                            "skip_topic_filter": True,
                            "edit_mode": "keep_all",
                            "max_videos_per_run": 5,
                            "lookback_days": 0,
                        }
                    ],
                    fh,
                    ensure_ascii=False,
                )

            def fake_crawl(_url, **_kwargs):
                return {
                    "channel_name": "Test Shorts",
                    "shorts_url": _url,
                    "scanned_total": 4,
                    "skipped_known_count": 0,
                    "items": [
                        {
                            "video_id": "v_oos_title",
                            "url": "https://www.youtube.com/shorts/v_oos_title",
                            "title": "Quy định mới về giá và mức trợ cấp cho hộ dân",
                            "duration": 30,
                        },
                        {
                            "video_id": "v_hidden_audio",
                            "url": "https://www.youtube.com/shorts/v_hidden_audio",
                            "title": "Một buổi sáng đi làm bình thường ở Hà Nội",
                            "duration": 30,
                        },
                        {
                            "video_id": "v_sparse_review",
                            "url": "https://www.youtube.com/shorts/v_sparse_review",
                            "title": "Clip hay",
                            "duration": 25,
                        },
                        {
                            "video_id": "v_valid_domestic",
                            "url": "https://www.youtube.com/shorts/v_valid_domestic",
                            "title": "Một gia đình đi chợ với 150.000 đồng chuẩn bị được những món gì",
                            "duration": 35,
                        },
                    ],
                }

            downloaded_ids: list[str] = []
            rendered_ids: list[str] = []

            def fake_dl(item, dl_dir):
                downloaded_ids.append(item["video_id"])
                os.makedirs(dl_dir, exist_ok=True)
                p = os.path.join(dl_dir, f"{item['video_id']}.mp4")
                with open(p, "wb") as fh:
                    fh.write(b"\x00\x00\x00\x18ftypmp42")
                return {"path": p, "title": item["title"], "hash": item["video_id"]}

            def fake_whisper(path, **_kwargs):
                if "v_hidden_audio" in path:
                    return "Cục CSGT thông báo thay đổi mức phạt mới khi đi xe máy từ tháng sau."
                if "v_sparse_review" in path:
                    return ""
                return "Hôm nay gia đình mình đi chợ gần nhà mua thịt, rau và đậu hết đúng 150.000 đồng."

            class FakeFBEngine:
                def _process_one_video(self, *, video, source, on_success=None):
                    rendered_ids.append(video["video_id"])
                    if on_success:
                        on_success("https://drive.google.com/ok", "/tmp/ok.mp4", 1)
                    return True

            with (
                patch.object(yt_cfg, "SOURCES_PATH", sources_path),
                patch.object(yt_cfg, "HISTORY_PATH", history_path),
                patch.object(yt_pipe, "TEMP_DIR", temp_dir),
                patch.object(yt_pipe, "crawl_youtube_shorts", side_effect=fake_crawl),
                patch.object(yt_pipe, "download_youtube_short", side_effect=fake_dl),
                patch.object(yt_pipe, "extract_transcript_from_media", side_effect=fake_whisper),
                patch.object(fb_mod, "FBNewsPipeline", FakeFBEngine),
            ):
                stats = yt_pipe.run_youtube_once(source_ids=["yt_live_test"], limit_override=5)

            # OOS title NEVER downloaded; hidden audio & sparse review NEVER rendered; valid domestic succeeds!
            self.assertNotIn("v_oos_title", downloaded_ids)
            self.assertEqual(rendered_ids, ["v_valid_domestic"])
            self.assertEqual(stats["success"], 1)
            self.assertEqual(stats["skipped"], 3)

        # VNE-GO preview mode enforces exact parity (REJECT / REVIEW / ready)
        sample_vnego = [
            {
                "vid": "1",
                "aid": "a1",
                "title": "Người trẻ cải tạo phòng trọ nhỏ gọn đẹp ở Sài Gòn",
                "description": "Chi phí cải tạo tiết kiệm chỉ vài triệu đồng.",
                "category": "Đời sống",
                "url": "https://vnexpress.net/doi-song/phong-tro-1.html",
            },
            {
                "vid": "2",
                "aid": "a2",
                "title": "Tranh chấp hợp đồng thuê nhà và hướng dẫn kiện ra tòa",
                "description": "Luật sư hướng dẫn thủ tục khởi kiện.",
                "category": "Đời sống",
                "url": "https://vnexpress.net/doi-song/kien-2.html",
            },
            {
                "vid": "3",
                "aid": "a3",
                "title": "Clip ngắn",
                "description": "",
                "category": "Đời sống",
                "url": "https://vnexpress.net/doi-song/ngan-3.html",
            },
        ]
        with (
            patch.object(vnego_pipe, "_crawl_enabled_news_sources", return_value=sample_vnego),
            patch.object(vnego_pipe, "is_vnego_seen", return_value=False),
            patch.object(
                vnego_pipe,
                "check_duplicate_story",
                return_value=type("Dup", (), {"is_duplicate": False, "matched_title": ""})(),
            ),
        ):
            preview_rows = vnego_pipe.preview_vnego_candidates(
                {"enabled_channels": ["Adsupnews"], "use_ai_router": False}
            )
        by_vid = {r["vid"]: r for r in preview_rows}
        self.assertEqual(by_vid["1"]["status"], "ready")
        self.assertEqual(by_vid["2"]["status"], "scope_rejected")
        self.assertEqual(by_vid["3"]["status"], "scope_review")


if __name__ == "__main__":
    unittest.main()
