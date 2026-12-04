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
                    summary = run_daily_learning_cycle(force_sync=True, auto_approve=True)
                    print(f"✅ [AUTO-LEARNING] Hoàn tất vòng tự học: {len(summary.get('channels', {}))} kênh.")
            except Exception as err:
                print(f"⚠️ [AUTO-LEARNING] Lỗi vòng tự học định kỳ: {err}")
            time.sleep(3600)

    threading.Thread(target=_loop, daemon=True, name="adsup-daily-self-learning").start()

    if str(os.environ.get("AUTO_DAILY_KNOWLEDGE_HARVEST", "on")).strip().lower() not in {"0", "false", "off", "no"}:
        harvest_interval_hours = max(6.0, float(os.environ.get("KNOWLEDGE_HARVEST_HOURS", "24") or "24"))

        def _harvest_loop():
            time.sleep(150)
            from shared.core.knowledge_harvester import KnowledgeHarvester

            stamp_path = Path(PROJECT_ROOT) / "data" / "knowledge_harvest_last_run.txt"
            while True:
                try:
                    age_hours = (
                        (time.time() - stamp_path.stat().st_mtime) / 3600.0
                        if stamp_path.is_file()
                        else 999.0
                    )
                    if age_hours >= harvest_interval_hours:
                        print(f"📚 [AUTO-HARVEST] Bắt đầu thu hoạch tri thức RSS & Google Trends VN (sau {age_hours:.1f}h)...")
                        res = KnowledgeHarvester().harvest_channel(channel_id=None)
                        stamp_path.parent.mkdir(parents=True, exist_ok=True)
                        stamp_path.write_text(str(res.get("ran_at") or ""), encoding="utf-8")
                        print(
                            f"✅ [AUTO-HARVEST] Hoàn tất: {res.get('sources_ran', 0)} nguồn, "
                            f"+{res.get('created', 0)} thẻ mới, củng cố {res.get('reinforced', 0)} thẻ."
                        )
                except Exception as err:
                    print(f"⚠️ [AUTO-HARVEST] Lỗi thu hoạch tri thức định kỳ: {err}")
                time.sleep(3600)

        threading.Thread(target=_harvest_loop, daemon=True, name="adsup-daily-knowledge-harvest").start()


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
            "mode": pb.get("mode", "full_auto"),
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


# ==============================================================================
# Long-Term Knowledge Vault (RAG), Active Distillation & Hypothesis Verification
# ==============================================================================


@router.get("/api/learning/knowledge")
def list_learning_knowledge(
    channel_id: str = "",
    kind: str = "",
    status: str = "",
    q: str = "",
    include_global: bool = True,
    limit: int = 120,
):
    """Danh sách thẻ tri thức dài hạn + thống kê tổng quan Kho Tri Thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    vault = KnowledgeVault()
    items = vault.list_entries(
        channel_id=channel_id or None,
        kind=kind or None,
        status=status or None,
        query=q,
        include_global=include_global,
        limit=limit,
    )
    stats = vault.get_stats(channel_id=channel_id or None)
    return {"items": items, "stats": stats}


@router.get("/api/learning/knowledge/graph")
def get_learning_knowledge_graph(include_archived: bool = False):
    """Trả về toàn bộ dữ liệu Bản Đồ Não AI (nodes, edges, cross-channel bridges) & Ma Trận Phủ (heatmap)."""
    from shared.core.knowledge_vault import KnowledgeVault

    return KnowledgeVault().build_knowledge_graph(include_archived=include_archived)


@router.post("/api/learning/knowledge")
def create_or_reinforce_knowledge(payload: dict):
    """Thêm 1 thẻ tri thức thủ công (hoặc củng cố thẻ trùng ý đã có)."""
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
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
        )
        return {"status": "success", "created": created, "entry": entry}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/knowledge/distill")
def distill_learning_knowledge(payload: dict):
    """Nạp tài liệu dài hoặc kịch bản đối thủ viral để AI tự bóc tách thành các thẻ tri thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    raw_text = str(payload.get("raw_text") or "").strip()
    source_type = str(payload.get("source_type") or "document").strip()
    source_label = str(payload.get("source_label") or "").strip()
    try:
        res = KnowledgeVault().distill_raw_knowledge(
            channel_id=channel_id,
            raw_text=raw_text,
            source_type=source_type,
            source_label=source_label,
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


@router.post("/api/learning/knowledge/search")
def search_learning_knowledge_rag(payload: dict):
    """Kiểm thử truy hồi RAG ngữ cảnh cho 1 tiêu đề / nội dung tin sắp làm."""
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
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
def feedback_learning_knowledge(entry_id: int, payload: dict):
    """Tăng/giảm độ tin cậy hoặc lưu trữ/khôi phục 1 thẻ tri thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    action = str(payload.get("action") or "").strip().lower()
    try:
        entry = KnowledgeVault().apply_feedback(entry_id, action)
        return {"status": "success", "entry": entry}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/api/learning/knowledge/{entry_id}")
def delete_learning_knowledge(entry_id: int):
    """Xóa vĩnh viễn 1 thẻ tri thức khỏi Kho Tri Thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    deleted = KnowledgeVault().delete_entry(entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tri thức #{entry_id}.")
    return {"status": "success", "deleted_id": entry_id}


@router.get("/api/learning/hypotheses")
def list_learning_hypotheses(channel_id: str = "", status: str = "", limit: int = 60):
    """Danh sách giả thuyết biên tập đang theo dõi và kết quả kiểm chứng."""
    from shared.core.knowledge_vault import KnowledgeVault

    items = KnowledgeVault().list_hypotheses(
        channel_id=channel_id or None,
        status=status or None,
        limit=limit,
    )
    return {"items": items}


@router.post("/api/learning/hypotheses")
def create_learning_hypothesis(payload: dict):
    """Tạo mới 1 giả thuyết biên tập gắn với mốc baseline hiệu suất hiện tại của kênh."""
    from shared.core.knowledge_vault import KnowledgeVault
    from shared.core.metrics_collector import load_synced_metrics

    channel_id = str(payload.get("channel_id") or "").strip()
    if not channel_id:
        raise HTTPException(status_code=400, detail="Cần chọn channel_id cho giả thuyết.")
    hypothesis = str(payload.get("hypothesis") or "").strip()
    target_metric = str(payload.get("target_metric") or "median_views").strip()
    min_wait_hours = int(payload.get("min_wait_hours") or 48)
    linked_entry_id = payload.get("linked_entry_id")

    baseline_value = payload.get("baseline_value")
    if baseline_value is None:
        synced = load_synced_metrics()
        ch_metrics = (synced.get("channels") or {}).get(channel_id) or {}
        baseline_value = float(ch_metrics.get(target_metric, 0.0) or 0.0)
    try:
        item = KnowledgeVault().create_hypothesis(
            channel_id=channel_id,
            hypothesis=hypothesis,
            target_metric=target_metric,
            baseline_value=float(baseline_value or 0.0),
            linked_entry_id=int(linked_entry_id) if linked_entry_id is not None else None,
            min_wait_hours=min_wait_hours,
        )
        return {"status": "success", "hypothesis": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/hypotheses/evaluate")
def evaluate_learning_hypotheses(payload: dict | None = None):
    """Đối chiếu giả thuyết đang chạy với số liệu Analytics mới nhất để xác nhận hoặc bác bỏ."""
    from shared.core.knowledge_vault import KnowledgeVault
    from shared.core.metrics_collector import load_synced_metrics

    force = bool((payload or {}).get("force", False))
    synced = load_synced_metrics()
    channels_metrics = synced.get("channels") or {}
    res = KnowledgeVault().evaluate_hypotheses(channels_metrics, force_evaluate=force)
    return {"status": "success", **res}


# ==============================================================================
# Auto-Knowledge Harvester (URL / RSS / YouTube Subtitles / Google Trends VN)
# ==============================================================================


@router.get("/api/learning/knowledge/sources")
def list_knowledge_sources(channel_id: str = "", include_global: bool = True, history_limit: int = 20):
    """Danh sách nguồn tự học (RSS / Google Trends / URL / YouTube) và lịch sử URL đã học."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    harvester = KnowledgeHarvester()
    harvester.ensure_default_sources()
    items = harvester.list_sources(
        channel_id=channel_id or None,
        include_global=include_global,
    )
    history = harvester.list_harvest_history(
        channel_id=channel_id or None,
        limit=history_limit,
    )
    return {"items": items, "history": history}


@router.post("/api/learning/knowledge/sources")
def add_knowledge_source(payload: dict):
    """Đăng ký thêm 1 nguồn RSS / Google Trends / URL / YouTube tự động thu hoạch."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    url = str(payload.get("url") or "").strip()
    source_type = str(payload.get("source_type") or "").strip()
    label = str(payload.get("label") or "").strip()
    max_items = int(payload.get("max_items_per_run") or 2)
    try:
        src, created = KnowledgeHarvester().add_source(
            channel_id=channel_id,
            url=url,
            source_type=source_type,
            label=label,
            max_items_per_run=max_items,
        )
        return {"status": "success", "created": created, "source": src}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/knowledge/sources/seed-defaults")
def seed_default_knowledge_sources():
    """Khôi phục bộ nguồn RSS chuyên ngành & Google Trends VN mặc định cho 6 kênh."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    res = KnowledgeHarvester().seed_default_sources()
    return {"status": "success", **res}


@router.post("/api/learning/knowledge/sources/{source_id}/toggle")
def toggle_knowledge_source(source_id: int, payload: dict):
    """Bật/tắt 1 nguồn tự học."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    enabled = bool(payload.get("enabled", True))
    try:
        src = KnowledgeHarvester().toggle_source(source_id, enabled)
        return {"status": "success", "source": src}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/api/learning/knowledge/sources/{source_id}")
def delete_knowledge_source(source_id: int):
    """Xóa 1 nguồn tự học."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    deleted = KnowledgeHarvester().delete_source(source_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy nguồn học #{source_id}.")
    return {"status": "success", "deleted_id": source_id}


@router.post("/api/learning/knowledge/sources/{source_id}/run")
def run_single_knowledge_source(source_id: int):
    """Chạy thu hoạch ngay lập tức cho 1 nguồn RSS / Google Trends / URL / YouTube."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    try:
        res = KnowledgeHarvester().harvest_source(source_id)
        return {"status": "success", **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi thu hoạch nguồn: {exc}")


@router.post("/api/learning/knowledge/harvest-url")
def harvest_single_knowledge_url(payload: dict):
    """Học tức thì từ 1 đường link bài báo / tài liệu web hoặc video YouTube (lấy phụ đề)."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
    url = str(payload.get("url") or "").strip()
    source_label = str(payload.get("source_label") or "").strip()
    force = bool(payload.get("force", False))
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
def run_channel_knowledge_harvest(payload: dict | None = None):
    """Chạy thu hoạch toàn bộ nguồn đang bật cho 1 kênh (hoặc toàn hệ thống nếu để trống channel_id)."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str((payload or {}).get("channel_id") or "").strip() or None
    try:
        res = KnowledgeHarvester().harvest_channel(channel_id=channel_id)
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi thu hoạch tự động: {exc}")
