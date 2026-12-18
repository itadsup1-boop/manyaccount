"""Article News pipeline, production jobs, storyboard/render, and channel config routes (`/api/article/*`)."""

from __future__ import annotations

import json
import mimetypes
import os
import subprocess
import sys
import threading
from typing import Any
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from adsup_central_hub.backend.core.auth_service import (
    allowed_channels_for_user,
    assert_channel_access,
    can_access_channel,
    ensure_channel_claimable_or_owned,
    get_request_user,
    is_admin_user,
    list_user_library_files,
)
from adsup_central_hub.backend.services import production_jobs
from adsup_central_hub.backend.core.deps import (
    ARTICLE_PROCESSED_LINKS_CONFIG_KEY,
    DEFAULT_CONTENT_PROFILE,
    ENV_FILE,
    PROJECT_ROOT,
    extract_operator_overrides,
    get_synced_content_profile,
    merge_content_profiles,
    run_supabase_query,
    save_tiktok_content_profile,
    supabase_client,
)
from adsup_central_hub.backend.core.process_manager import register_process
from shared.core.locked_script import build_storyboard, validate_locked_script

router = APIRouter(tags=["article"])

pipeline_process = None
pipeline_logs: list[str] = ["[Hệ thống] Sẵn sàng khởi động Tool Tin Tức..."]

# Per-customer isolated Article pipeline processes and log buffers
_user_pipeline_processes: dict[str, Any] = {}
_user_pipeline_logs: dict[str, list[str]] = {}


def _stream_logs_to_buffer(process, buffer: list[str]) -> None:
    for line in iter(process.stdout.readline, ""):
        line = line.strip()
        if line:
            buffer.append(line)
            if len(buffer) > 200:
                buffer.pop(0)


def read_logs(process):
    global pipeline_logs
    _stream_logs_to_buffer(process, pipeline_logs)


def _build_user_pipeline_env(user: dict | None) -> dict[str, str]:
    env = os.environ.copy()
    if user and not is_admin_user(user):
        drive_folder_id = str(user.get("drive_folder_id") or "").strip()
        sheet_id = str(user.get("sheet_id") or "").strip()
        if drive_folder_id:
            env["DRIVE_FOLDER_ID"] = drive_folder_id
            env["GDRIVE_FOLDER_ID"] = drive_folder_id
        if sheet_id:
            env["SPREADSHEET_ID"] = sheet_id
            env["GOOGLE_SHEET_ID"] = sheet_id
    return env


def _require_job_access(user: dict | None, job_id: str) -> dict:
    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    assert_channel_access(user, str(meta.get("channel_id") or ""))
    return meta


@router.get("/api/article/sources")
def get_article_sources(request: Request):
    if not supabase_client:
        return {"error": "Supabase client not initialized"}
    try:
        user = get_request_user(request)
        res = run_supabase_query(
            lambda: supabase_client.table("article_sources").select("*").execute()
        )
        return [
            row for row in (res.data or [])
            if can_access_channel(user, str((row or {}).get("id_tiktok") or ""))
        ]
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/article/sources")
async def add_article_source(request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        user = get_request_user(request)
        data = await request.json()
        ensure_channel_claimable_or_owned(
            user, str(data.get("id_tiktok") or ""), supabase_client
        )
        res = supabase_client.table("article_sources").insert(data).execute()
        return {"status": "success", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}


@router.put("/api/article/sources/{source_id}")
async def update_article_source(source_id: int, request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        user = get_request_user(request)
        if user is not None and not is_admin_user(user):
            existing = (
                supabase_client.table("article_sources")
                .select("id,id_tiktok")
                .eq("id", source_id)
                .limit(1)
                .execute()
            )
            if not existing.data:
                raise HTTPException(status_code=404, detail="Không tìm thấy nguồn báo.")
            assert_channel_access(user, str(existing.data[0].get("id_tiktok") or ""))

        data = await request.json()
        if "id_tiktok" in data and user is not None and not is_admin_user(user):
            ensure_channel_claimable_or_owned(
                user, str(data.get("id_tiktok") or ""), supabase_client
            )
        res = supabase_client.table("article_sources").update(data).eq("id", source_id).execute()
        return {"status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}


@router.delete("/api/article/sources/{source_id}")
def delete_article_source(source_id: int, request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        user = get_request_user(request)
        if user is not None and not is_admin_user(user):
            existing = (
                supabase_client.table("article_sources")
                .select("id,id_tiktok")
                .eq("id", source_id)
                .limit(1)
                .execute()
            )
            if not existing.data:
                raise HTTPException(status_code=404, detail="Không tìm thấy nguồn báo.")
            assert_channel_access(user, str(existing.data[0].get("id_tiktok") or ""))
        res = supabase_client.table("article_sources").delete().eq("id", source_id).execute()
        return {"status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}


def _start_article_for_user(user: dict | None, *, run_once: bool) -> dict:
    global pipeline_process, pipeline_logs
    project_root = PROJECT_ROOT
    python_exe = sys.executable

    if user is None or is_admin_user(user):
        if pipeline_process and pipeline_process.poll() is None:
            return (
                {"status": "running"}
                if run_once
                else {"status": "error", "message": "Pipeline is already running"}
            )
        pipeline_logs = [
            "[Hệ thống] Đang chạy Tool Tin Tức (Chạy 1 Lần)..."
            if run_once
            else "[Hệ thống] Đang khởi động tiến trình ngầm..."
        ]
        if run_once:
            cmd = [python_exe, "-u", "article_pipeline_core.py", "--run-once"]
            cwd = os.path.join(project_root, "apps", "creator_article")
        else:
            cmd = [python_exe, "-u", "apps/creator_article/article_pipeline_core.py", "start"]
            cwd = project_root
        pipeline_process = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            bufsize=1,
        )
        register_process("pipeline_process", pipeline_process)
        threading.Thread(target=read_logs, args=(pipeline_process,), daemon=True).start()
        return {"status": "started", "message": "Article tool started"}

    username = user["username"]
    owned = sorted(allowed_channels_for_user(user) or set())
    if not owned:
        return {
            "status": "error",
            "message": "Bạn chưa có kênh nào. Hãy thêm kênh mới trước khi chạy Tool Tin Tức.",
        }

    existing_proc = _user_pipeline_processes.get(username)
    if existing_proc and existing_proc.poll() is None:
        return (
            {"status": "running"}
            if run_once
            else {"status": "error", "message": "Pipeline của bạn đang chạy rồi."}
        )

    channels_csv = ",".join(owned)
    logs_buf = [
        f"[Hệ thống] Đang chạy Tool Tin Tức cho kênh của bạn ({channels_csv})..."
        if not run_once
        else f"[Hệ thống] Đang chạy 1 lượt Tool Tin Tức cho kênh của bạn ({channels_csv})..."
    ]
    _user_pipeline_logs[username] = logs_buf

    if run_once:
        cmd = [python_exe, "-u", "article_pipeline_core.py", "--run-once", "--channels", channels_csv]
        cwd = os.path.join(project_root, "apps", "creator_article")
    else:
        cmd = [python_exe, "-u", "apps/creator_article/article_pipeline_core.py", "start", "--channels", channels_csv]
        cwd = project_root

    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=_build_user_pipeline_env(user),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        bufsize=1,
    )
    _user_pipeline_processes[username] = proc
    register_process(f"user:{username}:article", proc)
    threading.Thread(
        target=_stream_logs_to_buffer, args=(proc, logs_buf), daemon=True
    ).start()
    return {"status": "started", "message": f"Article tool started for {channels_csv}"}


@router.post("/api/article/start")
def start_article_tool(request: Request):
    return _start_article_for_user(get_request_user(request), run_once=False)


@router.post("/api/article/stop")
def stop_article_tool(request: Request):
    global pipeline_process, pipeline_logs
    user = get_request_user(request)
    if user is None or is_admin_user(user):
        if pipeline_process and pipeline_process.poll() is None:
            pipeline_process.terminate()
            pipeline_process = None
            register_process("pipeline_process", None)
            pipeline_logs.append("[Hệ thống] Đã gửi lệnh dừng an toàn (Terminate).")
            return {"status": "stopped", "message": "Article tool stopped"}
        return {"status": "error", "message": "No running pipeline found"}

    username = user["username"]
    proc = _user_pipeline_processes.get(username)
    if proc and proc.poll() is None:
        proc.terminate()
        _user_pipeline_processes.pop(username, None)
        register_process(f"user:{username}:article", None)
        _user_pipeline_logs.setdefault(username, []).append(
            "[Hệ thống] Đã gửi lệnh dừng an toàn cho pipeline của bạn."
        )
        return {"status": "stopped", "message": "Article tool stopped"}
    return {"status": "error", "message": "Không có pipeline nào của bạn đang chạy."}


@router.post("/api/article/start_once")
def start_article_pipeline_once(request: Request):
    return _start_article_for_user(get_request_user(request), run_once=True)


@router.get("/api/article/logs")
def get_article_logs(request: Request):
    user = get_request_user(request)
    if user is None or is_admin_user(user):
        is_running = pipeline_process is not None and pipeline_process.poll() is None
        return {"logs": pipeline_logs, "is_running": is_running}
    username = user["username"]
    proc = _user_pipeline_processes.get(username)
    is_running = proc is not None and proc.poll() is None
    logs = _user_pipeline_logs.get(
        username, ["[Hệ thống] Sẵn sàng khởi động Tool Tin Tức cho các kênh của bạn..."]
    )
    return {"logs": logs, "is_running": is_running}


@router.get("/api/article/processed-links")
def get_article_processed_links(request: Request, limit: int = 300, search: str = ""):
    if not supabase_client:
        return {"error": "Supabase not initialized"}
    try:
        user = get_request_user(request)
        customer_only = user is not None and not is_admin_user(user)
        safe_limit = max(1, min(int(limit or 300), 1000))
        search_text = str(search or "").strip().lower()
        project_root = PROJECT_ROOT
        fallback_path = os.path.join(project_root, "data", "article_processed_links.json")

        raw_items = []

        if not customer_only:
            try:
                res = supabase_client.table("processed_links").select("*").limit(1000).execute()
                for item in res.data or []:
                    if isinstance(item, dict) and str(item.get("url") or "").strip():
                        row = dict(item)
                        row.setdefault("source", "processed_links")
                        raw_items.append(row)
            except Exception:
                pass

            try:
                if os.path.exists(fallback_path):
                    with open(fallback_path, "r", encoding="utf-8") as f:
                        local_data = json.load(f)
                    if isinstance(local_data, list):
                        for item in local_data:
                            if isinstance(item, str):
                                row = {"url": item.strip(), "source": "local_fallback"}
                            elif isinstance(item, dict):
                                row = dict(item)
                                row.setdefault("source", "local_fallback")
                            else:
                                continue
                            if str(row.get("url") or "").strip():
                                raw_items.append(row)
            except Exception:
                pass

            try:
                db_res = supabase_client.table("system_configs").select("config_value").eq("config_name", ARTICLE_PROCESSED_LINKS_CONFIG_KEY).execute()
                db_links = (db_res.data or [{}])[0].get("config_value") or []
                if isinstance(db_links, list):
                    for link in db_links:
                        clean_link = str(link or "").strip()
                        if clean_link:
                            raw_items.append({"url": clean_link, "source": "system_configs"})
            except Exception:
                pass

        try:
            sources_res = supabase_client.table("article_sources").select("id,id_tiktok,category_url,last_article_url,created_at").execute()
            for source in sources_res.data or []:
                if customer_only and not can_access_channel(user, str(source.get("id_tiktok") or "")):
                    continue
                checkpoint_url = str(source.get("last_article_url") or "").strip()
                if checkpoint_url:
                    raw_items.append({
                        "url": checkpoint_url,
                        "source": "last_article_url",
                        "id_tiktok": source.get("id_tiktok"),
                        "category_url": source.get("category_url"),
                        "created_at": source.get("created_at"),
                    })
        except Exception:
            pass

        deduped = []
        seen = set()
        for item in raw_items:
            url = str(item.get("url") or "").strip()
            if not url or url in seen:
                continue
            if search_text and search_text not in url.lower():
                continue
            seen.add(url)
            deduped.append(item)

        deduped.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        items = deduped[:safe_limit]
        counts = {}
        for item in deduped:
            url = str(item.get("url") or "").strip()
            if url:
                counts[url] = counts.get(url, 0) + 1
        duplicates = [{"url": url, "count": count} for url, count in counts.items() if count > 1]

        return {"items": items, "count": len(items), "duplicates": duplicates, "search": search_text}
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/article/import-production-json")
async def import_production_json(
    request: Request,
    dry_run: bool = False,
    channel_id: str = "",
):
    """Nhận JSON kịch bản khoá (Article JSON v1), validate và lưu job.

    Body là chính object JSON. Sai schema trả 422 kèm danh sách lỗi, không
    ghi gì xuống đĩa. ``dry_run=true`` chỉ validate + trả storyboard.
    """
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body phải là JSON hợp lệ.")
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400, detail="Body phải là một JSON object, không phải mảng/chuỗi."
        )

    clean_channel = str(channel_id or "").replace("@", "").strip()
    if not clean_channel:
        clean_channel = str(
            payload.get("channel_id") or payload.get("id_tiktok") or ""
        ).replace("@", "").strip()

    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        if not clean_channel:
            raise HTTPException(
                status_code=400,
                detail="Vui lòng chọn kênh của bạn (channel_id) khi import kịch bản.",
            )
        assert_channel_access(user, clean_channel)

    profile = None
    if clean_channel:
        try:
            profile = get_synced_content_profile(clean_channel)
        except Exception:
            profile = None

    report = validate_locked_script(payload, profile=profile, channel_id=clean_channel)
    storyboard = build_storyboard(payload, report=report)
    from shared.core.evidence_gate import evaluate_evidence

    evidence_gate = evaluate_evidence(
        storyboard,
        source_text=str(payload.get("source_text") or payload.get("source_excerpt") or ""),
        source_url=str(payload.get("source_url") or ""),
        profile=profile,
    )
    body = {
        "ok": report.passed,
        "validation": report.to_dict(),
        "evidence_gate": evidence_gate.to_dict(),
        "storyboard": storyboard,
        "job_id": None,
        "created": False,
    }
    if not report.passed:
        return JSONResponse(status_code=422, content=body)
    if dry_run:
        return body

    try:
        job_id, created = production_jobs.save_job(
            payload,
            channel_id=clean_channel,
            validation=report.to_dict(),
            storyboard=storyboard,
            status="imported" if evidence_gate.passed else "needs_review",
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không lưu được job: {exc}")
    return {**body, "job_id": job_id, "created": created}


@router.get("/api/article/production-jobs")
def list_production_jobs(request: Request, limit: int = 50):
    user = get_request_user(request)
    if user is None or is_admin_user(user):
        return {"items": production_jobs.list_jobs(limit=limit)}
    # Load extra jobs before filtering so customer still gets up to `limit` of their own
    all_jobs = production_jobs.list_jobs(limit=max(limit * 4, 250))
    visible = [
        item for item in all_jobs
        if can_access_channel(user, str((item or {}).get("channel_id") or ""))
    ]
    return {"items": visible[:limit]}


@router.get("/api/article/production-jobs/{job_id}")
def get_production_job(job_id: str, request: Request):
    meta = _require_job_access(get_request_user(request), job_id)
    return {
        "job": meta,
        "validation": production_jobs.load_job_artifact(job_id, "validation") or {},
        "storyboard": production_jobs.load_job_artifact(job_id, "storyboard") or {},
    }


@router.get("/api/article/production-jobs/{job_id}/storyboard")
def get_production_job_storyboard(job_id: str, request: Request):
    _require_job_access(get_request_user(request), job_id)
    storyboard = production_jobs.load_job_artifact(job_id, "storyboard")
    if storyboard is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    return storyboard


@router.get("/api/article/production-jobs/{job_id}/source.json")
def get_production_job_source(job_id: str, request: Request):
    _require_job_access(get_request_user(request), job_id)
    source = production_jobs.load_job_artifact(job_id, "source")
    if source is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    return source


@router.post("/api/article/production-jobs/{job_id}/media-plan")
def create_production_job_media_plan(job_id: str, request: Request):
    """Tìm tư liệu Pexels cho từng beat và ghi media plan + manifest vào job."""
    from apps.creator_article.media_planner import plan_media_for_job

    meta = _require_job_access(get_request_user(request), job_id)
    if meta.get("passed") is False:
        raise HTTPException(
            status_code=409,
            detail="Job bị chặn bởi validation — phải sửa JSON và import lại trước khi tìm tư liệu.",
        )
    try:
        load_dotenv(ENV_FILE, override=True)
        result = plan_media_for_job(job_id)
    except ValueError as exc:
        if str(exc) == "JOB_NOT_FOUND":
            raise HTTPException(status_code=404, detail="Không tìm thấy job.")
        raise HTTPException(status_code=422, detail=f"Storyboard không hợp lệ: {exc}")
    except RuntimeError as exc:
        if str(exc) in (
            "SERPAPI_API_KEY_MISSING",
            "UNSPLASH_ACCESS_KEY_MISSING",
            "PEXELS_API_KEY_MISSING",
            "PIXABAY_API_KEY_MISSING",
        ):
            raise HTTPException(
                status_code=503,
                detail=(
                    "Chưa cấu hình nguồn tư liệu (SERPAPI_API_KEY, UNSPLASH_ACCESS_KEY, "
                    "PIXABAY_API_KEY, PEXELS_API_KEY hoặc STOCK_PROVIDER=wikimedia trong .env) — không thể tìm tư liệu."
                ),
            )
        raise HTTPException(status_code=502, detail=f"Lỗi tìm tư liệu: {exc}")

    plan_obj = result["plan"]
    plan_status = str(plan_obj.get("status") or "")
    if str(plan_obj.get("job_status") or "") == "media_required":
        job_status = "media_required"
    else:
        job_status = {
            "ready": "assets_ready",
            "partial": "assets_partial",
            "graphics_only": "graphics_only",
        }.get(plan_status)
    if job_status:
        production_jobs.set_job_status(job_id, job_status)
    return result


@router.post("/api/article/production-jobs/{job_id}/retry-media")
def retry_production_job_media(job_id: str, request: Request):
    """Tìm lại ảnh/video thật cho các beat đang media_required/missing/rejected (P4 #21)."""
    from apps.creator_article.media_planner import retry_missing_media_for_job

    _require_job_access(get_request_user(request), job_id)
    try:
        load_dotenv(ENV_FILE, override=True)
        return retry_missing_media_for_job(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Không thể tìm lại tư liệu: {exc}")


@router.post("/api/article/production-jobs/{job_id}/beats/{beat_number}/select-media")
async def select_manual_media_for_beat(job_id: str, beat_number: int, request: Request):
    """Operator chọn file ảnh/video thật cho một beat đang media_required (qua bộ lọc ảnh thật 6 lớp, P4 #20/#21)."""
    from apps.creator_article.media_planner import assign_manual_media_for_beat

    _require_job_access(get_request_user(request), job_id)
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body phải là JSON hợp lệ.")
    local_path = str(payload.get("local_path") or "").strip()
    if not local_path:
        raise HTTPException(status_code=400, detail="Thiếu trường local_path.")
    try:
        return assign_manual_media_for_beat(
            job_id,
            beat_number,
            local_path,
            source_url=str(payload.get("source_url") or ""),
            source_name=str(payload.get("source_name") or "operator_selected"),
            rights_status=str(payload.get("rights_status") or "owned"),
            description=str(payload.get("description") or ""),
            country=str(payload.get("country") or ""),
        )
    except ValueError as exc:
        msg = str(exc)
        status_code = 422 if msg.startswith("REAL_PHOTO_FILTER_REJECTED") else 404
        raise HTTPException(status_code=status_code, detail=msg)


@router.post("/api/article/production-jobs/{job_id}/validate-visual-plan")
def validate_production_job_visual_plan(job_id: str, request: Request):
    """Validate schema visual_plan đầy đủ trước render (P4 #18-#22)."""
    from shared.core.video.visual_plan import validate_visual_plan_schema

    _require_job_access(get_request_user(request), job_id)
    plan = production_jobs.load_job_artifact(job_id, "media_plan")
    if plan is None:
        raise HTTPException(status_code=404, detail="Job chưa có media plan.")
    job_dir = production_jobs._safe_job_dir(job_id)
    report = validate_visual_plan_schema(plan, require_media_ready=True, job_dir=job_dir)
    if report.get("job_status") == "media_required":
        production_jobs.set_job_status(job_id, "media_required")
    return report


@router.get("/api/article/production-jobs/{job_id}/media-plan")
def get_production_job_media_plan(job_id: str, request: Request):
    _require_job_access(get_request_user(request), job_id)
    plan = production_jobs.load_job_artifact(job_id, "media_plan")
    if plan is None:
        raise HTTPException(status_code=404, detail="Job chưa có media plan.")
    return plan


@router.get("/api/article/production-jobs/{job_id}/assets-manifest")
def get_production_job_assets_manifest(job_id: str, request: Request):
    _require_job_access(get_request_user(request), job_id)
    manifest = production_jobs.load_job_artifact(job_id, "assets_manifest")
    if manifest is None:
        raise HTTPException(status_code=404, detail="Job chưa có asset manifest.")
    return {"items": manifest}


def _block_graphics_only_render(job_id: str, *, allow_graphics_only: bool) -> None:
    """Ngăn xuất nhầm video toàn card hoặc thiếu media thật (P4 #21)."""
    from shared.core.video.visual_plan import evaluate_job_media_readiness

    plan = production_jobs.load_job_artifact(job_id, "media_plan") or {}
    manifest = production_jobs.load_job_artifact(job_id, "assets_manifest") or []
    job_dir = production_jobs._safe_job_dir(job_id)
    if not allow_graphics_only:
        readiness = evaluate_job_media_readiness(plan, manifest=manifest, job_dir=job_dir)
        if not readiness["ready_to_render"] and readiness["missing_media_beats"]:
            production_jobs.set_job_status(job_id, "media_required")
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Job ở trạng thái media_required: các beat {readiness['missing_media_beats']} "
                    "yêu cầu ảnh/video thật nhưng chưa có media đạt chuẩn. Hãy gọi /retry-media "
                    "hoặc chọn media thủ công trước khi render."
                ),
            )
    if plan.get("status") == "graphics_only" and not allow_graphics_only:
        raise HTTPException(
            status_code=409,
            detail=(
                "Media plan hiện không có B-roll/ảnh thật. Sửa visual_query để có ít nhất "
                "3 cảnh B-roll, kiểm tra PEXELS_API_KEY rồi bấm 'Tìm tư liệu' lại; hệ thống "
                "đã chặn xuất video toàn chữ."
            ),
        )


@router.post("/api/article/production-jobs/{job_id}/render-preview")
def render_production_job_preview(job_id: str, request: Request, allow_graphics_only: bool = False):
    """Render preview KHÔNG voice từ media plan hiện có (renderer mới, Giai đoạn 3)."""
    from apps.creator_article.video_renderer import render_preview

    meta = _require_job_access(get_request_user(request), job_id)
    if meta.get("passed") is False:
        raise HTTPException(
            status_code=409,
            detail="Job bị chặn bởi validation — phải sửa JSON và import lại trước khi render.",
        )
    _block_graphics_only_render(job_id, allow_graphics_only=allow_graphics_only)
    try:
        result = render_preview(job_id, allow_missing_media=allow_graphics_only)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("MEDIA_REQUIRED"):
            production_jobs.set_job_status(job_id, "media_required")
            raise HTTPException(status_code=409, detail=msg)
        if msg.startswith("VISUAL_PLAN_INVALID"):
            raise HTTPException(status_code=422, detail=msg)
        if msg.startswith("PROVENANCE_MISSING"):
            raise HTTPException(
                status_code=409,
                detail="Asset không có provenance trong manifest — bấm 'Tìm tư liệu' lại trước khi render.",
            )
        messages = {
            "JOB_NOT_FOUND": ("Không tìm thấy job.", 404),
            "STORYBOARD_MISSING": ("Job chưa có storyboard.", 422),
            "MEDIA_PLAN_MISSING": ("Job chưa có media plan — bấm 'Tìm tư liệu' trước khi render.", 422),
            "RENDER_PLAN_EMPTY": ("Không có segment nào để render.", 422),
        }
        detail, code = messages.get(msg, (f"Không render được: {exc}", 422))
        raise HTTPException(status_code=code, detail=detail)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    report = result["report"]
    production_jobs.set_job_status(job_id, "preview_ready")
    return {
        "ok": True,
        "output": report["output"],
        "mode": report["mode"],
        "segment_count": report["segment_count"],
        "total_planned_seconds": report["total_planned_seconds"],
        "probe": report["probe"],
        "warnings": report["warnings"],
        "preview_url": f"/api/article/production-jobs/{job_id}/preview.mp4",
    }


@router.get("/api/article/production-jobs/{job_id}/preview.mp4")
def get_production_job_preview_video(job_id: str, request: Request):
    from fastapi.responses import FileResponse

    _require_job_access(get_request_user(request), job_id)
    path = production_jobs.job_file_path(job_id, "preview.mp4")
    if path is None:
        raise HTTPException(status_code=404, detail="Job chưa có preview.mp4 — hãy render thử trước.")
    return FileResponse(path, media_type="video/mp4", filename=f"preview_{job_id}.mp4")


@router.post("/api/article/production-jobs/{job_id}/render-final")
def render_production_job_final(job_id: str, request: Request, allow_graphics_only: bool = False):
    """Dựng final.mp4 hoàn chỉnh: TTS + phụ đề + BGM/SFX (Giai đoạn 4).

    Lưu ý: gọi TTS voice.adsup.vn rồi encode lại toàn bộ video nên có thể mất
    vài phút — frontend phải hiển thị trạng thái đang chạy và không gửi lại.
    """
    from apps.creator_article.final_video import render_final_video

    meta = _require_job_access(get_request_user(request), job_id)
    if meta.get("passed") is False:
        raise HTTPException(
            status_code=409,
            detail="Job bị chặn bởi validation — phải sửa JSON và import lại trước khi dựng.",
        )
    _block_graphics_only_render(job_id, allow_graphics_only=allow_graphics_only)
    if meta.get("status") == "needs_review" and not meta.get("operator_approved"):
        raise HTTPException(
            status_code=409,
            detail=(
                "Job đang chờ duyệt: số liệu/tin rủi ro chưa có evidence hợp lệ. "
                "Bấm 'Duyệt' trên job (sau khi tự kiểm tra nguồn) để cho phép dựng."
            ),
        )
    try:
        result = render_final_video(job_id, allow_missing_media=allow_graphics_only)
    except ValueError as exc:
        message = str(exc)
        if message.startswith("MEDIA_REQUIRED"):
            production_jobs.set_job_status(job_id, "media_required")
            raise HTTPException(status_code=409, detail=message)
        if message.startswith("VISUAL_PLAN_INVALID"):
            raise HTTPException(status_code=422, detail=message)
        if message == "JOB_NOT_FOUND":
            raise HTTPException(status_code=404, detail="Không tìm thấy job.")
        if message == "STORYBOARD_MISSING":
            raise HTTPException(status_code=422, detail="Job chưa có storyboard.")
        if message == "MEDIA_PLAN_MISSING":
            raise HTTPException(
                status_code=422,
                detail="Job chưa có media plan — bấm 'Tìm tư liệu' trước khi dựng video.",
            )
        if message.startswith("PROVENANCE_MISSING"):
            raise HTTPException(
                status_code=409,
                detail="Asset không có provenance trong manifest — bấm 'Tìm tư liệu' lại trước khi dựng video.",
            )
        if message.startswith("QA_FAILED"):
            production_jobs.set_job_status(job_id, "qa_failed")
            raise HTTPException(
                status_code=422,
                detail=(
                    "Video không đạt quality gate: "
                    + message.split(": ", 1)[-1]
                    + ". Chi tiết trong final_report.json (mục video_qa) của job."
                ),
            )
        if message.startswith("TTS_FAILED"):
            raise HTTPException(
                status_code=502,
                detail=(
                    "Không tạo được voice từ voice.adsup.vn — video bị chặn thay vì xuất thiếu "
                    "câu mở đầu/kết. Kiểm tra VOICEBOX_API_KEY rồi thử lại. "
                    + message.split(": ", 1)[-1]
                ),
            )
        raise HTTPException(status_code=422, detail=f"Không dựng được: {message}")
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    report = result["report"]
    production_jobs.set_job_status(job_id, "final_ready")
    return {
        "ok": True,
        "output": report["output"],
        "mode": report["mode"],
        "segment_count": report["segment_count"],
        "voice": report["voice"],
        "bgm": report["bgm"],
        "subtitle": report["subtitle"],
        "sfx_count": report["sfx_count"],
        "probe": report["probe"],
        "video_qa": report.get("video_qa"),
        "warnings": report["warnings"],
        "final_url": f"/api/article/production-jobs/{job_id}/final.mp4",
    }


@router.get("/api/article/production-jobs/{job_id}/final.mp4")
def get_production_job_final_video(job_id: str, request: Request):
    from fastapi.responses import FileResponse

    _require_job_access(get_request_user(request), job_id)
    path = production_jobs.job_file_path(job_id, "final.mp4")
    if path is None:
        raise HTTPException(status_code=404, detail="Job chưa có final.mp4 — hãy bấm 'Dựng video' trước.")
    return FileResponse(path, media_type="video/mp4", filename=f"final_{job_id}.mp4")


@router.post("/api/article/production-jobs/{job_id}/approve")
def approve_production_job(job_id: str, request: Request):
    """Operator duyệt job đang needs_review (evidence đã tự kiểm tra bằng tay)."""
    user = get_request_user(request)
    _require_job_access(user, job_id)
    actor = str((user or {}).get("username") or "operator")
    meta = production_jobs.approve_job(job_id, actor=actor)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    return {"ok": True, "status": meta.get("status"), "operator_approved": True}


@router.get("/api/article/config/{channel_id}")
def get_channel_config(channel_id: str, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    import json
    project_root = PROJECT_ROOT
    config_path = os.path.join(project_root, "assets", "channels", channel_id, "config.json")
    
    cfg = {
        "text_y1": 0.73, "text_y2": 0.83, "text_w": 0.65, "text_x": 0,
        "text_size": 45, "text_color": "#ffffff", "text_stroke": 0,
        "text_stroke_color": "#000000", "text_align": "center",
        "text_font": "RobotoCondensed-Bold.ttf",
        "sub_margin_v": 150, "sub_font_size": 70, "sub_color": "#00ffff",
        "sub_margin_l": 60, "sub_margin_r": 60, "sub_highlight_color": "#ffd54a",
        "sub_stroke": 4, "sub_stroke_color": "#000000", "sub_align": "center",
        "text_position_mode": "manual",
        # Vị trí title khi video đã chuyển sang frame content (tỷ lệ 0-1 theo
        # chiều cao khung). 0 = tự tính thấp hơn vị trí ở frame title.
        "text_y_content": 0,
        "default_edit_mode": "full_ai_voiceover",
        "voice_speed": 1.03,
        "edit_mode_overrides": {},
        "custom_edit_modes": [],
        "tool_edit_modes": {},
        "source_edit_modes": {},
        "content_profile": dict(DEFAULT_CONTENT_PROFILE),
    }
    custom_config = {}
    
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                custom_config = json.load(f)
                cfg.update(custom_config)
        except:
            pass

    cfg["content_profile"] = merge_content_profiles(
        get_synced_content_profile(channel_id),
        custom_config.get("content_profile")
    )
            
    # Check for images locally
    channel_dir = os.path.join(project_root, "assets", "channels", channel_id)
    cfg["has_frame_intro"] = os.path.exists(os.path.join(channel_dir, "frame_intro.png")) and not cfg.get("frame_intro_disabled", False)
    cfg["frame_intro_name"] = cfg.get("frame_intro_name", "frame_intro.png")
    
    cfg["has_frame_content"] = os.path.exists(os.path.join(channel_dir, "frame_content.png")) and not cfg.get("frame_content_disabled", False)
    cfg["frame_content_name"] = cfg.get("frame_content_name", "frame_content.png")
    
    cfg["has_logo"] = os.path.exists(os.path.join(channel_dir, "logo.png")) and not cfg.get("logo_disabled", False)
    cfg["logo_name"] = cfg.get("logo_name", "logo.png")
    
    return cfg


@router.post("/api/article/config/{channel_id}")
async def save_channel_config(channel_id: str, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    import json
    import threading

    project_root = PROJECT_ROOT
    config_path = os.path.join(project_root, "assets", "channels", channel_id, "config.json")
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    try:
        data = await request.json()
        # Preserve existing per-tool / per-source mode assignments if caller omitted them
        if os.path.exists(config_path) and isinstance(data, dict):
            try:
                with open(config_path, "r", encoding="utf-8") as existing_fh:
                    existing_cfg = json.load(existing_fh)
                if isinstance(existing_cfg, dict):
                    for preserve_key in ("tool_edit_modes", "source_edit_modes"):
                        if preserve_key not in data or data.get(preserve_key) is None:
                            if isinstance(existing_cfg.get(preserve_key), dict):
                                data[preserve_key] = existing_cfg[preserve_key]
            except Exception:
                pass

        from shared.core.video.edit_mode_config import sanitize_edit_mode_config_payload

        sanitize_edit_mode_config_payload(data)
        content_profile = data.get("content_profile")
        if content_profile is not None and str(channel_id or "").strip():
            data["content_profile"] = extract_operator_overrides(
                channel_id,
                content_profile,
            )

        # 1) Ghi file local NGAY LẬP TỨC (atomic write <5ms) để không bao giờ mất cấu hình
        # khi mạng Supabase chậm hoặc Cloudflare timeout.
        tmp_path = f"{config_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        os.replace(tmp_path, config_path)

        # 2) Đồng bộ lên Supabase (content_profile + Storage) ở luồng nền để nút Lưu phản hồi tức thì.
        if supabase_client:
            profile_copy = dict(data["content_profile"]) if isinstance(data.get("content_profile"), dict) else None

            def _sync_cloud():
                try:
                    if profile_copy is not None and str(channel_id or "").strip():
                        save_tiktok_content_profile(channel_id, profile_copy)
                except Exception as prof_err:
                    print(f"⚠️ Cloud profile sync warning ({channel_id}): {prof_err}")
                try:
                    storage_path = f"channels/{channel_id}/config.json"
                    with open(config_path, "rb") as config_file:
                        try:
                            supabase_client.storage.from_("assets").upload(
                                storage_path, config_file, file_options={"upsert": True}
                            )
                        except Exception:
                            config_file.seek(0)
                            supabase_client.storage.from_("assets").update(
                                storage_path, config_file
                            )
                except Exception as cloud_error:
                    print(f"⚠️ Cloud storage sync warning ({channel_id}): {cloud_error}")

            threading.Thread(target=_sync_cloud, daemon=True).start()

        return {"status": "success", "saved_path": config_path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/article/edit-mode-usage/{channel_id}")
def get_edit_mode_usage(channel_id: str, request: Request):
    """Return real mapping of which tools & sources on `channel_id` are currently using each edit mode."""
    user = get_request_user(request)
    assert_channel_access(user, channel_id)
    is_admin = bool((user or {}).get("role") == "admin")

    import json
    from shared.core.video.edit_mode_config import load_channel_config_raw

    clean_ch = str(channel_id or "").strip().lstrip("@")
    clean_ch_lower = clean_ch.lower()
    ch_cfg = load_channel_config_raw(clean_ch, project_root=PROJECT_ROOT)
    default_mode = str(ch_cfg.get("default_edit_mode") or "full_ai_voiceover").strip() or "full_ai_voiceover"
    custom_modes = ch_cfg.get("custom_edit_modes") if isinstance(ch_cfg.get("custom_edit_modes"), list) else []
    tool_modes = ch_cfg.get("tool_edit_modes") if isinstance(ch_cfg.get("tool_edit_modes"), dict) else {}
    source_modes = ch_cfg.get("source_edit_modes") if isinstance(ch_cfg.get("source_edit_modes"), dict) else {}

    # Determine effective mode for Article News pipeline (honors tool_edit_modes["article"])
    article_override = str(tool_modes.get("article") or "").strip()
    if article_override:
        article_effective_mode = article_override
    else:
        article_effective_mode = "article_news"
        if default_mode != "article_news":
            for item in custom_modes:
                if (
                    isinstance(item, dict)
                    and str(item.get("id") or "").strip() == default_mode
                    and str(item.get("base_mode") or "").strip() == "article_news"
                ):
                    article_effective_mode = default_mode
                    break

    # Determine effective fallback mode for Facebook Page sources
    fb_page_tool_mode = str(tool_modes.get("facebook_page") or "").strip()
    fb_page_effective_mode = (
        fb_page_tool_mode
        or (default_mode if (default_mode and default_mode != "article_news") else "full_ai_voiceover")
    )
    fb_group_tool_mode = str(tool_modes.get("facebook_group") or "").strip()
    tiktok_tool_mode = str(tool_modes.get("tiktok") or "").strip()
    vnego_tool_mode = str(tool_modes.get("vnego") or "").strip()

    by_tool: list[dict] = []
    by_mode: dict[str, list[dict]] = {}

    def _register(
        tool_id: str,
        tool_label: str,
        sources: list[dict],
        *,
        can_assign: bool = True,
        per_source_assign: bool = False,
        can_add: bool = False,
        available_sources: list[dict] | None = None,
        available_portals: list[dict] | None = None,
    ):
        active_modes: list[str] = []
        mode_buckets: dict[str, list[str]] = {}
        for src in sources:
            mid = str(src.get("mode_id") or "").strip()
            if not mid:
                continue
            if mid not in active_modes:
                active_modes.append(mid)
            mode_buckets.setdefault(mid, []).append(str(src.get("name") or ""))

        entry: dict = {
            "tool_id": tool_id,
            "tool_label": tool_label,
            "count": len(sources),
            "active_modes": active_modes,
            "can_assign": can_assign,
            "per_source_assign": per_source_assign,
            "can_add": can_add,
            "available_sources": (available_sources or [])[:80],
            "sources": sources[:50],
        }
        if available_portals is not None:
            entry["available_portals"] = available_portals
        by_tool.append(entry)
        for mid, names in mode_buckets.items():
            by_mode.setdefault(mid, []).append(
                {
                    "tool_id": tool_id,
                    "tool_label": tool_label,
                    "count": len(names),
                    "examples": [n for n in names if n][:4],
                }
            )

    def _norm_url_key(raw: str) -> str:
        return str(raw or "").strip().split("?")[0].rstrip("/").lower()

    # 1. Tool Bài Báo AI (article_sources)
    article_sources_list: list[dict] = []
    article_existing_urls: set[str] = set()
    article_pool: list[dict] = []
    if supabase_client:
        try:
            res = run_supabase_query(
                lambda: supabase_client.table("article_sources").select("*").execute()
            )
            for idx, row in enumerate(res.data or []):
                row_ch_raw = str(row.get("id_tiktok") or "").strip().lstrip("@")
                row_ch = row_ch_raw.lower()
                url = str(row.get("category_url") or "").strip()
                ukey = _norm_url_key(url)
                sid = str(row.get("id") if row.get("id") not in (None, "") else idx)
                label = url.replace("https://", "").replace("http://", "").rstrip("/") or f"Nguồn #{sid}"
                if row_ch == clean_ch_lower:
                    if ukey:
                        article_existing_urls.add(ukey)
                    article_sources_list.append(
                        {
                            "source_id": sid,
                            "name": label,
                            "mode_id": article_effective_mode,
                            "active": bool(row.get("is_active", True)),
                        }
                    )
                elif ukey and can_access_channel(user, row_ch_raw):
                    article_pool.append(
                        {
                            "key": ukey,
                            "name": label,
                            "url": url,
                            "from_channel": row_ch_raw or "Hệ thống",
                        }
                    )
        except Exception:
            pass
    article_available: list[dict] = []
    seen_art_avail: set[str] = set()
    for cand in article_pool:
        k = cand["key"]
        if k not in article_existing_urls and k not in seen_art_avail:
            seen_art_avail.add(k)
            article_available.append(cand)
    _register(
        "article",
        "Tool Bài Báo AI",
        article_sources_list,
        can_assign=True,
        per_source_assign=False,
        can_add=True,
        available_sources=article_available,
    )

    # 2. Facebook Page (facebook_sources)
    fb_page_sources: list[dict] = []
    fb_page_existing_urls: set[str] = set()
    fb_page_pool: list[dict] = []
    if supabase_client:
        try:
            from apps.creator_facebook.facebook_pipeline.source_config import get_page_source_channel_override

            res = run_supabase_query(
                lambda: supabase_client.table("facebook_sources").select("*").execute()
            )
            for idx, row in enumerate(res.data or []):
                override = get_page_source_channel_override(row)
                row_ch_raw = str(row.get("id_tiktok") or override.get("id_tiktok") or "").strip().lstrip("@")
                row_ch = row_ch_raw.lower()
                src_url = str(row.get("source_url") or "").strip()
                ukey = _norm_url_key(src_url)
                src_name = str(row.get("source_name") or src_url or "FB Page").strip()
                if row_ch == clean_ch_lower:
                    if ukey:
                        fb_page_existing_urls.add(ukey)
                    sid = str(row.get("id") if row.get("id") not in (None, "") else idx)
                    per_src_mode = str(source_modes.get(f"facebook_page:{sid}") or "").strip()
                    fb_page_sources.append(
                        {
                            "source_id": sid,
                            "name": src_name,
                            "mode_id": per_src_mode or fb_page_effective_mode,
                            "active": bool(row.get("is_active", True)),
                        }
                    )
                elif ukey and can_access_channel(user, row_ch_raw):
                    fb_page_pool.append(
                        {
                            "key": ukey,
                            "name": src_name,
                            "url": src_url,
                            "from_channel": row_ch_raw or "Hệ thống",
                        }
                    )
        except Exception:
            pass
    fb_page_available: list[dict] = []
    seen_fbp_avail: set[str] = set()
    for cand in fb_page_pool:
        k = cand["key"]
        if k not in fb_page_existing_urls and k not in seen_fbp_avail:
            seen_fbp_avail.add(k)
            fb_page_available.append(cand)
    _register(
        "facebook_page",
        "Facebook Page",
        fb_page_sources,
        can_assign=True,
        per_source_assign=True,
        can_add=True,
        available_sources=fb_page_available,
    )

    # 3. Facebook Group (facebook_group_sources)
    fb_group_sources: list[dict] = []
    fb_group_existing_urls: set[str] = set()
    fb_group_pool: list[dict] = []
    if supabase_client:
        try:
            res = run_supabase_query(
                lambda: supabase_client.table("facebook_group_sources").select("*").execute()
            )
            for idx, row in enumerate(res.data or []):
                row_ch_raw = str(row.get("id_tiktok") or "").strip().lstrip("@")
                row_ch = row_ch_raw.lower()
                src_url = str(row.get("source_url") or "").strip()
                ukey = _norm_url_key(src_url)
                src_name = str(row.get("source_name") or src_url or "FB Group").strip()
                if row_ch == clean_ch_lower:
                    if ukey:
                        fb_group_existing_urls.add(ukey)
                    sid = str(row.get("id") if row.get("id") not in (None, "") else idx)
                    per_src_mode = str(source_modes.get(f"facebook_group:{sid}") or "").strip()
                    raw_em = str(row.get("edit_mode") or "").strip()
                    resolved_grp = per_src_mode or raw_em or fb_group_tool_mode or "hook_then_original"
                    fb_group_sources.append(
                        {
                            "source_id": sid,
                            "name": src_name,
                            "mode_id": resolved_grp,
                            "active": bool(row.get("is_active", True)),
                        }
                    )
                elif ukey and can_access_channel(user, row_ch_raw):
                    fb_group_pool.append(
                        {
                            "key": ukey,
                            "name": src_name,
                            "url": src_url,
                            "from_channel": row_ch_raw or "Hệ thống",
                        }
                    )
        except Exception:
            pass
    fb_group_available: list[dict] = []
    seen_fbg_avail: set[str] = set()
    for cand in fb_group_pool:
        k = cand["key"]
        if k not in fb_group_existing_urls and k not in seen_fbg_avail:
            seen_fbg_avail.add(k)
            fb_group_available.append(cand)
    _register(
        "facebook_group",
        "Facebook Group",
        fb_group_sources,
        can_assign=True,
        per_source_assign=True,
        can_add=True,
        available_sources=fb_group_available,
    )

    # 4. Video Của Nhà Báo (VNE-GO / DT360 / Tuổi Trẻ) — admin system pipeline
    vnego_sources: list[dict] = []
    vnego_available_portals: list[dict] = []
    if is_admin:
        try:
            from apps.creator_vnego.config import ALL_NEWS_SOURCES, load_vnego_config

            vcfg = load_vnego_config()
            enabled_channels = [str(c).strip().lstrip("@").lower() for c in (vcfg.get("enabled_channels") or [])]
            enabled_portals = set(vcfg.get("enabled_sources") or [])
            channel_enabled = clean_ch_lower in enabled_channels
            if channel_enabled:
                if vnego_tool_mode:
                    resolved_vm = vnego_tool_mode
                else:
                    raw_vm = str(vcfg.get("edit_mode") or "intro_frame_body_clean_ai_voice").strip()
                    if raw_vm == "auto" or not raw_vm:
                        resolved_vm = fb_page_effective_mode
                    else:
                        resolved_vm = raw_vm
                for portal in ALL_NEWS_SOURCES:
                    if not enabled_portals or portal["id"] in enabled_portals:
                        vnego_sources.append(
                            {
                                "source_id": str(portal["id"]),
                                "name": portal["label"],
                                "mode_id": resolved_vm,
                                "active": True,
                            }
                        )
                    else:
                        vnego_available_portals.append(
                            {"id": str(portal["id"]), "label": portal["label"], "url": portal.get("url", "")}
                        )
            else:
                vnego_available_portals = [
                    {"id": str(p["id"]), "label": p["label"], "url": p.get("url", "")}
                    for p in ALL_NEWS_SOURCES
                ]
        except Exception:
            pass
    vnego_available_sources = [
        {
            "key": p["id"],
            "portal_id": p["id"],
            "name": p["label"],
            "url": p.get("url", ""),
            "from_channel": "Báo chính thống",
        }
        for p in vnego_available_portals
    ]
    _register(
        "vnego",
        "Video Nhà Báo",
        vnego_sources,
        can_assign=is_admin,
        per_source_assign=False,
        can_add=bool(is_admin and len(vnego_available_portals) > 0),
        available_sources=vnego_available_sources if is_admin else [],
        available_portals=vnego_available_portals if is_admin else None,
    )

    # 5. Tool TikTok Matrix (accounts table)
    tiktok_sources: list[dict] = []
    tiktok_existing_urls: set[str] = set()
    tiktok_pool: list[dict] = []
    if supabase_client:
        try:
            res = run_supabase_query(
                lambda: supabase_client.table("accounts").select("*").execute()
            )
            for acc in (res.data or []):
                acc_ch_raw = str(acc.get("tiktok_id") or "").strip().lstrip("@")
                acc_ch = acc_ch_raw.lower()
                if acc_ch == clean_ch_lower:
                    for ch_idx, ch_item in enumerate(acc.get("channels") or []):
                        if not isinstance(ch_item, dict):
                            continue
                        rs = ch_item.get("render_settings") if isinstance(ch_item.get("render_settings"), dict) else {}
                        explicit_studio = str(rs.get("studio_edit_mode") or "").strip()
                        per_src_tt = str(source_modes.get(f"tiktok:{ch_idx}") or "").strip()
                        tt_em = str(rs.get("edit_mode") or "").strip()
                        if explicit_studio:
                            mapped_mode = explicit_studio
                        elif per_src_tt:
                            mapped_mode = per_src_tt
                        elif tiktok_tool_mode:
                            mapped_mode = tiktok_tool_mode
                        elif tt_em == "Frame Intro + Gốc (Giống FB)":
                            mapped_mode = "hook_then_original"
                        elif default_mode and default_mode != "article_news":
                            mapped_mode = default_mode
                        else:
                            mapped_mode = "full_ai_voiceover"
                        raw_url = str(ch_item.get("url") or "").strip()
                        ukey = _norm_url_key(raw_url)
                        if ukey:
                            tiktok_existing_urls.add(ukey)
                        short_name = str(ch_item.get("source_name") or "").strip() or raw_url.split("?")[0].rstrip("/").split("/")[-1] or raw_url or f"Nguồn TikTok #{ch_idx + 1}"
                        tiktok_sources.append(
                            {
                                "source_id": str(ch_idx),
                                "name": short_name,
                                "mode_id": mapped_mode,
                                "active": True,
                            }
                        )
                elif can_access_channel(user, acc_ch_raw):
                    for ch_item in (acc.get("channels") or []):
                        if not isinstance(ch_item, dict):
                            continue
                        raw_url = str(ch_item.get("url") or "").strip()
                        ukey = _norm_url_key(raw_url)
                        if not ukey:
                            continue
                        short_name = str(ch_item.get("source_name") or "").strip() or raw_url.split("?")[0].rstrip("/").split("/")[-1] or raw_url
                        tiktok_pool.append(
                            {
                                "key": ukey,
                                "name": short_name,
                                "url": raw_url,
                                "from_channel": acc_ch_raw or "TikTok Matrix",
                            }
                        )
        except Exception:
            pass
    tiktok_available: list[dict] = []
    seen_tt_avail: set[str] = set()
    for cand in tiktok_pool:
        k = cand["key"]
        if k not in tiktok_existing_urls and k not in seen_tt_avail:
            seen_tt_avail.add(k)
            tiktok_available.append(cand)
    _register(
        "tiktok",
        "Tool TikTok Matrix",
        tiktok_sources,
        can_assign=True,
        per_source_assign=True,
        can_add=True,
        available_sources=tiktok_available,
    )

    # 6. YouTube Shorts (creator_youtube/data/youtube_sources.json)
    yt_tool_mode = str(tool_modes.get("youtube") or "").strip()
    yt_sources_list: list[dict] = []
    yt_available: list[dict] = []
    try:
        from apps.creator_youtube.config import load_youtube_sources

        username_lower = str((user or {}).get("username") or "").strip().lower()
        for src in load_youtube_sources():
            src_owner = str(src.get("owner") or "admin").strip().lower()
            if not is_admin and src_owner != username_lower:
                continue
            sid = str(src.get("id") or "")
            sname = str(src.get("name") or src.get("channel_url") or "YouTube Shorts").strip()
            surl = str(src.get("channel_url") or "").strip()
            raw_targets = [str(c).strip().lstrip("@") for c in (src.get("target_channels") or []) if str(c).strip()]
            targets_lower = [c.lower() for c in raw_targets]
            applies_here = (len(targets_lower) == 0) or (clean_ch_lower in targets_lower)
            if applies_here:
                per_src_yt = str(source_modes.get(f"youtube:{sid}") or "").strip()
                explicit_yt = str(src.get("edit_mode") or "").strip()
                if per_src_yt:
                    eff_yt_mode = per_src_yt
                elif explicit_yt and explicit_yt.lower() != "auto":
                    eff_yt_mode = explicit_yt
                elif yt_tool_mode:
                    eff_yt_mode = yt_tool_mode
                else:
                    eff_yt_mode = "hook_then_original"
                scope_tag = " (tất cả kênh)" if len(targets_lower) == 0 else ""
                yt_sources_list.append(
                    {
                        "source_id": sid,
                        "name": f"{sname}{scope_tag}",
                        "mode_id": eff_yt_mode,
                        "active": bool(src.get("is_active", True)),
                    }
                )
            else:
                yt_available.append(
                    {
                        "key": sid or _norm_url_key(surl),
                        "name": sname,
                        "url": surl,
                        "from_channel": ", ".join(f"@{c}" for c in raw_targets[:2]),
                    }
                )
    except Exception:
        pass
    _register(
        "youtube",
        "YouTube Shorts",
        yt_sources_list,
        can_assign=True,
        per_source_assign=True,
        can_add=True,
        available_sources=yt_available,
    )

    # 7. Telegram Bot (channels_config.json) — admin system bot
    tele_sources: list[dict] = []
    if is_admin:
        tele_cfg_path = os.path.join(PROJECT_ROOT, "apps", "telegram_bot", "channels_config.json")
        if os.path.isfile(tele_cfg_path):
            try:
                with open(tele_cfg_path, "r", encoding="utf-8") as fh:
                    tele_all = json.load(fh)
                if isinstance(tele_all, dict) and any(
                    str(k).strip().lstrip("@").lower() == clean_ch_lower for k in tele_all.keys()
                ):
                    tele_sources = [
                        {"source_id": "cmd_1", "name": "Lệnh #1 (Giữ nguyên)", "mode_id": "keep_all", "active": True},
                        {"source_id": "cmd_2", "name": "Lệnh #2 (Full AI)", "mode_id": "full_ai_voiceover", "active": True},
                        {"source_id": "cmd_3", "name": "Lệnh #3 (Chỉ sửa tiêu đề)", "mode_id": "edit_title_only", "active": True},
                        {"source_id": "cmd_4", "name": "Lệnh #4 (Tiêu đề + Kịch bản)", "mode_id": "edit_title_script", "active": True},
                    ]
            except Exception:
                pass
    _register("telegram", "Telegram Bot", tele_sources, can_assign=False, per_source_assign=False)

    return {
        "channel_id": clean_ch,
        "default_edit_mode": default_mode,
        "by_tool": by_tool,
        "by_mode": by_mode,
    }


@router.post("/api/article/apply-edit-mode/{channel_id}")
async def apply_edit_mode_to_sources(channel_id: str, request: Request):
    """Apply an edit mode (built-in or custom) directly to one or more sources / tools on `channel_id`."""
    user = get_request_user(request)
    assert_channel_access(user, channel_id)
    is_admin = bool((user or {}).get("role") == "admin")

    import json
    import threading
    from shared.core.video.edit_mode_config import (
        BUILTIN_EDIT_MODE_DEFAULTS,
        load_channel_config_raw,
        resolve_effective_edit_mode,
        sanitize_edit_mode_config_payload,
    )

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Payload không hợp lệ.")

    mode_id = str(body.get("mode_id") or "").strip()
    targets = body.get("targets")
    if not mode_id:
        raise HTTPException(status_code=400, detail="Thiếu mode_id cần áp dụng.")
    if not isinstance(targets, list) or len(targets) == 0:
        raise HTTPException(status_code=400, detail="Hãy chọn ít nhất 1 nguồn hoặc 1 tool để áp dụng.")

    clean_ch = str(channel_id or "").strip().lstrip("@")
    clean_ch_lower = clean_ch.lower()
    config_path = os.path.join(PROJECT_ROOT, "assets", "channels", clean_ch, "config.json")
    os.makedirs(os.path.dirname(config_path), exist_ok=True)

    cfg = load_channel_config_raw(clean_ch, project_root=PROJECT_ROOT)
    custom_ids = {
        str(item.get("id") or "").strip()
        for item in (cfg.get("custom_edit_modes") or [])
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }
    if mode_id not in BUILTIN_EDIT_MODE_DEFAULTS and mode_id not in custom_ids:
        raise HTTPException(
            status_code=400,
            detail=f"Dạng Edit '{mode_id}' chưa tồn tại trên kênh {clean_ch}. Hãy lưu dạng tùy biến trước khi gán cho nguồn.",
        )

    resolved_mode_cfg = resolve_effective_edit_mode(
        clean_ch,
        mode_id,
        raw_config=cfg,
        project_root=PROJECT_ROOT,
    )
    legacy_tt_label = (
        "Frame Intro + Gốc (Giống FB)"
        if resolved_mode_cfg.get("body_audio") == "original"
        else "Có Frame Full (Tiktok)"
    )

    tool_modes = dict(cfg.get("tool_edit_modes") or {}) if isinstance(cfg.get("tool_edit_modes"), dict) else {}
    source_modes = dict(cfg.get("source_edit_modes") or {}) if isinstance(cfg.get("source_edit_modes"), dict) else {}
    applied_count = 0

    for target in targets:
        if not isinstance(target, dict):
            continue
        tool_id = str(target.get("tool_id") or "").strip().lower()
        source_id = str(target.get("source_id") if target.get("source_id") not in (None, "") else "all").strip()

        if tool_id == "telegram":
            raise HTTPException(
                status_code=400,
                detail="Telegram Bot chọn dạng Edit theo từng lệnh (#1–#4) trong tin nhắn, không gán cố định theo nguồn.",
            )

        if tool_id == "vnego":
            if not is_admin:
                raise HTTPException(status_code=403, detail="Chỉ Admin mới được chỉnh dạng Edit cho Video Nhà Báo.")
            tool_modes["vnego"] = mode_id
            applied_count += 1
            continue

        if tool_id == "article":
            tool_modes["article"] = mode_id
            applied_count += 1
            continue

        if tool_id == "facebook_page":
            if source_id == "all":
                tool_modes["facebook_page"] = mode_id
                for k in list(source_modes.keys()):
                    if k.startswith("facebook_page:"):
                        del source_modes[k]
            else:
                source_modes[f"facebook_page:{source_id}"] = mode_id
            applied_count += 1
            continue

        if tool_id == "facebook_group":
            if source_id == "all":
                tool_modes["facebook_group"] = mode_id
                for k in list(source_modes.keys()):
                    if k.startswith("facebook_group:"):
                        del source_modes[k]
                updated_rows = 0
                if supabase_client:
                    try:
                        res = run_supabase_query(
                            lambda: supabase_client.table("facebook_group_sources").select("id,id_tiktok").execute()
                        )
                        for row in (res.data or []):
                            row_ch = str(row.get("id_tiktok") or "").strip().lstrip("@").lower()
                            if row_ch == clean_ch_lower and row.get("id") not in (None, ""):
                                supabase_client.table("facebook_group_sources").update(
                                    {"edit_mode": mode_id}
                                ).eq("id", row["id"]).execute()
                                updated_rows += 1
                    except Exception as grp_err:
                        print(f"⚠️ Could not bulk-update facebook_group_sources ({clean_ch}): {grp_err}")
                applied_count += max(1, updated_rows)
            else:
                db_updated = False
                if supabase_client:
                    try:
                        res = run_supabase_query(
                            lambda: supabase_client.table("facebook_group_sources").select("id,id_tiktok").execute()
                        )
                        for row in (res.data or []):
                            row_ch = str(row.get("id_tiktok") or "").strip().lstrip("@").lower()
                            if row_ch == clean_ch_lower and str(row.get("id")) == source_id:
                                supabase_client.table("facebook_group_sources").update(
                                    {"edit_mode": mode_id}
                                ).eq("id", row["id"]).execute()
                                db_updated = True
                                break
                    except Exception as grp_err:
                        print(f"⚠️ Could not update facebook_group_sources id={source_id}: {grp_err}")
                if db_updated:
                    # Keep DB edit_mode as single source of truth so Tool Facebook UI stays 2-way synced
                    source_modes.pop(f"facebook_group:{source_id}", None)
                else:
                    source_modes[f"facebook_group:{source_id}"] = mode_id
                applied_count += 1
            continue

        if tool_id == "tiktok":
            if source_id == "all":
                tool_modes["tiktok"] = mode_id
                for k in list(source_modes.keys()):
                    if k.startswith("tiktok:"):
                        del source_modes[k]
                updated_tt = 0
                if supabase_client:
                    try:
                        res = run_supabase_query(
                            lambda: supabase_client.table("accounts").select("*").execute()
                        )
                        for acc in (res.data or []):
                            acc_ch = str(acc.get("tiktok_id") or "").strip().lstrip("@").lower()
                            if acc_ch != clean_ch_lower:
                                continue
                            channels_list = acc.get("channels") if isinstance(acc.get("channels"), list) else []
                            new_channels = []
                            for ch_item in channels_list:
                                if not isinstance(ch_item, dict):
                                    new_channels.append(ch_item)
                                    continue
                                cloned = dict(ch_item)
                                rs = dict(cloned.get("render_settings") or {}) if isinstance(cloned.get("render_settings"), dict) else {}
                                rs["studio_edit_mode"] = mode_id
                                rs["edit_mode"] = legacy_tt_label
                                cloned["render_settings"] = rs
                                new_channels.append(cloned)
                                updated_tt += 1
                            supabase_client.table("accounts").update(
                                {"channels": new_channels}
                            ).eq("tiktok_id", acc.get("tiktok_id")).execute()
                    except Exception as tt_err:
                        print(f"⚠️ Could not bulk-update TikTok accounts ({clean_ch}): {tt_err}")
                applied_count += max(1, updated_tt)
            else:
                try:
                    target_idx = int(source_id)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=f"source_id TikTok không hợp lệ: {source_id}") from exc
                if target_idx < 0:
                    raise HTTPException(status_code=400, detail=f"source_id TikTok không hợp lệ: {source_id}")
                db_updated = False
                if supabase_client:
                    try:
                        res = run_supabase_query(
                            lambda: supabase_client.table("accounts").select("*").execute()
                        )
                        for acc in (res.data or []):
                            acc_ch = str(acc.get("tiktok_id") or "").strip().lstrip("@").lower()
                            if acc_ch != clean_ch_lower:
                                continue
                            channels_list = acc.get("channels") if isinstance(acc.get("channels"), list) else []
                            if 0 <= target_idx < len(channels_list) and isinstance(channels_list[target_idx], dict):
                                new_channels = list(channels_list)
                                cloned = dict(new_channels[target_idx])
                                rs = dict(cloned.get("render_settings") or {}) if isinstance(cloned.get("render_settings"), dict) else {}
                                rs["studio_edit_mode"] = mode_id
                                rs["edit_mode"] = legacy_tt_label
                                cloned["render_settings"] = rs
                                new_channels[target_idx] = cloned
                                supabase_client.table("accounts").update(
                                    {"channels": new_channels}
                                ).eq("tiktok_id", acc.get("tiktok_id")).execute()
                                db_updated = True
                            break
                    except Exception as tt_err:
                        print(f"⚠️ Could not update TikTok source #{target_idx} ({clean_ch}): {tt_err}")
                if db_updated:
                    source_modes.pop(f"tiktok:{target_idx}", None)
                else:
                    source_modes[f"tiktok:{target_idx}"] = mode_id
                applied_count += 1
            continue

        if tool_id == "youtube":
            if source_id == "all":
                tool_modes["youtube"] = mode_id
                for k in list(source_modes.keys()):
                    if k.startswith("youtube:"):
                        del source_modes[k]
            else:
                source_modes[f"youtube:{source_id}"] = mode_id
            applied_count += 1
            continue

        raise HTTPException(status_code=400, detail=f"Tool '{tool_id}' không được hỗ trợ gán dạng Edit.")

    cfg["tool_edit_modes"] = tool_modes
    cfg["source_edit_modes"] = source_modes
    sanitize_edit_mode_config_payload(cfg)

    tmp_path = f"{config_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=4)
    os.replace(tmp_path, config_path)

    if supabase_client:
        def _sync_apply_cloud():
            try:
                storage_path = f"channels/{clean_ch}/config.json"
                with open(config_path, "rb") as config_file:
                    try:
                        supabase_client.storage.from_("assets").upload(
                            storage_path, config_file, file_options={"upsert": True}
                        )
                    except Exception:
                        config_file.seek(0)
                        supabase_client.storage.from_("assets").update(
                            storage_path, config_file
                        )
            except Exception as cloud_error:
                print(f"⚠️ Cloud storage sync warning ({clean_ch}): {cloud_error}")

        threading.Thread(target=_sync_apply_cloud, daemon=True).start()

    usage = get_edit_mode_usage(channel_id, request)
    return {
        "status": "success",
        "mode_id": mode_id,
        "applied_count": applied_count,
        "tool_edit_modes": cfg.get("tool_edit_modes") or {},
        "source_edit_modes": cfg.get("source_edit_modes") or {},
        "usage": usage,
    }


@router.post("/api/article/quick-add-source/{channel_id}")
async def quick_add_source_for_tool(channel_id: str, request: Request):
    """Add a new real source directly from CapCut Studio into any supported tool on `channel_id`."""
    user = get_request_user(request)
    assert_channel_access(user, channel_id)
    is_admin = bool((user or {}).get("role") == "admin")

    import json
    import re
    import threading
    from shared.core.video.edit_mode_config import (
        BUILTIN_EDIT_MODE_DEFAULTS,
        load_channel_config_raw,
        resolve_effective_edit_mode,
        sanitize_edit_mode_config_payload,
    )

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Payload không hợp lệ.")

    tool_id = str(body.get("tool_id") or "").strip().lower()
    raw_url = str(body.get("url") or "").strip()
    raw_name = str(body.get("name") or "").strip()
    mode_id = str(body.get("mode_id") or "").strip()
    apply_current_mode = bool(body.get("apply_current_mode", True))
    portal_id = str(body.get("portal_id") or "").strip()

    clean_ch = str(channel_id or "").strip().lstrip("@")
    clean_ch_lower = clean_ch.lower()
    config_path = os.path.join(PROJECT_ROOT, "assets", "channels", clean_ch, "config.json")
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    cfg = load_channel_config_raw(clean_ch, project_root=PROJECT_ROOT)

    # Validate mode_id if applying immediately
    if apply_current_mode and mode_id:
        custom_ids = {
            str(item.get("id") or "").strip()
            for item in (cfg.get("custom_edit_modes") or [])
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        }
        if mode_id not in BUILTIN_EDIT_MODE_DEFAULTS and mode_id not in custom_ids:
            raise HTTPException(
                status_code=400,
                detail=f"Dạng Edit '{mode_id}' chưa được lưu trên kênh {clean_ch}. Hãy lưu cấu hình trước.",
            )

    tool_modes = dict(cfg.get("tool_edit_modes") or {}) if isinstance(cfg.get("tool_edit_modes"), dict) else {}
    source_modes = dict(cfg.get("source_edit_modes") or {}) if isinstance(cfg.get("source_edit_modes"), dict) else {}
    cfg_changed = False
    added_name = ""

    def _insert_fb_with_retry(table_name: str, payload: dict):
        current = dict(payload)
        for _ in range(4):
            try:
                return supabase_client.table(table_name).insert(current).execute()
            except Exception as err:
                err_s = str(err)
                removed = False
                for col in ("id_tiktok", "hide_chrome", "extra_content"):
                    if col in current and (col in err_s or "42703" in err_s or "PGRST204" in err_s):
                        current.pop(col, None)
                        removed = True
                if not removed:
                    raise
        return supabase_client.table(table_name).insert(current).execute()

    if tool_id == "article":
        if not supabase_client:
            raise HTTPException(status_code=503, detail="Supabase chưa sẵn sàng.")
        if not raw_url:
            raise HTTPException(status_code=400, detail="Hãy nhập link chuyên mục báo (VD: https://vnexpress.net/thoi-su).")
        norm_url = raw_url if raw_url.startswith(("http://", "https://")) else f"https://{raw_url}"
        try:
            video_limit = max(1, min(20, int(body.get("limit") or 3)))
        except (TypeError, ValueError):
            video_limit = 3

        existing_res = run_supabase_query(
            lambda: supabase_client.table("article_sources").select("*").execute()
        )
        for row in (existing_res.data or []):
            r_ch = str(row.get("id_tiktok") or "").strip().lstrip("@").lower()
            r_url = str(row.get("category_url") or "").strip().rstrip("/").lower()
            if r_ch == clean_ch_lower and r_url == norm_url.rstrip("/").lower():
                raise HTTPException(status_code=400, detail="Link chuyên mục báo này đã có trên kênh rồi.")

        supabase_client.table("article_sources").insert(
            {
                "id_tiktok": clean_ch,
                "category_url": norm_url,
                "video_limit": video_limit,
                "video_style": "Chữ chạy Full màn hình",
                "is_active": True,
            }
        ).execute()
        added_name = norm_url.replace("https://", "").replace("http://", "").rstrip("/")
        if apply_current_mode and mode_id:
            tool_modes["article"] = mode_id
            cfg_changed = True

    elif tool_id == "facebook_page":
        if not supabase_client:
            raise HTTPException(status_code=503, detail="Supabase chưa sẵn sàng.")
        if not raw_url:
            raise HTTPException(status_code=400, detail="Hãy nhập link Fanpage Facebook (VD: https://facebook.com/vtv24).")
        from apps.creator_facebook.facebook_pipeline.source_config import (
            sanitize_page_source_payload,
            save_page_source_channel_override,
        )

        norm_input = raw_url if raw_url.startswith(("http://", "https://")) else f"https://{raw_url}"
        if "/groups/" in norm_input.lower():
            raise HTTPException(
                status_code=400,
                detail="Đây là link Facebook Group — hãy thêm ở ô Facebook Group thay vì Facebook Page.",
            )
        slug_name = raw_name or norm_input.split("?")[0].rstrip("/").split("/")[-1] or "Facebook Page"
        try:
            payload = sanitize_page_source_payload(
                {
                    "id_tiktok": clean_ch,
                    "source_name": slug_name,
                    "source_url": norm_input,
                    "is_active": True,
                }
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        existing_res = run_supabase_query(
            lambda: supabase_client.table("facebook_sources").select("*").execute()
        )
        matched_row = None
        for row in (existing_res.data or []):
            if str(row.get("source_url") or "").strip().rstrip("/").lower() == payload["source_url"].rstrip("/").lower():
                r_ch = str(row.get("id_tiktok") or "").strip().lstrip("@").lower()
                if r_ch == clean_ch_lower or not r_ch:
                    matched_row = row
                    break

        if matched_row:
            row_id = matched_row.get("id")
            supabase_client.table("facebook_sources").update(
                {"source_name": payload["source_name"], "is_active": True}
            ).eq("id", row_id).execute()
            inserted_id = row_id
        else:
            try:
                ins = _insert_fb_with_retry("facebook_sources", payload)
                inserted_rows = ins.data or []
                inserted_id = inserted_rows[0].get("id") if inserted_rows and isinstance(inserted_rows[0], dict) else None
            except Exception as ins_err:
                if "23505" in str(ins_err) or "duplicate key" in str(ins_err).lower():
                    dup_row = next(
                        (
                            r
                            for r in (existing_res.data or [])
                            if str(r.get("source_url") or "").strip().rstrip("/").lower()
                            == payload["source_url"].rstrip("/").lower()
                        ),
                        None,
                    )
                    if dup_row and can_access_channel(user, str(dup_row.get("id_tiktok") or "")):
                        inserted_id = dup_row.get("id")
                        supabase_client.table("facebook_sources").update(
                            {"id_tiktok": clean_ch, "source_name": payload["source_name"], "is_active": True}
                        ).eq("id", inserted_id).execute()
                    else:
                        raise HTTPException(status_code=400, detail="Link Fanpage này đã tồn tại trên hệ thống.") from ins_err
                else:
                    raise

        save_page_source_channel_override(payload["source_url"], clean_ch, source_id=inserted_id)
        added_name = payload["source_name"]
        if apply_current_mode and mode_id and inserted_id not in (None, ""):
            source_modes[f"facebook_page:{inserted_id}"] = mode_id
            cfg_changed = True

    elif tool_id == "facebook_group":
        if not supabase_client:
            raise HTTPException(status_code=503, detail="Supabase chưa sẵn sàng.")
        if not raw_url:
            raise HTTPException(status_code=400, detail="Hãy nhập link Facebook Group (VD: https://facebook.com/groups/123456).")
        from apps.creator_facebook.facebook_pipeline.source_config import sanitize_group_source_payload

        norm_input = raw_url if raw_url.startswith(("http://", "https://")) else f"https://{raw_url}"
        slug_name = raw_name or norm_input.split("?")[0].rstrip("/").split("/")[-1] or "Facebook Group"
        target_grp_mode = mode_id if (apply_current_mode and mode_id) else "hook_then_original"
        try:
            payload = sanitize_group_source_payload(
                {
                    "id_tiktok": clean_ch,
                    "source_name": slug_name,
                    "source_url": norm_input,
                    "edit_mode": target_grp_mode,
                    "max_videos_per_scan": 5,
                    "is_active": True,
                }
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        existing_res = run_supabase_query(
            lambda: supabase_client.table("facebook_group_sources").select("*").execute()
        )
        matched_row = None
        for row in (existing_res.data or []):
            r_ch = str(row.get("id_tiktok") or "").strip().lstrip("@").lower()
            r_url = str(row.get("source_url") or "").strip().rstrip("/").lower()
            if r_ch == clean_ch_lower and r_url == payload["source_url"].rstrip("/").lower():
                matched_row = row
                break

        if matched_row:
            supabase_client.table("facebook_group_sources").update(
                {"source_name": payload["source_name"], "edit_mode": payload["edit_mode"], "is_active": True}
            ).eq("id", matched_row["id"]).execute()
            source_modes.pop(f"facebook_group:{matched_row['id']}", None)
            cfg_changed = True
        else:
            try:
                _insert_fb_with_retry("facebook_group_sources", payload)
            except Exception as ins_err:
                if "23505" in str(ins_err) or "duplicate key" in str(ins_err).lower():
                    dup_row = next(
                        (
                            r
                            for r in (existing_res.data or [])
                            if str(r.get("source_url") or "").strip().rstrip("/").lower()
                            == payload["source_url"].rstrip("/").lower()
                        ),
                        None,
                    )
                    if dup_row and can_access_channel(user, str(dup_row.get("id_tiktok") or "")):
                        supabase_client.table("facebook_group_sources").update(
                            {
                                "id_tiktok": clean_ch,
                                "source_name": payload["source_name"],
                                "edit_mode": payload["edit_mode"],
                                "is_active": True,
                            }
                        ).eq("id", dup_row["id"]).execute()
                        source_modes.pop(f"facebook_group:{dup_row['id']}", None)
                        cfg_changed = True
                    else:
                        raise HTTPException(status_code=400, detail="Link Group này đã tồn tại trên hệ thống.") from ins_err
                else:
                    raise
        added_name = payload["source_name"]

    elif tool_id == "tiktok":
        if not supabase_client:
            raise HTTPException(status_code=503, detail="Supabase chưa sẵn sàng.")
        if not raw_url:
            raise HTTPException(
                status_code=400,
                detail="Hãy nhập link kênh TikTok nguồn hoặc @username (VD: @kenhnguon hoặc https://www.tiktok.com/@kenhnguon).",
            )
        if raw_url.startswith(("http://", "https://")):
            norm_tt_url = raw_url
        else:
            handle = raw_url.strip().lstrip("@")
            if not handle:
                raise HTTPException(status_code=400, detail="Tên kênh TikTok nguồn không hợp lệ.")
            norm_tt_url = f"https://www.tiktok.com/@{handle}"
        try:
            limit_val = max(1, min(20, int(body.get("limit") or 3)))
        except (TypeError, ValueError):
            limit_val = 3

        effective_tt_mode = mode_id if (apply_current_mode and mode_id) else (
            str(tool_modes.get("tiktok") or "").strip() or "full_ai_voiceover"
        )
        resolved_mode_cfg = resolve_effective_edit_mode(
            clean_ch,
            effective_tt_mode,
            raw_config=cfg,
            project_root=PROJECT_ROOT,
        )
        legacy_tt_label = (
            "Frame Intro + Gốc (Giống FB)"
            if resolved_mode_cfg.get("body_audio") == "original"
            else "Có Frame Full (Tiktok)"
        )

        acc_res = run_supabase_query(
            lambda: supabase_client.table("accounts").select("*").execute()
        )
        matched_acc = None
        for acc in (acc_res.data or []):
            if str(acc.get("tiktok_id") or "").strip().lstrip("@").lower() == clean_ch_lower:
                matched_acc = acc
                break

        existing_channels = list(matched_acc.get("channels") or []) if matched_acc and isinstance(matched_acc.get("channels"), list) else []
        for ch_item in existing_channels:
            if isinstance(ch_item, dict):
                ex_url = str(ch_item.get("url") or "").split("?")[0].rstrip("/").lower()
                if ex_url == norm_tt_url.split("?")[0].rstrip("/").lower():
                    raise HTTPException(status_code=400, detail="Nguồn TikTok này đã có trong Tool TikTok Matrix rồi.")

        inherited_title_frame = ""
        inherited_content_frame = ""
        for ch_item in existing_channels:
            if isinstance(ch_item, dict):
                assets_map = (ch_item.get("render_settings") or {}).get("assets") or {}
                if assets_map.get("title_frame_filename"):
                    inherited_title_frame = assets_map.get("title_frame_filename", "")
                    inherited_content_frame = assets_map.get("content_frame_filename", "")
                    break

        new_ch_item = {
            "url": norm_tt_url,
            "source_name": raw_name,
            "limit": limit_val,
            "render_settings": {
                "edit_mode": legacy_tt_label,
                **({"studio_edit_mode": effective_tt_mode} if (apply_current_mode and mode_id) else {}),
                "title_settings": {"source_start": 2.0, "source_end": 5.0, "zoom_factor": 1.0, "manual_x_offset": 0, "manual_y_offset": 100},
                "content_settings": {"source_start": 10.0, "source_end": "auto", "zoom_factor": 1.05, "manual_x_offset": 0, "manual_y_offset": -11},
                "assets": {
                    "title_frame_filename": inherited_title_frame,
                    "content_frame_filename": inherited_content_frame,
                    "title_logo_filename": "",
                    "content_logo_filename": "",
                    "title_logo_width_percentage": 0.14,
                    "title_logo_x": "main_w-overlay_w-30",
                    "title_logo_y": "30",
                    "content_logo_width_percentage": 0.14,
                    "content_logo_x": "main_w-overlay_w-30",
                    "content_logo_y": "30",
                },
            },
        }
        updated_channels = [*existing_channels, new_ch_item]
        if matched_acc:
            supabase_client.table("accounts").update(
                {"channels": updated_channels}
            ).eq("tiktok_id", matched_acc.get("tiktok_id")).execute()
        else:
            clean_profile = re.sub(r"[^a-zA-Z0-9_-]", "", clean_ch) or "channel"
            supabase_client.table("accounts").insert(
                {
                    "tiktok_id": clean_ch,
                    "email": "",
                    "password": "",
                    "chrome_profile": clean_profile,
                    "machine_id": "1",
                    "active": True,
                    "channels": updated_channels,
                }
            ).execute()
        added_name = raw_name or norm_tt_url.split("?")[0].rstrip("/").split("/")[-1] or norm_tt_url

    elif tool_id == "youtube":
        if not raw_url:
            raise HTTPException(
                status_code=400,
                detail="Hãy nhập link kênh YouTube (VD: https://www.youtube.com/@TenKenh hoặc @TenKenh).",
            )
        from apps.creator_youtube.config import (
            load_youtube_sources,
            normalize_youtube_shorts_url,
            upsert_youtube_source,
        )

        try:
            shorts_url, derived_name = normalize_youtube_shorts_url(raw_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        username = str((user or {}).get("username") or "admin")
        existing_yt = None
        for src in load_youtube_sources():
            src_owner = str(src.get("owner") or "admin").strip().lower()
            if (is_admin or src_owner == username.lower()) and str(src.get("channel_url") or "").lower() == shorts_url.lower():
                existing_yt = src
                break

        if existing_yt:
            existing_targets = [str(c).strip().lstrip("@") for c in (existing_yt.get("target_channels") or []) if str(c).strip()]
            if existing_targets and clean_ch_lower not in [c.lower() for c in existing_targets]:
                existing_targets.append(clean_ch)
                saved_yt = upsert_youtube_source(
                    {"target_channels": existing_targets},
                    source_id=str(existing_yt.get("id")),
                )
            else:
                saved_yt = existing_yt
        else:
            saved_yt = upsert_youtube_source(
                {
                    "name": raw_name or derived_name,
                    "channel_url": shorts_url,
                    "target_channels": [clean_ch],
                    "distribution_mode": "round_robin",
                    "lookback_days": 180,
                    "edit_mode": "hook_then_original",
                    "owner": username,
                }
            )
        added_name = str(saved_yt.get("name") or derived_name)
        if apply_current_mode and mode_id and saved_yt.get("id"):
            source_modes[f"youtube:{saved_yt['id']}"] = mode_id
            cfg_changed = True

    elif tool_id == "vnego":
        if not is_admin:
            raise HTTPException(status_code=403, detail="Chỉ Admin mới được bật nguồn Video Nhà Báo.")
        from apps.creator_vnego.config import ALL_NEWS_SOURCES, load_vnego_config, save_vnego_config

        portal_map = {str(p["id"]): p for p in ALL_NEWS_SOURCES}
        if portal_id not in portal_map:
            raise HTTPException(status_code=400, detail="Hãy chọn đầu báo hợp lệ (VNE-GO, Dân Trí DT360 hoặc Tuổi Trẻ Video).")

        vcfg = load_vnego_config()
        enabled_channels = list(vcfg.get("enabled_channels") or [])
        if not any(str(c).strip().lstrip("@").lower() == clean_ch_lower for c in enabled_channels):
            enabled_channels.append(clean_ch)
        enabled_sources = list(vcfg.get("enabled_sources") or [])
        if portal_id not in enabled_sources:
            enabled_sources.append(portal_id)
        save_vnego_config(
            {
                "enabled_channels": enabled_channels,
                "enabled_sources": enabled_sources,
            }
        )
        added_name = portal_map[portal_id]["label"]
        if apply_current_mode and mode_id:
            tool_modes["vnego"] = mode_id
            cfg_changed = True

    else:
        raise HTTPException(status_code=400, detail=f"Tool '{tool_id}' không hỗ trợ thêm nguồn nhanh tại đây.")

    if cfg_changed:
        cfg["tool_edit_modes"] = tool_modes
        cfg["source_edit_modes"] = source_modes
        sanitize_edit_mode_config_payload(cfg)
        tmp_path = f"{config_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=4)
        os.replace(tmp_path, config_path)

        if supabase_client:
            def _sync_quick_add_cloud():
                try:
                    storage_path = f"channels/{clean_ch}/config.json"
                    with open(config_path, "rb") as config_file:
                        try:
                            supabase_client.storage.from_("assets").upload(
                                storage_path, config_file, file_options={"upsert": True}
                            )
                        except Exception:
                            config_file.seek(0)
                            supabase_client.storage.from_("assets").update(
                                storage_path, config_file
                            )
                except Exception as cloud_error:
                    print(f"⚠️ Cloud storage sync warning ({clean_ch}): {cloud_error}")

            threading.Thread(target=_sync_quick_add_cloud, daemon=True).start()

    usage = get_edit_mode_usage(channel_id, request)
    return {
        "status": "success",
        "tool_id": tool_id,
        "added_name": added_name,
        "mode_id": mode_id,
        "tool_edit_modes": cfg.get("tool_edit_modes") or {},
        "source_edit_modes": cfg.get("source_edit_modes") or {},
        "usage": usage,
    }


@router.get("/api/article/channel-image/{channel_id}/{image_name}")
def get_channel_image(channel_id: str, image_name: str, request: Request):
    """Serve frame/logo PNG images from channel assets directory."""
    assert_channel_access(get_request_user(request), channel_id)
    project_root = PROJECT_ROOT
    # Only allow specific image names for security
    allowed_names = ["frame_intro.png", "frame_content.png", "frame.png", "logo.png"]
    if image_name not in allowed_names:
        return Response(status_code=404)
    image_path = os.path.join(project_root, "assets", "channels", channel_id, image_name)
    if os.path.exists(image_path):
        return FileResponse(image_path, media_type="image/png")
    return Response(status_code=404)


@router.get("/api/article/library")
def get_article_library(request: Request):
    """Return frame/logo library scoped to the current user (Admin owns all initial assets)."""
    user = get_request_user(request)
    return {
        "frames": list_user_library_files(
            user, "frame", extensions=(".png", ".jpg", ".jpeg", ".webp"), project_root=PROJECT_ROOT
        ),
        "logos": list_user_library_files(
            user, "logo", extensions=(".png", ".webp"), project_root=PROJECT_ROOT
        ),
    }


@router.post("/api/article/chrome/{channel_id}")
def open_article_chrome(channel_id: str, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    import subprocess
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    script = os.path.join(project_root, "apps", "creator_article", "article_chatgpt_automator.py")
    if not os.path.exists(script):
        return {
            "status": "error",
            "error": f"Không tìm thấy trình mở Chrome Article: {script}",
        }
    try:
        process = subprocess.Popen(
            [python_exe, script, "login", channel_id],
            cwd=os.path.dirname(script),
        )
    except Exception as exc:
        return {"status": "error", "error": f"Không thể khởi động Chrome Article: {exc}"}
    return {
        "status": "success",
        "pid": process.pid,
        "channel": channel_id,
        "profile": f"chrome_article_chatgpt_{channel_id}",
    }


@router.post("/api/article/cookies/{channel_id}")
def import_article_chatgpt_cookies(channel_id: str, payload: dict, request: Request):
    assert_channel_access(get_request_user(request), channel_id)
    from apps.creator_article.article_chatgpt_automator import (
        _clear_stale_singleton_lock,
        get_chrome_profile_dir,
        mark_profile_exited_cleanly,
    )
    from shared.core.chatgpt_cookie_importer import import_cookies_to_profile_dir

    raw_cookies = payload.get("cookies") or ""
    profile_dir = get_chrome_profile_dir(channel_id)
    if not _clear_stale_singleton_lock(profile_dir):
        return {
            "status": "error",
            "error": (
                f"Cửa sổ Chrome của kênh {channel_id} đang mở. Hãy dán cookie trực tiếp "
                "vào nút '🍪 Dán Cookie ChatGPT' ở góc phải cửa sổ Chrome đó, hoặc đóng Chrome lại rồi thử lại."
            ),
        }
    mark_profile_exited_cleanly(profile_dir)
    try:
        res = import_cookies_to_profile_dir(profile_dir, raw_cookies)
        return {"status": "success", "channel": channel_id, **res}
    except Exception as exc:
        return {"status": "error", "error": str(exc)}
