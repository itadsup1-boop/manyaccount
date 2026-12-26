"""Dựng final.mp4 hoàn chỉnh: TTS thật + phụ đề + BGM/SFX — Giai đoạn 4.

Theo ``KE_HOACH_NANG_CAP_TOOL_VIDEO_TIN_TUC.md`` §7:

- Sinh TTS hook + script qua voice.adsup.vn và ĐO thời lượng thật; thời điểm
  beat lấy từ ``plan_beat_timeline`` (audio thật), không tin ``start_sec`` AI.
- Phụ đề word-timecode (Whisper, fallback text) nhấn từ khoá ``must_show``,
  nằm trong safe area qua preset chung.
- Chỉ dùng BGM ``license_status == approved``; ducking nhạc khi có voice;
  SFX do AudioDirector chọn và tự bỏ khi nội dung nhạy cảm.
- TTS hook hoặc script thất bại -> chặn (ValueError ``TTS_FAILED``), không
  xuất video thiếu câu mở đầu/kết.
- Encode xong chạy VideoQA bắt buộc (KE_HOACH §8.5: 1080x1920/30fps/H.264/AAC,
  safe-zone, khung đen, freeze, silence, loudness); kết quả ghi kèm
  ``final_report.json`` và video không đạt bị chặn (``QA_FAILED``).
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any, Callable, Mapping

from shared.adapters.storage.production_job_repo import (
    JOBS_DIR,
    load_job,
    load_job_artifact,
    set_job_status,
)
from apps.creator_article.video_renderer import (
    FINAL_VIDEO_ARGS,
    MIN_SEGMENT_SECONDS,
    build_render_plan,
    concat_segments,
    enforce_pre_render_visual_gates,
    load_content_safe_zone,
    probe_video,
    render_segment_files,
)
from shared.core.beat_timeline import plan_beat_timeline, resolve_intro_overlay_text
from shared.core.safe_zone import plan_text_layout
from shared.core.channel_editorial import TARGET_VOICE_SPEED
from shared.core.video.edit_mode_config import TEXT_AND_SUB_KEYS, resolve_effective_edit_mode
from shared.core.video.source_credit import SourceCreditError, apply_source_credit
from shared.core.video_encoding import CLEAN_METADATA_ARGS, FINAL_AUDIO_ARGS
from shared.core.video_qa import run_video_qa
from shared.modules.subtitle_renderer import (
    generate_text_ass,
    generate_word_ass,
    get_subtitle_preset,
)
from shared.services.audio_director import plan_audio_cues
from shared.services.music_selector import build_ducked_mix_filter, select_music
from shared.services.tts_api import (
    DEFAULT_PROFILE_ID,
    create_voice_full_pipeline,
    probe_audio_duration,
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SFX_DIR = os.path.join(PROJECT_ROOT, "assets", "sfx")


def resolve_voice_profile(id_tiktok: str, tone: str = "") -> str:
    """Voice ID theo kênh (voice_config.json: tone -> voice_id), mặc định chung."""

    config_path = os.path.join(
        PROJECT_ROOT, "assets", "channels", str(id_tiktok or ""), "voice_config.json"
    )
    try:
        import json

        with open(config_path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
        if isinstance(config, Mapping):
            candidates = (
                (str(tone).strip(), "Trung tính", "trung_tinh", "default")
                if str(tone or "").strip()
                else ("Trung tính", "trung_tinh", "default")
            )
            for key in candidates:
                voice_id = str(config.get(key) or "").strip()
                if voice_id and "VD:" not in voice_id:
                    return voice_id
    except (OSError, ValueError):
        pass
    return DEFAULT_PROFILE_ID


def _resolve_article_edit_mode(
    channel_id: str,
    raw_config: dict[str, Any],
) -> dict[str, Any]:
    """Resolve effective edit mode for Article News pipeline (honoring per-tool & custom article presets)."""
    tool_modes = raw_config.get("tool_edit_modes") if isinstance(raw_config.get("tool_edit_modes"), dict) else {}
    explicit_article_mode = str(tool_modes.get("article") or "").strip()
    default_mode = str(raw_config.get("default_edit_mode") or "").strip()
    requested = explicit_article_mode or "article_news"
    if not explicit_article_mode and default_mode and default_mode != "article_news":
        custom_list = raw_config.get("custom_edit_modes")
        if isinstance(custom_list, list):
            for item in custom_list:
                if (
                    isinstance(item, dict)
                    and str(item.get("id") or "").strip() == default_mode
                    and str(item.get("base_mode") or "").strip() == "article_news"
                ):
                    requested = default_mode
                    break
    return resolve_effective_edit_mode(
        channel_id,
        requested,
        raw_config=raw_config,
        project_root=PROJECT_ROOT,
    )


def resolve_channel_overlay_config(id_tiktok: str) -> dict[str, Any]:
    """Đọc cấu hình frame_intro, frame_content, logo của kênh (nếu có trên đĩa)."""

    channel_id = str(id_tiktok or "").replace("@", "").strip()
    if not channel_id:
        return {}
    channel_dir = os.path.join(PROJECT_ROOT, "assets", "channels", channel_id)
    if not os.path.isdir(channel_dir):
        return {}

    custom_config: dict[str, Any] = {}
    config_path = os.path.join(channel_dir, "config.json")
    if os.path.isfile(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                custom_config = loaded
        except (OSError, ValueError):
            pass

    # Bổ sung đọc từ apps/telegram_bot/channels_config.json nếu có dữ liệu kênh
    tele_config_path = os.path.join(PROJECT_ROOT, "apps", "telegram_bot", "channels_config.json")
    if os.path.isfile(tele_config_path):
        try:
            with open(tele_config_path, "r", encoding="utf-8") as f:
                tele_all = json.load(f)
            if isinstance(tele_all, dict) and channel_id in tele_all:
                tele_cfg = tele_all[channel_id]
                for k, v in tele_cfg.items():
                    if k not in custom_config or custom_config[k] is None or custom_config[k] == "" or custom_config[k] == "-- Trống --":
                        custom_config[k] = v
        except Exception:
            pass

    mode_cfg = _resolve_article_edit_mode(channel_id, custom_config)
    mode_has_override = bool(mode_cfg.get("has_override") or mode_cfg.get("is_custom"))
    if mode_has_override:
        for key in TEXT_AND_SUB_KEYS:
            if key in mode_cfg and mode_cfg[key] is not None:
                custom_config[key] = mode_cfg[key]

    # Xác định frame_intro: nếu bị disable thì luôn là rỗng
    is_intro_disabled = (
        custom_config.get("frame_intro_disabled") is True
        or custom_config.get("has_frame_intro") is False
        or (mode_has_override and not bool(mode_cfg.get("intro_frame_enabled", True)))
    )
    frame_intro = ""
    if not is_intro_disabled:
        fi_candidate = os.path.join(channel_dir, "frame_intro.png")
        if os.path.isfile(fi_candidate):
            frame_intro = fi_candidate
        elif custom_config.get("title_frame_path") and custom_config.get("title_frame_path") != "-- Trống --":
            tfp = os.path.join(PROJECT_ROOT, "assets", "frame", str(custom_config["title_frame_path"]))
            if os.path.isfile(tfp):
                frame_intro = tfp

    # Xác định frame_content: nếu bị disable thì luôn là rỗng
    is_content_disabled = (
        custom_config.get("frame_content_disabled") is True
        or custom_config.get("has_frame_content") is False
        or (mode_has_override and not bool(mode_cfg.get("body_frame_enabled", True)))
    )
    frame_content = ""
    if not is_content_disabled:
        fc_candidate = os.path.join(channel_dir, "frame_content.png")
        if os.path.isfile(fc_candidate):
            frame_content = fc_candidate
        elif custom_config.get("content_frame_path") and custom_config.get("content_frame_path") != "-- Trống --":
            cfp = os.path.join(PROJECT_ROOT, "assets", "frame", str(custom_config["content_frame_path"]))
            if os.path.isfile(cfp):
                frame_content = cfp

    # Xác định logo: nếu bị disable thì luôn là rỗng
    is_logo_disabled = (
        custom_config.get("logo_disabled") is True
        or custom_config.get("has_logo") is False
        or (mode_has_override and not bool(mode_cfg.get("body_logo_enabled", True)))
    )
    logo_path = ""
    if not is_logo_disabled:
        lp_candidate = os.path.join(channel_dir, "logo.png")
        if os.path.isfile(lp_candidate):
            logo_path = lp_candidate
        elif custom_config.get("logo_path") and custom_config.get("logo_path") != "-- Trống --":
            lp = os.path.join(PROJECT_ROOT, "assets", "logo", str(custom_config["logo_path"]))
            if os.path.isfile(lp):
                logo_path = lp

    default_logo_x = 50
    default_logo_y = 50
    if logo_path:
        try:
            from PIL import Image

            with Image.open(logo_path) as limg:
                if limg.size == (1080, 1920):
                    default_logo_x = 0
                    default_logo_y = 0
        except Exception:
            pass

    return {
        "frame_intro_path": frame_intro,
        "frame_content_path": frame_content,
        "logo_path": logo_path,
        "logo_x": int(custom_config.get("logo_x", default_logo_x) if custom_config.get("logo_x") is not None else default_logo_x),
        "logo_y": int(custom_config.get("logo_y", default_logo_y) if custom_config.get("logo_y") is not None else default_logo_y),
        "text_y1": float(custom_config.get("text_y1", 0.73) if custom_config.get("text_y1") is not None else 0.73),
        "text_y2": float(custom_config.get("text_y2", 0.83) if custom_config.get("text_y2") is not None else 0.83),
        "text_w": float(custom_config.get("text_w", 0.75) if custom_config.get("text_w") is not None else 0.75),
        "text_x": int(custom_config.get("text_x", 0) if custom_config.get("text_x") is not None else 0),
        "text_size": int(custom_config.get("text_size", 50) if custom_config.get("text_size") is not None else 50),
        "text_color": str(custom_config.get("text_color") or "#ffffff").strip() or "#ffffff",
        "text_stroke": int(custom_config.get("text_stroke", 0) if custom_config.get("text_stroke") is not None else 0),
        "text_stroke_color": str(custom_config.get("text_stroke_color") or "#000000").strip() or "#000000",
        "text_align": str(custom_config.get("text_align") or "center").strip().lower() or "center",
        "text_font": str(custom_config.get("text_font") or "RobotoCondensed-Bold.ttf").strip() or "RobotoCondensed-Bold.ttf",
        "text_position_mode": str(custom_config.get("text_position_mode") or "manual").strip(),
        "sub_margin_v": custom_config.get("sub_margin_v"),
        "sub_margin_l": custom_config.get("sub_margin_l"),
        "sub_margin_r": custom_config.get("sub_margin_r"),
        "sub_font_size": custom_config.get("sub_font_size"),
        "sub_color": custom_config.get("sub_color"),
        "sub_highlight_color": custom_config.get("sub_highlight_color"),
        "sub_stroke": custom_config.get("sub_stroke"),
        "sub_stroke_color": custom_config.get("sub_stroke_color"),
        "sub_align": custom_config.get("sub_align"),
        "has_frame_intro": bool(frame_intro),
        "intro_frame_enabled": bool(mode_cfg.get("intro_frame_enabled", True)),
        "body_frame_enabled": bool(mode_cfg.get("body_frame_enabled", True)),
        "intro_title_enabled": bool(mode_cfg.get("intro_title_enabled", True)),
        "body_title_enabled": bool(mode_cfg.get("body_title_enabled", False)),
        "body_subtitle_enabled": bool(mode_cfg.get("body_subtitle_enabled", True)),
        "body_logo_enabled": bool(mode_cfg.get("body_logo_enabled", True)),
        "bgm_enabled": bool(mode_cfg.get("bgm_enabled", True)),
        "voice_speed": float(mode_cfg.get("voice_speed", TARGET_VOICE_SPEED)),
        "edit_mode_has_override": mode_has_override,
        "edit_mode_id": str(mode_cfg.get("mode_id") or "article_news"),
    }


def produce_voice(
    directory: str,
    hook_text: str,
    script_text: str,
    id_tiktok: str,
    *,
    tone: str = "",
    voice_speed: float | None = None,
    tts_fn: Callable[..., str | None] | None = None,
) -> dict[str, Any]:
    """Sinh (hoặc tái dùng) hook/script voice trong ``job/voice``; đo duration thật."""

    tts_fn = tts_fn or create_voice_full_pipeline
    voice_dir = os.path.join(directory, "voice")
    os.makedirs(voice_dir, exist_ok=True)
    profile_id = resolve_voice_profile(id_tiktok, tone)
    effective_speed = float(voice_speed) if voice_speed is not None else TARGET_VOICE_SPEED

    result: dict[str, Any] = {}
    for name, text in (("hook_voice.wav", hook_text), ("script_voice.wav", script_text)):
        path = os.path.join(voice_dir, name)
        duration = probe_audio_duration(path)
        if duration <= 0:
            if not text:
                raise ValueError(f"TTS_FAILED: thiếu nội dung {name} trong kịch bản khoá.")
            from shared.core.vietnamese_accent import is_vietnamese_accented_valid
            is_valid_acc, unacc_ratio, acc_reason = is_vietnamese_accented_valid(
                text, max_unaccented_ratio=0.30, min_words_to_check=15
            )
            if not is_valid_acc:
                raise ValueError(f"TTS_FAILED: Tiếng Việt không đạt chuẩn có dấu ({acc_reason}).")
            path = tts_fn(text, voice_dir, name, profile_id, speed=effective_speed)
            duration = probe_audio_duration(path) if path else 0.0
        if not path or duration <= 0:
            raise ValueError(f"TTS_FAILED: không tạo được {name} từ voice.adsup.vn.")
        result["hook_path" if name.startswith("hook") else "script_path"] = path
        result["hook_duration" if name.startswith("hook") else "script_duration"] = duration

    total = result["hook_duration"] + result["script_duration"]
    if total <= 0:
        raise ValueError("TTS_FAILED: tổng thời lượng voice không hợp lệ.")
    result["total_duration"] = round(total, 3)
    return result


def apply_real_timeline(segments: list[dict[str, Any]], timeline: Any) -> list[dict[str, Any]]:
    """Thay duration/start/transition của render plan bằng timeline audio thật."""

    timeline_segments = list(timeline.segments)
    if len(timeline_segments) != len(segments):
        raise ValueError(
            f"TIMELINE_MISMATCH: {len(segments)} segment vs {len(timeline_segments)} beat audio."
        )
    for segment, timeline_segment in zip(segments, timeline_segments):
        segment["duration"] = max(MIN_SEGMENT_SECONDS, round(float(timeline_segment.duration), 3))
        segment["start_sec"] = round(float(timeline_segment.start), 3)
        if timeline_segment.transition:
            segment["transition"] = str(timeline_segment.transition)
    return segments


def build_subtitle(
    directory: str,
    *,
    script_voice_path: str,
    script_text: str,
    hook_duration: float,
    script_duration: float,
    keywords: list[str],
    id_tiktok: str,
    overlay_cfg: dict[str, Any] | None = None,
) -> tuple[str | None, str]:
    """Sinh ASS phụ đề ưu tiên trực tiếp từ script_text của JSON để chuẩn chính tả 100%;
    chỉ dùng Whisper dự phòng khi không có script_text.
    """

    sub_overrides: dict[str, Any] = {}
    if isinstance(overlay_cfg, dict) and overlay_cfg.get("edit_mode_has_override"):
        sub_overrides = {
            "font_size": overlay_cfg.get("sub_font_size"),
            "margin_v": overlay_cfg.get("sub_margin_v"),
            "margin_l": overlay_cfg.get("sub_margin_l"),
            "margin_r": overlay_cfg.get("sub_margin_r"),
            "hex_color": overlay_cfg.get("sub_color"),
            "highlight_color": overlay_cfg.get("sub_highlight_color"),
            "outline": overlay_cfg.get("sub_stroke"),
            "outline_color": overlay_cfg.get("sub_stroke_color"),
            "text_align": overlay_cfg.get("sub_align"),
        }
    preset = get_subtitle_preset(id_tiktok, sub_overrides)
    ass_out = os.path.join(directory, "subs.ass")
    manual_sub_position = bool(
        isinstance(overlay_cfg, dict)
        and overlay_cfg.get("edit_mode_has_override")
        and str(overlay_cfg.get("text_position_mode") or "manual").strip().lower() == "manual"
    )
    common = dict(
        time_offset=hook_duration,
        words_per_line=preset["max_words"],
        font_size=preset["font_size"],
        margin_v=preset["margin_v"],
        hex_color=preset["hex_color"],
        highlight_color=preset["highlight_color"],
        keywords=keywords,
        font_name=preset["font_name"],
        margin_l=preset["margin_l"],
        margin_r=preset["margin_r"],
        outline=preset.get("outline", 4),
        outline_color=preset.get("outline_color", "#000000"),
        text_align=preset.get("text_align", "center"),
        clamp_to_safe_zone=not manual_sub_position,
    )
    path = None
    engine = "none"
    if str(script_text or "").strip():
        path = generate_text_ass(
            script_text,
            ass_out,
            duration=script_duration,
            **common,
        )
        engine = "text"
    if not path and script_voice_path:
        path = generate_word_ass(script_voice_path, ass_out, **common)
        engine = "whisper"
    if path and os.path.isfile(path) and os.path.getsize(path) > 0:
        return path, engine
    return None, "none"


def build_audio_filter(
    *,
    has_bgm: bool,
    bgm_input_index: int,
    total_duration: float,
    selection: Any = None,
    sfx_cues: list[Any] | None = None,
    sfx_input_start: int = 3,
) -> tuple[str, str]:
    """Filter âm thanh cuối: concat voice -> ducking BGM -> trộn SFX.

    Đầu vào: 0 video tĩnh, 1 hook, 2 script, 3 (tuỳ chọn) BGM, tiếp theo là SFX.
    Trả về (filter_complex_audio, output_label).
    """

    parts = ["[1:a][2:a]concat=n=2:v=0:a=1[a_voice]"]
    if has_bgm:
        parts.append(
            build_ducked_mix_filter(
                "a_voice",
                f"{bgm_input_index}:a",
                total_duration,
                selection,
                output_label="a_merged",
                label_prefix="final_music",
            )
        )
    else:
        parts.append("[a_voice]loudnorm=I=-14:LRA=9:TP=-1.5[a_merged]")

    cues = list(sfx_cues or [])
    if not cues:
        return ";".join(parts), "a_merged"

    sfx_labels = []
    for index, cue in enumerate(cues):
        delay_ms = int(float(cue.timestamp) * 1000)
        parts.append(
            f"[{sfx_input_start + index}:a]adelay={delay_ms}|{delay_ms},"
            f"volume={float(cue.gain):.2f}[sfx{index}]"
        )
        sfx_labels.append(f"[sfx{index}]")
    parts.append(
        "[a_merged]" + "".join(sfx_labels)
        + f"amix=inputs={1 + len(cues)}:duration=first:dropout_transition=0:normalize=0,"
        "alimiter=limit=0.84[a_out]"
    )
    return ";".join(parts), "a_out"


def _escape_ass_path(path: str) -> str:
    return path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def render_final_video(
    job_id: str,
    *,
    jobs_dir: str | None = None,
    out_name: str = "final.mp4",
    allow_missing_media: bool = False,
) -> dict[str, Any]:
    """Dựng video hoàn chỉnh cho job. Chặn ngay trước TTS/FFmpeg khi thiếu media thật (media_required) hoặc sai visual_plan schema."""

    directory = os.path.join(jobs_dir or JOBS_DIR, str(job_id or ""))
    storyboard = load_job_artifact(job_id, "storyboard", jobs_dir=jobs_dir)
    if not storyboard or not storyboard.get("beats"):
        raise ValueError("STORYBOARD_MISSING")
    media_plan = load_job_artifact(job_id, "media_plan", jobs_dir=jobs_dir)
    if not media_plan or not media_plan.get("beats"):
        raise ValueError("MEDIA_PLAN_MISSING")
    manifest = load_job_artifact(job_id, "assets_manifest", jobs_dir=jobs_dir) or []

    # P4 #21 & #22: Chặn render NGAY khi beat yêu cầu ảnh thật chưa có media hoặc visual_plan sai schema
    try:
        enforce_pre_render_visual_gates(
            storyboard,
            media_plan,
            manifest,
            job_dir=directory,
            allow_missing_media=allow_missing_media,
            require_visual_plan_schema=False,
        )
    except ValueError as exc:
        if str(exc).startswith("MEDIA_REQUIRED"):
            set_job_status(job_id, "media_required", jobs_dir=jobs_dir)
        raise

    source_doc = load_job_artifact(job_id, "source", jobs_dir=jobs_dir) or {}
    meta = load_job(job_id, jobs_dir=jobs_dir) or {}
    id_tiktok = str(meta.get("id_tiktok") or meta.get("channel_id") or "")
    tone = str(storyboard.get("tone") or source_doc.get("tone") or "")
    music_cfg = storyboard.get("music") or {}
    mood = str(music_cfg.get("mood") or "neutral_news")
    energy = music_cfg.get("energy", 2)
    is_sensitive = bool(music_cfg.get("is_sensitive", False))

    warnings: list[str] = []
    overlay_cfg = resolve_channel_overlay_config(id_tiktok)
    mode_has_override = bool(overlay_cfg.get("edit_mode_has_override"))

    # 1) Voice thật + thời lượng thật
    voice = produce_voice(
        directory,
        str(storyboard.get("hook") or ""),
        str(storyboard.get("script_voice") or ""),
        id_tiktok,
        tone=tone,
        voice_speed=overlay_cfg.get("voice_speed") if mode_has_override else None,
    )
    total_duration = float(voice["total_duration"])

    # 2) Re-time beat theo audio thật
    timeline = plan_beat_timeline(
        storyboard.get("beats"),
        total_duration=total_duration,
        hook_duration=float(voice["hook_duration"]),
        media_count=len(storyboard.get("beats") or []),
        hook_text=str(storyboard.get("hook") or ""),
        script_text=str(storyboard.get("script_voice") or ""),
    )

    safe = load_content_safe_zone()
    plan = build_render_plan(storyboard, media_plan, manifest, job_dir=directory, safe=safe)
    segments = plan["segments"]
    warnings.extend(plan["warnings"])
    apply_real_timeline(segments, timeline)

    # 3) Render segment (tái dùng renderer Giai đoạn 3) + nối không âm thanh
    print(f"   🎞️ Đang dựng {len(segments)} phân cảnh hình ảnh (segments)...", flush=True)
    render_dir = os.path.join(directory, "render")
    os.makedirs(render_dir, exist_ok=True)
    concat_path = os.path.join(directory, "final_silent.mp4")
    seg_paths: list[str] = []
    try:
        seg_paths = render_segment_files(
            segments,
            render_dir=render_dir,
            safe=safe,
            high_quality_intermediate=True,
        )
        concat_segments(
            seg_paths,
            concat_path,
            list_path=os.path.join(render_dir, "concat_final.txt"),
        )
    finally:
        for path in seg_paths:
            try:
                os.unlink(path)
            except OSError:
                pass

    # 4) Phụ đề
    keywords = [value for segment in segments for value in (segment.get("must_show") or []) if value]
    if overlay_cfg.get("body_subtitle_enabled", True):
        subtitle_path, subtitle_engine = build_subtitle(
            directory,
            script_voice_path=voice["script_path"],
            script_text=str(storyboard.get("script_voice") or ""),
            hook_duration=float(voice["hook_duration"]),
            script_duration=float(voice["script_duration"]),
            keywords=keywords,
            id_tiktok=id_tiktok,
            overlay_cfg=overlay_cfg,
        )
        if subtitle_path is None:
            warnings.append("Không tạo được phụ đề — xuất video không có subtitle.")
    else:
        subtitle_path, subtitle_engine = None, "disabled"

    # 5) BGM (chỉ license approved) + SFX
    selection = (
        select_music(
            mood,
            tone=tone or None,
            energy=energy,
            is_sensitive=is_sensitive,
            channel_id=id_tiktok,
        )
        if overlay_cfg.get("bgm_enabled", True)
        else None
    )
    if selection and selection.license_status != "approved":
        warnings.append(
            f"BGM {selection.track_id} có license_status={selection.license_status} — bỏ nhạc."
        )
        selection = None
    if selection:
        print(
            f"   🎵 BGM: {os.path.basename(str(selection.path))} | mood={selection.mood} | "
            f"bed={selection.bed_lufs:.1f} LUFS"
        )
    sfx_cues = plan_audio_cues(timeline, is_sensitive=is_sensitive, sfx_dir=SFX_DIR)
    if sfx_cues:
        print(f"   🔊 AudioDirector: {len(sfx_cues)} SFX")

    # 6) Encode cuối: frame/logo kênh (nếu có) + burn phụ đề + mix âm thanh
    output_path = os.path.join(directory, out_name)
    audio_filter, audio_label = build_audio_filter(
        has_bgm=selection is not None,
        bgm_input_index=3,
        total_duration=total_duration,
        selection=selection,
        sfx_cues=sfx_cues,
        sfx_input_start=4 if selection else 3,
    )
    filter_parts = [audio_filter]
    args: list[str] = ["-i", concat_path, "-i", voice["hook_path"], "-i", voice["script_path"]]
    if selection:
        # Giới hạn BGM bằng -t thay vì -shortest: ffmpeg 6.1 kết hợp -shortest
        # với -stream_loop -1 dừng encode sớm (~3s cuối bị cắt, mất câu kết).
        args += ["-stream_loop", "-1", "-t", f"{total_duration:.3f}", "-i", str(selection.path)]
    for cue in sfx_cues:
        args += ["-i", str(cue.asset_path)]

    next_input_idx = (4 if selection else 3) + len(sfx_cues)
    frame_intro_path = overlay_cfg.get("frame_intro_path") or ""
    frame_content_path = overlay_cfg.get("frame_content_path") or ""
    logo_path = overlay_cfg.get("logo_path") or ""
    hook_dur = float(voice["hook_duration"])
    cur_v = "0:v"

    # ── Frame: Mặc định phủ lúc Intro; nếu người dùng tùy biến bật body_frame_enabled thì phủ thêm frame_content cho phần thân ──
    frame_to_use = frame_intro_path or ("" if mode_has_override else frame_content_path)
    if frame_to_use and hook_dur > 0:
        tf_idx = next_input_idx
        next_input_idx += 1
        args += ["-loop", "1", "-t", f"{total_duration:.3f}", "-i", frame_to_use]
        filter_parts.append(
            f"[{cur_v}][{tf_idx}:v]overlay=0:0:shortest=1:enable='between(t,0,{hook_dur:.3f})'[v_tf]"
        )
        cur_v = "v_tf"

    if mode_has_override and overlay_cfg.get("body_frame_enabled") and frame_content_path:
        cf_idx = next_input_idx
        next_input_idx += 1
        args += ["-loop", "1", "-t", f"{total_duration:.3f}", "-i", frame_content_path]
        filter_parts.append(
            f"[{cur_v}][{cf_idx}:v]overlay=0:0:shortest=1:enable='gt(t,{hook_dur:.3f})'[v_cf]"
        )
        cur_v = "v_cf"

    if logo_path:
        logo_idx = next_input_idx
        next_input_idx += 1
        lx = int(overlay_cfg.get("logo_x", 50))
        ly = int(overlay_cfg.get("logo_y", 50))
        args += ["-loop", "1", "-t", f"{total_duration:.3f}", "-i", logo_path]
        filter_parts.append(f"[{cur_v}][{logo_idx}:v]overlay={lx}:{ly}:shortest=1[v_logo]")
        cur_v = "v_logo"

    # ── Vẽ Title / Hook text trên Frame Intro ──
    hook_text_raw = str(storyboard.get("hook") or "").strip()
    title_raw = str(storyboard.get("title_frame") or storyboard.get("title_tiktok") or "").strip()
    intro_title = resolve_intro_overlay_text(hook_text_raw or title_raw, timeline)
    if not intro_title:
        intro_title = hook_text_raw or title_raw

    # Chỉ vẽ title khi intro_title_enabled=True, có frame intro và hook_dur > 0
    if (
        overlay_cfg.get("intro_title_enabled", True)
        and intro_title
        and hook_dur > 0
        and (frame_intro_path or mode_has_override)
    ):
        font_name = overlay_cfg.get("text_font", "RobotoCondensed-Bold.ttf")
        font_path = os.path.join(PROJECT_ROOT, "assets", "font", font_name)
        if not os.path.isfile(font_path):
            font_path = os.path.join(PROJECT_ROOT, "assets", "font", "RobotoCondensed-Bold.ttf")
        if not os.path.isfile(font_path):
            font_path = os.path.join(PROJECT_ROOT, "assets", "font", "font.ttf")

        if os.path.isfile(font_path):
            safe_font_path = font_path.replace("\\", "/").replace(":", "\\:")
            font_size = int(overlay_cfg.get("text_size", 50))
            max_width_px = int(1080 * float(overlay_cfg.get("text_w", 0.75)))
            text_x_offset = int(overlay_cfg.get("text_x", 0))
            preferred_x = int((1080 - max_width_px) / 2) + text_x_offset
            preferred_y = int(1920 * float(overlay_cfg.get("text_y1", 0.73)))
            text_color = str(overlay_cfg.get("text_color") or "#ffffff").strip() or "#ffffff"
            stroke = int(overlay_cfg.get("text_stroke", 0))
            stroke_color = str(overlay_cfg.get("text_stroke_color") or "black").strip() or "black"
            text_align = str(overlay_cfg.get("text_align") or "center").strip().lower()

            clamp_to_safe_zone = (
                str(overlay_cfg.get("text_position_mode", "manual")).lower() != "manual"
            )

            safe_text = (
                str(intro_title)
                .replace("'", "")
                .replace(":", "\\:")
                .replace("%", "\\%")
                .strip()
            )

            layout = plan_text_layout(
                safe_text,
                font_size=font_size,
                preferred_x=preferred_x,
                preferred_y=preferred_y,
                max_width=max_width_px,
                clamp_to_safe_zone=clamp_to_safe_zone,
                allow_extra_lines=True,
            )

            text_y1_val = float(overlay_cfg.get("text_y1", 0.73))
            text_y2_val = float(overlay_cfg.get("text_y2", text_y1_val + 0.10))
            box_h = int(1920 * (text_y2_val - text_y1_val))
            if box_h > layout.height:
                start_y = preferred_y + (box_h - layout.height) // 2
            else:
                start_y = preferred_y

            print(
                f"   🧭 Title trên frame intro: '{safe_text[:50]}...' | "
                f"x={preferred_x}px y={start_y}px size={layout.font_size}px "
                f"color={text_color} stroke={stroke} | {len(layout.lines)} lines"
            )

            for i, line in enumerate(layout.lines):
                escaped_line = (
                    line.replace("\\", "\\\\")
                    .replace("'", "'\\''")
                    .replace(":", "\\:")
                    .replace("%", "\\%")
                )
                y_pos = start_y + (i * layout.line_spacing)
                stroke_part = f":bordercolor={stroke_color}:borderw={stroke}" if stroke > 0 else ":borderw=0"
                shadow_part = ":shadowcolor=black@0.6:shadowx=2:shadowy=2"
                if text_align == "left":
                    x_expr = str(preferred_x)
                elif text_align == "right":
                    x_expr = f"{preferred_x}+{max_width_px}-text_w"
                else:
                    x_expr = f"{preferred_x}+({max_width_px}-text_w)/2"
                draw_filter = (
                    f"drawtext=fontfile='{safe_font_path}':text='{escaped_line}':"
                    f"fontsize={layout.font_size}:fontcolor={text_color}{stroke_part}{shadow_part}:"
                    f"x='{x_expr}':y={y_pos}:"
                    f"enable='between(t,0,{hook_dur:.3f})'"
                )
                filter_parts.append(f"[{cur_v}]{draw_filter}[v_title{i}]")
                cur_v = f"v_title{i}"

    if subtitle_path:
        filter_parts.append(f"[{cur_v}]ass={_escape_ass_path(subtitle_path)}[vout]")
        video_map = "[vout]"
    else:
        video_map = f"[{cur_v}]" if cur_v != "0:v" else "0:v"

    args += [
        "-filter_complex", ";".join(filter_parts),
        "-map", video_map,
        "-map", f"[{audio_label}]",
        *FINAL_VIDEO_ARGS,
        *FINAL_AUDIO_ARGS,
        *CLEAN_METADATA_ARGS,
        output_path,
    ]
    print("   🎬 Đang ghép phụ đề, nhạc nền và xuất video hoàn chỉnh...", flush=True)
    _run_ffmpeg(args, what="dựng video hoàn chỉnh")

    try:
        os.unlink(concat_path)
    except OSError:
        pass

    source_name = str(source_doc.get("source_name") or "").strip()
    if source_name:
        try:
            apply_source_credit(output_path, source_name)
            print(f"   🏷️ Đã gắn nguồn: {source_name}", flush=True)
        except SourceCreditError as exc:
            raise ValueError(f"SOURCE_CREDIT_FAILED: {exc}") from exc

    # 7) VideoQA bắt buộc — ghi kết quả vào report trước, không đạt thì chặn.
    print("   🔎 Đang kiểm định chất lượng VideoQA...", flush=True)
    qa = run_video_qa(output_path, subtitle_ass_path=subtitle_path or "")
    report = {
        "output": out_name,
        "mode": "final",
        "timeline_source": "tts_real",
        "segment_count": len(segments),
        "voice": {
            "hook_duration": round(float(voice["hook_duration"]), 3),
            "script_duration": round(float(voice["script_duration"]), 3),
            "total_duration": round(total_duration, 3),
            "profile_id": resolve_voice_profile(id_tiktok, tone),
        },
        "bgm": (
            {
                "track_id": selection.track_id,
                "mood": selection.mood,
                "energy": selection.energy,
                "license_status": selection.license_status,
                "bed_lufs": selection.bed_lufs,
            }
            if selection
            else None
        ),
        "subtitle": {"engine": subtitle_engine, "path": os.path.basename(subtitle_path) if subtitle_path else None},
        "sfx_count": len(sfx_cues),
        "warnings": warnings,
        "probe": probe_video(output_path),
        "video_qa": qa.to_dict(),
    }
    _atomic_write_report(os.path.join(directory, "final_report.json"), report)
    if not qa.passed:
        raise ValueError("QA_FAILED: " + ",".join(qa.blocking_errors))
    return {"report": report, "output_path": output_path}


def _run_ffmpeg(args: list[str], *, what: str) -> None:
    binary = os.getenv("FFMPEG_BINARY", "ffmpeg")
    timeout_sec = int(os.getenv("FFMPEG_FINAL_TIMEOUT_SECONDS", "240"))
    try:
        result = subprocess.run(
            [binary, "-y", *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"FFmpeg quá thời gian ({timeout_sec}s) khi {what}") from exc
    if result.returncode != 0:
        tail = "\n".join(result.stderr.strip().splitlines()[-8:])
        raise RuntimeError(f"FFmpeg lỗi khi {what}: {tail}")


def _atomic_write_report(path: str, payload: dict[str, Any]) -> None:
    import tempfile

    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False, suffix=".tmp")
    try:
        with handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(handle.name, path)
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise
