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
