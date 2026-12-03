"""Stage 3 (Render): Voice TTS generation, channel assets, OpenCV frame check, Remix & VideoQA."""

from __future__ import annotations

import os
import time
from typing import Any

from core.channel_editorial import get_channel_voice_speed
from core.pipeline_state import PipelineStageError
from core.quality_log import append_quality_event
from core.video_qa import run_video_qa
from modules.video_remix import create_video_from_source_video
from services.sheet_api import update_voice_links
from services.supabase_api import SupabaseAPI
from services.tts_api import create_voice_full_pipeline
from shared.core.tiktok_pipeline.config import (
    FONT_DIR,
    FRAME_DIR,
    LOGO_DIR,
    TEMP_VOICE_DIR,
    resolve_rerouted_channel_bundle,
    resolve_tone_voice_id,
)


def handle_tts_and_update_sheet(
    api_key,
    text,
    voice_id,
    row_idx,
    sheet_url,
    is_title: bool = False,
    save_dir=None,
    speed: float = 1.03,
):
    if not text:
        return None, None

    label = "Tiêu đề" if is_title else "Nội dung"
    actual_save_dir = save_dir if save_dir else TEMP_VOICE_DIR
    file_name = f"tts_{row_idx}_{int(time.time())}_{'title' if is_title else 'content'}.wav"

    print(f"   🔊 Đang xử lý TTS {label} (Gọi qua VieNeu Server)...")

    try:
        local_path = create_voice_full_pipeline(
            text=text,
            save_dir=actual_save_dir,
            filename=file_name,
            profile_id=voice_id,
            rvc_model=voice_id,
            rvc_pitch=0,
            emotion="binh_thuong",
            speed=speed,
            api_key=api_key,
        )

        if local_path and os.path.exists(local_path):
            print(f"   ✅ TTS Server Thành công: {local_path}")

            if sheet_url and row_idx:
                if is_title:
                    update_voice_links(
                        sheet_url, row_idx, title_voice_link="local_file", content_voice_link=None
                    )
                else:
                    update_voice_links(
                        sheet_url, row_idx, title_voice_link=None, content_voice_link="local_file"
                    )

            return "local_file", local_path

        return None, None

    except Exception as exc:
        print(f"   ❌ Lỗi tạo TTS Local: {exc}", flush=True)
        return None, None


def voice_render_and_qa(
    ctx,
    *,
    lifecycle,
    ai_result: dict,
    row_data: dict,
    paths: dict,
    vid_url: str,
    src_url: str,
    target_tid: str,
    target_voice_id: str,
    target_render_settings: dict,
    target_sheet_name: str,
    sheet_url: str,
    tts_api_key: str,
    rerouted_bundle: dict | None,
    rerouted_account_cache: dict,
    quality_score: int,
) -> dict[str, Any]:
    """Synthesize Voice TTS, resolve frame/logo/font assets, render video, and run VideoQA."""
    tone = row_data.get("tone", "Trung tính")
    selected_voice_id = resolve_tone_voice_id(target_tid, tone, target_voice_id)
    channel_voice_speed = get_channel_voice_speed(
        target_tid,
        story_type=ai_result.get("story_type", ""),
        tone=ai_result.get("tone", ""),
        is_sensitive=bool(ai_result.get("is_sensitive", False)),
    )
    ctx.logger.info(
        f"   🎵 Tone: {tone} -> Voice ID: {selected_voice_id} | Speed: {channel_voice_speed} | Kênh: {target_tid}"
    )

    tts_sheet_url = sheet_url if target_sheet_name != "facebook" else None
    _, local_content = handle_tts_and_update_sheet(
        tts_api_key,
        row_data.get("content_text", ""),
        selected_voice_id,
        row_data["row"],
        tts_sheet_url,
        False,
        save_dir=ctx.temp_dir,
        speed=channel_voice_speed,
    )
    local_title = None
    if row_data.get("title_text"):
        _, local_title = handle_tts_and_update_sheet(
            tts_api_key,
            row_data["title_text"],
            selected_voice_id,
            row_data["row"],
            tts_sheet_url,
            True,
            save_dir=ctx.temp_dir,
            speed=channel_voice_speed,
        )

    if not local_content:
        raise PipelineStageError("voiced", "TTS_FAILED", "Không tạo được Voice Content.")
    lifecycle.advance("voiced")

    ctx.logger.info(f"   🎬 Chuẩn bị Remixing (kênh {target_tid})...")
    assets_conf = target_render_settings.get("assets", {})
    t_frame_name = assets_conf.get("title_frame_filename")
    c_frame_name = assets_conf.get("content_frame_filename")
    font_name = target_render_settings.get("text_overlay_settings", {}).get("font_filename")

    def download_if_missing(folder_type: str, local_dir: str, file_name: str | None):
        if not file_name:
            return None
        full_path = os.path.join(local_dir, file_name)
        if not os.path.exists(full_path):
            ctx.logger.info(f"   📥 Không có file '{file_name}'. Đang tải từ Supabase...")
            SupabaseAPI.download_asset("assets", folder_type, local_dir, file_name)
        else:
            ctx.logger.info(f"   ✅ Đã có file '{file_name}' trong máy.")
        return full_path

    if rerouted_bundle:
        title_frame_full_path = rerouted_bundle["title_frame_path"]
        content_frame_full_path = rerouted_bundle["content_frame_path"]
        title_logo_full_path = rerouted_bundle["title_logo_path"]
        content_logo_full_path = rerouted_bundle["content_logo_path"]
    else:
        title_frame_full_path = download_if_missing("frame", FRAME_DIR, t_frame_name)
        content_frame_full_path = download_if_missing("frame", FRAME_DIR, c_frame_name)
        t_logo_name = assets_conf.get("title_logo_filename", assets_conf.get("logo_filename"))
        c_logo_name = assets_conf.get("content_logo_filename", assets_conf.get("logo_filename"))
        title_logo_full_path = download_if_missing("logo", LOGO_DIR, t_logo_name)
        content_logo_full_path = download_if_missing("logo", LOGO_DIR, c_logo_name)

    if not title_frame_full_path or not os.path.exists(title_frame_full_path):
        default_bundle = resolve_rerouted_channel_bundle(
            target_tid,
            fallback_render_settings=target_render_settings,
            fallback_voice_id=target_voice_id,
            account_cache=rerouted_account_cache,
        )
        if default_bundle.get("title_frame_path") and os.path.exists(default_bundle["title_frame_path"]):
            title_frame_full_path = default_bundle["title_frame_path"]
            ctx.logger.info(
                f"   🖼️ Nguồn chưa gắn Frame riêng → tự dùng Frame mặc định của kênh {target_tid}: "
                f"{os.path.basename(title_frame_full_path)}"
            )
        if (not content_frame_full_path or not os.path.exists(content_frame_full_path)) and default_bundle.get("content_frame_path"):
            if os.path.exists(default_bundle["content_frame_path"]):
                content_frame_full_path = default_bundle["content_frame_path"]
        if not target_render_settings.get("text_overlay_settings"):
            target_render_settings = default_bundle["render_settings"]
            font_name = target_render_settings.get("text_overlay_settings", {}).get("font_filename") or font_name

    download_if_missing("font", FONT_DIR, font_name)

    final_have_frame = bool(ai_result.get("have_frame"))
    final_frame_end = ai_result.get("detected_competitor_frame_end_sec")
    try:
        from shared.core.frame_detector import cross_check_have_frame

        final_have_frame, final_frame_end, cv_res, tag = cross_check_have_frame(
            paths["original"],
            ai_have_frame=final_have_frame,
            ai_frame_end_sec=final_frame_end,
        )
        if tag in ("cv_override_to_true", "cv_override_to_false"):
            ctx.logger.info(
                f"   🔄 TikTok kiểm chéo 2 chiều (ChatGPT={bool(ai_result.get('have_frame'))} → "
                f"OpenCV={final_have_frame}, tag={tag}, conf={cv_res.confidence:.2f})"
            )
    except Exception as cv_err:
        ctx.logger.warning(f"   ⚠️ TikTok OpenCV kiểm chéo lỗi ({cv_err}) → giữ theo ChatGPT")

    render_result = create_video_from_source_video(
        audio_url=local_content,
        source_video_url=paths["original"],
        title_audio_url=local_title,
        title_tiktok=row_data.get("title_text", "Video Viral"),
        content_text=row_data.get("title_text", "Video Viral"),
        script_url=tts_sheet_url,
        row_index=row_data["row"],
        tiktok_id=target_tid,
        override_config=target_render_settings,
        output_filename=f"final_{target_tid}_{int(time.time())}.mp4",
        temp_dir=ctx.temp_dir,
        title_frame_path=title_frame_full_path,
        content_frame_path=content_frame_full_path,
        title_logo_path=title_logo_full_path,
        content_logo_path=content_logo_full_path,
        target_channel_url=src_url,
        tone=tone,
        music_mood=row_data.get("music_mood"),
        music_energy=row_data.get("music_energy", 2),
        is_sensitive=row_data.get("is_sensitive", False),
        beats=ai_result.get("beats"),
        script_text=ai_result.get("script_voice", ""),
        subtitle_style=ai_result.get("subtitle_style", "keyword_highlight"),
        have_frame=final_have_frame,
        frame_end_sec=final_frame_end,
    )
    final_path = (
        render_result.get("final_path") if isinstance(render_result, dict) else render_result
    )
    if not final_path or not os.path.exists(final_path):
        render_error = render_result.get("error", "") if isinstance(render_result, dict) else ""
        raise PipelineStageError(
            "rendered",
            "RENDER_FAILED",
            "Renderer không tạo ra file MP4." + (f" Chi tiết: {render_error}" if render_error else ""),
        )
    lifecycle.advance("rendered")

    render_subtitle_path = (
        render_result.get("subtitle_ass_path", "") if isinstance(render_result, dict) else ""
    )
    render_watermark_detected = (
        bool(render_result.get("watermark_detected")) if isinstance(render_result, dict) else False
    )
    qa_result = run_video_qa(
        final_path,
        subtitle_ass_path=render_subtitle_path or "",
        watermark_detected=render_watermark_detected,
    )
    if render_subtitle_path and os.path.exists(render_subtitle_path):
        try:
            os.remove(render_subtitle_path)
        except OSError:
            pass
    if not qa_result.passed:
        raise PipelineStageError(
            "qa_passed",
            qa_result.error_code or "VIDEO_QA_FAILED",
            "VideoQA chặn upload: " + ", ".join(qa_result.blocking_errors),
        )
    lifecycle.advance("qa_passed")
    append_quality_event(
        "tiktok_matrix",
        target_tid,
        quality_score,
        "qa_passed",
        stage="qa_passed",
        item_id=vid_url,
        qa=qa_result.to_dict(),
    )

    return {
        "final_path": final_path,
        "qa_result": qa_result,
    }
