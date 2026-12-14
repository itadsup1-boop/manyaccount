"""Dashboard performance, pipeline errors, workflow map, and production stats routes."""

from __future__ import annotations

import json
import os
from fastapi import APIRouter, HTTPException, Query, Request

from adsup_central_hub.backend.core.auth_service import (
    allowed_channels_for_user,
    assert_channel_access,
    get_request_user,
    is_admin_user,
)
from adsup_central_hub.backend.core.deps import (
    PERFORMANCE_DB_PATH,
    PROJECT_ROOT,
    QUALITY_LOG_PATH,
)
from adsup_central_hub.backend.core.process_manager import (
    running_process_count,
    running_process_count_for_prefix,
)
from shared.core.performance_dashboard import (
    dashboard_compat_stats,
    load_performance_dashboard,
)

router = APIRouter(tags=["dashboard"])


def _load_dashboard(**filters):
    try:
        return load_performance_dashboard(
            db_path=PERFORMANCE_DB_PATH,
            quality_log_path=QUALITY_LOG_PATH,
            **filters,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/api/dashboard/performance")
def get_dashboard_performance(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    channel_id: str = "",
    measurement_window: str = "",
    min_samples: int = Query(default=30, ge=1, le=1000),
):
    user = get_request_user(request)
    if channel_id:
        assert_channel_access(user, channel_id)
    allowed = allowed_channels_for_user(user)
    return _load_dashboard(
        start_date=start_date,
        end_date=end_date,
        channel_id=channel_id,
        measurement_window=measurement_window,
        min_samples=min_samples,
        allowed_channels=allowed,
    )


@router.get("/api/dashboard/pipeline-errors")
def get_dashboard_pipeline_errors(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    channel_id: str = "",
):
    user = get_request_user(request)
    if channel_id:
        assert_channel_access(user, channel_id)
    allowed = allowed_channels_for_user(user)
    dashboard = _load_dashboard(
        start_date=start_date,
        end_date=end_date,
        channel_id=channel_id,
        allowed_channels=allowed,
    )
    return {
        "generated_at": dashboard["generated_at"],
        "filters": dashboard["filters"],
        "pipeline": dashboard["pipeline"],
    }


@router.get("/api/dashboard/stats")
def get_dashboard_stats(request: Request):
    user = get_request_user(request)
    allowed = allowed_channels_for_user(user)
    dashboard = _load_dashboard(allowed_channels=allowed)
    if user is None or is_admin_user(user):
        active_tools = running_process_count()
    else:
        active_tools = running_process_count_for_prefix(f"user:{user['username']}:")
    return dashboard_compat_stats(
        dashboard,
        active_tools=active_tools,
    )


@router.get("/api/workflow/live-stats")
def get_workflow_live_stats():
    """Trả về số liệu live thực tế để hiển thị trực tiếp lên các node của sơ đồ luồng (n8n view)."""
    from shared.core.metrics_collector import load_synced_metrics
    from shared.core.production_ledger import load_production_ledger
    from shared.core.self_learning_critic import SelfLearningStore
    from shared.core.hermes_bridge import inspect_failures

    synced = load_synced_metrics()
    channels_map = synced.get("channels") or {}
    total_analytics_videos = sum(int(c.get("total_videos", 0) or 0) for c in channels_map.values())

    store = SelfLearningStore()
    playbooks = store.list_channels()
    active_playbooks = sum(1 for s in playbooks.values() if s.get("active_playbook") and s.get("enabled"))
    pending_playbooks = sum(1 for s in playbooks.values() if s.get("pending_playbook"))

    data_dir = os.path.join(PROJECT_ROOT, "data")
    story_vec_count = 0
    video_vec_count = 0
    try:
        sf_path = os.path.join(data_dir, "story_fingerprints.json")
        if os.path.exists(sf_path):
            with open(sf_path, "r", encoding="utf-8") as f:
                story_vec_count = len(json.load(f) or [])
    except Exception:
        pass
    try:
        vv_path = os.path.join(data_dir, "video_vectors.json")
        if os.path.exists(vv_path):
            with open(vv_path, "r", encoding="utf-8") as f:
                video_vec_count = len(json.load(f) or [])
    except Exception:
        pass

    ledger_count = len(load_production_ledger())
    failures_3d = inspect_failures(days=3, limit=5)

    return {
        "total_channels": len(playbooks),
        "analytics_videos": total_analytics_videos,
        "analytics_synced_at": synced.get("synced_at", ""),
        "active_playbooks": active_playbooks,
        "pending_playbooks": pending_playbooks,
        "story_vectors": story_vec_count,
        "video_vectors": video_vec_count,
        "ledger_items": ledger_count,
        "issues_3d": failures_3d.get("total_issues", 0),
        "top_issue": (failures_3d.get("top_reasons") or [{}])[0].get("reason", ""),
        "hermes_installed": os.path.exists("/home/giang-adsup/.local/bin/hermes"),
    }


@router.get("/api/stats/production")
def get_production_stats(request: Request, force: bool = False):
    """Thống kê sản lượng realtime (Hôm nay & Toàn thời gian) theo từng kênh và từng nguồn."""
    from shared.core.production_stats import get_live_production_stats

    user = get_request_user(request)
    allowed = allowed_channels_for_user(user)
    return get_live_production_stats(PROJECT_ROOT, force=force, allowed_channels=allowed)


@router.get("/api/stats/hermes-prompt-impact")
def get_hermes_prompt_impact_stats(
    request: Request,
    mode: str = Query(default="last_content_change"),
    window: str = Query(default="3d"),
    channel_id: str = Query(default=""),
    overrides: str = Query(default=""),
):
    """So sánh sản lượng & hiệu quả video trước và sau khi Hermes tự học đổi Prompt."""
    from shared.core.hermes_prompt_impact import get_hermes_prompt_impact

    user = get_request_user(request)
    if channel_id:
        assert_channel_access(user, channel_id)
    allowed = allowed_channels_for_user(user)

    channel_change_ids: dict[str, str] = {}
    if overrides:
        # Format: "Adsupnews=playbook:v7:20261203T040554Z,showbiz124h=..."
        for chunk in overrides.split(","):
            if "=" not in chunk:
                continue
            ch_part, cid_part = chunk.split("=", 1)
            ch_part = ch_part.strip()
            cid_part = cid_part.strip()
            if ch_part and cid_part:
                channel_change_ids[ch_part] = cid_part

    return get_hermes_prompt_impact(
        PROJECT_ROOT,
        mode=mode,
        window=window,
        channel_id=channel_id,
        channel_change_ids=channel_change_ids,
        allowed_channels=allowed,
    )
