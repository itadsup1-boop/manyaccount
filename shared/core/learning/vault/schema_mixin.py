"""SQLite connection, schema migration, and row hydration mixin for KnowledgeVault."""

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

class KnowledgeVaultSchemaMixin:
    def __init__(self, db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with _DB_LOCK, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT UNIQUE NOT NULL,
                    channel_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    example_text TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT 'operator_note',
                    confidence REAL NOT NULL DEFAULT 0.70,
                    wins_count INTEGER NOT NULL DEFAULT 0,
                    losses_count INTEGER NOT NULL DEFAULT 0,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'proposed',
                    embedding_json TEXT NOT NULL DEFAULT '',
                    embedding_model TEXT NOT NULL DEFAULT '',
                    embedding_dim INTEGER NOT NULL DEFAULT 0,
                    embedding_status TEXT NOT NULL DEFAULT 'pending',
                    embedding_error TEXT NOT NULL DEFAULT '',
                    embedding_retries INTEGER NOT NULL DEFAULT 0,
                    embedding_updated_at TEXT NOT NULL DEFAULT '',
                    evidence_keys_json TEXT NOT NULL DEFAULT '[]',
                    evidence_channels_json TEXT NOT NULL DEFAULT '[]',
                    observation_count INTEGER NOT NULL DEFAULT 1,
                    source_quality REAL NOT NULL DEFAULT 0.65,
                    empirical_support REAL NOT NULL DEFAULT 0.0,
                    empirical_support_count INTEGER NOT NULL DEFAULT 0,
                    duplicate_count INTEGER NOT NULL DEFAULT 0,
                    source_url TEXT NOT NULL DEFAULT '',
                    publisher_name TEXT NOT NULL DEFAULT '',
                    published_at TEXT NOT NULL DEFAULT '',
                    evidence_excerpt TEXT NOT NULL DEFAULT '',
                    related_videos_json TEXT NOT NULL DEFAULT '[]',
                    related_experiments_json TEXT NOT NULL DEFAULT '[]',
                    verification_method TEXT NOT NULL DEFAULT 'unverified_observation',
                    last_seen_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_verified_at TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_ke_channel_status
                    ON knowledge_entries(channel_id, status);
                CREATE INDEX IF NOT EXISTS idx_ke_kind
                    ON knowledge_entries(kind);

                CREATE TABLE IF NOT EXISTS learning_hypotheses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT NOT NULL,
                    hypothesis TEXT NOT NULL,
                    target_metric TEXT NOT NULL DEFAULT 'median_watch_percentage',
                    baseline_value REAL,
                    observed_value REAL,
                    delta_pct REAL,
                    status TEXT NOT NULL DEFAULT 'collecting_data',
                    linked_entry_id INTEGER,
                    experiment_id TEXT NOT NULL DEFAULT '',
                    tested_variable TEXT NOT NULL DEFAULT '',
                    story_type TEXT NOT NULL DEFAULT '',
                    control_count INTEGER NOT NULL DEFAULT 0,
                    treatment_count INTEGER NOT NULL DEFAULT 0,
                    min_sample_per_arm INTEGER NOT NULL DEFAULT 30,
                    control_video_ids_json TEXT NOT NULL DEFAULT '[]',
                    treatment_video_ids_json TEXT NOT NULL DEFAULT '[]',
                    secondary_metrics_json TEXT NOT NULL DEFAULT '{}',
                    provisional_report_json TEXT NOT NULL DEFAULT '{}',
                    min_wait_hours INTEGER NOT NULL DEFAULT 48,
                    evidence_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    evaluated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_lh_channel_status
                    ON learning_hypotheses(channel_id, status);

                CREATE TABLE IF NOT EXISTS knowledge_ingest_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_label TEXT NOT NULL DEFAULT '',
                    entries_created INTEGER NOT NULL DEFAULT 0,
                    entries_reinforced INTEGER NOT NULL DEFAULT 0,
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for existing DBs (P0 & P1 columns)
            cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(knowledge_entries)").fetchall()
            }
            migrations: list[tuple[str, str]] = [
                ("evidence_keys_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("evidence_channels_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("observation_count", "INTEGER NOT NULL DEFAULT 1"),
                ("source_quality", "REAL NOT NULL DEFAULT 0.65"),
                ("empirical_support", "REAL NOT NULL DEFAULT 0.0"),
                ("empirical_support_count", "INTEGER NOT NULL DEFAULT 0"),
                ("duplicate_count", "INTEGER NOT NULL DEFAULT 0"),
                ("last_seen_at", "TEXT NOT NULL DEFAULT ''"),
                ("embedding_model", "TEXT NOT NULL DEFAULT ''"),
                ("embedding_dim", "INTEGER NOT NULL DEFAULT 0"),
                ("embedding_status", "TEXT NOT NULL DEFAULT 'pending'"),
                ("embedding_error", "TEXT NOT NULL DEFAULT ''"),
                ("embedding_retries", "INTEGER NOT NULL DEFAULT 0"),
                ("embedding_updated_at", "TEXT NOT NULL DEFAULT ''"),
                ("source_url", "TEXT NOT NULL DEFAULT ''"),
                ("publisher_name", "TEXT NOT NULL DEFAULT ''"),
                ("published_at", "TEXT NOT NULL DEFAULT ''"),
                ("evidence_excerpt", "TEXT NOT NULL DEFAULT ''"),
                ("related_videos_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("related_experiments_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("verification_method", "TEXT NOT NULL DEFAULT 'unverified_observation'"),
            ]
            for col_name, col_def in migrations:
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE knowledge_entries ADD COLUMN {col_name} {col_def}")
            conn.execute(
                "UPDATE knowledge_entries SET last_seen_at = updated_at WHERE last_seen_at = ''"
            )

            # Safe schema migration for learning_hypotheses (P2 #10-#14 columns)
            lh_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(learning_hypotheses)").fetchall()
            }
            lh_migrations: list[tuple[str, str]] = [
                ("experiment_id", "TEXT NOT NULL DEFAULT ''"),
                ("tested_variable", "TEXT NOT NULL DEFAULT ''"),
                ("story_type", "TEXT NOT NULL DEFAULT ''"),
                ("control_count", "INTEGER NOT NULL DEFAULT 0"),
                ("treatment_count", "INTEGER NOT NULL DEFAULT 0"),
                ("min_sample_per_arm", "INTEGER NOT NULL DEFAULT 30"),
                ("control_video_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("treatment_video_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("secondary_metrics_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("provisional_report_json", "TEXT NOT NULL DEFAULT '{}'"),
            ]
            for col_name, col_def in lh_migrations:
                if col_name not in lh_cols:
                    conn.execute(f"ALTER TABLE learning_hypotheses ADD COLUMN {col_name} {col_def}")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_lh_experiment ON learning_hypotheses(experiment_id)"
            )

    @staticmethod
    def _parse_json_str_list(raw: Any) -> list[str]:
        try:
            parsed = json.loads(raw or "[]")
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
        return []

    @classmethod
    def _row_to_entry(cls, row: sqlite3.Row) -> dict[str, Any]:
        row_keys = set(row.keys())
        tags = cls._parse_json_str_list(row["tags_json"])
        ev_keys = cls._parse_json_str_list(row["evidence_keys_json"]) if "evidence_keys_json" in row_keys else []
        ev_channels = cls._parse_json_str_list(row["evidence_channels_json"]) if "evidence_channels_json" in row_keys else []
        related_videos = cls._parse_json_str_list(row["related_videos_json"]) if "related_videos_json" in row_keys else []
        related_experiments = cls._parse_json_str_list(row["related_experiments_json"]) if "related_experiments_json" in row_keys else []

        cid = str(row["channel_id"])
        source = str(row["source"] or "operator_note")
        status = str(row["status"] or "proposed")
        wins = int(row["wins_count"] or 0)
        losses = int(row["losses_count"] or 0)
        obs_count = int(row["observation_count"] or 1) if "observation_count" in row_keys else 1
        emp_count = int(row["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0
        raw_emp = float(row["empirical_support"] or 0.0) if "empirical_support" in row_keys else 0.0
        # Backward compat if an old row stored integer count > 1 in empirical_support
        if raw_emp > 1.0:
            emp_count = max(emp_count, int(round(raw_emp)))
            emp_score = compute_empirical_support(
                wins_count=wins,
                losses_count=losses,
                empirical_count=emp_count,
                status=status,
                source=source,
            )
        else:
            emp_score = round(max(0.0, min(1.0, raw_emp)), 3)

        source_url = str(row["source_url"] or "") if "source_url" in row_keys else ""
        publisher_name = (
            str(row["publisher_name"] or "")
            if "publisher_name" in row_keys and str(row["publisher_name"] or "").strip()
            else _infer_publisher_name(source_url=source_url, source=source, channel_id=cid)
        )
        published_at = (
            str(row["published_at"] or "")
            if "published_at" in row_keys and str(row["published_at"] or "").strip()
            else str(row["created_at"] or "")
        )
        evidence_excerpt = (
            str(row["evidence_excerpt"] or "")
            if "evidence_excerpt" in row_keys and str(row["evidence_excerpt"] or "").strip()
            else str(row["example_text"] or row["content"] or "")[:240]
        )
        verification_method = (
            str(row["verification_method"] or "")
            if "verification_method" in row_keys and str(row["verification_method"] or "").strip()
            else _default_verification_method(status=status, source=source)
        )

        raw_sq = float(row["source_quality"] or 0.0) if "source_quality" in row_keys else 0.0
        source_quality = (
            round(raw_sq, 3)
            if raw_sq > 0.0
            else compute_source_quality(source, publisher_name=publisher_name, source_url=source_url)
        )
        freshness_ref = str(row["last_verified_at"] or published_at or row["updated_at"] or "")
        freshness = compute_freshness(freshness_ref, source=source, tags=tags)
        final_priority = compute_final_priority(
            source_quality=source_quality,
            empirical_support=emp_score,
            context_relevance=0.0,
            freshness=freshness,
            has_query=False,
        )

        dup_count = int(row["duplicate_count"] or 0) if "duplicate_count" in row_keys else 0
        last_seen = str(row["last_seen_at"] or row["updated_at"] or "") if "last_seen_at" in row_keys else str(row["updated_at"] or "")
        emb_raw = str(row["embedding_json"] or "")
        emb_model = str(row["embedding_model"] or "") if "embedding_model" in row_keys else ""
        emb_dim = int(row["embedding_dim"] or 0) if "embedding_dim" in row_keys else 0
        emb_status = str(row["embedding_status"] or ("ready" if emb_raw else "pending")) if "embedding_status" in row_keys else ("ready" if emb_raw else "pending")
        emb_error = str(row["embedding_error"] or "") if "embedding_error" in row_keys else ""
        emb_retries = int(row["embedding_retries"] or 0) if "embedding_retries" in row_keys else 0
        emb_updated = str(row["embedding_updated_at"] or "") if "embedding_updated_at" in row_keys else ""

        verif_info = compute_verification_stage(
            status=status,
            source=source,
            verification_method=verification_method,
            related_experiments=related_experiments,
            related_videos=related_videos,
            empirical_support=emp_score,
            channel_id=cid,
            wins_count=wins,
            losses_count=losses,
            confidence=round(float(row["confidence"] or 0.0), 3),
        )
        entry_dict: dict[str, Any] = {
            "id": int(row["id"]),
            "channel_id": cid,
            "kind": str(row["kind"]),
            "title": str(row["title"]),
            "content": str(row["content"]),
            "example_text": str(row["example_text"] or ""),
            "tags": tags,
            "source": source,
            "confidence": round(float(row["confidence"] or 0.0), 3),
            # P1 #9: Decomposed trust & priority scores
            "source_quality": source_quality,
            "empirical_support": emp_score,
            "empirical_support_count": emp_count,
            "context_relevance": 0.0,
            "freshness": freshness,
            "final_priority": final_priority,
            # P5 #23: Explicit 5-state verification classification (never conflate signals with proven results)
            "verification_stage": verif_info["verification_stage"],
            "verification_label": verif_info["verification_label"],
            "is_experiment_verified": verif_info["is_experiment_verified"],
            "operator_approved": verif_info["operator_approved"],
            "has_ab_evidence": verif_info["has_ab_evidence"],
            # P0 #2 metrics
            "wins_count": wins,
            "losses_count": losses,
            "usage_count": int(row["usage_count"] or 0),
            "observation_count": obs_count,
            "duplicate_count": dup_count,
            "evidence_count": len(ev_keys),
            "evidence_channels": ev_channels,
            # P1 #8: Full provenance & evidence
            "source_url": source_url,
            "publisher_name": publisher_name,
            "published_at": published_at,
            "evidence_excerpt": evidence_excerpt,
            "related_videos": related_videos,
            "related_experiments": related_experiments,
            "verification_method": verification_method,
            # P1 #7: Embedding metadata
            "has_embedding": bool(emb_raw and emb_status == "ready"),
            "embedding_model": emb_model,
            "embedding_dim": emb_dim,
            "embedding_status": emb_status,
            "embedding_error": emb_error,
            "embedding_retries": emb_retries,
            "embedding_updated_at": emb_updated,
            "status": status,
            "created_at": str(row["created_at"] or ""),
            "updated_at": str(row["updated_at"] or ""),
            "last_seen_at": last_seen,
            "last_verified_at": str(row["last_verified_at"] or ""),
        }
        entry_domains = (
            set()
            if "craft_curriculum" in tags
            else detect_topic_domains(f"{entry_dict['title']} {entry_dict['content']} {' '.join(tags)}")
        )
        entry_dict["topic_domains"] = sorted(entry_domains)
        entry_dict["do_not_apply_when"] = build_do_not_apply_when(
            entry_dict,
            domains=entry_domains,
            verification_info=verif_info,
            scope="global" if cid == GLOBAL_CHANNEL_ID else "channel",
        )
        return entry_dict

    @classmethod
    def _parse_json_dict(cls, raw: Any) -> dict[str, Any]:
        try:
            parsed = json.loads(raw or "{}")
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
        return {}

    @classmethod
    def _row_to_hypothesis(cls, row: sqlite3.Row) -> dict[str, Any]:
        row_keys = set(row.keys())
        hyp_id = int(row["id"])
        linked_entry_id = int(row["linked_entry_id"]) if row["linked_entry_id"] is not None else None
        exp_id = str(row["experiment_id"] or "").strip() if "experiment_id" in row_keys else ""
        tested_var = str(row["tested_variable"] or "").strip() if "tested_variable" in row_keys else ""
        story_type = str(row["story_type"] or "").strip() if "story_type" in row_keys else ""
        min_sample = max(
            MIN_HYPOTHESIS_SAMPLE_PER_ARM,
            int(row["min_sample_per_arm"] or MIN_HYPOTHESIS_SAMPLE_PER_ARM)
            if "min_sample_per_arm" in row_keys
            else MIN_HYPOTHESIS_SAMPLE_PER_ARM,
        )
        ctrl_cnt = int(row["control_count"] or 0) if "control_count" in row_keys else 0
        trt_cnt = int(row["treatment_count"] or 0) if "treatment_count" in row_keys else 0
        ctrl_vids = (
            cls._parse_json_str_list(row["control_video_ids_json"])
            if "control_video_ids_json" in row_keys
            else []
        )
        trt_vids = (
            cls._parse_json_str_list(row["treatment_video_ids_json"])
            if "treatment_video_ids_json" in row_keys
            else []
        )
        secondary_metrics = (
            cls._parse_json_dict(row["secondary_metrics_json"])
            if "secondary_metrics_json" in row_keys
            else {}
        )
        provisional_report = (
            cls._parse_json_dict(row["provisional_report_json"])
            if "provisional_report_json" in row_keys
            else {}
        )
        raw_status = str(row["status"] or "collecting_data").strip().lower()
        status = "collecting_data" if raw_status == "active" else raw_status
        primary_metric = str(row["target_metric"] or "median_watch_percentage")
        baseline_val = (
            round(float(row["baseline_value"]), 3)
            if row["baseline_value"] is not None
            else None
        )
        observed_val = (
            round(float(row["observed_value"]), 3)
            if row["observed_value"] is not None
            else None
        )
        delta_val = (
            round(float(row["delta_pct"]), 3)
            if row["delta_pct"] is not None
            else None
        )
        return {
            "id": hyp_id,
            "hypothesis_id": hyp_id,
            "knowledge_id": linked_entry_id,
            "channel_id": str(row["channel_id"]),
            "hypothesis": str(row["hypothesis"]),
            "target_metric": primary_metric,
            "primary_metric": primary_metric,
            "baseline_value": baseline_val,
            "observed_value": observed_val,
            "delta_pct": delta_val,
            "status": status,
            "linked_entry_id": linked_entry_id,
            "experiment_id": exp_id,
            "tested_variable": tested_var,
            "story_type": story_type,
            "control_count": ctrl_cnt,
            "treatment_count": trt_cnt,
            "min_sample_per_arm": min_sample,
            "missing_control": max(0, min_sample - ctrl_cnt),
            "missing_treatment": max(0, min_sample - trt_cnt),
            "control_video_ids": ctrl_vids,
            "treatment_video_ids": trt_vids,
            "secondary_metrics": secondary_metrics,
            "provisional_report": provisional_report,
            "linkage_chain": {
                "knowledge_id": linked_entry_id,
                "hypothesis_id": hyp_id,
                "experiment_id": exp_id or None,
                "control_videos": ctrl_vids,
                "treatment_videos": trt_vids,
                "result": status,
            },
            "min_wait_hours": int(row["min_wait_hours"] or 48),
            "evidence_note": str(row["evidence_note"] or ""),
            "created_at": str(row["created_at"] or ""),
            "evaluated_at": str(row["evaluated_at"] or ""),
        }
