"""Knowledge Brain Map graph construction mixin."""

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

class KnowledgeVaultGraphMixin:
    def build_knowledge_graph(
        self,
        *,
        include_archived: bool = False,
        channel_labels: Mapping[str, str] | None = None,
        max_cross_bridges: int = 36,
    ) -> dict[str, Any]:
        """Build full node-edge graph + coverage heatmap matrix for the Brain Map visualization."""
        status_clause = "" if include_archived else "WHERE status != 'archived'"
        with _DB_LOCK, self._connect() as conn:
            entry_rows = conn.execute(
                f"SELECT * FROM knowledge_entries {status_clause} ORDER BY confidence DESC, usage_count DESC, id DESC"
            ).fetchall()
            hyp_rows = conn.execute(
                "SELECT channel_id, status, COUNT(*) AS cnt FROM learning_hypotheses GROUP BY channel_id, status"
            ).fetchall()
            source_counts: dict[str, int] = {}
            try:
                src_rows = conn.execute(
                    "SELECT channel_id, COUNT(*) AS cnt FROM knowledge_sources WHERE enabled = 1 GROUP BY channel_id"
                ).fetchall()
                source_counts = {str(r["channel_id"]): int(r["cnt"]) for r in src_rows}
            except Exception:
                source_counts = {}

        entries = [self._row_to_entry(r) for r in entry_rows]

        # Build canonical channel order: _global + configured channels + any extra channels in DB
        labels_map: dict[str, str] = {GLOBAL_CHANNEL_ID: "Toàn hệ thống"}
        if channel_labels:
            for cid, label in channel_labels.items():
                clean = _clean_channel_id(cid)
                if clean:
                    labels_map[clean] = str(label or clean)
        else:
            try:
                from shared.core.metrics_collector import HUB_TO_ANALYTICS_CHANNELS

                for cid, meta in HUB_TO_ANALYTICS_CHANNELS.items():
                    labels_map[cid] = str(meta.get("display_name") or cid)
            except Exception:
                pass

        for e in entries:
            cid = e["channel_id"]
            if cid not in labels_map:
                if cid == COMPETITOR_STAGING_CHANNEL_ID:
                    labels_map[cid] = "Quan sát đối thủ (Chờ kiểm chứng)"
                else:
                    labels_map[cid] = cid

        hyp_by_ch: dict[str, dict[str, int]] = {}
        for r in hyp_rows:
            cid = str(r["channel_id"])
            bucket = hyp_by_ch.setdefault(cid, {"active": 0, "validated": 0, "rejected": 0})
            st = str(r["status"])
            if st == "collecting_data":
                bucket["active"] += int(r["cnt"])
            elif st in bucket:
                bucket[st] += int(r["cnt"])

        # Group entries by channel
        entries_by_ch: dict[str, list[dict[str, Any]]] = {cid: [] for cid in labels_map}
        for e in entries:
            entries_by_ch.setdefault(e["channel_id"], []).append(e)

        # Coverage Heatmap rows
        heatmap: list[dict[str, Any]] = []
        for cid, display_name in labels_map.items():
            ch_entries = entries_by_ch.get(cid) or []
            kind_counts = {k: 0 for k in VALID_KINDS}
            stage_counts_ch = {k: 0 for k in VALID_VERIFICATION_STAGES}
            conf_sum = 0.0
            usage_sum = 0
            for e in ch_entries:
                k = e["kind"]
                if k in kind_counts:
                    kind_counts[k] += 1
                st_k = str(e.get("verification_stage") or "observation")
                if st_k in stage_counts_ch:
                    stage_counts_ch[st_k] += 1
                conf_sum += float(e["confidence"])
                usage_sum += int(e["usage_count"])
            avg_conf = round(conf_sum / len(ch_entries), 3) if ch_entries else 0.0
            heatmap.append(
                {
                    "channel_id": cid,
                    "display_name": display_name,
                    "total": len(ch_entries),
                    "avg_confidence": avg_conf,
                    "verified_count": stage_counts_ch["verified"],
                    "by_verification_stage": stage_counts_ch,
                    "total_usage": usage_sum,
                    "sources_count": source_counts.get(cid, 0),
                    "counts": kind_counts,
                    "hypotheses": hyp_by_ch.get(cid, {"active": 0, "validated": 0, "rejected": 0}),
                }
            )

        # Graph Nodes & Edges
        generic_tags = {
            "playbook",
            "rule",
            "do",
            "avoid",
            "winning_hook",
            "flop_example",
            "editorial_rule",
            "hook_pattern",
            "anti_pattern",
            "domain_knowledge",
            "competitor_insight",
            "năm",
            "ngày",
            "tháng",
            "người",
            "việc",
            "nhiều",
            "chiếc",
            "cách",
            "điều",
            "hội",
            "ban",
            "dân",
            "nhà",
            "nước",
            "mới",
            "cũ",
            "lớn",
            "nhỏ",
            "thiếu",
            "tướng",
            "nguyễn",
            "trần",
            "phạm",
            "hoàng",
            "với",
            "trong",
            "được",
            "không",
            "theo",
            "những",
            "trước",
            "thành",
            "phần",
        }
        generic_tags.update(cid.lower() for cid in labels_map)

        def _is_meaningful_tag(raw_tag: Any) -> str:
            t = re.sub(r"\s+", " ", str(raw_tag or "")).strip().lower()
            if not t or t in generic_tags:
                return ""
            if re.fullmatch(r"[\d.,%+-]+", t):
                return ""
            if " " not in t and len(t) < 4:
                return ""
            return t

        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []

        global_entries = entries_by_ch.get(GLOBAL_CHANNEL_ID) or []
        nodes.append(
            {
                "id": f"hub:{GLOBAL_CHANNEL_ID}",
                "type": "core",
                "channel_id": GLOBAL_CHANNEL_ID,
                "label": "Não AI Toàn Hệ Thống",
                "count": len(global_entries),
                "avg_confidence": round(
                    sum(e["confidence"] for e in global_entries) / len(global_entries), 3
                )
                if global_entries
                else 0.0,
            }
        )

        # Channel nodes + Topic cluster nodes + Entry nodes
        channel_ids_non_global = [cid for cid in labels_map if cid != GLOBAL_CHANNEL_ID]
        for cid in channel_ids_non_global:
            ch_entries = entries_by_ch.get(cid) or []
            ch_node_id = f"ch:{cid}"
            avg_conf = (
                round(sum(e["confidence"] for e in ch_entries) / len(ch_entries), 3)
                if ch_entries
                else 0.0
            )
            nodes.append(
                {
                    "id": ch_node_id,
                    "type": "channel",
                    "channel_id": cid,
                    "label": labels_map[cid],
                    "count": len(ch_entries),
                    "avg_confidence": avg_conf,
                    "sources_count": source_counts.get(cid, 0),
                }
            )
            edges.append(
                {
                    "source": f"hub:{GLOBAL_CHANNEL_ID}",
                    "target": ch_node_id,
                    "kind": "core_channel",
                    "weight": 1.0,
                }
            )

        # Create up to 6 meaningful topic clusters per channel (tags appearing >= 2 times)
        entry_primary_topic: dict[int, str] = {}
        for cid in labels_map:
            ch_entries = entries_by_ch.get(cid) or []
            parent_id = f"hub:{GLOBAL_CHANNEL_ID}" if cid == GLOBAL_CHANNEL_ID else f"ch:{cid}"
            tag_freq: dict[str, int] = {}
            for e in ch_entries:
                for raw_tag in e.get("tags") or []:
                    t = _is_meaningful_tag(raw_tag)
                    if t:
                        tag_freq[t] = tag_freq.get(t, 0) + 1
            top_tags = [
                (t, cnt)
                for t, cnt in sorted(tag_freq.items(), key=lambda kv: (-kv[1], kv[0]))
                if cnt >= 2
            ][:6]
            top_tag_set = {t for t, _ in top_tags}
            for tag, cnt in top_tags:
                tag_node_id = f"tag:{cid}:{tag}"
                nodes.append(
                    {
                        "id": tag_node_id,
                        "type": "topic",
                        "channel_id": cid,
                        "label": f"#{tag}",
                        "tag": tag,
                        "count": cnt,
                    }
                )
                edges.append(
                    {
                        "source": parent_id,
                        "target": tag_node_id,
                        "kind": "channel_topic",
                        "weight": min(1.0, 0.35 + cnt * 0.08),
                    }
                )

            for e in ch_entries:
                e_node_id = f"entry:{e['id']}"
                matched_tag = next(
                    (
                        _is_meaningful_tag(t)
                        for t in (e.get("tags") or [])
                        if _is_meaningful_tag(t) in top_tag_set
                    ),
                    "",
                )
                if matched_tag:
                    entry_primary_topic[e["id"]] = f"tag:{cid}:{matched_tag}"
                nodes.append(
                    {
                        "id": e_node_id,
                        "type": "entry",
                        "entry_id": e["id"],
                        "channel_id": cid,
                        "kind": e["kind"],
                        "label": e["title"][:44],
                        "title": e["title"],
                        "content": e["content"],
                        "example_text": e["example_text"],
                        "tags": e["tags"],
                        "source": e["source"],
                        "confidence": e["confidence"],
                        "source_quality": e["source_quality"],
                        "empirical_support": e["empirical_support"],
                        "freshness": e["freshness"],
                        "final_priority": e["final_priority"],
                        "verification_stage": e["verification_stage"],
                        "verification_label": e["verification_label"],
                        "is_experiment_verified": e["is_experiment_verified"],
                        "operator_approved": e["operator_approved"],
                        "has_ab_evidence": e["has_ab_evidence"],
                        "source_url": e["source_url"],
                        "publisher_name": e["publisher_name"],
                        "related_experiments": e["related_experiments"],
                        "related_videos": e["related_videos"],
                        "do_not_apply_when": e["do_not_apply_when"],
                        "wins_count": e["wins_count"],
                        "losses_count": e["losses_count"],
                        "usage_count": e["usage_count"],
                        "status": e["status"],
                        "updated_at": e["updated_at"],
                    }
                )
                edges.append(
                    {
                        "source": entry_primary_topic.get(e["id"], parent_id),
                        "target": e_node_id,
                        "kind": "belongs_to",
                        "weight": round(0.4 + 0.6 * float(e["confidence"]), 3),
                    }
                )

        # Cross-channel semantic/tag bridges between high-confidence entries across different channels
        bridge_candidates: list[tuple[float, str, str, str]] = []
        top_pool = [e for e in entries if float(e["confidence"]) >= 0.65][:120]
        meaningful_tag_sets: dict[int, set[str]] = {
            e["id"]: {
                str(t).strip().lower()
                for t in (e.get("tags") or [])
                if len(str(t).strip()) >= 3 and str(t).strip().lower() not in generic_tags
            }
            for e in top_pool
        }
        for i in range(len(top_pool)):
            a = top_pool[i]
            tags_a = meaningful_tag_sets[a["id"]]
            for j in range(i + 1, len(top_pool)):
                b = top_pool[j]
                if a["channel_id"] == b["channel_id"]:
                    continue
                shared_tags = tags_a & meaningful_tag_sets[b["id"]]
                if shared_tags:
                    score = 0.55 + min(0.35, len(shared_tags) * 0.15)
                    bridge_candidates.append(
                        (score, f"entry:{a['id']}", f"entry:{b['id']}", next(iter(shared_tags)))
                    )
                else:
                    sim = _lexical_similarity(a["content"], b["content"])
                    if sim >= 0.36:
                        bridge_candidates.append((sim, f"entry:{a['id']}", f"entry:{b['id']}", "ngữ nghĩa"))

        bridge_candidates.sort(key=lambda item: item[0], reverse=True)
        used_degree: dict[str, int] = {}
        cross_bridges = 0
        for score, src_id, dst_id, reason in bridge_candidates:
            if cross_bridges >= max_cross_bridges:
                break
            if used_degree.get(src_id, 0) >= 2 or used_degree.get(dst_id, 0) >= 2:
                continue
            edges.append(
                {
                    "source": src_id,
                    "target": dst_id,
                    "kind": "cross_bridge",
                    "weight": round(score, 3),
                    "label": reason,
                }
            )
            used_degree[src_id] = used_degree.get(src_id, 0) + 1
            used_degree[dst_id] = used_degree.get(dst_id, 0) + 1
            cross_bridges += 1

        avg_all_conf = (
            round(sum(e["confidence"] for e in entries) / len(entries), 3) if entries else 0.0
        )
        stage_counts = {k: 0 for k in VALID_VERIFICATION_STAGES}
        for e in entries:
            st_key = str(e.get("verification_stage") or "observation")
            if st_key in stage_counts:
                stage_counts[st_key] += 1
        return {
            "summary": {
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "total_entries": len(entries),
                "total_channels": len(channel_ids_non_global),
                "avg_confidence": avg_all_conf,
                "total_verified": stage_counts["verified"],
                "by_verification_stage": stage_counts,
                "cross_bridges": cross_bridges,
            },
            "heatmap": heatmap,
            "nodes": nodes,
            "edges": edges,
        }
