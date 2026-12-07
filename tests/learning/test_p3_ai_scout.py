"""P3 Acceptance Tests: AI Scout Relative Viral Score, Market/Competitor Filter & Pattern-Only Originality (#15-#17)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.core.editorial.editorial_writer import polish_editorial_content
from shared.core.learning.knowledge_harvester import (
    KnowledgeHarvester,
    compute_relative_viral_score,
    detect_text_language,
    evaluate_competitor_market_fit,
    rank_competitor_videos,
)
from shared.core.learning.knowledge_vault import KnowledgeVault
from shared.core.quality.originality_guard import (
    check_prepublish_similarity,
    sanitize_competitor_pattern_card,
)
from shared.core.quality.quality_gate import evaluate_editorial_quality


class P3AIScoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "knowledge_vault.db"
        self.vault = KnowledgeVault(db_path=self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------------
    # P3 #15: Relative Viral Score per Channel (Median, Age, Engagement)
    # ------------------------------------------------------------------
    def test_p3_15_relative_viral_score_small_channel_100k_beats_mega_channel_1m(self) -> None:
        now = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)
        ts_24h = int((now - timedelta(hours=24)).timestamp())
        ts_10d = int((now - timedelta(days=10)).timestamp())

        small_channel_breakout = {
            "video_id": "small-hit",
            "view_count": 100_000,
            "like_count": 6_000,
            "comment_count": 300,
            "share_count": 500,
            "save_count": 400,
            "duration": 45,
            "timestamp": ts_24h,
        }
        mega_channel_routine = {
            "video_id": "mega-normal",
            "view_count": 1_000_000,
            "like_count": 40_000,
            "comment_count": 800,
            "share_count": 1_000,
            "save_count": 1_000,
            "duration": 45,
            "timestamp": ts_24h,
        }

        # Small channel median = 10,000 -> 100k is 10x median!
        # Mega channel median = 1,000,000 -> 1M is 1x median!
        small_res = compute_relative_viral_score(
            small_channel_breakout, channel_median_views=10_000, now=now
        )
        mega_res = compute_relative_viral_score(
            mega_channel_routine, channel_median_views=1_000_000, now=now
        )

        self.assertAlmostEqual(small_res["relative_view_ratio"], 10.0, places=2)
        self.assertAlmostEqual(mega_res["relative_view_ratio"], 1.0, places=2)
        self.assertGreater(
            small_res["viral_score"],
            mega_res["viral_score"] * 5.0,
            "100k breakout on small channel MUST outrank 1M routine video on mega channel!",
        )

        # Age adjustment: fresher video with same views/engagement scores higher than 10-day-old video
        stale_same_views = {**small_channel_breakout, "timestamp": ts_10d}
        stale_res = compute_relative_viral_score(
            stale_same_views, channel_median_views=10_000, now=now
        )
        self.assertGreater(small_res["age_multiplier"], stale_res["age_multiplier"])
        self.assertGreater(small_res["viral_score"], stale_res["viral_score"])

        # Engagement adjustment: high share/save video beats passive low-engagement video with equal views & age
        low_eng_same_views = {
            **small_channel_breakout,
            "like_count": 300,
            "comment_count": 5,
            "share_count": 2,
            "save_count": 2,
        }
        low_eng_res = compute_relative_viral_score(
            low_eng_same_views, channel_median_views=10_000, now=now
        )
        self.assertGreater(small_res["engagement_multiplier"], low_eng_res["engagement_multiplier"])
        self.assertGreater(small_res["viral_score"], low_eng_res["viral_score"])

        # rank_competitor_videos computes median automatically across channel posts
        ranked = rank_competitor_videos(
            [
                {"video_id": "v1", "view_count": 10_000, "like_count": 300, "timestamp": ts_10d, "duration": 35},
                {"video_id": "v2", "view_count": 12_000, "like_count": 400, "timestamp": ts_10d, "duration": 35},
                {"video_id": "v3", "view_count": 95_000, "like_count": 7_500, "share_count": 900, "timestamp": ts_24h, "duration": 42},
                {"video_id": "v4", "view_count": 11_000, "like_count": 350, "timestamp": ts_10d, "duration": 35},
            ],
            now=now,
        )
        self.assertEqual(ranked[0]["video_id"], "v3")
        self.assertGreater(ranked[0]["viral_metrics"]["relative_view_ratio"], 7.0)

    # ------------------------------------------------------------------
    # P3 #16: Competitor Profile Metadata & Market / Industry Filtering
    # ------------------------------------------------------------------
    def test_p3_16_competitor_metadata_and_market_language_industry_filtering(self) -> None:
        self.assertEqual(detect_text_language("Giá vàng SJC tăng mạnh hôm nay tại Hà Nội và TP HCM"), "vi")
        self.assertEqual(detect_text_language("Breaking market news today: how Wall Street stocks reacted to dollar rates"), "en")
        self.assertEqual(detect_text_language("今天股市暴涨投资人关注最新财经动态"), "zh")
        self.assertEqual(detect_text_language("ข่าวเศรษฐกิจวันนี้ตลาดหุ้นไทยปรับตัวขึ้นแรง"), "th")

        def fake_gemini(_prompt: str):
            return (
                {
                    "entries": [
                        {
                            "kind": "competitor_insight",
                            "title": "Công thức mở đầu bằng nghịch lý lãi suất",
                            "hook_structure": "Mở đầu bằng câu nghịch lý trong 2 giây đầu",
                            "narrative_pacing": "Ngắt nhịp 4 giây mỗi luận điểm",
                            "layout_structure": "Hook -> Bối cảnh -> Tác động -> Chốt",
                            "technique": "Đặt câu hỏi tác động trực tiếp túi tiền người xem",
                            "content": "Mở đầu bằng câu nghịch lý về biến động tài chính kèm nhịp cắt 4 giây mỗi ý để giữ chân người xem.",
                            "tags": ["tai chinh", "hook"],
                        }
                    ]
                },
                "gemini-2.5-flash",
            )

        harvester = KnowledgeHarvester(
            db_path=self.db_path,
            tiktok_extract_fn=lambda url, meta=None: {
                "url": url,
                "title": (meta or {}).get("title") or "Test",
                "username": (meta or {}).get("username") or "creator",
                "region": (meta or {}).get("region") or "",
                "views": 150_000,
                "text": (meta or {}).get("text") or "",
                "word_count": 40,
            },
            gemini_fn=fake_gemini,
        )

        # 1) Register competitor with ALL 6 required attributes
        src, created = harvester.add_source(
            channel_id="taichinh24444h",
            url="@taichinh_vn_pro",
            label="Đối thủ Tài chính VN",
            country="VN",
            language="vi",
            topic="tai_chinh_kinh_doanh",
            channel_type="finance_analysis",
            priority=5,
            allowlist=["taichinh_vn_pro", "vang", "lai suat"],
            blocklist=["casino", "ca_do"],
            list_status="allowed",
        )
        self.assertTrue(created)
        self.assertEqual(src["country"], "VN")
        self.assertEqual(src["language"], "vi")
        self.assertEqual(src["topic"], "tai_chinh_kinh_doanh")
        self.assertEqual(src["channel_type"], "finance_analysis")
        self.assertEqual(src["priority"], 5)
        self.assertIn("taichinh_vn_pro", src["allowlist"])
        self.assertIn("casino", src["blocklist"])
        self.assertEqual(src["list_status"], "allowed")

        # 2) Foreign region (US) content MUST NOT enter vault!
        us_out = harvester.harvest_single_url(
            channel_id="taichinh24444h",
            url="https://www.tiktok.com/@wallstreet_daily/video/90001",
            candidate_meta={
                "username": "wallstreet_daily",
                "region": "US",
                "title": "Wall Street gold price rally",
                "text": "Breaking market news today: how Wall Street stocks and gold prices reacted after Federal Reserve decision in New York.",
            },
        )
        self.assertEqual(us_out["status"], "skipped_market_filter")
        self.assertEqual(us_out["filter_reason"], "outside_vietnam_market")
        self.assertEqual(self.vault.list_entries(channel_id="taichinh24444h", include_global=False), [])

        # 3) English-language video (even without region tag) MUST NOT enter vault!
        en_out = harvester.harvest_single_url(
            channel_id="taichinh24444h",
            url="https://www.tiktok.com/@global_macro/video/90002",
            candidate_meta={
                "username": "global_macro",
                "title": "Why interest rates will change your mortgage",
                "text": "Today we look at why interest rates and market inflation will change your savings account and investment portfolio this year.",
            },
        )
        self.assertEqual(en_out["status"], "skipped_market_filter")
        self.assertEqual(en_out["filter_reason"], "non_vietnamese_language")
        self.assertEqual(self.vault.list_entries(channel_id="taichinh24444h", include_global=False), [])

        # 4) Off-industry Vietnamese video (cooking recipe into finance channel) MUST NOT enter vault!
        off_ind_out = harvester.harvest_single_url(
            channel_id="taichinh24444h",
            url="https://www.tiktok.com/@bepnha_vn/video/90003",
            candidate_meta={
                "username": "bepnha_vn",
                "region": "VN",
                "title": "Cách nấu bún bò Huế thơm ngon chuẩn vị tại nhà",
                "text": "Hôm nay mình hướng dẫn công thức nấu ăn món bún bò Huế với nồi nước dùng xương hầm, mắm ruốc, sả ớt và nguyên liệu gia vị siêu dễ làm trong bếp.",
            },
        )
        self.assertEqual(off_ind_out["status"], "skipped_off_topic")
        self.assertEqual(off_ind_out["filter_reason"], "off_topic_industry")
        self.assertEqual(self.vault.list_entries(channel_id="taichinh24444h", include_global=False), [])

        # 5) Excluded competitor (list_status='excluded') is blocked immediately at source level!
        harvester.update_source(src["id"], list_status="excluded")
        excl_out = harvester.harvest_source(src["id"])
        self.assertEqual(excl_out["status"], "skipped_market_filter")
        self.assertEqual(excl_out["filter_reason"], "excluded_competitor")

        # 6) Valid VN + Vietnamese + Finance competitor passes cleanly!
        fit_ok = evaluate_competitor_market_fit(
            channel_id="taichinh24444h",
            url="https://www.tiktok.com/@taichinh_vn_pro/video/90004",
            title="Vì sao giá vàng SJC chênh lệch lớn với vàng nhẫn hôm nay",
            text="Phân tích nguyên nhân chênh lệch giá vàng SJC và lãi suất tiết kiệm ngân hàng tại Việt Nam ảnh hưởng trực tiếp tới người gửi tiền.",
            source_meta={**src, "list_status": "allowed"},
            candidate_meta={"username": "taichinh_vn_pro", "region": "VN"},
        )
        self.assertTrue(fit_ok["passed"])

    # ------------------------------------------------------------------
    # P3 #17: Pattern-Only Storage & Pre-Publish Similarity / Rewrite Guard
    # ------------------------------------------------------------------
    def test_p3_17_pattern_only_vault_no_raw_dialogue_and_prepublish_similarity_guard(self) -> None:
        raw_competitor_dialogue = (
            "VIDEO TIKTOK VIRAL CỦA ĐỐI THỦ (@beatvn):\n"
            "- Caption / Hook hiển thị: Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ khiến người dân khổ sở.\n"
            "- Lời thoại đầy đủ (Transcript Whisper):\n"
            "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ khiến hàng nghìn người dân đi làm muộn giờ "
            "và phải leo lên vỉa hè tìm lối thoát giữa trời mưa lớn kéo dài liên tục không ngớt."
        )

        # 1) Direct upsert of raw competitor transcript is REJECTED!
        with self.assertRaises(ValueError) as ctx:
            self.vault.upsert_entry(
                channel_id="Adsupnews",
                kind="competitor_insight",
                content=raw_competitor_dialogue,
                source="competitor_video",
            )
        self.assertIn("P3 #17", str(ctx.exception))

        # 2) Distiller blocks copied dialogue cards while keeping clean abstract pattern cards (and strips copied example_text)
        def mixed_copy_and_pattern_gemini(_prompt: str):
            return (
                {
                    "entries": [
                        # Card A: Pure verbatim copy of competitor dialogue -> MUST BE DROPPED!
                        {
                            "kind": "competitor_insight",
                            "title": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng",
                            "content": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ khiến hàng nghìn người dân đi làm muộn giờ và phải leo lên vỉa hè.",
                            "example_text": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ.",
                            "tags": ["giao thong"],
                        },
                        # Card B: Real abstract editorial pattern (but example_text copied competitor -> example stripped!)
                        {
                            "kind": "hook_pattern",
                            "title": "Công thức mở đầu bằng nỗi đau thời gian thực",
                            "hook_structure": "Nêu hậu quả cụ thể theo khung giờ trong 2 giây đầu",
                            "narrative_pacing": "Câu ngắn 10-12 từ, ngắt nhịp mỗi 3.5 giây",
                            "layout_structure": "Hậu quả thực tế -> Nguyên nhân ngắn -> Khuyến nghị tránh kẹt xe",
                            "technique": "Đánh thẳng vào trải nghiệm sát sườn của người đi đường",
                            "content": "Mở đầu bằng hậu quả thời gian thực gắn sát trải nghiệm người đi đường để kéo giữ chân 3 giây đầu.",
                            "example_text": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ khiến người dân đi làm muộn.",
                            "tags": ["hook", "giao thong"],
                        },
                    ]
                },
                "gemini-2.5-flash",
            )

        distilled = self.vault.distill_raw_knowledge(
            channel_id="Adsupnews",
            raw_text=raw_competitor_dialogue,
            source_type="competitor_video",
            source_label="TikTok @beatvn",
            gemini_fn=mixed_copy_and_pattern_gemini,
            allow_heuristic_fallback=False,
        )
        self.assertEqual(distilled["rejected_copy"], 1)
        self.assertEqual(distilled["created"], 1)
        saved = distilled["entries"][0]
        self.assertIn("pattern_only", saved["tags"])
        self.assertIn("Cấu trúc hook:", saved["content"])
        self.assertEqual(saved["example_text"], "")  # Copied example stripped!
        self.assertNotIn("Transcript Whisper", saved["evidence_excerpt"])
        self.assertNotIn("Nguyễn Trãi kẹt cứng suốt ba tiếng", saved["content"])
        self.assertNotIn("Nguyễn Trãi kẹt cứng suốt ba tiếng", saved["evidence_excerpt"])

        # Helper unit check on sanitize_competitor_pattern_card
        self.assertIsNone(
            sanitize_competitor_pattern_card(
                {"content": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ khiến hàng nghìn người dân đi làm muộn."},
                raw_competitor_text=raw_competitor_dialogue,
            )
        )

        # 3) Pre-publish similarity check on output JSON:
        source_article = (
            "Sở Giao thông Vận tải Hà Nội vừa đề xuất phương án phân luồng lại nút giao Ngã Tư Sở "
            "trong khung giờ cao điểm sáng từ 6 giờ 30 đến 9 giờ nhằm giảm tình trạng ùn tắc kéo dài. "
            "Theo tính toán, lưu lượng xe qua nút giao này hiện vượt gấp ba lần thiết kế ban đầu khiến "
            "người tham gia giao thông mất trung bình 25 phút mới di chuyển qua khu vực. "
            "Các chuyên gia đề xuất kết hợp điều chỉnh chu kỳ đèn tín hiệu và mở rộng làn rẽ phải liên tục."
        )
        competitor_ref = (
            "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ khiến hàng nghìn người dân "
            "đi làm muộn giờ và phải leo lên vỉa hè tìm lối thoát giữa trời mưa lớn."
        )

        # Case A: Output copies competitor dialogue -> BLOCKED (`COMPETITOR_COPY_DETECTED`)
        copied_comp_json = {
            "title_tiktok": "Kẹt xe Nguyễn Trãi sáng nay",
            "selected_hook": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ khiến hàng nghìn người dân đi làm muộn!",
            "script_voice": "Người dân phải leo lên vỉa hè tìm lối thoát giữa trời mưa lớn trong khi nút giao Ngã Tư Sở đang quá tải.",
        }
        rep_comp = check_prepublish_similarity(
            copied_comp_json,
            source_article_text=source_article,
            competitor_texts=[competitor_ref],
        )
        self.assertFalse(rep_comp.passed)
        self.assertTrue(any("COMPETITOR_COPY_DETECTED" in e for e in rep_comp.errors))

        # Case B: Output copy-pastes raw source article verbatim without rewriting -> BLOCKED (`SOURCE_VERBATIM_COPY_NOT_REWRITTEN`)
        verbatim_article_json = {
            "title_tiktok": "Phân luồng nút giao Ngã Tư Sở",
            "selected_hook": "Sở Giao thông Vận tải Hà Nội vừa đề xuất phương án phân luồng lại nút giao Ngã Tư Sở trong khung giờ cao điểm sáng.",
            "script_voice": source_article,
        }
        rep_verb = check_prepublish_similarity(
            verbatim_article_json,
            source_article_text=source_article,
            competitor_texts=[competitor_ref],
        )
        self.assertFalse(rep_verb.passed)
        self.assertFalse(rep_verb.rewritten_from_source)
        self.assertTrue(any("SOURCE_VERBATIM_COPY_NOT_REWRITTEN" in e for e in rep_verb.errors))

        # Case C: Output is completely rewritten in spoken newsroom style from source article -> PASSED!
        rewritten_json = {
            "title_tiktok": "Ngã Tư Sở sắp đổi luồng giờ cao điểm sáng để cắt 25 phút kẹt xe",
            "selected_hook": "Qua Ngã Tư Sở mất tận 25 phút mỗi sáng, Hà Nội vừa đưa ra phương án phân luồng mới!",
            "script_voice": (
                "Áp lực xe cộ tại điểm nóng này đã vượt gấp ba lần sức chứa thiết kế, biến mỗi khung giờ "
                "từ 6 giờ 30 đến 9 giờ thành nỗi ám ảnh của người đi làm. Cơ quan giao thông Thủ đô đang "
                "tính lại chu kỳ đèn đỏ kết hợp mở thêm làn rẽ phải thông suốt để giải phóng dòng xe dồn ứ. "
                "Nếu triển khai đồng bộ, người đi qua cửa ngõ phía Tây sẽ rút ngắn đáng kể thời gian chờ đợi."
            ),
        }
        rep_ok = check_prepublish_similarity(
            rewritten_json,
            source_article_text=source_article,
            competitor_texts=[competitor_ref],
        )
        self.assertTrue(rep_ok.passed, msg=rep_ok.to_dict())
        self.assertTrue(rep_ok.rewritten_from_source)
        self.assertLess(rep_ok.competitor_max_similarity, 0.30)

        # Case C2: Rewritten news script containing one 16-syllable official phrase from source -> PASSED!
        rewritten_with_official_phrase = {
            "title_tiktok": "Ngã Tư Sở sắp đổi luồng giờ cao điểm sáng",
            "selected_hook": "Qua nút giao phía Tây Hà Nội mất tận 25 phút mỗi sáng, phương án mới sắp được thử nghiệm!",
            "script_voice": (
                "Sở Giao thông Vận tải Hà Nội vừa đề xuất phương án phân luồng lại nút giao Ngã Tư Sở "
                "sau khi lưu lượng xe thực tế vượt xa sức chứa ban đầu gấp nhiều lần. "
                "Thay vì để phương tiện dồn ứ kéo dài gần nửa tiếng mỗi sáng, cơ quan quản lý muốn tính lại "
                "thời gian đèn tín hiệu và mở lối rẽ phải thông thoáng hơn để giải tỏa nhanh dòng xe."
            ),
        }
        rep_phrase = check_prepublish_similarity(
            rewritten_with_official_phrase,
            source_article_text=source_article,
            competitor_texts=[competitor_ref],
        )
        self.assertTrue(rep_phrase.passed, msg=rep_phrase.to_dict())
        self.assertTrue(rep_phrase.rewritten_from_source)

        # Case D: Quality gate rejects when originality_report fails!
        fake_val_ok = mock.Mock(
            passed=True,
            errors=[],
            warnings=[],
            score_breakdown={"hook": 22, "clarity": 14, "evidence": 18},
        )
        qg_fail = evaluate_editorial_quality(
            {
                "topic_fit": True,
                "should_make_video": True,
                "audience_payoff": "Biết phương án phân luồng mới",
                "beats": [{"role": "payoff", "visual_query": "nút giao Ngã Tư Sở giờ cao điểm", "must_show": True}],
            },
            validation_report=fake_val_ok,
            originality_report=rep_comp,
            threshold=60,
        )
        self.assertFalse(qg_fail.passed)
        self.assertTrue(any("COMPETITOR_COPY_DETECTED" in r for r in qg_fail.reasons))

        # Case E: Editorial writer Chốt 5 blocks polished output that copies competitor verbatim!
        draft = {
            "schema_version": 1,
            "source_type": "article",
            "story_type": "explainer",
            "title_tiktok": "Ngã Tư Sở sắp phân luồng lại",
            "main_idea": "Phân luồng Ngã Tư Sở giảm ùn tắc 25 phút giờ cao điểm.",
            "main_angle": "Giải pháp cắt 25 phút kẹt xe buổi sáng",
            "audience_payoff": "Biết lộ trình thay đổi giờ cao điểm",
            "hook_variants": [
                {"text": "Qua Ngã Tư Sở mất 25 phút mỗi sáng, Hà Nội đổi luồng xe ra sao?", "hook_type": "result", "promise": "xem phương án", "score": 8},
                {"text": "Vì sao nút giao Ngã Tư Sở quá tải gấp 3 lần thiết kế ban đầu?", "hook_type": "conflict", "promise": "xem nguyên nhân", "score": 8},
                {"text": "Người đi làm khung 6 giờ 30 đến 9 giờ cần chú ý làn rẽ mới.", "hook_type": "impact", "promise": "tránh kẹt xe", "score": 8},
            ],
            "selected_hook": "Qua Ngã Tư Sở mất 25 phút mỗi sáng, Hà Nội đổi luồng xe ra sao?",
            "hook": "Qua Ngã Tư Sở mất 25 phút mỗi sáng, Hà Nội đổi luồng xe ra sao?",
            "script_voice": rewritten_json["script_voice"],
            "should_make_video": True,
            "topic_fit": True,
            "beats": [{"beat_number": 1, "role": "hook", "voice_over": "hook", "visual_query": "Ngã Tư Sở"}],
        }
        def copying_polish_gemini(_prompt: str):
            return (
                {
                    "title_tiktok": "Kẹt xe Nguyễn Trãi sáng nay",
                    "main_angle": "Kẹt xe sáng nay",
                    "audience_payoff": "Biết tình trạng kẹt xe",
                    "hook_variants": [
                        {"text": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ!", "hook_type": "result", "promise": "xem kẹt xe", "score": 9},
                        {"text": "Vì sao hàng nghìn người dân đi làm muộn giờ sáng nay?", "hook_type": "conflict", "promise": "xem lý do", "score": 8},
                        {"text": "Người đi đường phải leo lên vỉa hè tìm lối thoát giữa trời mưa lớn.", "hook_type": "impact", "promise": "tránh ùn tắc", "score": 8},
                    ],
                    "selected_hook": "Sáng nay cả tuyến đường Nguyễn Trãi kẹt cứng suốt ba tiếng đồng hồ!",
                    "script_voice": (
                        "Hàng nghìn người dân đi làm muộn giờ và phải leo lên vỉa hè tìm lối thoát giữa trời mưa lớn "
                        "khiến toàn bộ tuyến đường nối về nút giao Ngã Tư Sở rơi vào tình trạng ùn tắc kéo dài suốt buổi sáng. "
                        "Lưu lượng phương tiện qua khu vực hiện vượt gấp ba lần thiết kế ban đầu làm người đi đường mất trung bình "
                        "25 phút mới thoát qua điểm nghẽn trong khung giờ cao điểm từ 6 giờ 30 đến 9 giờ mỗi ngày. "
                        "Trước áp lực đó, cơ quan chức năng đang đề xuất điều chỉnh lại chu kỳ đèn tín hiệu đồng thời mở rộng làn rẽ phải "
                        "liên tục nhằm giảm xung đột dòng xe. Giải pháp mới kỳ vọng sẽ tháo gỡ áp lực cho trục hướng tâm đông đúc này "
                        "ngay khi áp dụng thử nghiệm trong thời gian tới cho toàn bộ người đi làm qua đây."
                    ),
                },
                "gemini-2.5-flash",
            )

        polished_out, polish_meta = polish_editorial_content(
            draft,
            channel_id="Adsupnews",
            source_type="article",
            article_content=source_article,
            competitor_texts=[competitor_ref],
            gemini_fn=copying_polish_gemini,
        )
        self.assertFalse(polish_meta["applied"])
        self.assertIn("originality_guard_blocked", polish_meta["reason"])
        self.assertEqual(polished_out["hook"], draft["hook"])

    def test_p3_fastapi_competitor_profile_and_prepublish_originality_endpoints(self) -> None:
        from adsup_central_hub.backend.routers.learning import router as learning_router

        app = FastAPI()
        app.include_router(learning_router)
        client = TestClient(app)

        with mock.patch(
            "shared.core.knowledge_harvester.KnowledgeHarvester",
            side_effect=lambda *a, **kw: KnowledgeHarvester(db_path=self.db_path),
        ), mock.patch(
            "shared.core.knowledge_vault.DEFAULT_KNOWLEDGE_DB_PATH",
            self.db_path,
        ):
            r_add = client.post(
                "/api/learning/knowledge/sources",
                json={
                    "channel_id": "gbn.car.24h",
                    "url": "@xehay_official",
                    "label": "XeHay Official",
                    "country": "VN",
                    "language": "vi",
                    "topic": "oto_xe_may",
                    "channel_type": "auto_review",
                    "priority": 5,
                    "allowlist": ["xehay_official"],
                    "blocklist": ["quang cao"],
                },
            )
            self.assertEqual(r_add.status_code, 200)
            src = r_add.json()["source"]
            self.assertEqual(src["priority"], 5)
            self.assertEqual(src["channel_type"], "auto_review")

            r_upd = client.patch(
                f"/api/learning/knowledge/sources/{src['id']}",
                json={"list_status": "excluded", "priority": 2},
            )
            self.assertEqual(r_upd.status_code, 200)
            self.assertEqual(r_upd.json()["source"]["list_status"], "excluded")
            self.assertEqual(r_upd.json()["source"]["priority"], 2)

            r_fit = client.post(
                "/api/learning/knowledge/sources/check-fit",
                json={
                    "channel_id": "gbn.car.24h",
                    "url": "https://www.nytimes.com/2026/cars-us.html",
                    "title": "American SUV sales jump",
                    "text": "Today the American auto market reported higher electric SUV sales across Texas and California.",
                },
            )
            self.assertEqual(r_fit.status_code, 200)
            self.assertFalse(r_fit.json()["passed"])

            r_orig = client.post(
                "/api/learning/prepublish/check-originality",
                json={
                    "channel_id": "gbn.car.24h",
                    "source_article_text": "Mẫu xe điện đô thị mới ra mắt tại Hà Nội có phạm vi hoạt động 320 km mỗi lần sạc và giá khởi điểm từ 299 triệu đồng.",
                    "competitor_texts": ["Chiếc xe điện này chạy 320 km mỗi lần sạc khiến nhiều tài xế bất ngờ hoàn toàn."],
                    "content": {
                        "title_tiktok": "Xe điện mới 299 triệu đi được 320 km",
                        "selected_hook": "Chiếc xe điện này chạy 320 km mỗi lần sạc khiến nhiều tài xế bất ngờ hoàn toàn.",
                        "script_voice": "Xe vừa công bố mức giá từ 299 triệu đồng tại Hà Nội.",
                    },
                },
            )
            self.assertEqual(r_orig.status_code, 200)
            self.assertFalse(r_orig.json()["passed"])


if __name__ == "__main__":
    unittest.main()
