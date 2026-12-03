"""Persistent configuration and history storage for the VNE-GO pipeline."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone, timedelta
from typing import Any

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(APP_DIR))
DATA_DIR = os.path.join(APP_DIR, "data")
TEMP_DIR = os.path.join(APP_DIR, "temp")
CONFIG_PATH = os.path.join(DATA_DIR, "vnego_config.json")
HISTORY_PATH = os.path.join(DATA_DIR, "vnego_history.json")
VN_TZ = timezone(timedelta(hours=7))

ALL_NEWS_SOURCES: list[dict[str, str]] = [
    {"id": "vnego", "label": "VnExpress VNE-GO", "url": "https://vnexpress.net/vne-go"},
    {"id": "dantri_dt360", "label": "Dân Trí DT360", "url": "https://dantri.com.vn/dt360.htm"},
    {"id": "tuoitre_video", "label": "Tuổi Trẻ Video", "url": "https://tuoitre.vn/video.htm"},
]

ALL_VNEGO_CATEGORIES: list[dict[str, str]] = [
    {"slug": "discover", "label": "Trang chính (Discover)", "url": "https://vnexpress.net/vne-go"},
    {"slug": "trong-nuoc", "label": "Trong nước", "url": "https://vnexpress.net/vne-go/trong-nuoc"},
    {"slug": "quoc-te", "label": "Quốc tế", "url": "https://vnexpress.net/vne-go/quoc-te"},
    {"slug": "giai-thich", "label": "Giải thích", "url": "https://vnexpress.net/vne-go/giai-thich"},
    {"slug": "cong-nghe", "label": "Công nghệ", "url": "https://vnexpress.net/vne-go/cong-nghe"},
    {"slug": "doi-song", "label": "Đời sống", "url": "https://vnexpress.net/vne-go/doi-song"},
    {"slug": "the-thao", "label": "Thể thao", "url": "https://vnexpress.net/vne-go/the-thao"},
    {"slug": "giai-tri", "label": "Giải trí", "url": "https://vnexpress.net/vne-go/giai-tri"},
]

ALL_TARGET_CHANNELS: list[str] = [
    "Adsupnews",
    "adsup_sport",
    "gbn.car.24h",
    "showbiz124h",
    "taichinh24444h",
    "tintucthammy24h",
]
ROUTING_RULES_PATH = os.path.join(PROJECT_ROOT, "config", "channel_routing_rules.json")


def load_custom_routing_rules() -> dict[str, dict[str, Any]]:
    """Load dynamically registered channel routing rules from JSON config."""
    if not os.path.exists(ROUTING_RULES_PATH):
        return {}
    try:
        with open(ROUTING_RULES_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}
        cleaned: dict[str, dict[str, Any]] = {}
        for ch_id, rule in data.items():
            key = str(ch_id or "").strip()
            if not key or not isinstance(rule, dict):
                continue
            cleaned[key] = {
                "label": str(rule.get("label") or key).strip(),
                "categories": tuple(
                    str(x).strip().lower() for x in (rule.get("categories") or []) if str(x).strip()
                ),
                "strong_keywords": tuple(
                    str(x).strip().lower() for x in (rule.get("strong_keywords") or []) if str(x).strip()
                ),
                "medium_keywords": tuple(
                    str(x).strip().lower() for x in (rule.get("medium_keywords") or []) if str(x).strip()
                ),
            }
        return cleaned
    except Exception:
        return {}


def get_all_target_channels() -> list[str]:
    """Return built-in channels plus any dynamically registered channels."""
    ordered: list[str] = list(ALL_TARGET_CHANNELS)
    seen = set(ordered)

    for ch_id in load_custom_routing_rules().keys():
        if ch_id not in seen:
            ordered.append(ch_id)
            seen.add(ch_id)

    channels_root = os.path.join(PROJECT_ROOT, "assets", "channels")
    if os.path.isdir(channels_root):
        try:
            for entry in sorted(os.listdir(channels_root)):
                full_dir = os.path.join(channels_root, entry)
                if (
                    os.path.isdir(full_dir)
                    and entry not in seen
                    and not entry.startswith(".")
                    and os.path.isfile(os.path.join(full_dir, "config.json"))
                ):
                    ordered.append(entry)
                    seen.add(entry)
        except Exception:
            pass
    return ordered

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled_sources": [s["id"] for s in ALL_NEWS_SOURCES],
    "enabled_categories": [c["slug"] for c in ALL_VNEGO_CATEGORIES],
    "enabled_channels": list(ALL_TARGET_CHANNELS),
    "edit_mode": "intro_frame_body_clean_ai_voice",  # intro_frame_body_clean_ai_voice | auto | full_ai_voiceover | hook_then_original
    "only_today": True,
    "max_age_days": 0,  # 0 = chỉ trong ngày hôm nay; 1..30 = lấy trong X ngày gần nhất
    "min_duration_sec": 12,
    "max_duration_sec": 240,
    "max_scrolls_per_feed": 8,
    "max_videos_per_run": 5,
    "interval_minutes": 45,
    "use_ai_router": True,
}


def _atomic_write_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".vnego_", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def load_vnego_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    valid_sources = {s["id"] for s in ALL_NEWS_SOURCES}
    srcs = [s for s in (cfg.get("enabled_sources") or []) if s in valid_sources]
    cfg["enabled_sources"] = srcs or [s["id"] for s in ALL_NEWS_SOURCES]
    valid_slugs = {c["slug"] for c in ALL_VNEGO_CATEGORIES}
    cats = [c for c in (cfg.get("enabled_categories") or []) if c in valid_slugs]
    cfg["enabled_categories"] = cats or [c["slug"] for c in ALL_VNEGO_CATEGORIES]
    all_channels = get_all_target_channels()
    chs = [c for c in (cfg.get("enabled_channels") or []) if c in all_channels]
    cfg["enabled_channels"] = chs or list(all_channels)
    cfg["min_duration_sec"] = max(5, min(120, int(cfg.get("min_duration_sec", 12) or 12)))
    cfg["max_duration_sec"] = max(30, min(900, int(cfg.get("max_duration_sec", 240) or 240)))
    cfg["max_scrolls_per_feed"] = max(2, min(40, int(cfg.get("max_scrolls_per_feed", 8) or 8)))
    cfg["max_videos_per_run"] = max(1, min(50, int(cfg.get("max_videos_per_run", 5) or 5)))
    cfg["interval_minutes"] = max(10, min(720, int(cfg.get("interval_minutes", 45) or 45)))
    cfg["max_age_days"] = max(0, min(30, int(cfg.get("max_age_days", 0) or 0)))
    if cfg.get("edit_mode") not in {
        "auto",
        "full_ai_voiceover",
        "hook_then_original",
        "intro_frame_body_clean_ai_voice",
    }:
        cfg["edit_mode"] = "intro_frame_body_clean_ai_voice"
    cfg["only_today"] = bool(cfg.get("only_today", True)) if cfg["max_age_days"] == 0 else False
    cfg["use_ai_router"] = bool(cfg.get("use_ai_router", True))
    return cfg


def save_vnego_config(updates: dict[str, Any]) -> dict[str, Any]:
    current = load_vnego_config()
    current.update(updates or {})
    _atomic_write_json(CONFIG_PATH, current)
    return load_vnego_config()


def load_vnego_history() -> list[dict[str, Any]]:
    if not os.path.exists(HISTORY_PATH):
        return []
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def is_vnego_seen(vid: str, aid: str = "", url: str = "") -> bool:
    history = load_vnego_history()
    vid_s = str(vid or "").strip()
    aid_s = str(aid or "").strip()
    url_s = str(url or "").strip()
    for row in history:
        if not isinstance(row, dict):
            continue
        if vid_s and str(row.get("vid") or "") == vid_s:
            return True
        if aid_s and str(row.get("aid") or "") == aid_s:
            return True
        if url_s and str(row.get("url") or "") == url_s:
            return True
    return False


def record_vnego_history(entry: dict[str, Any]) -> None:
    history = load_vnego_history()
    item = dict(entry)
    item.setdefault("processed_at", datetime.now(VN_TZ).isoformat())
    # Upsert by vid/aid so retries replace old failed rows cleanly
    vid_s = str(item.get("vid") or "").strip()
    aid_s = str(item.get("aid") or "").strip()
    filtered = [
        row for row in history
        if not (
            (vid_s and str(row.get("vid") or "") == vid_s)
            or (aid_s and str(row.get("aid") or "") == aid_s)
        )
    ]
    filtered.insert(0, item)
    _atomic_write_json(HISTORY_PATH, filtered[:1000])
