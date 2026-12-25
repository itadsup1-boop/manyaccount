"""FFmpeg Mode 1 renderers: CÓ FRAME (1-pass) and FRAME XUYÊN SUỐT (frame-only)."""

from __future__ import annotations

import os
import subprocess

from apps.creator_facebook.facebook_pipeline.config import (
    FACEBOOK_KARAOKE_SUBTITLES_ENABLED,
    FFMPEG_BINARY,
    FRAME_PATH,
    LOGO_PATH,
    PROJECT_ROOT,
    build_logo_blur_chain,
    detect_source_logo_regions,
    download_asset_safe,
    get_media_duration,
    is_horizontal_video,
    resolve_text_settings,
    resolve_title_layout_box,
)
from apps.creator_facebook.facebook_pipeline.render_no_frame import edit_video_no_frame
from shared.core.beat_timeline import plan_beat_timeline, resolve_intro_overlay_text
from shared.core.ffmpeg_utils import ffprobe_command
from shared.core.safe_zone import plan_text_layout
from shared.core.video_encoding import build_color_filter, final_output_args, resolve_color_grade
from shared.modules.subtitle_renderer import (
    generate_text_ass,
    generate_word_ass,
    get_subtitle_preset,
)
from shared.services.audio_director import plan_audio_cues
from shared.services.music_selector import build_ducked_mix_filter, select_music


def edit_video_frame_only(
    source_video,
    hook_voice_path,
    script_voice_path,
    title,
    work_dir,
    job_id,
    source,
    tone="Trung tính",
    music_mood=None,
    music_energy=2,
    is_sensitive=False,
    channel_id=None,
    edit_mode_id: str = "",
):
    """Dựng nhánh frame xuyên suốt khi frame đối thủ kéo tới cuối video."""
    final_path = os.path.join(work_dir, f"final_{job_id}.mp4")
    merged_audio_path = os.path.join(work_dir, f"merged_audio_{job_id}.wav")

    hook_ok = bool(hook_voice_path and os.path.exists(hook_voice_path))
    script_ok = bool(script_voice_path and os.path.exists(script_voice_path))
    if hook_ok and script_ok:
        merge = subprocess.run(
            [
                FFMPEG_BINARY, "-y", "-i", hook_voice_path, "-i", script_voice_path,
                "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[aout]",
                "-map", "[aout]", merged_audio_path,
            ],
            capture_output=True,
            text=True,
        )
        audio_path = merged_audio_path if merge.returncode == 0 else hook_voice_path
    elif hook_ok:
        audio_path = hook_voice_path
    elif script_ok:
        audio_path = script_voice_path
    else:
        return {
            "final_path": "",
            "watermark_detected": False,
            "error": "Không có audio Hook/Script cho nhánh frame xuyên suốt.",
        }

    audio_duration = get_media_duration(audio_path)
    if audio_duration <= 0:
        return {
            "final_path": "",
            "watermark_detected": False,
            "error": "Không xác định được thời lượng audio cho nhánh frame xuyên suốt.",
        }

    is_tele_bot = source.get("is_telegram_bot", False)
    raw_title_frame = source.get("title_frame_path")
    frame_path = (
        download_asset_safe("frame", raw_title_frame)
        if is_tele_bot
        else (raw_title_frame or FRAME_PATH)
    )
    if not frame_path or not os.path.exists(frame_path):
        return {
            "final_path": "",
            "watermark_detected": False,
            "error": "Không tìm thấy frame thương hiệu cho nhánh frame xuyên suốt.",
        }

    raw_font = source.get("font_path")
    font_path = download_asset_safe("font", raw_font) if is_tele_bot else raw_font
    if not font_path or not os.path.exists(font_path):
        font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")
    safe_font_path = str(font_path or "").replace("\\", "/").replace(":", "\\:")
    text_cfg = resolve_text_settings(source, channel_id, edit_mode=edit_mode_id)
    try:
        font_size = int(text_cfg.get("text_size", 65))
    except (TypeError, ValueError):
        font_size = 65
    frame_only_max_w, preferred_x = resolve_title_layout_box(text_cfg)
    try:
        text_y = float(text_cfg.get("text_y1", 0) or 0)
        preferred_y = int(1920 * text_y) if text_y > 0 else 1230
    except (TypeError, ValueError):
        preferred_y = 1230
    text_color = str(text_cfg.get("text_color") or "white").strip() or "white"
    try:
        text_stroke_w = max(0, int(text_cfg.get("text_stroke", 3)))
    except (TypeError, ValueError):
        text_stroke_w = 3
    text_stroke_color = str(text_cfg.get("text_stroke_color") or "black").strip() or "black"
    text_align_val = str(text_cfg.get("text_align") or "center").strip().lower()
    if text_align_val not in {"left", "center", "right"}:
        text_align_val = "center"
    title_value = str(title or "").replace("'", "").replace(":", "\\:").replace("%", "\\%").strip().upper()

    if is_horizontal_video(source_video):
        filters = [
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg]",
            "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[fg]",
            "[bg][fg]overlay=(W-w)/2:(H-h)/2[base]",
        ]
    else:
        filters = [
            "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2[base]",
        ]
    filters += [
        "[1:v]format=rgba,scale=1080:1920[frame]",
        "[base][frame]overlay=0:0[with_frame]",
    ]
    current = "[with_frame]"
    if safe_font_path and title_value:
        layout = plan_text_layout(
            title_value,
            font_size=font_size,
            preferred_x=preferred_x,
            preferred_y=preferred_y,
            max_width=frame_only_max_w,
            clamp_to_safe_zone=str(text_cfg.get("text_position_mode", "manual")).lower() != "manual",
            allow_extra_lines=True,
        )
        border_part = (
            f"bordercolor={text_stroke_color}:borderw={text_stroke_w}:"
            if text_stroke_w > 0
            else "borderw=0:"
        )
        for index, line in enumerate(layout.lines):
            y_pos = layout.y + index * layout.line_spacing
            if text_align_val == "center":
                x_expr = f"'{layout.x}+({frame_only_max_w}-text_w)/2'"
            elif text_align_val == "right":
                x_expr = f"'{layout.x}+{frame_only_max_w}-text_w'"
            else:
                x_expr = str(layout.x)
            output = f"[vtitle{index}]"
            filters.append(
                f"{current}drawtext=fontfile='{safe_font_path}':text='{line}':"
                f"fontsize={layout.font_size}:fontcolor={text_color}:"
                f"{border_part}shadowcolor=black:shadowx=3:shadowy=3:"
                f"x={x_expr}:y={y_pos}{output}"
            )
            current = output
    filters.append(f"{current}null[vout]")

    cmd = [
        FFMPEG_BINARY, "-y", "-stream_loop", "-1", "-i", source_video,
        "-loop", "1", "-i", frame_path,
        "-i", audio_path,
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "2:a",
        "-t", f"{audio_duration + 0.2:.3f}",
        *final_output_args(), "-shortest", final_path,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except Exception as exc:
        return {"final_path": "", "watermark_detected": False, "error": str(exc)}
    if result.returncode != 0 or not os.path.exists(final_path):
        return {
            "final_path": "",
            "watermark_detected": False,
            "error": (result.stderr or "FFmpeg không tạo được frame xuyên suốt.")[-1600:],
        }
    print(f"         ✅ Video FRAME XUYÊN SUỐT: {os.path.getsize(final_path) / 1024 / 1024:.1f}MB")
    return {"final_path": final_path, "watermark_detected": False}


def edit_video_with_frame(
    source_video,
    hook_voice_path,
    script_voice_path,
    title,
    hook_text,
    work_dir,
    job_id,
    source,
    tone="Trung tính",
    music_mood=None,
    music_energy=2,
    is_sensitive=False,
    channel_id=None,
    beats=None,
    script_text="",
    subtitle_style="keyword_highlight",
    frame_end_sec=None,
    enable_subtitles: bool | None = None,
    disable_music: bool | None = None,
    show_intro_title: bool | None = None,
    show_body_title: bool | None = None,
    enable_intro_frame: bool | None = None,
    enable_body_frame: bool | None = None,
    enable_delogo: bool | None = None,
    enable_logo: bool | None = None,
    edit_mode_id: str = "",
):
    """Mode 1 (CÓ FRAME): 1-pass FFmpeg with OpenCV frame-end check, logo blur, BGM & SFX."""
    cv_detected = False
    try:
        from shared.core.frame_detector import resolve_frame_end_sec

        ai_raw_end = None
        if frame_end_sec not in (None, ""):
            try:
                ai_raw_end = float(frame_end_sec)
            except (TypeError, ValueError):
                ai_raw_end = None
        resolved_end, cv_info = resolve_frame_end_sec(
            source_video,
            ai_have_frame=True,
            ai_frame_end_sec=ai_raw_end,
        )
        if cv_info.has_frame and cv_info.confidence >= 0.55:
            cv_detected = True
            print(
                f"      🎯 OpenCV Frame Detector: {cv_info.reason} "
                f"| intervals={cv_info.intervals} | conf={cv_info.confidence:.2f}"
            )
            frame_end_sec = resolved_end
    except Exception as cv_err:
        print(f"      ⚠️ OpenCV Frame Detector lỗi ({cv_err}) → dùng mốc AI")

    cut_time: float | None = None
    source_duration: float = 0.0
    if frame_end_sec not in (None, ""):
        try:
            raw_frame_end = float(frame_end_sec)
        except (TypeError, ValueError):
            raw_frame_end = None
        if raw_frame_end is not None and raw_frame_end >= 0:
            source_duration = get_media_duration(source_video)
            margin_sec = 0.35 if cv_detected else 1.0
            cut_time = min(source_duration, raw_frame_end + margin_sec)
            src_label = "OpenCV" if cv_detected else "AI"
            print(
                f"      🧭 Mốc frame đối thủ ({src_label})={raw_frame_end:.3f}s, "
                f"cắt sau +{margin_sec:.2f}s={cut_time:.3f}s/{source_duration:.3f}s"
            )
            if source_duration > 0 and cut_time >= source_duration * (2 / 3):
                return {"final_path": "", "review_required": True,
                        "error": "Frame nguồn chiếm ít nhất 2/3 video, cần duyệt hoặc chọn nguồn sạch."}
            if source_duration > 0 and cut_time < source_duration:
                same_voice = False
                try:
                    from shared.core.frame_detector import analyze_audio_continuity

                    audio_info = analyze_audio_continuity(source_video, cut_time)
                    same_voice = audio_info.same_voice
                    print(f"      🎙️ Kiểm tra tông giọng tại {cut_time:.2f}s: {audio_info.reason}")
                except Exception as aud_err:
                    print(f"      ⚠️ Lỗi phân tích tông giọng ({aud_err}) → mặc định giữ voice gốc sau mốc")

                if same_voice and script_voice_path and os.path.exists(script_voice_path):
                    print("      🗣️ Cùng 1 thoại xuyên suốt → dùng voice script AI của content cho đoạn sau")
                else:
                    print("      ✂️ 2 tông giọng khác nhau trước/sau mốc cắt → intro frame + body nguồn giữ nguyên voice gốc")
                    return edit_video_no_frame(
                        source_video=source_video,
                        hook_voice_path=hook_voice_path,
                        hook_text=hook_text,
                        title_text=title,
                        intro_overlay_text=title,
                        work_dir=work_dir,
                        job_id=job_id,
                        source=source,
                        tone=tone,
                        music_mood=music_mood,
                        music_energy=music_energy,
                        is_sensitive=is_sensitive,
                        channel_id=channel_id,
                        beats=beats,
                        preserve_full_source_audio=True,
                        title_on_body=False,
                        body_start_sec=cut_time,
                        disable_music=True,
                    )

    final_path = os.path.join(work_dir, f"final_{job_id}.mp4")
    render_error = ""

    hook_duration = 5.0
    if hook_voice_path and os.path.exists(hook_voice_path):
        d = get_media_duration(hook_voice_path)
        if d > 0:
            hook_duration = d

    is_tele_bot = source.get("is_telegram_bot", False)
    raw_title_frame = source.get("title_frame_path")
    title_frame_path = (
        download_asset_safe("frame", raw_title_frame)
        if is_tele_bot
        else (raw_title_frame if raw_title_frame else FRAME_PATH)
    )
    if not (title_frame_path and os.path.exists(title_frame_path)):
        _ch_intro = os.path.join(
            PROJECT_ROOT, "assets", "channels", str(channel_id or "Adsupnews"), "frame_intro.png"
        )
        if os.path.exists(_ch_intro):
            title_frame_path = _ch_intro
        elif os.path.exists(FRAME_PATH):
            title_frame_path = FRAME_PATH

    raw_content_frame = source.get("content_frame_path")
    content_frame_path = (
        download_asset_safe("frame", raw_content_frame)
        if is_tele_bot
        else (raw_content_frame if raw_content_frame else FRAME_PATH)
    )

    raw_logo = source.get("logo_path")
    _clean_ch = str(channel_id or "").strip().lstrip("@")
    _ch_logo = (
        os.path.join(PROJECT_ROOT, "assets", "channels", _clean_ch, "logo.png")
        if _clean_ch
        else ""
    )
    if is_tele_bot and raw_logo:
        logo_path = download_asset_safe("logo", raw_logo)
    elif raw_logo and os.path.exists(str(raw_logo)):
        logo_path = str(raw_logo)
    elif _ch_logo and os.path.exists(_ch_logo):
        logo_path = _ch_logo
    elif not _clean_ch or _clean_ch.lower() == "adsupnews":
        # assets/logo.png là logo riêng của Adsupnews — TUYỆT ĐỐI không gắn đè lên kênh khác
        logo_path = LOGO_PATH
    else:
        logo_path = ""

    has_title_frame = (
        False
        if enable_intro_frame is False
        else bool(title_frame_path and os.path.exists(title_frame_path))
    )
    has_content_frame = (
        False
        if enable_body_frame is False
        else bool(content_frame_path and os.path.exists(content_frame_path))
    )
    if (
        enable_intro_frame is not False
        and str(hook_text or title or "").strip()
        and not has_title_frame
    ):
        print(
            f"      ❌ BLOCKED_MISSING_TITLE_FRAME: Thiếu ảnh Frame Title cho kênh '{channel_id}' — từ chối dựng video chỉ có text trơ!"
        )
        return None
    has_logo = bool(enable_logo is True and logo_path and os.path.exists(logo_path))

    inputs: list[str] = []
    input_idx = 0

    final_audio_path = None
    if (
        hook_voice_path
        and os.path.exists(hook_voice_path)
        and script_voice_path
        and os.path.exists(script_voice_path)
    ):
        final_audio_path = os.path.join(work_dir, f"merged_audio_{job_id}.wav")
        subprocess.run(
            [
                FFMPEG_BINARY, "-y", "-i", hook_voice_path, "-i", script_voice_path,
                "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[aout]",
                "-map", "[aout]", final_audio_path,
            ],
            capture_output=True,
        )
    elif hook_voice_path and os.path.exists(hook_voice_path):
        final_audio_path = hook_voice_path
    elif script_voice_path and os.path.exists(script_voice_path):
        final_audio_path = script_voice_path

    has_ai_audio = bool(final_audio_path and os.path.exists(final_audio_path))
    audio_dur = get_media_duration(final_audio_path) if has_ai_audio else 0.0
    render_duration = audio_dur if audio_dur > 0 else get_media_duration(source_video)
    timeline = plan_beat_timeline(
        beats,
        total_duration=max(0.1, render_duration),
        hook_duration=hook_duration,
        media_count=1,
        hook_text=hook_text,
        script_text=script_text,
    )
    target_duration = max(0.1, render_duration + (0.2 if audio_dur > 0 else 0.0))
    hook_text = resolve_intro_overlay_text(hook_text, timeline)
    print(f"      🧭 Beat timeline: {len(timeline.segments)} beats | first frame: {hook_text}")

    source_seek_sec = 0.0
    if (
        enable_intro_frame is not False
        and cut_time is not None
        and source_duration > 0
        and 0.0 < cut_time < source_duration
    ):
        # C06 bugfix: when same_voice==True kept render_with_frame after intro competitor frame,
        # advance source_video past cut_time so competitor intro frame is NEVER re-displayed!
        source_seek_sec = round(float(cut_time), 3)
        print(f"      ✂️ C06 Seek nguồn qua mốc frame đối thủ ({source_seek_sec:.2f}s) tránh lặp lại frame cũ")

    if has_ai_audio:
        inputs += ["-stream_loop", "-1"]
    if source_seek_sec > 0.001:
        inputs += ["-ss", f"{source_seek_sec:.3f}"]
    inputs += ["-i", source_video]
    input_idx += 1

    if has_ai_audio:
        inputs += ["-i", final_audio_path]
        main_audio_idx = input_idx
        input_idx += 1
    else:
        main_audio_idx = None

    t_frame_idx = c_frame_idx = logo_idx = 0
    if has_title_frame:
        inputs += ["-loop", "1", "-i", title_frame_path]
        t_frame_idx = input_idx
        input_idx += 1
    if has_content_frame:
        inputs += ["-loop", "1", "-i", content_frame_path]
        c_frame_idx = input_idx
        input_idx += 1
    if has_logo:
        inputs += ["-loop", "1", "-i", logo_path]
        logo_idx = input_idx
        input_idx += 1

    is_horiz = is_horizontal_video(source_video)
    color_grade = resolve_color_grade(channel_id or "", tone=tone, is_sensitive=is_sensitive)
    eq_filter = f",{build_color_filter(color_grade)}"
    print(f"      🎨 Color grade: {color_grade.name}")

    logo_regions = (
        []
        if enable_delogo is False
        else detect_source_logo_regions(source_video, source)
    )
    bg_init = "[bg_pre]" if logo_regions else "[bg]"

    layout = None
    if os.environ.get("LEGACY_BLUR_LAYOUT", "0") != "1" and os.path.isfile(source_video):
        from shared.core.video.layout_planner import build_layout_video_filter_chain, plan_video_layout

        layout = plan_video_layout(source_video, hook_duration=hook_duration, channel_id=channel_id or "")
        if layout.requires_body_brand_frame:
            return {"final_path": "", "review_required": True,
                    "error": "Frame nguồn kéo dài, cần duyệt hoặc chọn video nguồn sạch."}
    if layout:
        filters = build_layout_video_filter_chain(layout, output_label=bg_init, eq_filter=eq_filter)
    elif is_horiz:
        filters = [
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg_blur]",
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease{eq_filter}[fg]",
            f"[bg_blur][fg]overlay=(W-w)/2:(H-h)/2-150{bg_init}",
        ]
    else:
        filters = [
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:100{eq_filter}{bg_init}"
        ]

    if logo_regions:
        filters.extend(build_logo_blur_chain("[bg_pre]", logo_regions))

    current = "[bg]"
    if has_title_frame and has_content_frame:
        filters.append(f"[{t_frame_idx}:v]scale=1080:1920[tf]")
        filters.append(f"[{c_frame_idx}:v]scale=1080:1920[cf]")
        filters.append(f"{current}[tf]overlay=0:0:enable='between(t,0,{hook_duration})'[with_tf]")
        filters.append(f"[with_tf][cf]overlay=0:0:enable='gt(t,{hook_duration})'[with_frame]")
        current = "[with_frame]"
    elif has_title_frame:
        filters.append(f"[{t_frame_idx}:v]scale=1080:1920[tf]")
        filters.append(f"{current}[tf]overlay=0:0[with_frame]")
        current = "[with_frame]"
    elif has_content_frame:
        filters.append(f"[{c_frame_idx}:v]scale=1080:1920[cf]")
        filters.append(f"{current}[cf]overlay=0:0[with_frame]")
        current = "[with_frame]"

    if has_logo:
        filters.append(f"[{logo_idx}:v]scale=1080:1920[logo]")
        filters.append(f"{current}[logo]overlay=0:0[with_logo]")
        current = "[with_logo]"

    raw_font = source.get("font_path")
    font_path = download_asset_safe("font", raw_font) if is_tele_bot else raw_font
    if not font_path or not os.path.exists(font_path):
        font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")
    has_font = bool(font_path and os.path.exists(font_path))
    safe_font_path = str(font_path or "").replace("\\", "/").replace(":", "\\:")

    text_cfg = resolve_text_settings(source, channel_id, edit_mode=edit_mode_id)
    try:
        font_size = int(text_cfg.get("text_size", 65))
    except (TypeError, ValueError):
        font_size = 65
    title_max_width, text_x_val = resolve_title_layout_box(text_cfg)

    if has_font and hook_text:
        safe_text = str(hook_text).replace("'", "").replace(":", "\\:").replace("%", "\\%").strip().upper()
        try:
            text_y1_val = float(text_cfg.get("text_y1", 0) or 0)
            title_y = int(1920 * text_y1_val) if text_y1_val > 0 else 1230
        except (TypeError, ValueError):
            title_y = 1230
        try:
            content_ratio = float(text_cfg.get("text_y_content", 0) or 0)
        except (TypeError, ValueError):
            content_ratio = 0.0
        content_y = int(1920 * content_ratio) if content_ratio > 0 else min(1920 - 120, title_y + 220)
        manual_position = str(text_cfg.get("text_position_mode", "manual")).lower() == "manual"
        text_color_val = str(text_cfg.get("text_color") or "white").strip() or "white"
        try:
            text_stroke_w = max(0, int(text_cfg.get("text_stroke", 3)))
        except (TypeError, ValueError):
            text_stroke_w = 3
        text_stroke_color = str(text_cfg.get("text_stroke_color") or "black").strip() or "black"
        text_align_val = str(text_cfg.get("text_align") or "left").strip().lower()
        if text_align_val not in {"left", "center", "right"}:
            text_align_val = "left"

        title_phases = []
        if show_intro_title is not False:
            title_phases.append(("title", title_y, f"between(t,0,{hook_duration:.3f})"))
        if show_body_title is not False:
            title_phases.append(("content", content_y, f"gt(t,{hook_duration:.3f})"))
        for phase_name, phase_y, enable_expr in title_phases:
            phase_layout = plan_text_layout(
                safe_text,
                font_size=font_size,
                preferred_x=text_x_val,
                preferred_y=phase_y,
                max_width=title_max_width,
                clamp_to_safe_zone=not manual_position,
                allow_extra_lines=True,
            )
            for line_index, line in enumerate(phase_layout.lines):
                line_y = phase_layout.y + line_index * phase_layout.line_spacing
                if text_align_val == "center":
                    x_expr = f"'{phase_layout.x}+({title_max_width}-text_w)/2'"
                elif text_align_val == "right":
                    x_expr = f"'{phase_layout.x}+{title_max_width}-text_w'"
                else:
                    x_expr = str(phase_layout.x)
                border_part = (
                    f"bordercolor={text_stroke_color}:borderw={text_stroke_w}:"
                    if text_stroke_w > 0
                    else "borderw=0:"
                )
                draw_filter = (
                    f"drawtext=fontfile='{safe_font_path}':text='{line}':"
                    f"fontsize={phase_layout.font_size}:fontcolor={text_color_val}:"
                    f"{border_part}shadowcolor=black:shadowx=3:shadowy=3:"
                    f"x={x_expr}:y={line_y}:enable='{enable_expr}'"
                )
                label = f"[vtitle_{phase_name}_{line_index}]"
                filters.append(f"{current}{draw_filter}{label}")
                current = label

    for segment in timeline.segments[1:]:
        beat_text = str(segment.on_screen_text or "").strip()
        if not has_font or not beat_text:
            continue
        safe_beat_text = beat_text.replace("'", "").replace(":", "\\:").replace("%", "\\%")
        beat_layout = plan_text_layout(safe_beat_text, font_size=48, preferred_y=300, max_width=840)
        for line_index, line in enumerate(beat_layout.lines):
            output_label = f"[vbeat{segment.index}_{line_index}]"
            line_y = beat_layout.y + line_index * beat_layout.line_spacing
            filters.append(
                f"{current}drawtext=fontfile='{safe_font_path}':text='{line}':"
                f"fontsize={beat_layout.font_size}:fontcolor=white:bordercolor=black:borderw=3:"
                f"x={beat_layout.x}:y={line_y}:"
                f"enable='between(t,{segment.start:.3f},{segment.end:.3f})'{output_label}"
            )
            current = output_label

    filters.append(f"{current}null[vout]")
    video_map = "[vout]"

    ass_path = None
    subs_enabled = (
        FACEBOOK_KARAOKE_SUBTITLES_ENABLED
        if enable_subtitles is None
        else bool(enable_subtitles)
    )
    if not subs_enabled:
        print("      🔇 Subtitle karaoke đã tắt cho video nguồn Facebook.")
    if (
        subs_enabled
        and script_voice_path
        and os.path.exists(script_voice_path)
        and script_text
    ):
        sub_overrides = {
            "font_size": text_cfg.get("sub_font_size"),
            "margin_v": text_cfg.get("sub_margin_v"),
            "margin_l": text_cfg.get("sub_margin_l"),
            "margin_r": text_cfg.get("sub_margin_r"),
            "hex_color": text_cfg.get("sub_color"),
            "highlight_color": text_cfg.get("sub_highlight_color"),
            "outline": text_cfg.get("sub_stroke"),
            "outline_color": text_cfg.get("sub_stroke_color"),
            "text_align": text_cfg.get("sub_align"),
        }
        subtitle_preset = get_subtitle_preset(channel_id, sub_overrides)
        keywords = [
            value for segment in timeline.segments for value in segment.must_show if value
        ]
        if subtitle_style == "normal":
            keywords = []
        manual_sub = str(text_cfg.get("text_position_mode", "manual")).strip().lower() == "manual"
        ass_path = os.path.join(work_dir, f"subtitle_{job_id}.ass")
        ass_path = generate_word_ass(
            script_voice_path,
            ass_path,
            time_offset=hook_duration,
            words_per_line=subtitle_preset["max_words"],
            font_size=subtitle_preset["font_size"],
            margin_v=subtitle_preset["margin_v"],
            hex_color=subtitle_preset["hex_color"],
            highlight_color=subtitle_preset["highlight_color"],
            keywords=keywords,
            font_name=subtitle_preset["font_name"],
            margin_l=subtitle_preset["margin_l"],
            margin_r=subtitle_preset["margin_r"],
            clamp_to_safe_zone=not manual_sub,
            outline=subtitle_preset.get("outline", 4),
            outline_color=subtitle_preset.get("outline_color", "#000000"),
            text_align=subtitle_preset.get("text_align", "center"),
        )
        if not ass_path:
            ass_path = generate_text_ass(
                script_text,
                os.path.join(work_dir, f"subtitle_{job_id}.ass"),
                duration=get_media_duration(script_voice_path),
                time_offset=hook_duration,
                words_per_line=subtitle_preset["max_words"],
                font_size=subtitle_preset["font_size"],
                margin_v=subtitle_preset["margin_v"],
                hex_color=subtitle_preset["hex_color"],
                highlight_color=subtitle_preset["highlight_color"],
                keywords=keywords,
                font_name=subtitle_preset["font_name"],
                margin_l=subtitle_preset["margin_l"],
                margin_r=subtitle_preset["margin_r"],
                clamp_to_safe_zone=not manual_sub,
                outline=subtitle_preset.get("outline", 4),
                outline_color=subtitle_preset.get("outline_color", "#000000"),
                text_align=subtitle_preset.get("text_align", "center"),
            )
    if ass_path and os.path.exists(ass_path):
        safe_ass_path = ass_path.replace("\\", "/").replace(":", "\\:")
        fonts_dir = os.path.join(PROJECT_ROOT, "assets", "font").replace("\\", "/").replace(":", "\\:")
        filters.append(f"{video_map}subtitles='{safe_ass_path}':fontsdir='{fonts_dir}'[vsub]")
        video_map = "[vsub]"

    music = None if disable_music else select_music(
        music_mood, tone=tone, energy=music_energy, is_sensitive=is_sensitive, channel_id=channel_id
    )
    has_audio = False
    try:
        probe = subprocess.run(
            ffprobe_command(
                "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name",
                "-of", "default=noprint_wrappers=1:nokey=1", source_video,
            ),
            capture_output=True,
            text=True,
        )
        has_audio = bool(probe.stdout.strip())
    except Exception:
        pass

    if main_audio_idx is not None:
        main_audio = f"[{main_audio_idx}:a]"
    elif has_audio:
        main_audio = "[0:a]"
    else:
        main_audio = None

    if music:
        inputs += ["-stream_loop", "-1", "-i", music.path]
        bgm_idx = input_idx
        input_idx += 1
        if main_audio:
            mix_duration = audio_dur if audio_dur > 0 else get_media_duration(source_video)
            filters.append(
                build_ducked_mix_filter(
                    main_audio, f"{bgm_idx}:a", mix_duration, music,
                    output_label="aout", label_prefix="facebook_music",
                )
            )
        else:
            filters.append(
                f"[{bgm_idx}:a]atrim=start={music.cue_start_sec:.3f},"
                "asetpts=PTS-STARTPTS,loudnorm=I=-14:LRA=9:TP=-1.5[aout]"
            )
        audio_map = "[aout]"
        print(
            f"      🎵 BGM: {os.path.basename(music.path)} | "
            f"mood={music.mood} | energy={music.energy} | bed={music.bed_lufs:.1f} LUFS"
        )
        if music.license_status != "approved":
            print("      ⚠️ BGM chưa có metadata giấy phép approved trong catalog.json")
    else:
        if main_audio:
            filters.append(f"{main_audio}loudnorm=I=-14:LRA=9:TP=-1.5[aout]")
            audio_map = "[aout]"
        else:
            inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
            audio_map = f"{input_idx}:a"
            input_idx += 1
        print(f"      ⚠️ Không có BGM phù hợp cho mood={music_mood or tone}; giữ audio chính")

    audio_cues = plan_audio_cues(
        timeline, is_sensitive=is_sensitive, sfx_dir=os.path.join(PROJECT_ROOT, "assets", "sfx")
    )
    sfx_labels = []
    for cue_index, cue in enumerate(audio_cues):
        inputs += ["-i", cue.asset_path]
        delay_ms = int(cue.timestamp * 1000)
        label = f"facebook_sfx{cue_index}"
        filters.append(f"[{input_idx}:a]adelay={delay_ms}|{delay_ms},volume={cue.gain:.2f}[{label}]")
        sfx_labels.append(label)
        input_idx += 1
    if sfx_labels:
        base_audio = audio_map if str(audio_map).startswith("[") else f"[{audio_map}]"
        mixed_input = base_audio + "".join(f"[{label}]" for label in sfx_labels)
        filters.append(
            f"{mixed_input}amix=inputs={1 + len(sfx_labels)}:duration=longest:"
            "normalize=0,alimiter=limit=0.84[a_final]"
        )
        audio_map = "[a_final]"
        print(f"      🔊 AudioDirector: {len(sfx_labels)} SFX có chủ đích")

    cmd = [FFMPEG_BINARY, "-y"] + inputs
    cmd += ["-filter_complex", ";".join(filters), "-map", video_map, "-map", f"{audio_map}"]
    cmd += ["-t", f"{target_duration:.3f}", *final_output_args(), final_path]

    print("         Tạo video CÓ FRAME (1 pass: Voice full + loop video)...")
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if res.returncode != 0:
            render_error = (res.stderr or "")[-1200:]
            print(f"         ⚠️ FFmpeg lỗi: {res.stderr}")
    except Exception as exc:
        render_error = f"{type(exc).__name__}: {exc}"
        print(f"         ⚠️ FFmpeg lỗi exception: {exc}")

    if not os.path.exists(final_path):
        print("         ❌ Không tạo được video chuẩn; không dùng video gốc làm fallback")
        return {
            "final_path": "",
            "watermark_detected": False,
            "error": render_error or "FFmpeg không tạo được file đầu ra.",
        }

    size_mb = os.path.getsize(final_path) / 1024 / 1024
    print(f"         ✅ Video CÓ FRAME: {size_mb:.1f}MB")

    watermark_still_present = False
    if logo_regions:
        from shared.modules.logo_detector import verify_watermark_removed

        watermark_still_present = not verify_watermark_removed(final_path, logo_regions)
        if watermark_still_present:
            print("         ⚠️ Vẫn phát hiện vùng watermark sau khi blur.")

    return {"final_path": final_path, "watermark_detected": watermark_still_present}
