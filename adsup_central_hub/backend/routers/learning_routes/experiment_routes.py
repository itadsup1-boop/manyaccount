"""A/B Experiments and Hypothesis verification routes (P2 #10-#14)."""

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

@router.get("/api/learning/experiments")
def list_learning_experiments(request: Request, channel_id: str = ""):
    """Danh sách thử nghiệm A/B đơn biến từ Experiment Manager kèm tiến độ mẫu thật."""
    import os
    from shared.core.experiment_manager import (
        DEFAULT_EXPERIMENTS_PATH,
        EXPERIMENT_VARIABLES,
        MIN_SAMPLE_PER_ARM,
        PRIMARY_METRICS,
        ExperimentManager,
        evaluate_experiment,
    )
    from shared.services.performance_store import DEFAULT_PERFORMANCE_DB, PerformanceStore

    user = get_request_user(request)
    if channel_id:
        assert_channel_access(user, channel_id)

    manager = ExperimentManager(DEFAULT_EXPERIMENTS_PATH)
    items = manager.list()
    if channel_id:
        clean_cid = channel_id.strip().lstrip("@").lower()
        items = [it for it in items if str(it.get("channel_id") or "").lower() == clean_cid]
    if user is not None and not is_admin_user(user):
        items = [
            it for it in items
            if can_access_channel(user, str(it.get("channel_id") or ""))
        ]

    records: list[dict] = []
    if os.path.exists(DEFAULT_PERFORMANCE_DB):
        try:
            with PerformanceStore(DEFAULT_PERFORMANCE_DB) as store:
                records = store.list_measurements(channel_id=channel_id or "", limit=50_000)
        except Exception:
            records = []

    enriched = []
    for exp in items:
        try:
            ev = evaluate_experiment(exp, records)
            enriched.append({**exp, "evaluation": ev})
        except Exception:
            enriched.append({**exp, "evaluation": None})

    return {
        "items": enriched,
        "allowed_variables": {
            k: (sorted(v["values"]) if "values" in v else v)
            for k, v in EXPERIMENT_VARIABLES.items()
        },
        "primary_metrics": sorted(PRIMARY_METRICS),
        "min_sample_per_arm": MIN_SAMPLE_PER_ARM,
    }


@router.post("/api/learning/experiments/validate")
def validate_learning_experiment(payload: dict):
    """Kiểm tra thiết kế thử nghiệm A/B (cảnh báo ngay nếu thay đổi nhiều biến hoặc dùng lượt xem làm chỉ số chính)."""
    from shared.core.experiment_manager import validate_experiment_design

    return validate_experiment_design(payload or {})


@router.post("/api/learning/experiments")
def create_or_update_learning_experiment(payload: dict, request: Request):
    """Tạo hoặc cập nhật thử nghiệm A/B đơn biến trong Experiment Manager (P2 #10, #11, #12, #14)."""
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH, ExperimentManager
    from shared.core.knowledge_vault import KnowledgeVault

    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        ch = str((payload or {}).get("channel_id") or "").strip()
        assert_channel_access(user, ch)

    try:
        exp = ExperimentManager(DEFAULT_EXPERIMENTS_PATH).upsert(payload or {})
        hyp_id = exp.get("hypothesis_id")
        if hyp_id is not None:
            try:
                KnowledgeVault().link_hypothesis_experiment(
                    int(hyp_id),
                    exp["experiment_id"],
                    experiments_path=DEFAULT_EXPERIMENTS_PATH,
                )
            except ValueError:
                pass
        return {"status": "success", "experiment": exp}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/api/learning/hypotheses")
def list_learning_hypotheses(request: Request, channel_id: str = "", status: str = "", limit: int = 60):
    """Danh sách giả thuyết biên tập đang theo dõi và kết quả kiểm chứng."""
    from shared.core.knowledge_vault import KnowledgeVault

    user = get_request_user(request)
    if channel_id:
        assert_channel_access(user, channel_id)
    items = KnowledgeVault().list_hypotheses(
        channel_id=channel_id or None,
        status=status or None,
        limit=limit,
    )
    if user is not None and not is_admin_user(user):
        items = [
            it for it in items
            if can_access_channel(user, str(it.get("channel_id") or ""))
        ]
    return {"items": items}


@router.post("/api/learning/hypotheses")
def create_learning_hypothesis(payload: dict, request: Request):
    """Tạo mới 1 giả thuyết gắn với chỉ số chất lượng chính & Experiment đơn biến (P2 #10-#14)."""
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "").strip()
    if not channel_id:
        raise HTTPException(status_code=400, detail="Cần chọn channel_id cho giả thuyết.")
    assert_channel_access(get_request_user(request), channel_id)
    hypothesis = str(payload.get("hypothesis") or "").strip()
    target_metric = str(
        payload.get("primary_metric") or payload.get("target_metric") or "median_watch_percentage"
    ).strip()
    min_wait_hours = int(payload.get("min_wait_hours") or 48)
    raw_linked = payload.get("linked_entry_id")
    if raw_linked is None:
        raw_linked = payload.get("knowledge_id")
    linked_entry_id = int(raw_linked) if raw_linked not in (None, "") else None
    raw_baseline = payload.get("baseline_value")
    baseline_value = float(raw_baseline) if raw_baseline not in (None, "") else None
    experiment_id = str(payload.get("experiment_id") or "").strip()
    tested_variable = str(payload.get("tested_variable") or payload.get("variable") or "").strip()
    story_type = str(payload.get("story_type") or "").strip()
    control_value = payload.get("control_value")
    treatment_value = payload.get("treatment_value")
    changed_variables = payload.get("changed_variables")
    extra_changes = payload.get("extra_changes")
    auto_create_experiment = bool(payload.get("auto_create_experiment", False))
    experiment_status = str(payload.get("experiment_status") or "draft").strip() or "draft"
    min_sample_per_arm = int(payload.get("min_sample_per_arm") or 30)

    try:
        item = KnowledgeVault().create_hypothesis(
            channel_id=channel_id,
            hypothesis=hypothesis,
            target_metric=target_metric,
            baseline_value=baseline_value,
            linked_entry_id=linked_entry_id,
            experiment_id=experiment_id,
            tested_variable=tested_variable,
            story_type=story_type,
            control_value=control_value,
            treatment_value=treatment_value,
            changed_variables=changed_variables if isinstance(changed_variables, list) else None,
            extra_changes=extra_changes if isinstance(extra_changes, dict) else None,
            auto_create_experiment=auto_create_experiment,
            experiment_status=experiment_status,
            experiments_path=DEFAULT_EXPERIMENTS_PATH,
            min_sample_per_arm=min_sample_per_arm,
            min_wait_hours=min_wait_hours,
        )
        return {"status": "success", "hypothesis": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/hypotheses/{hypothesis_id}/link-experiment")
def link_learning_hypothesis_experiment(hypothesis_id: int, payload: dict, request: Request):
    """Liên kết 1 giả thuyết hiện có với 1 Experiment đơn biến trong Experiment Manager."""
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH
    from shared.core.knowledge_vault import KnowledgeVault

    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        hyps = KnowledgeVault().list_hypotheses(limit=500)
        target = next((h for h in hyps if int(h.get("id") or 0) == int(hypothesis_id)), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy giả thuyết #{hypothesis_id}.")
        assert_channel_access(user, str(target.get("channel_id") or ""))

    exp_id = str((payload or {}).get("experiment_id") or "").strip()
    try:
        item = KnowledgeVault().link_hypothesis_experiment(
            hypothesis_id,
            exp_id,
            experiments_path=DEFAULT_EXPERIMENTS_PATH,
        )
        return {"status": "success", "hypothesis": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/hypotheses/evaluate")
def evaluate_learning_hypotheses(request: Request, payload: dict | None = None):
    """Cập nhật báo cáo tạm thời / kiểm chứng giả thuyết từ dữ liệu video Experiment Manager (P2 #10-#14).

    `force=True` CHỈ cập nhật báo cáo tạm thời, TUYỆT ĐỐI không xác nhận/bác bỏ khi thiếu mẫu (<30/nhánh).
    """
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH
    from shared.core.knowledge_vault import KnowledgeVault
    from shared.core.metrics_collector import load_synced_metrics
    from shared.services.performance_store import DEFAULT_PERFORMANCE_DB

    user = get_request_user(request)
    force = bool((payload or {}).get("force", False))
    synced = load_synced_metrics()
    channels_metrics = synced.get("channels") or {}
    if user is not None and not is_admin_user(user):
        channels_metrics = {
            cid: data for cid, data in channels_metrics.items() if can_access_channel(user, cid)
        }
    res = KnowledgeVault().evaluate_hypotheses(
        channels_metrics,
        experiments_path=DEFAULT_EXPERIMENTS_PATH,
        performance_db_path=DEFAULT_PERFORMANCE_DB,
        force_evaluate=force,
    )
    return {"status": "success", **res}

