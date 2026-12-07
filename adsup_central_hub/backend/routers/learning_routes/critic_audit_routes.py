"""Self-Learning Critic overview, playbook governance, ChatGPT audit, and prompt optimizer routes."""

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

@router.get("/api/learning/overview")
def get_ai_learning_overview(request: Request):
    from shared.core.metrics_collector import HUB_TO_ANALYTICS_CHANNELS, load_synced_metrics
    from shared.core.self_learning_critic import SelfLearningStore

    user = get_request_user(request)
    synced = load_synced_metrics()
    store = SelfLearningStore()
    playbooks = store.list_channels()
    channels_metrics = synced.get("channels") or {}

    candidate_channels: dict[str, dict] = dict(HUB_TO_ANALYTICS_CHANNELS)
    # Include customer-owned custom channels so they appear in overview
    if user is not None and not is_admin_user(user):
        for ch_id in user.get("owned_channels") or []:
            if ch_id not in candidate_channels:
                candidate_channels[ch_id] = {"username": ch_id, "display_name": ch_id}

    items = []
    for hub_id, meta in candidate_channels.items():
        if not can_access_channel(user, hub_id):
            continue
        cm = channels_metrics.get(hub_id) or {}
        pb = playbooks.get(hub_id) or store.get_channel(hub_id)
        items.append({
            "channel_id": hub_id,
            "username": meta["username"],
            "display_name": cm.get("display_name") or meta["display_name"],
            "followers": cm.get("followers", 0),
            "growth24h_followers": cm.get("growth24h_followers", 0),
            "total_videos": cm.get("total_videos", 0),
            "matched_videos": cm.get("matched_videos", 0),
            "median_views": cm.get("median_views", 0),
            "median_score": cm.get("median_score", 0),
            "best_posting_hours": cm.get("best_posting_hours", []),
            "source_breakdown": cm.get("source_breakdown", []),
            "top_videos": cm.get("top_videos", [])[:5],
            "bottom_videos": cm.get("bottom_videos", [])[:5],
            "synced_at": cm.get("synced_at", ""),
            "mode": pb.get("mode", "semi_auto"),
            "enabled": bool(pb.get("enabled", True)),
            "active_version": pb.get("active_version", 0),
            "active_playbook": pb.get("active_playbook"),
            "pending_playbook": pb.get("pending_playbook"),
            "versions": pb.get("versions", []),
            "last_rollback": pb.get("last_rollback"),
        })

    return {
        "synced_at": synced.get("synced_at", ""),
        "analytics_base_url": synced.get("analytics_base_url", ""),
        "errors": synced.get("errors", []),
        "channels": items,
    }


@router.post("/api/learning/sync")
def sync_ai_learning_metrics(payload: dict | None = None):
    from shared.core.metrics_collector import sync_all_channels_metrics

    timeframe = str((payload or {}).get("timeframe") or "month").strip()
    if timeframe not in {"day", "month", "quarter", "year", "all"}:
        timeframe = "month"
    try:
        res = sync_all_channels_metrics(timeframe=timeframe)
        return {
            "status": "success",
            "synced_at": res.get("synced_at"),
            "channel_count": len(res.get("channels", {})),
            "errors": res.get("errors", []),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi đồng bộ số liệu: {exc}")


@router.post("/api/learning/channel/{channel_id}/run-critic")
def run_ai_learning_critic(channel_id: str, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.self_learning_critic import run_critic_for_channel

    try:
        result = run_critic_for_channel(channel_id)
        return {"status": "success", **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi chạy AI tự học: {exc}")


@router.post("/api/learning/run-all")
def run_ai_learning_critic_all():
    from shared.core.metrics_collector import HUB_TO_ANALYTICS_CHANNELS, sync_all_channels_metrics
    from shared.core.self_learning_critic import run_critic_for_channel

    sync_res = sync_all_channels_metrics()
    results = []
    errors = list(sync_res.get("errors") or [])
    for idx, cid in enumerate(HUB_TO_ANALYTICS_CHANNELS):
        if idx > 0:
            time.sleep(3)
        try:
            out = run_critic_for_channel(cid, auto_sync_if_missing=False)
            results.append({"channel_id": cid, "status": "ok", "warning": out.get("warning", "")})
        except Exception as exc:
            errors.append(f"{cid}: {exc}")
            results.append({"channel_id": cid, "status": "error", "error": str(exc)})
    return {"status": "success", "results": results, "errors": errors}


@router.post("/api/learning/channel/{channel_id}/approve")
def approve_ai_learning_playbook(channel_id: str, request: Request, payload: dict | None = None):
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.self_learning_critic import SelfLearningStore

    edited = (payload or {}).get("prompt_lessons")
    if edited is not None and not isinstance(edited, list):
        raise HTTPException(status_code=400, detail="prompt_lessons phải là danh sách chuỗi.")
    try:
        state = SelfLearningStore().approve_pending(channel_id, edited_prompt_lessons=edited)
        return {"status": "success", "state": state}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/channel/{channel_id}/reject")
def reject_ai_learning_playbook(channel_id: str, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.self_learning_critic import SelfLearningStore

    state = SelfLearningStore().reject_pending(channel_id)
    return {"status": "success", "state": state}


@router.post("/api/learning/channel/{channel_id}/rollback")
def rollback_ai_learning_playbook(channel_id: str, request: Request, payload: dict | None = None):
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.self_learning_critic import SelfLearningStore

    target_version = (payload or {}).get("version")
    try:
        state = SelfLearningStore().rollback(
            channel_id,
            target_version=int(target_version) if target_version is not None else None,
        )
        return {"status": "success", "state": state}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/channel/{channel_id}/mode")
def set_ai_learning_mode(channel_id: str, payload: dict, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.self_learning_critic import SelfLearningStore

    mode = str(payload.get("mode") or "").strip().lower()
    try:
        state = SelfLearningStore().set_mode(channel_id, mode)
        return {"status": "success", "state": state}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/channel/{channel_id}/toggle")
def toggle_ai_learning_enabled(channel_id: str, payload: dict, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.self_learning_critic import SelfLearningStore

    enabled = bool(payload.get("enabled", True))
    state = SelfLearningStore().set_enabled(channel_id, enabled)
    return {"status": "success", "state": state}


@router.get("/api/learning/chatgpt-audit")
def get_chatgpt_audit(channel_id: str = "", limit: int = 30):
    """Kiểm tra log ChatGPT gần nhất: tỷ lệ JSON hợp lệ, đã bơm Playbook chưa & điểm tuân thủ."""
    from shared.core.prompt_audit_optimizer import audit_chatgpt_logs

    return audit_chatgpt_logs(PROJECT_ROOT, channel_id=channel_id or None, limit=limit)


@router.get("/api/learning/chatgpt-audit/detail/{filename}")
def get_chatgpt_audit_detail(filename: str):
    """Xem chi tiết Prompt gửi đi và JSON trả về của một lượt chạy ChatGPT."""
    from shared.core.prompt_audit_optimizer import get_chatgpt_log_detail

    detail = get_chatgpt_log_detail(PROJECT_ROOT, filename)
    if detail is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy file log ChatGPT.")
    return detail


@router.get("/api/learning/prompt-optimizer/{channel_id}")
def get_prompt_optimizer_state(channel_id: str, request: Request):
    """Lấy trạng thái Chỉ đạo Prompt tối ưu (đang chạy, bản Diff chờ duyệt, lịch sử rollback)."""
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    return PromptDirectiveStore().get_channel(channel_id)


@router.post("/api/learning/prompt-optimizer/{channel_id}/propose")
def propose_channel_prompt_optimization(channel_id: str, request: Request):
    """AI (Gemini) đề xuất tối ưu vùng văn phong nội dung cho 1 kênh — khóa cứng cấu trúc JSON."""
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.prompt_audit_optimizer import propose_prompt_optimization

    try:
        state = propose_prompt_optimization(PROJECT_ROOT, channel_id)
        return {"status": "success", "state": state}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/prompt-optimizer/{channel_id}/approve")
def approve_channel_prompt_optimization(channel_id: str, request: Request):
    """Duyệt áp dụng đề xuất tối ưu Prompt (đã qua bộ lọc khóa JSON)."""
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    try:
        state = PromptDirectiveStore().approve_proposal(channel_id)
        return {"status": "success", "state": state}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/prompt-optimizer/{channel_id}/reject")
def reject_channel_prompt_optimization(channel_id: str, request: Request):
    """Từ chối đề xuất tối ưu Prompt đang chờ duyệt."""
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    state = PromptDirectiveStore().reject_proposal(channel_id)
    return {"status": "success", "state": state}


@router.post("/api/learning/prompt-optimizer/{channel_id}/rollback")
def rollback_channel_prompt_optimization(channel_id: str, request: Request):
    """Khôi phục Chỉ đạo Prompt về phiên bản trước đó chỉ bằng 1 click."""
    assert_channel_access(get_request_user(request), channel_id)
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    state = PromptDirectiveStore().rollback(channel_id)
    return {"status": "success", "state": state}

