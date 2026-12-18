"""AI Provider selection, Chrome profile launch, and daily self-learning scheduler routes."""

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
    # Tự học do Hermes Agent đảm nhiệm (hermes cron); chỉ bật vòng Python nội bộ nếu set AUTO_DAILY_LEARNING=on
    if str(os.environ.get("AUTO_DAILY_LEARNING", "off")).strip().lower() in {"0", "false", "off", "no"}:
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


@router.get("/api/learning/gemini-keys")
def get_gemini_keys_pool():
    from shared.core.gemini_keys import get_gemini_key_pool_status

    return get_gemini_key_pool_status()


@router.post("/api/learning/gemini-keys")
def update_gemini_keys_pool(payload: dict):
    from shared.core.gemini_keys import (
        load_gemini_key_pool,
        parse_raw_keys_input,
        save_gemini_key_pool,
    )

    mode = str(payload.get("mode") or "append").strip().lower()
    raw_input = payload.get("keys")
    if raw_input is None:
        raw_input = payload.get("raw_text", "")
    incoming = parse_raw_keys_input(raw_input if isinstance(raw_input, (str, list)) else "")
    if not incoming:
        raise HTTPException(
            status_code=400,
            detail="Không tìm thấy API key hợp lệ (mỗi key tối thiểu 12 ký tự, bỏ qua mã project gen-lang-client-*).",
        )
    if mode == "append":
        existing = [slot.api_key for slot in load_gemini_key_pool()]
        final_keys = parse_raw_keys_input(existing + incoming)
    else:
        final_keys = incoming
    try:
        res = save_gemini_key_pool(final_keys, sync_hermes=True)
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/learning/gemini-keys/reset")
def reset_gemini_keys_pool():
    from shared.core.gemini_keys import get_gemini_key_pool_status, reset_gemini_key_cooldowns

    reset_info = reset_gemini_key_cooldowns(reset_hermes_pool=True)
    return {"status": "success", "reset": reset_info, **get_gemini_key_pool_status()}


