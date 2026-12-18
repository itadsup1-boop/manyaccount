"""Stage 3 (Render): Media planning/search, image rights, Voice TTS, FFmpeg render & VideoQA."""

from __future__ import annotations

import json
import os
import shutil
import time
from typing import Any

from apps.creator_article.article_ffmpeg import create_article_video
from apps.creator_article.pipeline.config import (
    PROJECT_ROOT,
    VOICE_PROFILE_ID,
    append_article_quality_log,
    trace_pipeline_step,
)
from apps.creator_article.pipeline.processed_store import normalize_article_url
from shared.core.channel_editorial import TARGET_VOICE_SPEED, get_channel_voice_speed
from shared.core.pipeline_state import PipelineStageError
from shared.core.rights_guard import guard_image_assets
from shared.core.video.source_credit import SourceCreditError, apply_source_credit
from shared.core.video_qa import run_video_qa
from shared.core.vietnamese_accent import is_vietnamese_accented_valid
from shared.services.tts_api import create_voice_full_pipeline, probe_audio_duration


def render_production_job_video(
    *,
    lifecycle,
    id_tiktok: str,
    article_url: str,
    job_dir: str,
    prod_job_id: str,
    quality_score: int,
    source_metadata: dict,
    decision_id: str = "",
    article_data: dict | None = None,
) -> dict[str, Any]:
    """Render via the locked-script pipeline: media_planner -> final_video -> VideoQA."""
    print(
        f"   [KÊNH {id_tiktok}] 🎬 Sử dụng luồng dựng video mới "
        f"(media_planner -> video_renderer -> final_video) cho job {prod_job_id}..."
    )
    from shared.adapters.storage.production_job_repo import JOBS_DIR, set_job_status
    from apps.creator_article.final_video import render_final_video
    from apps.creator_article.media_planner import plan_media_for_job, retry_missing_media_for_job
    from shared.core.video.visual_plan import evaluate_job_media_readiness, validate_visual_plan_schema

    # Gom toàn bộ ảnh thật đã cào trực tiếp từ bài báo gốc làm nguồn ảnh báo chí dự phòng hợp lệ
    article_image_assets: list[Any] = []
    if isinstance(article_data, dict):
        seen_paths: set[str] = set()
        for item in article_data.get("image_assets") or []:
            if isinstance(item, dict):
                p = str(item.get("path") or item.get("local_path") or "").strip()
                if p and p not in seen_paths:
                    seen_paths.add(p)
                    article_image_assets.append(item)
        for img_path in article_data.get("images") or []:
            p = str(img_path or "").strip()
            if p and p not in seen_paths:
                seen_paths.add(p)
                article_image_assets.append(
                    {
                        "path": p,
                        "source_url": str(article_data.get("source_url") or article_url or ""),
                        "source_name": str(article_data.get("source_name") or "article_source"),
                    }
                )

    trace_pipeline_step(
        id_tiktok, article_url, "media_assets", "started", normalize_url_fn=normalize_article_url
    )
    try:
        plan_res = plan_media_for_job(
            prod_job_id,
            article_image_assets=article_image_assets or None,
        )
    except Exception as plan_err:
        raise PipelineStageError(
            "rendered",
            "MEDIA_PLAN_FAILED",
            f"Lỗi lập kế hoạch tư liệu cho job {prod_job_id}: {plan_err}",
        ) from plan_err

    # P4 #21: Nếu có beat yêu cầu ảnh thật nhưng chưa có media -> tự động tìm lại 1 lượt trước khi chuyển media_required
    plan_obj = plan_res.get("plan") or {}
    prod_job_dir = os.path.join(JOBS_DIR, str(prod_job_id))
    readiness = evaluate_job_media_readiness(
        plan_obj, manifest=plan_res.get("manifest") or [], job_dir=prod_job_dir
    )
    if not readiness["ready_to_render"]:
        print(
            f"   [KÊNH {id_tiktok}] 🔄 Thiếu media ở các beat {readiness['missing_media_beats']}; "
            "đang thử tìm lại ảnh thật (retry_missing_media_for_job)..."
        )
        try:
            plan_res = retry_missing_media_for_job(
                prod_job_id,
                article_image_assets=article_image_assets or None,
            )
            plan_obj = plan_res.get("plan") or {}
            readiness = evaluate_job_media_readiness(
                plan_obj, manifest=plan_res.get("manifest") or [], job_dir=prod_job_dir
            )
        except Exception as retry_err:
            print(f"   [KÊNH {id_tiktok}] ⚠️ Lỗi tìm lại ảnh: {retry_err}")

    plan_summary = plan_obj.get("summary") or {}
    plan_status = plan_obj.get("status") or "ready"
    print(
        f"   [KÊNH {id_tiktok}] 📦 Media Plan ({plan_status}, job_status={readiness['job_status']}): "
        f"broll={plan_summary.get('broll', 0)}, "
        f"data_graphic={plan_summary.get('data_graphic', 0)}, "
        f"map_graphic={plan_summary.get('map_graphic', 0)}, "
        f"quote_card={plan_summary.get('quote_card', 0)}, "
        f"fact_card={plan_summary.get('fact_card', 0)}, "
        f"fallback={plan_summary.get('no_asset_found', 0)}"
    )
    if not readiness["ready_to_render"]:
        set_job_status(prod_job_id, "media_required")
        raise PipelineStageError(
            "rendered",
            "MEDIA_REQUIRED",
            (
                f"Job {prod_job_id} chuyển sang trạng thái media_required: các beat "
                f"{readiness['missing_media_beats']} yêu cầu ảnh thật nhưng chưa có media đạt chuẩn — "
                "đã chặn render video toàn chữ."
            ),
        )
    # P4 #22: Validate đầy đủ schema visual_plan trước khi gọi render
    schema_check = validate_visual_plan_schema(
        plan_obj, require_media_ready=True, job_dir=prod_job_dir
    )
    if not schema_check["passed"]:
        err_summary = "; ".join(e.get("message", "") for e in schema_check["errors"][:4])
        raise PipelineStageError(
            "rendered",
            "VISUAL_PLAN_INVALID",
            f"Visual plan không đạt schema validation trước render: {err_summary}",
        )
    set_job_status(prod_job_id, "assets_ready")
    trace_pipeline_step(
        id_tiktok, article_url, "media_assets", "completed",
        normalize_url_fn=normalize_article_url, metadata=plan_summary,
    )
    trace_pipeline_step(
        id_tiktok, article_url, "image_rights", "completed",
        normalize_url_fn=normalize_article_url, metadata={"status": "strict_manifest_verified"},
    )

    trace_pipeline_step(
        id_tiktok, article_url, "voice", "started", normalize_url_fn=normalize_article_url
    )
    trace_pipeline_step(
        id_tiktok, article_url, "render", "started", normalize_url_fn=normalize_article_url
    )
    try:
        final_res = render_final_video(prod_job_id)
    except Exception as render_err:
        err_text = str(render_err)
        if err_text.startswith("MEDIA_REQUIRED"):
            set_job_status(prod_job_id, "media_required")
            raise PipelineStageError("rendered", "MEDIA_REQUIRED", err_text) from render_err
        if err_text.startswith("VISUAL_PLAN_INVALID"):
            raise PipelineStageError("rendered", "VISUAL_PLAN_INVALID", err_text) from render_err
        if err_text.startswith("TTS_FAILED"):
            raise PipelineStageError("voiced", "TTS_FAILED", err_text) from render_err
        if err_text.startswith("QA_FAILED"):
            raise PipelineStageError("qa_passed", "VIDEO_QA_FAILED", err_text) from render_err
        raise PipelineStageError(
            "rendered",
            "RENDER_FAILED",
            f"Lỗi dựng final_video ({prod_job_id}): {render_err}",
        ) from render_err

    set_job_status(prod_job_id, "final_ready")
    final_report = final_res.get("report") or {}
    voice_meta = final_report.get("voice") or {}
    trace_pipeline_step(
        id_tiktok, article_url, "voice", "completed",
        normalize_url_fn=normalize_article_url, metadata=voice_meta,
    )
    lifecycle.advance("voiced")

    output_video_path = os.path.join(job_dir, f"final_{id_tiktok}_{int(time.time())}.mp4")
    shutil.copy2(final_res["output_path"], output_video_path)
    lifecycle.advance("rendered")
    trace_pipeline_step(
        id_tiktok, article_url, "render", "completed",
        normalize_url_fn=normalize_article_url,
        metadata={"output": output_video_path, "job_id": prod_job_id},
    )

    trace_pipeline_step(
        id_tiktok, article_url, "video_qa", "started", normalize_url_fn=normalize_article_url
    )
    qa_result = run_video_qa(output_video_path)
    if not qa_result.passed:
        trace_pipeline_step(
            id_tiktok, article_url, "video_qa", "failed",
            normalize_url_fn=normalize_article_url,
            message=", ".join(qa_result.blocking_errors),
            error_code=qa_result.error_code or "VIDEO_QA_FAILED",
        )
        raise PipelineStageError(
            "qa_passed",
            qa_result.error_code or "VIDEO_QA_FAILED",
            "VideoQA chặn upload: " + ", ".join(qa_result.blocking_errors),
        )
    lifecycle.advance("qa_passed")
    trace_pipeline_step(
        id_tiktok, article_url, "video_qa", "completed",
        normalize_url_fn=normalize_article_url, metadata=qa_result.to_dict(),
    )
    append_article_quality_log(
        "article", id_tiktok, quality_score, "qa_passed",
        stage="qa_passed", item_id=article_url, qa=qa_result.to_dict(), **source_metadata,
    )
    try:
        from shared.core.runtime.decision_log import (
            VideoDecisionLogStore,
            extract_visual_assets_from_job,
        )

        visual_assets = extract_visual_assets_from_job(prod_job_id)
        visual_assets.update(
            {
                "output_video_path": output_video_path,
                "qa_passed": bool(qa_result.passed),
                "duration_sec": float(getattr(qa_result, "duration", 0.0) or 0.0),
            }
        )
        VideoDecisionLogStore().record_decision(
            channel_id=id_tiktok,
            decision_id=decision_id,
            production_job_id=prod_job_id,
            visual_assets_used=visual_assets,
            timeline_event={
                "stage": "rendered_and_qa_passed",
                "status": "completed",
                "summary": (
                    f"Render hoàn tất ({visual_assets.get('assets_count', 0)} asset), "
                    f"VideoQA đạt ({getattr(qa_result, 'duration', 0.0):.1f}s)."
                ),
            },
        )
    except Exception:
        pass
    return {
        "status": "ok",
        "output_video_path": output_video_path,
        "qa_result": qa_result,
    }


def render_legacy_slideshow_video(
    img_searcher,
    *,
    lifecycle,
    id_tiktok: str,
    article_url: str,
    article_data: dict,
    ai_result: dict,
    job_dir: str,
    quality_score: int,
    source_metadata: dict,
) -> dict[str, Any]:
    """Fallback slideshow renderer when the script does not have valid locked beats."""
    trace_pipeline_step(
        id_tiktok, article_url, "media_assets", "started", normalize_url_fn=normalize_article_url
    )
    downloaded_imgs = article_data.get("images", [])[:7]
    downloaded_image_assets = [
        asset for asset in (article_data.get("image_assets") or []) if isinstance(asset, dict)
    ][:7]
    asset_by_path = {
        str(asset.get("path") or asset.get("local_path")): asset
        for asset in downloaded_image_assets
        if str(asset.get("path") or asset.get("local_path") or "").strip()
    }
    for image_path in downloaded_imgs:
        asset_by_path.setdefault(
            str(image_path),
            {
                "path": image_path,
                "source_url": article_data.get("source_url") or article_url,
                "source_name": article_data.get("source_name") or "article",
                "rights_status": "unknown",
            },
        )
    downloaded_videos = article_data.get("videos", [])

    if downloaded_imgs:
        filtered_imgs = img_searcher.filter_quality_images(downloaded_imgs, channel_id=id_tiktok)
        if len(filtered_imgs) < len(downloaded_imgs):
            print(
                f"   [KÊNH {id_tiktok}] 🧹 Lọc ảnh bài báo: "
                f"{len(downloaded_imgs)} → {len(filtered_imgs)} ảnh đạt chuẩn."
            )
        downloaded_imgs = filtered_imgs

    if not downloaded_imgs:
        print(f"   [KÊNH {id_tiktok}] ⚠️ Bài báo không có ảnh gốc, sẽ tìm toàn bộ ảnh từ DuckDuckGo...")

    target_images = 10
    if len(downloaded_imgs) < target_images:
        scenes = ai_result.get("scenes", [])
        beats = ai_result.get("beats", [])
        img_prompts = ai_result.get("image_prompts", [])
        search_prompts: list[str] = []

        if isinstance(beats, list):
            for beat in beats:
                if not isinstance(beat, dict):
                    continue
                vq = str(beat.get("visual_query") or beat.get("visual_description") or "").strip()
                if len(vq) > 8 and not vq.upper().startswith(("DATA GRAPHIC:", "MAP GRAPHIC:")):
                    if vq not in search_prompts:
                        search_prompts.append(vq)

        if isinstance(img_prompts, list):
            for ip in img_prompts:
                ip_str = str(ip or "").strip()
                if len(ip_str) > 8 and not ip_str.upper().startswith(("DATA GRAPHIC:", "MAP GRAPHIC:")):
                    if ip_str not in search_prompts:
                        search_prompts.append(ip_str)

        if isinstance(scenes, list):
            for scene in scenes:
                if not isinstance(scene, dict):
                    continue
                vd = str(scene.get("visual_description") or "").strip()
                if len(vd) > 8 and not vd.upper().startswith(("DATA GRAPHIC:", "MAP GRAPHIC:")):
                    if vd not in search_prompts:
                        search_prompts.append(vd)

        needed = target_images - len(downloaded_imgs)
        if search_prompts:
            search_prompts = search_prompts[-needed:]
            print(
                f"   [KÊNH {id_tiktok}] 🔎 Thiếu ảnh, đang tìm thêm {needed} ảnh chất lượng cao (ưu tiên SerpApi)..."
            )
            extra_imgs = img_searcher.download_missing_images(
                search_prompts, job_dir, channel_id=id_tiktok
            )
            downloaded_imgs.extend(extra_imgs)
            for asset in getattr(img_searcher, "last_download_metadata", []):
                if isinstance(asset, dict):
                    asset_path = str(asset.get("path") or asset.get("local_path") or "")
                    if asset_path:
                        asset_by_path[asset_path] = asset
            for image_path in downloaded_imgs:
                asset_by_path.setdefault(
                    str(image_path),
                    {
                        "path": image_path,
                        "source_url": article_data.get("source_url") or article_url,
                        "source_name": article_data.get("source_name") or "article",
                        "rights_status": "unknown",
                    },
                )

    if not downloaded_imgs:
        raise PipelineStageError(
            "rendered", "MEDIA_ASSETS_MISSING", "Không tìm được ảnh phù hợp để dựng video."
        )

    downloaded_image_assets = [
        asset_by_path[str(image_path)]
        for image_path in downloaded_imgs
        if str(image_path) in asset_by_path
    ]
    trace_pipeline_step(
        id_tiktok, article_url, "media_assets", "completed",
        normalize_url_fn=normalize_article_url,
        metadata={"images": len(downloaded_imgs), "videos": len(downloaded_videos)},
    )
    trace_pipeline_step(
        id_tiktok, article_url, "image_rights", "started", normalize_url_fn=normalize_article_url
    )
    image_rights_report = guard_image_assets(downloaded_image_assets)
    source_metadata.update({"image_rights": image_rights_report.to_dict()})
    trace_pipeline_step(
        id_tiktok,
        article_url,
        "image_rights",
        "completed" if image_rights_report.passed else "failed",
        normalize_url_fn=normalize_article_url,
        message="; ".join(image_rights_report.errors),
        metadata={"status": image_rights_report.status},
    )
    if image_rights_report.warnings:
        print(f"   [KÊNH {id_tiktok}] ⚠️ Image rights review: " + "; ".join(image_rights_report.warnings))
    if not image_rights_report.passed:
        raise PipelineStageError(
            "selected",
            "IMAGE_RIGHTS_FAILED",
            "Image rights không đạt: " + "; ".join(image_rights_report.errors),
            retryable=False,
        )

    print(
        f"   [KÊNH {id_tiktok}] 📸 Tổng số ảnh để làm video: {len(downloaded_imgs)}, Số video: {len(downloaded_videos)}"
    )

    # Voice synthesis
    print(f"   [KÊNH {id_tiktok}] 🗣️ Bắt đầu sinh Voice OmniVoice...")
    trace_pipeline_step(
        id_tiktok, article_url, "voice", "started", normalize_url_fn=normalize_article_url
    )
    hook_text = str(
        ai_result.get("hook") or ai_result.get("selected_hook") or ai_result.get("title_tiktok") or ""
    ).strip()
    script_text = str(ai_result.get("script_voice", "") or "").strip()
    print(
        f"   [KÊNH {id_tiktok}] 📝 Hook voice: {len(hook_text.split())} từ, "
        f"{len(hook_text)} ký tự | Script voice: {len(script_text.split())} từ, "
        f"{len(script_text)} ký tự | Nội dung hook: {hook_text[:180]}",
        flush=True,
    )

    tone = ai_result.get("tone", "Trung tính")
    music_mood = ai_result.get("music_mood")
    music_energy = ai_result.get("music_energy", 2)
    is_sensitive = ai_result.get("is_sensitive", False)
    channel_voice_id = VOICE_PROFILE_ID
    _ = get_channel_voice_speed(
        id_tiktok,
        story_type=ai_result.get("story_type", ""),
        tone=tone,
        is_sensitive=bool(is_sensitive),
    )
    try:
        channel_dir = os.path.join(PROJECT_ROOT, "assets", "channels", id_tiktok)
        voice_cfg_path = os.path.join(channel_dir, "voice_config.json")
        if os.path.exists(voice_cfg_path):
            with open(voice_cfg_path, "r", encoding="utf-8") as fh:
                voice_cfg = json.load(fh)
                tone_id = voice_cfg.get(tone, "").strip()
                neutral_id = voice_cfg.get("Trung tính", "").strip()
                if tone_id:
                    channel_voice_id = tone_id
                elif neutral_id:
                    channel_voice_id = neutral_id
    except Exception:
        pass
    channel_voice_speed = TARGET_VOICE_SPEED
    try:
        from shared.core.video.edit_mode_config import load_channel_config_raw, resolve_effective_edit_mode

        raw_ch_cfg = load_channel_config_raw(id_tiktok, project_root=PROJECT_ROOT)
        default_m = str(raw_ch_cfg.get("default_edit_mode") or "").strip()
        req_m = "article_news"
        if default_m and default_m != "article_news":
            for item in (raw_ch_cfg.get("custom_edit_modes") or []):
                if (
                    isinstance(item, dict)
                    and str(item.get("id") or "").strip() == default_m
                    and str(item.get("base_mode") or "").strip() == "article_news"
                ):
                    req_m = default_m
                    break
        resolved_art_mode = resolve_effective_edit_mode(
            id_tiktok, req_m, raw_config=raw_ch_cfg, project_root=PROJECT_ROOT
        )
        if resolved_art_mode.get("has_override") or resolved_art_mode.get("is_custom"):
            channel_voice_speed = float(resolved_art_mode.get("voice_speed") or TARGET_VOICE_SPEED)
    except Exception:
        pass
    print(f"   [KÊNH {id_tiktok}] 🎵 Tone: {tone} -> Voice ID: {channel_voice_id} | Speed: {channel_voice_speed}")

    combined_voice_text = f"{hook_text} {script_text}".strip()
    is_valid_accent, _unacc_ratio, accent_reason = is_vietnamese_accented_valid(
        combined_voice_text, max_unaccented_ratio=0.30, min_words_to_check=15
    )
    if not is_valid_accent:
        print(
            f"   [KÊNH {id_tiktok}] ❌ PHÁT HIỆN LỖI TIẾNG VIỆT KHÔNG DẤU TRƯỚC KHI GỌI TOOL VOICE: {accent_reason} "
            "-> BỎ BÀI BÁO NÀY (không gửi sang tool voice, không dựng video)!"
        )
        trace_pipeline_step(
            id_tiktok, article_url, "voice", "skipped",
            normalize_url_fn=normalize_article_url,
            message=f"Bỏ bài do tiếng Việt không dấu: {accent_reason}",
        )
        append_article_quality_log(
            "article", id_tiktok, int(ai_result.get("quality_score", 0)), "skip",
            f"Bỏ bài do tiếng Việt không dấu: {accent_reason}", **source_metadata,
        )
        return {"status": "skipped"}

    voice_hook_path = None
    voice_script_path = None
    try:
        if hook_text:
            voice_hook_path = create_voice_full_pipeline(
                hook_text, job_dir, "hook_voice.wav", channel_voice_id, speed=channel_voice_speed
            )
        if script_text:
            voice_script_path = create_voice_full_pipeline(
                script_text, job_dir, "script_voice.wav", channel_voice_id, speed=channel_voice_speed
            )
    except Exception as exc:
        raise PipelineStageError("voiced", "TTS_FAILED", f"Lỗi sinh voice: {exc}") from exc

    if hook_text and not voice_hook_path:
        raise PipelineStageError(
            "voiced", "TTS_FAILED", "Không tạo được hook_voice; không tiếp tục dựng video bị mất câu mở đầu."
        )
    if script_text and not voice_script_path:
        raise PipelineStageError(
            "voiced", "TTS_FAILED", "Không tạo được script_voice; không tiếp tục dựng video thiếu lời đọc."
        )
    if not downloaded_imgs or (not voice_hook_path and not voice_script_path):
        raise PipelineStageError("voiced", "TTS_FAILED", "Thiếu ảnh hoặc voice để dựng video.")

    trace_pipeline_step(
        id_tiktok,
        article_url,
        "voice",
        "completed",
        normalize_url_fn=normalize_article_url,
        metadata={
            "hook_voice": bool(voice_hook_path),
            "script_voice": bool(voice_script_path),
            "hook_words": len(hook_text.split()),
            "script_words": len(script_text.split()),
            "hook_duration": round(probe_audio_duration(voice_hook_path), 3),
            "script_duration": round(probe_audio_duration(voice_script_path), 3),
        },
    )
    lifecycle.advance("voiced")

    print(f"   [KÊNH {id_tiktok}] 🎬 Đang dựng FFmpeg...")
    trace_pipeline_step(
        id_tiktok, article_url, "render", "started", normalize_url_fn=normalize_article_url
    )
    output_video_path = os.path.join(job_dir, f"final_{id_tiktok}_{int(time.time())}.mp4")
    appended_video_path = downloaded_videos[0] if downloaded_videos else None
    try:
        create_article_video(
            id_tiktok=id_tiktok,
            image_paths=downloaded_imgs,
            hook_voice_path=voice_hook_path,
            script_voice_path=voice_script_path,
            output_path=output_video_path,
            hook_text=hook_text,
            appended_video_path=appended_video_path,
            tone=tone,
            script_text=script_text,
            music_mood=music_mood,
            music_energy=music_energy,
            is_sensitive=is_sensitive,
            beats=ai_result.get("beats"),
            subtitle_style=ai_result.get("subtitle_style", "keyword_highlight"),
        )
    except Exception as error:
        raise PipelineStageError("rendered", "RENDER_FAILED", f"Render FFmpeg lỗi: {error}") from error

    if not os.path.exists(output_video_path):
        raise PipelineStageError("rendered", "RENDER_FAILED", "Render FFmpeg không tạo ra file MP4.")
    article_source_name = str(article_data.get("source_name") or "").strip()
    if article_source_name:
        try:
            apply_source_credit(output_video_path, article_source_name)
            print(f"   [KÊNH {id_tiktok}] 🏷️ Đã gắn nguồn: {article_source_name}")
        except SourceCreditError as exc:
            raise PipelineStageError(
                "rendered",
                "SOURCE_CREDIT_FAILED",
                f"Không chèn được tên nguồn lên video: {exc}",
            ) from exc
    lifecycle.advance("rendered")
    trace_pipeline_step(
        id_tiktok, article_url, "render", "completed",
        normalize_url_fn=normalize_article_url, metadata={"output": output_video_path},
    )

    subtitle_ass_path = output_video_path.replace(".mp4", "_body.ass")
    trace_pipeline_step(
        id_tiktok, article_url, "video_qa", "started", normalize_url_fn=normalize_article_url
    )
    qa_result = run_video_qa(
        output_video_path,
        subtitle_ass_path=subtitle_ass_path if os.path.exists(subtitle_ass_path) else "",
        watermark_detected=bool(article_data.get("watermark_detected")),
    )
    if (
        not qa_result.passed
        and "BLACK_FRAME_DETECTED" in qa_result.blocking_errors
        and appended_video_path
    ):
        print(
            f"   [KÊNH {id_tiktok}] ⚠️ Video chèn có khung đen; "
            "đang dựng lại bản slideshow không chèn video nguồn...",
            flush=True,
        )
        try:
            create_article_video(
                id_tiktok=id_tiktok,
                image_paths=downloaded_imgs,
                hook_voice_path=voice_hook_path,
                script_voice_path=voice_script_path,
                output_path=output_video_path,
                hook_text=hook_text,
                appended_video_path=None,
                tone=tone,
                script_text=script_text,
                music_mood=music_mood,
                music_energy=music_energy,
                is_sensitive=is_sensitive,
                beats=ai_result.get("beats"),
                subtitle_style=ai_result.get("subtitle_style", "keyword_highlight"),
            )
            if article_source_name:
                apply_source_credit(output_video_path, article_source_name)
            qa_result = run_video_qa(
                output_video_path,
                subtitle_ass_path=subtitle_ass_path if os.path.exists(subtitle_ass_path) else "",
                watermark_detected=bool(article_data.get("watermark_detected")),
            )
        except Exception as fallback_error:
            print(
                f"   [KÊNH {id_tiktok}] ⚠️ Không dựng được bản slideshow dự phòng: {fallback_error}",
                flush=True,
            )

    if not qa_result.passed:
        trace_pipeline_step(
            id_tiktok, article_url, "video_qa", "failed",
            normalize_url_fn=normalize_article_url,
            message=", ".join(qa_result.blocking_errors),
            error_code=qa_result.error_code or "VIDEO_QA_FAILED",
        )
        print(
            f"   [KÊNH {id_tiktok}] 🔍 QA thực tế: "
            f"codec={qa_result.video_codec} pix_fmt={qa_result.pixel_format} "
            f"res={qa_result.resolution} fps={qa_result.fps} "
            f"audio={qa_result.audio_codec}/{qa_result.audio_sample_rate}/"
            f"{qa_result.audio_channels} lufs={qa_result.integrated_lufs}"
        )
        append_article_quality_log(
            "article", id_tiktok, quality_score, "failed",
            stage="qa_passed", item_id=article_url, qa=qa_result.to_dict(), **source_metadata,
        )
        raise PipelineStageError(
            "qa_passed",
            qa_result.error_code or "VIDEO_QA_FAILED",
            "VideoQA chặn upload: " + ", ".join(qa_result.blocking_errors),
        )

    lifecycle.advance("qa_passed")
    trace_pipeline_step(
        id_tiktok, article_url, "video_qa", "completed",
        normalize_url_fn=normalize_article_url, metadata=qa_result.to_dict(),
    )
    append_article_quality_log(
        "article", id_tiktok, quality_score, "qa_passed",
        stage="qa_passed", item_id=article_url, qa=qa_result.to_dict(), **source_metadata,
    )

    return {
        "status": "ok",
        "output_video_path": output_video_path,
        "qa_result": qa_result,
    }
