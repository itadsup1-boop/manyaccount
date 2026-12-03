"""Facebook Page & Group sources, auth, voice, review queue, and pipeline routes (`/api/facebook/*`)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from typing import Any
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from apps.creator_facebook.facebook_pipeline.source_config import (
    is_group_url,
    save_page_source_channel_override,
)

from adsup_central_hub.backend.core.deps import (
    PROJECT_ROOT,
    facebook_auth_manager,
    facebook_group_review_service,
    supabase_client,
)
from adsup_central_hub.backend.core.process_manager import register_process
from adsup_central_hub.backend.services.facebook_group_sources import (
    normalize_group_api_source,
    prepare_group_api_source_payload,
)
from adsup_central_hub.backend.services.facebook_sources import (
    normalize_api_source,
    prepare_api_source_payload,
)

router = APIRouter(tags=["facebook"])

FACEBOOK_DEFAULT_TARGET_CHANNEL = "Adsupnews"

# Independent Facebook Pipeline Processes for Page & Group
fb_page_process = None
fb_page_logs: list[str] = ["[Hệ thống] Sẵn sàng khởi động Tool Facebook Page..."]

fb_group_process = None
fb_group_logs: list[str] = ["[Hệ thống] Sẵn sàng khởi động Tool Facebook Group..."]


def normalize_facebook_source(source):
    return normalize_api_source(source)


@router.get("/api/facebook/sources")
def get_facebook_sources():
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        res = supabase_client.table("facebook_sources").select("*").order("created_at").execute()
        return [normalize_facebook_source(item) for item in (res.data or [])]
    except Exception as e:
        return {"error": str(e)}


@router.get("/api/facebook/group-sources")
def get_facebook_group_sources():
    if not supabase_client:
        return {"error": "Supabase not initialized"}
    try:
        result = (
            supabase_client.table("facebook_group_sources")
            .select("*")
            .order("created_at")
            .execute()
        )
        return [normalize_group_api_source(item) for item in (result.data or [])]
    except Exception as error:
        return {"error": str(error)}


@router.get("/api/facebook/auth/status")
def get_facebook_auth_status(channel_id: str = ""):
    return facebook_auth_manager.status(channel_id or None)


@router.post("/api/facebook/auth/login")
def start_facebook_auth_login(channel_id: str = ""):
    try:
        return facebook_auth_manager.start_login(channel_id or None)
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/api/facebook/auth/cookies")
def import_facebook_via_cookies(payload: dict):
    raw_cookies = str(payload.get("cookies") or "").strip()
    channel_id = str(payload.get("channel_id") or "").strip()
    try:
        return facebook_auth_manager.import_cookies(raw_cookies, channel_id=channel_id or None)
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/api/facebook/voice")
def get_facebook_voice():
    project_root = PROJECT_ROOT
    settings_path = os.path.join(project_root, "apps", "creator_facebook", "data", "global_voice_settings.json")
    if os.path.exists(settings_path):
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return {"Tích cực": "", "Trung tính": "", "Cảnh báo": "", "Đồng cảm": ""}


@router.post("/api/facebook/voice")
async def update_facebook_voice(request: Request):
    try:
        data = await request.json()
        project_root = PROJECT_ROOT
        settings_path = os.path.join(project_root, "apps", "creator_facebook", "data", "global_voice_settings.json")
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


def _strip_missing_column_and_retry(table_name: str, action: str, payload: dict, row_id: Any = None):
    current_payload = dict(payload)
    for _ in range(4):
        try:
            if action == "insert":
                return supabase_client.table(table_name).insert(current_payload).execute()
            return supabase_client.table(table_name).update(current_payload).eq("id", row_id).execute()
        except Exception as err:
            err_str = str(err)
            removed = False
            for col in ("id_tiktok", "hide_chrome", "extra_content"):
                if col in current_payload and (col in err_str or "42703" in err_str or "PGRST204" in err_str):
                    current_payload.pop(col, None)
                    removed = True
            if not removed:
                raise
    if action == "insert":
        return supabase_client.table(table_name).insert(current_payload).execute()
    return supabase_client.table(table_name).update(current_payload).eq("id", row_id).execute()


def _upsert_one_page_source(data: dict, *, allow_overwrite_duplicate: bool = True) -> list[dict]:
    target_channel = str(data.get("id_tiktok") or "Adsupnews").strip() or "Adsupnews"
    save_page_source_channel_override(
        data.get("source_url"),
        target_channel,
        hide_chrome=data.get("hide_chrome"),
    )
    existing = (
        supabase_client.table("facebook_sources")
        .select("*")
        .eq("source_url", data["source_url"])
        .eq("is_active", True)
        .limit(10)
        .execute()
    )
    matched_row = None
    for row in existing.data or []:
        norm_row = normalize_facebook_source(row)
        if norm_row.get("id_tiktok") == target_channel or "id_tiktok" not in row:
            matched_row = row
            break

    if matched_row:
        res = _strip_missing_column_and_retry(
            "facebook_sources", "update", data, row_id=matched_row["id"]
        )
        rows = [normalize_facebook_source(r) for r in (res.data or [matched_row])]
        for r in rows:
            save_page_source_channel_override(
                r.get("source_url"),
                target_channel,
                hide_chrome=data.get("hide_chrome"),
                source_id=r.get("id"),
            )
            r["id_tiktok"] = target_channel
        return rows

    try:
        res = _strip_missing_column_and_retry("facebook_sources", "insert", data)
    except Exception as insert_err:
        if "23505" in str(insert_err) or "duplicate key" in str(insert_err).lower():
            existing_any = (
                supabase_client.table("facebook_sources")
                .select("*")
                .eq("source_url", data["source_url"])
                .limit(1)
                .execute()
            )
            if existing_any.data:
                res = _strip_missing_column_and_retry(
                    "facebook_sources",
                    "update",
                    data,
                    row_id=existing_any.data[0]["id"],
                )
            else:
                raise
        else:
            raise
    rows = [normalize_facebook_source(r) for r in (res.data or [])]
    for r in rows:
        save_page_source_channel_override(
            r.get("source_url"),
            target_channel,
            hide_chrome=data.get("hide_chrome"),
            source_id=r.get("id"),
        )
        r["id_tiktok"] = target_channel
    return rows


def _upsert_one_group_source(data: dict) -> list[dict]:
    target_channel = str(data.get("id_tiktok") or "Adsupnews").strip() or "Adsupnews"
    existing = (
        supabase_client.table("facebook_group_sources")
        .select("*")
        .eq("source_url", data["source_url"])
        .limit(10)
        .execute()
    )
    matched_row = next(
        (
            r
            for r in (existing.data or [])
            if str(r.get("id_tiktok") or "Adsupnews").strip() == target_channel
        ),
        None,
    )
    if matched_row:
        result = _strip_missing_column_and_retry(
            "facebook_group_sources", "update", data, row_id=matched_row["id"]
        )
        return result.data or []
    try:
        result = _strip_missing_column_and_retry("facebook_group_sources", "insert", data)
    except Exception as insert_err:
        if "23505" in str(insert_err) or "duplicate key" in str(insert_err).lower():
            existing_any = (
                supabase_client.table("facebook_group_sources")
                .select("id")
                .eq("source_url", data["source_url"])
                .limit(1)
                .execute()
            )
            if existing_any.data:
                result = _strip_missing_column_and_retry(
                    "facebook_group_sources",
                    "update",
                    data,
                    row_id=existing_any.data[0]["id"],
                )
            else:
                raise
        else:
            raise
    return result.data or []


def _save_mixed_facebook_sources(raw_payload: Any) -> dict:
    raw_items = (
        raw_payload.get("items")
        if isinstance(raw_payload, dict) and isinstance(raw_payload.get("items"), list)
        else [raw_payload]
    )
    if not raw_items:
        raise ValueError("Danh sách nguồn Facebook trống.")

    saved_rows = []
    page_count = 0
    group_count = 0
    for item in raw_items:
        raw_url = str((item or {}).get("source_url") or "").strip()
        if is_group_url(raw_url):
            prepared = prepare_group_api_source_payload(item)
            rows = _upsert_one_group_source(prepared)
            group_count += 1
        else:
            prepared = prepare_api_source_payload(item)
            rows = _upsert_one_page_source(
                prepared,
                allow_overwrite_duplicate=(len(raw_items) > 1),
            )
            page_count += 1
        saved_rows.extend(rows)

    return {
        "status": "success",
        "data": saved_rows,
        "count": len(saved_rows),
        "page_count": page_count,
        "group_count": group_count,
    }


@router.post("/api/facebook/sources")
async def add_facebook_source(request: Request):
    if not supabase_client:
        return {"error": "Supabase not initialized"}
    try:
        return _save_mixed_facebook_sources(await request.json())
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        return {"error": str(e)}


@router.put("/api/facebook/sources/{source_id}")
async def update_facebook_source(source_id: str, request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        data = prepare_api_source_payload(await request.json(), partial=True)
        if "id_tiktok" in data or "hide_chrome" in data:
            save_page_source_channel_override(
                data.get("source_url"),
                data.get("id_tiktok", "Adsupnews"),
                hide_chrome=data.get("hide_chrome"),
                source_id=source_id,
            )
        res = _strip_missing_column_and_retry(
            "facebook_sources", "update", data, row_id=source_id
        )
        return {"status": "success", "data": res.data}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        return {"error": str(e)}


@router.delete("/api/facebook/sources/{source_id}")
def delete_facebook_source(source_id: str):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        res = supabase_client.table("facebook_sources").delete().eq("id", source_id).execute()
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/facebook/group-sources")
async def add_facebook_group_source(request: Request):
    if not supabase_client:
        return {"error": "Supabase not initialized"}
    try:
        return _save_mixed_facebook_sources(await request.json())
    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        return {"error": str(error)}


@router.put("/api/facebook/group-sources/{source_id}")
async def update_facebook_group_source(source_id: str, request: Request):
    if not supabase_client:
        return {"error": "Supabase not initialized"}
    try:
        data = prepare_group_api_source_payload(
            await request.json(), partial=True
        )
        result = _strip_missing_column_and_retry(
            "facebook_group_sources", "update", data, row_id=source_id
        )
        return {"status": "success", "data": result.data}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        return {"error": str(error)}


@router.delete("/api/facebook/group-sources/{source_id}")
def delete_facebook_group_source(source_id: str):
    if not supabase_client:
        return {"error": "Supabase not initialized"}
    try:
        supabase_client.table("facebook_group_sources").delete().eq(
            "id", source_id
        ).execute()
        return {"status": "success"}
    except Exception as error:
        return {"error": str(error)}


@router.get("/api/facebook/group-review")
def get_facebook_group_review_queue():
    try:
        return facebook_group_review_service.list_pending()
    except Exception as error:
        return {"error": str(error)}


@router.get("/api/facebook/group-review/{review_id}/video")
def get_facebook_group_review_video(review_id: str):
    try:
        return FileResponse(
            facebook_group_review_service.video_path(review_id),
            media_type="video/mp4",
        )
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/api/facebook/group-review/{review_id}/approve")
def approve_facebook_group_review(review_id: str):
    try:
        return facebook_group_review_service.approve(review_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/api/facebook/group-review/{review_id}/reject")
def reject_facebook_group_review(review_id: str):
    try:
        return facebook_group_review_service.reject(review_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


def read_fb_logs(process, source_scope: str):
    target_logs = fb_group_logs if source_scope == "group" else fb_page_logs
    for line in iter(process.stdout.readline, ""):
        line = line.strip()
        if line:
            target_logs.append(line)
            if len(target_logs) > 200:
                target_logs.pop(0)


@router.post("/api/facebook/start")
def start_facebook_tool(source_scope: str = "page", channels: str = ""):
    global fb_page_process, fb_group_process, fb_page_logs, fb_group_logs
    if source_scope not in {"page", "group"}:
        raise HTTPException(status_code=422, detail="source_scope không hợp lệ")

    proc = fb_group_process if source_scope == "group" else fb_page_process
    if proc and proc.poll() is None:
        return {"status": "error", "message": f"Pipeline {source_scope.upper()} đang chạy rồi."}

    clean_channels = ",".join(
        ch.strip() for ch in str(channels or "").split(",") if ch.strip()
    )
    scope_label = "Group" if source_scope == "group" else "Page"
    channel_label = clean_channels.replace(",", ", ") if clean_channels else "Tất cả các kênh"
    logs = fb_group_logs if source_scope == "group" else fb_page_logs
    logs.clear()
    logs.append(f"[Hệ thống] Đang khởi động pipeline Facebook {scope_label} (Kênh: {channel_label})...")

    project_root = PROJECT_ROOT
    python_exe = sys.executable
    
    cmd = [
        python_exe,
        "-u",
        "fb_pipeline.py",
        "start",
        "--source-scope",
        source_scope,
    ]
    if clean_channels:
        cmd.extend(["--channels", clean_channels])
    new_proc = subprocess.Popen(
        cmd,
        cwd=os.path.join(project_root, "apps", "creator_facebook"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        bufsize=1
    )
    if source_scope == "group":
        fb_group_process = new_proc
    else:
        fb_page_process = new_proc

    register_process(f"fb_{source_scope}_process", new_proc)
    threading.Thread(target=read_fb_logs, args=(new_proc, source_scope), daemon=True).start()
    return {
        "status": "started",
        "message": f"Facebook {scope_label} tool started",
        "source_scope": source_scope,
        "channels": clean_channels,
    }


@router.post("/api/facebook/start_once")
def start_once_facebook_tool(source_scope: str = "page", channels: str = ""):
    global fb_page_process, fb_group_process, fb_page_logs, fb_group_logs
    if source_scope not in {"page", "group"}:
        raise HTTPException(status_code=422, detail="source_scope không hợp lệ")

    proc = fb_group_process if source_scope == "group" else fb_page_process
    if proc and proc.poll() is None:
        return {"status": "error", "message": f"Pipeline {source_scope.upper()} đang chạy rồi."}

    clean_channels = ",".join(
        ch.strip() for ch in str(channels or "").split(",") if ch.strip()
    )
    scope_label = "Group" if source_scope == "group" else "Page"
    channel_label = clean_channels.replace(",", ", ") if clean_channels else "Tất cả các kênh"
    logs = fb_group_logs if source_scope == "group" else fb_page_logs
    logs.clear()
    logs.append(f"[Hệ thống] Đang chạy 1 lần pipeline Facebook {scope_label} (Kênh: {channel_label})...")

    project_root = PROJECT_ROOT
    python_exe = sys.executable
    
    cmd = [
        python_exe,
        "-u",
        "fb_pipeline.py",
        "run-once",
        "--source-scope",
        source_scope,
    ]
    if clean_channels:
        cmd.extend(["--channels", clean_channels])
    new_proc = subprocess.Popen(
        cmd,
        cwd=os.path.join(project_root, "apps", "creator_facebook"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        bufsize=1
    )
    if source_scope == "group":
        fb_group_process = new_proc
    else:
        fb_page_process = new_proc

    register_process(f"fb_{source_scope}_process", new_proc)
    threading.Thread(target=read_fb_logs, args=(new_proc, source_scope), daemon=True).start()
    return {
        "status": "started",
        "message": f"Facebook {scope_label} run-once started",
        "source_scope": source_scope,
        "channels": clean_channels,
    }


@router.post("/api/facebook/stop")
def stop_facebook_tool(source_scope: str = Query(default="all")):
    global fb_page_process, fb_group_process, fb_page_logs, fb_group_logs
    stopped = []
    if source_scope in {"page", "all"} and fb_page_process and fb_page_process.poll() is None:
        fb_page_process.terminate()
        fb_page_process = None
        register_process("fb_page_process", None)
        fb_page_logs.append("[Hệ thống] Đã dừng an toàn Pipeline Page.")
        stopped.append("page")

    if source_scope in {"group", "all"} and fb_group_process and fb_group_process.poll() is None:
        fb_group_process.terminate()
        fb_group_process = None
        register_process("fb_group_process", None)
        fb_group_logs.append("[Hệ thống] Đã dừng an toàn Pipeline Group.")
        stopped.append("group")

    return {"status": "stopped", "stopped": stopped}


@router.get("/api/facebook/logs")
def get_facebook_logs():
    page_running = fb_page_process is not None and fb_page_process.poll() is None
    group_running = fb_group_process is not None and fb_group_process.poll() is None
    return {
        "page": {
            "is_running": page_running,
            "logs": fb_page_logs,
        },
        "group": {
            "is_running": group_running,
            "logs": fb_group_logs,
        },
        "is_running": page_running or group_running,
        "logs": fb_page_logs if page_running or not group_running else fb_group_logs,
        "source_scope": "page" if page_running else ("group" if group_running else "")
    }
