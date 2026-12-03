"""Newspaper short-video pipeline routes (`/api/vnego/*`: VNE-GO, Dân Trí DT360, Tuổi Trẻ Video)."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from fastapi import APIRouter, HTTPException, Request

from adsup_central_hub.backend.core.deps import PROJECT_ROOT
from adsup_central_hub.backend.core.process_manager import register_process

router = APIRouter(tags=["news-videos"])

vnego_process = None
vnego_logs: list[str] = ["[Hệ thống] Sẵn sàng khởi động pipeline Video Của Nhà Báo (VNE-GO, DT360, Tuổi Trẻ)..."]


def _stream_vnego_output(proc):
    global vnego_logs
    try:
        for line in iter(proc.stdout.readline, ""):
            if not line:
                break
            vnego_logs.append(line.rstrip("\n"))
            if len(vnego_logs) > 400:
                vnego_logs = vnego_logs[-300:]
    except Exception:
        pass


def _launch_vnego_worker(loop_mode: bool = False):
    global vnego_process, vnego_logs
    if vnego_process and vnego_process.poll() is None:
        return {"status": "error", "message": "Pipeline VNE-GO đang chạy rồi!"}
    vnego_logs = [f"[Hệ thống] Đang khởi động pipeline VNE-GO ({'tự động lặp' if loop_mode else 'chạy 1 lượt'})..."]
    script_path = os.path.join(PROJECT_ROOT, "apps", "creator_vnego", "vnego_pipeline.py")
    cmd = [sys.executable, "-u", script_path, "--loop" if loop_mode else "--once"]
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    vnego_process = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
    )
    register_process("vnego_process", vnego_process)
    threading.Thread(target=_stream_vnego_output, args=(vnego_process,), daemon=True).start()
    return {"status": "success", "pid": vnego_process.pid}


@router.get("/api/vnego/config")
def get_vnego_config():
    from apps.creator_vnego.config import (
        ALL_NEWS_SOURCES,
        ALL_VNEGO_CATEGORIES,
        get_all_target_channels,
        load_vnego_config,
    )

    return {
        "config": load_vnego_config(),
        "all_sources": ALL_NEWS_SOURCES,
        "all_categories": ALL_VNEGO_CATEGORIES,
        "all_channels": get_all_target_channels(),
    }


@router.post("/api/vnego/config")
async def update_vnego_config(request: Request):
    from apps.creator_vnego.config import save_vnego_config

    payload = await request.json()
    saved = save_vnego_config(payload if isinstance(payload, dict) else {})
    return {"status": "success", "config": saved}


@router.get("/api/vnego/history")
def get_vnego_history(limit: int = 100):
    from apps.creator_vnego.config import load_vnego_history

    rows = load_vnego_history()
    return {"items": rows[: max(1, min(limit, 500))], "total": len(rows)}


@router.post("/api/vnego/preview")
def preview_vnego_videos():
    from apps.creator_vnego.vnego_pipeline import preview_vnego_candidates

    try:
        items = preview_vnego_candidates()
        return {"status": "success", "items": items, "total": len(items)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/vnego/start_once")
def start_vnego_once():
    return _launch_vnego_worker(loop_mode=False)


@router.post("/api/vnego/start")
def start_vnego_loop():
    return _launch_vnego_worker(loop_mode=True)


@router.post("/api/vnego/stop")
def stop_vnego_worker():
    global vnego_process, vnego_logs
    if vnego_process and vnego_process.poll() is None:
        try:
            vnego_process.terminate()
            vnego_process.wait(timeout=5)
        except Exception:
            try:
                vnego_process.kill()
            except Exception:
                pass
        vnego_logs.append("[Hệ thống] Đã dừng pipeline VNE-GO theo yêu cầu.")
        return {"status": "success"}
    return {"status": "idle"}


@router.get("/api/vnego/status")
def get_vnego_status():
    is_running = bool(vnego_process and vnego_process.poll() is None)
    return {
        "is_running": is_running,
        "pid": vnego_process.pid if is_running else None,
        "logs": vnego_logs[-120:],
    }
