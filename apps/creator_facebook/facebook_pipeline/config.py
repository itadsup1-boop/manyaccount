"""Shared config, asset/media helpers, logo detection, and text layout for Facebook pipeline."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parents[3])
APP_DIR = str(Path(__file__).resolve().parents[1])
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from shared.core.ffmpeg_utils import ffprobe_command, resolve_ffmpeg_binary  # noqa: E402
from shared.core.quality_log import append_quality_event  # noqa: E402
from shared.core.video.edit_mode_config import (  # noqa: E402
    TEXT_AND_SUB_KEYS,
    resolve_effective_edit_mode,
)

FFMPEG_BINARY = resolve_ffmpeg_binary()
TEMP_DIR = os.path.join(APP_DIR, "temp")


def read_env(key: str, default: str = "") -> str:
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip()
    return default


VOICE_PROFILE_ID = read_env("VOICEBOX_PROFILE_ID", "3fb3db24-b0af-4db4-b75f-b897f0431843")
GDRIVE_FOLDER_ID = read_env(
    "DRIVE_FOLDER_ID", read_env("GDRIVE_FOLDER_ID", "1VgkkbUJ82kxzWXJH8cfn7UFMMFBKQkzS")
)
LOGO_PATH = os.path.join(PROJECT_ROOT, "assets", "logo.png")
FRAME_PATH = os.path.join(PROJECT_ROOT, "assets", "frame.png")
FACEBOOK_DEFAULT_TARGET_CHANNEL = "Adsupnews"
# Social source videos keep their original visual treatment. Karaoke captions
# are reserved for the article pipeline, which uses article_ffmpeg.py.
FACEBOOK_KARAOKE_SUBTITLES_ENABLED = False
QUALITY_LOG_PATH = os.path.join(PROJECT_ROOT, "data", "quality_log.jsonl")


def detect_source_logo_regions(
    source_video: str,
    source: dict | None = None,
) -> list[tuple[int, int, int, int]]:
    """Phát hiện vùng logo góc trên-phải rộng ngang (≤44% ngang × 25% dọc = x:604..1080, y:0..480)."""
    is_vnego = (
        str((source or {}).get("source_type") or "").strip().lower() == "vnego"
        and str((source or {}).get("source_portal") or "vnego").strip().lower() == "vnego"
    )
    regions: list[tuple[int, int, int, int]] = []
    try:
        from shared.modules.logo_detector import detect_logo_regions

        regions = detect_logo_regions(
            source_video,
            corner_frac_w=0.44,
            corner_frac_h=0.25,
            allowed_corners=("top_right",),
        )
    except Exception as exc:
        print(f"   ⚠️ Logo detection lỗi: {exc}")

    if is_vnego:
        if regions:
            x, y, w, h = regions[0]
            nx = min(x, 604)
            nx1 = 1080
            ny = max(0, min(y, 200))
            ny1 = min(480, max(y + h, ny + 210))
            regions = [(nx, ny, nx1 - nx, ny1 - ny)]
        else:
            regions = [(604, 180, 476, 240)]

    if regions:
        print(f"   🔍 Phát hiện {len(regions)} vùng logo góc trên-phải (≤44% ngang × 25% dọc) → blur {regions}")
    return regions


def build_logo_blur_chain(pre_label: str, regions: list) -> list[str]:
    """Generate filter_complex lines to blur detected logo regions."""
    parts = []
    prev = pre_label
    for idx, (x, y, w, h) in enumerate(regions):
        out = "[bg]" if idx == len(regions) - 1 else f"[lb{idx}]"
        parts.append(f"{prev}split=2[lbbg{idx}][lbfg{idx}]")
        parts.append(f"[lbfg{idx}]crop={w}:{h}:{x}:{y},avgblur=15[lbb{idx}]")
        parts.append(f"[lbbg{idx}][lbb{idx}]overlay={x}:{y}{out}")
        prev = out
    return parts


def append_fb_quality_log(
    pipeline: str,
    source_name: str,
    quality_score: int,
    status: str,
    reason: str = "",
    **metadata,
) -> None:
    try:
        append_quality_event(
            pipeline,
            source_name,
            quality_score,
            status,
            reason,
            log_path=QUALITY_LOG_PATH,
            **metadata,
        )
    except Exception:
        pass


def get_source_target_channel(source: dict) -> str:
    value = str(source.get("id_tiktok") or "").strip()
    return value or FACEBOOK_DEFAULT_TARGET_CHANNEL


def load_channel_text_config(channel_id: str) -> dict:
    clean_id = str(channel_id or "").strip()
    if not clean_id:
        return {}
    config_path = os.path.join(PROJECT_ROOT, "assets", "channels", clean_id, "config.json")
    try:
        with open(config_path, "r", encoding="utf-8") as config_file:
            data = json.load(config_file)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def resolve_channel_edit_mode(source: dict | None, channel_id: str) -> dict:
    """Resolve effective edit mode & per-mode overrides for a Facebook/VNE-GO/Telegram item."""
    raw_cfg = load_channel_text_config(channel_id)
    src = source or {}
    requested = str(src.get("edit_mode") or "").strip()
    source_type = str(src.get("source_type") or "").strip().lower()
    is_tele = bool(src.get("is_telegram_bot"))

    source_modes = raw_cfg.get("source_edit_modes") if isinstance(raw_cfg.get("source_edit_modes"), dict) else {}
    tool_modes = raw_cfg.get("tool_edit_modes") if isinstance(raw_cfg.get("tool_edit_modes"), dict) else {}

    if not is_tele:
        sid = src.get("id")
        if source_type == "vnego":
            vnego_override = str(tool_modes.get("vnego") or "").strip()
            if vnego_override:
                requested = vnego_override
        elif source_type == "page":
            per_src = str(source_modes.get(f"facebook_page:{sid}") or "").strip() if sid not in (None, "") else ""
            per_tool = str(tool_modes.get("facebook_page") or "").strip()
            ch_default = str(raw_cfg.get("default_edit_mode") or "").strip()
            if per_src:
                requested = per_src
            elif per_tool:
                requested = per_tool
            elif requested == "full_ai_voiceover" and ch_default and ch_default not in ("full_ai_voiceover", "article_news"):
                requested = ch_default
        elif source_type == "group":
            per_src = str(source_modes.get(f"facebook_group:{sid}") or "").strip() if sid not in (None, "") else ""
            per_tool = str(tool_modes.get("facebook_group") or "").strip()
            if per_src:
                requested = per_src
            elif not requested and per_tool:
                requested = per_tool
        elif source_type == "youtube":
            per_src = str(source_modes.get(f"youtube:{sid}") or "").strip() if sid not in (None, "") else ""
            per_tool = str(tool_modes.get("youtube") or "").strip()
            if per_src:
                requested = per_src
            elif requested and requested.lower() != "auto":
                pass
            elif per_tool:
                requested = per_tool
            else:
                requested = "hook_then_original"

    return resolve_effective_edit_mode(
        channel_id,
        requested,
        raw_config=raw_cfg,
        project_root=PROJECT_ROOT,
    )


def resolve_text_settings(source: dict, channel_id: str, edit_mode: str = "") -> dict:
    merged = dict(load_channel_text_config(channel_id))
    mode_key = str(edit_mode or (source or {}).get("edit_mode") or "").strip()
    mode_cfg = (
        resolve_effective_edit_mode(
            channel_id,
            mode_key,
            raw_config=merged,
            project_root=PROJECT_ROOT,
        )
        if mode_key
        else resolve_channel_edit_mode(source, channel_id)
    )
    if mode_cfg.get("has_override") or mode_cfg.get("is_custom"):
        for key in TEXT_AND_SUB_KEYS:
            if key in mode_cfg and mode_cfg[key] is not None:
                merged[key] = mode_cfg[key]
    for key, value in (source or {}).items():
        if key.startswith("text_") and value not in (None, ""):
            merged[key] = value
    return merged


def resolve_title_layout_box(text_cfg: dict) -> tuple[int, int]:
    try:
        width_ratio = float(text_cfg.get("text_w", 0.75))
    except (TypeError, ValueError):
        width_ratio = 0.75
    width_ratio = max(0.25, min(0.98, width_ratio))
    max_width = max(270, min(1060, int(round(1080 * width_ratio))))
    try:
        x_offset = int(round(float(text_cfg.get("text_x", 0) or 0)))
    except (TypeError, ValueError):
        x_offset = 0
    centered_left = int(round((1080 - max_width) / 2))
    abs_x = max(0, min(1080 - max_width, centered_left + x_offset))
    return max_width, abs_x


def download_asset_safe(folder: str, filename: str) -> str | None:
    if not filename or filename == "-- Trống --":
        return None
    if os.path.isabs(filename):
        return filename if os.path.exists(filename) else None
    local_dir = os.path.join(PROJECT_ROOT, "assets", folder)
    os.makedirs(local_dir, exist_ok=True)
    local_path = os.path.join(local_dir, filename)
    if not os.path.exists(local_path):
        print(f"      📥 Đang tải {filename} từ Supabase Storage...")
        from shared.services.supabase_api import SupabaseAPI

        SupabaseAPI.download_asset("assets", folder, local_dir, filename)
    return local_path if os.path.exists(local_path) else None


def get_media_duration(file_path: str) -> float:
    try:
        result = subprocess.run(
            ffprobe_command("-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", file_path),
            capture_output=True,
            text=True,
            timeout=10,
        )
        return float(result.stdout.strip())
    except Exception:
        return 0.0


def is_horizontal_video(file_path: str) -> bool:
    try:
        result = subprocess.run(
            ffprobe_command(
                "-v", "quiet", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", file_path,
            ),
            capture_output=True,
            text=True,
            timeout=10,
        )
        w, h = map(int, result.stdout.strip().split("x"))
        return w > h
    except Exception:
        return False


def resolve_tone_voice_id(target_tiktok_id: str, tone: str) -> str:
    voice_config: dict = {}
    settings_path = os.path.join(APP_DIR, "data", "global_voice_settings.json")
    if os.path.exists(settings_path):
        try:
            with open(settings_path, "r", encoding="utf-8") as fs:
                voice_config = json.load(fs)
        except Exception:
            pass

    channel_dir = os.path.join(PROJECT_ROOT, "assets", "channels", target_tiktok_id)
    channel_voice_path = os.path.join(channel_dir, "voice_config.json")
    try:
        if os.path.exists(channel_voice_path):
            with open(channel_voice_path, "r", encoding="utf-8") as fs:
                channel_voice_config = json.load(fs)
            if isinstance(channel_voice_config, dict):
                voice_config.update(channel_voice_config)
    except Exception as exc:
        print(f"      ⚠️ Không đọc được cấu hình voice kênh: {exc}")

    return voice_config.get(tone) or voice_config.get("Trung tính") or VOICE_PROFILE_ID
