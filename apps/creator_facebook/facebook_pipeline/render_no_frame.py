"""FFmpeg Mode 2 renderer: KHÔNG FRAME (3-pass Intro + Body + Concat)."""

from __future__ import annotations

import os
import subprocess

from apps.creator_facebook.facebook_pipeline.config import (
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
from shared.core.beat_timeline import plan_beat_timeline, resolve_intro_overlay_text
from shared.core.channel_editorial import TARGET_VIDEO_DURATION_SECONDS
from shared.core.ffmpeg_utils import ffprobe_command
from shared.core.safe_zone import plan_text_layout
from shared.core.video.layout_planner import (
    LayoutPlan,
    build_layout_video_filter_chain,
    plan_video_layout,
)
from shared.core.video.source_credit import build_source_credit_drawtext_filter
from shared.core.video_encoding import build_color_filter, final_output_args, resolve_color_grade
from shared.modules.subtitle_renderer import (
    generate_text_ass,
    generate_word_ass,
    get_subtitle_preset,
)
from shared.services.music_selector import build_ducked_mix_filter, select_music


_LOSSLESS_INTERMEDIATE_ARGS = (
    "-c:v", "libx264",
    "-crf", "0",
    "-preset", "ultrafast",
    "-pix_fmt", "yuv420p",
    "-r", "30",
    "-c:a", "pcm_s16le",
    "-ar", "48000",
    "-ac", "2",
)


def edit_video_no_frame(
    source_video,
    hook_voice_path,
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
    preserve_full_source_audio=False,
    title_on_body=False,
    title_text="",
    body_start_sec=0.0,
    intro_overlay_text="",
    disable_music=False,
    body_frame_path="",
    body_voice_path="",
    enable_subtitles: bool | None = None,
    show_intro_title: bool | None = None,
    show_body_title: bool | None = None,
    enable_intro_frame: bool | None = None,
    enable_delogo: bool | None = None,
    enable_logo: bool | None = None,
    script_text: str = "",
    subtitle_duration_sec: float | None = None,
    edit_mode_id: str = "",
    source_name: str = "",
    use_smart_layout: bool | None = None,
    editorial_plan: dict | None = None,
):
    """Mode 2: Intro (frame + hook voice/text) -> Body (source video or clean AI voice) -> Concat."""
    if editorial_plan is not None:
        from shared.core.video.editorial_cut import render_editorial_cut

        return render_editorial_cut(os.path.join(work_dir, f"final_{job_id}.mp4"), beats,
                                    [hook_voice_path, body_voice_path], video=source_video, **editorial_plan)
    if use_smart_layout is None:
        use_smart_layout = str(os.environ.get("LEGACY_BLUR_LAYOUT", "0")).strip().lower() not in {
            "1", "true", "yes", "on"
        }

    final_path = os.path.join(work_dir, f"final_{job_id}.mp4")
    inter_ext = ".mkv" if use_smart_layout else ".mp4"
    temp_intro = os.path.join(work_dir, f"intro_{job_id}{inter_ext}")
    temp_body = os.path.join(work_dir, f"body_{job_id}{inter_ext}")
    credit_txt_path = os.path.join(work_dir, f"source_credit_{job_id}.txt")
    render_errors: list[str] = []

    hook_duration = 5.0
    has_hook_voice = bool(hook_voice_path and os.path.exists(hook_voice_path))
    if has_hook_voice:
        d = get_media_duration(hook_voice_path)
        if d > 0:
            hook_duration = d

    has_body_voice = bool(body_voice_path and os.path.exists(body_voice_path))
    body_voice_dur = get_media_duration(body_voice_path) if has_body_voice else 0.0
    if has_body_voice and body_voice_dur <= 0:
        has_body_voice = False

    source_duration = get_media_duration(source_video)
    try:
        body_start_sec = max(0.0, min(float(body_start_sec or 0.0), source_duration))
    except (TypeError, ValueError):
        body_start_sec = 0.0

    # C02 + C05 + C06: Analyze source scenes, subject span, burned-in text, and smart layout
    layout_plan: LayoutPlan | None = None
    intro_start_sec = 0.0
    duplicate_opening_avoided = False
    if use_smart_layout and source_video and os.path.exists(source_video):
        try:
            layout_plan = plan_video_layout(
                source_video,
                hook_duration=hook_duration,
                body_start_sec=body_start_sec,
                channel_id=str(channel_id or ""),
            )
            intro_start_sec = float(layout_plan.intro_start_sec or 0.0)
            if layout_plan.recommended_body_start_sec > body_start_sec + 0.001:
                body_start_sec = float(layout_plan.recommended_body_start_sec)
            if layout_plan.competitor_frame_detected:
                print(
                    f"      🛡️ C02/A04 Tự chặn frame đối thủ ({layout_plan.competitor_frame_mode}, "
                    f"end={layout_plan.competitor_frame_end_sec}s) → cắt Body từ {body_start_sec:.2f}s, "
                    f"Intro lấy cảnh sạch {intro_start_sec:.2f}s"
                )
            if layout_plan.requires_body_brand_frame:
                return {"final_path": "", "review_required": True,
                        "error": "Frame nguồn kéo dài, cần duyệt hoặc chọn video nguồn sạch."}
            duplicate_opening_avoided = bool(layout_plan.duplicate_opening_avoided)
            print(
                f"      🎯 C05 Smart Layout: {layout_plan.strategy} | "
                f"main_area={layout_plan.main_visual_area_ratio * 100:.1f}% | "
                f"blur={layout_plan.blur_area_ratio * 100:.1f}% | "
                f"subject_keep={layout_plan.subject_retention_score * 100:.0f}% | "
                f"intro_seek={intro_start_sec:.1f}s | body_start={body_start_sec:.1f}s"
            )
        except Exception as lp_err:
            print(f"      ⚠️ Smart Layout lỗi ({lp_err}) → fallback bố cục cũ")
            layout_plan = None

    effective_source_end = (
        min(source_duration, float(layout_plan.recommended_body_end_sec))
        if (layout_plan is not None and layout_plan.recommended_body_end_sec)
        else source_duration
    )
    remaining_source_duration = max(0.1, effective_source_end - body_start_sec)
    if has_body_voice:
        body_duration = max(0.5, body_voice_dur + 0.25)
    else:
        body_duration = (
            remaining_source_duration
            if preserve_full_source_audio
            else min(remaining_source_duration, max(0.1, TARGET_VIDEO_DURATION_SECONDS - hook_duration))
        )

    spoken_hook_text = str(hook_text or "").strip()
    title_text = str(title_text or "").strip() or spoken_hook_text
    timeline = plan_beat_timeline(
        beats,
        total_duration=max(0.1, hook_duration + body_duration),
        hook_duration=hook_duration,
        media_count=1,
        hook_text=spoken_hook_text,
    )
    spoken_hook_text = resolve_intro_overlay_text(spoken_hook_text, timeline)
    intro_text = str(intro_overlay_text or "").strip() or spoken_hook_text or title_text
    print(f"      🧭 Intro theo thoại Hook: {spoken_hook_text} | Text intro: {intro_text}")

    is_tele_bot = source.get("is_telegram_bot", False)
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

    raw_title_frame = source.get("title_frame_path")
    title_frame_path = (
        download_asset_safe("frame", raw_title_frame)
        if is_tele_bot
        else (raw_title_frame or FRAME_PATH)
    )
    if not (title_frame_path and os.path.exists(title_frame_path)):
        _ch_intro = os.path.join(
            PROJECT_ROOT, "assets", "channels", str(channel_id or "Adsupnews"), "frame_intro.png"
        )
        if os.path.exists(_ch_intro):
            title_frame_path = _ch_intro
        elif os.path.exists(FRAME_PATH):
            title_frame_path = FRAME_PATH
    has_intro_frame = (
        False
        if enable_intro_frame is False
        else bool(title_frame_path and os.path.exists(title_frame_path))
    )
    if (
        enable_intro_frame is not False
        and str(intro_text or title_text or "").strip()
        and not has_intro_frame
    ):
        print(
            f"      ❌ BLOCKED_MISSING_TITLE_FRAME: Thiếu ảnh Frame Intro cho kênh '{channel_id}' — từ chối dựng video chỉ có text trơ!"
        )
        return None
    has_logo = bool(enable_logo is True and logo_path and os.path.exists(logo_path))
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
    common_output = final_output_args()
    intermediate_output = list(_LOSSLESS_INTERMEDIATE_ARGS) if use_smart_layout else common_output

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

    music = None if disable_music else select_music(
        music_mood, tone=tone, energy=music_energy, is_sensitive=is_sensitive, channel_id=channel_id
    )
    if music:
        print(
            f"      🎵 BGM hook: {os.path.basename(music.path)} | "
            f"mood={music.mood} | energy={music.energy} | bed={music.bed_lufs:.1f} LUFS"
        )
        if music.license_status != "approved":
            print("      ⚠️ BGM chưa có metadata giấy phép approved trong catalog.json")
    else:
        print(f"      ⚠️ Không có BGM phù hợp cho mood={music_mood or tone}; giữ audio chính")

    # ── PASS 1: INTRO ──
    print(f"         Tạo video KHÔNG FRAME - Bước 1: Dựng Intro (Độ dài: {hook_duration}s, seek={intro_start_sec:.2f}s)...")
    if intro_start_sec > 0.001:
        intro_inputs = ["-ss", f"{intro_start_sec:.3f}", "-i", source_video]
    else:
        intro_inputs = ["-stream_loop", "-1", "-i", source_video]
    if has_hook_voice:
        intro_inputs += ["-i", hook_voice_path]
    else:
        intro_inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    if has_intro_frame:
        intro_inputs += ["-i", title_frame_path]
    if has_logo:
        intro_inputs += ["-i", logo_path]
    intro_bgm_idx = 2 + int(has_intro_frame) + int(bool(has_logo))
    if music:
        intro_inputs += ["-stream_loop", "-1", "-i", music.path]

    intro_filters: list[str] = []
    if layout_plan is not None:
        # When brand intro frame covers bottom half (y~1000..1920), place intro showcase cleanly in top transparent window!
        intro_dst_y = None
        if has_intro_frame and layout_plan.use_editorial_dark_canvas:
            intro_dst_y = max(130, min(220, (1050 - layout_plan.dst_h) // 2 + 40))
        intro_filters.extend(
            build_layout_video_filter_chain(
                layout_plan,
                input_label="[0:v]",
                output_label=bg_init,
                eq_filter=eq_filter,
                dst_y_override=intro_dst_y,
            )
        )
    elif is_horiz:
        intro_filters.extend([
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg_blur]",
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease{eq_filter}[fg]",
            f"[bg_blur][fg]overlay=(W-w)/2:(H-h)/2-150{bg_init}",
        ])
    else:
        intro_filters.append(
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:100{eq_filter}{bg_init}"
        )
    if logo_regions:
        intro_filters.extend(build_logo_blur_chain("[bg_pre]", logo_regions))
    curr_intro = "[bg]"
    in_idx = 2
    if has_intro_frame:
        intro_filters.append(f"[{in_idx}:v]scale=1080:1920[frame];{curr_intro}[frame]overlay=0:0[v_f]")
        curr_intro = "[v_f]"
        in_idx += 1
    if has_logo:
        intro_filters.append(f"[{in_idx}:v]scale=1080:1920[logo];{curr_intro}[logo]overlay=0:0[v_l]")
        curr_intro = "[v_l]"

    raw_font = source.get("font_path")
    font_path = download_asset_safe("font", raw_font) if is_tele_bot else raw_font
    if not font_path or not os.path.exists(font_path):
        font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")
    has_font = bool(font_path and os.path.exists(font_path))
    safe_font_path = str(font_path or "").replace("\\", "/").replace(":", "\\:")

    title_overlay_text = ""
    title_font_size = 65
    title_x = 65
    title_intro_y = 1230
    title_body_y = 1230
    no_frame_align = "center"
    no_frame_max_w = 810
    border_part = "bordercolor=black:borderw=3:"
    text_cfg = resolve_text_settings(source, channel_id, edit_mode=edit_mode_id)
    title_manual_position = str(text_cfg.get("text_position_mode", "manual")).lower() == "manual"
    title_color = str(text_cfg.get("text_color") or "white").strip() or "white"

    if has_font and intro_text:
        title_overlay_text = (
            str(intro_text).replace("'", "").replace(":", "\\:").replace("%", "\\%").strip().upper()
        )
        try:
            title_font_size = int(text_cfg.get("text_size", 65))
        except (TypeError, ValueError):
            title_font_size = 65
        try:
            title_x = int(text_cfg.get("text_x", 65))
        except (TypeError, ValueError):
            title_x = 65
        try:
            text_y1_val = float(text_cfg.get("text_y1", 0) or 0)
            title_intro_y = int(1920 * text_y1_val) if text_y1_val > 0 else 1230
        except (TypeError, ValueError):
            title_intro_y = 1230
        try:
            content_ratio = float(text_cfg.get("text_y_content", 0) or 0)
        except (TypeError, ValueError):
            content_ratio = 0.0
        title_body_y = (
            int(1920 * content_ratio) if content_ratio > 0 else min(1920 - 120, title_intro_y + 220)
        )

    if title_overlay_text and show_intro_title is not False:
        try:
            no_frame_stroke_w = max(0, int(text_cfg.get("text_stroke", 3)))
        except (TypeError, ValueError):
            no_frame_stroke_w = 3
        no_frame_stroke_color = str(text_cfg.get("text_stroke_color") or "black").strip() or "black"
        no_frame_align = str(text_cfg.get("text_align") or "center").strip().lower()
        if no_frame_align not in {"left", "center", "right"}:
            no_frame_align = "center"
        no_frame_max_w, title_x = resolve_title_layout_box(text_cfg)
        effective_intro_y = title_intro_y
        if layout_plan is not None and layout_plan.use_editorial_dark_canvas and not has_intro_frame:
            effective_intro_y = layout_plan.overlay.title_y
        layout = plan_text_layout(
            title_overlay_text,
            font_size=title_font_size,
            preferred_x=title_x,
            preferred_y=effective_intro_y,
            max_width=no_frame_max_w,
            clamp_to_safe_zone=(not title_manual_position) or (layout_plan is not None and not has_intro_frame),
            allow_extra_lines=True,
        )
        border_part = (
            f"bordercolor={no_frame_stroke_color}:borderw={no_frame_stroke_w}:"
            if no_frame_stroke_w > 0
            else "borderw=0:"
        )
        for idx, line in enumerate(layout.lines):
            y_pos = layout.y + (idx * layout.line_spacing)
            if no_frame_align == "center":
                x_expr = f"'{layout.x}+({no_frame_max_w}-text_w)/2'"
            elif no_frame_align == "right":
                x_expr = f"'{layout.x}+{no_frame_max_w}-text_w'"
            else:
                x_expr = str(layout.x)
            draw_filter = (
                f"drawtext=fontfile='{safe_font_path}':text='{line}':fontsize={layout.font_size}:"
                f"fontcolor={title_color}:{border_part}shadowcolor=black:shadowx=3:shadowy=3:"
                f"x={x_expr}:y={y_pos}"
            )
            intro_filters.append(f"{curr_intro}{draw_filter}[vt{idx}]")
            curr_intro = f"[vt{idx}]"

    intro_filters.append(f"{curr_intro}null[vout]")
    if music:
        intro_filters.append(
            build_ducked_mix_filter(
                "1:a", f"{intro_bgm_idx}:a", hook_duration, music,
                output_label="aout", label_prefix="facebook_intro_music",
            )
        )
    elif disable_music:
        intro_filters.append("[1:a]aformat=sample_rates=48000:channel_layouts=stereo[aout]")
    else:
        intro_filters.append("[1:a]loudnorm=I=-14:LRA=9:TP=-1.5[aout]")

    intro_mux_duration = hook_duration if disable_music else hook_duration + 0.25
    cmd_intro = (
        [FFMPEG_BINARY, "-y"] + intro_inputs
        + ["-filter_complex", ";".join(intro_filters), "-map", "[vout]", "-map", "[aout]", "-t", str(intro_mux_duration)]
        + intermediate_output + [temp_intro]
    )
    try:
        subprocess.run(cmd_intro, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "")[-1200:]
        render_errors.append(f"intro: {detail}")
        print(f"❌ Lỗi render Intro: {detail}")

    # ── PASS 2: BODY ──
    print(
        "         Tạo video KHÔNG FRAME - Bước 2: Dựng Body "
        f"({body_duration:.1f}s từ {body_start_sec:.3f}s; "
        + (
            "video gốc sạch + ghép Voice Script AI)..."
            if has_body_voice
            else (
                "giữ trọn video và âm thanh nguồn)..."
                if preserve_full_source_audio
                else f"tổng mục tiêu khoảng {TARGET_VIDEO_DURATION_SECONDS}s)..."
            )
        )
    )
    body_inputs: list[str] = []
    if has_body_voice:
        body_inputs += ["-stream_loop", "-1"]
    if body_start_sec > 0.001:
        body_inputs += ["-ss", f"{body_start_sec:.3f}"]
    body_inputs += ["-i", source_video]
    src_dur = body_duration
    next_idx = 1
    if has_body_voice:
        body_inputs += ["-i", body_voice_path]
        body_audio_idx = next_idx
        next_idx += 1
    elif not has_audio:
        d_str = f":d={src_dur}" if src_dur > 0 else ""
        body_inputs += ["-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=48000{d_str}"]
        body_audio_idx = next_idx
        next_idx += 1
    else:
        body_audio_idx = 0

    logo_idx = None
    if has_logo:
        body_inputs += ["-i", logo_path]
        logo_idx = next_idx
        next_idx += 1

    use_body_bgm = bool(music and (has_body_voice or not has_audio))
    body_bgm_idx = None
    if use_body_bgm:
        body_inputs += ["-stream_loop", "-1", "-i", music.path]
        body_bgm_idx = next_idx
        next_idx += 1

    has_body_frame = bool(body_frame_path and os.path.exists(body_frame_path))
    body_frame_idx = None
    if has_body_frame:
        body_inputs += ["-i", body_frame_path]
        body_frame_idx = next_idx
        next_idx += 1

    body_filters: list[str] = []
    if layout_plan is not None:
        body_filters.extend(
            build_layout_video_filter_chain(
                layout_plan,
                input_label="[0:v]",
                output_label=bg_init,
                eq_filter=eq_filter,
            )
        )
    elif is_horiz:
        body_filters.extend([
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=10:2[bg_blur]",
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease{eq_filter}[fg]",
            f"[bg_blur][fg]overlay=(W-w)/2:(H-h)/2{bg_init}",
        ])
    else:
        body_filters.append(
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2{eq_filter}{bg_init}"
        )
    if logo_regions:
        body_filters.extend(build_logo_blur_chain("[bg_pre]", logo_regions))
    curr_body = "[bg]"

    if has_body_frame and body_frame_idx is not None:
        body_filters.append(f"[{body_frame_idx}:v]scale=1080:1920[frame_b];{curr_body}[frame_b]overlay=0:0[v_bfr]")
        curr_body = "[v_bfr]"
    if has_logo and logo_idx is not None:
        body_filters.append(f"[{logo_idx}:v]scale=1080:1920[logo];{curr_body}[logo]overlay=0:0[v_l]")
        curr_body = "[v_l]"

    draw_body_title = (
        bool(show_body_title)
        if show_body_title is not None
        else bool(title_on_body or has_body_frame)
    )
    if title_overlay_text and draw_body_title:
        body_title_layout = plan_text_layout(
            title_overlay_text,
            font_size=title_font_size,
            preferred_x=title_x,
            preferred_y=title_body_y,
            max_width=no_frame_max_w,
            clamp_to_safe_zone=not title_manual_position,
            allow_extra_lines=True,
        )
        for line_index, line in enumerate(body_title_layout.lines):
            line_y = body_title_layout.y + line_index * body_title_layout.line_spacing
            if no_frame_align == "center":
                x_expr = f"'{body_title_layout.x}+({no_frame_max_w}-text_w)/2'"
            elif no_frame_align == "right":
                x_expr = f"'{body_title_layout.x}+{no_frame_max_w}-text_w'"
            else:
                x_expr = str(body_title_layout.x)
            body_filters.append(
                f"{curr_body}drawtext=fontfile='{safe_font_path}':text='{line}':"
                f"fontsize={body_title_layout.font_size}:fontcolor={title_color}:"
                f"{border_part}shadowcolor=black:shadowx=3:shadowy=3:"
                f"x={x_expr}:y={line_y}[vbtitle{line_index}]"
            )
            curr_body = f"[vbtitle{line_index}]"

    if enable_subtitles is True and (script_text or has_body_voice):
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
        if layout_plan is not None and (
            layout_plan.use_editorial_dark_canvas or layout_plan.overlay.subtitle_shifted
        ):
            subtitle_preset["margin_v"] = int(layout_plan.overlay.subtitle_margin_v)
        manual_sub = str(text_cfg.get("text_position_mode", "manual")).strip().lower() == "manual"
        body_ass_target = os.path.join(work_dir, f"subtitle_{job_id}.ass")
        body_ass_path = None
        if script_text:
            effective_sub_dur = (
                max(1.0, min(body_duration, float(subtitle_duration_sec)))
                if subtitle_duration_sec is not None and float(subtitle_duration_sec) > 0.5
                else max(body_duration, 1.0)
            )
            body_ass_path = generate_text_ass(
                script_text,
                body_ass_target,
                duration=effective_sub_dur,
                time_offset=0.0,
                words_per_line=subtitle_preset["max_words"],
                font_size=subtitle_preset["font_size"],
                margin_v=subtitle_preset["margin_v"],
                hex_color=subtitle_preset["hex_color"],
                highlight_color=subtitle_preset["highlight_color"],
                font_name=subtitle_preset["font_name"],
                margin_l=subtitle_preset["margin_l"],
                margin_r=subtitle_preset["margin_r"],
                clamp_to_safe_zone=not manual_sub,
                outline=subtitle_preset.get("outline", 4),
                outline_color=subtitle_preset.get("outline_color", "#000000"),
                text_align=subtitle_preset.get("text_align", "center"),
            )
        elif has_body_voice:
            body_ass_path = generate_word_ass(
                body_voice_path,
                body_ass_target,
                time_offset=0.0,
                words_per_line=subtitle_preset["max_words"],
                font_size=subtitle_preset["font_size"],
                margin_v=subtitle_preset["margin_v"],
                hex_color=subtitle_preset["hex_color"],
                highlight_color=subtitle_preset["highlight_color"],
                font_name=subtitle_preset["font_name"],
                margin_l=subtitle_preset["margin_l"],
                margin_r=subtitle_preset["margin_r"],
                clamp_to_safe_zone=not manual_sub,
                outline=subtitle_preset.get("outline", 4),
                outline_color=subtitle_preset.get("outline_color", "#000000"),
                text_align=subtitle_preset.get("text_align", "center"),
            )
        if body_ass_path and os.path.exists(body_ass_path):
            safe_ass = body_ass_path.replace("\\", "/").replace(":", "\\:")
            fonts_dir = os.path.join(PROJECT_ROOT, "assets", "font").replace("\\", "/").replace(":", "\\:")
            body_filters.append(f"{curr_body}subtitles='{safe_ass}':fontsdir='{fonts_dir}'[vbsub]")
            curr_body = "[vbsub]"

    body_filters.append(f"{curr_body}null[vout]")
    audio_map = f"{body_audio_idx}:a"
    if use_body_bgm and body_bgm_idx is not None:
        body_filters.append(
            build_ducked_mix_filter(
                audio_map, f"{body_bgm_idx}:a", src_dur, music,
                output_label="aout", label_prefix="facebook_body_music",
                music_offset_sec=hook_duration,
            )
        )
    else:
        body_filters.append(f"[{audio_map}]loudnorm=I=-14:LRA=9:TP=-1.5[aout]")
    audio_map = "[aout]"

    extra_tail = [] if has_body_voice else ["-shortest"]
    cmd_body = (
        [FFMPEG_BINARY, "-y"] + body_inputs
        + ["-filter_complex", ";".join(body_filters), "-map", "[vout]", "-map", audio_map, "-t", f"{body_duration:.3f}"]
        + intermediate_output + extra_tail + [temp_body]
    )
    try:
        subprocess.run(cmd_body, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "")[-1200:]
        render_errors.append(f"body: {detail}")
        print(f"❌ Lỗi render Body: {detail}")

    # ── PASS 3: CONCAT (+ FUSED SOURCE CREDIT IN SINGLE FINAL DELIVERY ENCODE) ──
    print("         Tạo video KHÔNG FRAME - Bước 3: Ghép nối (Concat)...")
    concat_files = [path for path in (temp_intro, temp_body) if os.path.exists(path)]
    clean_credit_src = str(source_name or "").strip()
    credit_drawtext = ""
    if use_smart_layout and clean_credit_src:
        try:
            credit_x = layout_plan.overlay.source_credit_x if layout_plan else None
            credit_y = layout_plan.overlay.source_credit_y if layout_plan else None
            credit_drawtext = build_source_credit_drawtext_filter(
                clean_credit_src,
                credit_txt_path,
                x=credit_x,
                y=credit_y,
            )
        except Exception as sc_err:
            print(f"         ⚠️ Không gộp được source_credit vào pass cuối ({sc_err}) → fallback hậu kỳ")
            credit_drawtext = ""

    if len(concat_files) == 2:
        vcat_out = "[vcat_pre]" if credit_drawtext else "[vcat]"
        concat_filter = (
            "[0:v:0]setpts=PTS-STARTPTS[v0];"
            "[0:a:0]aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo[a0];"
            "[1:v:0]setpts=PTS-STARTPTS[v1];"
            "[1:a:0]aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo[a1];"
            f"[v0][a0][v1][a1]concat=n=2:v=1:a=1{vcat_out}[acat]"
        )
        if credit_drawtext:
            concat_filter += f";[vcat_pre]{credit_drawtext}[vcat]"
        cmd_concat = [
            FFMPEG_BINARY, "-y", "-i", concat_files[0], "-i", concat_files[1],
            "-filter_complex", concat_filter, "-map", "[vcat]", "-map", "[acat]",
            *common_output, final_path,
        ]
    elif len(concat_files) == 1:
        if credit_drawtext:
            cmd_concat = [
                FFMPEG_BINARY, "-y", "-i", concat_files[0],
                "-vf", credit_drawtext,
                "-map", "0:v:0", "-map", "0:a:0?", *common_output, final_path,
            ]
        else:
            cmd_concat = [
                FFMPEG_BINARY, "-y", "-i", concat_files[0],
                "-map", "0:v:0", "-map", "0:a:0?", *common_output, final_path,
            ]
    else:
        cmd_concat = []

    try:
        if not cmd_concat:
            raise subprocess.CalledProcessError(1, [FFMPEG_BINARY])
        subprocess.run(cmd_concat, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "")[-1200:]
        render_errors.append(f"concat: {detail}")
        print(f"❌ Lỗi Concat: {detail}")

    for tmp in (temp_intro, temp_body, credit_txt_path):
        try:
            os.remove(tmp)
        except OSError:
            pass

    if not os.path.exists(final_path):
        print("         ❌ Không tạo được video chuẩn; không dùng video gốc làm fallback")
        return {
            "final_path": "",
            "watermark_detected": False,
            "error": " | ".join(render_errors) or "FFmpeg không tạo được file đầu ra.",
        }

    size_mb = os.path.getsize(final_path) / 1024 / 1024
    print(f"         ✅ Video NO FRAME: {size_mb:.1f}MB (lossy_passes={1 if use_smart_layout else 2})")

    watermark_still_detected = False
    watermark_details: dict[str, Any] = {
        "source_regions": [list(r) for r in (logo_regions or [])],
        "delogo_applied": bool(logo_regions),
    }
    if logo_regions:
        from shared.modules.logo_detector import verify_watermark_removed

        if not verify_watermark_removed(final_path, logo_regions):
            print("         ⚠️ Vẫn phát hiện vùng watermark sau khi blur → đánh dấu để QA kiểm duyệt (A04).")
            watermark_still_detected = True
            watermark_details["residual_detected"] = True

    return {
        "final_path": final_path,
        "watermark_detected": watermark_still_detected,
        "watermark_details": watermark_details,
        "source_credit_applied": bool(credit_drawtext),
        "encode_passes": 1 if use_smart_layout else 2,
        "layout_strategy": layout_plan.strategy if layout_plan else "legacy_blur_strip",
        "layout_plan": layout_plan.to_dict() if layout_plan else None,
        "duplicate_opening_avoided": duplicate_opening_avoided,
        "intro_start_sec": intro_start_sec,
        "body_start_sec": body_start_sec,
        "competitor_frame_detected": bool(layout_plan.competitor_frame_detected) if layout_plan else False,
        "competitor_frame_mode": layout_plan.competitor_frame_mode if layout_plan else "none",
    }
