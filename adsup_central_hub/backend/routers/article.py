"""Article News pipeline, production jobs, storyboard/render, and channel config routes (`/api/article/*`)."""

from __future__ import annotations

import json
import mimetypes
import os
import subprocess
import sys
import threading
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from adsup_central_hub.backend.services import production_jobs
from adsup_central_hub.backend.core.deps import (
    ARTICLE_PROCESSED_LINKS_CONFIG_KEY,
    DEFAULT_CONTENT_PROFILE,
    ENV_FILE,
    PROJECT_ROOT,
    extract_operator_overrides,
    get_synced_content_profile,
    merge_content_profiles,
    save_tiktok_content_profile,
    supabase_client,
)
from adsup_central_hub.backend.core.process_manager import register_process
from shared.core.locked_script import build_storyboard, validate_locked_script

router = APIRouter(tags=["article"])

pipeline_process = None
pipeline_logs: list[str] = ["[Hệ thống] Sẵn sàng khởi động Tool Tin Tức..."]


def read_logs(process):
    global pipeline_logs
    for line in iter(process.stdout.readline, ""):
        line = line.strip()
        if line:
            pipeline_logs.append(line)
            if len(pipeline_logs) > 200:
                pipeline_logs.pop(0)


@router.get("/api/article/sources")
def get_article_sources():
    if not supabase_client:
        return {"error": "Supabase client not initialized"}
    try:
        res = supabase_client.table("article_sources").select("*").execute()
        return res.data
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/article/sources")
async def add_article_source(request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        data = await request.json()
        res = supabase_client.table("article_sources").insert(data).execute()
        return {"status": "success", "data": res.data}
    except Exception as e:
        return {"error": str(e)}


@router.put("/api/article/sources/{source_id}")
async def update_article_source(source_id: int, request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        data = await request.json()
        res = supabase_client.table("article_sources").update(data).eq("id", source_id).execute()
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


@router.delete("/api/article/sources/{source_id}")
def delete_article_source(source_id: int):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        res = supabase_client.table("article_sources").delete().eq("id", source_id).execute()
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/article/start")
def start_article_tool():
    global pipeline_process, pipeline_logs
    if pipeline_process and pipeline_process.poll() is None:
        return {"status": "error", "message": "Pipeline is already running"}
        
    pipeline_logs = ["[Hệ thống] Đang khởi động tiến trình ngầm..."]
    
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    cmd = [python_exe, "-u", "apps/creator_article/article_pipeline_core.py", "start"]
    
    pipeline_process = subprocess.Popen(
        cmd,
        cwd=project_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        bufsize=1
    )
    
    register_process("pipeline_process", pipeline_process)
    threading.Thread(target=read_logs, args=(pipeline_process,), daemon=True).start()
    return {"status": "started", "message": "Article tool started"}


@router.post("/api/article/stop")
def stop_article_tool():
    global pipeline_process, pipeline_logs
    if pipeline_process and pipeline_process.poll() is None:
        pipeline_process.terminate()
        pipeline_process = None
        register_process("pipeline_process", None)
        pipeline_logs.append("[Hệ thống] Đã gửi lệnh dừng an toàn (Terminate).")
        return {"status": "stopped", "message": "Article tool stopped"}
    return {"status": "error", "message": "No running pipeline found"}


@router.post("/api/article/start_once")
def start_article_pipeline_once():
    global pipeline_process, pipeline_logs
    if pipeline_process and pipeline_process.poll() is None: return {"status": "running"}
    pipeline_logs = ["[Hệ thống] Đang chạy Tool Tin Tức (Chạy 1 Lần)..."]
    project_root = PROJECT_ROOT
    python_exe = sys.executable
    cmd = [python_exe, "-u", "article_pipeline_core.py", "--run-once"]
    pipeline_process = subprocess.Popen(
        cmd, cwd=os.path.join(project_root, "apps", "creator_article"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", bufsize=1
    )
    register_process("pipeline_process", pipeline_process)
    threading.Thread(target=read_logs, args=(pipeline_process,), daemon=True).start()
    return {"status": "started"}


@router.get("/api/article/logs")
def get_article_logs():
    is_running = pipeline_process is not None and pipeline_process.poll() is None
    return {"logs": pipeline_logs, "is_running": is_running}


@router.get("/api/article/processed-links")
def get_article_processed_links(limit: int = 300, search: str = ""):
    if not supabase_client:
        return {"error": "Supabase not initialized"}
    try:
        safe_limit = max(1, min(int(limit or 300), 1000))
        search_text = str(search or "").strip().lower()
        project_root = PROJECT_ROOT
        fallback_path = os.path.join(project_root, "data", "article_processed_links.json")

        raw_items = []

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
def list_production_jobs(limit: int = 50):
    return {"items": production_jobs.list_jobs(limit=limit)}


@router.get("/api/article/production-jobs/{job_id}")
def get_production_job(job_id: str):
    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    return {
        "job": meta,
        "validation": production_jobs.load_job_artifact(job_id, "validation") or {},
        "storyboard": production_jobs.load_job_artifact(job_id, "storyboard") or {},
    }


@router.get("/api/article/production-jobs/{job_id}/storyboard")
def get_production_job_storyboard(job_id: str):
    storyboard = production_jobs.load_job_artifact(job_id, "storyboard")
    if storyboard is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    return storyboard


@router.get("/api/article/production-jobs/{job_id}/source.json")
def get_production_job_source(job_id: str):
    source = production_jobs.load_job_artifact(job_id, "source")
    if source is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    return source


@router.post("/api/article/production-jobs/{job_id}/media-plan")
def create_production_job_media_plan(job_id: str):
    """Tìm tư liệu Pexels cho từng beat và ghi media plan + manifest vào job."""
    from apps.creator_article.media_planner import plan_media_for_job

    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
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
def retry_production_job_media(job_id: str):
    """Tìm lại ảnh/video thật cho các beat đang media_required/missing/rejected (P4 #21)."""
    from apps.creator_article.media_planner import retry_missing_media_for_job

    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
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

    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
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
def validate_production_job_visual_plan(job_id: str):
    """Validate schema visual_plan đầy đủ trước render (P4 #18-#22)."""
    from shared.core.video.visual_plan import validate_visual_plan_schema

    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    plan = production_jobs.load_job_artifact(job_id, "media_plan")
    if plan is None:
        raise HTTPException(status_code=404, detail="Job chưa có media plan.")
    job_dir = production_jobs._safe_job_dir(job_id)
    report = validate_visual_plan_schema(plan, require_media_ready=True, job_dir=job_dir)
    if report.get("job_status") == "media_required":
        production_jobs.set_job_status(job_id, "media_required")
    return report


@router.get("/api/article/production-jobs/{job_id}/media-plan")
def get_production_job_media_plan(job_id: str):
    plan = production_jobs.load_job_artifact(job_id, "media_plan")
    if plan is None:
        raise HTTPException(status_code=404, detail="Job chưa có media plan.")
    return plan


@router.get("/api/article/production-jobs/{job_id}/assets-manifest")
def get_production_job_assets_manifest(job_id: str):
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
def render_production_job_preview(job_id: str, allow_graphics_only: bool = False):
    """Render preview KHÔNG voice từ media plan hiện có (renderer mới, Giai đoạn 3)."""
    from apps.creator_article.video_renderer import render_preview

    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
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
def get_production_job_preview_video(job_id: str):
    from fastapi.responses import FileResponse

    path = production_jobs.job_file_path(job_id, "preview.mp4")
    if path is None:
        raise HTTPException(status_code=404, detail="Job chưa có preview.mp4 — hãy render thử trước.")
    return FileResponse(path, media_type="video/mp4", filename=f"preview_{job_id}.mp4")


@router.post("/api/article/production-jobs/{job_id}/render-final")
def render_production_job_final(job_id: str, allow_graphics_only: bool = False):
    """Dựng final.mp4 hoàn chỉnh: TTS + phụ đề + BGM/SFX (Giai đoạn 4).

    Lưu ý: gọi TTS voice.adsup.vn rồi encode lại toàn bộ video nên có thể mất
    vài phút — frontend phải hiển thị trạng thái đang chạy và không gửi lại.
    """
    from apps.creator_article.final_video import render_final_video

    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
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
def get_production_job_final_video(job_id: str):
    from fastapi.responses import FileResponse

    path = production_jobs.job_file_path(job_id, "final.mp4")
    if path is None:
        raise HTTPException(status_code=404, detail="Job chưa có final.mp4 — hãy bấm 'Dựng video' trước.")
    return FileResponse(path, media_type="video/mp4", filename=f"final_{job_id}.mp4")


@router.post("/api/article/production-jobs/{job_id}/approve")
def approve_production_job(job_id: str):
    """Operator duyệt job đang needs_review (evidence đã tự kiểm tra bằng tay)."""
    from datetime import datetime, timezone

    meta = production_jobs.load_job(job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    media_plan = production_jobs.load_job_artifact(job_id, "media_plan") or {}
    plan_status = str(media_plan.get("status") or "")
    status_map = {"ready": "assets_ready", "partial": "assets_partial", "graphics_only": "graphics_only"}
    restored = status_map.get(plan_status, "imported")
    meta = production_jobs.set_job_status(job_id, restored) or meta
    meta["operator_approved"] = True
    meta["approved_at"] = datetime.now(timezone.utc).isoformat()
    directory = production_jobs._safe_job_dir(job_id)
    production_jobs._atomic_write_json(os.path.join(directory, "job.json"), meta)
    return {"ok": True, "status": meta.get("status"), "operator_approved": True}


@router.get("/api/article/config/{channel_id}")
def get_channel_config(channel_id: str):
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
    import json
    import threading

    project_root = PROJECT_ROOT
    config_path = os.path.join(project_root, "assets", "channels", channel_id, "config.json")
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    try:
        data = await request.json()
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


@router.get("/api/article/channel-image/{channel_id}/{image_name}")
def get_channel_image(channel_id: str, image_name: str):
    """Serve frame/logo PNG images from channel assets directory."""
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
def get_article_library():
    import os
    project_root = PROJECT_ROOT
    
    def get_files(folder):
        lib_dir = os.path.join(project_root, "assets", folder)
        if not os.path.exists(lib_dir):
            return []
        files = [f for f in os.listdir(lib_dir) if f.endswith(".png")]
        return sorted(files)
        
    return {
        "frames": get_files("frame"),
        "logos": get_files("logo")
    }


@router.post("/api/article/chrome/{channel_id}")
def open_article_chrome(channel_id: str):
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
def import_article_chatgpt_cookies(channel_id: str, payload: dict):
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
