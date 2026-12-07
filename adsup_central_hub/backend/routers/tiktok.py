"""TikTok Matrix Bot accounts, frame preview, worker lifecycle, and clone routes (`/api/tiktok/*`)."""

from __future__ import annotations

import mimetypes
import os
import subprocess
import sys
import threading
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from adsup_central_hub.backend.core.auth_service import (
    assert_channel_access,
    can_access_channel,
    ensure_channel_claimable_or_owned,
    get_request_user,
    get_user_library_dirs,
)
from adsup_central_hub.backend.core.deps import (
    PROJECT_ROOT,
    attach_tiktok_content_profiles,
    run_supabase_query,
    save_tiktok_content_profile,
    supabase_client,
)
from adsup_central_hub.backend.core.process_manager import (
    _stop_process_tree,
    register_process,
)

router = APIRouter(tags=["tiktok"])

tiktok_process = None
tiktok_process_group_id = None
tiktok_logs: list[str] = ["[Hệ thống] Sẵn sàng khởi động Matrix Bot..."]

AUTO_REMIX_ENABLED = True
clone_worker_process = None
clone_worker_logs: list[str] = ["[Hệ thống] Sẵn sàng khởi động Clone Video Worker..."]


@router.get("/api/tiktok/frame-image/{image_name}")
def get_tiktok_frame_image(image_name: str, request: Request):
    """Serve a configured TikTok frame scoped to the current user without exposing Admin's frames to customers."""
    safe_name = os.path.basename(str(image_name or ""))
    extension = os.path.splitext(safe_name)[1].lower()
    if safe_name != image_name or extension not in {".png", ".jpg", ".jpeg", ".webp"}:
        return Response(status_code=404)
    user = get_request_user(request)
    for lib_dir in get_user_library_dirs(user, "frame", project_root=PROJECT_ROOT):
        image_path = os.path.join(lib_dir, safe_name)
        if os.path.isfile(image_path):
            media_type = mimetypes.guess_type(image_path)[0] or "application/octet-stream"
            return FileResponse(image_path, media_type=media_type)
    return Response(status_code=404)


def read_tiktok_logs(process):
    global tiktok_logs
    for line in iter(process.stdout.readline, ""):
        line = line.strip()
        if line:
            tiktok_logs.append(line)
            if len(tiktok_logs) > 200:
                tiktok_logs.pop(0)


@router.get("/api/tiktok/accounts")
def get_tiktok_accounts(request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        user = get_request_user(request)
        res = run_supabase_query(
            lambda: supabase_client.table("accounts").select("*").execute()
        )
        visible = [
            acc for acc in (res.data or [])
            if can_access_channel(user, str((acc or {}).get("tiktok_id") or ""))
        ]
        return attach_tiktok_content_profiles(visible)
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/tiktok/accounts")
async def add_tiktok_account(request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        user = get_request_user(request)
        data = await request.json()
        tiktok_id = str(data.get("tiktok_id") or "").strip().lstrip("@")
        ensure_channel_claimable_or_owned(user, tiktok_id, supabase_client)
        content_profile = data.pop("content_profile", None)
        res = supabase_client.table("accounts").insert(data).execute()
        if content_profile is not None and data.get("tiktok_id"):
            save_tiktok_content_profile(data["tiktok_id"], content_profile)
        return {"status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}


@router.put("/api/tiktok/accounts/{tiktok_id}")
async def update_tiktok_account(tiktok_id: str, request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    user = get_request_user(request)
    assert_channel_access(user, tiktok_id)
    try:
        data = await request.json()
        content_profile = data.pop("content_profile", None)
        if content_profile is not None:
            save_tiktok_content_profile(tiktok_id, content_profile)
        if data:
            supabase_client.table("accounts").update(data).eq("tiktok_id", tiktok_id).execute()
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


@router.delete("/api/tiktok/accounts/{tiktok_id}")
def delete_tiktok_account(tiktok_id: str, request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    user = get_request_user(request)
    assert_channel_access(user, tiktok_id)
    try:
        res = supabase_client.table("accounts").delete().eq("tiktok_id", tiktok_id).execute()
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/tiktok/start")
def start_tiktok_tool():
    global tiktok_process, tiktok_process_group_id, tiktok_logs
    if tiktok_process and tiktok_process.poll() is None:
        return {"status": "error", "message": "Bot is already running"}
        
    tiktok_logs = ["[Hệ thống] Đang khởi động tiến trình ngầm Matrix Bot..."]
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    
    cmd = [python_exe, "-u", "scheduler_manager.py"]
    popen_kwargs = {
        "cwd": os.path.join(project_root, "apps", "uploader_tiktok"),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "encoding": "utf-8",
        "bufsize": 1,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        popen_kwargs["start_new_session"] = True

    tiktok_process = subprocess.Popen(cmd, **popen_kwargs)
    tiktok_process_group_id = (
        None if os.name == "nt" else tiktok_process.pid
    )
    register_process("tiktok_process", tiktok_process)
    threading.Thread(target=read_tiktok_logs, args=(tiktok_process,), daemon=True).start()
    return {"status": "started"}


@router.post("/api/tiktok/stop")
def stop_tiktok_tool():
    global tiktok_process, tiktok_process_group_id, tiktok_logs
    if tiktok_process or tiktok_process_group_id is not None:
        _stop_process_tree(tiktok_process, tiktok_process_group_id)
        tiktok_process = None
        tiktok_process_group_id = None
        register_process("tiktok_process", None)
        tiktok_logs.append(
            "[Hệ thống] Đã dừng scheduler và toàn bộ worker con đang chạy."
        )
        return {"status": "stopped"}
    return {"status": "error"}


@router.get("/api/tiktok/logs")
def get_tiktok_logs():
    is_running = tiktok_process is not None and tiktok_process.poll() is None
    return {"logs": tiktok_logs, "is_running": is_running}


@router.post("/api/tiktok/chrome/{profile}")
def open_tiktok_chrome(profile: str, request: Request):
    assert_channel_access(get_request_user(request), profile)
    import subprocess
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    script = os.path.join(project_root, "apps", "uploader_tiktok", "desktop_ui", "pages", "account_manager.py") 
    # Just running playwright open directly is easier
    data_dir = os.path.join(project_root, "apps", "uploader_tiktok", "data", "browser_profiles", profile)
    subprocess.Popen([python_exe, "-m", "playwright", "codegen", "--user-data-dir", data_dir, "https://tiktok.com"])
    return {"status": "success"}


def read_clone_logs(process):
    global clone_worker_logs
    for line in iter(process.stdout.readline, ""):
        line = line.strip()
        if line:
            clone_worker_logs.append(line)
            if len(clone_worker_logs) > 200: clone_worker_logs.pop(0)


@router.post("/api/tiktok/clone/start")
def start_tiktok_clone():
    global clone_worker_process, clone_worker_logs
    if not AUTO_REMIX_ENABLED:
        clone_worker_logs = ["[Hệ thống] Auto Remix đang tạm tắt, không khởi động clone_worker."]
        return {"status": "disabled", "message": "Auto Remix is temporarily disabled"}
    if clone_worker_process and clone_worker_process.poll() is None: return {"status": "running"}
    clone_worker_logs = ["[Hệ thống] Đang chạy Auto Clone Worker..."]
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    cmd = [python_exe, "-u", "clone_worker.py"]
    clone_worker_process = subprocess.Popen(
        cmd, cwd=os.path.join(project_root, "apps", "uploader_tiktok", "workers"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", bufsize=1
    )
    register_process("clone_worker_process", clone_worker_process)
    threading.Thread(target=read_clone_logs, args=(clone_worker_process,), daemon=True).start()
    return {"status": "started"}


@router.post("/api/tiktok/clone/stop")
def stop_tiktok_clone():
    global clone_worker_process
    if clone_worker_process and clone_worker_process.poll() is None:
        clone_worker_process.terminate()
        clone_worker_process = None
        register_process("clone_worker_process", None)
        clone_worker_logs.append("[Hệ thống] Đã dừng Auto Clone Worker.")
    return {"status": "stopped"}


@router.get("/api/tiktok/clone/logs")
def get_tiktok_clone_logs():
    is_running = clone_worker_process is not None and clone_worker_process.poll() is None
    return {"logs": clone_worker_logs, "is_running": is_running}
