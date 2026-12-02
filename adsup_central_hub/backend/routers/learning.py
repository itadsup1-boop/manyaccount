"""AI Self-Learning, Prompt Optimizer, ChatGPT Audit, and AI Provider/Browser routes."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from fastapi import APIRouter, HTTPException

from adsup_central_hub.backend.core.deps import PROJECT_ROOT, supabase_client

router = APIRouter(tags=["learning-ai"])

_daily_learning_thread_started = False


def start_daily_self_learning_scheduler():
    global _daily_learning_thread_started
    if _daily_learning_thread_started:
        return
    if str(os.environ.get("AUTO_DAILY_LEARNING", "on")).strip().lower() in {"0", "false", "off", "no"}:
        return
    _daily_learning_thread_started = True
    interval_hours = max(4.0, float(os.environ.get("LEARNING_CYCLE_HOURS", "12") or "12"))

    def _loop():
        time.sleep(90)
        from shared.core.metrics_collector import DEFAULT_SYNCED_METRICS_PATH
        from shared.core.self_learning_critic import run_daily_learning_cycle

        while True:
            try:
                snap_path = Path(DEFAULT_SYNCED_METRICS_PATH)
                age_hours = (
                    (time.time() - snap_path.stat().st_mtime) / 3600.0
                    if snap_path.is_file()
                    else 999.0
                )
                if age_hours >= interval_hours:
                    print(f"🧠 [AUTO-LEARNING] Dữ liệu đã cũ {age_hours:.1f}h → bắt đầu vòng tự học 6 kênh...")
                    summary = run_daily_learning_cycle(force_sync=True, auto_approve=False)
                    print(f"✅ [AUTO-LEARNING] Hoàn tất vòng tự học: {len(summary.get('channels', {}))} kênh.")
            except Exception as err:
                print(f"⚠️ [AUTO-LEARNING] Lỗi vòng tự học định kỳ: {err}")
            time.sleep(3600)

    threading.Thread(target=_loop, daemon=True, name="adsup-daily-self-learning").start()


@router.post("/api/chatgpt/chrome")
def open_shared_chatgpt_chrome():
    import subprocess
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    script = os.path.join(project_root, "apps", "creator_facebook", "chatgpt_automator.py")
    if os.path.exists(script):
        subprocess.Popen([python_exe, script, "login"], cwd=os.path.dirname(script))
    return {"status": "success"}


@router.post("/api/chatgpt/chrome/{tiktok_id}")
def open_chatgpt_chrome_for_tiktok(tiktok_id: str):
    import subprocess
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    script = os.path.join(project_root, "apps", "creator_facebook", "chatgpt_automator.py")
    if os.path.exists(script):
        subprocess.Popen([python_exe, script, "login", tiktok_id], cwd=os.path.dirname(script))
    return {"status": "success"}


@router.post("/api/gemini/chrome")
def open_shared_gemini_chrome():
    import subprocess
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    script = os.path.join(project_root, "apps", "creator_facebook", "gemini_automator.py")
    if os.path.exists(script):
        subprocess.Popen([python_exe, script, "login"], cwd=os.path.dirname(script))
    return {"status": "success"}


@router.post("/api/gemini/chrome/{tiktok_id}")
def open_gemini_chrome_for_tiktok(tiktok_id: str):
    import subprocess
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    script = os.path.join(project_root, "apps", "creator_facebook", "gemini_automator.py")
    if os.path.exists(script):
        subprocess.Popen([python_exe, script, "login", tiktok_id], cwd=os.path.dirname(script))
    return {"status": "success"}


@router.get("/api/ai/provider")
def get_ai_provider():
    from shared.core.ai_provider_factory import get_configured_ai_provider
    return {"provider": get_configured_ai_provider()}


@router.post("/api/ai/provider")
def set_ai_provider(payload: dict):
    from shared.core.ai_provider_factory import save_configured_ai_provider
    raw_provider = str(payload.get("provider", "chatgpt")).strip().lower()
    saved_provider = save_configured_ai_provider(raw_provider)
    return {"status": "success", "provider": saved_provider}


@router.post("/api/chatgpt/clone-profiles")
def clone_shared_chatgpt_profiles():
    import re
    import shutil

    if not supabase_client:
        return {"error": "Supabase not initialized"}

    project_root = PROJECT_ROOT
    base_dir = os.path.join(project_root, "data", "chrome_profiles", "chatgpt")
    source_dir = os.path.join(base_dir, "chrome_chatgpt")
    if not os.path.exists(source_dir):
        return {"error": "Chưa có profile ChatGPT chung. Hãy bấm 'Mở ChatGPT chung' và đăng nhập trước."}

    transient_items = {
        "SingletonLock", "SingletonCookie", "SingletonSocket", "DevToolsActivePort",
        "Crashpad", "Cache", "Code Cache", "GPUCache", "ShaderCache",
        "GrShaderCache", "GraphiteDawnCache", "DawnGraphiteCache", "DawnWebGPUCache",
    }

    def sanitize_profile_id(profile_id):
        return re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(profile_id or "").replace("@", "").strip()).strip("_")

    def ignore_transient(_dir, names):
        return {name for name in names if name in transient_items}

    def remove_locks(profile_dir):
        for lock_name in ["SingletonLock", "SingletonCookie", "SingletonSocket", "DevToolsActivePort"]:
            lock_file = os.path.join(profile_dir, lock_name)
            if os.path.lexists(lock_file):
                try:
                    os.remove(lock_file)
                except Exception:
                    pass

    try:
        accounts = supabase_client.table("accounts").select("tiktok_id").execute().data or []
        cloned = []
        for account in accounts:
            clean_id = sanitize_profile_id(account.get("tiktok_id"))
            if not clean_id:
                continue
            target_dir = os.path.join(base_dir, f"chrome_chatgpt_{clean_id}")
            if os.path.abspath(target_dir) == os.path.abspath(source_dir):
                continue
            if os.path.exists(target_dir):
                shutil.rmtree(target_dir, ignore_errors=True)
            shutil.copytree(source_dir, target_dir, ignore=ignore_transient)
            remove_locks(target_dir)
            cloned.append(clean_id)
        return {"status": "success", "cloned": cloned, "total": len(cloned)}
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/gemini/clone-profiles")
def clone_shared_gemini_profiles():
    return {"status": "success", "message": "Hệ thống đã tự động dùng 1 Profile duy nhất (chrome_gemini) cho tất cả các kênh để bảo vệ phiên đăng nhập."}


@router.get("/api/learning/overview")
def get_ai_learning_overview():
    from shared.core.metrics_collector import HUB_TO_ANALYTICS_CHANNELS, load_synced_metrics
    from shared.core.self_learning_critic import SelfLearningStore

    synced = load_synced_metrics()
    store = SelfLearningStore()
    playbooks = store.list_channels()
    channels_metrics = synced.get("channels") or {}

    items = []
    for hub_id, meta in HUB_TO_ANALYTICS_CHANNELS.items():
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
def run_ai_learning_critic(channel_id: str):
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
def approve_ai_learning_playbook(channel_id: str, payload: dict | None = None):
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
def reject_ai_learning_playbook(channel_id: str):
    from shared.core.self_learning_critic import SelfLearningStore

    state = SelfLearningStore().reject_pending(channel_id)
    return {"status": "success", "state": state}


@router.post("/api/learning/channel/{channel_id}/rollback")
def rollback_ai_learning_playbook(channel_id: str, payload: dict | None = None):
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
def set_ai_learning_mode(channel_id: str, payload: dict):
    from shared.core.self_learning_critic import SelfLearningStore

    mode = str(payload.get("mode") or "").strip().lower()
    try:
        state = SelfLearningStore().set_mode(channel_id, mode)
        return {"status": "success", "state": state}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/channel/{channel_id}/toggle")
def toggle_ai_learning_enabled(channel_id: str, payload: dict):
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
def get_prompt_optimizer_state(channel_id: str):
    """Lấy trạng thái Chỉ đạo Prompt tối ưu (đang chạy, bản Diff chờ duyệt, lịch sử rollback)."""
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    return PromptDirectiveStore().get_channel(channel_id)


@router.post("/api/learning/prompt-optimizer/{channel_id}/propose")
def propose_channel_prompt_optimization(channel_id: str):
    """AI (Gemini) đề xuất tối ưu vùng văn phong nội dung cho 1 kênh — khóa cứng cấu trúc JSON."""
    from shared.core.prompt_audit_optimizer import propose_prompt_optimization

    try:
        state = propose_prompt_optimization(PROJECT_ROOT, channel_id)
        return {"status": "success", "state": state}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/prompt-optimizer/{channel_id}/approve")
def approve_channel_prompt_optimization(channel_id: str):
    """Duyệt áp dụng đề xuất tối ưu Prompt (đã qua bộ lọc khóa JSON)."""
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    try:
        state = PromptDirectiveStore().approve_proposal(channel_id)
        return {"status": "success", "state": state}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/prompt-optimizer/{channel_id}/reject")
def reject_channel_prompt_optimization(channel_id: str):
    """Từ chối đề xuất tối ưu Prompt đang chờ duyệt."""
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    state = PromptDirectiveStore().reject_proposal(channel_id)
    return {"status": "success", "state": state}


@router.post("/api/learning/prompt-optimizer/{channel_id}/rollback")
def rollback_channel_prompt_optimization(channel_id: str):
    """Khôi phục Chỉ đạo Prompt về phiên bản trước đó chỉ bằng 1 click."""
    from shared.core.prompt_audit_optimizer import PromptDirectiveStore

    state = PromptDirectiveStore().rollback(channel_id)
    return {"status": "success", "state": state}
