"""P2 Acceptance Tests: Experiment-backed Hypothesis Verification (#10-#14)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.core.learning.experiment_manager import (
    EXPERIMENT_VARIABLES,
    MIN_SAMPLE_PER_ARM,
    ExperimentManager,
    evaluate_experiment,
    experiment_instruction,
    normalize_experiment,
    validate_experiment_design,
)
from shared.core.learning.knowledge_vault import KnowledgeVault
from shared.core.learning.performance_analyzer import (
    aggregate_performance,
    normalize_performance_record,
)
from shared.services.performance_store import PerformanceStore


def _video_row(
    video_id: str,
    *,
    channel_id: str = "Adsupnews",
    experiment_id: str = "exp-hook-1",
    variant: str = "control",
    story_type: str = "explainer",
    views: int | None = 2000,
    duration: float = 20.0,
    average_watch_time: float | None = 10.0,
    watched_full_rate: float | None = 0.30,
    retention_2s: float | None = 0.78,
    retention_6s: float | None = 0.55,
    likes: int | None = 40,
    comments: int | None = 5,
    shares: int | None = 8,
    saves: int | None = 6,
    follows: int | None = 3,
) -> dict:
    row: dict = {
        "video_id": video_id,
        "channel_id": channel_id,
        "source_type": "article",
        "story_type": story_type,
        "experiment_id": experiment_id,
        "experiment_variant": variant,
        "duration": duration,
        "published_at": "2026-09-01T00:00:00+00:00",
        "measured_at": "2026-09-02T00:00:00+00:00",
        "measurement_window": "24h",
    }
    optional_fields = {
        "views": views,
        "average_watch_time": average_watch_time,
        "watched_full_rate": watched_full_rate,
        "retention_2s": retention_2s,
        "retention_6s": retention_6s,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "saves": saves,
        "follows": follows,
    }
    for k, v in optional_fields.items():
        if v is not None:
            row[k] = v
    return row


class P2ExperimentsHypothesesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "knowledge_vault.db"
        self.exp_path = Path(self.tmp_dir.name) / "experiments.json"
        self.perf_path = Path(self.tmp_dir.name) / "performance.sqlite3"
        self.vault = KnowledgeVault(db_path=self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    # ------------------------------------------------------------------
    # P2 #10: Traceability Chain & No Channel-Wide Aggregate Evaluation
    # ------------------------------------------------------------------
    def test_p2_10_full_traceability_chain_and_never_uses_channel_wide_aggregates(self) -> None:
        entry, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="hook_pattern",
            content="Dùng hook mâu thuẫn số liệu ngay câu đầu để giữ người xem qua mốc 6 giây.",
            source="critic_generated",
            status="testing",
        )
        self.assertEqual(entry["status"], "testing")
        self.assertEqual(entry["empirical_support"], 0.0)

        # 1) Hypothesis WITHOUT linked experiment MUST NOT validate from channel-wide metrics!
        h_unlinked = self.vault.create_hypothesis(
            channel_id="Adsupnews",
            hypothesis="Hook mâu thuẫn số liệu tăng giữ chân 6 giây",
            primary_metric="median_retention_6s",
            linked_entry_id=entry["id"],
            experiments_path=self.exp_path,
        )
        self.assertEqual(h_unlinked["status"], "collecting_data")
        ev_unlinked = self.vault.evaluate_hypotheses(
            {"Adsupnews": {"median_views": 999999.0, "median_retention_6s": 95.0}},
            experiment_records=[],
            experiments_path=self.exp_path,
            force_evaluate=True,
        )
        self.assertEqual(len(ev_unlinked["validated"]), 0)
        self.assertEqual(len(ev_unlinked["rejected"]), 0)
        self.assertEqual(len(ev_unlinked["pending"]), 1)
        self.assertEqual(ev_unlinked["pending"][0]["status"], "collecting_data")
        self.assertEqual(ev_unlinked["pending"][0]["provisional_report"]["reason"], "missing_experiment_link")

        # 2) Link a real single-variable Experiment -> full chain knowledge_id -> hypothesis_id -> experiment_id -> videos -> result
        exp = ExperimentManager(str(self.exp_path)).upsert({
            "experiment_id": "exp-chain-hook",
            "name": "Hook conflict vs result",
            "channel_id": "Adsupnews",
            "status": "running",
            "tested_variable": "hook_type",
            "knowledge_id": entry["id"],
            "hypothesis_id": h_unlinked["id"],
            "story_type": "explainer",
            "primary_metric": "median_retention_6s",
            "minimum_sample_size": 30,
            "variants": [
                {"name": "control", "weight": 50, "changes": {"hook_type": "result"}},
                {"name": "treatment", "weight": 50, "changes": {"hook_type": "conflict"}},
            ],
        })
        linked_h = self.vault.link_hypothesis_experiment(
            h_unlinked["id"], exp["experiment_id"], experiments_path=self.exp_path
        )
        self.assertEqual(linked_h["experiment_id"], "exp-chain-hook")
        self.assertEqual(linked_h["tested_variable"], "hook_type")

        # Store 30 control + 30 treatment videos in PerformanceStore
        records = [
            *[_video_row(f"c-{i}", experiment_id="exp-chain-hook", variant="control", retention_6s=0.50) for i in range(30)],
            *[_video_row(f"t-{i}", experiment_id="exp-chain-hook", variant="treatment", retention_6s=0.68) for i in range(30)],
        ]
        with PerformanceStore(str(self.perf_path)) as store:
            store.upsert_many(records)

        ev = self.vault.evaluate_hypotheses(
            {"Adsupnews": {"median_views": 4000.0}},
            experiments_path=self.exp_path,
            performance_db_path=self.perf_path,
            force_evaluate=False,
        )
        self.assertEqual(len(ev["validated"]), 1)
        result_h = ev["validated"][0]
        chain = result_h["linkage_chain"]
        self.assertEqual(chain["knowledge_id"], entry["id"])
        self.assertEqual(chain["hypothesis_id"], h_unlinked["id"])
        self.assertEqual(chain["experiment_id"], "exp-chain-hook")
        self.assertEqual(len(chain["control_videos"]), 30)
        self.assertEqual(len(chain["treatment_videos"]), 30)
        self.assertEqual(chain["result"], "validated")

        # Verify knowledge entry was updated with experiment & video references
        updated_entry = self.vault.list_entries(channel_id="Adsupnews", include_global=False)[0]
        self.assertEqual(updated_entry["status"], "validated")
        self.assertEqual(updated_entry["source"], "experiment_result")
        self.assertGreater(updated_entry["empirical_support"], 0.35)
        self.assertTrue(any("exp-chain-hook" in e for e in updated_entry["related_experiments"]))
        self.assertTrue(any(v.startswith("t-") for v in updated_entry["related_videos"]))

    # ------------------------------------------------------------------
    # P2 #11: Single Variable Per Experiment & Multi-Variable Warning
    # ------------------------------------------------------------------
    def test_p2_11_single_variable_enforced_and_multi_variable_warns_and_rejects(self) -> None:
        # Multi-variable inside variants -> warning + invalid + rejected
        multi_payload = {
            "experiment_id": "exp-multi-bad",
            "channel_id": "Adsupnews",
            "tested_variable": "hook_type",
            "primary_metric": "median_watch_percentage",
            "variants": [
                {"name": "control", "weight": 50, "changes": {"hook_type": "result", "subtitle_style": "normal"}},
                {"name": "treatment", "weight": 50, "changes": {"hook_type": "conflict", "subtitle_style": "keyword_highlight"}},
            ],
        }
        check = validate_experiment_design(multi_payload)
        self.assertFalse(check["valid"])
        self.assertTrue(check["warnings"])
        self.assertIn("ĐÚNG 1 biến", check["warnings"][0])
        with self.assertRaises(ValueError):
            normalize_experiment(multi_payload)

        # Multi-variable via changed_variables on create_hypothesis -> rejected!
        with self.assertRaises(ValueError) as ctx:
            self.vault.create_hypothesis(
                channel_id="Adsupnews",
                hypothesis="Đổi cả hook và phụ đề cùng lúc để tăng completion",
                primary_metric="median_watched_full_rate",
                tested_variable="hook_type",
                changed_variables=["hook_type", "subtitle_style"],
                control_value="result",
                treatment_value="conflict",
                auto_create_experiment=True,
                experiments_path=self.exp_path,
            )
        self.assertIn("MULTI_VARIABLE_EXPERIMENT_NOT_ALLOWED", str(ctx.exception))

        # Valid single-variable experiment populates held_constant with all other variables
        valid_exp = normalize_experiment({
            "experiment_id": "exp-single-ok",
            "channel_id": "Adsupnews",
            "tested_variable": "hook_type",
            "primary_metric": "median_watch_percentage",
            "variants": [
                {"name": "control", "weight": 50, "changes": {"hook_type": "result"}},
                {"name": "treatment", "weight": 50, "changes": {"hook_type": "conflict"}},
            ],
        })
        self.assertEqual(valid_exp["tested_variable"], "hook_type")
        self.assertEqual(
            set(valid_exp["held_constant"]),
            set(EXPERIMENT_VARIABLES.keys()) - {"hook_type"},
        )
        instr = experiment_instruction({
            "experiment_variable": "hook_type",
            "experiment_value": "conflict",
        })
        self.assertIn("Giữ nguyên cố định các biến khác", instr)
        self.assertIn("subtitle_style", instr)

    # ------------------------------------------------------------------
    # P2 #12: Minimum Sample Threshold (>=30 Control & >=30 Treatment, same channel & story_type)
    # ------------------------------------------------------------------
    def test_p2_12_minimum_30_per_arm_and_same_channel_and_story_type(self) -> None:
        exp = normalize_experiment({
            "experiment_id": "exp-sample-gate",
            "channel_id": "Adsupnews",
            "tested_variable": "cta_mode",
            "primary_metric": "shares_per_1000",
            "minimum_sample_size": 10,  # Should be clamped up to MIN_SAMPLE_PER_ARM (30)!
            "variants": [
                {"name": "control", "weight": 50, "changes": {"cta_mode": "none"}},
                {"name": "treatment", "weight": 50, "changes": {"cta_mode": "specific"}},
            ],
        })
        self.assertEqual(exp["minimum_sample_size"], MIN_SAMPLE_PER_ARM)

        # Case A: 29 control + 30 treatment -> STILL collecting_data!
        rows_29_30 = [
            *[_video_row(f"c-{i}", experiment_id="exp-sample-gate", variant="control", shares=5) for i in range(29)],
            *[_video_row(f"t-{i}", experiment_id="exp-sample-gate", variant="treatment", shares=15) for i in range(30)],
        ]
        rep_29 = evaluate_experiment(exp, rows_29_30)
        self.assertFalse(rep_29["eligible"])
        self.assertEqual(rep_29["status"], "collecting_data")
        self.assertEqual(rep_29["control_count"], 29)
        self.assertEqual(rep_29["treatment_count"], 30)
        self.assertEqual(rep_29["missing_control"], 1)
        self.assertEqual(rep_29["missing_treatment"], 0)

        # Case B: 30 control (explainer) + 30 treatment (news) -> DIFFERENT story_type -> collecting_data!
        rows_mismatch_story = [
            *[_video_row(f"c-{i}", experiment_id="exp-sample-gate", variant="control", story_type="explainer", shares=5) for i in range(30)],
            *[_video_row(f"t-{i}", experiment_id="exp-sample-gate", variant="treatment", story_type="news", shares=15) for i in range(30)],
        ]
        rep_story = evaluate_experiment(exp, rows_mismatch_story)
        self.assertFalse(rep_story["eligible"])
        self.assertEqual(rep_story["status"], "collecting_data")
        self.assertEqual(rep_story["control_count"], 0)
        self.assertEqual(rep_story["treatment_count"], 0)
        self.assertEqual(rep_story["missing_control"], 30)
        self.assertEqual(rep_story["missing_treatment"], 30)

        # Case C: 30 control (Adsupnews) + 30 treatment (adsup_sport) -> DIFFERENT channel -> collecting_data!
        rows_mismatch_ch = [
            *[_video_row(f"c-{i}", channel_id="Adsupnews", experiment_id="exp-sample-gate", variant="control", shares=5) for i in range(30)],
            *[_video_row(f"t-{i}", channel_id="adsup_sport", experiment_id="exp-sample-gate", variant="treatment", shares=15) for i in range(30)],
        ]
        rep_ch = evaluate_experiment(exp, rows_mismatch_ch)
        self.assertFalse(rep_ch["eligible"])
        self.assertEqual(rep_ch["status"], "collecting_data")
        self.assertEqual(rep_ch["missing_treatment"], 30)

        # Case D: 30 control + 30 treatment SAME channel & SAME story_type -> eligible!
        rows_30_30 = [
            *[_video_row(f"c-{i}", experiment_id="exp-sample-gate", variant="control", story_type="explainer", shares=5) for i in range(30)],
            *[_video_row(f"t-{i}", experiment_id="exp-sample-gate", variant="treatment", story_type="explainer", shares=15) for i in range(30)],
        ]
        rep_ok = evaluate_experiment(exp, rows_30_30)
        self.assertTrue(rep_ok["eligible"])
        self.assertEqual(rep_ok["status"], "ready_for_operator_review")
        self.assertEqual(rep_ok["missing_control"], 0)
        self.assertEqual(rep_ok["missing_treatment"], 0)
        self.assertEqual(rep_ok["leader"], "treatment")

    # ------------------------------------------------------------------
    # P2 #13: No Forced Confirmation When Under-Sampled (Provisional Report Only)
    # ------------------------------------------------------------------
    def test_p2_13_force_evaluate_only_updates_provisional_report_when_under_sampled(self) -> None:
        entry, _ = self.vault.upsert_entry(
            channel_id="Adsupnews",
            kind="editorial_rule",
            content="Đặt câu hỏi mở ở giây thứ 4 để tăng tỷ lệ lưu video.",
            source="critic_generated",
            status="testing",
        )
        hyp = self.vault.create_hypothesis(
            channel_id="Adsupnews",
            hypothesis="Câu hỏi mở ở giây thứ 4 giúp tăng lượt lưu video trên 1000 lượt xem",
            primary_metric="saves_per_1000",
            linked_entry_id=entry["id"],
            tested_variable="cta_mode",
            control_value="none",
            treatment_value="specific",
            story_type="explainer",
            auto_create_experiment=True,
            experiments_path=self.exp_path,
        )

        # Only 10 control + 12 treatment with HUGE +200% apparent lift
        under_sampled = [
            *[_video_row(f"c-{i}", experiment_id=hyp["experiment_id"], variant="control", saves=4) for i in range(10)],
            *[_video_row(f"t-{i}", experiment_id=hyp["experiment_id"], variant="treatment", saves=12) for i in range(12)],
        ]
        ev = self.vault.evaluate_hypotheses(
            {"Adsupnews": {"median_views": 2000.0}},
            experiment_records=under_sampled,
            experiments_path=self.exp_path,
            force_evaluate=True,
        )
        # MUST NOT validate or reject!
        self.assertEqual(len(ev["validated"]), 0)
        self.assertEqual(len(ev["rejected"]), 0)
        self.assertEqual(len(ev["provisional"]), 1)

        prov_h = ev["provisional"][0]
        self.assertEqual(prov_h["status"], "collecting_data")
        self.assertEqual(prov_h["control_count"], 10)
        self.assertEqual(prov_h["treatment_count"], 12)
        self.assertEqual(prov_h["missing_control"], 20)
        self.assertEqual(prov_h["missing_treatment"], 18)
        self.assertTrue(prov_h["provisional_report"]["provisional_only"])
        self.assertEqual(prov_h["provisional_report"]["missing_control"], 20)
        self.assertEqual(prov_h["provisional_report"]["missing_treatment"], 18)
        self.assertIsNotNone(prov_h["provisional_report"]["provisional_delta_pct"])
        self.assertIn("còn thiếu 20 video", prov_h["evidence_note"])
        self.assertIn("còn thiếu 18 video", prov_h["evidence_note"])

        # Linked knowledge entry remains completely untouched (not promoted to validated!)
        ent_after = self.vault.list_entries(channel_id="Adsupnews", status="testing", include_global=False)[0]
        self.assertEqual(ent_after["id"], entry["id"])
        self.assertEqual(ent_after["status"], "testing")
        self.assertEqual(ent_after["wins_count"], 0)
        self.assertEqual(ent_after["empirical_support"], 0.0)

    # ------------------------------------------------------------------
    # P2 #14: Proper Metrics (No Auto-Fill 0, Views Strictly Secondary/Normalized)
    # ------------------------------------------------------------------
    def test_p2_14_missing_metrics_never_zero_and_views_secondary_normalized(self) -> None:
        # 1) Raw views rejected as primary_metric in both ExperimentManager & KnowledgeVault
        with self.assertRaises(ValueError):
            self.vault.create_hypothesis(
                channel_id="Adsupnews",
                hypothesis="Tăng lượt xem thô bằng tiêu đề giật gân",
                primary_metric="median_views",
            )
        with self.assertRaises(ValueError):
            normalize_experiment({
                "experiment_id": "exp-views-bad",
                "channel_id": "Adsupnews",
                "tested_variable": "hook_type",
                "primary_metric": "median_views",
                "variants": [
                    {"name": "control", "weight": 50, "changes": {"hook_type": "result"}},
                    {"name": "treatment", "weight": 50, "changes": {"hook_type": "conflict"}},
                ],
            })

        # 2) Missing metrics stay None across normalize -> PerformanceStore -> aggregate -> evaluate_experiment
        sparse_raw = normalize_performance_record({
            "video_id": "sparse-1",
            "channel_id": "Adsupnews",
            "views": 2500,
            "duration": 20,
            "average_watch_time": 11,
            "published_at": "2026-09-01",
            "measured_at": "2026-09-02",
        })
        self.assertIsNone(sparse_raw["shares"])
        self.assertIsNone(sparse_raw["saves"])
        self.assertIsNone(sparse_raw["follows"])
        self.assertIsNone(sparse_raw["retention_2s"])
        self.assertIsNone(sparse_raw["retention_6s"])
        self.assertIsNone(sparse_raw["watched_full_rate"])

        with PerformanceStore(str(self.perf_path)) as store:
            store.upsert(sparse_raw)
            loaded = store.list_measurements(channel_id="Adsupnews")
        self.assertIsNone(loaded[0]["shares"])
        self.assertIsNone(loaded[0]["saves"])
        self.assertIsNone(loaded[0]["follows"])
        self.assertIsNone(loaded[0]["retention_6s"])

        agg = aggregate_performance(loaded)
        self.assertIsNone(agg["shares_per_1000"])
        self.assertIsNone(agg["saves_per_1000"])
        self.assertIsNone(agg["follows_per_1000"])
        self.assertIsNone(agg["median_retention_2s"])
        self.assertIsNone(agg["median_retention_6s"])
        self.assertIsNone(agg["median_retention_drop_2s_to_6s"])
        self.assertIsNone(agg["median_watched_full_rate"])
        self.assertEqual(agg["median_watch_percentage"], 55.0)
        self.assertIn("saves_per_1000", agg["data_quality"]["missing_metrics"])

        # 3) Even with 30 control + 30 treatment, missing primary metric (saves=None) MUST NOT fill 0 or validate!
        exp_missing = normalize_experiment({
            "experiment_id": "exp-missing-saves",
            "channel_id": "Adsupnews",
            "tested_variable": "subtitle_style",
            "primary_metric": "saves_per_1000",
            "variants": [
                {"name": "control", "weight": 50, "changes": {"subtitle_style": "normal"}},
                {"name": "treatment", "weight": 50, "changes": {"subtitle_style": "keyword_highlight"}},
            ],
        })
        rows_no_saves = [
            *[_video_row(f"c-{i}", experiment_id="exp-missing-saves", variant="control", views=2000, saves=None) for i in range(30)],
            *[_video_row(f"t-{i}", experiment_id="exp-missing-saves", variant="treatment", views=3000, saves=None) for i in range(30)],
        ]
        rep_missing = evaluate_experiment(
            exp_missing,
            rows_no_saves,
            channel_baseline_views=4000.0,
        )
        self.assertTrue(rep_missing["sample_sufficient"])
        self.assertFalse(rep_missing["metric_available"])
        self.assertFalse(rep_missing["eligible"])
        self.assertEqual(rep_missing["status"], "collecting_data")
        self.assertIsNone(rep_missing["balanced_primary_metric"]["control"])
        self.assertIsNone(rep_missing["balanced_primary_metric"]["treatment"])

        # 4) Views appear strictly as normalized secondary metrics against channel scale (2000/4000=0.5, 3000/4000=0.75)
        self.assertEqual(rep_missing["secondary_metrics"]["control"]["median_views"], 2000.0)
        self.assertEqual(rep_missing["secondary_metrics"]["control"]["normalized_views_ratio"], 0.5)
        self.assertEqual(rep_missing["secondary_metrics"]["treatment"]["median_views"], 3000.0)
        self.assertEqual(rep_missing["secondary_metrics"]["treatment"]["normalized_views_ratio"], 0.75)

    def test_p2_api_experiment_validation_and_list_endpoints(self) -> None:
        from adsup_central_hub.backend.routers.learning import router as learning_router

        app = FastAPI()
        app.include_router(learning_router)
        client = TestClient(app)

        with mock.patch(
            "shared.core.experiment_manager.DEFAULT_EXPERIMENTS_PATH",
            str(self.exp_path),
        ), mock.patch(
            "shared.services.performance_store.DEFAULT_PERFORMANCE_DB",
            str(self.perf_path),
        ), mock.patch(
            "shared.core.knowledge_vault.KnowledgeVault",
            side_effect=lambda *a, **kw: KnowledgeVault(db_path=self.db_path),
        ):
            r_val = client.post(
                "/api/learning/experiments/validate",
                json={
                    "tested_variable": "hook_type",
                    "changed_variables": ["hook_type", "music_energy"],
                    "primary_metric": "median_watch_percentage",
                },
            )
            self.assertEqual(r_val.status_code, 200)
            self.assertFalse(r_val.json()["valid"])
            self.assertTrue(r_val.json()["warnings"])

            r_create = client.post(
                "/api/learning/experiments",
                json={
                    "experiment_id": "exp-api-single",
                    "channel_id": "Adsupnews",
                    "tested_variable": "subtitle_style",
                    "primary_metric": "follows_per_1000",
                    "variants": [
                        {"name": "control", "weight": 50, "changes": {"subtitle_style": "normal"}},
                        {"name": "treatment", "weight": 50, "changes": {"subtitle_style": "keyword_highlight"}},
                    ],
                },
            )
            self.assertEqual(r_create.status_code, 200)
            self.assertEqual(r_create.json()["experiment"]["minimum_sample_size"], 30)

            r_list = client.get("/api/learning/experiments?channel_id=Adsupnews")
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(len(r_list.json()["items"]), 1)
            self.assertEqual(r_list.json()["min_sample_per_arm"], 30)


if __name__ == "__main__":
    unittest.main()
