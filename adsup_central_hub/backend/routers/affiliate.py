"""Affiliate video tool routes (`/api/affiliate/*`)."""

from __future__ import annotations

import mimetypes
import os
import subprocess
import sys
import time
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from adsup_central_hub.backend.core.deps import PROJECT_ROOT

router = APIRouter(tags=["affiliate"])

AFFILIATE_BASE_DIR = os.path.abspath(os.path.join(PROJECT_ROOT, "..", "Video Affiliate"))
AFFILIATE_INPUTS_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "inputs")
os.makedirs(os.path.join(AFFILIATE_INPUTS_DIR, "images"), exist_ok=True)
os.makedirs(os.path.join(AFFILIATE_INPUTS_DIR, "videos"), exist_ok=True)
os.makedirs(os.path.join(AFFILIATE_INPUTS_DIR, "audios"), exist_ok=True)

affiliate_queue: list = []
affiliate_is_rendering: bool = False


@router.get("/api/affiliate/files")
def get_affiliate_files():
    images = []
    videos = []
    audios = []
    
    img_dir = os.path.join(AFFILIATE_INPUTS_DIR, "images")
    vid_dir = os.path.join(AFFILIATE_INPUTS_DIR, "videos")
    aud_dir = os.path.join(AFFILIATE_INPUTS_DIR, "audios")
    
    if os.path.exists(img_dir):
        images = [{"id": f, "name": f, "type": "image", "size": os.path.getsize(os.path.join(img_dir, f)), "url": f"/api/affiliate/file/images/{f}"} for f in os.listdir(img_dir) if not f.startswith(".")]
    if os.path.exists(vid_dir):
        videos = [{"id": f, "name": f, "type": "video", "size": os.path.getsize(os.path.join(vid_dir, f)), "url": f"/api/affiliate/file/videos/{f}"} for f in os.listdir(vid_dir) if not f.startswith(".")]
    if os.path.exists(aud_dir):
        audios = [{"id": f, "name": f, "type": "audio", "size": os.path.getsize(os.path.join(aud_dir, f)), "url": f"/api/affiliate/file/audios/{f}"} for f in os.listdir(aud_dir) if not f.startswith(".")]
        
    return {"images": images, "videos": videos, "audios": audios}


@router.get("/api/affiliate/file/{category}/{filename}")
def get_affiliate_media_file(category: str, filename: str):
    if category not in ["images", "videos", "audios"]:
        raise HTTPException(status_code=400, detail="Invalid media category")
        
    file_path = os.path.join(AFFILIATE_INPUTS_DIR, category, filename)
    if not os.path.exists(file_path) or not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File not found")
        
    mime_type, _ = mimetypes.guess_type(file_path)
    return FileResponse(file_path, media_type=mime_type or "application/octet-stream")


@router.post("/api/affiliate/upload")
async def upload_affiliate_media(category: str = Form(...), files: list[UploadFile] = File(...)):
    if category not in ["image", "video", "audio"]:
        raise HTTPException(status_code=400, detail="Invalid category")
        
    target_folder = os.path.join(AFFILIATE_INPUTS_DIR, f"{category}s")
    os.makedirs(target_folder, exist_ok=True)
    
    saved_files = []
    for file in files:
        file_path = os.path.join(target_folder, file.filename)
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        saved_files.append(file.filename)
        
    return {"status": "success", "saved": saved_files}


@router.post("/api/affiliate/chrome/grok")
def open_grok_chrome():
    import subprocess
    import threading
    user_data_dir = os.path.abspath(os.path.join(AFFILIATE_BASE_DIR, "assets", "grok"))
    os.makedirs(user_data_dir, exist_ok=True)
    
    def run_browser():
        try:
            import undetected_chromedriver as uc
            options = uc.ChromeOptions()
            options.add_argument(f"--user-data-dir={user_data_dir}")
            options.add_argument('--no-first-run')
            options.add_argument('--no-service-autorun')
            options.add_argument('--password-store=basic')
            options.add_argument('--profile-directory=Default')
            driver = uc.Chrome(options=options, use_subprocess=True)
            driver.get("https://grok.com/")
            while len(driver.window_handles) > 0:
                time.sleep(1)
        except Exception as e:
            print(f"Lỗi mở Grok Chrome: {e}")

    threading.Thread(target=run_browser, daemon=True).start()
    return {"status": "success", "message": "Đã mở trình duyệt Chrome cho Grok AI"}


@router.post("/api/affiliate/chrome/nano")
def open_nano_chrome():
    import subprocess
    import threading
    user_data_dir = os.path.abspath(os.path.join(AFFILIATE_BASE_DIR, "assets", "nano_banana"))
    os.makedirs(user_data_dir, exist_ok=True)

    def run_browser():
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser_context = p.chromium.launch_persistent_context(
                    user_data_dir=user_data_dir,
                    headless=False,
                    args=["--disable-blink-features=AutomationControlled"]
                )
                page = browser_context.new_page()
                page.goto("https://labs.google/fx/tools/nano-banana")
                browser_context.wait_for_event("close", timeout=0)
        except Exception as e:
            print(f"Lỗi mở Nano Banana Chrome: {e}")

    threading.Thread(target=run_browser, daemon=True).start()
    return {"status": "success", "message": "Đã mở trình duyệt Chrome cho Nano Banana"}


@router.get("/api/affiliate/prompt/motion")
def get_motion_prompt():
    prompt_file = os.path.join(AFFILIATE_BASE_DIR, "assets", "prompts", "motion_analysis.txt")
    if os.path.exists(prompt_file):
        try:
            with open(prompt_file, "r", encoding="utf-8") as f:
                content = f.read()
            return {"status": "success", "prompt": content}
        except Exception as e:
            return {"status": "error", "message": str(e), "prompt": ""}
    return {"status": "success", "prompt": "Grok AI Analysis: Analyze subject movement, camera pan, zoom, body posture, lighting dynamics"}


@router.post("/api/affiliate/prompt/motion")
def save_motion_prompt(payload: dict):
    prompt_content = payload.get("prompt", "")
    prompt_dir = os.path.join(AFFILIATE_BASE_DIR, "assets", "prompts")
    os.makedirs(prompt_dir, exist_ok=True)
    prompt_file = os.path.join(prompt_dir, "motion_analysis.txt")
    try:
        with open(prompt_file, "w", encoding="utf-8") as f:
            f.write(prompt_content)
        return {"status": "success", "message": "Đã lưu Prompt Phân tích Chuyển động"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/affiliate/outputs")
def get_affiliate_outputs():
    downloads_dir = os.path.join(AFFILIATE_BASE_DIR, "assets", "downloads")
    os.makedirs(downloads_dir, exist_ok=True)
    outputs = []
    if os.path.exists(downloads_dir):
        for f in os.listdir(downloads_dir):
            if f.endswith((".mp4", ".mov", ".mkv", ".webm")) and not f.startswith("."):
                fpath = os.path.join(downloads_dir, f)
                outputs.append({
                    "id": f,
                    "filename": f,
                    "size": os.path.getsize(fpath),
                    "created_at": time.ctime(os.path.getmtime(fpath)),
                    "url": f"/api/affiliate/output-file/{f}"
                })
    outputs.sort(key=lambda x: x["created_at"], reverse=True)
    return {"outputs": outputs}


@router.get("/api/affiliate/output-file/{filename}")
def serve_affiliate_output_file(filename: str):
    downloads_dir = os.path.join(AFFILIATE_BASE_DIR, "assets", "downloads")
    file_path = os.path.join(downloads_dir, filename)
    if not os.path.exists(file_path) or not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File video kết quả không tồn tại")
    mime_type, _ = mimetypes.guess_type(file_path)
    return FileResponse(file_path, media_type=mime_type or "video/mp4")


@router.get("/api/affiliate/queue-status")
def get_affiliate_queue_status():
    return {
        "queue": affiliate_queue,
        "is_rendering": affiliate_is_rendering
    }


@router.post("/api/affiliate/start-render")
def add_affiliate_render_job(job: dict):
    global affiliate_queue
    job["status"] = "pending"
    job["note"] = "Sẵn sàng render"
    job["progress"] = 0
    affiliate_queue.append(job)
    return {"status": "queued", "job": job}


@router.post("/api/affiliate/start")
def start_affiliate_rendering():
    global affiliate_is_rendering
    affiliate_is_rendering = True
    return {"status": "started"}


@router.post("/api/affiliate/stop")
def stop_affiliate_rendering():
    global affiliate_is_rendering
    affiliate_is_rendering = False
    return {"status": "stopped"}
