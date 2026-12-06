"""Unit tests for KnowledgeVault (RAG), Active Distillation, Fallback Protection & Hypothesis Loop."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from shared.core.editorial.editorial_writer import build_editorial_polish_prompt
from shared.core.editorial.prompt_builder import build_prompt
from shared.core.knowledge_vault import KnowledgeVault, format_rag_knowledge_block
from shared.core.self_learning_critic import (
    SelfLearningStore,
    _build_heuristic_playbook,
    run_critic_for_channel,
)


class KnowledgeVaultTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "knowledge_vault.db"
        self.vault = KnowledgeVault(db_path=self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_upsert_reinforce_and_feedback_auto_archive(self) -> None:
        entry, created = self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="editorial_rule",
            content="Luôn nêu thẳng mức biến động giá vàng SJC trong 8 từ đầu Hook.",
            tags=["vang", "sjc"],
            source="operator_note",
            confidence=0.60,
        )
        self.assertTrue(created)
        self.assertAlmostEqual(entry["confidence"], 0.60, places=2)

        # P0 #2: Duplicate re-sync WITHOUT new independent evidence MUST NOT inflate confidence, wins_count, or empirical_support
        resynced, created2 = self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="editorial_rule",
            content="Luôn nêu thẳng mức biến động giá vàng SJC trong 8 từ đầu Hook!",
            tags=["hook"],
            source="critic_generated",
            evidence_key="sync:playbook:taichinh24444h:v1",
            independent_evidence=False,
        )
        self.assertFalse(created2)
        self.assertEqual(resynced["id"], entry["id"])
        self.assertAlmostEqual(resynced["confidence"], entry["confidence"], places=3)
        self.assertEqual(resynced["wins_count"], entry["wins_count"])
        self.assertEqual(resynced["empirical_support"], entry["empirical_support"])
        self.assertEqual(resynced["duplicate_count"], 1)
        self.assertTrue(resynced["last_seen_at"])
        self.assertEqual(resynced["observation_count"], 1)
        self.assertIn("hook", resynced["tags"])

        # Independent experiment/evidence DOES reinforce confidence, wins_count, and empirical_support
        reinforced, created3 = self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="editorial_rule",
            content="Luôn nêu thẳng mức biến động giá vàng SJC trong 8 từ đầu Hook!",
            tags=["verified"],
            source="experiment_result",
            evidence_key="exp:ab_vang_01",
            independent_evidence=True,
        )
        self.assertFalse(created3)
        self.assertEqual(reinforced["id"], entry["id"])
        self.assertGreater(reinforced["confidence"], entry["confidence"])
        self.assertEqual(reinforced["wins_count"], entry["wins_count"] + 1)
        self.assertGreater(reinforced["empirical_support"], entry["empirical_support"])
        self.assertEqual(reinforced["empirical_support_count"], 1)
        self.assertEqual(reinforced["observation_count"], 2)

        # Upvote boosts confidence
        up = self.vault.apply_feedback(entry["id"], "upvote")
        self.assertGreater(up["confidence"], reinforced["confidence"])

        # Repeated downvotes drop below 0.30 and auto-archive
        cur = up
        for _ in range(5):
            cur = self.vault.apply_feedback(entry["id"], "downvote")
        self.assertLess(cur["confidence"], 0.30)
        self.assertEqual(cur["status"], "archived")

        # Restore reactivates entry as approved
        restored = self.vault.apply_feedback(entry["id"], "restore")
        self.assertEqual(restored["status"], "approved")
        self.assertGreaterEqual(restored["confidence"], 0.55)

        # Delete removes entry
        self.assertTrue(self.vault.delete_entry(entry["id"]))
        self.assertFalse(self.vault.delete_entry(entry["id"]))

    def test_contextual_rag_ranking_and_cold_start_transfer(self) -> None:
        self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="domain_knowledge",
            content="Khi giá vàng SJC tăng mạnh, khán giả quan tâm nhất là chênh lệch mua bán và giá nhẫn 9999.",
            tags=["vang", "sjc", "nhan 9999"],
            confidence=0.80,
        )
        self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="domain_knowledge",
            content="Tin chứng khoán cần nhấn mạnh khối ngoại bán ròng và ngưỡng hỗ trợ VN-Index.",
            tags=["chung khoan", "vn-index"],
            confidence=0.80,
        )
        self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="hook_pattern",
            content="Mở bằng con số chênh lệch giá vàng SJC và nhẫn trơn hôm nay.",
            example_text="Vàng SJC vọt mốc 90 triệu nhưng chênh mua bán mới là thứ khiến người giữ vàng lo sốt vó.",
            tags=["vang", "sjc"],
            confidence=0.85,
        )
        self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="editorial_rule",
            content="Đặt xung đột lợi ích hoặc con số thiệt hại ngay câu mở đầu 2 giây.",
            tags=["hook", "xung dot"],
            confidence=0.88,
        )

        # Query about SJC gold should rank gold entry above stock market entry
        res = self.vault.retrieve_relevant(
            "taichinh24444h",
            query_text="Giá vàng SJC và vàng nhẫn 9999 hôm nay tăng sốc vượt đỉnh mới",
            top_k=4,
        )
        self.assertFalse(res["cold_start_transfer"])
        rules = res["rules_and_knowledge"]
        self.assertTrue(rules)
        self.assertIn("vàng SJC", rules[0]["content"])

        # Brand-new channel (<3 own entries) activates cross-channel transfer learning
        cold = self.vault.retrieve_relevant(
            "kenh_moi_toanh",
            query_text="Xung đột lợi ích và con số thiệt hại khiến người mua bất ngờ",
            top_k=4,
        )
        self.assertTrue(cold["cold_start_transfer"])
        self.assertTrue(any(item["scope"] == "cross_channel" for item in cold["items"]))

    def test_distill_raw_knowledge_gemini_and_offline_fallback(self) -> None:
        def fake_gemini(_prompt: str):
            return (
                {
                    "entries": [
                        {
                            "kind": "competitor_insight",
                            "title": "Nhịp cắt 3 giây đổi khung",
                            "content": "Đối thủ viral luôn lồng câu hỏi phản trực giác ở giây thứ 2 để giữ retention.",
                            "example_text": "Tưởng mua xe điện rẻ hơn xăng nhưng chi phí pin sau 5 năm lại gây sốc.",
                            "tags": ["xe dien", "retention"],
                        }
                    ]
                },
                "gemini-2.5-flash",
            )

        res = self.vault.distill_raw_knowledge(
            channel_id="gbn.car.24h",
            raw_text="Phân tích kịch bản đối thủ đạt 2 triệu view về chi phí nuôi xe điện so với xe xăng trong 5 năm.",
            source_type="competitor",
            source_label="Đối thủ xe triệu view",
            gemini_fn=fake_gemini,
        )
        self.assertEqual(res["model_used"], "gemini-2.5-flash")
        self.assertEqual(res["created"], 1)

        # Offline heuristic fallback when Gemini fails
        def failing_gemini(_prompt: str):
            raise RuntimeError("offline")

        fallback_res = self.vault.distill_raw_knowledge(
            channel_id="gbn.car.24h",
            raw_text=(
                "- Tránh liệt kê thông số kỹ thuật khô khan trong 10 giây đầu video xe.\n"
                "- Luôn mở hook bằng giá lăn bánh thực tế hoặc lỗi đắt tiền người dùng gặp phải."
            ),
            source_type="document",
            source_label="Ghi chú biên tập xe",
            gemini_fn=failing_gemini,
        )
        self.assertEqual(fallback_res["model_used"], "heuristic_distiller")
        self.assertEqual(fallback_res["created"], 2)
        kinds = {e["kind"] for e in fallback_res["entries"]}
        self.assertIn("anti_pattern", kinds)
        self.assertIn("hook_pattern", kinds)

    def test_backfill_from_playbooks_ignores_statistical_fallback(self) -> None:
        pb_file = self.tmp_dir / "playbooks.json"
        pb_file.write_text(
            json.dumps(
                {
                    "Adsupnews": {
                        "active_playbook": {
                            "version": 8,
                            "model_used": "statistical_fallback",
                            "prompt_lessons": ["Văn mẫu generic không nên nạp vào vault"],
                        },
                        "versions": [
                            {
                                "version": 7,
                                "model_used": "gemini-3-flash-preview",
                                "valid_sample_size": 80,
                                "prompt_lessons": [
                                    "Mở thẳng bằng tình tiết gây sốc về đời sống đô thị trong 10 từ đầu."
                                ],
                                "winning_hooks": [
                                    "Chủ quán ăn bật khóc khi hóa đơn tiền điện tháng này tăng gấp ba."
                                ],
                                "losing_examples": [
                                    "Mới đây trên mạng xã hội xuất hiện đoạn clip gây chú ý."
                                ],
                            }
                        ],
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        res = self.vault.backfill_from_playbooks(pb_file)
        self.assertEqual(res["created"], 3)
        entries = self.vault.list_entries(channel_id="Adsupnews", include_global=False)
        contents = " ".join(e["content"] for e in entries)
        self.assertNotIn("Văn mẫu generic", contents)
        self.assertIn("đời sống đô thị", contents)

    def test_fallback_protection_preserves_real_gemini_lessons(self) -> None:
        pb_path = self.tmp_dir / "playbooks.json"
        cl_path = self.tmp_dir / "channel_learning.json"
        metrics_path = self.tmp_dir / "metrics.json"

        store = SelfLearningStore(path=pb_path, channel_learning_path=cl_path)
        real_pb = {
            "version": 5,
            "model_used": "gemini-3-flash-preview",
            "sample_size": 60,
            "valid_sample_size": 55,
            "comparison_group_min_size": 27,
            "do_rules": ["Bắt đầu bằng con số tiền phạt cụ thể tác động trực tiếp tài xế."],
            "avoid_rules": ["Cấm mở đầu kiểu 'Mới đây trên mạng xã hội'."],
            "winning_hooks": ["Từ 1/1 tài xế vượt đèn vàng bị phạt nặng chưa từng có."],
            "losing_examples": ["Mới đây mạng xã hội xôn xao trước vụ việc."],
            "prompt_lessons": ["Bắt đầu bằng con số tiền phạt cụ thể tác động trực tiếp tài xế."],
            "source_advice": "Nguồn article dẫn đầu.",
        }
        store.propose_playbook("Adsupnews", real_pb)
        store.approve_pending("Adsupnews", knowledge_db_path=self.db_path)

        metrics_path.write_text(
            json.dumps(
                {
                    "channels": {
                        "Adsupnews": {
                            "channel_id": "Adsupnews",
                            "display_name": "Adsup News",
                            "total_videos": 70,
                            "matched_videos": 40,
                            "median_views": 4200,
                            "median_score": 66.5,
                            "best_posting_hours": [{"hour": 19, "count": 12, "avg_views": 6000}],
                            "source_breakdown": [],
                            "top_videos": [{"title": "Top 1", "views": 12000, "performance_score": 80}],
                            "bottom_videos": [{"title": "Bot 1", "views": 400, "performance_score": 20}],
                        }
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        # Direct heuristic helper preserves prior Gemini lessons
        preserved = _build_heuristic_playbook(
            {"total_videos": 70, "median_views": 4200, "median_score": 66.5},
            channel_id="Adsupnews",
            previous_playbook=real_pb,
        )
        self.assertEqual(preserved["do_rules"], real_pb["do_rules"])
        self.assertEqual(preserved["avoid_rules"], real_pb["avoid_rules"])
        self.assertEqual(preserved["losing_examples"], real_pb["losing_examples"])

        # Full run_critic_for_channel with failing Gemini keeps prior real lessons intact (and NEVER auto-approves!)
        def broken_gemini(_prompt: str):
            raise RuntimeError("HTTP 503 overloaded")

        out = run_critic_for_channel(
            "Adsupnews",
            store=store,
            metrics_path=metrics_path,
            gemini_fn=broken_gemini,
            auto_sync_if_missing=False,
            knowledge_db_path=self.db_path,
        )
        pending = out["state"]["pending_playbook"]
        self.assertEqual(pending["status"], "proposed")
        self.assertEqual(pending["model_used"], "statistical_fallback")
        self.assertEqual(pending["do_rules"], real_pb["do_rules"])
        self.assertEqual(pending["losing_examples"], real_pb["losing_examples"])
        self.assertEqual(out["state"]["active_playbook"]["model_used"], "gemini-3-flash-preview")
        self.assertIn("bảo toàn", out["warning"].lower())

    @staticmethod
    def _make_ab_records(
        *,
        experiment_id: str,
        channel_id: str,
        story_type: str = "explainer",
        control_n: int = 30,
        treatment_n: int = 30,
        control_watch_time: float = 10.0,
        treatment_watch_time: float = 14.0,
        control_completion: float = 0.30,
        treatment_completion: float = 0.45,
        control_views: int = 1000,
        treatment_views: int = 1200,
    ) -> list[dict]:
        rows: list[dict] = []
        for idx in range(control_n):
            rows.append({
                "video_id": f"{experiment_id}-ctrl-{idx}",
                "channel_id": channel_id,
                "source_type": "article",
                "story_type": story_type,
                "experiment_id": experiment_id,
                "experiment_variant": "control",
                "duration": 20.0,
                "views": control_views,
                "average_watch_time": control_watch_time,
                "watched_full_rate": control_completion,
                "retention_2s": 0.78,
                "retention_6s": 0.52,
                "likes": 25,
                "comments": 4,
                "shares": 6,
                "saves": 5,
                "follows": 2,
                "published_at": "2026-09-01T00:00:00+00:00",
                "measured_at": "2026-09-02T00:00:00+00:00",
                "measurement_window": "24h",
            })
        for idx in range(treatment_n):
            rows.append({
                "video_id": f"{experiment_id}-trt-{idx}",
                "channel_id": channel_id,
                "source_type": "article",
                "story_type": story_type,
                "experiment_id": experiment_id,
                "experiment_variant": "treatment",
                "duration": 20.0,
                "views": treatment_views,
                "average_watch_time": treatment_watch_time,
                "watched_full_rate": treatment_completion,
                "retention_2s": 0.84,
                "retention_6s": 0.66,
                "likes": 35,
                "comments": 6,
                "shares": 10,
                "saves": 9,
                "follows": 4,
                "published_at": "2026-09-01T00:00:00+00:00",
                "measured_at": "2026-09-02T00:00:00+00:00",
                "measurement_window": "24h",
            })
        return rows

    def test_hypothesis_verification_updates_linked_confidence(self) -> None:
        exp_path = self.tmp_dir / "experiments.json"
        win_entry, _ = self.vault.upsert_entry(
            channel_id="adsup_sport",
            kind="editorial_rule",
            content="Nêu tỷ số hoặc bước ngoặt phút bù giờ ngay trong 10 từ đầu tiên.",
            confidence=0.65,
        )
        lose_entry, _ = self.vault.upsert_entry(
            channel_id="adsup_sport",
            kind="editorial_rule",
            content="Mở đầu bằng lịch sử đối đầu 10 năm trước của hai đội bóng.",
            confidence=0.40,
        )
        h_win = self.vault.create_hypothesis(
            channel_id="adsup_sport",
            hypothesis="Đưa bước ngoặt phút bù giờ vào đầu hook giúp tăng tỷ lệ xem TB",
            target_metric="median_watch_percentage",
            linked_entry_id=win_entry["id"],
            tested_variable="hook_type",
            control_value="result",
            treatment_value="conflict",
            story_type="explainer",
            auto_create_experiment=True,
            experiments_path=exp_path,
        )
        h_lose = self.vault.create_hypothesis(
            channel_id="adsup_sport",
            hypothesis="Mở bằng lịch sử đối đầu 10 năm giúp tăng tỷ lệ xem hết video",
            target_metric="median_watched_full_rate",
            linked_entry_id=lose_entry["id"],
            tested_variable="target_duration_seconds",
            control_value=25,
            treatment_value=45,
            story_type="explainer",
            auto_create_experiment=True,
            experiments_path=exp_path,
        )

        # +40% watch_percentage validates win_entry (+0.12 conf); -33% completion rejects lose_entry (-0.15 -> 0.25 -> archived)
        records = [
            *self._make_ab_records(
                experiment_id=h_win["experiment_id"],
                channel_id="adsup_sport",
                control_watch_time=10.0,
                treatment_watch_time=14.0,
            ),
            *self._make_ab_records(
                experiment_id=h_lose["experiment_id"],
                channel_id="adsup_sport",
                control_completion=0.36,
                treatment_completion=0.24,
            ),
        ]
        eval_res = self.vault.evaluate_hypotheses(
            {"adsup_sport": {"median_views": 1000.0}},
            experiment_records=records,
            experiments_path=exp_path,
            force_evaluate=True,
        )
        self.assertEqual(len(eval_res["validated"]), 1)
        self.assertEqual(len(eval_res["rejected"]), 1)

        all_entries = {e["id"]: e for e in self.vault.list_entries(channel_id="adsup_sport", include_global=False)}
        self.assertAlmostEqual(all_entries[win_entry["id"]]["confidence"], 0.77, places=2)
        self.assertEqual(all_entries[win_entry["id"]]["wins_count"], 1)
        self.assertAlmostEqual(all_entries[lose_entry["id"]]["confidence"], 0.25, places=2)
        self.assertEqual(all_entries[lose_entry["id"]]["status"], "rejected")
        self.assertEqual(all_entries[lose_entry["id"]]["verification_stage"], "rejected")
        self.assertEqual(all_entries[lose_entry["id"]]["verification_label"], "Bị bác bỏ")

    def test_prompt_builder_and_editorial_writer_inject_rag(self) -> None:
        self.vault.upsert_entry(
            channel_id="tintucthammy24h",
            kind="domain_knowledge",
            content="Khi đưa tin tiêm filler tai biến, luôn nêu rõ rủi ro tắc mạch máu và dấu hiệu hoại tử.",
            tags=["filler", "tai bien"],
            confidence=0.88,
        )

        block = format_rag_knowledge_block(
            "tintucthammy24h",
            query_text="Cô gái nhập viện sau khi tiêm filler nâng mũi tại spa chui",
            db_path=self.db_path,
        )
        self.assertIn("tắc mạch máu", block)

        with mock.patch("shared.core.knowledge_vault.DEFAULT_KNOWLEDGE_DB_PATH", self.db_path), mock.patch(
            "shared.core.knowledge_vault.format_rag_knowledge_block",
            side_effect=lambda cid, query_text="", top_k=5: format_rag_knowledge_block(
                cid, query_text=query_text, db_path=self.db_path, top_k=top_k
            ),
        ):
            prompt = build_prompt(
                "Viết kịch bản tin tức.",
                "tintucthammy24h",
                source_type="article",
                task_input="Cô gái nhập viện sau khi tiêm filler nâng mũi tại spa không phép.",
            )
            self.assertIn("KHO TRI THỨC NGỮ CẢNH", prompt)
            self.assertIn("tắc mạch máu", prompt)

            ed_prompt, _ = build_editorial_polish_prompt(
                channel_id="tintucthammy24h",
                source_type="article",
                draft_result={
                    "title_tiktok": "Tai biến tiêm filler nâng mũi",
                    "selected_hook": "Cô gái gặp biến chứng nặng sau mũi tiêm filler giá rẻ.",
                    "script_voice": "Một ca nhập viện khẩn cấp sau khi làm đẹp tại spa không phép.",
                },
                article_content="Bệnh nhân bị tắc mạch máu sau khi tiêm filler.",
            )
            self.assertIn("KHO TRI THỨC NGỮ CẢNH TÍCH LŨY (RAG)", ed_prompt)
            self.assertIn("tắc mạch máu", ed_prompt)

    def test_learning_router_knowledge_and_hypotheses_endpoints(self) -> None:
        from adsup_central_hub.backend.routers.learning import router as learning_router
        from shared.services.performance_store import PerformanceStore

        exp_path = self.tmp_dir / "router_experiments.json"
        perf_db_path = self.tmp_dir / "router_performance.sqlite3"

        app = FastAPI()
        app.include_router(learning_router)
        client = TestClient(app)

        with mock.patch(
            "shared.core.knowledge_vault.KnowledgeVault",
            side_effect=lambda *a, **kw: KnowledgeVault(db_path=self.db_path),
        ), mock.patch(
            "shared.core.experiment_manager.DEFAULT_EXPERIMENTS_PATH",
            str(exp_path),
        ), mock.patch(
            "shared.services.performance_store.DEFAULT_PERFORMANCE_DB",
            str(perf_db_path),
        ), mock.patch(
            "shared.core.metrics_collector.load_synced_metrics",
            return_value={
                "channels": {
                    "Adsupnews": {"median_views": 3600.0}
                }
            },
        ):
            # Create entry
            r_create = client.post(
                "/api/learning/knowledge",
                json={
                    "channel_id": "Adsupnews",
                    "kind": "domain_knowledge",
                    "content": "Tin giao thông giờ cao điểm luôn có tương tác cao khi nêu rõ tuyến đường ùn tắc.",
                    "tags": "giao thong, cao diem",
                },
            )
            self.assertEqual(r_create.status_code, 200)
            entry_id = r_create.json()["entry"]["id"]

            # List entries
            r_list = client.get("/api/learning/knowledge?channel_id=Adsupnews")
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(len(r_list.json()["items"]), 1)

            # RAG search preview
            r_search = client.post(
                "/api/learning/knowledge/search",
                json={"channel_id": "Adsupnews", "query_text": "Ùn tắc giao thông giờ cao điểm Hà Nội"},
            )
            self.assertEqual(r_search.status_code, 200)
            self.assertEqual(len(r_search.json()["items"]), 1)

            # Feedback
            r_fb = client.post(
                f"/api/learning/knowledge/{entry_id}/feedback",
                json={"action": "upvote"},
            )
            self.assertEqual(r_fb.status_code, 200)
            self.assertEqual(r_fb.json()["entry"]["wins_count"], 1)

            # Reject raw median_views as primary metric (P2 #14)
            r_bad_metric = client.post(
                "/api/learning/hypotheses",
                json={
                    "channel_id": "Adsupnews",
                    "hypothesis": "Nêu rõ tuyến đường ùn tắc tăng median views",
                    "target_metric": "median_views",
                    "linked_entry_id": entry_id,
                },
            )
            self.assertEqual(r_bad_metric.status_code, 400)

            # Create hypothesis with linked single-variable Experiment (P2 #10 & #11)
            r_hyp = client.post(
                "/api/learning/hypotheses",
                json={
                    "channel_id": "Adsupnews",
                    "hypothesis": "Nêu rõ tuyến đường ùn tắc giúp tăng tỷ lệ xem TB video",
                    "primary_metric": "median_watch_percentage",
                    "linked_entry_id": entry_id,
                    "tested_variable": "hook_type",
                    "control_value": "result",
                    "treatment_value": "impact",
                    "story_type": "explainer",
                    "auto_create_experiment": True,
                },
            )
            self.assertEqual(r_hyp.status_code, 200)
            hyp_exp_id = r_hyp.json()["hypothesis"]["experiment_id"]
            self.assertTrue(hyp_exp_id)
            self.assertEqual(r_hyp.json()["hypothesis"]["status"], "collecting_data")

            # Force evaluate before 30+30 videos -> stays collecting_data (P2 #13)
            r_eval_early = client.post("/api/learning/hypotheses/evaluate", json={"force": True})
            self.assertEqual(r_eval_early.status_code, 200)
            self.assertEqual(len(r_eval_early.json()["validated"]), 0)
            self.assertEqual(len(r_eval_early.json()["pending"]), 1)

            # Ingest 30 control + 30 treatment videos into PerformanceStore -> now validates cleanly!
            with PerformanceStore(str(perf_db_path)) as perf_store:
                perf_store.upsert_many(
                    self._make_ab_records(
                        experiment_id=hyp_exp_id,
                        channel_id="Adsupnews",
                        control_watch_time=10.0,
                        treatment_watch_time=14.0,
                    )
                )

            r_eval = client.post("/api/learning/hypotheses/evaluate", json={"force": True})
            self.assertEqual(r_eval.status_code, 200)
            self.assertEqual(len(r_eval.json()["validated"]), 1)

            # Brain Map Graph endpoint
            r_graph = client.get("/api/learning/knowledge/graph")
            self.assertEqual(r_graph.status_code, 200)
            g_data = r_graph.json()
            self.assertIn("heatmap", g_data)
            self.assertIn("nodes", g_data)
            self.assertIn("edges", g_data)
            self.assertGreaterEqual(g_data["summary"]["total_entries"], 1)

            # Delete entry
            r_del = client.delete(f"/api/learning/knowledge/{entry_id}")
            self.assertEqual(r_del.status_code, 200)

    def test_p0_sync_duplicate_no_inflation_and_cleanup_junk_archives_only(self) -> None:
        # P0 #1: Hermes Critic cannot self-approve even if status='approved' is passed without approved_by_operator=True
        proposed_entry, created_p = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="editorial_rule",
            content="Luôn nêu rõ tác động trực tiếp đến người đi đường trong 3 giây đầu.",
            source="critic_generated",
            status="approved",
            approved_by_operator=False,
        )
        self.assertTrue(created_p)
        self.assertEqual(proposed_entry["status"], "proposed")
        # Proposed entries MUST NOT enter production prompt RAG!
        self.assertEqual(self.vault.retrieve_relevant("Adsupnews", query_text="người đi đường")["items"], [])

        # P0 #2: Syncing the exact same entry 10 times MUST NOT increase wins, confidence, or empirical_support;
        # ONLY updates last_seen_at and increments duplicate_count to 10!
        base_conf = proposed_entry["confidence"]
        base_wins = proposed_entry["wins_count"]
        base_emp = proposed_entry["empirical_support"]
        last_seen_initial = proposed_entry["last_seen_at"]
        latest = proposed_entry
        for _ in range(10):
            latest, is_new = self.vault.upsert_entry(
                channel_id="Adsupnews",
                kind="editorial_rule",
                content="Luôn nêu rõ tác động trực tiếp đến người đi đường trong 3 giây đầu.",
                source="critic_generated",
                evidence_key="sync:playbook:Adsupnews:v9",
                independent_evidence=False,
            )
            self.assertFalse(is_new)
        self.assertEqual(latest["wins_count"], base_wins)
        self.assertEqual(latest["wins_count"], 0)
        self.assertAlmostEqual(latest["confidence"], base_conf, places=4)
        self.assertEqual(latest["empirical_support"], base_emp)
        self.assertEqual(latest["empirical_support"], 0)
        self.assertEqual(latest["duplicate_count"], 10)
        self.assertGreaterEqual(latest["last_seen_at"], last_seen_initial)
        self.assertEqual(latest["status"], "proposed")

        # Only after explicit operator approval (`approved`) does it enter production RAG!
        approved_entry = self.vault.apply_feedback(proposed_entry["id"], "approve")
        self.assertEqual(approved_entry["status"], "approved")
        rag_after = self.vault.retrieve_relevant("Adsupnews", query_text="người đi đường")["items"]
        self.assertEqual(len(rag_after), 1)
        self.assertEqual(rag_after[0]["id"], proposed_entry["id"])

        # P0 #2 via sync_playbook: Re-syncing identical playbook 10 times MUST NOT inflate wins, confidence, or empirical_support
        pb = {
            "version": 3,
            "model_used": "gemini-3-flash-preview",
            "valid_sample_size": 40,
            "prompt_lessons": ["Nêu rõ mức biến động giá xăng ngay 3 giây đầu tiên."],
            "winning_hooks": ["Giá xăng giảm mạnh từ 15h chiều nay khiến tài xế thở phào"],
        }
        self.vault.sync_playbook("taichinh24444h", pb, source="critic_generated", approved=False)
        before = self.vault.list_entries(channel_id="taichinh24444h", include_global=False)
        self.assertEqual(len(before), 2)
        self.assertTrue(all(e["status"] == "proposed" for e in before))
        base_map = {
            e["id"]: (e["confidence"], e["wins_count"], e["empirical_support"], e["observation_count"])
            for e in before
        }

        for _ in range(10):
            self.vault.sync_playbook("taichinh24444h", pb, source="critic_generated", approved=False)

        after = self.vault.list_entries(channel_id="taichinh24444h", include_global=False)
        for e in after:
            self.assertEqual(
                (e["confidence"], e["wins_count"], e["empirical_support"], e["observation_count"]),
                base_map[e["id"]],
            )
            self.assertEqual(e["wins_count"], 0)
            self.assertEqual(e["empirical_support"], 0)
            self.assertEqual(e["duplicate_count"], 10)
            self.assertEqual(e["status"], "proposed")

        # P0 #3: Junk/test fixtures move to archived (NEVER hard-deleted)
        junk_samples = [
            ("hook_pattern", "Hook 1", "Nhịp & góc mở hook đã thắng thật trên kênh Adsupnews: Hook 1"),
            ("editorial_rule", "Bài học 1", "Bài học 1"),
            ("editorial_rule", "Bài học phiên bản v2", "Bài học phiên bản v2"),
            ("editorial_rule", "Quy tắc v2", "Quy tắc v2"),
        ]
        junk_ids = []
        for kind, title, content in junk_samples:
            ent, _ = self.vault.upsert_entry(
                channel_id="Adsupnews",
                kind=kind,
                title=title,
                content=content,
                source="critic_generated",
            )
            junk_ids.append(ent["id"])
        self.vault.create_hypothesis(
            channel_id="Adsupnews",
            hypothesis="Áp dụng quy tắc mới: Bài học 1",
            baseline_value=1000.0,
            linked_entry_id=junk_ids[0],
        )

        cleanup = self.vault.archive_test_and_junk_entries()
        self.assertEqual(cleanup["archived_entries"], len(junk_samples))
        self.assertEqual(cleanup["archived_hypotheses"], 1)

        # Still preserved in DB as status='archived' (restorable!)
        archived = self.vault.list_entries(channel_id="Adsupnews", status="archived", include_global=False)
        archived_ids = {e["id"] for e in archived}
        for jid in junk_ids:
            self.assertIn(jid, archived_ids)
        # Real approved entry remains production-ready
        prod_entries = self.vault.list_entries(channel_id="Adsupnews", status="active", include_global=False)
        self.assertEqual(len(prod_entries), 1)
        self.assertEqual(prod_entries[0]["status"], "approved")

    def test_p0_canonical_sources_and_competitor_global_promotion_gates(self) -> None:
        from shared.core.learning.knowledge_vault import (
            COMPETITOR_STAGING_CHANNEL_ID,
            GLOBAL_CHANNEL_ID,
            VALID_SOURCES,
            normalize_source,
        )

        # P0 #4: Exact 6 canonical sources
        self.assertEqual(
            VALID_SOURCES,
            (
                "operator_note",
                "publisher_article",
                "competitor_video",
                "trend_signal",
                "critic_generated",
                "experiment_result",
            ),
        )
        self.assertEqual(normalize_source("rss"), "publisher_article")
        self.assertEqual(normalize_source("google_trends"), "trend_signal")
        self.assertEqual(normalize_source("competitor_study"), "competitor_video")
        self.assertEqual(normalize_source("critic_auto"), "critic_generated")

        # P0 #5a: Single competitor TikTok video targeted at _global MUST NOT enter _global; stays testing in _competitor_pool
        obs1, _ = self.vault.upsert_entry(
            channel_id=GLOBAL_CHANNEL_ID,
            kind="competitor_insight",
            content="Mở bài bằng cú bẻ ngược kỳ vọng kèm con số thiệt hại ở giây thứ hai.",
            source="competitor_video",
            evidence_key="video:https://www.tiktok.com/@beatvn/video/1001",
        )
        self.assertEqual(obs1["channel_id"], COMPETITOR_STAGING_CHANNEL_ID)
        self.assertEqual(obs1["status"], "testing")
        self.assertEqual(self.vault.list_entries(channel_id=GLOBAL_CHANNEL_ID, include_global=False), [])

        # Repeating the SAME video URL does NOT promote to _global
        obs1_dup, _ = self.vault.upsert_entry(
            channel_id=GLOBAL_CHANNEL_ID,
            kind="competitor_insight",
            content="Mở bài bằng cú bẻ ngược kỳ vọng kèm con số thiệt hại ở giây thứ hai.",
            source="competitor_video",
            evidence_key="video:https://www.tiktok.com/@beatvn/video/1001",
        )
        self.assertEqual(obs1_dup["observation_count"], 1)
        self.assertEqual(self.vault.list_entries(channel_id=GLOBAL_CHANNEL_ID, include_global=False), [])

        # 2nd distinct video still NOT enough (< 3 videos)
        self.vault.upsert_entry(
            channel_id=GLOBAL_CHANNEL_ID,
            kind="competitor_insight",
            content="Mở bài bằng cú bẻ ngược kỳ vọng kèm con số thiệt hại ở giây thứ hai.",
            source="competitor_video",
            evidence_key="video:https://www.tiktok.com/@beatvn/video/1002",
        )
        self.assertEqual(self.vault.list_entries(channel_id=GLOBAL_CHANNEL_ID, include_global=False), [])

        # 3rd distinct video -> NOW promoted to _global as active!
        self.vault.upsert_entry(
            channel_id=GLOBAL_CHANNEL_ID,
            kind="competitor_insight",
            content="Mở bài bằng cú bẻ ngược kỳ vọng kèm con số thiệt hại ở giây thứ hai.",
            source="competitor_video",
            evidence_key="video:https://www.tiktok.com/@theanh28/video/1003",
        )
        global_items = self.vault.list_entries(channel_id=GLOBAL_CHANNEL_ID, status="active", include_global=False)
        self.assertEqual(len(global_items), 1)
        self.assertIn("multi_video_3x", global_items[0]["tags"])

        # P0 #5b: Observed across >= 2 distinct real channels -> promoted to _global!
        self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="competitor_insight",
            content="Chèn câu hỏi mở giữa giây 12-15 để giữ chân người xem qua đoạn giải thích.",
            source="competitor_video",
            evidence_key="video:https://www.tiktok.com/@k1/video/2001",
        )
        self.assertEqual(len(self.vault.list_entries(channel_id=GLOBAL_CHANNEL_ID, include_global=False)), 1)
        self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="competitor_insight",
            content="Chèn câu hỏi mở giữa giây 12-15 để giữ chân người xem qua đoạn giải thích.",
            source="competitor_video",
            evidence_key="video:https://www.tiktok.com/@k2/video/2002",
        )
        global_items_2 = self.vault.list_entries(channel_id=GLOBAL_CHANNEL_ID, status="active", include_global=False)
        self.assertEqual(len(global_items_2), 2)

        # P0 #5c: Single-channel observation passing A/B hypothesis test -> promoted to _global as experiment_result!
        exp_path_p0 = self.tmp_dir / "p0_experiments.json"
        ab_entry, _ = self.vault.upsert_entry(
            channel_id="adsup_sport",
            kind="hook_pattern",
            content="Đọc thẳng tỷ số bất ngờ ngay 2 giây đầu trận đấu lớn.",
            source="competitor_video",
            evidence_key="video:https://www.tiktok.com/@sportx/video/3001",
        )
        self.assertEqual(ab_entry["status"], "testing")
        h_p0 = self.vault.create_hypothesis(
            channel_id="adsup_sport",
            hypothesis="Đọc thẳng tỷ số bất ngờ giúp tăng tỷ lệ xem TB",
            target_metric="median_watch_percentage",
            linked_entry_id=ab_entry["id"],
            tested_variable="hook_type",
            control_value="result",
            treatment_value="impact",
            story_type="explainer",
            auto_create_experiment=True,
            experiments_path=exp_path_p0,
        )
        ev = self.vault.evaluate_hypotheses(
            {"adsup_sport": {"median_views": 1000.0}},
            experiment_records=self._make_ab_records(
                experiment_id=h_p0["experiment_id"],
                channel_id="adsup_sport",
                control_watch_time=10.0,
                treatment_watch_time=14.0,
            ),
            experiments_path=exp_path_p0,
            force_evaluate=True,
        )
        self.assertEqual(len(ev["validated"]), 1)
        self.assertEqual(len(ev["promoted_global"]), 1)
        self.assertEqual(ev["promoted_global"][0]["channel_id"], GLOBAL_CHANNEL_ID)
        self.assertEqual(ev["promoted_global"][0]["source"], "experiment_result")
        self.assertEqual(ev["promoted_global"][0]["status"], "validated")
        # Validated entry enters production RAG!
        sport_rag = self.vault.retrieve_relevant("adsup_sport", query_text="tỷ số bất ngờ trận đấu lớn")["items"]
        self.assertTrue(any(item["id"] == ab_entry["id"] and item["status"] == "validated" for item in sport_rag))

    def test_p1_rag_topic_isolation_empty_irrelevant_and_distinct_queries(self) -> None:
        # P1 #6: Seed diverse approved entries across weather, real estate, gaming, showbiz, cooking, sports
        e_weather, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Cảnh báo bão lớn đổ bộ",
            content="Khi đưa tin thời tiết bão lớn và mưa to ngập lụt, nêu rõ vùng tâm bão và mức gió giật ngay câu đầu.",
            tags=["thời tiết", "bão lớn", "ngập lụt"],
            source="operator_note",
        )
        e_gaming, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Hook game Liên Quân lật kèo",
            content="Video game esports Liên Quân nên mở đầu bằng pha tung chiêu cuối lật kèo trận rank thách đấu.",
            tags=["game", "esports", "liên quân"],
            source="operator_note",
        )
        e_showbiz, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Hook showbiz thảm đỏ",
            content="Tin showbiz ca sĩ diễn viên xuất hiện trên thảm đỏ cần chốt ngay khoảnh khắc gây tranh cãi.",
            tags=["showbiz", "ca sĩ", "diễn viên"],
            source="operator_note",
        )
        e_realestate, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="editorial_rule",
            title="Tin giá chung cư nhà đất",
            content="Khi đưa tin bất động sản và giá căn hộ chung cư, luôn quy đổi theo mức giá mét vuông và khả năng vay mua nhà.",
            tags=["bất động sản", "chung cư", "nhà đất"],
            source="operator_note",
        )
        e_cooking, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="editorial_rule",
            title="Mẹo nấu ăn luộc gà da giòn",
            content="Bài học nấu ăn món luộc gà da giòn vàng ươm nên cho thêm gừng sả và ngâm nước đá ngay sau khi vớt.",
            tags=["nấu ăn", "ẩm thực", "luộc gà"],
            source="operator_note",
        )
        e_sports, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Hook bàn thắng bóng đá phút bù giờ",
            content="Tin bóng đá nên mở đầu bằng bàn thắng phút bù giờ và tỷ số chung cuộc của trận đấu.",
            tags=["bóng đá", "bàn thắng", "tỷ số"],
            source="operator_note",
        )
        # Also seed global craft cards to confirm they do not drown out topic diversity
        self.vault.seed_global_storytelling_craft()

        # 1. Weather query MUST NOT receive gaming or showbiz hooks!
        res_weather = self.vault.retrieve_relevant(
            "Adsupnews",
            query_text="Cơn bão lớn sắp đổ bộ gây mưa to ngập lụt và gió giật mạnh tại miền Trung",
            top_k=5,
            allow_embedding=False,
        )
        weather_ids = {it["id"] for it in res_weather["items"]}
        self.assertIn(e_weather["id"], weather_ids)
        self.assertNotIn(e_gaming["id"], weather_ids)
        self.assertNotIn(e_showbiz["id"], weather_ids)
        self.assertNotIn(e_cooking["id"], weather_ids)

        # 2. Real estate query MUST NOT receive cooking lessons!
        res_re = self.vault.retrieve_relevant(
            "Adsupnews",
            query_text="Giá căn hộ chung cư và thị trường bất động sản nội đô tăng vọt",
            top_k=5,
            allow_embedding=False,
        )
        re_ids = {it["id"] for it in res_re["items"]}
        self.assertIn(e_realestate["id"], re_ids)
        self.assertNotIn(e_cooking["id"], re_ids)
        self.assertNotIn(e_gaming["id"], re_ids)

        # 3. Sports query
        res_sport = self.vault.retrieve_relevant(
            "Adsupnews",
            query_text="Cầu thủ ghi bàn thắng phút bù giờ ấn định tỷ số nghẹt thở trên sân cỏ",
            top_k=5,
            allow_embedding=False,
        )
        sport_ids = {it["id"] for it in res_sport["items"]}
        self.assertIn(e_sports["id"], sport_ids)
        self.assertNotIn(e_cooking["id"], sport_ids)
        self.assertNotIn(e_weather["id"], sport_ids)

        # 4. Three different topic queries MUST NOT return the same group of entries!
        self.assertNotEqual(weather_ids, re_ids)
        self.assertNotEqual(re_ids, sport_ids)
        self.assertNotEqual(weather_ids, sport_ids)

        # 5. Completely unrelated query MUST be allowed to return an empty list []!
        res_irrelevant = self.vault.retrieve_relevant(
            "Adsupnews",
            query_text="Kỹ thuật nhân giống hoa lan đột biến bằng phương pháp nuôi cấy mô phòng thí nghiệm",
            top_k=5,
            allow_embedding=False,
        )
        self.assertEqual(res_irrelevant["items"], [])

    def test_p1_embeddings_lifecycle_edit_retry_backfill_and_paraphrase_search(self) -> None:
        # P1 #7a: New active entry gets valid embedding automatically + 100% active coverage
        e1, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="editorial_rule",
            title="Cảnh báo áp thấp nhiệt đới và mưa giông",
            content="Khi áp thấp nhiệt đới gây mưa giông ngập sâu, cần nêu ngay khu vực bị chìm trong nước.",
            source="operator_note",
            allow_embedding=False,
        )
        self.assertTrue(e1["has_embedding"])
        self.assertGreater(e1["embedding_dim"], 0)
        self.assertEqual(e1["embedding_status"], "ready")
        cov = self.vault.get_stats("Adsupnews")["embedding_coverage"]
        self.assertEqual(cov["active_embedding_pct"], 100.0)

        # P1 #7b: Paraphrase search (different surface wording, same meaning!) finds the entry semantically
        para = self.vault.retrieve_relevant(
            "Adsupnews",
            query_text="Bão lớn đổ bộ kèm lũ lụt đe dọa nhiều tỉnh miền Trung",
            top_k=3,
            allow_embedding=False,
        )
        self.assertTrue(any(it["id"] == e1["id"] for it in para["items"]))

        # P1 #7c: Editing an entry automatically recomputes/updates its embedding!
        old_updated = e1["embedding_updated_at"]
        calls = {"count": 0}

        def custom_embed(txt: str):
            calls["count"] += 1
            return [0.9, 0.1, 0.2, 0.3] if "chung cư" in txt.lower() else [0.1, 0.9, 0.2, 0.3]

        edited = self.vault.update_entry(
            e1["id"],
            title="Biến động giá chung cư nội đô",
            content="Khi giá căn hộ chung cư nội đô tăng mạnh, phân tích rõ khả năng chi trả của người mua nhà.",
            allow_embedding=False,
            allow_local_embedding_fallback=False,
            embed_fn=custom_embed,
        )
        self.assertEqual(calls["count"], 1)
        self.assertEqual(edited["embedding_model"], "custom-embedding")
        self.assertEqual(edited["embedding_dim"], 4)
        self.assertEqual(edited["embedding_status"], "ready")
        self.assertGreaterEqual(edited["embedding_updated_at"], old_updated)

        # P1 #7d: Failed embedding is tracked cleanly and recovered via retry_failed_embeddings / backfill!
        def always_fail(_txt: str):
            raise RuntimeError("transient 429 rate limit")

        failed_ent, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="domain_knowledge",
            title="Chênh lệch giá vàng SJC",
            content="Phân tích biên độ chênh lệch mua vào bán ra của vàng miếng SJC.",
            source="operator_note",
            allow_embedding=False,
            allow_local_embedding_fallback=False,
            embed_fn=always_fail,
        )
        self.assertFalse(failed_ent["has_embedding"])
        self.assertEqual(failed_ent["embedding_status"], "failed")
        self.assertIn("429", failed_ent["embedding_error"])
        self.assertGreaterEqual(failed_ent["embedding_retries"], 1)

        # Retry succeeds when provider recovers!
        recovered = self.vault.retry_failed_embeddings(
            allow_network=False,
            allow_local_fallback=True,
        )
        self.assertEqual(recovered["processed"], 1)
        self.assertEqual(recovered["succeeded"], 1)
        self.assertEqual(recovered["failed"], 0)
        cov_after = self.vault.get_stats("Adsupnews")["embedding_coverage"]
        self.assertEqual(cov_after["active_embedding_pct"], 100.0)
        self.assertEqual(cov_after["failed_count"], 0)

    def test_p1_provenance_evidence_and_decomposed_trust_scores(self) -> None:
        # P1 #8 & #9: Trusted source without empirical testing MUST have high source_quality & empirical_support == 0.0!
        trusted_untested, _ = self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="domain_knowledge",
            title="Chênh lệch mua bán vàng SJC",
            content="Khi giá vàng SJC lập đỉnh mới, luôn nêu rõ biên độ chênh lệch mua vào bán ra của các tiệm vàng.",
            source="publisher_article",
            status="approved",
            approved_by_operator=True,
            source_url="https://vnexpress.net/gia-vang-sjc-lap-dinh-4800001.html",
            publisher_name="VnExpress Kinh doanh",
            published_at="2026-12-04T08:00:00+00:00",
            evidence_excerpt="Biên độ mua - bán vàng miếng SJC sáng nay nới rộng lên 3 triệu đồng mỗi lượng.",
            related_videos=["https://www.tiktok.com/@taichinh24444h/video/9001"],
            related_experiments=["editorial_review_01"],
            verification_method="operator_review",
        )
        # Verify ALL 7 provenance fields (P1 #8)
        self.assertEqual(trusted_untested["source_url"], "https://vnexpress.net/gia-vang-sjc-lap-dinh-4800001.html")
        self.assertEqual(trusted_untested["source"], "publisher_article")
        self.assertEqual(trusted_untested["publisher_name"], "VnExpress Kinh doanh")
        self.assertEqual(trusted_untested["published_at"], "2026-12-04T08:00:00+00:00")
        self.assertIn("3 triệu đồng", trusted_untested["evidence_excerpt"])
        self.assertEqual(trusted_untested["related_videos"], ["https://www.tiktok.com/@taichinh24444h/video/9001"])
        self.assertEqual(trusted_untested["related_experiments"], ["editorial_review_01"])
        self.assertEqual(trusted_untested["verification_method"], "operator_review")

        # Verify ALL 5 decomposed trust scores (P1 #9) & untested empirical_support == 0.0!
        for field in ("source_quality", "empirical_support", "context_relevance", "freshness", "final_priority"):
            self.assertIn(field, trusted_untested)
        self.assertGreaterEqual(trusted_untested["source_quality"], 0.75)
        self.assertEqual(trusted_untested["empirical_support"], 0.0)
        self.assertGreater(trusted_untested["freshness"], 0.8)

        # Operator note (even higher source_quality=0.85) also starts at empirical_support == 0.0 until tested!
        op_untested, _ = self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="editorial_rule",
            content="Luôn giải thích tác động lãi suất ngân hàng lên tiền vay mua nhà của hộ gia đình.",
            source="operator_note",
        )
        self.assertGreaterEqual(op_untested["source_quality"], 0.84)
        self.assertEqual(op_untested["empirical_support"], 0.0)

        # After A/B hypothesis validation, empirical_support rises significantly above 0 and RAG exposes all 5 components!
        exp_path_p1 = self.tmp_dir / "p1_experiments.json"
        h_p1 = self.vault.create_hypothesis(
            channel_id="taichinh24444h",
            hypothesis="Nêu chênh lệch mua bán vàng SJC tăng tỷ lệ xem TB",
            target_metric="median_watch_percentage",
            linked_entry_id=trusted_untested["id"],
            tested_variable="hook_type",
            control_value="result",
            treatment_value="conflict",
            story_type="explainer",
            auto_create_experiment=True,
            experiments_path=exp_path_p1,
        )
        self.vault.evaluate_hypotheses(
            {"taichinh24444h": {"median_views": 2000.0}},
            experiment_records=self._make_ab_records(
                experiment_id=h_p1["experiment_id"],
                channel_id="taichinh24444h",
                control_watch_time=10.0,
                treatment_watch_time=14.0,
            ),
            experiments_path=exp_path_p1,
            force_evaluate=True,
        )

        rag = self.vault.retrieve_relevant(
            "taichinh24444h",
            query_text="Giá vàng miếng SJC tăng vọt và biên độ mua bán hôm nay",
            top_k=3,
            allow_embedding=False,
        )
        self.assertTrue(rag["items"])
        top = rag["items"][0]
        self.assertEqual(top["id"], trusted_untested["id"])
        self.assertGreater(top["empirical_support"], 0.35)
        self.assertGreater(top["context_relevance"], 0.40)
        self.assertGreater(top["source_quality"], 0.80)
        self.assertGreater(top["freshness"], 0.80)
        self.assertGreater(top["final_priority"], 0.50)
        self.assertEqual(top["verification_method"], "ab_hypothesis_test")


if __name__ == "__main__":
    unittest.main()
