"""Entry upsert (with P0 dedup guard) and update mixin for KnowledgeVault."""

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

class KnowledgeVaultEntriesMixin:
    def upsert_entry(
        self,
        *,
        channel_id: str,
        kind: str,
        content: str,
        title: str = "",
        example_text: str = "",
        tags: list[str] | None = None,
        source: str = "operator_note",
        confidence: float | None = None,
        status: str | None = None,
        evidence_key: str = "",
        independent_evidence: bool = False,
        ab_test_passed: bool = False,
        approved_by_operator: bool = False,
        allow_embedding: bool = False,
        allow_local_embedding_fallback: bool = True,
        embed_fn: Callable[[str], list[float] | None] | None = None,
        source_url: str = "",
        publisher_name: str = "",
        published_at: str = "",
        evidence_excerpt: str = "",
        related_videos: list[str] | None = None,
        related_experiments: list[str] | None = None,
        verification_method: str = "",
    ) -> tuple[dict[str, Any], bool]:
        """Insert a new knowledge entry or update an existing one without inflating duplicate syncs.

        P0 & P1 Rules enforced:
        - P0 #1: New AI/harvested lessons start as `proposed` (Critic) or `testing` (observations).
          ONLY `validated` (A/B tested) or `approved` (human operator approved) entries can enter
          production prompts. Hermes NEVER self-transitions entries to `approved`.
        - P0 #2: Duplicate re-syncs NEVER increase `wins_count`, `confidence`, or `empirical_support`;
          they ONLY update `last_seen_at` and increment `duplicate_count`.
        - P0 #4/#5: Canonical 6-source classification; competitor insights never go directly to `_global`.
        - P1 #7: Automatically generates & refreshes semantic embeddings (Gemini / local fallback).
        - P1 #8: Records full provenance (`source_url`, `publisher_name`, `published_at`,
          `evidence_excerpt`, `related_videos`, `related_experiments`, `verification_method`).
        - P1 #9: Decomposes `source_quality`, `empirical_support` (0.0 when untested!), `freshness`,
          and `final_priority`.
        """
        cid = _clean_channel_id(channel_id)
        clean_kind = str(kind or "editorial_rule").strip().lower()
        if clean_kind not in VALID_KINDS:
            clean_kind = "editorial_rule"
        clean_source = normalize_source(source)
        clean_content = re.sub(r"\s+", " ", str(content or "")).strip()
        if len(clean_content) < 6:
            raise ValueError("Nội dung tri thức quá ngắn (tối thiểu 6 ký tự).")
        clean_title = re.sub(r"\s+", " ", str(title or "")).strip() or clean_content[:72]
        clean_example = re.sub(r"\s+", " ", str(example_text or "")).strip()
        clean_tags = list(
            dict.fromkeys(str(t).strip().lower() for t in (tags or []) if str(t).strip())
        )[:12]

        # P3 #17: For competitor videos, store ONLY editorial patterns (hook structure, pacing,
        # layout, technique) — NEVER raw long transcripts or verbatim competitor captions!
        if clean_source == "competitor_video":
            from shared.core.quality.originality_guard import looks_like_raw_competitor_dialogue

            is_raw_copy, copy_reason = looks_like_raw_competitor_dialogue(clean_content)
            if is_raw_copy:
                raise ValueError(
                    "P3 #17: Kho chỉ lưu pattern kỹ thuật (cấu trúc hook, nhịp kể, bố cục, kỹ thuật), "
                    f"không lưu nguyên lời thoại dài hoặc caption đối thủ ({copy_reason})."
                )
            if clean_example:
                ex_raw, _ = looks_like_raw_competitor_dialogue(clean_example)
                if ex_raw or len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", clean_example)) > 26:
                    clean_example = ""
                else:
                    clean_example = clean_example[:160]
            if "pattern_only" not in clean_tags and len(clean_tags) < 12:
                clean_tags.append("pattern_only")

        # P0 #5: Competitor video observations must NOT go directly into `_global`
        requested_global_competitor = (
            clean_source == "competitor_video"
            and cid == GLOBAL_CHANNEL_ID
            and not ab_test_passed
        )
        if requested_global_competitor:
            cid = COMPETITOR_STAGING_CHANNEL_ID

        # P0 #1 & #5: Strict status assignment — Hermes NEVER self-approves!
        is_operator_authorized = bool(approved_by_operator or clean_source == "operator_note")
        req_status = normalize_entry_status(status)
        if req_status is None:
            if ab_test_passed or clean_source == "experiment_result":
                clean_status = "validated"
            elif is_operator_authorized:
                clean_status = "approved"
            elif clean_source == "critic_generated":
                clean_status = "proposed"
            else:
                clean_status = "testing"
        else:
            clean_status = req_status
            if clean_status == "approved" and not is_operator_authorized:
                clean_status = "proposed" if clean_source == "critic_generated" else "testing"
            if clean_status == "validated" and not (
                ab_test_passed or clean_source == "experiment_result" or is_operator_authorized
            ):
                clean_status = "testing"
            if requested_global_competitor and clean_status in PRODUCTION_STATUSES:
                clean_status = "testing"

        now = _utc_now()
        clean_url = str(source_url or "").strip()[:500]
        clean_pub = _infer_publisher_name(
            publisher_name=publisher_name,
            source_url=clean_url,
            source=clean_source,
            channel_id=cid,
        )
        clean_pub_at = str(published_at or "").strip()[:64] or now
        raw_excerpt = re.sub(r"\s+", " ", str(evidence_excerpt or "")).strip()
        if clean_source == "competitor_video":
            from shared.core.quality.originality_guard import looks_like_raw_competitor_dialogue

            if raw_excerpt and looks_like_raw_competitor_dialogue(raw_excerpt)[0]:
                raw_excerpt = ""
            clean_excerpt = (
                raw_excerpt[:220]
                if raw_excerpt
                else f"Pattern cấu trúc từ {clean_pub} — chỉ lưu kỹ thuật biên tập, không lưu lời thoại gốc."
            )
        else:
            clean_excerpt = raw_excerpt[:400] or (clean_example or clean_content[:240])
        clean_rel_videos = list(
            dict.fromkeys(str(v).strip()[:300] for v in (related_videos or []) if str(v).strip())
        )[:12]
        clean_rel_exps = list(
            dict.fromkeys(str(e).strip()[:200] for e in (related_experiments or []) if str(e).strip())
        )[:12]
        clean_verif = _default_verification_method(
            verification_method=verification_method,
            status=clean_status,
            source=clean_source,
            ab_test_passed=ab_test_passed,
        )
        init_source_quality = compute_source_quality(
            clean_source, publisher_name=clean_pub, source_url=clean_url
        )

        default_conf_map = {
            "operator_note": 0.84,
            "experiment_result": 0.82,
            "critic_generated": 0.68,
            "competitor_video": 0.62,
            "publisher_article": 0.64,
            "trend_signal": 0.60,
        }
        default_conf = default_conf_map.get(clean_source, 0.65)
        init_conf = max(0.15, min(0.98, float(confidence if confidence is not None else default_conf)))
        clean_ev_key = str(evidence_key or "").strip()
        fp = _fingerprint(cid, clean_kind, clean_content)

        with _DB_LOCK, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM knowledge_entries WHERE fingerprint = ?",
                (fp,),
            ).fetchone()

            if existing is None:
                candidates = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE channel_id = ? AND kind = ? AND status != 'archived'",
                    (cid, clean_kind),
                ).fetchall()
                for cand in candidates:
                    if _lexical_similarity(clean_content, str(cand["content"])) >= 0.82:
                        existing = cand
                        break

            if existing is not None:
                row_keys = set(existing.keys())
                old_tags = self._parse_json_str_list(existing["tags_json"])
                merged_tags = list(dict.fromkeys([*old_tags, *clean_tags]))[:12]
                old_ev_keys = self._parse_json_str_list(existing["evidence_keys_json"])
                old_ev_channels = self._parse_json_str_list(existing["evidence_channels_json"])
                old_rel_videos = self._parse_json_str_list(existing["related_videos_json"]) if "related_videos_json" in row_keys else []
                old_rel_exps = self._parse_json_str_list(existing["related_experiments_json"]) if "related_experiments_json" in row_keys else []
                merged_rel_videos = list(dict.fromkeys([*old_rel_videos, *clean_rel_videos]))[:12]
                merged_rel_exps = list(dict.fromkeys([*old_rel_exps, *clean_rel_exps]))[:12]

                old_obs = int(existing["observation_count"] or 1)
                old_emp_cnt = int(existing["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0
                old_emp_score = float(existing["empirical_support"] or 0.0)
                if old_emp_score > 1.0:
                    old_emp_cnt = max(old_emp_cnt, int(round(old_emp_score)))
                old_dup = int(existing["duplicate_count"] or 0)
                old_conf = float(existing["confidence"] or 0.65)
                old_wins = int(existing["wins_count"] or 0)
                old_losses = int(existing["losses_count"] or 0)
                old_status = str(existing["status"] or "proposed")
                old_source = str(existing["source"] or clean_source)
                old_verified = str(existing["last_verified_at"] or "")
                old_url = str(existing["source_url"] or "") if "source_url" in row_keys else ""
                old_pub = str(existing["publisher_name"] or "") if "publisher_name" in row_keys else ""
                old_pub_at = str(existing["published_at"] or "") if "published_at" in row_keys else ""
                old_excerpt = str(existing["evidence_excerpt"] or "") if "evidence_excerpt" in row_keys else ""
                old_verif = str(existing["verification_method"] or "") if "verification_method" in row_keys else ""
                old_sq = float(existing["source_quality"] or 0.0) if "source_quality" in row_keys else 0.0

                # P0 #2: Only genuine new independent evidence or new non-sync source key can reinforce!
                is_new_ev_key = bool(
                    clean_ev_key
                    and not clean_ev_key.startswith("sync:")
                    and clean_ev_key not in old_ev_keys
                )
                has_new_independent_evidence = bool(independent_evidence or ab_test_passed or is_new_ev_key)
                is_empirical_event = bool(independent_evidence or ab_test_passed or clean_source == "experiment_result")

                new_ev_keys = list(old_ev_keys)
                if clean_ev_key and clean_ev_key not in new_ev_keys:
                    new_ev_keys.append(clean_ev_key)
                new_ev_keys = new_ev_keys[-30:]

                new_ev_channels = list(old_ev_channels)
                if cid not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID} and cid not in new_ev_channels:
                    new_ev_channels.append(cid)

                new_status = old_status
                if old_status in PENDING_STATUSES:
                    if clean_status == "validated" and (ab_test_passed or clean_source == "experiment_result"):
                        new_status = "validated"
                    elif clean_status == "approved" and is_operator_authorized:
                        new_status = "approved"
                new_source = "experiment_result" if (ab_test_passed or clean_source == "experiment_result") else old_source

                if has_new_independent_evidence:
                    new_conf = min(0.98, round(old_conf + 0.04, 3))
                    new_wins = old_wins + (1 if is_empirical_event else 0)
                    new_emp_cnt = old_emp_cnt + (1 if is_empirical_event else 0)
                    new_emp_score = (
                        compute_empirical_support(
                            wins_count=new_wins,
                            losses_count=old_losses,
                            empirical_count=new_emp_cnt,
                            status=new_status,
                            source=new_source,
                            ab_test_passed=ab_test_passed,
                        )
                        if is_empirical_event
                        else old_emp_score
                    )
                    new_obs = old_obs + 1
                    new_dup = old_dup
                else:
                    # P0 #2: Duplicate re-sync — NEVER change wins, confidence, empirical_support, or observation_count!
                    new_conf = old_conf
                    new_wins = old_wins
                    new_emp_cnt = old_emp_cnt
                    new_emp_score = old_emp_score
                    new_obs = old_obs
                    new_dup = old_dup + 1

                new_verified = (
                    now
                    if (is_empirical_event or (new_status == "approved" and old_status != "approved"))
                    else old_verified
                )
                new_example = clean_example or str(existing["example_text"] or "")
                new_url = old_url or clean_url
                new_pub = old_pub or clean_pub
                new_pub_at = old_pub_at or clean_pub_at
                new_excerpt = old_excerpt or clean_excerpt
                new_verif = (
                    "ab_hypothesis_test"
                    if (ab_test_passed or new_status == "validated")
                    else ("operator_review" if (new_status == "approved" and old_status != "approved") else (old_verif or clean_verif))
                )
                new_sq = max(old_sq, compute_source_quality(new_source, publisher_name=new_pub, source_url=new_url))

                # P1 #7: Refresh embedding if missing/failed or if tags/example meaningfully changed
                old_emb_json = str(existing["embedding_json"] or "")
                old_emb_model = str(existing["embedding_model"] or "") if "embedding_model" in row_keys else ""
                old_emb_dim = int(existing["embedding_dim"] or 0) if "embedding_dim" in row_keys else 0
                old_emb_status = str(existing["embedding_status"] or "") if "embedding_status" in row_keys else ""
                old_emb_err = str(existing["embedding_error"] or "") if "embedding_error" in row_keys else ""
                old_emb_retries = int(existing["embedding_retries"] or 0) if "embedding_retries" in row_keys else 0
                old_emb_updated = str(existing["embedding_updated_at"] or "") if "embedding_updated_at" in row_keys else ""

                needs_embed = (not old_emb_json) or (old_emb_status != "ready") or (embed_fn is not None)
                if needs_embed:
                    embed_text = f"{existing['title']}. {existing['content']}. {new_example}. {' '.join(merged_tags)}"
                    vec, emodel, eerr = compute_entry_embedding(
                        embed_text,
                        allow_network=allow_embedding,
                        allow_local_fallback=allow_local_embedding_fallback,
                        embed_fn=embed_fn,
                    )
                    if vec:
                        old_emb_json = json.dumps(vec)
                        old_emb_model = emodel
                        old_emb_dim = len(vec)
                        old_emb_status = "ready"
                        old_emb_err = ""
                        old_emb_updated = now
                    else:
                        old_emb_status = "failed"
                        old_emb_err = eerr[:220]
                        old_emb_retries += 1

                conn.execute(
                    """
                    UPDATE knowledge_entries
                    SET confidence = ?, wins_count = ?, tags_json = ?, example_text = ?,
                        status = ?, source = ?, evidence_keys_json = ?, evidence_channels_json = ?,
                        observation_count = ?, source_quality = ?, empirical_support = ?,
                        empirical_support_count = ?, duplicate_count = ?,
                        source_url = ?, publisher_name = ?, published_at = ?,
                        evidence_excerpt = ?, related_videos_json = ?, related_experiments_json = ?,
                        verification_method = ?, embedding_json = ?, embedding_model = ?,
                        embedding_dim = ?, embedding_status = ?, embedding_error = ?,
                        embedding_retries = ?, embedding_updated_at = ?,
                        last_seen_at = ?, updated_at = ?, last_verified_at = ?
                    WHERE id = ?
                    """,
                    (
                        new_conf,
                        new_wins,
                        json.dumps(merged_tags, ensure_ascii=False),
                        new_example,
                        new_status,
                        new_source,
                        json.dumps(new_ev_keys, ensure_ascii=False),
                        json.dumps(new_ev_channels, ensure_ascii=False),
                        new_obs,
                        new_sq,
                        new_emp_score,
                        new_emp_cnt,
                        new_dup,
                        new_url,
                        new_pub,
                        new_pub_at,
                        new_excerpt,
                        json.dumps(merged_rel_videos, ensure_ascii=False),
                        json.dumps(merged_rel_exps, ensure_ascii=False),
                        new_verif,
                        old_emb_json,
                        old_emb_model,
                        old_emb_dim,
                        old_emb_status,
                        old_emb_err,
                        old_emb_retries,
                        old_emb_updated,
                        now,
                        now if (has_new_independent_evidence or new_status != old_status) else str(existing["updated_at"] or now),
                        new_verified,
                        int(existing["id"]),
                    ),
                )
                refreshed = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE id = ?", (int(existing["id"]),)
                ).fetchone()
                entry_dict = self._row_to_entry(refreshed)
                created_flag = False
            else:
                embed_text = f"{clean_title}. {clean_content}. {clean_example}. {' '.join(clean_tags)}"
                embed_vec, emb_model, emb_err = compute_entry_embedding(
                    embed_text,
                    allow_network=allow_embedding,
                    allow_local_fallback=allow_local_embedding_fallback,
                    embed_fn=embed_fn,
                )
                if embed_vec:
                    embed_str = json.dumps(embed_vec)
                    emb_dim = len(embed_vec)
                    emb_status = "ready"
                    emb_retries = 0
                    emb_updated = now
                    emb_err = ""
                else:
                    embed_str = ""
                    emb_dim = 0
                    emb_status = "failed"
                    emb_retries = 1
                    emb_updated = ""

                init_ev_keys = [clean_ev_key] if clean_ev_key else []
                init_ev_channels = (
                    [cid] if cid not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID} else []
                )
                # P1 #9: Untested entries ALWAYS have empirical_support == 0.0, even when source_quality is high!
                is_empirical = bool(clean_source == "experiment_result" or independent_evidence or ab_test_passed)
                init_wins = 1 if is_empirical else 0
                init_emp_cnt = 1 if is_empirical else 0
                init_emp_score = compute_empirical_support(
                    wins_count=init_wins,
                    losses_count=0,
                    empirical_count=init_emp_cnt,
                    status=clean_status,
                    source=clean_source,
                    ab_test_passed=ab_test_passed,
                )
                init_verified = now if (clean_status in PRODUCTION_STATUSES or ab_test_passed) else ""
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
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fp,
                        cid,
                        clean_kind,
                        clean_title,
                        clean_content,
                        clean_example,
                        json.dumps(clean_tags, ensure_ascii=False),
                        clean_source,
                        init_conf,
                        init_wins,
                        clean_status,
                        embed_str,
                        emb_model,
                        emb_dim,
                        emb_status,
                        emb_err[:220],
                        emb_retries,
                        emb_updated,
                        json.dumps(init_ev_keys, ensure_ascii=False),
                        json.dumps(init_ev_channels, ensure_ascii=False),
                        init_source_quality,
                        init_emp_score,
                        init_emp_cnt,
                        clean_url,
                        clean_pub,
                        clean_pub_at,
                        clean_excerpt,
                        json.dumps(clean_rel_videos, ensure_ascii=False),
                        json.dumps(clean_rel_exps, ensure_ascii=False),
                        clean_verif,
                        now,
                        now,
                        now,
                        init_verified,
                    ),
                )
                created_row = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE id = ?", (int(cur.lastrowid),)
                ).fetchone()
                entry_dict = self._row_to_entry(created_row)
                created_flag = True

        # P0 #5: Check if a competitor/channel observation now meets global promotion criteria
        if entry_dict["channel_id"] != GLOBAL_CHANNEL_ID and entry_dict["status"] != "archived":
            if clean_source == "competitor_video" or ab_test_passed or clean_source == "experiment_result":
                self.maybe_promote_to_global(entry_dict["id"], ab_test_passed=ab_test_passed)

        return entry_dict, created_flag

    def update_entry(
        self,
        entry_id: int,
        *,
        title: str | None = None,
        content: str | None = None,
        example_text: str | None = None,
        tags: list[str] | None = None,
        kind: str | None = None,
        source_url: str | None = None,
        publisher_name: str | None = None,
        published_at: str | None = None,
        evidence_excerpt: str | None = None,
        related_videos: list[str] | None = None,
        related_experiments: list[str] | None = None,
        verification_method: str | None = None,
        allow_embedding: bool = True,
        allow_local_embedding_fallback: bool = True,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """Edit an existing entry and automatically refresh its semantic embedding (P1 #7 & #8)."""
        now = _utc_now()
        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy tri thức #{entry_id}.")

            cid = str(row["channel_id"])
            new_kind = str(kind).strip().lower() if kind is not None else str(row["kind"])
            if new_kind not in VALID_KINDS:
                new_kind = str(row["kind"])
            new_content = re.sub(r"\s+", " ", str(content)).strip() if content is not None else str(row["content"])
            if len(new_content) < 6:
                raise ValueError("Nội dung tri thức quá ngắn (tối thiểu 6 ký tự).")
            new_title = re.sub(r"\s+", " ", str(title)).strip() if title is not None else str(row["title"])
            if not new_title:
                new_title = new_content[:72]
            new_example = re.sub(r"\s+", " ", str(example_text)).strip() if example_text is not None else str(row["example_text"] or "")
            new_tags = (
                list(dict.fromkeys(str(t).strip().lower() for t in tags if str(t).strip()))[:12]
                if tags is not None
                else self._parse_json_str_list(row["tags_json"])
            )
            new_url = str(source_url).strip()[:500] if source_url is not None else str(row["source_url"] or "")
            new_pub = (
                re.sub(r"\s+", " ", str(publisher_name)).strip()[:120]
                if publisher_name is not None
                else str(row["publisher_name"] or "")
            ) or _infer_publisher_name(source_url=new_url, source=str(row["source"]), channel_id=cid)
            new_pub_at = str(published_at).strip()[:64] if published_at is not None else str(row["published_at"] or "")
            new_excerpt = (
                re.sub(r"\s+", " ", str(evidence_excerpt)).strip()[:400]
                if evidence_excerpt is not None
                else str(row["evidence_excerpt"] or "")
            )
            new_rel_videos = (
                list(dict.fromkeys(str(v).strip()[:300] for v in related_videos if str(v).strip()))[:12]
                if related_videos is not None
                else self._parse_json_str_list(row["related_videos_json"])
            )
            new_rel_exps = (
                list(dict.fromkeys(str(e).strip()[:200] for e in related_experiments if str(e).strip()))[:12]
                if related_experiments is not None
                else self._parse_json_str_list(row["related_experiments_json"])
            )
            new_verif = (
                re.sub(r"\s+", " ", str(verification_method)).strip()[:80]
                if verification_method is not None
                else str(row["verification_method"] or "")
            )
            new_sq = compute_source_quality(str(row["source"]), publisher_name=new_pub, source_url=new_url)

            embed_text = f"{new_title}. {new_content}. {new_example}. {' '.join(new_tags)}"
            vec, emodel, eerr = compute_entry_embedding(
                embed_text,
                allow_network=allow_embedding,
                allow_local_fallback=allow_local_embedding_fallback,
                embed_fn=embed_fn,
            )
            if vec:
                emb_json = json.dumps(vec)
                emb_dim = len(vec)
                emb_status = "ready"
                emb_err = ""
                emb_retries = 0
                emb_updated = now
            else:
                emb_json = str(row["embedding_json"] or "")
                emodel = str(row["embedding_model"] or "")
                emb_dim = int(row["embedding_dim"] or 0)
                emb_status = "failed"
                emb_err = eerr[:220]
                emb_retries = int(row["embedding_retries"] or 0) + 1
                emb_updated = str(row["embedding_updated_at"] or "")

            new_fp = _fingerprint(cid, new_kind, new_content)
            # Avoid colliding with another entry's fingerprint on edit
            conflict = conn.execute(
                "SELECT id FROM knowledge_entries WHERE fingerprint = ? AND id != ?",
                (new_fp, int(entry_id)),
            ).fetchone()
            if conflict is not None:
                new_fp = str(row["fingerprint"])

            conn.execute(
                """
                UPDATE knowledge_entries
                SET fingerprint = ?, kind = ?, title = ?, content = ?, example_text = ?,
                    tags_json = ?, source_quality = ?, source_url = ?, publisher_name = ?,
                    published_at = ?, evidence_excerpt = ?, related_videos_json = ?,
                    related_experiments_json = ?, verification_method = ?,
                    embedding_json = ?, embedding_model = ?, embedding_dim = ?,
                    embedding_status = ?, embedding_error = ?, embedding_retries = ?,
                    embedding_updated_at = ?, updated_at = ?, last_seen_at = ?
                WHERE id = ?
                """,
                (
                    new_fp,
                    new_kind,
                    new_title,
                    new_content,
                    new_example,
                    json.dumps(new_tags, ensure_ascii=False),
                    new_sq,
                    new_url,
                    new_pub,
                    new_pub_at,
                    new_excerpt,
                    json.dumps(new_rel_videos, ensure_ascii=False),
                    json.dumps(new_rel_exps, ensure_ascii=False),
                    new_verif,
                    emb_json,
                    emodel,
                    emb_dim,
                    emb_status,
                    emb_err,
                    emb_retries,
                    emb_updated,
                    now,
                    now,
                    int(entry_id),
                ),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            return self._row_to_entry(updated)
