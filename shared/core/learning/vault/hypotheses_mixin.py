"""Hypothesis creation, experiment linking, and listing mixin (P2 #10-#11)."""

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

class KnowledgeVaultHypothesesMixin:
    def _append_related_experiment_to_entry(
        self,
        conn: sqlite3.Connection,
        entry_id: int | None,
        tags_to_add: list[str],
        videos_to_add: list[str] | None = None,
    ) -> None:
        if entry_id is None:
            return
        row = conn.execute(
            "SELECT related_experiments_json, related_videos_json FROM knowledge_entries WHERE id = ?",
            (int(entry_id),),
        ).fetchone()
        if row is None:
            return
        rel_exps = self._parse_json_str_list(row["related_experiments_json"])
        for tag in tags_to_add:
            clean_tag = str(tag or "").strip()[:200]
            if clean_tag and clean_tag not in rel_exps:
                rel_exps.append(clean_tag)
        rel_vids = self._parse_json_str_list(row["related_videos_json"])
        for vid in (videos_to_add or [])[:6]:
            clean_vid = str(vid or "").strip()[:300]
            if clean_vid and clean_vid not in rel_vids:
                rel_vids.append(clean_vid)
        conn.execute(
            "UPDATE knowledge_entries SET related_experiments_json = ?, related_videos_json = ? WHERE id = ?",
            (
                json.dumps(rel_exps[-12:], ensure_ascii=False),
                json.dumps(rel_vids[-12:], ensure_ascii=False),
                int(entry_id),
            ),
        )

    def create_hypothesis(
        self,
        *,
        channel_id: str,
        hypothesis: str,
        target_metric: str = "median_watch_percentage",
        primary_metric: str | None = None,
        baseline_value: float | None = None,
        linked_entry_id: int | None = None,
        knowledge_id: int | None = None,
        experiment_id: str = "",
        tested_variable: str = "",
        story_type: str = "",
        control_value: Any = None,
        treatment_value: Any = None,
        changed_variables: list[str] | None = None,
        extra_changes: Mapping[str, Any] | None = None,
        auto_create_experiment: bool = False,
        experiment_status: str = "draft",
        experiments_path: str | Path | None = None,
        min_sample_per_arm: int = MIN_HYPOTHESIS_SAMPLE_PER_ARM,
        min_wait_hours: int = 48,
    ) -> dict[str, Any]:
        """Create a hypothesis strictly tied to a primary quality metric & optional Experiment (P2 #10-#14)."""
        from shared.core.experiment_manager import (
            DEFAULT_EXPERIMENTS_PATH,
            EXPERIMENT_VARIABLES,
            ExperimentManager,
            validate_experiment_design,
        )

        cid = _clean_channel_id(channel_id)
        clean_hyp = re.sub(r"\s+", " ", str(hypothesis or "")).strip()
        if len(clean_hyp) < 8:
            raise ValueError("Giả thuyết quá ngắn (tối thiểu 8 ký tự).")

        resolved_metric = normalize_hypothesis_primary_metric(primary_metric or target_metric)
        resolved_entry_id = (
            int(linked_entry_id)
            if linked_entry_id is not None
            else (int(knowledge_id) if knowledge_id is not None else None)
        )
        clean_exp_id = str(experiment_id or "").strip()
        clean_var = str(tested_variable or "").strip()
        clean_story_type = str(story_type or "").strip().lower()
        min_sample = max(MIN_HYPOTHESIS_SAMPLE_PER_ARM, int(min_sample_per_arm or MIN_HYPOTHESIS_SAMPLE_PER_ARM))

        # P2 #11: Always enforce single-variable design whenever variables/changes are specified
        if clean_var or changed_variables or extra_changes or auto_create_experiment:
            design_payload: dict[str, Any] = {
                "tested_variable": clean_var,
                "primary_metric": resolved_metric,
                "minimum_sample_size": min_sample,
            }
            if changed_variables:
                design_payload["changed_variables"] = list(changed_variables)
            if extra_changes:
                design_payload["extra_changes"] = dict(extra_changes)
            design = validate_experiment_design(design_payload)
            if not design["valid"]:
                raise ValueError(design["errors"][0])
            if auto_create_experiment and not clean_var:
                raise ValueError("Cần chọn đúng 1 `tested_variable` khi tạo Experiment cho giả thuyết.")
            if clean_var and clean_var not in EXPERIMENT_VARIABLES:
                raise ValueError(f"UNSUPPORTED_EXPERIMENT_VARIABLE:{clean_var}")

        exp_mgr_path = str(experiments_path or DEFAULT_EXPERIMENTS_PATH)
        exp_manager = ExperimentManager(exp_mgr_path)

        # If linking an existing experiment, validate its channel & sync variable/story_type
        existing_exp: dict[str, Any] | None = None
        if clean_exp_id and not auto_create_experiment and os.path.exists(exp_mgr_path):
            existing_exp = exp_manager.get(clean_exp_id)
            if existing_exp is not None:
                if existing_exp["channel_id"].lower() != cid.lower():
                    raise ValueError(
                        f"Experiment '{clean_exp_id}' thuộc kênh '{existing_exp['channel_id']}', "
                        f"không khớp với kênh '{cid}'."
                    )
                if not clean_var:
                    clean_var = str(existing_exp.get("tested_variable") or existing_exp.get("variable") or "")
                if not clean_story_type:
                    clean_story_type = str(existing_exp.get("story_type") or "")

        clean_baseline = float(baseline_value) if baseline_value is not None else None
        now = _utc_now()
        with _DB_LOCK, self._connect() as conn:
            # Avoid duplicating an identical in-progress hypothesis for the same channel
            existing = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE channel_id = ? AND status IN ('collecting_data', 'active')",
                (cid,),
            ).fetchall()
            for row in existing:
                if _lexical_similarity(clean_hyp, str(row["hypothesis"])) >= 0.85:
                    return self._row_to_hypothesis(row)

            init_note = (
                f"Đang thu thập mẫu thực nghiệm: cần Control ≥ {min_sample} & Treatment ≥ {min_sample} "
                f"video cùng kênh ({cid})"
                + (f" & story_type='{clean_story_type}'" if clean_story_type else " & cùng story_type")
                + "."
            )
            cur = conn.execute(
                """
                INSERT INTO learning_hypotheses (
                    channel_id, hypothesis, target_metric, baseline_value,
                    status, linked_entry_id, experiment_id, tested_variable,
                    story_type, control_count, treatment_count, min_sample_per_arm,
                    min_wait_hours, evidence_note, created_at
                ) VALUES (?, ?, ?, ?, 'collecting_data', ?, ?, ?, ?, 0, 0, ?, ?, ?, ?)
                """,
                (
                    cid,
                    clean_hyp,
                    resolved_metric,
                    clean_baseline,
                    resolved_entry_id,
                    clean_exp_id,
                    clean_var,
                    clean_story_type,
                    min_sample,
                    max(1, int(min_wait_hours or 48)),
                    init_note,
                    now,
                ),
            )
            hyp_id = int(cur.lastrowid)

            if auto_create_experiment:
                if control_value is None or treatment_value is None:
                    raise ValueError(
                        "Cần truyền đầy đủ `control_value` và `treatment_value` khác nhau để tạo Experiment."
                    )
                safe_cid = re.sub(r"[^A-Za-z0-9_.-]+", "_", cid).strip("_")[:24] or "ch"
                clean_exp_id = clean_exp_id or f"exp_h{hyp_id}_{safe_cid}_{clean_var}"[:78]
                created_exp = exp_manager.upsert({
                    "experiment_id": clean_exp_id,
                    "name": clean_hyp[:120],
                    "channel_id": cid,
                    "status": experiment_status or "draft",
                    "tested_variable": clean_var,
                    "knowledge_id": resolved_entry_id,
                    "hypothesis_id": hyp_id,
                    "story_type": clean_story_type,
                    "primary_metric": resolved_metric,
                    "minimum_sample_size": min_sample,
                    "variants": [
                        {"name": "control", "weight": 50, "changes": {clean_var: control_value}},
                        {"name": "treatment", "weight": 50, "changes": {clean_var: treatment_value}},
                    ],
                })
                clean_exp_id = created_exp["experiment_id"]
                conn.execute(
                    "UPDATE learning_hypotheses SET experiment_id = ? WHERE id = ?",
                    (clean_exp_id, hyp_id),
                )
            elif existing_exp is not None:
                # Sync bidirectional link knowledge_id + hypothesis_id -> ExperimentManager
                updated_exp = dict(existing_exp)
                updated_exp["hypothesis_id"] = hyp_id
                if resolved_entry_id is not None:
                    updated_exp["knowledge_id"] = resolved_entry_id
                try:
                    exp_manager.upsert(updated_exp)
                except ValueError:
                    pass

            if resolved_entry_id is not None:
                exp_tags = [f"hypothesis:#{hyp_id}"]
                if clean_exp_id:
                    exp_tags.append(f"experiment:{clean_exp_id}")
                self._append_related_experiment_to_entry(conn, resolved_entry_id, exp_tags)

            created_row = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
            ).fetchone()
            return self._row_to_hypothesis(created_row)

    def link_hypothesis_experiment(
        self,
        hypothesis_id: int,
        experiment_id: str,
        *,
        experiments_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Bind an existing hypothesis to a validated single-variable Experiment (P2 #10)."""
        from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH, ExperimentManager

        clean_exp_id = str(experiment_id or "").strip()
        if not clean_exp_id:
            raise ValueError("Cần cung cấp `experiment_id` hợp lệ.")
        exp_manager = ExperimentManager(str(experiments_path or DEFAULT_EXPERIMENTS_PATH))
        exp = exp_manager.get(clean_exp_id)
        if exp is None:
            raise ValueError(f"Không tìm thấy Experiment '{clean_exp_id}' trong Experiment Manager.")

        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE id = ?", (int(hypothesis_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy giả thuyết #{hypothesis_id}.")
            if exp["channel_id"].lower() != str(row["channel_id"]).lower():
                raise ValueError(
                    f"Experiment '{clean_exp_id}' thuộc kênh '{exp['channel_id']}', "
                    f"không khớp với kênh '{row['channel_id']}'."
                )
            tested_var = str(exp.get("tested_variable") or exp.get("variable") or "")
            story_type = str(exp.get("story_type") or row["story_type"] or "")
            min_sample = max(
                MIN_HYPOTHESIS_SAMPLE_PER_ARM,
                int(exp.get("minimum_sample_size") or MIN_HYPOTHESIS_SAMPLE_PER_ARM),
            )
            conn.execute(
                """
                UPDATE learning_hypotheses
                SET experiment_id = ?, tested_variable = ?, story_type = ?, min_sample_per_arm = ?
                WHERE id = ?
                """,
                (clean_exp_id, tested_var, story_type, min_sample, int(hypothesis_id)),
            )
            linked_entry_id = int(row["linked_entry_id"]) if row["linked_entry_id"] is not None else None
            if linked_entry_id is not None:
                self._append_related_experiment_to_entry(
                    conn, linked_entry_id, [f"hypothesis:#{int(hypothesis_id)}", f"experiment:{clean_exp_id}"]
                )
            updated_exp = dict(exp)
            updated_exp["hypothesis_id"] = int(hypothesis_id)
            if linked_entry_id is not None:
                updated_exp["knowledge_id"] = linked_entry_id
            try:
                exp_manager.upsert(updated_exp)
            except ValueError:
                pass
            updated_row = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE id = ?", (int(hypothesis_id),)
            ).fetchone()
            return self._row_to_hypothesis(updated_row)

    def list_hypotheses(
        self,
        *,
        channel_id: str | None = None,
        status: str | None = None,
        limit: int = 60,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            clauses.append("channel_id = ?")
            params.append(_clean_channel_id(channel_id))
        if status:
            norm_st = str(status).strip().lower()
            if norm_st in {"collecting_data", "active"}:
                clauses.append("status IN ('collecting_data', 'active')")
            elif norm_st in VALID_HYPOTHESIS_STATUSES:
                clauses.append("status = ?")
                params.append(norm_st)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM learning_hypotheses {where} "
            "ORDER BY CASE status WHEN 'collecting_data' THEN 0 WHEN 'active' THEN 0 WHEN 'validated' THEN 1 ELSE 2 END, "
            "created_at DESC LIMIT ?"
        )
        params.append(max(1, min(int(limit), 200)))
        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_hypothesis(r) for r in rows]
