"""Empirical hypothesis evaluation & statistical promotion/demotion mixin (P2 #12-#14)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import unicodedata
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from shared.core.learning.vault.constants import *  # noqa: F401, F403
from shared.core.learning.vault.embeddings import *  # noqa: F401, F403

class KnowledgeVaultEvaluationMixin:
    def evaluate_hypotheses(
        self,
        channel_metrics_map: Mapping[str, Mapping[str, Any]] | None = None,
        *,
        experiment_records: list[Mapping[str, Any]] | None = None,
        experiments_path: str | Path | None = None,
        performance_db_path: str | Path | None = None,
        force_evaluate: bool = False,
        minimum_group_size: int = 5,
    ) -> dict[str, Any]:
        """Evaluate hypotheses strictly via linked Experiment Manager video records (P2 #10-#14).

        Rules enforced:
        - #10: Traceability chain `knowledge_id -> hypothesis_id -> experiment_id -> control/treatment videos -> result`.
               NEVER validates or rejects a hypothesis from channel-wide aggregate metrics!
        - #12: Requires Control >= 30 AND Treatment >= 30 videos inside the same channel & story_type;
               otherwise status stays `collecting_data`.
        - #13: `force_evaluate=True` ONLY refreshes `provisional_report` (with exact missing counts)
               and NEVER transitions to `validated` or `rejected` when sample is insufficient.
        - #14: Evaluates the hypothesis's single `primary_metric` (retention/completion/share/save/follow),
               NEVER fills missing metrics with 0, and records views strictly as normalized secondary metrics.
        """
        from shared.core.experiment_manager import (
            DEFAULT_EXPERIMENTS_PATH,
            ExperimentManager,
            evaluate_experiment,
        )

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.replace(microsecond=0).isoformat()
        validated: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        provisional: list[dict[str, Any]] = []
        validated_entry_ids: list[int] = []

        exp_path_str = str(experiments_path or DEFAULT_EXPERIMENTS_PATH)
        exp_by_id: dict[str, dict[str, Any]] = {}
        exp_by_hyp_id: dict[int, dict[str, Any]] = {}
        if os.path.exists(exp_path_str):
            try:
                for exp_item in ExperimentManager(exp_path_str).list():
                    exp_by_id[exp_item["experiment_id"]] = exp_item
                    if exp_item.get("hypothesis_id") is not None:
                        exp_by_hyp_id[int(exp_item["hypothesis_id"])] = exp_item
            except Exception:
                pass

        all_records: list[dict[str, Any]] = []
        if experiment_records is not None:
            all_records = [dict(r) for r in experiment_records]
        else:
            try:
                from shared.services.performance_store import DEFAULT_PERFORMANCE_DB, PerformanceStore

                perf_path_str = str(performance_db_path or DEFAULT_PERFORMANCE_DB)
                if os.path.exists(perf_path_str):
                    with PerformanceStore(perf_path_str) as store:
                        all_records = store.list_measurements(limit=100_000)
            except Exception:
                all_records = []

        with _DB_LOCK, self._connect() as conn:
            active_rows = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE status IN ('collecting_data', 'active') ORDER BY created_at ASC"
            ).fetchall()

            for row in active_rows:
                hyp_id = int(row["id"])
                cid = str(row["channel_id"])
                row_keys = set(row.keys())
                exp_id = str(row["experiment_id"] or "").strip() if "experiment_id" in row_keys else ""
                min_sample = max(
                    MIN_HYPOTHESIS_SAMPLE_PER_ARM,
                    int(row["min_sample_per_arm"] or MIN_HYPOTHESIS_SAMPLE_PER_ARM)
                    if "min_sample_per_arm" in row_keys
                    else MIN_HYPOTHESIS_SAMPLE_PER_ARM,
                )
                raw_metric = str(row["target_metric"] or "median_watch_percentage")
                try:
                    metric_key = normalize_hypothesis_primary_metric(raw_metric)
                except ValueError:
                    # Legacy row created before P2 #14 with raw views -> keep collecting_data, never validate
                    prov_legacy = {
                        "provisional_only": True,
                        "reason": "legacy_view_metric_disallowed",
                        "primary_metric": raw_metric,
                        "control_count": 0,
                        "treatment_count": 0,
                        "min_sample_per_arm": min_sample,
                        "missing_control": min_sample,
                        "missing_treatment": min_sample,
                        "control_value": None,
                        "treatment_value": None,
                        "provisional_delta_pct": None,
                        "checked_at": now_iso,
                        "force_requested": bool(force_evaluate),
                    }
                    note_legacy = (
                        f"Chỉ số '{raw_metric}' là lượt xem thô (chỉ dùng làm chỉ số phụ). "
                        "Hãy tạo giả thuyết gắn Experiment với chỉ số chính retention/completion/share/save/follow."
                    )
                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data', provisional_report_json = ?, evidence_note = ?
                        WHERE id = ?
                        """,
                        (json.dumps(prov_legacy, ensure_ascii=False), note_legacy, hyp_id),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                exp = exp_by_id.get(exp_id) if exp_id else exp_by_hyp_id.get(hyp_id)
                if exp is None:
                    # P2 #10 & #13: NEVER fall back to channel-wide metrics — keep collecting_data!
                    prov_missing = {
                        "provisional_only": True,
                        "reason": "missing_experiment_link",
                        "experiment_id": exp_id or None,
                        "primary_metric": metric_key,
                        "control_count": 0,
                        "treatment_count": 0,
                        "min_sample_per_arm": min_sample,
                        "missing_control": min_sample,
                        "missing_treatment": min_sample,
                        "control_value": None,
                        "treatment_value": None,
                        "provisional_delta_pct": None,
                        "checked_at": now_iso,
                        "force_requested": bool(force_evaluate),
                    }
                    note_missing = (
                        f"Chưa liên kết Experiment Manager ({exp_id or 'chưa gán experiment_id'}). "
                        f"Cần Control 0/{min_sample} (thiếu {min_sample}) & Treatment 0/{min_sample} (thiếu {min_sample}) "
                        "video cùng kênh/story_type — không đánh giá bằng số liệu chung toàn kênh."
                    )
                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data', control_count = 0, treatment_count = 0,
                            provisional_report_json = ?, evidence_note = ?
                        WHERE id = ?
                        """,
                        (json.dumps(prov_missing, ensure_ascii=False), note_missing, hyp_id),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                exp_for_eval = dict(exp)
                exp_for_eval["primary_metric"] = metric_key
                exp_for_eval["minimum_sample_size"] = max(
                    min_sample,
                    int(exp.get("minimum_sample_size") or MIN_HYPOTHESIS_SAMPLE_PER_ARM),
                )
                row_story_type = str(row["story_type"] or "").strip().lower() if "story_type" in row_keys else ""
                if row_story_type and not exp_for_eval.get("story_type"):
                    exp_for_eval["story_type"] = row_story_type

                ch_views_baseline: float | None = None
                if isinstance(channel_metrics_map, Mapping):
                    ch_m = channel_metrics_map.get(cid)
                    if isinstance(ch_m, Mapping) and ch_m.get("median_views") is not None:
                        try:
                            v = float(ch_m["median_views"])
                            if v > 0:
                                ch_views_baseline = v
                        except (TypeError, ValueError):
                            pass

                eval_report = evaluate_experiment(
                    exp_for_eval,
                    all_records,
                    minimum_group_size=minimum_group_size,
                    channel_baseline_views=ch_views_baseline,
                )

                ctrl_name = eval_report["control_variant"]
                trt_name = eval_report["treatment_variant"]
                ctrl_cnt = int(eval_report["control_count"])
                trt_cnt = int(eval_report["treatment_count"])
                miss_ctrl = int(eval_report["missing_control"])
                miss_trt = int(eval_report["missing_treatment"])
                ctrl_vids = list(eval_report["control_video_ids"])
                trt_vids = list(eval_report["treatment_video_ids"])
                sec_metrics = eval_report["secondary_metrics"]
                tested_var = str(eval_report["tested_variable"])
                resolved_story_type = (
                    row_story_type
                    or str(eval_report.get("story_type_filter") or "")
                    or (eval_report["comparable_story_types"][0] if eval_report["comparable_story_types"] else "")
                )

                prov_ctrl = eval_report["provisional_primary_metric"].get(ctrl_name)
                prov_trt = eval_report["provisional_primary_metric"].get(trt_name)
                prov_delta = eval_report["provisional_delta_pct"]

                provisional_payload = {
                    "provisional_only": not bool(eval_report["eligible"]),
                    "status": eval_report["status"],
                    "experiment_id": eval_report["experiment_id"],
                    "tested_variable": tested_var,
                    "held_constant": eval_report["held_constant"],
                    "primary_metric": metric_key,
                    "lower_is_better": bool(eval_report["lower_is_better"]),
                    "control_variant": ctrl_name,
                    "treatment_variant": trt_name,
                    "control_count": ctrl_cnt,
                    "treatment_count": trt_cnt,
                    "raw_control_count": int(eval_report["raw_control_count"]),
                    "raw_treatment_count": int(eval_report["raw_treatment_count"]),
                    "min_sample_per_arm": int(eval_report["minimum_sample_size_per_variant"]),
                    "missing_control": miss_ctrl,
                    "missing_treatment": miss_trt,
                    "comparable_story_types": eval_report["comparable_story_types"],
                    "control_value": (
                        eval_report["balanced_primary_metric"].get(ctrl_name)
                        if eval_report["eligible"]
                        else prov_ctrl
                    ),
                    "treatment_value": (
                        eval_report["balanced_primary_metric"].get(trt_name)
                        if eval_report["eligible"]
                        else prov_trt
                    ),
                    "provisional_delta_pct": prov_delta,
                    "metric_available": bool(eval_report["metric_available"]),
                    "secondary_metrics": sec_metrics,
                    "views_baseline_scale": eval_report["views_baseline_scale"],
                    "checked_at": now_iso,
                    "force_requested": bool(force_evaluate),
                }

                # P2 #12, #13, #14: Insufficient sample, mismatched story_type, or missing metric ->
                # ALWAYS stay collecting_data (even when force_evaluate=True!), update provisional report only!
                if not eval_report["eligible"]:
                    if not eval_report["sample_sufficient"]:
                        mismatch_hint = ""
                        if (
                            (eval_report["raw_control_count"] > 0 or eval_report["raw_treatment_count"] > 0)
                            and ctrl_cnt == 0
                            and trt_cnt == 0
                        ):
                            mismatch_hint = " (các video hiện có khác story_type nên không thể ghép cặp so sánh)"
                        note_prov = (
                            f"Báo cáo tạm thời — chưa đủ mẫu{mismatch_hint}: "
                            f"Control {ctrl_cnt}/{min_sample} (còn thiếu {miss_ctrl} video), "
                            f"Treatment {trt_cnt}/{min_sample} (còn thiếu {miss_trt} video)."
                        )
                        if prov_ctrl is not None and prov_trt is not None and prov_delta is not None:
                            note_prov += (
                                f" Xu hướng tạm thời {metric_key}: {prov_ctrl:.2f} → {prov_trt:.2f} "
                                f"({prov_delta:+.1f}%) — giữ nguyên collecting_data."
                            )
                    else:
                        note_prov = (
                            f"Đủ mẫu ({ctrl_cnt}/{trt_cnt} video) nhưng thiếu dữ liệu chỉ số chính "
                            f"'{metric_key}' (None, không tự điền 0) — giữ nguyên collecting_data."
                        )

                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data',
                            experiment_id = ?, tested_variable = ?, story_type = ?,
                            control_count = ?, treatment_count = ?, min_sample_per_arm = ?,
                            control_video_ids_json = ?, treatment_video_ids_json = ?,
                            secondary_metrics_json = ?, provisional_report_json = ?,
                            evidence_note = ?
                        WHERE id = ?
                        """,
                        (
                            eval_report["experiment_id"],
                            tested_var,
                            resolved_story_type,
                            ctrl_cnt,
                            trt_cnt,
                            int(eval_report["minimum_sample_size_per_variant"]),
                            json.dumps(ctrl_vids, ensure_ascii=False),
                            json.dumps(trt_vids, ensure_ascii=False),
                            json.dumps(sec_metrics, ensure_ascii=False),
                            json.dumps(provisional_payload, ensure_ascii=False),
                            note_prov,
                            hyp_id,
                        ),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                # Eligible: Control >= 30 & Treatment >= 30 in same channel & story_type + primary metric present!
                ctrl_val = float(eval_report["balanced_primary_metric"][ctrl_name])
                trt_val = float(eval_report["balanced_primary_metric"][trt_name])
                delta_pct = eval_report["treatment_vs_control_delta_pct"]

                new_status = "collecting_data"
                note = ""
                if delta_pct is not None and delta_pct >= 5.0:
                    new_status = "validated"
                    note = (
                        f"[{eval_report['experiment_id']}] {metric_key} cải thiện +{delta_pct:.1f}% "
                        f"(Control {ctrl_val:.2f} [n={ctrl_cnt}] → Treatment {trt_val:.2f} [n={trt_cnt}], "
                        f"story_type={','.join(eval_report['comparable_story_types'])}) — xác nhận hiệu quả."
                    )
                elif delta_pct is not None and delta_pct <= -5.0:
                    new_status = "rejected"
                    note = (
                        f"[{eval_report['experiment_id']}] {metric_key} suy giảm {delta_pct:.1f}% "
                        f"(Control {ctrl_val:.2f} [n={ctrl_cnt}] → Treatment {trt_val:.2f} [n={trt_cnt}], "
                        f"story_type={','.join(eval_report['comparable_story_types'])}) — bác bỏ giả thuyết."
                    )
                else:
                    delta_str = f"{delta_pct:+.1f}%" if delta_pct is not None else "0.0%"
                    note = (
                        f"[{eval_report['experiment_id']}] Đủ mẫu (Control n={ctrl_cnt}, Treatment n={trt_cnt}) "
                        f"nhưng chênh lệch {metric_key} chỉ {delta_str} (Control {ctrl_val:.2f} → Treatment {trt_val:.2f}), "
                        "chưa vượt ngưỡng ±5%."
                    )
                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data',
                            experiment_id = ?, tested_variable = ?, story_type = ?,
                            baseline_value = ?, observed_value = ?, delta_pct = ?,
                            control_count = ?, treatment_count = ?, min_sample_per_arm = ?,
                            control_video_ids_json = ?, treatment_video_ids_json = ?,
                            secondary_metrics_json = ?, provisional_report_json = ?,
                            evidence_note = ?
                        WHERE id = ?
                        """,
                        (
                            eval_report["experiment_id"],
                            tested_var,
                            resolved_story_type,
                            ctrl_val,
                            trt_val,
                            delta_pct,
                            ctrl_cnt,
                            trt_cnt,
                            int(eval_report["minimum_sample_size_per_variant"]),
                            json.dumps(ctrl_vids, ensure_ascii=False),
                            json.dumps(trt_vids, ensure_ascii=False),
                            json.dumps(sec_metrics, ensure_ascii=False),
                            json.dumps(provisional_payload, ensure_ascii=False),
                            note,
                            hyp_id,
                        ),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                conn.execute(
                    """
                    UPDATE learning_hypotheses
                    SET experiment_id = ?, tested_variable = ?, story_type = ?,
                        baseline_value = ?, observed_value = ?, delta_pct = ?,
                        status = ?, control_count = ?, treatment_count = ?, min_sample_per_arm = ?,
                        control_video_ids_json = ?, treatment_video_ids_json = ?,
                        secondary_metrics_json = ?, provisional_report_json = ?,
                        evidence_note = ?, evaluated_at = ?
                    WHERE id = ?
                    """,
                    (
                        eval_report["experiment_id"],
                        tested_var,
                        resolved_story_type,
                        ctrl_val,
                        trt_val,
                        delta_pct,
                        new_status,
                        ctrl_cnt,
                        trt_cnt,
                        int(eval_report["minimum_sample_size_per_variant"]),
                        json.dumps(ctrl_vids, ensure_ascii=False),
                        json.dumps(trt_vids, ensure_ascii=False),
                        json.dumps(sec_metrics, ensure_ascii=False),
                        json.dumps(provisional_payload, ensure_ascii=False),
                        note,
                        now_iso,
                        hyp_id,
                    ),
                )
                linked_id = row["linked_entry_id"]
                if linked_id is not None:
                    linked_row = conn.execute(
                        "SELECT * FROM knowledge_entries WHERE id = ?", (int(linked_id),)
                    ).fetchone()
                    if linked_row is not None:
                        conf = float(linked_row["confidence"] or 0.65)
                        wins = int(linked_row["wins_count"] or 0)
                        losses = int(linked_row["losses_count"] or 0)
                        lkeys = set(linked_row.keys())
                        emp_cnt = int(linked_row["empirical_support_count"] or 0) if "empirical_support_count" in lkeys else 0
                        ent_status = str(linked_row["status"] or "proposed")
                        ent_source = str(linked_row["source"] or "critic_generated")
                        ent_verif = str(linked_row["verification_method"] or "") if "verification_method" in lkeys else ""
                        rel_exps = self._parse_json_str_list(linked_row["related_experiments_json"]) if "related_experiments_json" in lkeys else []
                        rel_vids = self._parse_json_str_list(linked_row["related_videos_json"]) if "related_videos_json" in lkeys else []
                        for tag in (
                            f"experiment:{eval_report['experiment_id']}",
                            f"hypothesis:#{hyp_id} ({new_status}: {note[:90]})",
                        ):
                            if tag not in rel_exps:
                                rel_exps.append(tag)
                        rel_exps = rel_exps[-12:]
                        for vid in trt_vids[:6]:
                            if vid not in rel_vids:
                                rel_vids.append(vid)
                        rel_vids = rel_vids[-12:]
                        if new_status == "validated":
                            conf = min(0.99, round(conf + 0.12, 3))
                            wins += 1
                            emp_cnt += 1
                            ent_status = "validated"
                            ent_source = "experiment_result"
                            ent_verif = "ab_hypothesis_test"
                        else:
                            conf = max(0.10, round(conf - 0.15, 3))
                            losses += 1
                            ent_status = "rejected"
                            ent_verif = "ab_hypothesis_rejected"
                        emp_score = compute_empirical_support(
                            wins_count=wins,
                            losses_count=losses,
                            empirical_count=emp_cnt,
                            status=ent_status,
                            source=ent_source,
                            ab_test_passed=(new_status == "validated"),
                        )
                        ent_sq = compute_source_quality(
                            ent_source,
                            publisher_name=str(linked_row["publisher_name"] or "") if "publisher_name" in lkeys else "",
                            source_url=str(linked_row["source_url"] or "") if "source_url" in lkeys else "",
                        )
                        conn.execute(
                            """
                            UPDATE knowledge_entries
                            SET confidence = ?, wins_count = ?, losses_count = ?,
                                source_quality = ?, empirical_support = ?, empirical_support_count = ?,
                                status = ?, source = ?, verification_method = ?,
                                related_videos_json = ?, related_experiments_json = ?,
                                last_seen_at = ?, updated_at = ?, last_verified_at = ?
                            WHERE id = ?
                            """,
                            (
                                conf,
                                wins,
                                losses,
                                ent_sq,
                                emp_score,
                                emp_cnt,
                                ent_status,
                                ent_source,
                                ent_verif,
                                json.dumps(rel_vids, ensure_ascii=False),
                                json.dumps(rel_exps, ensure_ascii=False),
                                now_iso,
                                now_iso,
                                now_iso,
                                int(linked_id),
                            ),
                        )
                        if new_status == "validated":
                            validated_entry_ids.append(int(linked_id))

                updated_row = conn.execute(
                    "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                ).fetchone()
                item = self._row_to_hypothesis(updated_row)
                if new_status == "validated":
                    validated.append(item)
                else:
                    rejected.append(item)

        promoted_global: list[dict[str, Any]] = []
        for eid in validated_entry_ids:
            promoted = self.maybe_promote_to_global(eid, ab_test_passed=True)
            if promoted is not None:
                promoted_global.append(promoted)

        return {
            "evaluated_at": now_iso,
            "validated": validated,
            "rejected": rejected,
            "pending": pending,
            "provisional": provisional,
            "promoted_global": promoted_global,
        }
