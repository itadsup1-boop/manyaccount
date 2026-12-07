"""Knowledge Harvester sources/jobs, P3 AI Scout fit, P5 Video Decision Logs, and readiness routes."""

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
# Auto-Knowledge Harvester (URL / RSS / YouTube Subtitles / Google Trends VN)
# ==============================================================================


@router.get("/api/learning/knowledge/sources")
def list_knowledge_sources(
    request: Request,
    channel_id: str = "",
    include_global: bool = True,
    history_limit: int = 20,
):
    """Danh sách nguồn tự học (RSS / Google Trends / URL / YouTube) và lịch sử URL đã học."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    user = get_request_user(request)
    customer_only = user is not None and not is_admin_user(user)
    if channel_id and channel_id != "_global":
        assert_channel_access(user, channel_id)

    harvester = KnowledgeHarvester()
    harvester.ensure_default_sources()
    items = harvester.list_sources(
        channel_id=channel_id or None,
        include_global=False if customer_only else include_global,
    )
    history = harvester.list_harvest_history(
        channel_id=channel_id or None,
        limit=history_limit,
    )
    if customer_only:
        items = [it for it in items if can_access_channel(user, str(it.get("channel_id") or ""))]
        history = [h for h in history if can_access_channel(user, str(h.get("channel_id") or ""))]
    return {"items": items, "history": history}


@router.post("/api/learning/knowledge/sources")
def add_knowledge_source(payload: dict, request: Request):
    """Đăng ký thêm 1 nguồn/đối thủ (TikTok / RSS / Google Trends / URL / YouTube) kèm hồ sơ thị trường P3 #16."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        if channel_id == "_global":
            raise HTTPException(status_code=403, detail="Chỉ Admin mới được thêm nguồn toàn hệ thống (_global).")
        assert_channel_access(user, channel_id)
    url = str(payload.get("url") or "").strip()
    source_type = str(payload.get("source_type") or "").strip()
    label = str(payload.get("label") or "").strip()
    max_items = int(payload.get("max_items_per_run") or 2)
    country = str(payload.get("country") or "VN").strip()
    language = str(payload.get("language") or "vi").strip()
    topic = str(payload.get("topic") or "").strip()
    channel_type = str(payload.get("channel_type") or "").strip()
    priority = int(payload.get("priority") or 3)
    allowlist = payload.get("allowlist")
    blocklist = payload.get("blocklist")
    list_status = str(payload.get("list_status") or "allowed").strip()
    try:
        src, created = KnowledgeHarvester().add_source(
            channel_id=channel_id,
            url=url,
            source_type=source_type,
            label=label,
            max_items_per_run=max_items,
            country=country,
            language=language,
            topic=topic,
            channel_type=channel_type,
            priority=priority,
            allowlist=allowlist,
            blocklist=blocklist,
            list_status=list_status,
        )
        return {"status": "success", "created": created, "source": src}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _assert_harvest_source_access(source_id: int, user: dict | None) -> None:
    if user is None or is_admin_user(user):
        return
    from shared.core.knowledge_harvester import KnowledgeHarvester

    sources = KnowledgeHarvester().list_sources(include_global=True)
    target = next((s for s in sources if int(s.get("id") or 0) == int(source_id)), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy nguồn học #{source_id}.")
    assert_channel_access(user, str(target.get("channel_id") or ""))


@router.patch("/api/learning/knowledge/sources/{source_id}")
def update_knowledge_source(source_id: int, payload: dict, request: Request):
    """Cập nhật hồ sơ đối thủ/nguồn học: quốc gia, ngôn ngữ, chủ đề, loại kênh, ưu tiên, allowlist/blocklist."""
    _assert_harvest_source_access(source_id, get_request_user(request))
    from shared.core.knowledge_harvester import KnowledgeHarvester

    try:
        src = KnowledgeHarvester().update_source(
            source_id,
            label=payload.get("label"),
            country=payload.get("country"),
            language=payload.get("language"),
            topic=payload.get("topic"),
            channel_type=payload.get("channel_type"),
            priority=payload.get("priority"),
            allowlist=payload.get("allowlist"),
            blocklist=payload.get("blocklist"),
            list_status=payload.get("list_status"),
            max_items_per_run=payload.get("max_items_per_run"),
            enabled=payload.get("enabled"),
        )
        return {"status": "success", "source": src}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/knowledge/sources/check-fit")
def check_competitor_source_fit(payload: dict):
    """Kiểm tra trước 1 đối thủ/nội dung có đạt bộ lọc thị trường Việt Nam & ngành kênh hay không (P3 #16)."""
    from shared.core.knowledge_harvester import evaluate_competitor_market_fit

    res = evaluate_competitor_market_fit(
        channel_id=str(payload.get("channel_id") or "_global"),
        url=str(payload.get("url") or ""),
        title=str(payload.get("title") or ""),
        text=str(payload.get("text") or ""),
        source_meta=payload.get("source_meta") if isinstance(payload.get("source_meta"), dict) else payload,
        candidate_meta=payload.get("candidate_meta") if isinstance(payload.get("candidate_meta"), dict) else None,
        check_topic=bool(payload.get("check_topic", True)),
    )
    return {"status": "success", **res}


@router.post("/api/learning/prepublish/check-originality")
def check_prepublish_originality(payload: dict):
    """Kiểm tra độ tương đồng & viết lại hoàn toàn trên JSON đầu ra trước khi xuất bản (P3 #17)."""
    from shared.core.knowledge_vault import DEFAULT_KNOWLEDGE_DB_PATH
    from shared.core.originality_guard import check_prepublish_similarity

    content = payload.get("content") if isinstance(payload.get("content"), dict) else (payload or {})
    source_article_text = str(payload.get("source_article_text") or "").strip()
    competitor_texts = payload.get("competitor_texts")
    comp_list = [str(x) for x in competitor_texts if str(x).strip()] if isinstance(competitor_texts, list) else []
    channel_id = str(payload.get("channel_id") or "").strip()
    use_vault = bool(payload.get("check_vault_competitors", True))

    report = check_prepublish_similarity(
        content,
        source_article_text=source_article_text,
        competitor_texts=comp_list,
        vault_db_path=DEFAULT_KNOWLEDGE_DB_PATH if use_vault else None,
        channel_id=channel_id,
    )
    return {"status": "success", **report.to_dict()}


@router.post("/api/learning/knowledge/sources/seed-defaults")
def seed_default_knowledge_sources():
    """Khôi phục bộ nguồn RSS chuyên ngành & Google Trends VN mặc định cho 6 kênh."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    res = KnowledgeHarvester().seed_default_sources()
    return {"status": "success", **res}


@router.post("/api/learning/knowledge/sources/{source_id}/toggle")
def toggle_knowledge_source(source_id: int, payload: dict, request: Request):
    """Bật/tắt 1 nguồn tự học."""
    _assert_harvest_source_access(source_id, get_request_user(request))
    from shared.core.knowledge_harvester import KnowledgeHarvester

    enabled = bool(payload.get("enabled", True))
    try:
        src = KnowledgeHarvester().toggle_source(source_id, enabled)
        return {"status": "success", "source": src}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/api/learning/knowledge/sources/{source_id}")
def delete_knowledge_source(source_id: int, request: Request):
    """Xóa 1 nguồn tự học."""
    _assert_harvest_source_access(source_id, get_request_user(request))
    from shared.core.knowledge_harvester import KnowledgeHarvester

    deleted = KnowledgeHarvester().delete_source(source_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy nguồn học #{source_id}.")
    return {"status": "success", "deleted_id": source_id}


_HARVEST_JOBS_LOCK = threading.Lock()
_HARVEST_JOBS: dict[str, dict] = {}


def _start_harvest_job(label: str, fn) -> dict:
    import uuid

    job_id = uuid.uuid4().hex[:12]
    now = time.time()
    job_rec = {
        "job_id": job_id,
        "label": label,
        "status": "running",
        "started_at": now,
        "finished_at": None,
        "result": None,
        "error": "",
    }
    with _HARVEST_JOBS_LOCK:
        # Keep at most 40 recent jobs in memory
        if len(_HARVEST_JOBS) > 40:
            oldest_keys = sorted(_HARVEST_JOBS, key=lambda k: _HARVEST_JOBS[k]["started_at"])[:15]
            for k in oldest_keys:
                _HARVEST_JOBS.pop(k, None)
        _HARVEST_JOBS[job_id] = job_rec

    def _runner():
        try:
            res = fn()
            with _HARVEST_JOBS_LOCK:
                _HARVEST_JOBS[job_id]["status"] = "done"
                _HARVEST_JOBS[job_id]["result"] = res
                _HARVEST_JOBS[job_id]["finished_at"] = time.time()
        except Exception as exc:
            with _HARVEST_JOBS_LOCK:
                _HARVEST_JOBS[job_id]["status"] = "error"
                _HARVEST_JOBS[job_id]["error"] = str(exc)
                _HARVEST_JOBS[job_id]["finished_at"] = time.time()

    threading.Thread(target=_runner, daemon=True, name=f"harvest-{job_id}").start()
    return {
        "status": "accepted",
        "job_id": job_id,
        "label": label,
    }


@router.get("/api/learning/knowledge/harvest-jobs/{job_id}")
def get_knowledge_harvest_job(job_id: str):
    """Kiểm tra tiến độ job thu hoạch tri thức chạy nền (tránh timeout Cloudflare HTTP 524)."""
    with _HARVEST_JOBS_LOCK:
        job = _HARVEST_JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ thu hoạch #{job_id}.")
        elapsed = round((job["finished_at"] or time.time()) - job["started_at"], 1)
        return {**job, "elapsed_sec": elapsed}


@router.post("/api/learning/knowledge/sources/{source_id}/run")
def run_single_knowledge_source(source_id: int, request: Request, payload: dict | None = None):
    """Chạy thu hoạch ngay lập tức cho 1 nguồn TikTok / RSS / Google Trends / URL / YouTube."""
    _assert_harvest_source_access(source_id, get_request_user(request))
    from shared.core.knowledge_harvester import KnowledgeHarvester

    background = bool((payload or {}).get("background", False))
    if background:
        return _start_harvest_job(
            f"Nguồn #{source_id}",
            lambda: KnowledgeHarvester().harvest_source(source_id),
        )
    try:
        res = KnowledgeHarvester().harvest_source(source_id)
        return {"status": "success", **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi thu hoạch nguồn: {exc}")


@router.post("/api/learning/knowledge/harvest-url")
def harvest_single_knowledge_url(payload: dict, request: Request):
    """Học tức thì từ link kênh TikTok đối thủ (@theanh28, @beatvn), video TikTok viral, YouTube hoặc bài web."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        if channel_id == "_global":
            raise HTTPException(status_code=403, detail="Chỉ Admin mới được thu hoạch vào _global.")
        assert_channel_access(user, channel_id)
    url = str(payload.get("url") or "").strip()
    source_label = str(payload.get("source_label") or "").strip()
    force = bool(payload.get("force", False))
    background = bool(payload.get("background", False))
    if not url:
        raise HTTPException(status_code=400, detail="Vui lòng nhập đường link hoặc @username TikTok.")
    if background:
        return _start_harvest_job(
            source_label or url,
            lambda: KnowledgeHarvester().harvest_single_url(
                channel_id=channel_id,
                url=url,
                source_label=source_label,
                force=force,
                check_topic=False,
            ),
        )
    try:
        res = KnowledgeHarvester().harvest_single_url(
            channel_id=channel_id,
            url=url,
            source_label=source_label,
            force=force,
            check_topic=False,
        )
        return {"status": "success", **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi cào & học từ link: {exc}")


@router.post("/api/learning/knowledge/harvest-run")
def run_channel_knowledge_harvest(request: Request, payload: dict | None = None):
    """Chạy thu hoạch toàn bộ nguồn đang bật cho 1 kênh (hoặc toàn hệ thống nếu để trống channel_id)."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str((payload or {}).get("channel_id") or "").strip() or None
    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        if not channel_id:
            raise HTTPException(status_code=400, detail="Vui lòng chọn kênh của bạn để thu hoạch.")
        assert_channel_access(user, channel_id)
    background = bool((payload or {}).get("background", False))
    if background:
        return _start_harvest_job(
            channel_id or "Toàn hệ thống",
            lambda: KnowledgeHarvester().harvest_channel(channel_id=channel_id),
        )
    try:
        res = KnowledgeHarvester().harvest_channel(channel_id=channel_id)
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi thu hoạch tự động: {exc}")


# ==============================================================================
# P5 #25: Per-Video Decision Log & End-to-End Lineage Traceability
# ==============================================================================


@router.get("/api/learning/decision-logs")
def list_video_decision_logs(
    request: Request,
    channel_id: str = "",
    experiment_id: str = "",
    outcome_status: str = "",
    q: str = "",
    limit: int = 60,
    auto_sync: bool = False,
):
    """Danh sách nhật ký quyết định cho từng video (bài báo -> prompt/RAG -> kịch bản -> media -> experiment -> kết quả)."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    user = get_request_user(request)
    if channel_id:
        assert_channel_access(user, channel_id)
    store = VideoDecisionLogStore()
    if auto_sync:
        try:
            store.sync_from_ledger_and_analytics(channel_id=channel_id or None, limit=limit)
        except Exception:
            pass
    res = store.list_decisions(
        channel_id=channel_id or None,
        experiment_id=experiment_id or None,
        outcome_status=outcome_status or None,
        query=q,
        limit=limit,
    )
    if user is not None and not is_admin_user(user) and isinstance(res, dict) and isinstance(res.get("items"), list):
        filtered = [
            it for it in res["items"]
            if can_access_channel(user, str((it or {}).get("channel_id") or ""))
        ]
        res = {**res, "items": filtered, "total": len(filtered)}
    return res


@router.post("/api/learning/decision-logs/sync")
def sync_video_decision_logs(request: Request, payload: dict | None = None):
    """Đồng bộ sổ cái sản xuất (Production Ledger), production jobs và số liệu TikTok Analytics vào Nhật Ký Quyết Định."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    user = get_request_user(request)
    body = payload or {}
    channel_id = str(body.get("channel_id") or "").strip() or None
    if user is not None and not is_admin_user(user):
        if not channel_id:
            raise HTTPException(status_code=400, detail="Vui lòng chọn kênh của bạn để đồng bộ.")
        assert_channel_access(user, channel_id)
    limit = max(1, min(300, int(body.get("limit") or 120)))
    try:
        res = VideoDecisionLogStore().sync_from_ledger_and_analytics(
            channel_id=channel_id,
            limit=limit,
        )
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi đồng bộ nhật ký quyết định: {exc}")


@router.get("/api/learning/decision-logs/{decision_id}")
def get_video_decision_log_detail(decision_id: str, request: Request):
    """Mở một video cụ thể và xem toàn bộ lịch sử sản xuất 7 phần (P5 #25)."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    item = VideoDecisionLogStore().get_decision(decision_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy nhật ký quyết định '{decision_id}'.")
    assert_channel_access(get_request_user(request), str(item.get("channel_id") or ""))
    return {"status": "success", "decision": item}


@router.post("/api/learning/decision-logs")
def upsert_video_decision_log(payload: dict, request: Request):
    """Ghi hoặc cập nhật nhật ký quyết định cho một video."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    channel_id = str(payload.get("channel_id") or "").strip()
    if not channel_id:
        raise HTTPException(status_code=400, detail="Thiếu channel_id.")
    assert_channel_access(get_request_user(request), channel_id)
    try:
        item = VideoDecisionLogStore().record_decision(
            channel_id=channel_id,
            decision_id=str(payload.get("decision_id") or ""),
            source_type=str(payload.get("source_type") or "article"),
            content_id=str(payload.get("content_id") or ""),
            production_job_id=str(payload.get("production_job_id") or ""),
            input_article=payload.get("input_article") if isinstance(payload.get("input_article"), dict) else None,
            prompt_model=payload.get("prompt_model") if isinstance(payload.get("prompt_model"), dict) else None,
            rag_knowledge_used=payload.get("rag_knowledge_used") if isinstance(payload.get("rag_knowledge_used"), list) else None,
            selected_hook_and_script=(
                payload.get("selected_hook_and_script")
                if isinstance(payload.get("selected_hook_and_script"), dict)
                else None
            ),
            visual_assets_used=(
                payload.get("visual_assets_used")
                if isinstance(payload.get("visual_assets_used"), dict)
                else None
            ),
            experiment_applied=(
                payload.get("experiment_applied")
                if isinstance(payload.get("experiment_applied"), dict)
                else None
            ),
            post_publish_results=(
                payload.get("post_publish_results")
                if isinstance(payload.get("post_publish_results"), dict)
                else None
            ),
            timeline_event=payload.get("timeline_event") if isinstance(payload.get("timeline_event"), dict) else None,
        )
        return {"status": "success", "decision": item}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/api/learning/decision-logs/{decision_id}/metrics")
def update_video_decision_log_metrics(decision_id: str, payload: dict, request: Request):
    """Cập nhật kết quả thực tế sau khi đăng (views, retention, completion, shares, saves, follows) cho 1 video."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    store = VideoDecisionLogStore()
    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        existing = store.get_decision(decision_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy nhật ký quyết định '{decision_id}'.")
        assert_channel_access(user, str(existing.get("channel_id") or ""))
    try:
        item = store.update_post_publish_metrics(decision_id, payload)
        return {"status": "success", "decision": item}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/api/learning/system-readiness")
def get_learning_system_readiness():
    """Báo cáo kiểm tra 6 tiêu chí chấp nhận cuối cùng của toàn hệ thống."""
    from shared.core.runtime.decision_log import build_system_readiness_report

    return build_system_readiness_report()
