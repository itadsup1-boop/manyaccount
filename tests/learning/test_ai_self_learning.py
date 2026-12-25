from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from apps.creator_facebook.facebook_pipeline.hook_mode import build_hook_prompt
from apps.creator_facebook.facebook_pipeline.title_mode import build_title_only_prompt
from shared.core.channel_learning import load_prompt_learning
from shared.core.metrics_collector import (
    compute_public_video_score,
    normalize_analytics_videos,
)
from shared.core.production_ledger import (
    load_production_ledger,
    record_production_item,
)
from shared.core.prompt_builder import build_prompt
from shared.core.self_learning_critic import (
    SelfLearningStore,
    run_critic_for_channel,
)


class AISelfLearningTests(unittest.TestCase):
    def test_production_ledger_and_analytics_attribution_matching(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / "ledger.jsonl"
            record_production_item(
                channel_id="Adsupnews",
                source_type="facebook_page",
                source_name="thanhanh28",
                source_url="https://www.facebook.com/watch/?v=1493706142955240",
                title_tiktok="Anh bán cà chua thu hút người đi đường bằng tiếng rao chân thật",
                hook="Rao cà chua chua lè, người bán lại nhận được thiện cảm",
                script_voice="Giữa dòng xe đông đúc, anh bán cà chua gây chú ý bằng tiếng rao chân thật.",
                story_type="human_story",
                duration_sec=54.9,
                path=ledger_path,
            )
            record_production_item(
                channel_id="Adsupnews",
                source_type="article",
                source_name="vnexpress",
                source_url="https://vnexpress.net/demo-123.html",
                title_tiktok="Hà Nội mở tour đêm Văn Miếu giá 300 nghìn đồng",
                hook="300 nghìn đồng khám phá đêm di sản Văn Miếu",
                script_voice="Tour đêm Văn Miếu Quốc Tử Giám mang lại trải nghiệm mới.",
                story_type="news",
                duration_sec=45.0,
                path=ledger_path,
            )

            rows = load_production_ledger(channel_id="Adsupnews", path=ledger_path)
            self.assertEqual(len(rows), 2)
            self.assertIn("content_tags", rows[0])
            for dim in ("hook_type", "narrative_structure", "visual_type", "pacing_style", "topic_cluster", "source_type"):
                self.assertTrue(rows[0]["content_tags"].get(dim), msg=f"missing tag {dim}")

            raw_analytics = [
                {
                    "id": "vid1",
                    "title": "Anh bán cà chua thu hút người đi đường bằng tiếng rao chân thật #tintuc",
                    "sourceStatus": "active",
                    "latestSnapshot": {"viewCount": 12000, "likeCount": 800, "commentCount": 45, "shareCount": 110},
                    "growth24h": {"views": 9000, "likes": 600, "comments": 30, "shares": 90},
                },
                {
                    "id": "vid2",
                    "title": "Hà Nội mở tour đêm Văn Miếu giá 300 nghìn đồng",
                    "sourceStatus": "active",
                    "latestSnapshot": {"viewCount": 800, "likeCount": 15, "commentCount": 1, "shareCount": 2},
                    "growth24h": {"views": 200, "likes": 5, "comments": 0, "shares": 0},
                },
            ]
            normalized = normalize_analytics_videos(raw_analytics, "Adsupnews", rows)
            self.assertEqual(len(normalized), 2)
            self.assertTrue(normalized[0]["matched"])
            self.assertEqual(normalized[0]["source_type"], "facebook_page")
            self.assertEqual(normalized[1]["source_type"], "article")
            self.assertIn("content_tags", normalized[0])
            self.assertGreater(normalized[0]["performance_score"], normalized[1]["performance_score"])

    def test_semi_auto_approve_injects_into_all_prompt_modes_and_supports_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            playbooks_path = root / "playbooks.json"
            cl_path = root / "channel_learning.json"
            metrics_path = root / "synced_metrics.json"

            fake_metrics = {
                "synced_at": "2026-11-27T14:50:00+00:00",
                "channels": {
                    "Adsupnews": {
                        "channel_id": "Adsupnews",
                        "display_name": "Adsup News",
                        "total_videos": 36,
                        "matched_videos": 24,
                        "median_views": 3500.0,
                        "median_score": 52.0,
                        "best_posting_hours": [{"hour": 19, "count": 5, "avg_views": 6200, "avg_likes": 210}],
                        "source_breakdown": [
                            {"source_type": "facebook_page", "count": 6, "median_views": 5100, "median_score": 64.0, "avg_shares_per_1000": 8.5},
                            {"source_type": "article", "count": 4, "median_views": 1800, "median_score": 38.0, "avg_shares_per_1000": 2.1},
                        ],
                        "top_videos": [
                            {"video_id": "1", "title": "Bếp thịt nướng bốc cháy", "hook": "Vừa bày thịt lên nướng, cả bếp bất ngờ bốc cháy", "source_type": "facebook_page", "views": 15000, "likes": 900, "comments": 40, "shares": 120, "performance_score": 82.0},
                        ],
                        "bottom_videos": [
                            {"video_id": "2", "title": "Thông báo lịch làm việc", "hook": "Thông báo chung về lịch", "source_type": "article", "views": 400, "likes": 8, "comments": 0, "shares": 0, "performance_score": 18.0},
                        ],
                    }
                },
            }
            metrics_path.write_text(json.dumps(fake_metrics, ensure_ascii=False), encoding="utf-8")

            store = SelfLearningStore(path=playbooks_path, channel_learning_path=cl_path)
            fake_ai_resp = (
                {
                    "summary": "Nhóm video đời sống từ Facebook Page kéo share tốt nhất.",
                    "do_rules": ["Mở đầu nêu thẳng sự cố cụ thể trong 8-14 từ."],
                    "avoid_rules": ["Tránh mở đầu kiểu thông báo hành chính khô khan."],
                    "winning_hooks": ["Vừa bày thịt lên nướng, cả bếp bất ngờ bốc cháy"],
                    "source_advice": "Ưu tiên nguồn Facebook Page đời sống.",
                    "prompt_lessons": [
                        "Ưu tiên mở Hook trực diện vào sự cố trong 8-14 từ.",
                        "Tránh mở đầu kiểu thông báo hành chính khô khan.",
                    ],
                },
                "gemini-3-flash-preview",
            )

            # 0. P0 #1: Kênh mới mặc định LUÔN chạy Bán tự động (semi_auto) — không tự duyệt bài học
            kv_path = root / "knowledge_vault.db"
            self.assertEqual(store.get_channel("Adsupnews")["mode"], "semi_auto")

            # 1. Bài học mới từ Hermes Critic luôn có trạng thái `proposed` (không tự duyệt sang approved) và chưa bơm vào Prompt
            out = run_critic_for_channel(
                "Adsupnews",
                store=store,
                metrics_path=metrics_path,
                gemini_fn=lambda _p: fake_ai_resp,
                auto_sync_if_missing=False,
                knowledge_db_path=kv_path,
            )
            self.assertEqual(out["state"]["mode"], "semi_auto")
            self.assertIsNotNone(out["state"]["pending_playbook"])
            self.assertEqual(out["state"]["pending_playbook"]["status"], "proposed")
            self.assertIsNone(out["state"]["active_playbook"])
            self.assertEqual(
                load_prompt_learning("Adsupnews", path=str(cl_path), enabled=True),
                [],
            )
            from shared.core.learning.knowledge_vault import KnowledgeVault
            vault = KnowledgeVault(db_path=kv_path)
            pending_entries = vault.list_entries(channel_id="Adsupnews", include_global=False)
            self.assertTrue(pending_entries)
            self.assertTrue(all(e["status"] == "proposed" for e in pending_entries))
            self.assertTrue(all(e["source"] == "critic_generated" for e in pending_entries))
            # Chưa duyệt (proposed) -> RAG sản xuất TUYỆT ĐỐI không được bơm ra
            self.assertEqual(vault.retrieve_relevant("Adsupnews", query_text="sự cố")["items"], [])

            # 2. Operator bấm Duyệt -> kích hoạt v1 (`approved`), thăng hạng thẻ Vault -> `approved` và bơm vào cả 3 prompt modes
            approved = store.approve_pending("Adsupnews", knowledge_db_path=kv_path)
            self.assertEqual(approved["active_version"], 1)
            self.assertEqual(approved["active_playbook"]["status"], "approved")
            self.assertIsNone(approved["pending_playbook"])
            approved_entries = vault.list_entries(channel_id="Adsupnews", status="approved", include_global=False)
            self.assertTrue(approved_entries)

            lessons = load_prompt_learning("Adsupnews", path=str(cl_path), enabled=True)
            self.assertTrue(any("8-14 từ" in item for item in lessons))

            with patch.dict(os.environ, {"PERFORMANCE_LEARNING_ENABLED": "true"}), patch(
                "shared.core.channel_learning.DEFAULT_CHANNEL_LEARNING_PATH", str(cl_path)
            ):
                p_full = build_prompt("Base", "Adsupnews", source_type="facebook")
                p_hook = build_hook_prompt(caption="Tình huống bất ngờ", channel_id="Adsupnews")
                p_title = build_title_only_prompt(caption="Tình huống bất ngờ", channel_id="Adsupnews")
                self.assertIn("Ưu tiên mở Hook trực diện vào sự cố trong 8-14 từ.", p_full)
                self.assertIn("Ưu tiên mở Hook trực diện vào sự cố trong 8-14 từ.", p_hook)
                self.assertIn("Ưu tiên mở Hook trực diện vào sự cố trong 8-14 từ.", p_title)

            # 3. Ngay cả khi đặt mode=full_auto, Hermes vẫn KHÔNG tự chuyển v2 sang approved;
            # chỉ khi operator bấm Duyệt v2 mới lên active_version=2, và nếu tụt > 15% -> tự Rollback về v1
            store.set_mode("Adsupnews", "full_auto")
            fake_ai_v2 = (
                {
                    "summary": "Thử nghiệm v2",
                    "do_rules": ["Quy tắc v2"],
                    "avoid_rules": ["Tránh v2"],
                    "winning_hooks": ["Hook v2"],
                    "source_advice": "",
                    "prompt_lessons": ["Bài học phiên bản v2"],
                },
                "gemini-2.5-flash",
            )
            out2 = run_critic_for_channel(
                "Adsupnews",
                store=store,
                metrics_path=metrics_path,
                gemini_fn=lambda _p: fake_ai_v2,
                auto_sync_if_missing=False,
                knowledge_db_path=kv_path,
            )
            # Hermes KHÔNG tự chuyển v2 sang approved!
            self.assertEqual(out2["state"]["active_version"], 1)
            self.assertIsNotNone(out2["state"]["pending_playbook"])
            self.assertEqual(out2["state"]["pending_playbook"]["status"], "proposed")

            # Operator chủ động duyệt v2 -> active_version=2, sau đó tụt điểm >15% -> tự rollback về v1
            approved_v2 = store.approve_pending("Adsupnews", knowledge_db_path=kv_path)
            self.assertEqual(approved_v2["active_version"], 2)

            rolled = store.check_auto_rollback("Adsupnews", current_median_score=35.0)
            self.assertIsNotNone(rolled)
            self.assertEqual(rolled["active_version"], 1)
            lessons_after_rb = load_prompt_learning("Adsupnews", path=str(cl_path), enabled=True)
            self.assertTrue(any("8-14 từ" in item for item in lessons_after_rb))
            self.assertFalse(any("phiên bản v2" in item for item in lessons_after_rb))

    def test_topic_filter_playbook_sanitizer_and_storytelling_gate(self):
        from shared.core.content_validator import validate_content
        from shared.core.self_learning_critic import (
            _filter_on_topic_videos,
            _sanitize_playbook_lessons,
        )

        mixed_finance = [
            {"title": "26 tỉnh thành được yêu cầu ứng phó thiên tai, miền Bắc rét dưới 13 độ C!", "views": 95000},
            {"title": "Ông Trump tuyên bố có thể thắng chiến tranh Việt Nam chỉ trong một tuần!", "views": 88000},
            {"title": "Giá vàng SJC giảm mạnh xuống 13,49 triệu đồng mỗi chỉ sáng nay", "views": 18000},
            {"title": "Đầu tư chứng khoán: Kiếm lợi nhuận nhanh hay kiên trì đi đường dài?", "views": 22000},
        ]
        kept, dropped = _filter_on_topic_videos("taichinh24444h", mixed_finance)
        self.assertEqual(dropped, 2)
        self.assertEqual(len(kept), 2)
        self.assertTrue(all("vàng" in x["title"].lower() or "chứng khoán" in x["title"].lower() for x in kept))

        sanitized = _sanitize_playbook_lessons(
            "taichinh24444h",
            [
                "3 giây đầu cao trào, 10 giây tiếp theo giải thích bối cảnh.",
                "Nhiều quốc gia khuyến cáo chuẩn bị đồ sinh tồn 72 giờ!",
            ],
        )
        self.assertEqual(len(sanitized), 1)
        self.assertIn("35-40 giây", sanitized[0])

        report = validate_content(
            {
                "should_make_video": True,
                "topic_fit": True,
                "story_type": "explainer",
                "title_tiktok": "Màn sương mờ",
                "main_idea": "Sương mờ",
                "main_angle": "Sương",
                "audience_payoff": "Biết",
                "hook_variants": [
                    {"text": "Màn sương mờ bao phủ cảnh vật, hàng cây phía xa gần như khuất bóng.", "hook_type": "result", "promise": "xem"},
                    {"text": "Góc nhìn khác về hiện tượng thời tiết sáng nay.", "hook_type": "conflict", "promise": "xem"},
                    {"text": "Người đi đường cần chú ý tầm nhìn khi ra ngoài.", "hook_type": "impact", "promise": "xem"},
                ],
                "selected_hook": "Màn sương mờ bao phủ cảnh vật, hàng cây phía xa gần như khuất bóng.",
                "selected_hook_reason": "test",
                "hook": "Màn sương mờ bao phủ cảnh vật, hàng cây phía xa gần như khuất bóng.",
                "script_voice": "Năm 1997 khởi động. Năm 2011 phê duyệt. Năm 2021 khởi công. Năm 2026 khai thác " + " ".join(["từ"] * 125),
                "beats": [{"beat_number": 1, "role": "hook", "voice_over": "a", "visual_query": "a"}],
                "tone": "Trung tính",
                "music_mood": "neutral_news",
                "music_energy": 2,
            },
            source_type="tiktok",
        )
        codes = {e.code for e in report.errors}
        self.assertIn("HOOK_FLAT_DESCRIPTIVE", codes)
        self.assertIn("SCRIPT_TIMELINE_LISTING", codes)

    def test_honest_sample_gate_observe_only_rule_cap_and_expiration(self):
        from shared.core.channel_learning import (
            ChannelLearningStore,
            load_prompt_learning_bundle,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            playbooks_path = root / "playbooks.json"
            cl_path = root / "channel_learning.json"
            metrics_path = root / "synced_metrics.json"

            fake_metrics = {
                "synced_at": "2026-12-02T07:00:00+00:00",
                "channels": {
                    "adsup_sport": {
                        "channel_id": "adsup_sport",
                        "display_name": "Adsup Sport",
                        "total_videos": 5,
                        "matched_videos": 3,
                        "median_views": 1200.0,
                        "median_score": 40.0,
                        "best_posting_hours": [],
                        "source_breakdown": [],
                        "top_videos": [{"video_id": "s1", "title": "U23 Việt Nam thắng đậm", "views": 3000}],
                        "bottom_videos": [{"video_id": "s2", "title": "Lịch thi đấu bóng đá", "views": 200}],
                    },
                    "Adsupnews": {
                        "channel_id": "Adsupnews",
                        "display_name": "Adsup News",
                        "total_videos": 42,
                        "matched_videos": 30,
                        "median_views": 4000.0,
                        "median_score": 55.0,
                        "best_posting_hours": [],
                        "source_breakdown": [],
                        "top_videos": [{"video_id": "a1", "title": "Giá xăng giảm mạnh từ chiều nay", "views": 18000}],
                        "bottom_videos": [{"video_id": "a2", "title": "Thông báo lịch họp", "views": 300}],
                    },
                },
            }
            metrics_path.write_text(json.dumps(fake_metrics, ensure_ascii=False), encoding="utf-8")
            store = SelfLearningStore(path=playbooks_path, channel_learning_path=cl_path)

            five_lessons_resp = (
                {
                    "summary": "Thử nghiệm 5 quy tắc",
                    "do_rules": ["Quy tắc 1", "Quy tắc 2"],
                    "avoid_rules": ["Tránh 1"],
                    "winning_hooks": ["Hook 1"],
                    "prompt_lessons": [f"Mở đầu bằng chi tiết cụ thể số {i}" for i in range(1, 6)],
                },
                "gemini-2.5-flash",
            )

            kv_path = root / "knowledge_vault.db"

            # 1. Kênh 5 video -> mặc định semi_auto chờ duyệt; sau khi duyệt vẫn giữ observe_only
            # KHÔNG ép phồng 30 và KHÔNG bơm vào prompt cho đến khi đủ 30 mẫu
            sport_out = run_critic_for_channel(
                "adsup_sport",
                store=store,
                metrics_path=metrics_path,
                gemini_fn=lambda _p: five_lessons_resp,
                auto_sync_if_missing=False,
                knowledge_db_path=kv_path,
            )
            self.assertEqual(sport_out["state"]["mode"], "semi_auto")
            self.assertIsNotNone(sport_out["state"]["pending_playbook"])
            self.assertIsNone(sport_out["state"]["active_playbook"])

            sport_state = store.approve_pending("adsup_sport", knowledge_db_path=kv_path)
            self.assertEqual(sport_state["active_playbook"]["learning_status"], "observe_only")
            self.assertFalse(sport_state["enabled"])
            cl_sport = ChannelLearningStore(str(cl_path)).get("adsup_sport")
            self.assertEqual(cl_sport["usable_sample_size"], 5)
            self.assertEqual(cl_sport["status"], "observe_only")
            self.assertEqual(load_prompt_learning("adsup_sport", path=str(cl_path), enabled=True), [])

            # 2. Kênh 42 video -> mặc định semi_auto chờ duyệt; sau khi duyệt giới hạn cứng tối đa 3 quy tắc có hạn sử dụng
            adsup_out = run_critic_for_channel(
                "Adsupnews",
                store=store,
                metrics_path=metrics_path,
                gemini_fn=lambda _p: five_lessons_resp,
                auto_sync_if_missing=False,
                knowledge_db_path=kv_path,
            )
            self.assertEqual(adsup_out["state"]["mode"], "semi_auto")
            self.assertIsNotNone(adsup_out["state"]["pending_playbook"])
            self.assertEqual(load_prompt_learning("Adsupnews", path=str(cl_path), enabled=True), [])

            adsup_approved = store.approve_pending("Adsupnews", knowledge_db_path=kv_path)
            self.assertIsNone(adsup_approved["pending_playbook"])
            lessons = load_prompt_learning("Adsupnews", path=str(cl_path), enabled=True)
            self.assertEqual(len(lessons), 3)

            # 3. Khi tất cả quy tắc hết hạn (expires_at trong quá khứ) -> tự ngừng bơm vào prompt
            cl_store = ChannelLearningStore(str(cl_path))
            rec = cl_store.get("Adsupnews")
            rec["expires_at"] = "2020-01-01T00:00:00+00:00"
            for r in rec["active_rules"]:
                r["expires_at"] = "2020-01-01T00:00:00+00:00"
            cl_store.upsert(rec, enabled=True)
            self.assertEqual(load_prompt_learning("Adsupnews", path=str(cl_path), enabled=True), [])
            bundle = load_prompt_learning_bundle("Adsupnews", path=str(cl_path), enabled=True)
            self.assertEqual(bundle["prompt_lessons"], [])
            self.assertEqual(bundle["winning_hooks"], [])

    def test_owner_biased_topic_filter_preserves_real_videos_and_drops_true_off_topic(self):
        from shared.core.learning.self_learning_critic import _filter_on_topic_videos

        # 1. Adsupnews keeps #1 viral video with 1 "ô tô" mention, but drops pure sports
        adsup_kept, adsup_dropped = _filter_on_topic_videos(
            "Adsupnews",
            [
                {"video_id": "a1", "title": "Cuộc thương lượng giá ngay bên cửa ô tô", "views": 182400},
                {"video_id": "a2", "title": "Rooney tắt điện thoại, Manchester United lại khiến cầu thủ và fan bóng đá thất vọng", "views": 342},
            ],
            topic_cache={},
            enrich_scripts=False,
            allow_min_fallback=False,
        )
        self.assertEqual([v["video_id"] for v in adsup_kept], ["a1"])
        self.assertEqual(adsup_dropped, 1)

        # 2. gbn.car.24h keeps Fortuner/Colorado/tài xế Đức, drops legal cases & general YT Shorts
        car_kept, car_dropped = _filter_on_topic_videos(
            "gbn.car.24h",
            [
                {"video_id": "c1", "title": "Xe bán tải Colorado cày nát đồi cỏ hồng", "views": 1600, "source_type": "tiktok"},
                {"video_id": "c2", "title": "Tài xế Đức trên cao tốc nhập làn cực chuẩn", "views": 1200, "source_type": "tiktok"},
                {"video_id": "c3", "title": "Bắt tạm giam 2 hiệu trưởng trường tiểu học ở Huế", "views": 643, "source_type": "youtube"},
                {"video_id": "c4", "title": "Chủ quán Rubik phải đổi luật vì màn giải đố 13 giây", "views": 826, "source_type": "youtube"},
            ],
            topic_cache={},
            enrich_scripts=False,
            allow_min_fallback=False,
        )
        self.assertEqual([v["video_id"] for v in car_kept], ["c1", "c2"])
        self.assertEqual(car_dropped, 2)

        # 3. showbiz124h keeps domestic Vietnamese film BTS, drops legal arrest cases
        sb_kept, sb_dropped = _filter_on_topic_videos(
            "showbiz124h",
            [
                {"video_id": "s1", "title": "Hậu trường phim điện ảnh Việt Nam gây xúc động cùng dàn diễn viên trẻ", "views": 699, "source_type": "tiktok"},
                {"video_id": "s2", "title": "Khởi tố, bắt tạm giam giám đốc lừa đảo hàng trăm tỷ đồng", "views": 500, "source_type": "tiktok"},
            ],
            topic_cache={},
            enrich_scripts=False,
            allow_min_fallback=False,
        )
        self.assertEqual([v["video_id"] for v in sb_kept], ["s1"])
        self.assertEqual(sb_dropped, 1)

        # 4. tintucthammy24h keeps own dermatology/haircare & 0-score fallback articles, drops general YT Shorts
        tm_kept, tm_dropped = _filter_on_topic_videos(
            "tintucthammy24h",
            [
                {"video_id": "t1", "title": "Gội đầu cách ngày tóc vẫn bết dính vì sao?", "views": 950, "source_type": "article"},
                {"video_id": "t2", "title": "Mảng đỏ trên da mặt xuất hiện sau khi đổi sữa rửa mặt", "views": 800, "source_type": "article"},
                {"video_id": "t3", "title": "Thói quen nhỏ mỗi tối giúp chị em tự tin hơn", "views": 400, "source_type": "article"},
                {"video_id": "t4", "title": "Khi xe thu gom rác lại làm rác vương vãi trên phố", "views": 3226, "source_type": "youtube"},
            ],
            topic_cache={},
            enrich_scripts=False,
            allow_min_fallback=False,
        )
        self.assertEqual([v["video_id"] for v in tm_kept], ["t1", "t2", "t3"])
        self.assertEqual(tm_dropped, 1)

    def test_batch_gemini_topic_cache_and_two_tier_critic_prompt(self):
        from shared.core.learning.self_learning_critic import (
            _filter_on_topic_videos,
            build_critic_prompt,
            classify_ambiguous_videos_batch_gemini,
        )

        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "topic_classification_cache.json"
            videos = [
                {
                    "video_id": "tm_on_1",
                    "title": "Bác sĩ da liễu cảnh báo biến chứng tiêm filler nâng mũi",
                    "views": 1800,
                    "performance_score": 68.0,
                    "source_type": "article",
                },
                {
                    "video_id": "tm_on_2",
                    "title": "Cách chọn serum phục hồi da nhạy cảm",
                    "views": 300,
                    "performance_score": 25.0,
                    "source_type": "article",
                },
                {
                    "video_id": "tm_ambig_1",
                    "title": "Bí quyết giữ nét trẻ trung ở tuổi 40",
                    "views": 1200,
                    "performance_score": 58.0,
                    "source_type": "article",
                },
                {
                    "video_id": "tm_yt_off",
                    "title": "Khi xe thu gom rác lại làm rác vương vãi",
                    "views": 3226,
                    "performance_score": 74.0,
                    "source_type": "youtube",
                },
            ]

            call_count = {"n": 0}

            def fake_gemini(prompt: str):
                call_count["n"] += 1
                self.assertIn("tm_ambig_1", prompt)
                return (
                    {
                        "items": [
                            {"id": "tm_ambig_1", "on_topic": False, "reason": "Không chuyên sâu thẩm mỹ"},
                        ]
                    },
                    "gemini-2.5-flash",
                )

            # 1st call: classifies ambiguous item in 1 batched call and persists cache
            cache1 = classify_ambiguous_videos_batch_gemini(
                "tintucthammy24h",
                videos,
                gemini_fn=fake_gemini,
                cache_path=cache_path,
            )
            self.assertEqual(call_count["n"], 1)
            self.assertTrue(cache_path.is_file())
            self.assertIn("tm_ambig_1", cache1)
            self.assertFalse(cache1["tm_ambig_1"]["on_topic"])

            # 2nd call: cache hit -> 0 Gemini calls!
            cache2 = classify_ambiguous_videos_batch_gemini(
                "tintucthammy24h",
                videos,
                gemini_fn=fake_gemini,
                cache_path=cache_path,
            )
            self.assertEqual(call_count["n"], 1)
            self.assertEqual(cache2["tm_ambig_1"]["on_topic"], False)

            # Cached verdict overrides deterministic fallback
            kept, dropped = _filter_on_topic_videos(
                "tintucthammy24h",
                videos,
                topic_cache=cache2,
                enrich_scripts=False,
                allow_min_fallback=False,
            )
            self.assertEqual([v["video_id"] for v in kept], ["tm_on_1", "tm_on_2"])
            self.assertEqual(dropped, 2)

            # Two-tier critic prompt puts high-view YouTube off-topic video in Tier 1 Craft, NOT Tier 2 On-Topic
            prompt_text = build_critic_prompt(
                "tintucthammy24h",
                {
                    "display_name": "Thẩm mỹ 24h",
                    "total_videos": len(videos),
                    "matched_videos": len(videos),
                    "median_views": 1200.0,
                    "median_score": 55.0,
                    "videos": videos,
                },
                topic_cache=cache2,
            )
            self.assertIn("TÍN HIỆU KỸ THUẬT HOOK/NHỊP KỂ", prompt_text)
            self.assertIn("Khi xe thu gom rác", prompt_text)
            top_section = prompt_text.split("TOP VIDEO HIỆU SUẤT THẤP")[0]
            self.assertIn("biến chứng tiêm filler", top_section)
            self.assertNotIn("Khi xe thu gom rác", top_section)


if __name__ == "__main__":
    unittest.main()
