"""Contextual hybrid RAG retrieval, distillation, craft seeding, and playbook sync mixin."""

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

from shared.core.learning.vault.distill_helpers import _heuristic_distill_lines

class KnowledgeVaultRetrievalMixin:
    def retrieve_relevant(
        self,
        channel_id: str,
        query_text: str = "",
        *,
        top_k: int = 6,
        min_confidence: float = 0.40,
        min_relevance: float = 0.26,
        record_usage: bool = False,
        allow_embedding: bool | None = None,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """Retrieve context-matched knowledge entries for a channel & incoming story.

        P1 #6 / #7 / #9 guarantees:
        - Hard topic-domain compatibility filter (e.g. weather never gets game/showbiz;
          real estate never gets cooking).
        - True relevance threshold (`min_relevance`): unrelated queries cleanly return `[]`.
        - Semantic embedding cosine similarity (Gemini 768d or local Vietnamese semantic
          concept vectors) + topical lexical overlap.
        - Decomposed ranking via `final_priority` (`source_quality`, `empirical_support`,
          `context_relevance`, `freshness`).
        """
        cid = _clean_channel_id(channel_id)
        clean_query = re.sub(r"\s+", " ", str(query_text or "")).strip()
        q_domains = detect_topic_domains(clean_query) if clean_query else set()

        with _DB_LOCK, self._connect() as conn:
            # P0 #1: ONLY validated or approved entries may ever enter production prompts!
            own_rows = conn.execute(
                "SELECT * FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved') AND confidence >= ?",
                (cid, float(min_confidence)),
            ).fetchall()
            global_rows = conn.execute(
                "SELECT * FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved') AND confidence >= ?",
                (GLOBAL_CHANNEL_ID, float(min_confidence)),
            ).fetchall()
            cold_start = len(own_rows) < 3
            transfer_rows: list[sqlite3.Row] = []
            if cold_start:
                transfer_rows = conn.execute(
                    """
                    SELECT * FROM knowledge_entries
                    WHERE channel_id NOT IN (?, ?, ?)
                      AND status IN ('validated', 'approved')
                      AND confidence >= 0.70
                      AND kind IN ('hook_pattern', 'editorial_rule', 'anti_pattern', 'competitor_insight')
                    ORDER BY confidence DESC, wins_count DESC
                    LIMIT 40
                    """,
                    (cid, GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID),
                ).fetchall()

        all_candidates: list[tuple[sqlite3.Row, float, str]] = []
        for r in own_rows:
            all_candidates.append((r, 1.0, "channel"))
        for r in global_rows:
            all_candidates.append((r, 0.88, "global"))
        for r in transfer_rows:
            all_candidates.append((r, 0.76, "cross_channel"))

        if not all_candidates:
            return {
                "channel_id": cid,
                "query_domains": sorted(q_domains),
                "cold_start_transfer": cold_start,
                "items": [],
                "rules_and_knowledge": [],
                "winning_patterns": [],
                "anti_patterns": [],
            }

        # P1 #7: Compute matching query embeddings (network Gemini if stored rows use Gemini, plus local semantic vector)
        stored_models = {
            str(r["embedding_model"] or "")
            for r, _, _ in all_candidates
            if "embedding_model" in set(r.keys()) and str(r["embedding_model"] or "")
        }
        has_gemini_rows = any(m.startswith(("gemini", "text-embedding")) for m in stored_models)
        use_network_embed = (
            bool(allow_embedding)
            if allow_embedding is not None
            else (has_gemini_rows and _embeddings_enabled_in_env() and bool(_get_gemini_api_key()))
        )

        primary_q_vec: list[float] | None = None
        primary_q_model = ""
        if clean_query:
            if embed_fn is not None:
                primary_q_vec, primary_q_model, _ = compute_entry_embedding(
                    clean_query,
                    allow_network=False,
                    allow_local_fallback=False,
                    max_retries=2,
                    embed_fn=embed_fn,
                )
            elif use_network_embed:
                primary_q_vec, primary_q_model, _ = compute_entry_embedding(
                    clean_query,
                    allow_network=True,
                    allow_local_fallback=False,
                    max_retries=2,
                )
        local_q_vec = compute_local_semantic_embedding(clean_query) if clean_query else []

        scored: list[tuple[float, bool, dict[str, Any]]] = []
        for row, scope_weight, scope_tag in all_candidates:
            entry = self._row_to_entry(row)
            doc_text = f"{entry['title']} {entry['content']} {entry['example_text']} {' '.join(entry['tags'])}"
            is_craft_card = "craft_curriculum" in entry["tags"]
            domain_probe_text = (
                f"{entry['title']} {entry['content']} {' '.join(entry['tags'])}"
                if is_craft_card
                else doc_text
            )
            e_domains = set() if is_craft_card else detect_topic_domains(domain_probe_text)

            # P1 #6: Hard domain-conflict rejection (e.g. weather vs gaming/showbiz, real_estate vs cooking)
            if clean_query and _domains_conflict(q_domains, e_domains):
                continue

            if clean_query:
                lex_sim = _topical_lexical_similarity(clean_query, doc_text)
                vec_sim = 0.0
                row_emb_raw = str(row["embedding_json"] or "")
                row_emb_model = entry.get("embedding_model") or ""

                # 1. Compare in stored vector space when models & dimensions match
                if row_emb_raw:
                    try:
                        row_vec = json.loads(row_emb_raw)
                    except Exception:
                        row_vec = None
                    if isinstance(row_vec, list) and row_vec:
                        if primary_q_vec and len(primary_q_vec) == len(row_vec) and (
                            not row_emb_model or row_emb_model == primary_q_model
                        ):
                            raw_cos = _cosine_similarity(primary_q_vec, row_vec)
                            vec_sim = _calibrate_vector_similarity(raw_cos, row_emb_model or primary_q_model)
                        elif local_q_vec and len(local_q_vec) == len(row_vec) and row_emb_model == LOCAL_EMBEDDING_MODEL:
                            raw_cos = _cosine_similarity(local_q_vec, row_vec)
                            vec_sim = _calibrate_vector_similarity(raw_cos, LOCAL_EMBEDDING_MODEL)

                # 2. Fallback to offline local semantic vector space if Gemini query was unavailable
                if vec_sim <= 0.0 and local_q_vec and embed_fn is None:
                    local_doc_vec = compute_local_semantic_embedding(doc_text)
                    if local_doc_vec:
                        raw_cos = _cosine_similarity(local_q_vec, local_doc_vec)
                        vec_sim = _calibrate_vector_similarity(raw_cos, LOCAL_EMBEDDING_MODEL)

                domain_overlap = sorted(q_domains & e_domains)
                if domain_overlap:
                    domain_bonus = 0.16
                elif q_domains and e_domains:
                    # Compatible cross-domain (e.g. real_estate <-> finance)
                    domain_bonus = 0.05
                else:
                    domain_bonus = 0.0

                base_rel = max(vec_sim, lex_sim)
                if vec_sim > 0.0 and lex_sim > 0.0:
                    base_rel = min(1.0, base_rel + 0.15 * min(vec_sim, lex_sim))
                context_relevance = min(1.0, round(base_rel + domain_bonus, 4))

                # P1 #6: Strict relevance gate — allow returning [] when nothing matches!
                is_domain_agnostic = bool(is_craft_card or (q_domains and not e_domains))
                effective_min_rel = max(float(min_relevance), 0.42) if is_domain_agnostic else float(min_relevance)
                if context_relevance < effective_min_rel:
                    continue

                final_priority = compute_final_priority(
                    source_quality=entry["source_quality"],
                    empirical_support=entry["empirical_support"],
                    context_relevance=context_relevance,
                    freshness=entry["freshness"],
                    scope_weight=scope_weight,
                    has_query=True,
                )
            else:
                lex_sim = 0.0
                vec_sim = 0.0
                domain_bonus = 0.0
                context_relevance = 0.0
                domain_overlap = []
                is_domain_agnostic = False
                final_priority = compute_final_priority(
                    source_quality=entry["source_quality"],
                    empirical_support=entry["empirical_support"],
                    context_relevance=0.0,
                    freshness=entry["freshness"],
                    scope_weight=scope_weight,
                    has_query=False,
                )

            entry["context_relevance"] = round(context_relevance, 3)
            entry["relevance_score"] = round(context_relevance, 3)
            entry["semantic_similarity"] = round(vec_sim, 3)
            entry["lexical_similarity"] = round(lex_sim, 3)
            entry["domain_bonus"] = round(domain_bonus, 3)
            entry["final_priority"] = final_priority
            entry["final_score"] = final_priority
            entry["scope"] = scope_tag
            entry["matched_domains"] = domain_overlap
            entry["matched_topic_labels"] = [
                TOPIC_DOMAIN_LABELS_VI.get(d, d) for d in domain_overlap
            ]
            explanation = build_selection_explanation(
                entry,
                query_text=clean_query,
                query_domains=q_domains,
                entry_domains=e_domains,
                matched_domains=domain_overlap,
                lex_sim=lex_sim,
                vec_sim=vec_sim,
                domain_bonus=domain_bonus,
                context_relevance=context_relevance,
                final_priority=final_priority,
                scope=scope_tag,
            )
            entry["selection_explanation"] = explanation
            entry["matched_keywords"] = explanation["matched_keywords"]
            entry["do_not_apply_when"] = explanation["do_not_apply_when"]
            scored.append((final_priority, is_domain_agnostic, entry))

        # Prefer topic-matched entries ahead of domain-agnostic cards of similar score
        scored.sort(key=lambda tup: (0 if not tup[1] else 1, -tup[0]))

        # Diversified top_k selection: keep best rules/domain, winning patterns, and anti-patterns
        # Cap domain-agnostic cards to at most 1 when query has explicit topic domains (prevents
        # 3 unrelated topics from all returning the same generic global craft cards!).
        rules_and_knowledge: list[dict[str, Any]] = []
        winning_patterns: list[dict[str, Any]] = []
        anti_patterns: list[dict[str, Any]] = []
        selected: list[dict[str, Any]] = []

        max_rules = max(2, top_k - 3)
        max_wins = 2
        max_anti = 2
        agnostic_taken = 0

        from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

        for _, is_agnostic, item in scored:
            if len(selected) >= top_k:
                break
            if (
                evaluate_domestic_life_scope(
                    title=str(item.get("title") or ""),
                    body=f"{item.get('content') or ''} {item.get('example_text') or ''}",
                    url=str(item.get("source_url") or ""),
                    stage="hermes_learning",
                ).decision
                != "ALLOW"
            ):
                continue
            if is_agnostic and q_domains:
                if agnostic_taken >= 1:
                    continue
                if not selected and float(item["context_relevance"]) < 0.48:
                    continue
            k = item["kind"]
            added = False
            if k == "anti_pattern":
                if len(anti_patterns) < max_anti:
                    anti_patterns.append(item)
                    selected.append(item)
                    added = True
            elif k in {"hook_pattern", "competitor_insight"}:
                if len(winning_patterns) < max_wins:
                    winning_patterns.append(item)
                    selected.append(item)
                    added = True
            else:
                if len(rules_and_knowledge) < max_rules:
                    rules_and_knowledge.append(item)
                    selected.append(item)
                    added = True
            if added and is_agnostic:
                agnostic_taken += 1

        if record_usage and selected:
            ids = [int(x["id"]) for x in selected]
            with _DB_LOCK, self._connect() as conn:
                conn.executemany(
                    "UPDATE knowledge_entries SET usage_count = usage_count + 1 WHERE id = ?",
                    [(i,) for i in ids],
                )

        return {
            "channel_id": cid,
            "query_domains": sorted(q_domains),
            "cold_start_transfer": cold_start,
            "items": selected,
            "rules_and_knowledge": rules_and_knowledge,
            "winning_patterns": winning_patterns,
            "anti_patterns": anti_patterns,
        }

    # ------------------------------------------------------------------
    # Active Distillation (Documents / Viral Competitor Scripts -> Knowledge)
    # ------------------------------------------------------------------
    def _log_ingest(
        self,
        *,
        channel_id: str,
        source_type: str,
        source_label: str,
        created: int,
        reinforced: int,
        model_used: str,
    ) -> None:
        with _DB_LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_ingest_logs (
                    channel_id, source_type, source_label, entries_created,
                    entries_reinforced, model_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _clean_channel_id(channel_id),
                    source_type,
                    source_label[:160],
                    int(created),
                    int(reinforced),
                    model_used,
                    _utc_now(),
                ),
            )

    def distill_raw_knowledge(
        self,
        *,
        channel_id: str,
        raw_text: str,
        source_type: str = "operator_note",
        source_label: str = "",
        evidence_key: str = "",
        source_url: str = "",
        publisher_name: str = "",
        published_at: str = "",
        evidence_excerpt: str = "",
        related_videos: list[str] | None = None,
        related_experiments: list[str] | None = None,
        verification_method: str = "",
        allow_embedding: bool = False,
        gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
        allow_heuristic_fallback: bool = True,
    ) -> dict[str, Any]:
        """Distill documents, articles, trends, or competitor scripts into reusable storytelling cards."""
        text = str(raw_text or "").strip()
        if len(text) < 20:
            raise ValueError("Nội dung cần nạp quá ngắn (tối thiểu 20 ký tự).")

        cid = _clean_channel_id(channel_id)
        canonical_source = normalize_source(source_type)
        is_competitor = canonical_source == "competitor_video"
        source_desc_map = {
            "competitor_video": "Kịch bản / phân tích video đối thủ viral",
            "publisher_article": "Bài báo chuyên ngành cần rút kỹ thuật kể chuyện & góc khai thác",
            "trend_signal": "Tín hiệu xu hướng đang nóng (Google Trends) cần rút góc bắt trend",
            "operator_note": "Tài liệu / ghi chú biên tập do người vận hành nạp",
            "experiment_result": "Kết quả thử nghiệm A/B đã kiểm chứng",
            "critic_generated": "Phân tích hiệu suất tự học",
        }
        competitor_pattern_rules = (
            "\nQUY TẮC BẢN QUYỀN & CHỈ HỌC PATTERN (P3 #17 — BẮT BUỘC VỚI VIDEO ĐỐI THỦ):\n"
            "- CHỈ trích xuất **cấu trúc hook (`hook_structure`)**, **nhịp kể (`narrative_pacing`)**, "
            "**bố cục (`layout_structure`)** và **kỹ thuật biên tập (`technique`)** ở dạng công thức trừu tượng tái sử dụng được.\n"
            "- TUYỆT ĐỐI CẤM chép nguyên lời thoại dài hoặc chép nguyên caption của đối thủ vào `content` hay `example_text`.\n"
            "- `example_text` (nếu có) chỉ được là công thức khung ngắn gọn ≤ 20 từ hoặc ví dụ viết mới hoàn toàn khác chủ đề.\n"
            if is_competitor
            else ""
        )
        prompt = (
            "Bạn là Đạo diễn Nội dung & Huấn luyện viên Kể Chuyện Video Ngắn (TikTok/Reels/Shorts) chuyên giúp kịch bản "
            "HẤP DẪN, CUỐN NGƯỜI NGHE và GIỮ CHÂN ĐẾN GIÂY CUỐI.\n"
            f"Kênh áp dụng: {cid} ({'Toàn hệ thống' if cid == GLOBAL_CHANNEL_ID else 'Kênh chuyên biệt'}).\n"
            f"Loại nguồn đầu vào: {source_desc_map.get(canonical_source, 'Tài liệu biên tập')}.\n"
            f"Nhãn nguồn: {source_label or 'Nạp thủ công'}.\n\n"
            "NHIỆM VỤ CỐT LÕI (RẤT QUAN TRỌNG):\n"
            "- KHÔNG CHÉP LẠI SỰ KIỆN CỨNG hay tóm tắt 1 tin sự vụ đơn lẻ (TUYỆT ĐỐI CẤM tạo thẻ kiểu 'Ông A 50 tuổi bị...', 'Ngân hàng X nhận giải thưởng...', 'Cách luộc trứng 10 phút...').\n"
            "- Thay vào đó, hãy MỔ XẺ để rút ra **KỸ THUẬT LÀM NỘI DUNG HAY HƠN & THU HÚT NGƯỜI NGHE HƠN** có thể áp dụng cho NHIỀU video tương lai:\n"
            "  1. `hook_pattern`: Công thức mở đầu 2-3 giây đầu đánh trúng tò mò / nghịch lý / lợi ích sát sườn người nghe.\n"
            "  2. `editorial_rule`: Kỹ thuật kể chuyện, nhịp văn nói dễ nghe, cách đặt nút thắt (Open Loop), cách chuyển dữ kiện khô thành tác động trực tiếp tới người xem, cách chốt câu gây thảo luận tự nhiên.\n"
            "  3. `competitor_insight`: Thủ pháp giữ chân người nghe / chuyển cảnh / bố cục / nhịp kể học từ nội dung viral.\n"
            "  4. `domain_knowledge`: CHỈ giữ nguyên lý chuyên môn bền vững hoặc góc nhìn tâm lý khán giả giúp giải thích vấn đề sâu sắc & dễ hiểu hơn (không lưu tin tức 1 ngày).\n"
            "  5. `anti_pattern`: Lỗi diễn đạt khô cứng, mở đầu chậm, văn PR/báo chí làm người nghe lướt đi.\n"
            + competitor_pattern_rules
            + "- Nếu văn bản đầu vào chỉ là tin PR nhạt hoặc sự vụ đơn lẻ không rút được bài học kỹ thuật làm nội dung hay hơn → trả về `{\"entries\": []}`.\n"
            "- Rút tối đa 2 đến 5 thẻ thật sự sắc bén bằng tiếng Việt có dấu chuẩn, kèm `example_text` minh họa ngắn gọn (không chép nguyên văn).\n"
            "- Trả về DUY NHẤT JSON thuần theo mẫu:\n"
            '{"entries": [{"kind": "editorial_rule", "title": "...", "content": "...", "hook_structure": "...", "narrative_pacing": "...", "layout_structure": "...", "technique": "...", "example_text": "...", "tags": ["kể chuyện", "giữ chân"]}]}\n\n'
            f"NỘI DUNG ĐẦU VÀO:\n{text[:8000]}"
        )

        extracted: list[dict[str, Any]] = []
        model_used = "heuristic_distiller"
        warning = ""
        gemini_succeeded = False

        try:
            caller = gemini_fn
            if caller is None:
                from shared.core.self_learning_critic import call_gemini_text_json

                caller = call_gemini_text_json
            raw_json, model_used = caller(prompt)
            gemini_succeeded = True
            items = raw_json.get("entries") if isinstance(raw_json, dict) else []
            if isinstance(items, list):
                for item in items[:6]:
                    if isinstance(item, dict) and (
                        str(item.get("content") or "").strip()
                        or str(item.get("hook_structure") or "").strip()
                        or str(item.get("technique") or "").strip()
                    ):
                        extracted.append(item)
        except Exception as exc:
            if not allow_heuristic_fallback:
                raise RuntimeError(
                    f"Gemini API tạm thời chưa phản hồi ({exc}) — bỏ qua để tránh nạp văn bản thô vào Kho Tri Thức."
                ) from exc
            warning = f"Gemini chưa khả dụng ({exc}) → đã tách tri thức bằng bộ phân tích cấu trúc local."

        if not extracted and not gemini_succeeded and allow_heuristic_fallback:
            model_used = "heuristic_distiller"
            extracted = _heuristic_distill_lines(text, is_competitor=is_competitor)

        saved_entries: list[dict[str, Any]] = []
        created_cnt = 0
        reinforced_cnt = 0
        rejected_copy_cnt = 0
        # P0 #1 & #5: Only operator_note (approved) / experiment_result (validated) enter production;
        # Critic proposals start as `proposed`; harvested articles/trends/competitor videos start as `testing`.
        if canonical_source == "operator_note":
            entry_status = "approved"
        elif canonical_source == "experiment_result":
            entry_status = "validated"
        elif canonical_source == "critic_generated":
            entry_status = "proposed"
        else:
            entry_status = "testing"
        init_conf = 0.82 if canonical_source == "operator_note" else (0.62 if canonical_source == "competitor_video" else 0.64)
        if is_competitor:
            clean_ev_ex = re.sub(r"\s+", " ", str(evidence_excerpt or "")).strip()[:220]
            base_excerpt = clean_ev_ex or (
                f"Pattern biên tập rút từ {source_label or publisher_name or 'video đối thủ'} "
                "(chỉ lưu cấu trúc & kỹ thuật, không lưu lời thoại gốc)."
            )
        else:
            base_excerpt = re.sub(r"\s+", " ", str(evidence_excerpt or "")).strip()[:360] or re.sub(r"\s+", " ", text).strip()[:320]

        from shared.core.quality.originality_guard import sanitize_competitor_pattern_card

        for item in extracted[:6]:
            if is_competitor:
                sanitized = sanitize_competitor_pattern_card(item, raw_competitor_text=text)
                if sanitized is None:
                    rejected_copy_cnt += 1
                    continue
                item = sanitized
            try:
                entry, is_new = self.upsert_entry(
                    channel_id=cid,
                    kind=str(item.get("kind") or ("competitor_insight" if is_competitor else "editorial_rule")),
                    title=str(item.get("title") or ""),
                    content=str(item.get("content") or ""),
                    example_text=str(item.get("example_text") or ""),
                    tags=item.get("tags") if isinstance(item.get("tags"), list) else [],
                    source=canonical_source,
                    confidence=init_conf,
                    status=entry_status,
                    evidence_key=evidence_key,
                    approved_by_operator=(canonical_source == "operator_note"),
                    allow_embedding=allow_embedding,
                    source_url=source_url,
                    publisher_name=publisher_name or source_label,
                    published_at=published_at,
                    evidence_excerpt=base_excerpt,
                    related_videos=related_videos,
                    related_experiments=related_experiments,
                    verification_method=verification_method,
                )
                saved_entries.append(entry)
                if is_new:
                    created_cnt += 1
                else:
                    reinforced_cnt += 1
            except Exception:
                if is_competitor:
                    rejected_copy_cnt += 1
                continue

        self._log_ingest(
            channel_id=cid,
            source_type=canonical_source,
            source_label=source_label or text[:60],
            created=created_cnt,
            reinforced=reinforced_cnt,
            model_used=model_used,
        )
        return {
            "channel_id": cid,
            "source": canonical_source,
            "model_used": model_used,
            "created": created_cnt,
            "reinforced": reinforced_cnt,
            "rejected_copy": rejected_copy_cnt,
            "entries": saved_entries,
            "warning": warning,
        }

    def seed_global_storytelling_craft(self) -> dict[str, int]:
        """Seed curated high-craft storytelling & listener-engagement principles into `_global`."""
        created = 0
        reinforced = 0
        for card in GLOBAL_STORYTELLING_CRAFT_CURRICULUM:
            tags = list(dict.fromkeys([*(card.get("tags") or []), "craft_curriculum"]))
            _, is_new = self.upsert_entry(
                channel_id=GLOBAL_CHANNEL_ID,
                kind=card["kind"],
                title=card["title"],
                content=card["content"],
                example_text=card.get("example_text", ""),
                tags=tags,
                source="operator_note",
                confidence=float(card.get("confidence", 0.86)),
                status="approved",
                evidence_key=f"sync:craft_curriculum:{card['title']}",
                approved_by_operator=True,
                publisher_name="Adsup Editorial Standards",
                evidence_excerpt=str(card.get("example_text") or card["content"])[:260],
                verification_method="curated_editorial_standard",
            )
            if is_new:
                created += 1
            else:
                reinforced += 1
        return {"created": created, "reinforced": reinforced, "total": len(GLOBAL_STORYTELLING_CRAFT_CURRICULUM)}

    # ------------------------------------------------------------------
    # Sync & Backfill from Self-Learning Playbooks
    # ------------------------------------------------------------------
    def sync_playbook(
        self,
        channel_id: str,
        playbook: Mapping[str, Any] | None,
        *,
        source: str = "critic_generated",
        approved: bool = False,
    ) -> dict[str, Any]:
        """Distill a Gemini playbook's rules/hooks/flops into vault memory.

        P0 #1: Unapproved Critic proposals are synced with `status='testing'` (never injected into
        production prompts until operator approves or hypothesis validates).
        P0 #2: Re-syncing the same playbook uses `sync:` evidence keys so it NEVER inflates
        `wins_count` or `confidence`.
        """
        if not isinstance(playbook, Mapping):
            return {"created": 0, "reinforced": 0, "entry_ids": []}
        # Never pollute long-term vault with generic statistical_fallback boilerplate
        if str(playbook.get("model_used") or "").strip() == "statistical_fallback":
            return {"created": 0, "reinforced": 0, "entry_ids": []}

        cid = _clean_channel_id(channel_id)
        clean_source = normalize_source(source)
        # P0 #1: Only explicit operator approval (`approved=True`) can produce `approved` status!
        # Hermes self-sync ALWAYS passes `approved=False` -> status='proposed' (never auto-approved).
        is_approved = bool(approved)
        target_status = "approved" if is_approved else "proposed"
        pb_ver = playbook.get("version") or playbook.get("proposed_version") or "draft"
        sync_ev_key = f"sync:playbook:{cid}:v{pb_ver}"

        created = 0
        reinforced = 0
        entry_ids: list[int] = []
        samples = int(playbook.get("valid_sample_size") or playbook.get("sample_size") or 0)
        base_conf = 0.74 if samples >= 20 else 0.66

        pb_summary = re.sub(r"\s+", " ", str(playbook.get("summary") or "")).strip()[:320]
        pb_created_at = str(playbook.get("created_at") or playbook.get("approved_at") or "")
        pb_rel_videos = [str(h).strip()[:160] for h in (playbook.get("winning_hooks") or [])[:3] if str(h).strip()]
        pb_rel_exps = [f"playbook:{cid}:v{pb_ver}"]
        pb_verif = "operator_review" if is_approved else "unverified_critic_proposal"

        def _add(kind: str, content: str, *, title: str = "", example: str = "", tags: list[str] | None = None) -> None:
            nonlocal created, reinforced
            clean = str(content or "").strip()
            if len(clean) < 10:
                return
            entry, is_new = self.upsert_entry(
                channel_id=cid,
                kind=kind,
                title=title or clean[:72],
                content=clean,
                example_text=example,
                tags=tags or [cid.lower(), kind],
                source=clean_source,
                confidence=base_conf,
                status=target_status,
                evidence_key=sync_ev_key,
                independent_evidence=False,
                approved_by_operator=is_approved,
                publisher_name=f"Hermes Critic ({cid})",
                published_at=pb_created_at,
                evidence_excerpt=pb_summary or example or clean[:220],
                related_videos=pb_rel_videos,
                related_experiments=pb_rel_exps,
                verification_method=pb_verif,
            )
            entry_ids.append(int(entry["id"]))
            if is_new:
                created += 1
            else:
                reinforced += 1

        for rule in (playbook.get("prompt_lessons") or [])[:5]:
            _add("editorial_rule", str(rule), tags=[cid.lower(), "playbook", "rule"])
        for rule in (playbook.get("do_rules") or [])[:5]:
            _add("editorial_rule", str(rule), tags=[cid.lower(), "playbook", "do"])
        for hook in (playbook.get("winning_hooks") or [])[:5]:
            _add(
                "hook_pattern",
                f"Nhịp & góc mở hook đã thắng thật trên kênh {cid}: {hook}",
                title=str(hook)[:72],
                example=str(hook),
                tags=[cid.lower(), "winning_hook"],
            )
        for avoid in (playbook.get("avoid_rules") or [])[:4]:
            _add("anti_pattern", str(avoid), tags=[cid.lower(), "avoid"])
        for flop in (playbook.get("losing_examples") or [])[:4]:
            _add(
                "anti_pattern",
                f"Tránh lặp kiểu mở đầu/chủ đề flop: {flop}",
                title=f"Flop cần né: {str(flop)[:58]}",
                example=str(flop),
                tags=[cid.lower(), "flop_example"],
            )

        if created or reinforced:
            self._log_ingest(
                channel_id=cid,
                source_type=clean_source,
                source_label=f"Playbook v{pb_ver} ({playbook.get('model_used', '')})",
                created=created,
                reinforced=reinforced,
                model_used=str(playbook.get("model_used") or ""),
            )
        return {"created": created, "reinforced": reinforced, "entry_ids": entry_ids}

    def backfill_from_playbooks(
        self,
        playbooks_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Recover all real Gemini-learned lessons across all historical playbook versions."""
        path = Path(playbooks_path) if playbooks_path else (PROJECT_ROOT / "data" / "ai_learning_playbooks.json")
        if not path.is_file():
            return {"channels": 0, "created": 0, "reinforced": 0}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"Không đọc được file playbook: {exc}") from exc

        total_created = 0
        total_reinforced = 0
        per_channel: dict[str, dict[str, int]] = {}
        for cid, state in (data.items() if isinstance(data, dict) else []):
            if not isinstance(state, dict):
                continue
            ch_created = 0
            ch_reinforced = 0
            # Scan active_playbook plus latest 3 real Gemini historical versions
            candidates: list[Mapping[str, Any]] = []
            if isinstance(state.get("active_playbook"), dict):
                candidates.append(state["active_playbook"])
            versions = state.get("versions") or []
            if isinstance(versions, list):
                gemini_versions = [
                    v for v in versions
                    if isinstance(v, dict) and str(v.get("model_used") or "") != "statistical_fallback"
                ]
                candidates.extend(gemini_versions[-3:])

            for pb in candidates:
                out = self.sync_playbook(
                    cid,
                    pb,
                    source="critic_generated",
                    approved=bool(pb.get("approved_at")),
                )
                ch_created += out["created"]
                ch_reinforced += out["reinforced"]

            per_channel[cid] = {"created": ch_created, "reinforced": ch_reinforced}
            total_created += ch_created
            total_reinforced += ch_reinforced

        return {
            "channels": len(per_channel),
            "created": total_created,
            "reinforced": total_reinforced,
            "per_channel": per_channel,
        }
