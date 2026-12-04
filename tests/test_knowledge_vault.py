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

        # Near-duplicate reinforces instead of creating duplicate
        reinforced, created2 = self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="editorial_rule",
            content="Luôn nêu thẳng mức biến động giá vàng SJC trong 8 từ đầu Hook!",
            tags=["hook"],
            source="critic_auto",
        )
        self.assertFalse(created2)
        self.assertEqual(reinforced["id"], entry["id"])
        self.assertGreater(reinforced["confidence"], entry["confidence"])
        self.assertIn("hook", reinforced["tags"])

        # Upvote boosts confidence
        up = self.vault.apply_feedback(entry["id"], "upvote")
        self.assertGreater(up["confidence"], reinforced["confidence"])

        # Repeated downvotes drop below 0.30 and auto-archive
        cur = up
        for _ in range(5):
            cur = self.vault.apply_feedback(entry["id"], "downvote")
        self.assertLess(cur["confidence"], 0.30)
        self.assertEqual(cur["status"], "archived")

        # Restore reactivates entry
        restored = self.vault.apply_feedback(entry["id"], "restore")
        self.assertEqual(restored["status"], "active")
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
        store.set_mode("Adsupnews", "full_auto")
        store.propose_playbook("Adsupnews", real_pb)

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

        # Full run_critic_for_channel with failing Gemini keeps prior real lessons intact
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
        active = out["state"]["active_playbook"]
        self.assertEqual(active["model_used"], "statistical_fallback")
        self.assertEqual(active["do_rules"], real_pb["do_rules"])
        self.assertEqual(active["losing_examples"], real_pb["losing_examples"])
        self.assertIn("bảo toàn", out["warning"].lower())

    def test_hypothesis_verification_updates_linked_confidence(self) -> None:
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
        self.vault.create_hypothesis(
            channel_id="adsup_sport",
            hypothesis="Đưa bước ngoặt phút bù giờ vào đầu hook giúp tăng median views",
            target_metric="median_views",
            baseline_value=1000.0,
            linked_entry_id=win_entry["id"],
            min_wait_hours=1,
        )
        self.vault.create_hypothesis(
            channel_id="adsup_sport",
            hypothesis="Mở bằng lịch sử đối đầu 10 năm giúp tăng median score",
            target_metric="median_score",
            baseline_value=60.0,
            linked_entry_id=lose_entry["id"],
            min_wait_hours=1,
        )

        # +25% views validates win_entry (+0.12 conf); -25% score rejects lose_entry (-0.15 -> 0.25 -> archived)
        eval_res = self.vault.evaluate_hypotheses(
            {"adsup_sport": {"median_views": 1250.0, "median_score": 45.0}},
            force_evaluate=True,
        )
        self.assertEqual(len(eval_res["validated"]), 1)
        self.assertEqual(len(eval_res["rejected"]), 1)

        all_entries = {e["id"]: e for e in self.vault.list_entries(channel_id="adsup_sport", include_global=False)}
        self.assertAlmostEqual(all_entries[win_entry["id"]]["confidence"], 0.77, places=2)
        self.assertEqual(all_entries[win_entry["id"]]["wins_count"], 1)
        self.assertAlmostEqual(all_entries[lose_entry["id"]]["confidence"], 0.25, places=2)
        self.assertEqual(all_entries[lose_entry["id"]]["status"], "archived")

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

        app = FastAPI()
        app.include_router(learning_router)
        client = TestClient(app)

        with mock.patch(
            "shared.core.knowledge_vault.KnowledgeVault",
            side_effect=lambda *a, **kw: KnowledgeVault(db_path=self.db_path),
        ), mock.patch(
            "shared.core.metrics_collector.load_synced_metrics",
            return_value={
                "channels": {
                    "Adsupnews": {"median_views": 3600.0, "median_score": 70.0}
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

            # Create hypothesis & evaluate
            r_hyp = client.post(
                "/api/learning/hypotheses",
                json={
                    "channel_id": "Adsupnews",
                    "hypothesis": "Nêu rõ tuyến đường ùn tắc tăng median views",
                    "target_metric": "median_views",
                    "baseline_value": 2500.0,
                    "linked_entry_id": entry_id,
                },
            )
            self.assertEqual(r_hyp.status_code, 200)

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


if __name__ == "__main__":
    unittest.main()
