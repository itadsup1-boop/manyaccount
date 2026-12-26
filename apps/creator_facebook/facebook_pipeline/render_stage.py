"""Stage 3-4 (Voice + Render + QA): TTS synthesis, mode dispatch, and VideoQA gate."""

from __future__ import annotations

import os
from typing import Any

from apps.creator_facebook.facebook_pipeline.config import (
    FRAME_PATH,
    PROJECT_ROOT,
    append_fb_quality_log,
    download_asset_safe,
    get_media_duration,
    resolve_text_settings,
    resolve_tone_voice_id,
)
from apps.creator_facebook.facebook_pipeline.hook_mode import filter_qa_blocking_errors
from shared.core.channel_editorial import TARGET_VOICE_SPEED, get_channel_voice_speed
from shared.core.pipeline_state import PipelineStageError
from shared.core.video.source_credit import SourceCreditError, apply_source_credit
from shared.core.video_qa import run_video_qa
from shared.modules.subtitle_renderer import generate_text_ass
from shared.modules.video_remix import conform_video_passthrough, create_video_title_script_mode
from shared.services.tts_api import create_voice_full_pipeline, probe_audio_duration


def synthesize_fb_voices(
    *,
    lifecycle,
    ai_result: dict,
    hook: str,
    script_voice: str,
    target_tiktok_id: str,
    work_dir: str,
    job_id: str,
    pass_through: bool,
    have_frame: bool,
    title_script: bool,
    intro_frame_clean_ai: bool,
    hook_then_original: bool,
    title_only: bool,
    mode_cfg: dict | None = None,
) -> tuple[str | None, str | None, str]:
    """Synthesize Hook & Script voices and advance lifecycle to ``voiced``."""
    tone = ai_result.get("tone", "Trung tính").strip()
    music_mood = ai_result.get("music_mood")
    music_energy = ai_result.get("music_energy", 2)
    is_sensitive = ai_result.get("is_sensitive", False)
    is_customized = bool(mode_cfg and (mode_cfg.get("has_override") or mode_cfg.get("is_custom")))
    print(
        f"      📋 have_frame={have_frame} | tone={tone} | "
        f"music_mood={music_mood or 'auto'} | energy={music_energy}"
    )

    _ = get_channel_voice_speed(
        target_tiktok_id,
        story_type=ai_result.get("story_type", ""),
        tone=ai_result.get("tone", ""),
        is_sensitive=bool(is_sensitive),
    )
    channel_voice_speed = (
        float(mode_cfg["voice_speed"])
        if is_customized and mode_cfg and mode_cfg.get("voice_speed")
        else TARGET_VOICE_SPEED
    )
    selected_voice_id = resolve_tone_voice_id(target_tiktok_id, tone)
    print(f"      🎵 Chọn Voice ID: {selected_voice_id} | Speed: {channel_voice_speed}")
    print(
        f"      📝 Hook voice: {len(hook.split())} từ, {len(hook)} ký tự | "
        f"Script voice: {len(script_voice.split())} từ, {len(script_voice)} ký tự | "
        f"Nội dung hook: {hook[:180]}"
    )

    need_hook_voice = bool(hook) and not pass_through and (
        not is_customized or (mode_cfg or {}).get("intro_audio", "voice_ai") == "voice_ai"
    )
    need_script_voice = (
        (not pass_through)
        and (
            ((mode_cfg or {}).get("body_audio") == "voice_ai")
            if is_customized
            else (have_frame or title_script or intro_frame_clean_ai)
        )
    )

    print(f'      🗣️ [3/6] Tạo voice hook: "{hook[:50]}..."')
    hook_voice_path = None
    script_voice_path = None

    if need_hook_voice:
        try:
            hook_voice_path = create_voice_full_pipeline(
                text=hook,
                save_dir=work_dir,
                filename=f"hook_{job_id}.wav",
                profile_id=selected_voice_id,
                speed=channel_voice_speed,
            )
            if hook_voice_path and os.path.exists(hook_voice_path):
                print(
                    f"      ✅ Hook voice OK: {os.path.getsize(hook_voice_path) / 1024:.0f}KB, "
                    f"{probe_audio_duration(hook_voice_path):.2f}s"
                )
            else:
                hook_voice_path = None
        except Exception as exc:
            print(f"      ⚠️ Hook voice lỗi: {exc}")

    if need_script_voice and script_voice:
        print(f'      🗣️ Tạo voice script (cột C): "{script_voice[:50]}..."')
        try:
            script_voice_path = create_voice_full_pipeline(
                text=script_voice,
                save_dir=work_dir,
                filename=f"script_{job_id}.wav",
                profile_id=selected_voice_id,
                speed=channel_voice_speed,
            )
            if script_voice_path and os.path.exists(script_voice_path):
                print(
                    f"      ✅ Script voice OK: {os.path.getsize(script_voice_path) / 1024:.0f}KB, "
                    f"{probe_audio_duration(script_voice_path):.2f}s"
                )
            else:
                script_voice_path = None
        except Exception as exc:
            print(f"      ⚠️ Script voice lỗi: {exc}")

    if need_hook_voice and not hook_voice_path:
        raise PipelineStageError(
            "voiced", "TTS_FAILED", "Không tạo được hook voice; dừng trước khi dựng intro bị mất tiếng."
        )
    if need_script_voice and script_voice and not script_voice_path:
        raise PipelineStageError("voiced", "TTS_FAILED", "Không tạo được script voice cho video.")
    if need_script_voice and not hook_voice_path and not script_voice_path:
        raise PipelineStageError("voiced", "TTS_FAILED", "Chế độ voice AI nhưng không tạo được voice.")
    if (hook_then_original or title_only) and need_hook_voice and not hook_voice_path:
        raise PipelineStageError(
            "voiced", "TTS_FAILED", "Chế độ intro voice tiêu đề bắt buộc phải tạo được voice hook."
        )
    lifecycle.advance("voiced")
    return hook_voice_path, script_voice_path, tone


def dispatch_fb_render_and_qa(
    *,
    lifecycle,
    dl: dict,
    video: dict,
    source: dict,
    ai_result: dict,
    hook: str,
    script_voice: str,
    title: str,
    tone: str,
    hook_voice_path: str | None,
    script_voice_path: str | None,
    work_dir: str,
    job_id: str,
    target_tiktok_id: str,
    quality_score: int,
    pass_through: bool,
    title_script: bool,
    intro_frame_clean_ai: bool,
    have_frame: bool,
    channel_force_frame: bool,
    detected_competitor_frame: bool,
    cv_frame_detected: bool,
    hook_then_original: bool,
    title_only: bool,
    edit_with_frame_fn,
    edit_no_frame_fn,
    mode_cfg: dict | None = None,
) -> dict[str, Any]:
    """Dispatch the matching video render mode and enforce VideoQA."""
    music_mood = ai_result.get("music_mood")
    music_energy = ai_result.get("music_energy", 2)
    is_sensitive = ai_result.get("is_sensitive", False)
    is_customized = bool(mode_cfg and (mode_cfg.get("has_override") or mode_cfg.get("is_custom")))

    custom_render_kwargs: dict[str, Any] = {}
    if is_customized and mode_cfg:
        custom_render_kwargs = {
            "enable_subtitles": bool(mode_cfg.get("body_subtitle_enabled", False)),
            "disable_music": not bool(mode_cfg.get("bgm_enabled", True)),
            "show_intro_title": bool(mode_cfg.get("intro_title_enabled", True)),
            "show_body_title": bool(mode_cfg.get("body_title_enabled", False)),
            "enable_intro_frame": bool(mode_cfg.get("intro_frame_enabled", True)),
            "enable_delogo": bool(mode_cfg.get("delogo_enabled", True)),
            "enable_logo": bool(mode_cfg.get("body_logo_enabled", False)),
            "edit_mode_id": str(mode_cfg.get("mode_id") or ""),
        }
        print(
            f"      🎛️ Áp dụng cấu hình Edit Mode tùy biến ({mode_cfg.get('mode_id')}): "
            f"intro_frame={custom_render_kwargs['enable_intro_frame']} | "
            f"body_frame={bool(mode_cfg.get('body_frame_enabled', True))} | "
            f"sub={custom_render_kwargs['enable_subtitles']} | "
            f"bgm={not custom_render_kwargs['disable_music']} | "
            f"delogo={custom_render_kwargs['enable_delogo']} | "
            f"logo={custom_render_kwargs['enable_logo']}"
        )

    if pass_through:
        print("      🧷 [4/6] Mode GIỮ NGUYÊN: chuẩn hóa video gốc về spec upload...")
        conform_output = os.path.join(work_dir, f"passthrough_{job_id}.mp4")
        render_result = conform_video_passthrough(dl["path"], conform_output, work_dir=work_dir)
    elif title_script:
        print("      🎬 [4/6] Dựng video (mode: TIÊU ĐỀ + KỊCH BẢN)...")
        if script_voice_path:
            body_voice_file = script_voice_path
            body_narration = script_voice.strip()
            intro_voice_for_render = hook_voice_path or ""
        elif hook_voice_path:
            body_voice_file = hook_voice_path
            body_narration = hook.strip() or title.strip()
            intro_voice_for_render = ""
            print("      ⚠️ AI không sinh kịch bản — dùng voice tiêu đề cho toàn video, bỏ intro.")
        else:
            body_voice_file = ""
            body_narration = ""
            intro_voice_for_render = ""

        body_voice_duration = probe_audio_duration(body_voice_file) or 0.0 if body_voice_file else 0.0
        subtitle_ass_path = os.path.join(work_dir, f"subtitle_{job_id}.ass")
        if body_narration and (not is_customized or custom_render_kwargs.get("enable_subtitles", True)):
            generate_text_ass(body_narration, subtitle_ass_path, max(body_voice_duration, 1.0))
        else:
            subtitle_ass_path = ""

        is_tele_src = source.get("is_telegram_bot", False)
        raw_title_frame = source.get("title_frame_path")
        intro_frame_path = (
            download_asset_safe("frame", raw_title_frame) if is_tele_src else (raw_title_frame or FRAME_PATH)
        )
        body_frame_for_ts = intro_frame_path or ""
        if is_customized and mode_cfg:
            if not mode_cfg.get("intro_frame_enabled", True):
                intro_frame_path = ""
            if not mode_cfg.get("body_frame_enabled", True):
                body_frame_for_ts = ""
        intro_font_path = (
            download_asset_safe("font", source.get("font_path")) if is_tele_src else source.get("font_path")
        )
        if not intro_font_path or not os.path.exists(intro_font_path):
            intro_font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")

        text_cfg = resolve_text_settings(
            source,
            target_tiktok_id,
            edit_mode=str(mode_cfg.get("mode_id") or "") if is_customized and mode_cfg else "",
        )
        try:
            intro_y1 = float(text_cfg.get("text_y1", 0) or 0)
        except (TypeError, ValueError):
            intro_y1 = 0.0
        intro_text_config = {
            "text": "" if (is_customized and not custom_render_kwargs.get("show_intro_title", True)) else title,
            "font_path": intro_font_path,
            "font_size": text_cfg.get("text_size", 65),
            "x": text_cfg.get("text_x", 65),
            "y": int(1920 * intro_y1) if intro_y1 > 0 else 1230,
            "color": str(text_cfg.get("text_color") or "white").strip() or "white",
            "manual_position": str(text_cfg.get("text_position_mode", "manual")).lower() == "manual",
        }
        title_script_output = os.path.join(work_dir, f"final_{job_id}.mp4")
        render_result = create_video_title_script_mode(
            source_video=dl["path"],
            voice_paths=[body_voice_file] if body_voice_file else [],
            output_path=title_script_output,
            subtitle_ass_path=subtitle_ass_path,
            work_dir=work_dir,
            intro_voice_path=intro_voice_for_render,
            intro_frame_path=intro_frame_path or "",
            intro_text_config=intro_text_config,
            body_frame_path=body_frame_for_ts,
        )
    elif (
        (intro_frame_clean_ai or (is_customized and mode_cfg and mode_cfg.get("body_audio") == "voice_ai" and not mode_cfg.get("body_frame_enabled", True)))
        and script_voice_path
        and os.path.exists(script_voice_path)
    ):
        print("      🎬 [4/6] Dựng video (mode: INTRO CÓ FRAME + BODY VIDEO SẠCH VOICE SCRIPT AI)...")
        clean_ai_kwargs: dict[str, Any] = dict(
            source_video=dl["path"],
            hook_voice_path=hook_voice_path,
            hook_text=hook or title,
            title_text=title,
            work_dir=work_dir,
            job_id=job_id,
            source=source,
            tone=tone,
            music_mood=music_mood,
            music_energy=music_energy,
            is_sensitive=is_sensitive,
            channel_id=target_tiktok_id,
            beats=ai_result.get("beats"),
            preserve_full_source_audio=False,
            title_on_body=False,
            body_start_sec=0.0,
            body_frame_path="",
            body_voice_path=script_voice_path,
        )
        if is_customized:
            clean_ai_kwargs.update(custom_render_kwargs)
            if custom_render_kwargs.get("enable_subtitles"):
                clean_ai_kwargs["script_text"] = script_voice
        render_result = edit_no_frame_fn(**clean_ai_kwargs)
    else:
        effective_use_frame_renderer = have_frame
        if is_customized and mode_cfg:
            if mode_cfg.get("body_audio") == "original":
                effective_use_frame_renderer = False
            elif mode_cfg.get("body_audio") == "voice_ai" and mode_cfg.get("body_frame_enabled"):
                effective_use_frame_renderer = True

        mode_name = "CÓ FRAME" if effective_use_frame_renderer else "KHÔNG FRAME"
        print(f"      🎬 [4/6] Dựng video (mode: {mode_name})...")
        if effective_use_frame_renderer:
            with_frame_kwargs: dict[str, Any] = dict(
                source_video=dl["path"],
                hook_voice_path=hook_voice_path,
                script_voice_path=script_voice_path,
                title=title,
                hook_text=hook,
                work_dir=work_dir,
                job_id=job_id,
                source=source,
                tone=tone,
                music_mood=music_mood,
                music_energy=music_energy,
                is_sensitive=is_sensitive,
                channel_id=target_tiktok_id,
                beats=ai_result.get("beats"),
                script_text=script_voice,
                subtitle_style=ai_result.get("subtitle_style", "keyword_highlight"),
                frame_end_sec=(
                    None if channel_force_frame else ai_result.get("detected_competitor_frame_end_sec")
                ),
            )
            if is_customized and mode_cfg:
                with_frame_kwargs.update(custom_render_kwargs)
                with_frame_kwargs["enable_body_frame"] = bool(mode_cfg.get("body_frame_enabled", True))
            render_result = edit_with_frame_fn(**with_frame_kwargs)
        else:
            no_frame_body_start_sec = 0.0
            no_frame_disable_music = False
            no_frame_body_frame_path = (
                download_asset_safe("frame", source.get("content_frame_path"))
                if channel_force_frame and title_only
                else ""
            )
            if is_customized and mode_cfg and mode_cfg.get("body_frame_enabled"):
                _ch_content = os.path.join(
                    PROJECT_ROOT, "assets", "channels", str(target_tiktok_id or "Adsupnews"), "frame_content.png"
                )
                no_frame_body_frame_path = (
                    download_asset_safe("frame", source.get("content_frame_path"))
                    or (_ch_content if os.path.exists(_ch_content) else "")
                    or (FRAME_PATH if os.path.exists(FRAME_PATH) else "")
                ) or ""
            if detected_competitor_frame and (hook_then_original or title_only):
                raw_end = ai_result.get("detected_competitor_frame_end_sec")
                parsed_end = None
                if raw_end not in (None, ""):
                    try:
                        parsed_end = float(raw_end)
                    except (TypeError, ValueError):
                        parsed_end = None
                source_dur = get_media_duration(dl["path"])
                if parsed_end is not None and parsed_end >= 0 and source_dur > 0:
                    margin_sec = 0.35 if cv_frame_detected else 1.0
                    cut_time = min(source_dur, parsed_end + margin_sec)
                    if cut_time < source_dur * (2 / 3):
                        no_frame_body_start_sec = cut_time
                        no_frame_disable_music = True
                        print(
                            f"      ✂️ [Hook + Video gốc | CÓ FRAME ĐỐI THỦ] Mất frame tại {parsed_end:.2f}s "
                            f"→ Intro che Frame kênh, Body cắt từ {cut_time:.2f}s/{source_dur:.2f}s giữ tiếng gốc"
                        )
                    else:
                        raise PipelineStageError(
                            "rendered", "SOURCE_FRAME_REVIEW",
                            "Frame nguồn kéo dài, cần duyệt hoặc chọn video sạch.", retryable=False,
                        )
                else:
                    raise PipelineStageError(
                        "rendered", "SOURCE_FRAME_REVIEW",
                        "Chưa xác định thời điểm kết thúc frame nguồn.", retryable=False,
                    )

            no_frame_kwargs: dict[str, Any] = dict(
                source_video=dl["path"],
                hook_voice_path=hook_voice_path,
                hook_text=hook or title,
                title_text=title,
                work_dir=work_dir,
                job_id=job_id,
                source=source,
                tone=tone,
                music_mood=music_mood,
                music_energy=music_energy,
                is_sensitive=is_sensitive,
                channel_id=target_tiktok_id,
                beats=ai_result.get("beats"),
                preserve_full_source_audio=(
                    True
                    if (hook_then_original or title_only or not str(script_voice or "").strip())
                    else (
                        (mode_cfg.get("body_audio") == "original")
                        if (is_customized and mode_cfg)
                        else False
                    )
                ),
                title_on_body=bool(no_frame_body_frame_path),
                body_start_sec=no_frame_body_start_sec,
                disable_music=no_frame_disable_music,
                body_frame_path=no_frame_body_frame_path,
            )
            _src_name_for_credit = str(source.get("source_name") or "").strip()
            if _src_name_for_credit:
                import inspect as _inspect

                try:
                    sig_params = _inspect.signature(edit_no_frame_fn).parameters
                    if "source_name" in sig_params or any(
                        p.kind == _inspect.Parameter.VAR_KEYWORD for p in sig_params.values()
                    ):
                        no_frame_kwargs["source_name"] = _src_name_for_credit
                except (TypeError, ValueError):
                    pass
            if is_customized:
                no_frame_kwargs.update(custom_render_kwargs)
                if custom_render_kwargs.get("enable_subtitles"):
                    no_frame_kwargs["script_text"] = script_voice
            render_result = edit_no_frame_fn(**no_frame_kwargs)

    final_path = (
        render_result.get("final_path") if isinstance(render_result, dict) else render_result
    )
    watermark_still_detected = (
        bool(render_result.get("watermark_detected")) if isinstance(render_result, dict) else False
    )
    source_credit_already_applied = (
        bool(render_result.get("source_credit_applied")) if isinstance(render_result, dict) else False
    )
    if isinstance(render_result, dict) and render_result.get("review_required"):
        raise PipelineStageError("rendered", "SOURCE_FRAME_REVIEW", render_result["error"], retryable=False)
    if not final_path or not os.path.exists(final_path):
        render_error = render_result.get("error", "") if isinstance(render_result, dict) else ""
        raise PipelineStageError(
            "rendered",
            "RENDER_FAILED",
            "Renderer không tạo ra file MP4." + (f" Chi tiết: {render_error}" if render_error else ""),
        )
    source_name = str(source.get("source_name") or "").strip()
    if source_name and not source_credit_already_applied:
        try:
            final_path = apply_source_credit(final_path, source_name)
            print(f"      🏷️ Đã gắn nguồn: {source_name}")
        except SourceCreditError as exc:
            raise PipelineStageError(
                "rendered",
                "SOURCE_CREDIT_FAILED",
                f"Không chèn được tên nguồn lên video: {exc}",
            ) from exc
    elif source_name and source_credit_already_applied:
        print(f"      🏷️ Đã gộp tên nguồn trong 1 pass encode: {source_name}")
    lifecycle.advance("rendered")

    from shared.core.video.video_qa import compare_source_vs_output_freeze, resolve_qa_upload_decision

    subtitle_ass_path = os.path.join(work_dir, f"subtitle_{job_id}.ass")
    preserve_orig = bool(hook_then_original or title_only or pass_through)
    source_video_path = str((dl or {}).get("path") or "")
    qa_raw = run_video_qa(
        final_path,
        subtitle_ass_path=subtitle_ass_path if os.path.exists(subtitle_ass_path) else "",
        watermark_detected=watermark_still_detected,
        source_video_path=source_video_path if os.path.exists(source_video_path) else "",
    )
    src_cmp = getattr(qa_raw, "source_comparison", None)
    if (
        not src_cmp
        and getattr(qa_raw, "freeze_intervals", None)
        and not getattr(qa_raw, "freeze_frame_ok", True)
        and source_video_path
    ):
        src_cmp = compare_source_vs_output_freeze(
            source_video_path, final_path, getattr(qa_raw, "freeze_intervals", ())
        )
    qa_result = resolve_qa_upload_decision(
        qa_raw,
        preserve_original_audio=preserve_orig,
        source_comparison=src_cmp,
    )
    if getattr(qa_result, "final_decision", "PASS" if getattr(qa_result, "passed", False) else "REJECT") in {"REVIEW", "REJECT"}:
        qa_status = "qa_review" if qa_result.final_decision == "REVIEW" else "qa_failed"
        append_fb_quality_log(
            "facebook",
            source.get("source_name", ""),
            quality_score,
            qa_status,
            qa_result.decision_reason,
            stage=qa_status,
            item_id=video.get("url", ""),
            qa=qa_result.to_dict(),
        )
        err_code = qa_result.blocking_errors[0] if qa_result.blocking_errors else qa_status.upper()
        raise PipelineStageError(
            "qa_passed",
            err_code,
            f"VideoQA ({qa_result.final_decision}): {qa_result.decision_reason}",
        )
    if os.environ.get("VIDEO_COMPARE_OUTPUT") == "1":
        from shared.core.video.ab_inspector import save_render_comparison
        save_render_comparison(source_video_path, final_path, qa_result, target_tiktok_id)
    lifecycle.advance("qa_passed")
    append_fb_quality_log(
        "facebook",
        source.get("source_name", ""),
        quality_score,
        "qa_passed",
        stage="qa_passed",
        item_id=video.get("url", ""),
        qa=qa_result.to_dict(),
    )

    return {"final_path": final_path, "qa_result": qa_result}
