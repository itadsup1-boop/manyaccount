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
                    print(f"🧠 [AUTO-LEARNING] Dữ liệu đã cũ {age_hours:.1f}h → bắt đầu vòng tự học 6 kênh (chờ duyệt thủ công)...")
                    summary = run_daily_learning_cycle(force_sync=True, auto_approve=False)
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


# ==============================================================================
# Long-Term Knowledge Vault (RAG), Active Distillation & Hypothesis Verification
# ==============================================================================


@router.get("/api/learning/knowledge")
def list_learning_knowledge(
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

    vault = KnowledgeVault()
    items = vault.list_entries(
        channel_id=channel_id or None,
        kind=kind or None,
        source=source or None,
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


@router.patch("/api/learning/knowledge/{entry_id}")
def update_learning_knowledge(entry_id: int, payload: dict):
    """Chỉnh sửa 1 thẻ tri thức và tự động tạo lại embedding ngữ nghĩa."""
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
def distill_learning_knowledge(payload: dict):
    """Nạp tài liệu dài hoặc kịch bản đối thủ viral để AI tự bóc tách thành các thẻ tri thức."""
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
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


@router.get("/api/learning/experiments")
def list_learning_experiments(channel_id: str = ""):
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

    manager = ExperimentManager(DEFAULT_EXPERIMENTS_PATH)
    items = manager.list()
    if channel_id:
        clean_cid = channel_id.strip().lstrip("@").lower()
        items = [it for it in items if str(it.get("channel_id") or "").lower() == clean_cid]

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
def create_or_update_learning_experiment(payload: dict):
    """Tạo hoặc cập nhật thử nghiệm A/B đơn biến trong Experiment Manager (P2 #10, #11, #12, #14)."""
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH, ExperimentManager
    from shared.core.knowledge_vault import KnowledgeVault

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
    """Tạo mới 1 giả thuyết gắn với chỉ số chất lượng chính & Experiment đơn biến (P2 #10-#14)."""
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH
    from shared.core.knowledge_vault import KnowledgeVault

    channel_id = str(payload.get("channel_id") or "").strip()
    if not channel_id:
        raise HTTPException(status_code=400, detail="Cần chọn channel_id cho giả thuyết.")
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
def link_learning_hypothesis_experiment(hypothesis_id: int, payload: dict):
    """Liên kết 1 giả thuyết hiện có với 1 Experiment đơn biến trong Experiment Manager."""
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH
    from shared.core.knowledge_vault import KnowledgeVault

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
def evaluate_learning_hypotheses(payload: dict | None = None):
    """Cập nhật báo cáo tạm thời / kiểm chứng giả thuyết từ dữ liệu video Experiment Manager (P2 #10-#14).

    `force=True` CHỈ cập nhật báo cáo tạm thời, TUYỆT ĐỐI không xác nhận/bác bỏ khi thiếu mẫu (<30/nhánh).
    """
    from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH
    from shared.core.knowledge_vault import KnowledgeVault
    from shared.core.metrics_collector import load_synced_metrics
    from shared.services.performance_store import DEFAULT_PERFORMANCE_DB

    force = bool((payload or {}).get("force", False))
    synced = load_synced_metrics()
    channels_metrics = synced.get("channels") or {}
    res = KnowledgeVault().evaluate_hypotheses(
        channels_metrics,
        experiments_path=DEFAULT_EXPERIMENTS_PATH,
        performance_db_path=DEFAULT_PERFORMANCE_DB,
        force_evaluate=force,
    )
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
    """Đăng ký thêm 1 nguồn/đối thủ (TikTok / RSS / Google Trends / URL / YouTube) kèm hồ sơ thị trường P3 #16."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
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


@router.patch("/api/learning/knowledge/sources/{source_id}")
def update_knowledge_source(source_id: int, payload: dict):
    """Cập nhật hồ sơ đối thủ/nguồn học: quốc gia, ngôn ngữ, chủ đề, loại kênh, ưu tiên, allowlist/blocklist."""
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
def run_single_knowledge_source(source_id: int, payload: dict | None = None):
    """Chạy thu hoạch ngay lập tức cho 1 nguồn TikTok / RSS / Google Trends / URL / YouTube."""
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
def harvest_single_knowledge_url(payload: dict):
    """Học tức thì từ link kênh TikTok đối thủ (@theanh28, @beatvn), video TikTok viral, YouTube hoặc bài web."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str(payload.get("channel_id") or "_global").strip() or "_global"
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
def run_channel_knowledge_harvest(payload: dict | None = None):
    """Chạy thu hoạch toàn bộ nguồn đang bật cho 1 kênh (hoặc toàn hệ thống nếu để trống channel_id)."""
    from shared.core.knowledge_harvester import KnowledgeHarvester

    channel_id = str((payload or {}).get("channel_id") or "").strip() or None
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
    channel_id: str = "",
    experiment_id: str = "",
    outcome_status: str = "",
    q: str = "",
    limit: int = 60,
    auto_sync: bool = False,
):
    """Danh sách nhật ký quyết định cho từng video (bài báo -> prompt/RAG -> kịch bản -> media -> experiment -> kết quả)."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    store = VideoDecisionLogStore()
    if auto_sync:
        try:
            store.sync_from_ledger_and_analytics(channel_id=channel_id or None, limit=limit)
        except Exception:
            pass
    return store.list_decisions(
        channel_id=channel_id or None,
        experiment_id=experiment_id or None,
        outcome_status=outcome_status or None,
        query=q,
        limit=limit,
    )


@router.post("/api/learning/decision-logs/sync")
def sync_video_decision_logs(payload: dict | None = None):
    """Đồng bộ sổ cái sản xuất (Production Ledger), production jobs và số liệu TikTok Analytics vào Nhật Ký Quyết Định."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    body = payload or {}
    channel_id = str(body.get("channel_id") or "").strip() or None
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
def get_video_decision_log_detail(decision_id: str):
    """Mở một video cụ thể và xem toàn bộ lịch sử sản xuất 7 phần (P5 #25)."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    item = VideoDecisionLogStore().get_decision(decision_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy nhật ký quyết định '{decision_id}'.")
    return {"status": "success", "decision": item}


@router.post("/api/learning/decision-logs")
def upsert_video_decision_log(payload: dict):
    """Ghi hoặc cập nhật nhật ký quyết định cho một video."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    channel_id = str(payload.get("channel_id") or "").strip()
    if not channel_id:
        raise HTTPException(status_code=400, detail="Thiếu channel_id.")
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
def update_video_decision_log_metrics(decision_id: str, payload: dict):
    """Cập nhật kết quả thực tế sau khi đăng (views, retention, completion, shares, saves, follows) cho 1 video."""
    from shared.core.runtime.decision_log import VideoDecisionLogStore

    try:
        item = VideoDecisionLogStore().update_post_publish_metrics(decision_id, payload)
        return {"status": "success", "decision": item}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/api/learning/system-readiness")
def get_learning_system_readiness():
    """Báo cáo kiểm tra 6 tiêu chí chấp nhận cuối cùng của toàn hệ thống."""
    from shared.core.runtime.decision_log import build_system_readiness_report

    return build_system_readiness_report()
