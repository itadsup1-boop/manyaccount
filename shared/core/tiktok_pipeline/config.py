"""Configuration, paths, channel bundle resolution, and text helpers for TikTok worker."""

from __future__ import annotations

import json
import os
import re
import sys

SHARED_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORKSPACE_ROOT = os.path.dirname(SHARED_DIR)
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
if SHARED_DIR not in sys.path:
    sys.path.insert(0, SHARED_DIR)
PROJECT_ROOT = SHARED_DIR

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(WORKSPACE_ROOT, ".env"), override=False)
except Exception:
    pass

TEMP_VOICE_DIR = os.path.join(PROJECT_ROOT, "assets", "temp_voice")
FRAME_DIR = os.path.join(PROJECT_ROOT, "assets", "frame")
LOGO_DIR = os.path.join(PROJECT_ROOT, "assets", "logo")
FONT_DIR = os.path.join(PROJECT_ROOT, "assets", "font")
CREDENTIALS_FILE = os.path.join(PROJECT_ROOT, "config", "credentials.json")

for _dir in (TEMP_VOICE_DIR, FRAME_DIR, LOGO_DIR, FONT_DIR):
    if not os.path.exists(_dir):
        os.makedirs(_dir, exist_ok=True)

from services.supabase_api import SupabaseAPI  # noqa: E402
from shared.core.video.edit_mode_config import (  # noqa: E402
    load_channel_config_raw,
    resolve_effective_edit_mode,
)


def resolve_tiktok_studio_edit_mode(
    target_tid: str,
    render_settings: dict | None = None,
) -> dict:
    """Resolve effective Studio edit mode overrides for a TikTok Matrix channel."""
    clean_id = str(target_tid or "").replace("@", "").strip()
    raw_cfg = load_channel_config_raw(clean_id, project_root=WORKSPACE_ROOT)
    rs = render_settings if isinstance(render_settings, dict) else {}
    tool_modes = raw_cfg.get("tool_edit_modes") if isinstance(raw_cfg.get("tool_edit_modes"), dict) else {}
    explicit_studio_mode = str(rs.get("studio_edit_mode") or "").strip()
    raw_tt_mode = str(rs.get("edit_mode") or "").strip()
    per_tool = str(tool_modes.get("tiktok") or "").strip()
    ch_default = str(raw_cfg.get("default_edit_mode") or "").strip()

    if explicit_studio_mode:
        requested = explicit_studio_mode
    elif per_tool:
        requested = per_tool
    elif raw_tt_mode == "Frame Intro + Gốc (Giống FB)":
        requested = "hook_then_original"
    elif ch_default and ch_default != "article_news":
        requested = ch_default
    else:
        requested = "full_ai_voiceover"

    return resolve_effective_edit_mode(
        clean_id,
        requested,
        raw_config=raw_cfg,
        project_root=WORKSPACE_ROOT,
    )


def apply_studio_edit_mode_to_tiktok_render_settings(
    target_tid: str,
    render_settings: dict | None,
) -> tuple[dict, dict]:
    """Overlay Studio per-mode overrides onto TikTok Matrix ``render_settings``."""
    merged = dict(render_settings or {})
    mode_cfg = resolve_tiktok_studio_edit_mode(target_tid, merged)
    is_customized = bool(mode_cfg.get("has_override") or mode_cfg.get("is_custom"))
    if not is_customized:
        return merged, mode_cfg

    merged["edit_mode"] = (
        "Frame Intro + Gốc (Giống FB)"
        if mode_cfg.get("body_audio") == "original"
        else "Có Frame Full (Tiktok)"
    )
    merged["remove_source_watermark"] = bool(mode_cfg.get("delogo_enabled", False))

    text_overlay = dict(merged.get("text_overlay_settings") or {})
    text_content = dict(merged.get("text_content_settings") or {})
    if mode_cfg.get("text_font"):
        text_overlay["font_filename"] = str(mode_cfg["text_font"])
        text_content["font_filename"] = str(mode_cfg["text_font"])
    if mode_cfg.get("text_size") is not None:
        text_overlay["font_size"] = int(mode_cfg["text_size"])
        text_content["font_size"] = int(mode_cfg["text_size"])
    if mode_cfg.get("text_color"):
        text_overlay["text_color"] = str(mode_cfg["text_color"])
        text_content["text_color"] = str(mode_cfg["text_color"])
    if mode_cfg.get("text_stroke") is not None:
        text_overlay["stroke_width"] = int(mode_cfg["text_stroke"])
        text_content["stroke_width"] = int(mode_cfg["text_stroke"])
    if mode_cfg.get("text_stroke_color"):
        text_overlay["stroke_color"] = str(mode_cfg["text_stroke_color"])
        text_content["stroke_color"] = str(mode_cfg["text_stroke_color"])
    if mode_cfg.get("text_align"):
        text_overlay["text_align"] = str(mode_cfg["text_align"])
        text_content["text_align"] = str(mode_cfg["text_align"])
    if mode_cfg.get("text_w") is not None:
        text_overlay["box_width_percentage"] = float(mode_cfg["text_w"])
        text_content["box_width_percentage"] = float(mode_cfg["text_w"])
    if mode_cfg.get("text_x") is not None:
        text_overlay["box_x_offset"] = int(mode_cfg["text_x"])
        text_content["box_x_offset"] = int(mode_cfg["text_x"])
    if mode_cfg.get("text_y1") is not None:
        text_overlay["box_y_start"] = float(mode_cfg["text_y1"])
    if mode_cfg.get("text_y_content") is not None and float(mode_cfg["text_y_content"] or 0) > 0:
        text_content["box_y_start"] = float(mode_cfg["text_y_content"])
    elif mode_cfg.get("text_y1") is not None:
        text_content["box_y_start"] = min(0.90, float(mode_cfg["text_y1"]) + 0.11)
    if mode_cfg.get("text_position_mode"):
        text_overlay["position_mode"] = str(mode_cfg["text_position_mode"])
        text_content["position_mode"] = str(mode_cfg["text_position_mode"])
    merged["text_overlay_settings"] = text_overlay
    merged["text_content_settings"] = text_content

    sub_settings = dict(merged.get("subtitle_settings") or {})
    if mode_cfg.get("sub_font_size") is not None:
        sub_settings["font_size"] = int(mode_cfg["sub_font_size"])
    if mode_cfg.get("sub_margin_v") is not None:
        sub_settings["margin_v"] = int(mode_cfg["sub_margin_v"])
    if mode_cfg.get("sub_margin_l") is not None:
        sub_settings["margin_l"] = int(mode_cfg["sub_margin_l"])
    if mode_cfg.get("sub_margin_r") is not None:
        sub_settings["margin_r"] = int(mode_cfg["sub_margin_r"])
    if mode_cfg.get("sub_color"):
        sub_settings["hex_color"] = str(mode_cfg["sub_color"])
    if mode_cfg.get("sub_highlight_color"):
        sub_settings["highlight_color"] = str(mode_cfg["sub_highlight_color"])
    if mode_cfg.get("sub_stroke") is not None:
        sub_settings["outline"] = int(mode_cfg["sub_stroke"])
    if mode_cfg.get("sub_stroke_color"):
        sub_settings["outline_color"] = str(mode_cfg["sub_stroke_color"])
    if mode_cfg.get("sub_align"):
        sub_settings["text_align"] = str(mode_cfg["sub_align"])
    if mode_cfg.get("text_position_mode"):
        sub_settings["position_mode"] = str(mode_cfg["text_position_mode"])
    merged["subtitle_settings"] = sub_settings
    merged["_studio_edit_mode"] = mode_cfg
    return merged, mode_cfg


def is_valid_vietnamese(text: str) -> bool:
    if not text:
        return False
    vn_chars_pattern = re.compile(
        r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
        re.IGNORECASE,
    )
    return bool(vn_chars_pattern.search(text))


def load_credentials() -> dict:
    if not os.path.exists(CREDENTIALS_FILE):
        return {}
    try:
        with open(CREDENTIALS_FILE, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def resolve_rerouted_channel_bundle(
    target_tid: str,
    fallback_render_settings: dict,
    fallback_voice_id: str,
    account_cache: dict,
) -> dict:
    """Resolve frame paths, text layout, and voice_id when a TikTok video is auto-rerouted."""
    channel_dir = os.path.join(WORKSPACE_ROOT, "assets", "channels", target_tid)
    cfg_path = os.path.join(channel_dir, "config.json")
    ch_cfg = {}
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                ch_cfg = json.load(fh) or {}
        except Exception:
            ch_cfg = {}

    if target_tid not in account_cache:
        try:
            account_cache[target_tid] = SupabaseAPI.get_account_by_id(target_tid) or {}
        except Exception:
            account_cache[target_tid] = {}
    supa_acc = account_cache.get(target_tid) or {}
    voice_id = str(supa_acc.get("voice_id") or "").strip() or fallback_voice_id

    title_frame = None
    content_frame = None
    title_logo = None
    content_logo = None

    if ch_cfg.get("has_frame_intro", True) and not ch_cfg.get("frame_intro_disabled", False):
        cand_intro = os.path.join(channel_dir, "frame_intro.png")
        if os.path.exists(cand_intro):
            title_frame = cand_intro
        else:
            fname = str(ch_cfg.get("frame_intro_name") or "").strip()
            if fname and os.path.exists(os.path.join(FRAME_DIR, fname)):
                title_frame = os.path.join(FRAME_DIR, fname)

    if ch_cfg.get("has_frame_content", False) and not ch_cfg.get("frame_content_disabled", False):
        cand_content = os.path.join(channel_dir, "frame_content.png")
        if os.path.exists(cand_content):
            content_frame = cand_content
        else:
            cname = str(ch_cfg.get("frame_content_name") or "").strip()
            if cname and os.path.exists(os.path.join(FRAME_DIR, cname)):
                content_frame = os.path.join(FRAME_DIR, cname)

    if ch_cfg.get("has_logo", False):
        cand_logo = os.path.join(channel_dir, "logo.png")
        if os.path.exists(cand_logo):
            title_logo = cand_logo
            content_logo = cand_logo

    font_name = str(ch_cfg.get("text_font") or "RobotoCondensed-Bold.ttf").strip()
    base_text = {
        "font_filename": font_name,
        "font_size": int(ch_cfg.get("text_size", 52) or 52),
        "text_color": str(ch_cfg.get("text_color") or "#FFFFFF"),
        "stroke_width": int(ch_cfg.get("text_stroke", 0) or 0),
        "box_width_percentage": float(ch_cfg.get("text_w", 0.75) or 0.75),
        "box_x_offset": int(ch_cfg.get("text_x", 0) or 0),
        "position_mode": str(ch_cfg.get("text_position_mode") or "manual"),
    }
    target_render_settings = dict(fallback_render_settings or {})
    target_render_settings["text_overlay_settings"] = {
        **base_text,
        "box_y_start": float(ch_cfg.get("text_y1", 0.68) or 0.68),
    }
    target_render_settings["text_content_settings"] = {
        **base_text,
        "box_y_start": float(ch_cfg.get("text_y_content", ch_cfg.get("text_y1", 0.70)) or 0.70),
    }
    target_render_settings["assets"] = {
        "title_frame_filename": os.path.basename(title_frame) if title_frame else "",
        "content_frame_filename": os.path.basename(content_frame) if content_frame else "",
        "title_logo_filename": os.path.basename(title_logo) if title_logo else "",
        "content_logo_filename": os.path.basename(content_logo) if content_logo else "",
    }
    return {
        "render_settings": target_render_settings,
        "voice_id": voice_id,
        "title_frame_path": title_frame,
        "content_frame_path": content_frame,
        "title_logo_path": title_logo,
        "content_logo_path": content_logo,
    }


def resolve_tone_voice_id(target_tid: str, tone: str, fallback_voice_id: str) -> str:
    """Resolve tone-specific voice ID from global and per-channel JSON configs."""
    selected_voice_id = fallback_voice_id
    voice_config: dict = {}
    settings_paths = [
        os.path.join(WORKSPACE_ROOT, "apps", "creator_facebook", "data", "global_voice_settings.json"),
        os.path.join(WORKSPACE_ROOT, "assets", "channels", target_tid, "voice_config.json"),
    ]
    for settings_path in settings_paths:
        if not os.path.exists(settings_path):
            continue
        try:
            with open(settings_path, "r", encoding="utf-8") as fs:
                loaded_voice_config = json.load(fs)
            if isinstance(loaded_voice_config, dict):
                voice_config.update(loaded_voice_config)
        except Exception:
            pass

    tone_id = str(voice_config.get(tone, "")).strip()
    neutral_id = str(voice_config.get("Trung tính", "")).strip()
    if tone_id:
        selected_voice_id = tone_id
    elif neutral_id:
        selected_voice_id = neutral_id
    return selected_voice_id
