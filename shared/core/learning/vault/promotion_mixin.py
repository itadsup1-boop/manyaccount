"""Embedding backfill, global promotion, cleanup, listing, feedback, and stats mixin."""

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

class KnowledgeVaultPromotionMixin:
    def backfill_embeddings(
        self,
        *,
        only_active: bool = False,
        retry_failed: bool = True,
        force: bool = False,
        allow_network: bool = True,
        allow_local_fallback: bool = True,
        max_retries: int = 3,
        batch_size: int = 32,
        limit: int = 1000,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """P1 #7: Backfill missing/stale/failed embeddings with Gemini batching, retry & local fallback."""
        clauses: list[str] = []
        if only_active:
            clauses.append("status IN ('validated', 'approved')")
        else:
            clauses.append("status != 'archived'")
        if not force:
            if retry_failed:
                clauses.append("(embedding_json = '' OR embedding_status != 'ready' OR embedding_dim = 0)")
            else:
                clauses.append("(embedding_json = '' OR embedding_status = 'pending' OR embedding_dim = 0)")

        where = f"WHERE {' AND '.join(clauses)}"
        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM knowledge_entries {where} ORDER BY id ASC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()

        if not rows:
            return {
                "processed": 0,
                "succeeded": 0,
                "failed": 0,
                "models": {},
                "errors": [],
            }

        texts: list[str] = []
        for r in rows:
            tags = self._parse_json_str_list(r["tags_json"])
            texts.append(f"{r['title']}. {r['content']}. {r['example_text'] or ''}. {' '.join(tags)}")

        computed: list[tuple[list[float] | None, str, str]] = []
        use_gemini_batch = (
            embed_fn is None
            and allow_network
            and _embeddings_enabled_in_env()
            and bool(_get_gemini_api_key())
        )
        if use_gemini_batch:
            try:
                from shared.core.dedup.semantic_vector_db import (
                    DEFAULT_EMBEDDING_MODEL,
                    compute_gemini_embeddings_batch,
                )

                batch_out = compute_gemini_embeddings_batch(
                    texts, batch_size=batch_size, max_retries=max_retries
                )
                for txt, (vec_arr, err) in zip(texts, batch_out):
                    if vec_arr is not None:
                        computed.append(([round(float(x), 6) for x in vec_arr.tolist()], DEFAULT_EMBEDDING_MODEL, ""))
                    elif allow_local_fallback:
                        lvec = compute_local_semantic_embedding(txt)
                        if lvec:
                            computed.append((lvec, LOCAL_EMBEDDING_MODEL, ""))
                        else:
                            computed.append((None, "", err or "local_fallback_empty"))
                    else:
                        computed.append((None, "", err or "gemini_batch_failed"))
            except Exception as exc:
                for txt in texts:
                    if allow_local_fallback:
                        lvec = compute_local_semantic_embedding(txt)
                        computed.append((lvec, LOCAL_EMBEDDING_MODEL, "") if lvec else (None, "", str(exc)[:200]))
                    else:
                        computed.append((None, "", str(exc)[:200]))
        else:
            for txt in texts:
                computed.append(
                    compute_entry_embedding(
                        txt,
                        allow_network=allow_network,
                        allow_local_fallback=allow_local_fallback,
                        max_retries=max_retries,
                        embed_fn=embed_fn,
                    )
                )

        now = _utc_now()
        succeeded = 0
        failed = 0
        models: dict[str, int] = {}
        errors: list[str] = []
        with _DB_LOCK, self._connect() as conn:
            for r, (vec, model_name, err) in zip(rows, computed):
                eid = int(r["id"])
                if vec:
                    conn.execute(
                        """
                        UPDATE knowledge_entries
                        SET embedding_json = ?, embedding_model = ?, embedding_dim = ?,
                            embedding_status = 'ready', embedding_error = '',
                            embedding_updated_at = ?
                        WHERE id = ?
                        """,
                        (json.dumps(vec), model_name, len(vec), now, eid),
                    )
                    succeeded += 1
                    models[model_name] = models.get(model_name, 0) + 1
                else:
                    conn.execute(
                        """
                        UPDATE knowledge_entries
                        SET embedding_status = 'failed', embedding_error = ?,
                            embedding_retries = embedding_retries + 1
                        WHERE id = ?
                        """,
                        (str(err or "embedding_failed")[:220], eid),
                    )
                    failed += 1
                    if len(errors) < 10:
                        errors.append(f"#{eid}: {err}")

        return {
            "processed": len(rows),
            "succeeded": succeeded,
            "failed": failed,
            "models": models,
            "errors": errors,
        }

    def retry_failed_embeddings(
        self,
        *,
        allow_network: bool = True,
        allow_local_fallback: bool = True,
        max_retries: int = 3,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """Retry entries whose embedding generation previously failed."""
        return self.backfill_embeddings(
            only_active=False,
            retry_failed=True,
            force=False,
            allow_network=allow_network,
            allow_local_fallback=allow_local_fallback,
            max_retries=max_retries,
            embed_fn=embed_fn,
        )

    def maybe_promote_to_global(
        self,
        entry_id: int,
        *,
        ab_test_passed: bool = False,
    ) -> dict[str, Any] | None:
        """Promote a validated/repeated observation into `_global` ONLY if P0 #5 criteria are met:
        1. Observed across >= 2 distinct real channels, OR
        2. Repeated across >= 3 distinct videos/observations, OR
        3. Passed an A/B test / validated experiment (`ab_test_passed=True` or `source='experiment_result'`).
        """
        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            if row is None or str(row["status"]) == "archived":
                return None
            if str(row["channel_id"]) == GLOBAL_CHANNEL_ID:
                return self._row_to_entry(row)

            content = str(row["content"])
            kind = str(row["kind"])
            ev_keys = json.loads(row["evidence_keys_json"] or "[]")
            ev_channels = set(json.loads(row["evidence_channels_json"] or "[]"))
            if str(row["channel_id"]) not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID}:
                ev_channels.add(str(row["channel_id"]))

            # Also find matching observations across OTHER entries
            others_full = conn.execute(
                """
                SELECT channel_id, content, evidence_keys_json, observation_count
                FROM knowledge_entries
                WHERE id != ? AND kind = ? AND status != 'archived'
                """,
                (int(entry_id), kind),
            ).fetchall()
            all_video_keys = {k for k in ev_keys if isinstance(k, str) and not k.startswith("sync:")}
            total_obs = int(row["observation_count"] or 1)
            for o in others_full:
                if _lexical_similarity(content, str(o["content"])) >= 0.78:
                    och = str(o["channel_id"])
                    if och not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID}:
                        ev_channels.add(och)
                    for k in json.loads(o["evidence_keys_json"] or "[]"):
                        if isinstance(k, str) and not k.startswith("sync:"):
                            all_video_keys.add(k)
                    total_obs += int(o["observation_count"] or 1)

            passed_experiment = bool(
                ab_test_passed or str(row["source"]) == "experiment_result"
            )
            meets_channels = len(ev_channels) >= 2
            meets_videos = len(all_video_keys) >= 3 or (
                not all_video_keys and str(row["source"]) == "competitor_video" and total_obs >= 3
            )
            if not (meets_channels or meets_videos or passed_experiment):
                return None

            reason_tag = (
                "ab_tested"
                if passed_experiment
                else ("multi_channel" if meets_channels else "multi_video_3x")
            )
            tags = list(dict.fromkeys([*json.loads(row["tags_json"] or "[]"), "promoted_global", reason_tag]))[:12]
            promo_source = "experiment_result" if passed_experiment else str(row["source"])
            promo_conf = max(0.75, float(row["confidence"] or 0.72))

            # Upsert cleanly into _global:
            # ONLY entries that passed an A/B experiment get status='validated' ("Đã kiểm chứng").
            # Multi-channel / multi-video corroboration without A/B proof gets status='approved'
            # so Final Condition #5 (every validated lesson has A/B test + video evidence) holds strictly.
            promo_status = "validated" if passed_experiment else "approved"
            g_fp = _fingerprint(GLOBAL_CHANNEL_ID, kind, content)
            g_existing = conn.execute(
                "SELECT * FROM knowledge_entries WHERE fingerprint = ?", (g_fp,)
            ).fetchone()
            now = _utc_now()
            row_keys = set(row.keys())
            promo_verif = (
                "ab_hypothesis_test"
                if passed_experiment
                else ("multi_channel_corroboration" if meets_channels else "multi_video_3x_corroboration")
            )
            emp_cnt = max(
                int(row["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0,
                1 if passed_experiment else 0,
            )
            emp_score = compute_empirical_support(
                wins_count=1 if passed_experiment else int(row["wins_count"] or 0),
                losses_count=int(row["losses_count"] or 0),
                empirical_count=emp_cnt,
                status="validated" if passed_experiment else "",
                source=promo_source,
                ab_test_passed=passed_experiment,
            )
            promo_sq = compute_source_quality(
                promo_source,
                publisher_name=str(row["publisher_name"] or "") if "publisher_name" in row_keys else "",
                source_url=str(row["source_url"] or "") if "source_url" in row_keys else "",
            )
            row_rel_vids = (
                self._parse_json_str_list(row["related_videos_json"]) if "related_videos_json" in row_keys else []
            )[:50]
            row_rel_exps = (
                self._parse_json_str_list(row["related_experiments_json"]) if "related_experiments_json" in row_keys else []
            )[:30]
            if g_existing is not None:
                ge_keys = set(g_existing.keys())
                ge_rel_vids = (
                    self._parse_json_str_list(g_existing["related_videos_json"]) if "related_videos_json" in ge_keys else []
                )
                ge_rel_exps = (
                    self._parse_json_str_list(g_existing["related_experiments_json"]) if "related_experiments_json" in ge_keys else []
                )
                merged_rel_vids = list(dict.fromkeys([*ge_rel_vids, *row_rel_vids]))[:50]
                merged_rel_exps = list(dict.fromkeys([*ge_rel_exps, *row_rel_exps]))[:30]
                merged_status = (
                    "validated"
                    if (passed_experiment or str(g_existing["status"] or "") == "validated")
                    else "approved"
                )
                merged_url = (
                    str(g_existing["source_url"] or "") if "source_url" in ge_keys else ""
                ) or (str(row["source_url"] or "") if "source_url" in row_keys else "")
                merged_pub = (
                    str(g_existing["publisher_name"] or "") if "publisher_name" in ge_keys else ""
                ) or (str(row["publisher_name"] or "") if "publisher_name" in row_keys else "")
                merged_excerpt = (
                    str(g_existing["evidence_excerpt"] or "") if "evidence_excerpt" in ge_keys else ""
                ) or (str(row["evidence_excerpt"] or "") if "evidence_excerpt" in row_keys else "")
                conn.execute(
                    """
                    UPDATE knowledge_entries
                    SET status = ?, confidence = MAX(confidence, ?),
                        source = ?,
                        source_quality = MAX(source_quality, ?),
                        tags_json = ?, evidence_keys_json = ?, evidence_channels_json = ?,
                        observation_count = MAX(observation_count, ?),
                        empirical_support = MAX(empirical_support, ?),
                        empirical_support_count = MAX(empirical_support_count, ?),
                        source_url = ?, publisher_name = ?, evidence_excerpt = ?,
                        related_videos_json = ?, related_experiments_json = ?,
                        verification_method = ?,
                        last_seen_at = ?, updated_at = ?, last_verified_at = ?
                    WHERE id = ?
                    """,
                    (
                        merged_status,
                        promo_conf,
                        promo_source if passed_experiment else str(g_existing["source"] or promo_source),
                        promo_sq,
                        json.dumps(tags, ensure_ascii=False),
                        json.dumps(sorted(all_video_keys)[-30:], ensure_ascii=False),
                        json.dumps(sorted(ev_channels), ensure_ascii=False),
                        max(total_obs, len(all_video_keys)),
                        emp_score,
                        emp_cnt,
                        merged_url,
                        merged_pub,
                        merged_excerpt,
                        json.dumps(merged_rel_vids, ensure_ascii=False),
                        json.dumps(merged_rel_exps, ensure_ascii=False),
                        promo_verif,
                        now,
                        now,
                        now,
                        int(g_existing["id"]),
                    ),
                )
                g_row = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE id = ?", (int(g_existing["id"]),)
                ).fetchone()
                return self._row_to_entry(g_row)

            cur = conn.execute(
                """
                INSERT INTO knowledge_entries (
                    fingerprint, channel_id, kind, title, content, example_text,
                    tags_json, source, confidence, wins_count, losses_count,
                    usage_count, status, embedding_json, embedding_model, embedding_dim,
                    embedding_status, embedding_error, embedding_retries, embedding_updated_at,
                    evidence_keys_json, evidence_channels_json, observation_count,
                    source_quality, empirical_support, empirical_support_count, duplicate_count,
                    source_url, publisher_name, published_at, evidence_excerpt,
                    related_videos_json, related_experiments_json, verification_method,
                    last_seen_at, created_at, updated_at, last_verified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, '', 0, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    g_fp,
                    GLOBAL_CHANNEL_ID,
                    kind,
                    str(row["title"]),
                    content,
                    str(row["example_text"] or ""),
                    json.dumps(tags, ensure_ascii=False),
                    promo_source,
                    promo_conf,
                    1 if passed_experiment else 0,
                    promo_status,
                    str(row["embedding_json"] or ""),
                    str(row["embedding_model"] or "") if "embedding_model" in row_keys else "",
                    int(row["embedding_dim"] or 0) if "embedding_dim" in row_keys else 0,
                    str(row["embedding_status"] or "pending") if "embedding_status" in row_keys else "pending",
                    str(row["embedding_updated_at"] or "") if "embedding_updated_at" in row_keys else "",
                    json.dumps(sorted(all_video_keys)[-30:], ensure_ascii=False),
                    json.dumps(sorted(ev_channels), ensure_ascii=False),
                    max(total_obs, len(all_video_keys)),
                    promo_sq,
                    emp_score,
                    emp_cnt,
                    str(row["source_url"] or "") if "source_url" in row_keys else "",
                    str(row["publisher_name"] or "") if "publisher_name" in row_keys else "",
                    str(row["published_at"] or now) if "published_at" in row_keys else now,
                    str(row["evidence_excerpt"] or "") if "evidence_excerpt" in row_keys else "",
                    json.dumps(row_rel_vids, ensure_ascii=False),
                    json.dumps(row_rel_exps, ensure_ascii=False),
                    promo_verif,
                    now,
                    now,
                    now,
                    now,
                ),
            )
            g_row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._row_to_entry(g_row)

    def archive_test_and_junk_entries(self) -> dict[str, Any]:
        """P0 #3: Move test/placeholder/junk entries and test hypotheses to `archived` (never hard-delete)."""
        junk_patterns = (
            re.compile(r"^(?:nhịp & góc mở hook đã thắng thật trên kênh [^:]+:\s*)?hook\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"^bài học(?:\s+phiên bản)?\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"^quy tắc\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"^tránh\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"vừa bày thịt lên nướng,\s*cả bếp bất ngờ bốc cháy", re.I),
            re.compile(r"ưu tiên mở hook trực diện vào sự cố trong 8-14 từ", re.I),
            re.compile(r"mở đầu nêu thẳng sự cố cụ thể trong 8-14 từ", re.I),
            re.compile(r"tránh mở đầu kiểu thông báo hành chính khô khan", re.I),
        )
        now = _utc_now()
        archived_entry_ids: list[int] = []
        archived_hyp_ids: list[int] = []

        def _is_junk(title: str, content: str) -> bool:
            t = re.sub(r"\s+", " ", str(title or "")).strip()
            c = re.sub(r"\s+", " ", str(content or "")).strip()
            for pat in junk_patterns:
                if pat.search(t) or pat.search(c):
                    return True
            return False

        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, content FROM knowledge_entries WHERE status != 'archived'"
            ).fetchall()
            for r in rows:
                if _is_junk(str(r["title"]), str(r["content"])):
                    archived_entry_ids.append(int(r["id"]))
            if archived_entry_ids:
                conn.executemany(
                    "UPDATE knowledge_entries SET status = 'archived', updated_at = ? WHERE id = ?",
                    [(now, eid) for eid in archived_entry_ids],
                )

            hyp_rows = conn.execute(
                "SELECT id, hypothesis, linked_entry_id FROM learning_hypotheses WHERE status != 'archived'"
            ).fetchall()
            archived_set = set(archived_entry_ids)
            for hr in hyp_rows:
                hid = int(hr["id"])
                linked = int(hr["linked_entry_id"]) if hr["linked_entry_id"] is not None else None
                htxt = str(hr["hypothesis"] or "")
                is_test_hyp = (
                    (linked is not None and linked in archived_set)
                    or bool(re.search(r"bài học\s*(?:\d+|v\d+)|ưu tiên mở hook trực diện vào sự cố trong 8-14 từ", htxt, re.I))
                )
                if is_test_hyp:
                    archived_hyp_ids.append(hid)
            if archived_hyp_ids:
                conn.executemany(
                    "UPDATE learning_hypotheses SET status = 'archived', evidence_note = ? WHERE id = ?",
                    [("Lưu trữ dữ liệu thử nghiệm (P0 cleanup).", hid) for hid in archived_hyp_ids],
                )

        return {
            "archived_entries": len(archived_entry_ids),
            "archived_entry_ids": archived_entry_ids,
            "archived_hypotheses": len(archived_hyp_ids),
            "archived_hypothesis_ids": archived_hyp_ids,
        }

    def list_entries(
        self,
        *,
        channel_id: str | None = None,
        kind: str | None = None,
        source: str | None = None,
        status: str | None = None,
        query: str = "",
        include_global: bool = True,
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            cid = _clean_channel_id(channel_id)
            if include_global and cid not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID}:
                clauses.append("(channel_id = ? OR channel_id = ?)")
                params.extend([cid, GLOBAL_CHANNEL_ID])
            else:
                clauses.append("channel_id = ?")
                params.append(cid)
        if kind and kind in VALID_KINDS:
            clauses.append("kind = ?")
            params.append(kind)
        if source and source in VALID_SOURCES:
            clauses.append("source = ?")
            params.append(source)
        if status:
            st = str(status).strip().lower()
            if st in {"active", "production"}:
                clauses.append("status IN ('validated', 'approved')")
            elif st == "pending":
                clauses.append("status IN ('proposed', 'testing')")
            elif st in VALID_STATUSES:
                clauses.append("status = ?")
                params.append(st)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM knowledge_entries {where} "
            "ORDER BY CASE status WHEN 'validated' THEN 0 WHEN 'approved' THEN 1 "
            "WHEN 'testing' THEN 2 WHEN 'proposed' THEN 3 ELSE 4 END, "
            "confidence DESC, wins_count DESC, updated_at DESC LIMIT ?"
        )
        params.append(max(1, min(int(limit), 500)))

        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        entries = [self._row_to_entry(r) for r in rows]
        clean_q = _norm_text(query)
        if clean_q:
            q_ascii = _strip_accents(clean_q)
            filtered = []
            for e in entries:
                hay = _norm_text(f"{e['title']} {e['content']} {e['example_text']} {' '.join(e['tags'])}")
                if clean_q in hay or q_ascii in _strip_accents(hay):
                    filtered.append(e)
            return filtered
        return entries

    def apply_feedback(self, entry_id: int, action: str) -> dict[str, Any]:
        """Apply explicit operator feedback: approve | upvote | downvote | archive | restore."""
        act = str(action or "").strip().lower()
        now = _utc_now()
        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy tri thức #{entry_id}.")
            conf = float(row["confidence"] or 0.65)
            wins = int(row["wins_count"] or 0)
            losses = int(row["losses_count"] or 0)
            row_keys = set(row.keys())
            emp_cnt = int(row["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0
            status = str(row["status"] or "proposed")
            verif = str(row["verification_method"] or "") if "verification_method" in row_keys else ""

            if act == "approve":
                status = "approved"
                conf = max(0.68, conf)
                if not verif or verif.startswith("unverified"):
                    verif = "operator_review"
            elif act == "upvote":
                conf = min(0.99, round(conf + 0.08, 3))
                wins += 1
                emp_cnt += 1
            elif act == "downvote":
                conf = max(0.10, round(conf - 0.12, 3))
                losses += 1
                if conf < 0.30:
                    status = "archived"
            elif act == "reject":
                status = "rejected"
                conf = max(0.10, round(conf - 0.15, 3))
                losses += 1
                verif = "operator_rejected"
            elif act == "archive":
                status = "archived"
            elif act == "restore":
                status = "approved"
                conf = max(0.55, conf)
                if not verif or verif.startswith("unverified") or verif.endswith("rejected"):
                    verif = "operator_review"
            else:
                raise ValueError("Hành động feedback phải là approve, upvote, downvote, reject, archive hoặc restore.")

            emp_score = compute_empirical_support(
                wins_count=wins,
                losses_count=losses,
                empirical_count=emp_cnt,
                status=status,
                source=str(row["source"] or ""),
            )
            conn.execute(
                """
                UPDATE knowledge_entries
                SET confidence = ?, wins_count = ?, losses_count = ?,
                    empirical_support = ?, empirical_support_count = ?,
                    status = ?, verification_method = ?,
                    last_seen_at = ?, updated_at = ?, last_verified_at = ?
                WHERE id = ?
                """,
                (conf, wins, losses, emp_score, emp_cnt, status, verif, now, now, now, int(entry_id)),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            return self._row_to_entry(updated)

    def delete_entry(self, entry_id: int) -> bool:
        with _DB_LOCK, self._connect() as conn:
            cur = conn.execute("DELETE FROM knowledge_entries WHERE id = ?", (int(entry_id),))
            return cur.rowcount > 0

    def get_stats(self, channel_id: str | None = None) -> dict[str, Any]:
        with _DB_LOCK, self._connect() as conn:
            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM knowledge_entries GROUP BY status"
            ).fetchall()
            by_status = {str(r["status"]): int(r["cnt"]) for r in status_rows}
            total_approved = by_status.get("approved", 0)
            total_validated = by_status.get("validated", 0)
            total_active = total_approved + total_validated
            total_proposed = by_status.get("proposed", 0)
            total_testing = by_status.get("testing", 0)
            total_rejected = by_status.get("rejected", 0)
            total_pending = total_proposed + total_testing
            total_archived = by_status.get("archived", 0)

            all_non_archived = conn.execute(
                "SELECT * FROM knowledge_entries WHERE status != 'archived'"
            ).fetchall()
            by_verification_stage = {k: 0 for k in VALID_VERIFICATION_STAGES}
            for r in all_non_archived:
                parsed_e = self._row_to_entry(r)
                st_stage = str(parsed_e.get("verification_stage") or "observation")
                if st_stage in by_verification_stage:
                    by_verification_stage[st_stage] += 1
            total_verified = by_verification_stage["verified"]
            global_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved')",
                    (GLOBAL_CHANNEL_ID,),
                ).fetchone()[0]
            )
            competitor_staging_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status != 'archived'",
                    (COMPETITOR_STAGING_CHANNEL_ID,),
                ).fetchone()[0]
            )
            avg_conf_row = conn.execute(
                "SELECT AVG(confidence) FROM knowledge_entries WHERE status IN ('validated', 'approved')"
            ).fetchone()
            avg_conf = round(float(avg_conf_row[0] or 0.0), 3)

            by_kind_rows = conn.execute(
                "SELECT kind, COUNT(*) AS cnt FROM knowledge_entries WHERE status IN ('validated', 'approved') GROUP BY kind"
            ).fetchall()
            by_kind = {str(r["kind"]): int(r["cnt"]) for r in by_kind_rows}

            by_source_rows = conn.execute(
                "SELECT source, COUNT(*) AS cnt FROM knowledge_entries WHERE status != 'archived' GROUP BY source"
            ).fetchall()
            by_source = {str(r["source"]): int(r["cnt"]) for r in by_source_rows}

            hyp_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM learning_hypotheses GROUP BY status"
            ).fetchall()
            hyp_counts = {str(r["status"]): int(r["cnt"]) for r in hyp_rows}

            active_with_emb = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM knowledge_entries
                    WHERE status IN ('validated', 'approved')
                      AND embedding_json != '' AND embedding_status = 'ready' AND embedding_dim > 0
                    """
                ).fetchone()[0]
            )
            emb_failed = int(
                conn.execute(
                    "SELECT COUNT(*) FROM knowledge_entries WHERE status != 'archived' AND embedding_status = 'failed'"
                ).fetchone()[0]
            )
            emb_pending = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM knowledge_entries
                    WHERE status != 'archived'
                      AND (embedding_json = '' OR embedding_status = 'pending' OR embedding_dim = 0)
                    """
                ).fetchone()[0]
            )
            emb_model_rows = conn.execute(
                """
                SELECT embedding_model, COUNT(*) AS cnt FROM knowledge_entries
                WHERE status != 'archived' AND embedding_status = 'ready' AND embedding_model != ''
                GROUP BY embedding_model
                """
            ).fetchall()
            emb_models = {str(r["embedding_model"]): int(r["cnt"]) for r in emb_model_rows}
            active_emb_pct = round((active_with_emb / total_active) * 100.0, 1) if total_active else 100.0

            ch_count = 0
            ch_testing = 0
            if channel_id:
                clean_cid = _clean_channel_id(channel_id)
                ch_count = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved')",
                        (clean_cid,),
                    ).fetchone()[0]
                )
                ch_testing = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status IN ('proposed', 'testing')",
                        (clean_cid,),
                    ).fetchone()[0]
                )

            return {
                "total_active": total_active,
                "total_approved": total_approved,
                "total_validated": total_validated,
                "total_verified": total_verified,
                "total_proposed": total_proposed,
                "total_testing": total_testing,
                "total_rejected": total_rejected,
                "total_pending": total_pending,
                "total_archived": total_archived,
                "by_verification_stage": by_verification_stage,
                "channel_active": ch_count,
                "channel_testing": ch_testing,
                "global_active": global_count,
                "competitor_staging": competitor_staging_count,
                "avg_confidence": avg_conf,
                "by_kind": by_kind,
                "by_source": by_source,
                "by_status": by_status,
                "embedding_coverage": {
                    "active_total": total_active,
                    "active_with_embedding": active_with_emb,
                    "active_embedding_pct": active_emb_pct,
                    "failed_count": emb_failed,
                    "pending_count": emb_pending,
                    "models": emb_models,
                },
                "hypotheses": {
                    "collecting_data": hyp_counts.get("collecting_data", 0) + hyp_counts.get("active", 0),
                    "active": hyp_counts.get("collecting_data", 0) + hyp_counts.get("active", 0),
                    "validated": hyp_counts.get("validated", 0),
                    "rejected": hyp_counts.get("rejected", 0),
                    "archived": hyp_counts.get("archived", 0),
                },
            }
