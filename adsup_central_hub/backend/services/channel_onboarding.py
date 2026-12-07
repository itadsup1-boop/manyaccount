"""Unified multi-source channel onboarding & registry service.

Allows operators to register a new channel once on a single screen with full
editorial, voice, visual, and auto-routing parameters, and simultaneously
provision it into any combination of the 4 production sources:
- TikTok Matrix Bot (`accounts` + `channels[]`)
- Facebook News (`facebook_sources` & `facebook_group_sources`)
- Article News (`article_sources`)
- News Videos / VNE-GO / DT360 / Tuoi Tre Video (`vnego_config.json`)

After registration, operators can open any individual source tab to fine-tune
source-specific details as usual.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import tempfile
import threading
from typing import Any

from shared.core.channels.router import get_effective_channel_rules
from apps.creator_vnego.config import (
    ALL_NEWS_SOURCES,
    ALL_VNEGO_CATEGORIES,
    ROUTING_RULES_PATH,
    get_all_target_channels,
    load_custom_routing_rules,
    load_vnego_config,
    save_vnego_config,
)
from adsup_central_hub.backend.core.deps import (
    DEFAULT_CONTENT_PROFILE,
    merge_content_profiles,
    save_tiktok_content_profile,
)
from shared.core.editorial.channel_editorial import (
    EDITORIAL_CONFIG_PATH,
    load_channel_editorials,
)

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

DEFAULT_VOICE_CONFIG: dict[str, str] = {
    "Tích cực": "4b20075c-323d-4534-9875-87bc3bf8d85e",
    "Trung tính": "4b20075c-323d-4534-9875-87bc3bf8d85e",
    "Cảnh báo": "4b20075c-323d-4534-9875-87bc3bf8d85e",
    "Đồng cảm": "4b20075c-323d-4534-9875-87bc3bf8d85e",
}

DEFAULT_VISUAL_CONFIG: dict[str, Any] = {
    "text_y1": 0.70,
    "text_y2": 0.82,
    "text_w": 0.72,
    "text_x": 0.0,
    "text_size": 56,
    "text_color": "#ffffff",
    "text_stroke": 0,
    "text_stroke_color": "#000000",
    "text_align": "center",
    "text_font": "RobotoCondensed-Bold.ttf",
    "text_position_mode": "manual",
    "text_y_content": 0.82,
    "sub_margin_v": 150,
    "sub_font_size": 60,
    "sub_color": "#FFFFFF",
    "sub_margin_l": 120,
    "sub_margin_r": 120,
    "sub_highlight_color": "#ffd54a",
    "sub_stroke": 2,
    "sub_stroke_color": "#000000",
    "sub_align": "center",
    "voice_speed": 1.03,
    "frame_intro_name": "frame_intro.png",
    "frame_content_name": "frame_content.png",
    "frame_content_disabled": False,
    "logo_name": "logo.png",
    "logo_disabled": True,
}

CHANNEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


def sanitize_channel_id(raw: str) -> str:
    cleaned = str(raw or "").strip().lstrip("@")
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned


def _atomic_write_json(path: str, payload: Any, *, indent: int = 2) -> None:
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".ch_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=indent)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _parse_list_field(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        parts = re.split(r"[,;\n]+", value)
        return [p.strip() for p in parts if p.strip()]
    return []


def _parse_url_lines(value: Any) -> list[str]:
    if isinstance(value, list):
        raw_items = [str(v).strip() for v in value]
    elif isinstance(value, str):
        raw_items = [line.strip() for line in value.splitlines()]
    else:
        raw_items = []
    seen: set[str] = set()
    urls: list[str] = []
    for item in raw_items:
        if not item:
            continue
        if item not in seen:
            seen.add(item)
            urls.append(item)
    return urls


def _is_facebook_group_url(url: str) -> bool:
    return bool(re.search(r"(?:facebook\.com|fb\.com)/groups/", str(url or ""), re.IGNORECASE))


def _derive_fb_source_name(url: str, index: int) -> str:
    group_match = re.search(r"(?:facebook\.com|fb\.com)/groups/([^/?#]+)", url, re.IGNORECASE)
    if group_match:
        return group_match.group(1)
    page_match = re.search(r"(?:facebook\.com|fb\.com)/([^/?#]+)", url, re.IGNORECASE)
    if page_match:
        return page_match.group(1)
    return f"Nguồn #{index + 1}"


def _decode_data_url_png(data_url: str) -> bytes | None:
    raw = str(data_url or "").strip()
    if not raw:
        return None
    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        blob = base64.b64decode(raw, validate=False)
        return blob if blob else None
    except Exception:
        return None


def _list_asset_files(root: str, exts: tuple[str, ...]) -> list[str]:
    found: set[str] = set()
    if os.path.isdir(root):
        try:
            for name in os.listdir(root):
                if name.lower().endswith(exts) and os.path.isfile(os.path.join(root, name)):
                    found.add(name)
        except Exception:
            pass
    return sorted(found)


def _find_library_asset_path(filename: str, kind: str, project_root: str) -> str | None:
    safe_name = os.path.basename(str(filename or "").strip())
    if not safe_name:
        return None
    sub = "frame" if kind == "frame" else "logo"
    candidates = [
        os.path.join(project_root, "assets", sub, safe_name),
        os.path.join(project_root, "shared", "assets", sub, safe_name),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def _build_tiktok_render_settings(
    visual: dict[str, Any],
    *,
    title_frame_filename: str,
    content_frame_filename: str,
    logo_filename: str,
) -> dict[str, Any]:
    """Build exact render_settings schema matching TikTok UI (`contentProfiles.ts`)."""
    font_file = str(visual.get("text_font") or "RobotoCondensed-Bold.ttf")
    text_color = str(visual.get("text_color") or "#ffffff")
    stroke_color = str(visual.get("text_stroke_color") or "#000000")
    text_align = str(visual.get("text_align") or "center")
    text_size = int(visual.get("text_size", 56) or 56)
    stroke_width = int(visual.get("text_stroke", 0) or 0)
    box_y_start = float(visual.get("text_y1", 0.70) or 0.70)
    box_y_end = float(visual.get("text_y2", 0.82) or 0.82)
    box_w = float(visual.get("text_w", 0.72) or 0.72)
    box_x = float(visual.get("text_x", 0.0) or 0.0)
    y_content = float(visual.get("text_y_content", 0.82) or 0.82)

    return {
        "edit_mode": "Có Frame Full (Tiktok)",
        "title_settings": {
            "source_start": 2.0,
            "source_end": 5.0,
            "zoom_factor": 1.0,
            "manual_x_offset": 0,
            "manual_y_offset": 100,
        },
        "content_settings": {
            "source_start": 10.0,
            "source_end": "auto",
            "zoom_factor": 1.05,
            "manual_x_offset": 0,
            "manual_y_offset": -11,
        },
        "text_overlay_settings": {
            "text_color": text_color,
            "stroke_width": stroke_width,
            "stroke_color": stroke_color,
            "text_align": text_align,
            "font_size": text_size,
            "box_y_start": box_y_start,
            "box_y_end": box_y_end,
            "box_width_percentage": box_w,
            "box_x_offset": box_x,
            "position_mode": "manual",
            "font_filename": font_file,
        },
        "text_content_settings": {
            "text_color": text_color,
            "stroke_width": 0,
            "stroke_color": stroke_color,
            "text_align": text_align,
            "font_size": max(32, text_size - 8),
            "box_y_start": y_content,
            "box_y_end": min(0.95, round(y_content + 0.10, 4)),
            "box_width_percentage": box_w,
            "box_x_offset": box_x,
            "position_mode": "manual",
            "font_filename": font_file,
        },
        "subtitle_settings": {
            "enabled": False,
            "margin_v": int(visual.get("sub_margin_v", 150) or 150),
            "font_size": int(visual.get("sub_font_size", 60) or 60),
            "margin_l": int(visual.get("sub_margin_l", 120) or 120),
            "margin_r": int(visual.get("sub_margin_r", 120) or 120),
            "hex_color": str(visual.get("sub_color") or "#FFFFFF"),
            "highlight_color": str(visual.get("sub_highlight_color") or "#ffd54a"),
            "max_words": 7,
            "adaptive_long_caption": False,
            "position_mode": "manual",
        },
        "assets": {
            "title_frame_filename": title_frame_filename,
            "content_frame_filename": content_frame_filename,
            "title_logo_filename": logo_filename,
            "content_logo_filename": logo_filename,
            "title_logo_width_percentage": 0.14,
            "title_logo_x": "main_w-overlay_w-30",
            "title_logo_y": "30",
            "content_logo_width_percentage": 0.14,
            "content_logo_x": "main_w-overlay_w-30",
            "content_logo_y": "30",
        },
    }


def _strip_missing_column_and_retry(
    supabase_client,
    table_name: str,
    action: str,
    payload: dict[str, Any],
    *,
    match_col: str = "id",
    match_val: Any = None,
):
    current = dict(payload)
    for _ in range(8):
        try:
            if action == "insert":
                return supabase_client.table(table_name).insert(current).execute()
            return (
                supabase_client.table(table_name)
                .update(current)
                .eq(match_col, match_val)
                .execute()
            )
        except Exception as err:
            msg = str(err)
            m = re.search(r"Could not find the '([^']+)' column", msg)
            if not m:
                m = re.search(r'column "([^"]+)" of relation', msg)
            if m and m.group(1) in current:
                current.pop(m.group(1), None)
                continue
            raise
    if action == "insert":
        return supabase_client.table(table_name).insert(current).execute()
    return (
        supabase_client.table(table_name)
        .update(current)
        .eq(match_col, match_val)
        .execute()
    )


def get_onboarding_options(
    supabase_client=None,
    *,
    project_root: str = PROJECT_ROOT,
    owner_username: str | None = None,
    is_admin: bool = True,
    allowed_channels: set[str] | None = None,
) -> dict[str, Any]:
    """Return frames, fonts, existing channel presets, and defaults for the onboarding UI.

    When `is_admin` is False (external customer):
    - Admin's initial frames, logos, existing channels, presets, and Voicebox IDs are NOT returned.
    - Only the customer's own private library (`assets/users/<username>/frame|logo`) and
      the customer's own channels are exposed.
    """
    if is_admin:
        frames = sorted(
            set(
                _list_asset_files(os.path.join(project_root, "assets", "frame"), (".png", ".jpg", ".jpeg", ".webp"))
                + _list_asset_files(os.path.join(project_root, "shared", "assets", "frame"), (".png", ".jpg", ".jpeg", ".webp"))
            )
        )
        logos = sorted(
            set(
                _list_asset_files(os.path.join(project_root, "assets", "logo"), (".png", ".webp"))
                + _list_asset_files(os.path.join(project_root, "shared", "assets", "logo"), (".png", ".webp"))
            )
        )
    else:
        clean_owner = re.sub(r"[^a-z0-9._-]", "", str(owner_username or "").strip().lower())
        user_frame_dir = os.path.join(project_root, "assets", "users", clean_owner, "frame") if clean_owner else ""
        user_logo_dir = os.path.join(project_root, "assets", "users", clean_owner, "logo") if clean_owner else ""
        frames = _list_asset_files(user_frame_dir, (".png", ".jpg", ".jpeg", ".webp")) if user_frame_dir else []
        logos = _list_asset_files(user_logo_dir, (".png", ".webp")) if user_logo_dir else []

    fonts = sorted(
        set(
            _list_asset_files(os.path.join(project_root, "assets", "font"), (".ttf", ".otf"))
            + _list_asset_files(os.path.join(project_root, "shared", "assets", "font"), (".ttf", ".otf"))
        )
    )

    editorials = load_channel_editorials()
    rules = get_effective_channel_rules()
    all_channels = list(get_all_target_channels()) if is_admin else []
    seen = set(all_channels)

    accounts_by_id: dict[str, dict[str, Any]] = {}
    if supabase_client:
        try:
            rows = supabase_client.table("accounts").select("*").execute().data or []
            for row in rows:
                tid = str(row.get("tiktok_id") or "").strip()
                if tid:
                    accounts_by_id[tid] = row
                    if tid not in seen:
                        all_channels.append(tid)
                        seen.add(tid)
        except Exception:
            pass

    if not is_admin:
        norm_allowed = {
            str(ch or "").strip().lstrip("@").lower()
            for ch in (allowed_channels or set())
            if str(ch or "").strip()
        }
        filtered = [ch for ch in all_channels if ch.strip().lstrip("@").lower() in norm_allowed]
        existing_norms = {ch.strip().lstrip("@").lower() for ch in filtered}
        for raw_ch in sorted(allowed_channels or set()):
            clean_ch = str(raw_ch or "").strip().lstrip("@")
            if clean_ch and clean_ch.lower() not in existing_norms:
                filtered.append(clean_ch)
                existing_norms.add(clean_ch.lower())
        all_channels = filtered

    empty_voice_config = {"Tích cực": "", "Trung tính": "", "Cảnh báo": "", "Đồng cảm": ""}

    presets: dict[str, dict[str, Any]] = {}
    for ch_id in all_channels:
        ch_dir = os.path.join(project_root, "assets", "channels", ch_id)
        cfg_file = os.path.join(ch_dir, "config.json")
        voice_file = os.path.join(ch_dir, "voice_config.json")
        visual_cfg = dict(DEFAULT_VISUAL_CONFIG)
        saved_cp = {}
        if os.path.isfile(cfg_file):
            try:
                with open(cfg_file, "r", encoding="utf-8") as fh:
                    loaded_cfg = json.load(fh)
                if isinstance(loaded_cfg, dict):
                    saved_cp = loaded_cfg.get("content_profile") or {}
                    for k in DEFAULT_VISUAL_CONFIG:
                        if k in loaded_cfg:
                            visual_cfg[k] = loaded_cfg[k]
            except Exception:
                pass
        voice_cfg = dict(DEFAULT_VOICE_CONFIG) if is_admin else dict(empty_voice_config)
        if os.path.isfile(voice_file):
            try:
                with open(voice_file, "r", encoding="utf-8") as fh:
                    loaded_voice = json.load(fh)
                if isinstance(loaded_voice, dict):
                    voice_cfg.update({str(k): str(v) for k, v in loaded_voice.items() if v})
            except Exception:
                pass

        ed_block = editorials.get(ch_id) or {}
        ed_cp = ed_block.get("content_profile") if isinstance(ed_block, dict) else {}
        merged_cp = merge_content_profiles(DEFAULT_CONTENT_PROFILE, ed_cp, saved_cp)
        rule = rules.get(ch_id) or {}
        presets[ch_id] = {
            "channel_id": ch_id,
            "label": str(rule.get("label") or merged_cp.get("channel_name") or ch_id),
            "content_profile": merged_cp,
            "voice_config": voice_cfg,
            "visual_config": visual_cfg,
            "routing": {
                "enabled": ch_id in rules,
                "label": str(rule.get("label") or ch_id),
                "categories": list(rule.get("categories") or []),
                "strong_keywords": list(rule.get("strong_keywords") or []),
                "medium_keywords": list(rule.get("medium_keywords") or []),
            },
            "has_frame_intro": os.path.isfile(os.path.join(ch_dir, "frame_intro.png")),
            "has_frame_content": os.path.isfile(os.path.join(ch_dir, "frame_content.png")),
            "has_logo": os.path.isfile(os.path.join(ch_dir, "logo.png")),
            "account_email": str((accounts_by_id.get(ch_id) or {}).get("email") or ""),
        }

    customer_visual_defaults = dict(DEFAULT_VISUAL_CONFIG)
    if not is_admin:
        customer_visual_defaults.update(
            {
                "frame_intro_name": "",
                "frame_content_name": "",
                "frame_intro_disabled": True,
                "frame_content_disabled": True,
                "logo_name": "",
                "logo_disabled": True,
            }
        )

    return {
        "existing_channels": all_channels,
        "channel_presets": presets,
        "available_frames": frames,
        "available_fonts": fonts or ["RobotoCondensed-Bold.ttf", "Inter_18pt-Bold.ttf"],
        "available_logos": logos,
        "default_voice_config": dict(DEFAULT_VOICE_CONFIG) if is_admin else dict(empty_voice_config),
        "default_visual_config": customer_visual_defaults,
        "default_content_profile": dict(DEFAULT_CONTENT_PROFILE),
        "vnego_sources": ALL_NEWS_SOURCES if is_admin else [],
        "vnego_categories": ALL_VNEGO_CATEGORIES if is_admin else [],
    }


def list_registered_channels_summary(
    supabase_client=None,
    *,
    project_root: str = PROJECT_ROOT,
) -> list[dict[str, Any]]:
    """Aggregate channel status across TikTok, Facebook, Article, VNE-GO, and local assets."""
    channels_order = list(get_all_target_channels())
    seen = set(channels_order)

    tiktok_map: dict[str, dict[str, Any]] = {}
    fb_page_counts: dict[str, int] = {}
    fb_group_counts: dict[str, int] = {}
    article_counts: dict[str, int] = {}

    if supabase_client:
        try:
            for row in (supabase_client.table("accounts").select("*").execute().data or []):
                tid = str(row.get("tiktok_id") or "").strip()
                if not tid:
                    continue
                tiktok_map[tid] = row
                if tid not in seen:
                    channels_order.append(tid)
                    seen.add(tid)
        except Exception:
            pass
        try:
            for row in (supabase_client.table("facebook_sources").select("id,id_tiktok,is_active").execute().data or []):
                tid = str(row.get("id_tiktok") or "Adsupnews").strip() or "Adsupnews"
                fb_page_counts[tid] = fb_page_counts.get(tid, 0) + 1
                if tid not in seen:
                    channels_order.append(tid)
                    seen.add(tid)
        except Exception:
            pass
        try:
            for row in (supabase_client.table("facebook_group_sources").select("id,id_tiktok,is_active").execute().data or []):
                tid = str(row.get("id_tiktok") or "Adsupnews").strip() or "Adsupnews"
                fb_group_counts[tid] = fb_group_counts.get(tid, 0) + 1
                if tid not in seen:
                    channels_order.append(tid)
                    seen.add(tid)
        except Exception:
            pass
        try:
            for row in (supabase_client.table("article_sources").select("id,id_tiktok,is_active").execute().data or []):
                tid = str(row.get("id_tiktok") or "").strip()
                if not tid:
                    continue
                article_counts[tid] = article_counts.get(tid, 0) + 1
                if tid not in seen:
                    channels_order.append(tid)
                    seen.add(tid)
        except Exception:
            pass

    vnego_cfg = load_vnego_config()
    vnego_enabled_set = set(vnego_cfg.get("enabled_channels") or [])
    editorials = load_channel_editorials()
    rules = get_effective_channel_rules()

    items: list[dict[str, Any]] = []
    for ch_id in channels_order:
        ch_dir = os.path.join(project_root, "assets", "channels", ch_id)
        acc = tiktok_map.get(ch_id) or {}
        tiktok_sources = acc.get("channels") if isinstance(acc.get("channels"), list) else []
        rule = rules.get(ch_id) or {}
        items.append(
            {
                "channel_id": ch_id,
                "label": str(rule.get("label") or ch_id),
                "has_account": ch_id in tiktok_map,
                "account_active": bool(acc.get("active", False)) if ch_id in tiktok_map else False,
                "email": str(acc.get("email") or ""),
                "tiktok_source_count": len(tiktok_sources),
                "fb_page_count": fb_page_counts.get(ch_id, 0),
                "fb_group_count": fb_group_counts.get(ch_id, 0),
                "article_source_count": article_counts.get(ch_id, 0),
                "vnego_enabled": ch_id in vnego_enabled_set,
                "has_config": os.path.isfile(os.path.join(ch_dir, "config.json")),
                "has_voice": os.path.isfile(os.path.join(ch_dir, "voice_config.json")),
                "has_frame_intro": os.path.isfile(os.path.join(ch_dir, "frame_intro.png")),
                "has_frame_content": os.path.isfile(os.path.join(ch_dir, "frame_content.png")),
                "has_editorial": ch_id in editorials,
                "has_routing": ch_id in rules,
            }
        )
    return items


def register_channel_bundle(
    payload: dict[str, Any],
    supabase_client=None,
    *,
    project_root: str = PROJECT_ROOT,
    editorial_config_path: str = EDITORIAL_CONFIG_PATH,
    routing_rules_path: str = ROUTING_RULES_PATH,
    vnego_saver=save_vnego_config,
    vnego_loader=load_vnego_config,
    owner_username: str | None = None,
    is_admin: bool = True,
    allowed_template_channels: set[str] | None = None,
) -> dict[str, Any]:
    """Provision a channel across shared assets/editorial/router and selected sources."""
    channel_id = sanitize_channel_id(payload.get("channel_id") or payload.get("tiktok_id") or "")
    if not channel_id or not CHANNEL_ID_RE.match(channel_id):
        raise ValueError(
            "Tên kênh (channel_id) chỉ gồm chữ không dấu, số, dấu chấm, gạch dưới hoặc gạch nối (2-64 ký tự)."
        )

    steps: list[dict[str, Any]] = []
    identity = payload.get("identity") if isinstance(payload.get("identity"), dict) else {}
    email = str(identity.get("email") or payload.get("email") or "").strip()
    machine_id = str(identity.get("machine_id") or payload.get("machine_id") or "1").strip() or "1"
    video_limit_per_run = max(1, int(identity.get("video_limit_per_run", 3) or 3))
    hide_chrome = bool(identity.get("hide_chrome", False))
    active = bool(identity.get("active", True))
    chrome_profile = re.sub(r"[^a-zA-Z0-9_-]", "", channel_id) or channel_id

    content_profile_raw = payload.get("content_profile") if isinstance(payload.get("content_profile"), dict) else {}
    merged_profile = merge_content_profiles(DEFAULT_CONTENT_PROFILE, content_profile_raw)
    if not merged_profile.get("channel_name"):
        merged_profile["channel_name"] = channel_id

    voice_raw = payload.get("voice_config") if isinstance(payload.get("voice_config"), dict) else {}
    voice_config = (
        dict(DEFAULT_VOICE_CONFIG)
        if is_admin
        else {"Tích cực": "", "Trung tính": "", "Cảnh báo": "", "Đồng cảm": ""}
    )
    for tone in ("Tích cực", "Trung tính", "Cảnh báo", "Đồng cảm"):
        val = str(voice_raw.get(tone) or "").strip()
        if val:
            voice_config[tone] = val

    visual_raw = payload.get("visual_config") if isinstance(payload.get("visual_config"), dict) else {}
    visual_config = dict(DEFAULT_VISUAL_CONFIG)
    if not is_admin:
        visual_config["frame_intro_name"] = ""
        visual_config["frame_content_name"] = ""
        visual_config["logo_name"] = ""
    for key in DEFAULT_VISUAL_CONFIG:
        if key in visual_raw and visual_raw[key] is not None:
            visual_config[key] = visual_raw[key]

    voice_speed = float(visual_config.get("voice_speed", 1.03) or 1.03)
    visual_config["voice_speed"] = voice_speed

    # ------------------------------------------------------------------
    # STEP 1: Channel Assets (config.json, voice_config.json, PNG frames)
    # ------------------------------------------------------------------
    channel_dir = os.path.join(project_root, "assets", "channels", channel_id)
    os.makedirs(channel_dir, exist_ok=True)
    if is_admin:
        frames_dir = os.path.join(project_root, "assets", "frame")
        shared_frames_dir = os.path.join(project_root, "shared", "assets", "frame")
        logos_dir = os.path.join(project_root, "assets", "logo")
        shared_logos_dir = os.path.join(project_root, "shared", "assets", "logo")
        lib_write_dirs_frame = (frames_dir, shared_frames_dir)
        lib_write_dirs_logo = (logos_dir, shared_logos_dir)
    else:
        clean_owner = re.sub(r"[^a-z0-9._-]", "", str(owner_username or "").strip().lower()) or "customer"
        frames_dir = os.path.join(project_root, "assets", "users", clean_owner, "frame")
        logos_dir = os.path.join(project_root, "assets", "users", clean_owner, "logo")
        lib_write_dirs_frame = (frames_dir,)
        lib_write_dirs_logo = (logos_dir,)

    for d in (*lib_write_dirs_frame, *lib_write_dirs_logo):
        os.makedirs(d, exist_ok=True)

    uploads = payload.get("uploads") if isinstance(payload.get("uploads"), dict) else {}
    template_channel = sanitize_channel_id(payload.get("template_channel") or "")
    if not is_admin and template_channel:
        norm_allowed_tpl = {
            str(ch or "").strip().lstrip("@").lower()
            for ch in (allowed_template_channels or set())
            if str(ch or "").strip()
        }
        if template_channel.lower() not in norm_allowed_tpl:
            template_channel = ""

    def _provision_image(
        *,
        slot_filename: str,
        upload_b64_key: str,
        chosen_name_key: str,
        kind: str,
        disabled: bool = False,
    ) -> tuple[bool, str]:
        dest_channel_file = os.path.join(channel_dir, slot_filename)
        chosen_name = os.path.basename(str(visual_config.get(chosen_name_key) or "").strip())
        raw_bytes = _decode_data_url_png(uploads.get(upload_b64_key) or "")
        target_lib_dirs = lib_write_dirs_frame if kind == "frame" else lib_write_dirs_logo

        if raw_bytes:
            with open(dest_channel_file, "wb") as fh:
                fh.write(raw_bytes)
            saved_lib_name = chosen_name or f"{channel_id}_{slot_filename}"
            if not saved_lib_name.lower().endswith(".png"):
                saved_lib_name = f"{saved_lib_name}.png"
            for target_dir in target_lib_dirs:
                with open(os.path.join(target_dir, saved_lib_name), "wb") as fh:
                    fh.write(raw_bytes)
            return (not disabled), saved_lib_name

        if chosen_name:
            if is_admin:
                lib_src = _find_library_asset_path(chosen_name, kind, project_root)
            else:
                candidate = os.path.join(target_lib_dirs[0], chosen_name)
                lib_src = candidate if os.path.isfile(candidate) else None
            if lib_src:
                shutil.copy2(lib_src, dest_channel_file)
                for target_dir in target_lib_dirs:
                    dst = os.path.join(target_dir, chosen_name)
                    if os.path.abspath(lib_src) != os.path.abspath(dst):
                        shutil.copy2(lib_src, dst)
                return (not disabled), chosen_name

        if template_channel and template_channel != channel_id:
            tpl_src = os.path.join(project_root, "assets", "channels", template_channel, slot_filename)
            if os.path.isfile(tpl_src):
                shutil.copy2(tpl_src, dest_channel_file)
                fallback_name = chosen_name or f"{channel_id}_{slot_filename}"
                for target_dir in target_lib_dirs:
                    shutil.copy2(tpl_src, os.path.join(target_dir, fallback_name))
                return (not disabled), fallback_name

        return (os.path.isfile(dest_channel_file) and not disabled), (chosen_name or slot_filename)

    has_intro, intro_lib_name = _provision_image(
        slot_filename="frame_intro.png",
        upload_b64_key="frame_intro_base64",
        chosen_name_key="frame_intro_name",
        kind="frame",
        disabled=bool(visual_config.get("frame_intro_disabled", False)),
    )
    has_content, content_lib_name = _provision_image(
        slot_filename="frame_content.png",
        upload_b64_key="frame_content_base64",
        chosen_name_key="frame_content_name",
        kind="frame",
        disabled=bool(visual_config.get("frame_content_disabled", False)),
    )
    has_logo, logo_lib_name = _provision_image(
        slot_filename="logo.png",
        upload_b64_key="logo_base64",
        chosen_name_key="logo_name",
        kind="logo",
        disabled=bool(visual_config.get("logo_disabled", True)),
    )

    visual_config["frame_intro_name"] = intro_lib_name
    visual_config["frame_content_name"] = content_lib_name
    visual_config["logo_name"] = logo_lib_name
    visual_config["has_frame_intro"] = has_intro
    visual_config["has_frame_content"] = has_content
    visual_config["has_logo"] = has_logo

    channel_config_payload = dict(visual_config)
    channel_config_payload["content_profile"] = merged_profile
    channel_config_path = os.path.join(channel_dir, "config.json")
    voice_config_path = os.path.join(channel_dir, "voice_config.json")
    _atomic_write_json(channel_config_path, channel_config_payload, indent=4)
    _atomic_write_json(voice_config_path, voice_config, indent=2)

    steps.append(
        {
            "key": "assets",
            "label": "Tài nguyên kênh (config, voice, frame)",
            "status": "ok",
            "detail": (
                f"Đã lưu assets/channels/{channel_id}/ "
                f"(frame intro: {'có' if has_intro else 'chưa'}, "
                f"frame content: {'có' if has_content else 'tắt/chưa'})"
            ),
        }
    )

    # ------------------------------------------------------------------
    # STEP 2: Editorial Profile (config/channel_editorial_profiles.json)
    # ------------------------------------------------------------------
    try:
        editorials: dict[str, Any] = {}
        if os.path.isfile(editorial_config_path):
            with open(editorial_config_path, "r", encoding="utf-8") as fh:
                loaded_ed = json.load(fh)
            if isinstance(loaded_ed, dict):
                editorials = loaded_ed

        ed_profile = dict(merged_profile)
        ed_profile.setdefault("primary_goal", "retention")

        editorials[channel_id] = {
            "voice_speed": voice_speed,
            "voice_presets": {
                "default": {
                    "speed": voice_speed,
                    "direction": merged_profile.get("tone_style") or "Rõ ràng, gọn, nhấn đúng dữ kiện.",
                },
            },
            "content_profile": ed_profile,
        }
        _atomic_write_json(editorial_config_path, editorials, indent=2)
        load_channel_editorials.cache_clear()
        steps.append(
            {
                "key": "editorial",
                "label": "Hồ sơ biên tập (PromptBuilder & QualityGate)",
                "status": "ok",
                "detail": f"Đã cập nhật config/channel_editorial_profiles.json cho {channel_id}.",
            }
        )
    except Exception as err:
        steps.append(
            {
                "key": "editorial",
                "label": "Hồ sơ biên tập (PromptBuilder & QualityGate)",
                "status": "error",
                "detail": str(err),
            }
        )

    # ------------------------------------------------------------------
    # STEP 3: Dynamic Auto-Routing Rules (config/channel_routing_rules.json)
    # ------------------------------------------------------------------
    routing_raw = payload.get("routing") if isinstance(payload.get("routing"), dict) else {}
    routing_enabled = bool(routing_raw.get("enabled", True))
    if routing_enabled:
        try:
            current_rules: dict[str, Any] = {}
            if os.path.isfile(routing_rules_path):
                with open(routing_rules_path, "r", encoding="utf-8") as fh:
                    loaded_r = json.load(fh)
                if isinstance(loaded_r, dict):
                    current_rules = loaded_r
            categories = [c.lower() for c in _parse_list_field(routing_raw.get("categories"))]
            strong_kws = [c.lower() for c in _parse_list_field(routing_raw.get("strong_keywords"))]
            medium_kws = [c.lower() for c in _parse_list_field(routing_raw.get("medium_keywords"))]
            current_rules[channel_id] = {
                "label": str(routing_raw.get("label") or merged_profile.get("channel_name") or channel_id).strip(),
                "categories": categories,
                "strong_keywords": strong_kws,
                "medium_keywords": medium_kws,
            }
            _atomic_write_json(routing_rules_path, current_rules, indent=2)
            steps.append(
                {
                    "key": "routing",
                    "label": "Luật định tuyến tự động (Auto-Router)",
                    "status": "ok",
                    "detail": (
                        f"Đã lưu {len(categories)} danh mục, {len(strong_kws)} từ khóa mạnh, "
                        f"{len(medium_kws)} từ khóa vừa."
                    ),
                }
            )
        except Exception as err:
            steps.append(
                {
                    "key": "routing",
                    "label": "Luật định tuyến tự động (Auto-Router)",
                    "status": "error",
                    "detail": str(err),
                }
            )
    else:
        steps.append(
            {
                "key": "routing",
                "label": "Luật định tuyến tự động (Auto-Router)",
                "status": "skipped",
                "detail": "Không bật luật định tuyến tự động cho kênh này.",
            }
        )

    sources_cfg = payload.get("sources") if isinstance(payload.get("sources"), dict) else {}

    # ------------------------------------------------------------------
    # STEP 4: Master Supabase Account + Source 1 (TikTok)
    # ------------------------------------------------------------------
    tiktok_cfg = sources_cfg.get("tiktok") if isinstance(sources_cfg.get("tiktok"), dict) else {}
    tiktok_enabled = bool(tiktok_cfg.get("enabled", False))
    tiktok_urls = _parse_url_lines(tiktok_cfg.get("urls")) if tiktok_enabled else []
    tiktok_limit = max(1, int(tiktok_cfg.get("limit_per_channel", video_limit_per_run) or video_limit_per_run))

    tiktok_channels_payload = [
        {
            "url": url,
            "limit": tiktok_limit,
            "render_settings": _build_tiktok_render_settings(
                visual_config,
                title_frame_filename=intro_lib_name if has_intro else "",
                content_frame_filename=content_lib_name if has_content else "",
                logo_filename=logo_lib_name if has_logo else "",
            ),
        }
        for url in tiktok_urls
    ]

    if supabase_client:
        try:
            existing_acc = (
                supabase_client.table("accounts")
                .select("*")
                .eq("tiktok_id", channel_id)
                .limit(1)
                .execute()
                .data
                or []
            )
            if existing_acc:
                existing_channels = existing_acc[0].get("channels") or []
                existing_urls = {str(c.get("url") or "").strip() for c in existing_channels if isinstance(c, dict)}
                merged_channels = list(existing_channels)
                added_cnt = 0
                for item in tiktok_channels_payload:
                    if item["url"] not in existing_urls:
                        merged_channels.append(item)
                        added_cnt += 1
                update_data = {
                    "email": email or existing_acc[0].get("email") or "",
                    "machine_id": machine_id,
                    "video_limit_per_run": video_limit_per_run,
                    "hide_chrome": hide_chrome,
                    "active": active,
                    "channels": merged_channels,
                }
                _strip_missing_column_and_retry(
                    supabase_client,
                    "accounts",
                    "update",
                    update_data,
                    match_col="tiktok_id",
                    match_val=channel_id,
                )
                acc_detail = f"Đã cập nhật tài khoản `{channel_id}` (thêm {added_cnt} kênh nguồn TikTok)."
            else:
                insert_data = {
                    "tiktok_id": channel_id,
                    "email": email,
                    "password": "",
                    "chrome_profile": chrome_profile,
                    "machine_id": machine_id,
                    "video_limit_per_run": video_limit_per_run,
                    "hide_chrome": hide_chrome,
                    "active": active,
                    "channels": tiktok_channels_payload,
                }
                _strip_missing_column_and_retry(
                    supabase_client,
                    "accounts",
                    "insert",
                    insert_data,
                )
                acc_detail = f"Đã tạo tài khoản `{channel_id}` với {len(tiktok_channels_payload)} kênh nguồn TikTok."

            try:
                save_tiktok_content_profile(channel_id, merged_profile)
            except Exception:
                pass

            steps.append(
                {
                    "key": "tiktok",
                    "label": "Tài khoản tổng & Nguồn TikTok",
                    "status": "ok",
                    "detail": acc_detail,
                }
            )
        except Exception as err:
            steps.append(
                {
                    "key": "tiktok",
                    "label": "Tài khoản tổng & Nguồn TikTok",
                    "status": "error",
                    "detail": str(err),
                }
            )
    else:
        steps.append(
            {
                "key": "tiktok",
                "label": "Tài khoản tổng & Nguồn TikTok",
                "status": "warning",
                "detail": "Supabase chưa khởi tạo — mới lưu cấu hình local, chưa ghi bảng accounts.",
            }
        )

    # ------------------------------------------------------------------
    # STEP 5: Source 2 (Facebook Page & Group)
    # ------------------------------------------------------------------
    fb_cfg = sources_cfg.get("facebook") if isinstance(sources_cfg.get("facebook"), dict) else {}
    fb_enabled = bool(fb_cfg.get("enabled", False))
    fb_urls = _parse_url_lines(fb_cfg.get("urls")) if fb_enabled else []
    if fb_enabled and fb_urls:
        if not supabase_client:
            steps.append(
                {
                    "key": "facebook",
                    "label": "Nguồn Facebook (Page & Group)",
                    "status": "warning",
                    "detail": "Supabase chưa khởi tạo — chưa thể ghi bảng facebook_sources.",
                }
            )
        else:
            try:
                fb_max_age = max(1, int(fb_cfg.get("max_video_age_hours", 24) or 24))
                fb_delogo = str(fb_cfg.get("delogo") or "").strip()
                page_cnt = 0
                group_cnt = 0
                for idx, url in enumerate(fb_urls):
                    source_name = _derive_fb_source_name(url, idx)
                    row_payload = {
                        "id_tiktok": channel_id,
                        "source_name": source_name,
                        "source_url": url,
                        "max_video_age_hours": fb_max_age,
                        "delogo": fb_delogo,
                        "hide_chrome": hide_chrome,
                        "is_active": True,
                    }
                    if _is_facebook_group_url(url):
                        existing = (
                            supabase_client.table("facebook_group_sources")
                            .select("id,id_tiktok")
                            .eq("source_url", url)
                            .limit(10)
                            .execute()
                            .data
                            or []
                        )
                        matched = next(
                            (r for r in existing if str(r.get("id_tiktok") or "").strip() == channel_id),
                            None,
                        )
                        if matched:
                            _strip_missing_column_and_retry(
                                supabase_client,
                                "facebook_group_sources",
                                "update",
                                row_payload,
                                match_col="id",
                                match_val=matched["id"],
                            )
                        else:
                            _strip_missing_column_and_retry(
                                supabase_client,
                                "facebook_group_sources",
                                "insert",
                                row_payload,
                            )
                        group_cnt += 1
                    else:
                        existing = (
                            supabase_client.table("facebook_sources")
                            .select("id,id_tiktok")
                            .eq("source_url", url)
                            .limit(10)
                            .execute()
                            .data
                            or []
                        )
                        matched = next(
                            (r for r in existing if str(r.get("id_tiktok") or "").strip() == channel_id),
                            None,
                        )
                        if matched:
                            _strip_missing_column_and_retry(
                                supabase_client,
                                "facebook_sources",
                                "update",
                                row_payload,
                                match_col="id",
                                match_val=matched["id"],
                            )
                        else:
                            _strip_missing_column_and_retry(
                                supabase_client,
                                "facebook_sources",
                                "insert",
                                row_payload,
                            )
                        page_cnt += 1
                steps.append(
                    {
                        "key": "facebook",
                        "label": "Nguồn Facebook (Page & Group)",
                        "status": "ok",
                        "detail": f"Đã lưu {page_cnt} Page và {group_cnt} Group cho kênh `{channel_id}`.",
                    }
                )
            except Exception as err:
                steps.append(
                    {
                        "key": "facebook",
                        "label": "Nguồn Facebook (Page & Group)",
                        "status": "error",
                        "detail": str(err),
                    }
                )
    else:
        steps.append(
            {
                "key": "facebook",
                "label": "Nguồn Facebook (Page & Group)",
                "status": "skipped",
                "detail": "Chưa bật hoặc chưa nhập URL Facebook Page/Group.",
            }
        )

    # ------------------------------------------------------------------
    # STEP 6: Source 3 (Article News)
    # ------------------------------------------------------------------
    art_cfg = sources_cfg.get("article") if isinstance(sources_cfg.get("article"), dict) else {}
    art_enabled = bool(art_cfg.get("enabled", False))
    art_urls = _parse_url_lines(art_cfg.get("urls")) if art_enabled else []
    if art_enabled and art_urls:
        if not supabase_client:
            steps.append(
                {
                    "key": "article",
                    "label": "Nguồn Bài Báo (Article)",
                    "status": "warning",
                    "detail": "Supabase chưa khởi tạo — chưa thể ghi bảng article_sources.",
                }
            )
        else:
            try:
                art_limit = max(1, int(art_cfg.get("video_limit", video_limit_per_run) or video_limit_per_run))
                art_style = "Chữ chạy Full màn hình"
                existing_rows = (
                    supabase_client.table("article_sources")
                    .select("id,category_url,id_tiktok")
                    .eq("id_tiktok", channel_id)
                    .execute()
                    .data
                    or []
                )
                existing_urls = {str(r.get("category_url") or "").strip() for r in existing_rows}
                inserted_art = 0
                for url in art_urls:
                    if url in existing_urls:
                        continue
                    _strip_missing_column_and_retry(
                        supabase_client,
                        "article_sources",
                        "insert",
                        {
                            "id_tiktok": channel_id,
                            "category_url": url,
                            "video_limit": art_limit,
                            "video_style": art_style,
                            "hide_chrome": hide_chrome,
                            "is_active": True,
                        },
                    )
                    inserted_art += 1
                steps.append(
                    {
                        "key": "article",
                        "label": "Nguồn Bài Báo (Article)",
                        "status": "ok",
                        "detail": f"Đã thêm {inserted_art}/{len(art_urls)} chuyên mục báo cho kênh `{channel_id}`.",
                    }
                )
            except Exception as err:
                steps.append(
                    {
                        "key": "article",
                        "label": "Nguồn Bài Báo (Article)",
                        "status": "error",
                        "detail": str(err),
                    }
                )
    else:
        steps.append(
            {
                "key": "article",
                "label": "Nguồn Bài Báo (Article)",
                "status": "skipped",
                "detail": "Chưa bật hoặc chưa nhập URL chuyên mục bài báo.",
            }
        )

    # ------------------------------------------------------------------
    # STEP 7: Source 4 (VNE-GO / DT360 / Tuổi Trẻ Video)
    # ------------------------------------------------------------------
    vnego_cfg_in = sources_cfg.get("vnego") if isinstance(sources_cfg.get("vnego"), dict) else {}
    vnego_enabled = bool(vnego_cfg_in.get("enabled", False))
    try:
        current_vnego = vnego_loader()
        enabled_chs = list(current_vnego.get("enabled_channels") or [])
        if vnego_enabled:
            if channel_id not in enabled_chs:
                enabled_chs.append(channel_id)
            vnego_saver({"enabled_channels": enabled_chs})
            steps.append(
                {
                    "key": "vnego",
                    "label": "Video Nhà Báo (VNE-GO / DT360 / Tuổi Trẻ)",
                    "status": "ok",
                    "detail": f"Đã bật kênh `{channel_id}` trong danh sách phân luồng Video Nhà Báo.",
                }
            )
        else:
            steps.append(
                {
                    "key": "vnego",
                    "label": "Video Nhà Báo (VNE-GO / DT360 / Tuổi Trẻ)",
                    "status": "skipped",
                    "detail": "Không bật nhận video tự động từ VNE-GO / DT360 / Tuổi Trẻ.",
                }
            )
    except Exception as err:
        steps.append(
            {
                "key": "vnego",
                "label": "Video Nhà Báo (VNE-GO / DT360 / Tuổi Trẻ)",
                "status": "error",
                "detail": str(err),
            }
        )

    # Background cloud sync of channel config.json to Supabase Storage (non-blocking)
    if supabase_client:
        def _sync_storage():
            try:
                storage_path = f"channels/{channel_id}/config.json"
                with open(channel_config_path, "rb") as config_file:
                    try:
                        supabase_client.storage.from_("assets").upload(
                            storage_path, config_file, file_options={"upsert": True}
                        )
                    except Exception:
                        config_file.seek(0)
                        supabase_client.storage.from_("assets").update(
                            storage_path, config_file
                        )
            except Exception:
                pass

        threading.Thread(target=_sync_storage, daemon=True).start()

    has_error = any(step["status"] == "error" for step in steps)
    return {
        "status": "partial" if has_error else "success",
        "channel_id": channel_id,
        "steps": steps,
    }
