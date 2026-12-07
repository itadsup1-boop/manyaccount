"""Knowledge Vault CRUD, RAG search, embedding backfill, distillation, and graph routes."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request

from adsup_central_hub.backend.core.auth_service import (
    assert_channel_access,
    can_access_channel,
    get_request_user,
    is_admin_user,
)
from adsup_central_hub.backend.core.deps import PROJECT_ROOT, supabase_client

router = APIRouter(tags=["learning-ai"])

# ==============================================================================
# Long-Term Knowledge Vault (RAG), Active Distillation & Hypothesis Verification
# ==============================================================================


@router.get("/api/learning/knowledge")
def list_learning_knowledge(
    request: Request,
    channel_id: str = "",
    kind: str = "",
    source: str = "",
    status: str = "",
    q: str = "",
    include_global: bool = True,
    limit: int = 120,
):
    """Danh sách thẻ tri thức dài hạn + thống kê tổng quan Kho Tri Thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    user = get_request_user(request)
    customer_only = user is not None and not is_admin_user(user)
    if channel_id and channel_id != "_global":
        assert_channel_access(user, channel_id)

    vault = KnowledgeVault()
    items = vault.list_entries(
        channel_id=channel_id or None,
        kind=kind or None,
        source=source or None,
        status=status or None,
        query=q,
        include_global=False if customer_only else include_global,
        limit=limit,
    )
    if customer_only:
        items = [it for it in items if can_access_channel(user, str(it.get("channel_id") or ""))]
        stats = {
            "total": len(items),
            "active": sum(1 for it in items if it.get("status") == "active"),
            "archived": sum(1 for it in items if it.get("status") == "archived"),
        }
    else:
        stats = vault.get_stats(channel_id=channel_id or None)
    return {"items": items, "stats": stats}


@router.get("/api/learning/knowledge/graph")
def get_learning_knowledge_graph(request: Request, include_archived: bool = False):
    """Trả về toàn bộ dữ liệu Bản Đồ Não AI (nodes, edges, cross-channel bridges) & Ma Trận Phủ (heatmap)."""
    from shared.core.knowledge_vault import KnowledgeVault

    user = get_request_user(request)
    graph = KnowledgeVault().build_knowledge_graph(include_archived=include_archived)
    if user is not None and not is_admin_user(user) and isinstance(graph, dict):
        nodes = [
            n for n in (graph.get("nodes") or [])
            if can_access_channel(user, str((n or {}).get("channel_id") or ""))
        ]
        node_ids = {n.get("id") for n in nodes}
        edges = [
            e for e in (graph.get("edges") or [])
            if e.get("source") in node_ids and e.get("target") in node_ids
        ]
        graph = {**graph, "nodes": nodes, "edges": edges}
    return graph


@router.post("/api/learning/knowledge")
def create_or_reinforce_knowledge(payload: dict, request: Request):
    """Thêm 1 thẻ tri thức thủ công (hoặc củng cố thẻ trùng ý đã có)."""
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        if channel_id == "_global":
            raise HTTPException(status_code=403, detail="Chỉ Admin mới được thêm tri thức toàn hệ thống (_global).")
        assert_channel_access(user, channel_id)
    kind = str(payload.get("kind") or "editorial_rule").strip()
    content = str(payload.get("content") or "").strip()
    title = str(payload.get("title") or "").strip()
    example_text = str(payload.get("example_text") or "").strip()
    raw_tags = payload.get("tags")
    if isinstance(raw_tags, str):
        tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    elif isinstance(raw_tags, list):
        tags = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        tags = []
    source = str(payload.get("source") or "operator_note").strip()
    confidence = payload.get("confidence")
    source_url = str(payload.get("source_url") or "").strip()
    publisher_name = str(payload.get("publisher_name") or "").strip()
    published_at = str(payload.get("published_at") or "").strip()
    evidence_excerpt = str(payload.get("evidence_excerpt") or "").strip()
    verification_method = str(payload.get("verification_method") or "").strip()
    raw_rel_videos = payload.get("related_videos")
    related_videos = [str(v).strip() for v in raw_rel_videos if str(v).strip()] if isinstance(raw_rel_videos, list) else []
    raw_rel_exps = payload.get("related_experiments")
    related_experiments = [str(v).strip() for v in raw_rel_exps if str(v).strip()] if isinstance(raw_rel_exps, list) else []
    try:
        entry, created = KnowledgeVault().upsert_entry(
            channel_id=channel_id,
            kind=kind,
            content=content,
            title=title,
            example_text=example_text,
            tags=tags,
            source=source,
            confidence=float(confidence) if confidence is not None else None,
            source_url=source_url,
            publisher_name=publisher_name,
            published_at=published_at,
            evidence_excerpt=evidence_excerpt,
            related_videos=related_videos,
            related_experiments=related_experiments,
            verification_method=verification_method,
            allow_embedding=True,
        )
        return {"status": "success", "created": created, "entry": entry}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _assert_vault_entry_access(entry_id: int, user: dict | None) -> None:
    if user is None or is_admin_user(user):
        return
    from shared.core.knowledge_vault import KnowledgeVault

    entries = KnowledgeVault().list_entries(include_global=True, limit=2000)
    target = next((e for e in entries if int(e.get("id") or 0) == int(entry_id)), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tri thức #{entry_id}.")
    assert_channel_access(user, str(target.get("channel_id") or ""))


@router.patch("/api/learning/knowledge/{entry_id}")
def update_learning_knowledge(entry_id: int, payload: dict, request: Request):
    """Chỉnh sửa 1 thẻ tri thức và tự động tạo lại embedding ngữ nghĩa."""
    _assert_vault_entry_access(entry_id, get_request_user(request))
    from shared.core.knowledge_vault import KnowledgeVault

    raw_tags = payload.get("tags")
    if isinstance(raw_tags, str):
        tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    elif isinstance(raw_tags, list):
        tags = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        tags = None
    try:
        entry = KnowledgeVault().update_entry(
            entry_id,
            title=payload.get("title"),
            content=payload.get("content"),
            example_text=payload.get("example_text"),
            tags=tags,
            kind=payload.get("kind"),
            source_url=payload.get("source_url"),
            publisher_name=payload.get("publisher_name"),
            published_at=payload.get("published_at"),
            evidence_excerpt=payload.get("evidence_excerpt"),
            related_videos=payload.get("related_videos") if isinstance(payload.get("related_videos"), list) else None,
            related_experiments=payload.get("related_experiments") if isinstance(payload.get("related_experiments"), list) else None,
            verification_method=payload.get("verification_method"),
            allow_embedding=True,
        )
        return {"status": "success", "entry": entry}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/knowledge/embeddings/backfill")
def backfill_learning_embeddings(payload: dict | None = None):
    """Tạo bù (backfill) và retry toàn bộ embedding ngữ nghĩa cho kho tri thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    body = payload or {}
    only_active = bool(body.get("only_active", False))
    force = bool(body.get("force", False))
    try:
        res = KnowledgeVault().backfill_embeddings(
            only_active=only_active,
            retry_failed=True,
            force=force,
            allow_network=True,
            allow_local_fallback=True,
        )
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi backfill embedding: {exc}")


@router.post("/api/learning/knowledge/distill")
def distill_learning_knowledge(payload: dict, request: Request):
    """Nạp tài liệu dài hoặc kịch bản đối thủ viral để AI tự bóc tách thành các thẻ tri thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        if channel_id == "_global":
            raise HTTPException(status_code=403, detail="Chỉ Admin mới được nạp tri thức toàn hệ thống (_global).")
        assert_channel_access(user, channel_id)
    raw_text = str(payload.get("raw_text") or "").strip()
    source_type = str(payload.get("source_type") or "operator_note").strip()
    source_label = str(payload.get("source_label") or "").strip()
    source_url = str(payload.get("source_url") or "").strip()
    publisher_name = str(payload.get("publisher_name") or "").strip()
    try:
        res = KnowledgeVault().distill_raw_knowledge(
            channel_id=channel_id,
            raw_text=raw_text,
            source_type=source_type,
            source_label=source_label,
            source_url=source_url,
            publisher_name=publisher_name,
            allow_embedding=True,
        )
        return {"status": "success", **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi bóc tách tri thức: {exc}")


@router.post("/api/learning/knowledge/backfill")
def backfill_learning_knowledge():
    """Khôi phục và nạp toàn bộ bài học Gemini thật từ lịch sử ai_learning_playbooks.json."""
    from shared.core.knowledge_vault import KnowledgeVault

    try:
        res = KnowledgeVault().backfill_from_playbooks()
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi backfill Kho Tri Thức: {exc}")


@router.post("/api/learning/knowledge/seed-craft")
def seed_global_craft_curriculum():
    """Nạp bộ 12 kỹ thuật kể chuyện, tâm lý người nghe & giữ chân cốt lõi vào Toàn hệ thống (_global)."""
    from shared.core.knowledge_vault import KnowledgeVault

    try:
        res = KnowledgeVault().seed_global_storytelling_craft()
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi nạp bộ kỹ thuật kể chuyện: {exc}")


@router.post("/api/learning/knowledge/cleanup-junk")
def cleanup_junk_knowledge():
    """Chuyển các thẻ thử nghiệm / dữ liệu rác sang trạng thái archived (không xóa vĩnh viễn)."""
    from shared.core.knowledge_vault import KnowledgeVault

    try:
        res = KnowledgeVault().archive_test_and_junk_entries()
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi dọn kho tri thức: {exc}")


@router.post("/api/learning/knowledge/search")
def search_learning_knowledge_rag(payload: dict, request: Request):
    """Kiểm thử truy hồi RAG ngữ cảnh cho 1 tiêu đề / nội dung tin sắp làm."""
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        assert_channel_access(user, channel_id)
    query_text = str(payload.get("query_text") or "").strip()
    top_k = max(1, min(12, int(payload.get("top_k") or 6)))
    result = KnowledgeVault().retrieve_relevant(
        channel_id,
        query_text=query_text,
        top_k=top_k,
        record_usage=False,
    )
    return {"status": "success", **result}


@router.post("/api/learning/knowledge/{entry_id}/feedback")
def feedback_learning_knowledge(entry_id: int, payload: dict, request: Request):
    """Tăng/giảm độ tin cậy hoặc lưu trữ/khôi phục 1 thẻ tri thức."""
    _assert_vault_entry_access(entry_id, get_request_user(request))
    from shared.core.knowledge_vault import KnowledgeVault

    action = str(payload.get("action") or "").strip().lower()
    try:
        entry = KnowledgeVault().apply_feedback(entry_id, action)
        return {"status": "success", "entry": entry}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/api/learning/knowledge/{entry_id}")
def delete_learning_knowledge(entry_id: int, request: Request):
    """Xóa vĩnh viễn 1 thẻ tri thức khỏi Kho Tri Thức."""
    _assert_vault_entry_access(entry_id, get_request_user(request))
    from shared.core.knowledge_vault import KnowledgeVault

    deleted = KnowledgeVault().delete_entry(entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tri thức #{entry_id}.")
    return {"status": "success", "deleted_id": entry_id}

