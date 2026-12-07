"""End-to-end verification tests for P5 (#23-#25) & Final 6 System Acceptance Criteria."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from adsup_central_hub.backend.services import production_jobs
from apps.creator_article.media_planner import plan_media_for_job
from apps.creator_article.video_renderer import render_preview
from shared.core.editorial.locked_script import build_storyboard
from shared.core.learning.experiment_manager import ExperimentManager
from shared.core.learning.knowledge_vault import (
    KnowledgeVault,
    compute_verification_stage,
)
from shared.core.learning.self_learning_critic import run_daily_learning_cycle
from shared.core.runtime.decision_log import (
    VideoDecisionLogStore,
    build_system_readiness_report,
    extract_visual_assets_from_job,
)
from shared.core.runtime.production_ledger import record_production_item


def _make_ab_records(
    exp_id: str,
    *,
    channel_id: str = "Adsupnews",
    story_type: str = "breaking_update",
    control_n: int = 30,
    treatment_n: int = 30,
    control_watch: float = 34.0,
    treatment_watch: float = 46.0,
) -> list[dict]:
    records: list[dict] = []
    duration = 20.0
    for i in range(control_n):
        records.append({
            "video_id": f"{exp_id}_ctrl_{i:03d}",
            "channel_id": channel_id,
            "source_type": "article",
            "story_type": story_type,
            "experiment_id": exp_id,
            "experiment_variant": "control",
            "duration": duration,
            "average_watch_time": round(duration * (control_watch / 100.0), 3),
            "views": 12000 + i * 10,
            "watched_full_rate": 0.24,
            "retention_2s": 0.62,
            "retention_6s": 0.40,
            "likes": 250,
            "comments": 20,
            "shares": 35,
            "saves": 20,
            "follows": 15,
            "published_at": "2026-09-01T00:00:00+00:00",
            "measured_at": "2026-09-02T00:00:00+00:00",
            "measurement_window": "24h",
        })
    for i in range(treatment_n):
        records.append({
            "video_id": f"{exp_id}_trt_{i:03d}",
            "channel_id": channel_id,
            "source_type": "article",
            "story_type": story_type,
            "experiment_id": exp_id,
            "experiment_variant": "treatment",
            "duration": duration,
            "average_watch_time": round(duration * (treatment_watch / 100.0), 3),
            "views": 13500 + i * 10,
            "watched_full_rate": 0.32,
            "retention_2s": 0.74,
            "retention_6s": 0.54,
            "likes": 340,
            "comments": 30,
            "shares": 60,
            "saves": 40,
            "follows": 28,
            "published_at": "2026-09-01T00:00:00+00:00",
            "measured_at": "2026-09-02T00:00:00+00:00",
            "measurement_window": "24h",
        })
    return records


class TestP5Item23FiveVerificationStates(unittest.TestCase):
    """#23: Distinguish 5 verification states; ONLY valid A/B-tested entries get 'Đã kiểm chứng'."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p5_item23_")
        self.db_path = Path(self.tmp) / "vault.db"
        self.exp_path = Path(self.tmp) / "experiments.json"
        self.vault = KnowledgeVault(db_path=self.db_path)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_all_five_verification_stages_clearly_separated(self):
        # 1) Quan sát (observation): harvested competitor signal
        obs, _ = self.vault.upsert_entry(
            channel_id="_competitor_pool",
            kind="competitor_insight",
            title="Nhịp cắt cảnh nhanh 2.5s",
            content="Cấu trúc mở đầu cắt cảnh 2.5 giây giúp giữ nhịp tin nhanh.",
            source="competitor_video",
            source_url="https://tiktok.com/@rival/video/111",
        )
        self.assertEqual(obs["verification_stage"], "observation")
        self.assertEqual(obs["verification_label"], "Quan sát")
        self.assertFalse(obs["is_experiment_verified"])

        # 2) Đề xuất (proposed): Critic suggestion AND human-approved without A/B test MUST NOT be "Đã kiểm chứng"
        prop, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Hook đối lập giá vàng",
            content="Mở bài bằng cú đảo chiều giá vàng trong nước so với thế giới.",
            source="critic_generated",
        )
        self.assertEqual(prop["verification_stage"], "proposed")
        self.assertEqual(prop["verification_label"], "Đề xuất")
        self.assertFalse(prop["is_experiment_verified"])

        approved_untested = self.vault.apply_feedback(prop["id"], "approve")
        self.assertEqual(approved_untested["status"], "approved")
        self.assertTrue(approved_untested["operator_approved"])
        self.assertFalse(approved_untested["is_experiment_verified"])
        self.assertNotEqual(approved_untested["verification_label"], "Đã kiểm chứng")
        self.assertEqual(approved_untested["verification_stage"], "proposed")

        # 3) Đang thử nghiệm (testing): linked to active A/B experiment collecting data
        hyp = self.vault.create_hypothesis(
            channel_id="Adsupnews",
            hypothesis="Hook đối lập tăng watch_percentage ở tin tài chính",
            primary_metric="median_watch_percentage",
            linked_entry_id=prop["id"],
            tested_variable="hook_type",
            story_type="breaking_update",
            control_value="result",
            treatment_value="conflict",
            auto_create_experiment=True,
            experiment_status="running",
            experiments_path=self.exp_path,
        )
        testing_entry = self.vault.list_entries(channel_id="Adsupnews", include_global=False)[0]
        self.assertEqual(testing_entry["verification_stage"], "testing")
        self.assertEqual(testing_entry["verification_label"], "Đang thử nghiệm")
        self.assertFalse(testing_entry["is_experiment_verified"])

        # 4) Đã kiểm chứng (verified): ONLY after >=30 control + >=30 treatment videos pass A/B test!
        win_records = _make_ab_records(
            hyp["experiment_id"], control_watch=32.0, treatment_watch=46.0
        )
        ev = self.vault.evaluate_hypotheses(
            experiment_records=win_records,
            experiments_path=self.exp_path,
            force_evaluate=True,
        )
        self.assertEqual(len(ev["validated"]), 1)
        verified_entry = self.vault.list_entries(
            channel_id="Adsupnews", status="validated", include_global=False
        )[0]
        self.assertEqual(verified_entry["verification_stage"], "verified")
        self.assertEqual(verified_entry["verification_label"], "Đã kiểm chứng")
        self.assertTrue(verified_entry["is_experiment_verified"])
        self.assertTrue(verified_entry["has_ab_evidence"])
        self.assertTrue(len(verified_entry["related_experiments"]) >= 1)
        self.assertTrue(len(verified_entry["related_videos"]) >= 1)

        # 5) Bị bác bỏ (rejected): via failed A/B test AND via operator reject
        from shared.core.learning.experiment_manager import ExperimentManager

        ExperimentManager(self.exp_path).set_status(hyp["experiment_id"], "completed")

        lose_entry, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Hook câu hỏi dài 25 từ",
            content="Mở đầu bằng câu hỏi dài hai vế giải thích toàn bộ bối cảnh.",
            source="critic_generated",
        )
        hyp_lose = self.vault.create_hypothesis(
            channel_id="Adsupnews",
            hypothesis="Hook câu hỏi dài tăng watch_percentage",
            primary_metric="median_watch_percentage",
            linked_entry_id=lose_entry["id"],
            tested_variable="hook_type",
            story_type="breaking_update",
            control_value="result",
            treatment_value="impact",
            auto_create_experiment=True,
            experiment_status="running",
            experiments_path=self.exp_path,
        )
        lose_records = _make_ab_records(
            hyp_lose["experiment_id"], control_watch=45.0, treatment_watch=30.0
        )
        ev_lose = self.vault.evaluate_hypotheses(
            experiment_records=lose_records,
            experiments_path=self.exp_path,
            force_evaluate=True,
        )
        self.assertEqual(len(ev_lose["rejected"]), 1)
        rejected_entry = self.vault.list_entries(
            channel_id="Adsupnews", status="rejected", include_global=False
        )[0]
        self.assertEqual(rejected_entry["verification_stage"], "rejected")
        self.assertEqual(rejected_entry["verification_label"], "Bị bác bỏ")
        self.assertFalse(rejected_entry["is_experiment_verified"])

        # Operator manual reject also moves entry cleanly to "Bị bác bỏ"
        op_rej_src, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Hook clickbait không kiểm chứng",
            content="Giật tít gây hiểu lầm người xem về chính sách mới.",
            source="critic_generated",
        )
        op_rejected = self.vault.apply_feedback(op_rej_src["id"], "reject")
        self.assertEqual(op_rejected["status"], "rejected")
        self.assertEqual(op_rejected["verification_stage"], "rejected")
        self.assertEqual(op_rejected["verification_label"], "Bị bác bỏ")

        # Stats & Graph accurately report all 5 stages (channel validated + promoted _global both verified)
        stats = self.vault.get_stats(channel_id="Adsupnews")
        self.assertGreaterEqual(stats["total_verified"], 1)
        self.assertEqual(stats["total_verified"], stats["by_verification_stage"]["verified"])
        self.assertEqual(stats["by_verification_stage"]["rejected"], 2)
        self.assertEqual(stats["by_verification_stage"]["observation"], 1)

        graph = self.vault.build_knowledge_graph()
        self.assertEqual(graph["summary"]["total_verified"], stats["total_verified"])
        entry_nodes = [n for n in graph["nodes"] if n["type"] == "entry"]
        self.assertTrue(all("verification_stage" in n and "verification_label" in n for n in entry_nodes))


class TestP5Item24HermesSelectionExplanation(unittest.TestCase):
    """#24: Every Hermes RAG suggestion exposes all 6 explainability fields."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p5_item24_")
        self.vault = KnowledgeVault(db_path=Path(self.tmp) / "vault.db")
        self.vault.upsert_entry(
            channel_id="taichinh24444h",
            kind="hook_pattern",
            title="Hook tác động trực tiếp giá vàng SJC",
            content="Với tin giá vàng SJC và lãi suất ngân hàng, mở bài bằng mức chênh lệch trực tiếp tới túi tiền người mua.",
            example_text="Giá vàng SJC tăng 2 triệu chỉ trong 1 sáng, người mua lỗ ngay khi vừa rời tiệm.",
            tags=["giá vàng", "tài chính", "ngân hàng"],
            source="operator_note",
            approved_by_operator=True,
            source_url="https://vnexpress.net/gia-vang-sjc-tang-manh.html",
            publisher_name="VnExpress Kinh doanh",
            evidence_excerpt="Phân tích giữ chân nhóm tin giá vàng SJC quý 4.",
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rag_returns_complete_6_part_selection_explanation(self):
        res = self.vault.retrieve_relevant(
            "taichinh24444h",
            query_text="Giá vàng SJC và tỷ giá ngân hàng hôm nay biến động mạnh",
            top_k=5,
            allow_embedding=False,
        )
        self.assertGreaterEqual(len(res["items"]), 1)
        item = res["items"][0]
        expl = item.get("selection_explanation")
        self.assertIsInstance(expl, dict)

        # 1. Lý do liên quan
        self.assertTrue(expl["relevance_reason"])
        self.assertIn("Tài chính", expl["relevance_reason"])

        # 2. Chủ đề khớp
        domains = [t["domain"] for t in expl["matched_topics"]]
        self.assertIn("finance", domains)
        self.assertTrue(len(expl["matched_keywords"]) >= 1)

        # 3. Nguồn bằng chứng
        ev = expl["evidence_source"]
        self.assertEqual(ev["publisher_name"], "VnExpress Kinh doanh")
        self.assertTrue(ev["source_url"].startswith("https://"))
        self.assertTrue(ev["evidence_excerpt"])

        # 4. Điểm liên quan
        rs = expl["relevance_score"]
        self.assertGreater(rs["context_relevance"], 0.25)
        self.assertGreater(rs["final_priority"], 0.0)

        # 5. Trạng thái kiểm chứng
        vs = expl["verification_status"]
        self.assertEqual(vs["stage"], "proposed")
        self.assertFalse(vs["is_experiment_verified"])
        self.assertNotEqual(vs["label"], "Đã kiểm chứng")

        # 6. Những trường hợp không nên áp dụng
        dna = expl["do_not_apply_when"]
        self.assertIsInstance(dna, list)
        self.assertGreaterEqual(len(dna), 2)
        self.assertTrue(any("chủ đề xung đột" in r.lower() or "chưa qua kiểm chứng a/b" in r.lower() for r in dna))


class TestP5Item25VideoDecisionLog(unittest.TestCase):
    """#25: Per-video decision log captures all 7 sections and allows opening full lineage."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p5_item25_")
        self.store = VideoDecisionLogStore(db_path=Path(self.tmp) / "decisions.db")
        self.jobs_dir = os.path.join(self.tmp, "jobs")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_full_7_section_lineage_and_analytics_sync(self):
        # Create a real production job with media_plan to test visual asset extraction
        doc = {
            "schema_version": 1,
            "hook": "Giá vàng SJC tăng sốc đầu phiên sáng nay.",
            "script_voice": "Thị trường vàng trong nước ghi nhận biến động mạnh ngay đầu giờ giao dịch.",
            "beats": [
                {
                    "beat_number": 1,
                    "role": "hook",
                    "duration_hint": 2.0,
                    "visual_query": "DATA GRAPHIC: Giá vàng SJC +2 triệu/lượng",
                    "on_screen_text": "+2 TRIỆU/LƯỢNG",
                }
            ],
        }
        sb = build_storyboard(doc)
        job_id, _ = production_jobs.save_job(
            doc, channel_id="taichinh24444h", validation={"passed": True, "beat_count": 1}, storyboard=sb, jobs_dir=self.jobs_dir
        )
        plan_media_for_job(job_id, jobs_dir=self.jobs_dir)
        extracted_assets = extract_visual_assets_from_job(job_id, jobs_dir=self.jobs_dir)

        # Record script -> render -> publish -> post-publish metrics
        rec = self.store.record_decision(
            channel_id="taichinh24444h",
            production_job_id=job_id,
            input_article={
                "url": "https://vnexpress.net/gia-vang-tang-soc-123.html",
                "title": "Giá vàng SJC tăng sốc đầu phiên",
                "source_name": "VnExpress",
                "topic_domains": ["finance"],
            },
            prompt_model={
                "provider": "gemini",
                "model_used": "gemini-2.5-flash",
                "prompt_version": "gemini_playbook_v4",
                "playbook_version": 4,
            },
            rag_knowledge_used=[
                {
                    "id": 12,
                    "kind": "hook_pattern",
                    "title": "Hook tác động túi tiền",
                    "content": "Mở thẳng vào con số chênh lệch ảnh hưởng người mua.",
                    "verification_stage": "verified",
                    "verification_label": "Đã kiểm chứng",
                    "is_experiment_verified": True,
                    "context_relevance": 0.84,
                    "final_priority": 0.79,
                }
            ],
            selected_hook_and_script={
                "title_tiktok": "Giá vàng SJC tăng sốc 2 triệu",
                "selected_hook": doc["hook"],
                "hook_type": "number",
                "script_voice": doc["script_voice"],
                "story_type": "breaking_update",
                "editorial_score": 88,
                "originality_passed": True,
            },
            visual_assets_used={
                **extracted_assets,
                "drive_link": "https://drive.google.com/file/d/abc123",
                "sheet_row": 42,
            },
            experiment_applied={
                "experiment_id": "exp_hook_num_01",
                "experiment_variant": "treatment",
                "tested_variable": "hook_type",
                "experiment_value": "number",
                "hypothesis_id": 7,
                "knowledge_id": 12,
            },
            timeline_event={"stage": "published", "status": "completed", "summary": "Đã xuất video lên Drive"},
        )

        updated = self.store.update_post_publish_metrics(
            rec["decision_id"],
            {
                "video_id": "7450011223344",
                "views": 185000,
                "likes": 6200,
                "comments": 410,
                "shares": 920,
                "saves": 710,
                "follows": 320,
                "watch_percentage": 56.4,
                "watched_full_rate": 38.2,
                "retention_2s": 79.0,
                "retention_6s": 58.5,
                "performance_score": 82.5,
            },
        )

        # Open video by decision_id, production_job_id, or tiktok_video_id
        opened = self.store.get_decision(updated["decision_id"])
        self.assertIsNotNone(opened)
        self.assertEqual(self.store.get_decision(job_id)["decision_id"], updated["decision_id"])
        self.assertEqual(self.store.get_decision("7450011223344")["decision_id"], updated["decision_id"])

        # All 7 sections complete
        self.assertEqual(opened["input_article"]["url"], "https://vnexpress.net/gia-vang-tang-soc-123.html")
        self.assertEqual(opened["prompt_model"]["prompt_version"], "gemini_playbook_v4")
        self.assertEqual(len(opened["rag_knowledge_used"]), 1)
        self.assertEqual(opened["selected_hook_and_script"]["selected_hook"], doc["hook"])
        self.assertEqual(len(opened["visual_assets_used"]["assets"]), 1)
        self.assertEqual(opened["experiment_applied"]["experiment_id"], "exp_hook_num_01")
        self.assertEqual(opened["post_publish_results"]["views"], 185000)
        self.assertEqual(opened["outcome_status"], "strong")
        self.assertTrue(all(opened["trace_completeness"].values()), opened["trace_completeness"])

        # Ledger + Analytics auto-sync test
        ledger_path = Path(self.tmp) / "ledger.jsonl"
        metrics_path = Path(self.tmp) / "metrics.json"
        record_production_item(
            channel_id="Adsupnews",
            source_type="article",
            source_url="https://vnexpress.net/chung-cu-phi-moi.html",
            title_tiktok="Chung cư TP.HCM điều chỉnh khung phí quản lý mới",
            hook="Cư dân chung cư TP.HCM bất ngờ trước khung phí quản lý mới",
            script_voice="UBND thành phố vừa ban hành khung giá quản lý chung cư mới.",
            experiment_id="exp_sync_01",
            experiment_variant="control",
            path=ledger_path,
        )
        metrics_path.write_text(
            json.dumps(
                {
                    "synced_at": "2026-12-06T09:00:00+00:00",
                    "channels": {
                        "Adsupnews": {
                            "synced_at": "2026-12-06T09:00:00+00:00",
                            "videos": [
                                {
                                    "video_id": "74999887766",
                                    "title": "Chung cư TP.HCM điều chỉnh khung phí quản lý mới",
                                    "views": 64000,
                                    "likes": 1900,
                                    "comments": 120,
                                    "shares": 240,
                                    "performance_score": 71.0,
                                    "posted_at": "2026-12-05T10:00:00+00:00",
                                }
                            ],
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        sync_res = self.store.sync_from_ledger_and_analytics(
            ledger_path=ledger_path, synced_metrics_path=metrics_path
        )
        self.assertEqual(sync_res["synced_entries"], 1)
        self.assertEqual(sync_res["metrics_linked"], 1)
        synced_video = self.store.get_decision("74999887766")
        self.assertIsNotNone(synced_video)
        self.assertEqual(synced_video["outcome_status"], "strong")
        self.assertEqual(synced_video["experiment_applied"]["experiment_id"], "exp_sync_01")


class TestFinalSixAcceptanceCriteria(unittest.TestCase):
    """End-to-end verification of all 6 final system acceptance conditions."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="final_6_checks_")
        self.vault_db = Path(self.tmp) / "vault.db"
        self.exp_path = Path(self.tmp) / "experiments.json"
        self.dec_db = Path(self.tmp) / "decisions.db"
        self.jobs_dir = os.path.join(self.tmp, "jobs")
        self.vault = KnowledgeVault(db_path=self.vault_db)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_all_six_final_conditions_hold_simultaneously(self):
        import inspect

        # 1. Không còn kiến thức chưa kiểm chứng tự động đi vào sản xuất
        self.assertIs(inspect.signature(run_daily_learning_cycle).parameters["auto_approve"].default, False)
        unverified, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Giả thuyết thời tiết chưa duyệt",
            content="Mở bài bão lũ bằng câu cảnh báo khẩn cấp gió giật cấp 12.",
            source="critic_generated",
        )
        self.assertEqual(unverified["status"], "proposed")
        rag_before = self.vault.retrieve_relevant(
            "Adsupnews", query_text="Bão số 5 gió giật cấp 12 miền Trung", allow_embedding=False
        )
        self.assertEqual(rag_before["items"], [])

        # 2. Cùng một entry đồng bộ 10 lần không làm tăng wins / confidence / empirical_support
        first_wins = unverified["wins_count"]
        first_conf = unverified["confidence"]
        first_emp = unverified["empirical_support"]
        last_entry = unverified
        for _ in range(10):
            last_entry, created = self.vault.upsert_entry(
                channel_id="Adsupnews",
                kind="hook_pattern",
                title="Giả thuyết thời tiết chưa duyệt",
                content="Mở bài bão lũ bằng câu cảnh báo khẩn cấp gió giật cấp 12.",
                source="critic_generated",
            )
            self.assertFalse(created)
        self.assertEqual(last_entry["wins_count"], first_wins)
        self.assertEqual(last_entry["confidence"], first_conf)
        self.assertEqual(last_entry["empirical_support"], first_emp)
        self.assertEqual(last_entry["duplicate_count"], 10)

        # 3. RAG trả đúng kiến thức theo chủ đề hoặc trả rỗng khi không đủ liên quan
        self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            title="Hook tin game esports",
            content="Tin game liên quân mobile và giải đấu esports mở đầu bằng pha lật kèo rank cao thủ.",
            tags=["game", "esports"],
            source="operator_note",
            approved_by_operator=True,
        )
        rag_weather = self.vault.retrieve_relevant(
            "Adsupnews",
            query_text="Dự báo thời tiết bão lũ áp thấp nhiệt đới mưa lớn miền Trung",
            allow_embedding=False,
        )
        self.assertEqual(rag_weather["items"], [])

        # 4. Video không được render nếu cảnh bắt buộc có hình nhưng chưa tìm được asset hợp lệ
        doc = {
            "schema_version": 1,
            "hook": "Bão lớn đổ bộ miền Trung",
            "script_voice": "Mưa lớn gây ngập sâu nhiều tuyến phố ven biển.",
            "beats": [
                {
                    "beat_number": 1,
                    "role": "hook",
                    "duration_hint": 2.0,
                    "visual_query": "ngập lụt đường phố Đà Nẵng",
                    "on_screen_text": "BÃO ĐỔ BỘ",
                }
            ],
        }
        sb = build_storyboard(doc)
        job_id, _ = production_jobs.save_job(
            doc, channel_id="Adsupnews", validation={"passed": True, "beat_count": 1}, storyboard=sb, jobs_dir=self.jobs_dir
        )
        plan_media_for_job(
            job_id,
            jobs_dir=self.jobs_dir,
            http_get=lambda _u, _h: {"videos": [], "photos": []},
            http_download=lambda _u, _d: 0,
        )
        with self.assertRaises(ValueError) as ctx:
            render_preview(job_id, jobs_dir=self.jobs_dir)
        self.assertIn("MEDIA_REQUIRED", str(ctx.exception))
        self.assertEqual(production_jobs.load_job(job_id, jobs_dir=self.jobs_dir)["status"], "media_required")

        # 5. Mọi bài học đã xác nhận đều có A/B test và video bằng chứng
        hyp = self.vault.create_hypothesis(
            channel_id="Adsupnews",
            hypothesis="Hook cảnh báo bão tăng watch_percentage",
            primary_metric="median_watch_percentage",
            linked_entry_id=unverified["id"],
            tested_variable="hook_type",
            story_type="warning",
            control_value="result",
            treatment_value="conflict",
            auto_create_experiment=True,
            experiment_status="running",
            experiments_path=self.exp_path,
        )
        self.vault.evaluate_hypotheses(
            experiment_records=_make_ab_records(
                hyp["experiment_id"], story_type="warning", control_watch=30.0, treatment_watch=48.0
            ),
            experiments_path=self.exp_path,
            force_evaluate=True,
        )
        validated = self.vault.list_entries(status="validated", include_global=True)
        self.assertGreaterEqual(len(validated), 1)
        # EVERY validated entry (including promoted _global copy) MUST carry A/B experiment & video proof
        for v in validated:
            self.assertTrue(v["is_experiment_verified"], v)
            self.assertEqual(v["verification_label"], "Đã kiểm chứng")
            self.assertGreaterEqual(len(v["related_experiments"]), 1, v)
            self.assertGreaterEqual(len(v["related_videos"]), 1, v)

        # 6. Truy ngược từ video đầu ra về bài báo, prompt, kiến thức, hình ảnh, số liệu + system readiness report
        dec_store = VideoDecisionLogStore(db_path=self.dec_db)
        dec = dec_store.record_decision(
            channel_id="Adsupnews",
            production_job_id=job_id,
            input_article={"url": "https://vnexpress.net/bao-mien-trung.html", "title": "Bão miền Trung"},
            prompt_model={"provider": "gemini", "model_used": "gemini-2.5-flash", "prompt_version": "v2"},
            rag_knowledge_used=validated,
            selected_hook_and_script={"selected_hook": doc["hook"], "script_voice": doc["script_voice"]},
            visual_assets_used=extract_visual_assets_from_job(job_id, jobs_dir=self.jobs_dir),
            experiment_applied={"experiment_id": hyp["experiment_id"], "experiment_variant": "treatment"},
            post_publish_results={"video_id": "vid_final_001", "views": 95000, "performance_score": 78.0},
        )
        traced = dec_store.get_decision("vid_final_001")
        self.assertEqual(traced["decision_id"], dec["decision_id"])
        self.assertTrue(all(traced["trace_completeness"].values()))

        readiness = build_system_readiness_report(
            vault_db_path=self.vault_db,
            decision_log_db_path=self.dec_db,
        )
        self.assertTrue(readiness["all_passed"], readiness)


class TestP5ApiRoutes(unittest.TestCase):
    """Smoke-test new FastAPI P5 decision-log & system-readiness endpoints."""

    def test_decision_log_and_readiness_api(self):
        from adsup_central_hub.backend.main import app
        from adsup_central_hub.backend.core.auth_service import (
            create_session_token,
            ensure_auth_store,
        )

        ensure_auth_store()
        headers = {"Authorization": f"Bearer {create_session_token('admin')}"}
        client = TestClient(app)
        r_ready = client.get("/api/learning/system-readiness", headers=headers)
        self.assertEqual(r_ready.status_code, 200)
        body = r_ready.json()
        self.assertIn("checks", body)
        self.assertTrue(body["checks"]["no_auto_approve_unverified"]["passed"])
        self.assertTrue(body["checks"]["validated_entries_have_ab_and_videos"]["passed"])

        r_list = client.get("/api/learning/decision-logs?limit=10", headers=headers)
        self.assertEqual(r_list.status_code, 200)
        self.assertIn("items", r_list.json())


if __name__ == "__main__":
    unittest.main()
