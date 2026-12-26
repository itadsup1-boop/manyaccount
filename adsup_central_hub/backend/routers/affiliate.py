"""Affiliate video tool routes (`/api/affiliate/*`)."""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import threading
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

from adsup_central_hub.backend.services.affiliate_service import (
    AFFILIATE_BASE_DIR,
    AFFILIATE_DOWNLOADS_DIR,
    AFFILIATE_INPUTS_DIR,
    AFFILIATE_PROMPTS_DIR,
    CHARACTER_VOICE_PRESETS,
    DEFAULT_FLOW_URL,
    affiliate_queue_service,
    analyze_motion_from_video,
    delete_product_info,
    describe_garment_product_info,
    downloads_watcher,
    generate_affiliate_prompts_with_gemini,
    get_affiliate_logs,
    import_affiliate_cookies,
    list_affiliate_chrome_profiles,
    load_affiliate_settings,
    load_custom_flow_workflow,
    load_product_info_map,
    mux_existing_output,
    open_affiliate_chrome_profile,
    parse_flow_html_snippet,
    rename_existing_output,
    reset_affiliate_chrome_profile,
    safe_join_under,
    save_affiliate_settings,
    save_custom_flow_workflow,
    save_product_info,
    save_product_info_batch,
    save_uploaded_output,
)

router = APIRouter(tags=["affiliate"])

AFFILIATE_STUDIO_UI_PATH = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "static", "affiliate_studio_ui.html")
)


@router.get("/api/affiliate/studio-ui", response_class=HTMLResponse)
def serve_affiliate_studio_ui() -> HTMLResponse:
    if not os.path.isfile(AFFILIATE_STUDIO_UI_PATH):
        raise HTTPException(status_code=404, detail="Affiliate Studio UI file not found")
    with open(AFFILIATE_STUDIO_UI_PATH, "r", encoding="utf-8") as fh:
        return HTMLResponse(
            content=fh.read(),
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )


def _open_playwright_profile(user_data_dir: str, target_url: str, label: str) -> None:
    os.makedirs(user_data_dir, exist_ok=True)

    def run_browser() -> None:
        try:
            from playwright.sync_api import sync_playwright

            args = [
                "--disable-blink-features=AutomationControlled",
                "--profile-directory=Default",
                "--password-store=basic",
                "--use-mock-keychain",
            ]
            with sync_playwright() as p:
                browser_context = None
                for channel in ("chrome", None):
                    try:
                        kw: dict[str, Any] = {
                            "user_data_dir": user_data_dir,
                            "headless": False,
                            "args": args,
                            "viewport": {"width": 1360, "height": 840},
                        }
                        if channel:
                            kw["channel"] = channel
                        browser_context = p.chromium.launch_persistent_context(**kw)
                        break
                    except Exception:
                        continue
                if browser_context is None:
                    raise RuntimeError(f"Không thể khởi động trình duyệt {label}")
                page = browser_context.pages[0] if browser_context.pages else browser_context.new_page()
                page.goto(target_url, timeout=60000)
                browser_context.wait_for_event("close", timeout=0)
        except Exception as e:
            print(f"Lỗi mở {label} Chrome: {e}")

    threading.Thread(target=run_browser, daemon=True).start()


@router.get("/api/affiliate/settings")
def get_affiliate_settings():
    return {
        "status": "success",
        "settings": load_affiliate_settings(),
        "voice_presets": list(CHARACTER_VOICE_PRESETS),
    }


@router.post("/api/affiliate/settings")
def update_affiliate_settings(payload: dict):
    saved = save_affiliate_settings(payload or {})
    return {
        "status": "success",
        "settings": saved,
        "voice_presets": list(CHARACTER_VOICE_PRESETS),
    }


@router.get("/api/affiliate/product-info")
def get_all_product_info():
    return {"status": "success", "items": load_product_info_map()}


@router.post("/api/affiliate/product-info")
def upsert_product_info(payload: dict):
    data = payload or {}
    try:
        if isinstance(data.get("items"), dict):
            saved = save_product_info_batch(data["items"])
        else:
            rel_path = str(data.get("rel_path") or "").strip()
            if not rel_path:
                raise ValueError("Thiếu rel_path ảnh sản phẩm.")
            saved = save_product_info(rel_path, data.get("info", ""))
        return {"status": "success", "items": saved}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/affiliate/ai/describe-product")
def ai_describe_garment_product(payload: dict):
    data = payload or {}
    garment_ref = str(data.get("garment_path") or data.get("rel_path") or "").strip()
    if not garment_ref:
        raise HTTPException(status_code=400, detail="Hãy chọn ảnh quần áo trước khi dùng AI phân tích.")
    try:
        res = describe_garment_product_info(garment_ref)
        if bool(data.get("auto_save", False)):
            save_product_info(res["rel_path"], res["info"])
        return res
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/affiliate/ai/generate-prompts")
def ai_generate_affiliate_prompts(payload: dict):
    data = payload or {}
    try:
        return generate_affiliate_prompts_with_gemini(
            model_ref=str(data.get("model_path") or data.get("image_file") or "").strip(),
            garment_ref=str(data.get("garment_path") or "").strip(),
            product_info=str(data.get("product_info") or "").strip(),
            age_group=str(data.get("age_group") or "Người lớn").strip(),
            aspect_ratio=str(data.get("aspect_ratio") or "9:16").strip(),
            clip_seconds=data.get("clip_seconds", 8),
            scene_count=data.get("scene_count", 1),
            speech_mode=str(data.get("speech_mode") or "silent").strip(),
            character_voice=str(data.get("character_voice") or "").strip(),
            style_note=str(data.get("style_note") or "").strip(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/affiliate/ai/generate-prompts/stream")
def ai_generate_affiliate_prompts_stream(payload: dict):
    """Stream real-time NDJSON progress timeline events + final Gemini prompt payload."""
    data = dict(payload or {})
    ev_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def _worker() -> None:
        try:
            res = generate_affiliate_prompts_with_gemini(
                model_ref=str(data.get("model_path") or data.get("image_file") or "").strip(),
                garment_ref=str(data.get("garment_path") or "").strip(),
                product_info=str(data.get("product_info") or "").strip(),
                age_group=str(data.get("age_group") or "Người lớn").strip(),
                aspect_ratio=str(data.get("aspect_ratio") or "9:16").strip(),
                clip_seconds=data.get("clip_seconds", 8),
                scene_count=data.get("scene_count", 1),
                speech_mode=str(data.get("speech_mode") or "silent").strip(),
                character_voice=str(data.get("character_voice") or "").strip(),
                style_note=str(data.get("style_note") or "").strip(),
                progress_cb=lambda ev: ev_queue.put(ev),
            )
            ev_queue.put({"type": "done", "result": res})
        except Exception as exc:
            ev_queue.put({"type": "error", "detail": str(exc)})
        finally:
            ev_queue.put(None)

    threading.Thread(target=_worker, daemon=True).start()

    def _iter_ndjson():
        while True:
            try:
                item = ev_queue.get(timeout=1.0)
            except queue.Empty:
                yield json.dumps({"type": "ping"}, ensure_ascii=False) + "\n"
                continue
            if item is None:
                break
            yield json.dumps(item, ensure_ascii=False) + "\n"

    return StreamingResponse(
        _iter_ndjson(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/affiliate/flow/custom-workflow")
def get_custom_flow_workflow():
    return {"status": "success", "workflow": load_custom_flow_workflow()}


@router.post("/api/affiliate/flow/custom-workflow")
def update_custom_flow_workflow(payload: dict):
    saved = save_custom_flow_workflow(payload or {})
    return {"status": "success", "workflow": saved}


@router.post("/api/affiliate/flow/parse-html")
def parse_custom_flow_html(payload: dict):
    html_snippet = str((payload or {}).get("html") or "")
    return {"status": "success", "parsed": parse_flow_html_snippet(html_snippet)}


_MEDIA_CATEGORIES = ("images", "models", "garments", "products", "videos", "audios")
_UPLOAD_CATEGORY_MAP = {
    "image": "images",
    "images": "images",
    "model": "models",
    "models": "models",
    "garment": "garments",
    "garments": "garments",
    "product": "products",
    "products": "products",
    "video": "videos",
    "videos": "videos",
    "audio": "audios",
    "audios": "audios",
}


def _list_media_dir(subdir: str, item_type: str, product_info_map: dict[str, dict[str, str]] | None = None) -> list[dict[str, Any]]:
    folder = os.path.join(AFFILIATE_INPUTS_DIR, subdir)
    if not os.path.isdir(folder):
        return []
    info_map = product_info_map or {}
    out: list[dict[str, Any]] = []
    for f in sorted(os.listdir(folder)):
        if f.startswith(".") or not os.path.isfile(os.path.join(folder, f)):
            continue
        rel = f"{subdir}/{f}"
        item: dict[str, Any] = {
            "id": rel,
            "name": f,
            "rel_path": rel,
            "category": subdir,
            "type": item_type,
            "size": os.path.getsize(os.path.join(folder, f)),
            "url": f"/api/affiliate/file/{subdir}/{f}",
        }
        if subdir in {"garments", "products", "images"}:
            item["product_info"] = str(info_map.get(rel, {}).get("info") or "")
        out.append(item)
    return out


@router.get("/api/affiliate/files")
def get_affiliate_files():
    info_map = load_product_info_map()
    return {
        "images": _list_media_dir("images", "image", info_map),
        "models": _list_media_dir("models", "image"),
        "garments": _list_media_dir("garments", "image", info_map),
        "products": _list_media_dir("products", "image", info_map),
        "videos": _list_media_dir("videos", "video"),
        "audios": _list_media_dir("audios", "audio"),
        "product_info_map": {k: str(v.get("info") or "") for k, v in info_map.items()},
    }


@router.get("/api/affiliate/file/{category}/{filename}")
def get_affiliate_media_file(category: str, filename: str):
    if category not in _MEDIA_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid media category")

    try:
        file_path = safe_join_under(os.path.join(AFFILIATE_INPUTS_DIR, category), filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid file path")

    if not os.path.exists(file_path) or not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File not found")

    mime_type, _ = mimetypes.guess_type(file_path)
    return FileResponse(file_path, media_type=mime_type or "application/octet-stream")


@router.delete("/api/affiliate/file/{category}/{filename}")
def delete_affiliate_media_file(category: str, filename: str):
    if category not in _MEDIA_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid media category")
    try:
        file_path = safe_join_under(os.path.join(AFFILIATE_INPUTS_DIR, category), filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid file path")
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    os.remove(file_path)
    delete_product_info(f"{category}/{filename}")
    return {"status": "success", "deleted": f"{category}/{filename}"}


@router.post("/api/affiliate/upload")
async def upload_affiliate_media(
    category: str = Form(...),
    files: list[UploadFile] = File(...),
    product_info: str = Form(""),
):
    target_subdir = _UPLOAD_CATEGORY_MAP.get(str(category or "").strip().lower())
    if not target_subdir:
        raise HTTPException(status_code=400, detail="Invalid category")

    target_folder = os.path.join(AFFILIATE_INPUTS_DIR, target_subdir)
    os.makedirs(target_folder, exist_ok=True)

    saved_files = []
    saved_rel_paths = []
    for file in files:
        safe_name = os.path.basename(file.filename or "upload.bin")
        file_path = safe_join_under(target_folder, safe_name)
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        saved_files.append(safe_name)
        saved_rel_paths.append(f"{target_subdir}/{safe_name}")

    cleaned_info = str(product_info or "").strip()
    if cleaned_info and target_subdir in {"garments", "products", "images"} and saved_rel_paths:
        save_product_info_batch({rp: cleaned_info for rp in saved_rel_paths})

    return {
        "status": "success",
        "category": target_subdir,
        "saved": saved_files,
        "saved_paths": saved_rel_paths,
        "product_info_saved": bool(cleaned_info),
    }


@router.get("/api/affiliate/chrome/profiles")
def get_affiliate_chrome_profiles():
    return {"status": "success", "profiles": list_affiliate_chrome_profiles()}


@router.post("/api/affiliate/chrome/profiles/{profile_id}/open")
def open_affiliate_chrome_by_id(profile_id: str, payload: dict | None = None):
    custom_url = str((payload or {}).get("url") or "").strip()
    try:
        return open_affiliate_chrome_profile(profile_id, custom_url=custom_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể mở Chrome: {exc}")


@router.post("/api/affiliate/chrome/profiles/{profile_id}/import-cookies")
def import_affiliate_chrome_cookies(profile_id: str, payload: dict):
    raw = str((payload or {}).get("cookies_json") or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Vui lòng dán chuỗi Cookie JSON.")
    try:
        return import_affiliate_cookies(profile_id, raw)
    except (ValueError, Exception) as exc:
        code = 409 if "đóng cửa sổ" in str(exc).lower() else 400
        raise HTTPException(status_code=code, detail=str(exc))


@router.post("/api/affiliate/chrome/profiles/{profile_id}/reset")
def reset_affiliate_chrome_by_id(profile_id: str):
    try:
        return reset_affiliate_chrome_profile(profile_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể reset profile: {exc}")


@router.post("/api/affiliate/chrome/grok")
def open_grok_chrome():
    try:
        return open_affiliate_chrome_profile("grok")
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/affiliate/chrome/flow")
def open_flow_chrome(payload: dict | None = None):
    custom_url = str((payload or {}).get("flow_url") or "").strip()
    browser = str((payload or {}).get("flow_browser") or load_affiliate_settings().get("flow_browser") or "chrome").strip().lower()
    profile_id = "google_flow_firefox" if browser == "firefox" else "google_flow"
    try:
        return open_affiliate_chrome_profile(profile_id, custom_url=custom_url)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/affiliate/chrome/nano")
def open_nano_chrome():
    user_data_dir = os.path.abspath(os.path.join(AFFILIATE_BASE_DIR, "assets", "nano_banana"))
    _open_playwright_profile(user_data_dir, DEFAULT_FLOW_URL, "Nano Banana")
    return {"status": "success", "message": "Đã mở trình duyệt Chrome cho Nano Banana"}


@router.post("/api/affiliate/analyze-motion")
def analyze_affiliate_motion(payload: dict):
    video_file = str((payload or {}).get("video_file") or "").strip()
    if not video_file:
        raise HTTPException(status_code=400, detail="Thiếu tên file video_file để phân tích.")
    try:
        return analyze_motion_from_video(video_file)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Phân tích video lỗi: {exc}")


@router.get("/api/affiliate/prompt/motion")
def get_motion_prompt():
    prompt_file = os.path.join(AFFILIATE_PROMPTS_DIR, "motion_analysis.txt")
    if os.path.exists(prompt_file):
        try:
            with open(prompt_file, "r", encoding="utf-8") as f:
                content = f.read()
            return {"status": "success", "prompt": content}
        except Exception as e:
            return {"status": "error", "message": str(e), "prompt": ""}
    return {
        "status": "success",
        "prompt": "Grok AI Analysis: Analyze subject movement, camera pan, zoom, body posture, lighting dynamics",
    }


@router.post("/api/affiliate/prompt/motion")
def save_motion_prompt(payload: dict):
    prompt_content = payload.get("prompt", "")
    os.makedirs(AFFILIATE_PROMPTS_DIR, exist_ok=True)
    prompt_file = os.path.join(AFFILIATE_PROMPTS_DIR, "motion_analysis.txt")
    try:
        with open(prompt_file, "w", encoding="utf-8") as f:
            f.write(prompt_content)
        return {"status": "success", "message": "Đã lưu Prompt Phân tích Chuyển động"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/affiliate/outputs")
def get_affiliate_outputs():
    os.makedirs(AFFILIATE_DOWNLOADS_DIR, exist_ok=True)
    rows: list[tuple[float, dict[str, Any]]] = []
    if os.path.exists(AFFILIATE_DOWNLOADS_DIR):
        for f in os.listdir(AFFILIATE_DOWNLOADS_DIR):
            lower = f.lower()
            is_video = lower.endswith((".mp4", ".mov", ".mkv", ".webm"))
            is_output_img = (
                lower.endswith((".png", ".jpg", ".jpeg", ".webp"))
                and not lower.startswith("frame_extract_")
            )
            if (is_video or is_output_img) and not f.startswith("."):
                fpath = os.path.join(AFFILIATE_DOWNLOADS_DIR, f)
                if not os.path.isfile(fpath):
                    continue
                mtime = os.path.getmtime(fpath)
                rows.append(
                    (
                        mtime,
                        {
                            "id": f,
                            "filename": f,
                            "media_type": "image" if is_output_img else "video",
                            "size": os.path.getsize(fpath),
                            "mtime": mtime,
                            "created_at": datetime.fromtimestamp(mtime).strftime("%H:%M %d/%m/%Y"),
                            "url": f"/api/affiliate/output-file/{f}",
                        },
                    )
                )
    rows.sort(key=lambda item: item[0], reverse=True)
    return {"outputs": [item[1] for item in rows]}


@router.get("/api/affiliate/watcher/status")
def get_downloads_watcher_status():
    return {"status": "success", "watcher": downloads_watcher.get_status()}


@router.post("/api/affiliate/watcher/config")
def update_downloads_watcher_config(payload: dict):
    data = payload or {}
    watcher = downloads_watcher.reconfigure(
        enabled=data.get("watch_enabled") if "watch_enabled" in data else None,
        watch_dir=data.get("watch_dir") if "watch_dir" in data else None,
        auto_mux_audio=data.get("watch_auto_mux_audio") if "watch_auto_mux_audio" in data else None,
        include_images=data.get("watch_include_images") if "watch_include_images" in data else None,
    )
    return {"status": "success", "watcher": watcher, "settings": load_affiliate_settings()}


@router.post("/api/affiliate/watcher/import")
def import_from_downloads_folder(payload: dict):
    data = payload or {}
    filename = str(data.get("filename") or "").strip()
    if not filename:
        raise HTTPException(status_code=400, detail="Thiếu tên file cần nhập từ Downloads.")
    audio_file = str(data.get("audio_file") or "").strip()
    try:
        imported = downloads_watcher.import_candidate(filename, audio_filename=audio_file)
        return {"status": "success", "imported": imported}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Nhập file lỗi: {exc}")


@router.post("/api/affiliate/outputs/upload")
async def upload_affiliate_outputs(
    files: list[UploadFile] = File(...),
    audio_file: str = Form(""),
):
    saved = []
    try:
        for file in files:
            content = await file.read()
            item = save_uploaded_output(
                file.filename or "flow_output.mp4",
                content,
                audio_filename=str(audio_file or "").strip(),
            )
            saved.append(item)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Tải thành phẩm lỗi: {exc}")
    return {"status": "success", "saved": saved}


@router.post("/api/affiliate/output-file/{filename}/mux-audio")
def mux_audio_on_output(filename: str, payload: dict):
    audio_file = str((payload or {}).get("audio_file") or "").strip()
    if not audio_file:
        raise HTTPException(status_code=400, detail="Hãy chọn file Voice Audio để ghép.")
    try:
        return mux_existing_output(filename, audio_file)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Ghép voice lỗi: {exc}")


@router.post("/api/affiliate/output-file/{filename}/rename")
def rename_affiliate_output(filename: str, payload: dict):
    new_name = str((payload or {}).get("new_name") or "").strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="Tên file mới không được để trống.")
    try:
        return rename_existing_output(filename, new_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/api/affiliate/output-file/{filename}")
def serve_affiliate_output_file(filename: str):
    try:
        file_path = safe_join_under(AFFILIATE_DOWNLOADS_DIR, filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid output filename")
    if not os.path.exists(file_path) or not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File video kết quả không tồn tại")
    mime_type, _ = mimetypes.guess_type(file_path)
    return FileResponse(file_path, media_type=mime_type or "video/mp4")


@router.delete("/api/affiliate/output-file/{filename}")
def delete_affiliate_output_file(filename: str):
    try:
        file_path = safe_join_under(AFFILIATE_DOWNLOADS_DIR, filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid output filename")
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File video kết quả không tồn tại")
    os.remove(file_path)
    return {"status": "success", "deleted": filename}


@router.get("/api/affiliate/logs")
def get_affiliate_live_logs(limit: int = 120):
    return {"status": "success", "logs": get_affiliate_logs(limit=limit)}


@router.get("/api/affiliate/queue-status")
def get_affiliate_queue_status():
    return affiliate_queue_service.get_status()


@router.post("/api/affiliate/start-render")
def add_affiliate_render_job(job: dict):
    try:
        queued = affiliate_queue_service.enqueue_job(job or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "queued", "job": queued}


@router.post("/api/affiliate/start-render-batch")
def add_affiliate_render_batch(payload: dict):
    data = payload or {}
    jobs = data.get("jobs")
    try:
        queued = affiliate_queue_service.enqueue_batch(jobs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    saved_settings = None
    if "job_cooldown_sec" in data and data.get("job_cooldown_sec") is not None:
        saved_settings = save_affiliate_settings({"job_cooldown_sec": data.get("job_cooldown_sec")})
    cooldown = (
        saved_settings["job_cooldown_sec"]
        if saved_settings is not None
        else load_affiliate_settings().get("job_cooldown_sec", 0)
    )
    return {"status": "queued", "count": len(queued), "jobs": queued, "job_cooldown_sec": cooldown}


@router.delete("/api/affiliate/queue/{job_id}")
def delete_affiliate_queue_job(job_id: str):
    removed = affiliate_queue_service.remove_job(job_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Không thể xóa job (không tồn tại hoặc đang chạy).")
    return {"status": "deleted", "id": job_id}


@router.post("/api/affiliate/queue/clear")
def clear_finished_affiliate_jobs():
    cleared = affiliate_queue_service.clear_finished()
    return {"status": "success", "cleared": cleared}


@router.post("/api/affiliate/start")
def start_affiliate_rendering():
    return affiliate_queue_service.start()


@router.post("/api/affiliate/stop")
def stop_affiliate_rendering():
    return affiliate_queue_service.stop()
