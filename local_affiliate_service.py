"""Service layer for Tool Video Affiliate supporting dual engines (Google Flow & Grok AI)."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

# Resolve TiktokNews project root purely via filesystem (zero coupling to production Supabase/News deps)
AFFILIATE_SELF_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(AFFILIATE_SELF_DIR, "..", "TiktokNews"))

_LOG_BUFFER: deque[str] = deque(maxlen=250)
_LOG_LOCK = threading.Lock()


def append_affiliate_log(message: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {message}"
    with _LOG_LOCK:
        _LOG_BUFFER.append(line)


def get_affiliate_logs(limit: int = 120) -> list[str]:
    with _LOG_LOCK:
        items = list(_LOG_BUFFER)
    return items[-max(1, min(int(limit), 250)) :]

AFFILIATE_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AFFILIATE_INPUTS_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "inputs")
AFFILIATE_DOWNLOADS_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "downloads")
AFFILIATE_PROMPTS_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "prompts")
AFFILIATE_CONFIG_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "config")
AFFILIATE_FLOW_PROFILE_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "google_flow")
AFFILIATE_FLOW_FIREFOX_PROFILE_DIR = os.path.expanduser("~/snap/firefox/common/affiliate_google_flow")
AFFILIATE_GROK_PROFILE_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "grok")

SETTINGS_PATH = os.path.join(AFFILIATE_CONFIG_DIR, "affiliate_settings.json")
QUEUE_PATH = os.path.join(AFFILIATE_CONFIG_DIR, "affiliate_queue.json")
CUSTOM_WORKFLOW_PATH = os.path.join(AFFILIATE_CONFIG_DIR, "flow_custom_workflow.json")
PRODUCT_INFO_PATH = os.path.join(AFFILIATE_CONFIG_DIR, "product_info.json")
_PRODUCT_INFO_LOCK = threading.RLock()
DEFAULT_FLOW_URL = (
    "https://flow.google.com/project/fd01a4a9-1a97-48bf-a3ff-6ab8762fa4a5"
    "/tool/b33997af-3013-4782-870b-bc269b56f625"
)

VALID_ENGINES = {"flow", "grok"}
VALID_FLOW_BROWSERS = {"firefox", "chrome"}
VALID_FLOW_MODES = {
    "fashion_tryon",
    "product_ad",
    "custom_main_flow",
    "custom_project",
    "frames_to_video",
    "ingredients_to_video",
}
VALID_ASPECT_RATIOS = {
    "9:16",
    "16:9",
    "1:1",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "2:3",
    "3:2",
    "21:9",
    "4:1",
    "8:1",
    "1:4",
    "1:8",
}
VALID_FLOW_IMAGE_MODELS = (
    "Nano Banana 2 Lite",
    "Nano Banana 2.1",
    "Nano Banana 3",
)
DEFAULT_FLOW_IMAGE_MODEL = "Nano Banana 2.1"
VALID_FLOW_VIDEO_MODELS = (
    "Omni 1.2 Flash",
    "Veo 3.1 - Lite",
)
DEFAULT_FLOW_VIDEO_MODEL = "Omni 1.2 Flash"
VALID_FLOW_IMAGE_OUTPUT_COUNTS = {1, 2, 3, 4}
DEFAULT_FLOW_IMAGE_OUTPUT_COUNT = 1
MIN_FLOW_VIDEO_CLIP_SECONDS = 3
MAX_FLOW_VIDEO_CLIP_SECONDS = 15
DEFAULT_FLOW_VIDEO_CLIP_SECONDS = 8
VALID_SPEECH_MODES = {"silent", "spoken"}
CHARACTER_VOICE_PRESETS: tuple[str, ...] = (
    # Giọng Nữ (Google Flow built-in)
    "Achernar — Nữ, dịu nhẹ, tông cao",
    "Aoede — Nữ, tự nhiên, tông vừa",
    "Autonoe — Nữ, tươi sáng, tông vừa",
    "Callirrhoe — Nữ, nhẹ nhàng dễ gần, tông vừa",
    "Despina — Nữ, mượt mà, tông vừa",
    "Erinome — Nữ, rõ chữ, tông vừa",
    "Gacrux — Nữ, chững chạc, tông vừa",
    "Kore — Nữ, dứt khoát, tông vừa",
    "Laomedeia — Nữ, năng động vui tươi, tông vừa",
    "Leda — Nữ, trẻ trung, tông cao vừa",
    "Pulcherrima — Nữ, tự tin nổi bật, tông vừa",
    "Sulafat — Nữ, ấm áp, tông vừa",
    "Vindemiatrix — Nữ, êm dịu nhẹ nhàng, tông vừa",
    "Zephyr — Nữ, trong trẻo tươi sáng, tông cao",
    # Giọng Nam (Google Flow built-in)
    "Achird — Nam, thân thiện, tông vừa",
    "Algenib — Nam, trầm khàn, tông thấp",
    "Algieba — Nam, thoải mái, tông trung thấp",
    "Alnilam — Nam, dứt khoát, tông trung thấp",
    "Charon — Nam, truyền đạt rõ ràng, tông trầm",
    "Enceladus — Nam, nhẹ hơi trầm ấm, tông trầm",
    "Fenrir — Nam, trẻ trung hào hứng",
    "Iapetus — Nam, rõ chữ, tông trung thấp",
    "Orus — Nam, trầm chắc chắn, tông trầm",
    "Puck — Nam, năng động vui tươi, tông vừa",
    "Rasalgethi — Nam, thuyết phục rõ ràng, tông vừa",
    "Sadachbia — Nam, sôi nổi, tông trầm",
    "Sadaltager — Nam, điềm đạm am hiểu, tông vừa",
    "Schedar — Nam, đều giọng dễ nghe, tông trung thấp",
    "Umbriel — Nam, thư thái, tông trầm",
    "Zubenelgenubi — Nam, tự nhiên gần gũi, tông trung thấp",
)
DEFAULT_CHARACTER_VOICE = CHARACTER_VOICE_PRESETS[0]


def _normalize_flow_image_model(raw: Any, default: str = DEFAULT_FLOW_IMAGE_MODEL) -> str:
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", str(raw or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return default
    for candidate in VALID_FLOW_IMAGE_MODELS:
        if candidate.lower() == cleaned.lower():
            return candidate
    return default


def _normalize_flow_video_model(raw: Any, default: str = DEFAULT_FLOW_VIDEO_MODEL) -> str:
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", str(raw or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return default
    for candidate in VALID_FLOW_VIDEO_MODELS:
        if candidate.lower() == cleaned.lower():
            return candidate
    return default


def _normalize_flow_output_count(raw: Any, default: int = DEFAULT_FLOW_IMAGE_OUTPUT_COUNT) -> int:
    s = str(raw or "").strip().lower().lstrip("x")
    try:
        n = int(s)
        if n in VALID_FLOW_IMAGE_OUTPUT_COUNTS:
            return n
    except (TypeError, ValueError):
        pass
    return default


def _normalize_flow_video_clip_seconds(raw: Any, default: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS) -> int:
    if raw is None or str(raw).strip() == "":
        return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, int(default)))
    m = re.search(r"(\d+)", str(raw))
    if not m:
        return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, int(default)))
    try:
        n = int(m.group(1))
    except (TypeError, ValueError):
        return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, int(default)))
    return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, n))


def _calc_flow_clip_count(duration_raw: Any, *, clip_seconds: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS, max_clips: int = 4) -> tuple[int, int]:
    """Return `(clip_count, target_seconds)` for chaining Flow clips of `clip_seconds` (e.g. 8s or 15s/clip)."""
    unit = _normalize_flow_video_clip_seconds(clip_seconds)
    m = re.search(r"(\d+)", str(duration_raw or ""))
    sec = int(m.group(1)) if m else unit
    if sec <= 0:
        sec = unit
    count = max(1, min(max_clips, (sec + unit - 1) // unit))
    return count, sec


def _is_flow_project_url(url: Any) -> bool:
    u = str(url or "").strip().lower()
    return u.startswith(("http://", "https://")) and "/project/" in u and "/tool/" not in u

for _d in (
    os.path.join(AFFILIATE_INPUTS_DIR, "images"),
    os.path.join(AFFILIATE_INPUTS_DIR, "models"),
    os.path.join(AFFILIATE_INPUTS_DIR, "garments"),
    os.path.join(AFFILIATE_INPUTS_DIR, "products"),
    os.path.join(AFFILIATE_INPUTS_DIR, "videos"),
    os.path.join(AFFILIATE_INPUTS_DIR, "audios"),
    AFFILIATE_DOWNLOADS_DIR,
    AFFILIATE_PROMPTS_DIR,
    AFFILIATE_CONFIG_DIR,
    AFFILIATE_FLOW_PROFILE_DIR,
    AFFILIATE_GROK_PROFILE_DIR,
):
    os.makedirs(_d, exist_ok=True)
try:
    os.makedirs(AFFILIATE_FLOW_FIREFOX_PROFILE_DIR, exist_ok=True)
except OSError:
    pass


VALID_INPUT_SUBDIRS = {"images", "models", "garments", "products", "videos", "audios"}


def resolve_input_media_path(raw_ref: str, default_subdir: str = "images") -> str:
    """Resolve an input media reference (`foo.png` or `models/foo.png`) safely under AFFILIATE_INPUTS_DIR."""
    clean = str(raw_ref or "").strip()
    if not clean or clean == "Mặc định":
        return ""
    norm = clean.replace("\\", "/").lstrip("/")
    if "/" in norm:
        subdir, filename = norm.split("/", 1)
        if subdir not in VALID_INPUT_SUBDIRS:
            raise ValueError(f"Thư mục media không hợp lệ: {subdir}")
        return safe_join_under(os.path.join(AFFILIATE_INPUTS_DIR, subdir), os.path.basename(filename))
    return safe_join_under(os.path.join(AFFILIATE_INPUTS_DIR, default_subdir), os.path.basename(norm))


DEFAULT_WATCH_DIR = os.path.expanduser("~/Downloads")

MAX_BATCH_ENQUEUE_SIZE = 500
MAX_BATCH_PROMPT_PRESETS = 40
MAX_JOB_COOLDOWN_SEC = 3600
DEFAULT_BATCH_PROMPT_PRESETS: tuple[str, ...] = (
    "Người mẫu bước đi tự tin, xoay nhẹ người khoe trọn form dáng trang phục, ánh sáng studio chuyên nghiệp.",
    "Người mẫu bước hai bước về phía ống kính, dừng lại chỉnh nhẹ vạt áo rồi mỉm cười tự nhiên, máy quay cố định.",
    "Người mẫu xoay chậm 180 độ khoe mặt trước và dáng lưng trang phục, nền giữ nguyên, ánh sáng đều sắc nét.",
    "Người mẫu đứng tạo dáng nghiêng nhẹ, máy quay lia chậm từ toàn thân lên cận chất liệu và đường may trang phục.",
    "Người mẫu đứng trước gương, bước nhẹ sang bên kiểm tra dáng đồ, chuyển động tự nhiên mượt mà.",
)


def _normalize_batch_prompt_presets(raw: Any, *, use_default_if_invalid: bool = True) -> list[str]:
    if not isinstance(raw, list):
        return list(DEFAULT_BATCH_PROMPT_PRESETS) if use_default_if_invalid else []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item or "").strip()[:1200]
        if not text or text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
        if len(cleaned) >= MAX_BATCH_PROMPT_PRESETS:
            break
    return cleaned


def _normalize_job_cooldown_sec(raw: Any, *, default: int = 0) -> int:
    if raw is None or str(raw).strip() == "":
        return max(0, min(MAX_JOB_COOLDOWN_SEC, int(default)))
    try:
        val = int(round(float(str(raw).strip())))
    except (TypeError, ValueError):
        return max(0, min(MAX_JOB_COOLDOWN_SEC, int(default)))
    return max(0, min(MAX_JOB_COOLDOWN_SEC, val))


DEFAULT_SETTINGS: dict[str, Any] = {
    "video_engine": "flow",
    "flow_browser": "firefox",
    "flow_url": DEFAULT_FLOW_URL,
    "flow_mode": "fashion_tryon",
    "flow_aspect_ratio": "9:16",
    "flow_image_model": DEFAULT_FLOW_IMAGE_MODEL,
    "flow_video_model": DEFAULT_FLOW_VIDEO_MODEL,
    "flow_video_clip_seconds": DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
    "flow_image_output_count": DEFAULT_FLOW_IMAGE_OUTPUT_COUNT,
    "review_speech_mode": "silent",
    "review_character_voice": DEFAULT_CHARACTER_VOICE,
    "use_nano_banana": False,
    "upload_drive": False,
    "watch_dir": DEFAULT_WATCH_DIR,
    "watch_enabled": True,
    "watch_auto_mux_audio": "",
    "watch_include_images": True,
    "batch_prompt_presets": list(DEFAULT_BATCH_PROMPT_PRESETS),
    "job_cooldown_sec": 0,
}


def _atomic_write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def safe_join_under(base_dir: str, *parts: str) -> str:
    """Resolve path under base_dir and reject path traversal attempts."""
    base_abs = os.path.abspath(base_dir)
    target = os.path.abspath(os.path.join(base_abs, *parts))
    if target != base_abs and not target.startswith(base_abs + os.sep):
        raise ValueError("Đường dẫn file không hợp lệ.")
    return target


def _ensure_affiliate_on_syspath() -> None:
    if AFFILIATE_BASE_DIR not in sys.path:
        sys.path.insert(0, AFFILIATE_BASE_DIR)


def load_affiliate_settings() -> dict[str, Any]:
    merged = dict(DEFAULT_SETTINGS)
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                merged.update(saved)
        except Exception:
            pass
    if merged.get("video_engine") not in VALID_ENGINES:
        merged["video_engine"] = "flow"
    if merged.get("flow_browser") not in VALID_FLOW_BROWSERS:
        merged["flow_browser"] = "firefox"
    if merged.get("flow_mode") not in VALID_FLOW_MODES:
        merged["flow_mode"] = "custom_project"
    if merged.get("flow_aspect_ratio") not in VALID_ASPECT_RATIOS:
        merged["flow_aspect_ratio"] = "9:16"
    merged["flow_image_model"] = _normalize_flow_image_model(merged.get("flow_image_model"))
    merged["flow_video_model"] = _normalize_flow_video_model(merged.get("flow_video_model"))
    merged["flow_video_clip_seconds"] = _normalize_flow_video_clip_seconds(merged.get("flow_video_clip_seconds"))
    merged["flow_image_output_count"] = _normalize_flow_output_count(merged.get("flow_image_output_count"))
    sm = str(merged.get("review_speech_mode") or "silent").strip().lower()
    merged["review_speech_mode"] = sm if sm in VALID_SPEECH_MODES else "silent"
    cv = str(merged.get("review_character_voice") or DEFAULT_CHARACTER_VOICE).strip()[:200]
    merged["review_character_voice"] = cv or DEFAULT_CHARACTER_VOICE
    merged["flow_url"] = str(merged.get("flow_url") or DEFAULT_FLOW_URL).strip() or DEFAULT_FLOW_URL
    merged["use_nano_banana"] = bool(merged.get("use_nano_banana", False))
    merged["upload_drive"] = bool(merged.get("upload_drive", False))
    watch_dir = str(merged.get("watch_dir") or DEFAULT_WATCH_DIR).strip() or DEFAULT_WATCH_DIR
    merged["watch_dir"] = os.path.expanduser(watch_dir)
    merged["watch_enabled"] = bool(merged.get("watch_enabled", True))
    merged["watch_auto_mux_audio"] = str(merged.get("watch_auto_mux_audio") or "").strip()
    merged["watch_include_images"] = bool(merged.get("watch_include_images", True))
    merged["batch_prompt_presets"] = _normalize_batch_prompt_presets(
        merged.get("batch_prompt_presets"), use_default_if_invalid=True
    )
    merged["job_cooldown_sec"] = _normalize_job_cooldown_sec(merged.get("job_cooldown_sec"), default=0)
    return merged


def save_affiliate_settings(updates: dict[str, Any]) -> dict[str, Any]:
    current = load_affiliate_settings()
    if "video_engine" in updates and str(updates["video_engine"]).strip() in VALID_ENGINES:
        current["video_engine"] = str(updates["video_engine"]).strip()
    if "flow_browser" in updates and str(updates["flow_browser"]).strip().lower() in VALID_FLOW_BROWSERS:
        current["flow_browser"] = str(updates["flow_browser"]).strip().lower()
    if "flow_url" in updates:
        url = str(updates["flow_url"] or "").strip()
        current["flow_url"] = url or DEFAULT_FLOW_URL
    if "flow_mode" in updates and str(updates["flow_mode"]).strip() in VALID_FLOW_MODES:
        current["flow_mode"] = str(updates["flow_mode"]).strip()
    if "flow_aspect_ratio" in updates and str(updates["flow_aspect_ratio"]).strip() in VALID_ASPECT_RATIOS:
        current["flow_aspect_ratio"] = str(updates["flow_aspect_ratio"]).strip()
    if "flow_image_model" in updates:
        current["flow_image_model"] = _normalize_flow_image_model(
            updates["flow_image_model"], default=current["flow_image_model"]
        )
    if "flow_video_model" in updates:
        current["flow_video_model"] = _normalize_flow_video_model(
            updates["flow_video_model"], default=current["flow_video_model"]
        )
    if "flow_video_clip_seconds" in updates:
        current["flow_video_clip_seconds"] = _normalize_flow_video_clip_seconds(
            updates["flow_video_clip_seconds"], default=current["flow_video_clip_seconds"]
        )
    if "flow_image_output_count" in updates:
        current["flow_image_output_count"] = _normalize_flow_output_count(
            updates["flow_image_output_count"], default=current["flow_image_output_count"]
        )
    if "review_speech_mode" in updates:
        sm = str(updates["review_speech_mode"] or "").strip().lower()
        if sm in VALID_SPEECH_MODES:
            current["review_speech_mode"] = sm
    if "review_character_voice" in updates:
        cv = str(updates["review_character_voice"] or "").strip()[:200]
        if cv:
            current["review_character_voice"] = cv
    if "use_nano_banana" in updates:
        current["use_nano_banana"] = bool(updates["use_nano_banana"])
    if "upload_drive" in updates:
        current["upload_drive"] = bool(updates["upload_drive"])
    if "watch_dir" in updates:
        wdir = str(updates["watch_dir"] or "").strip() or DEFAULT_WATCH_DIR
        current["watch_dir"] = os.path.expanduser(wdir)
    if "watch_enabled" in updates:
        current["watch_enabled"] = bool(updates["watch_enabled"])
    if "watch_auto_mux_audio" in updates:
        current["watch_auto_mux_audio"] = str(updates["watch_auto_mux_audio"] or "").strip()
    if "watch_include_images" in updates:
        current["watch_include_images"] = bool(updates["watch_include_images"])
    if "batch_prompt_presets" in updates:
        if updates["batch_prompt_presets"] is None:
            current["batch_prompt_presets"] = list(DEFAULT_BATCH_PROMPT_PRESETS)
        elif isinstance(updates["batch_prompt_presets"], list):
            current["batch_prompt_presets"] = _normalize_batch_prompt_presets(
                updates["batch_prompt_presets"], use_default_if_invalid=False
            )
    if "job_cooldown_sec" in updates:
        current["job_cooldown_sec"] = _normalize_job_cooldown_sec(
            updates["job_cooldown_sec"], default=current.get("job_cooldown_sec", 0)
        )
    _atomic_write_json(SETTINGS_PATH, current)
    return current


DEFAULT_MAIN_FLOW_URL = "https://flow.google.com/project/fd01a4a9-1a97-48bf-a3ff-6ab8762fa4a5"


def load_custom_flow_workflow() -> dict[str, Any]:
    default_wf: dict[str, Any] = {
        "name": "Giao diện chính Google Flow",
        "start_url": DEFAULT_MAIN_FLOW_URL,
        "html_reference": "",
        "workflow_notes": "",
        "steps": [],
    }
    if not os.path.isfile(CUSTOM_WORKFLOW_PATH):
        return default_wf
    try:
        with open(CUSTOM_WORKFLOW_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            default_wf.update(saved)
    except Exception:
        pass
    if not isinstance(default_wf.get("steps"), list):
        default_wf["steps"] = []
    default_wf["start_url"] = str(default_wf.get("start_url") or DEFAULT_MAIN_FLOW_URL).strip() or DEFAULT_MAIN_FLOW_URL
    return default_wf


def save_custom_flow_workflow(payload: dict[str, Any]) -> dict[str, Any]:
    _ensure_affiliate_on_syspath()
    from modules.automation.flow_custom_runner import VALID_CUSTOM_ACTIONS, parse_html_to_selector

    current = load_custom_flow_workflow()
    data = payload or {}
    if "name" in data:
        current["name"] = str(data.get("name") or "Giao diện chính Google Flow").strip() or "Giao diện chính Google Flow"
    if "start_url" in data:
        current["start_url"] = str(data.get("start_url") or "").strip() or DEFAULT_MAIN_FLOW_URL
    if "html_reference" in data:
        current["html_reference"] = str(data.get("html_reference") or "")
    if "workflow_notes" in data:
        current["workflow_notes"] = str(data.get("workflow_notes") or "")
    if "steps" in data and isinstance(data["steps"], list):
        cleaned_steps: list[dict[str, Any]] = []
        for idx, raw in enumerate(data["steps"], start=1):
            if not isinstance(raw, dict):
                continue
            act = str(raw.get("action") or "click").strip()
            if act not in VALID_CUSTOM_ACTIONS:
                act = "click"
            html_snip = str(raw.get("html_snippet") or "")
            sel = str(raw.get("selector") or "").strip()
            mtxt = str(raw.get("match_text") or "").strip()
            if (not sel and not mtxt) and html_snip.strip():
                parsed = parse_html_to_selector(html_snip)
                sel = parsed["selector"]
                mtxt = parsed["match_text"]
            try:
                raw_wait = raw.get("wait_after_sec")
                wait_after = max(0.0, float(2.0 if raw_wait is None or raw_wait == "" else raw_wait))
            except (TypeError, ValueError):
                wait_after = 2.0
            try:
                timeout_sec = max(1.0, float(raw.get("timeout_sec", 30.0) or 30.0))
            except (TypeError, ValueError):
                timeout_sec = 30.0
            cleaned_steps.append(
                {
                    "id": str(raw.get("id") or f"step_{idx}_{uuid.uuid4().hex[:5]}"),
                    "label": str(raw.get("label") or f"Bước {idx}").strip() or f"Bước {idx}",
                    "action": act,
                    "html_snippet": html_snip,
                    "selector": sel,
                    "match_text": mtxt,
                    "value": str(raw.get("value") or ""),
                    "wait_after_sec": wait_after,
                    "timeout_sec": timeout_sec,
                    "optional": bool(raw.get("optional", False)),
                    "requires": str(raw.get("requires") or "").strip(),
                }
            )
        current["steps"] = cleaned_steps
    _atomic_write_json(CUSTOM_WORKFLOW_PATH, current)
    return current


def parse_flow_html_snippet(html_snippet: str) -> dict[str, str]:
    _ensure_affiliate_on_syspath()
    from modules.automation.flow_custom_runner import parse_html_to_selector

    return parse_html_to_selector(html_snippet)


def parse_scene_prompts(prompt_text: str, outfit: str = "") -> list[str]:
    """Split multi-scene prompt (`--- CẢNH 1 ---`) or return a single clean prompt."""
    raw = str(prompt_text or "").strip()
    outfit_clean = str(outfit or "").strip()

    if re.search(r"---\s*CẢNH\s*\d+\s*---", raw, flags=re.IGNORECASE):
        parts = re.split(r"---\s*CẢNH\s*\d+\s*---", raw, flags=re.IGNORECASE)
        scenes = [p.strip() for p in parts[1:] if p.strip()]
    else:
        scenes = [raw] if raw else []

    if outfit_clean and scenes:
        # Only append outfit if it isn't already mentioned and isn't the generic UI placeholder
        if outfit_clean.lower() not in scenes[0].lower():
            scenes = [f"{s}\nOutfit / style: {outfit_clean}" for s in scenes]
    return scenes


def _normalize_video_scene_prompts(raw_scenes: Any, video_prompt_fallback: str, clip_count: int) -> list[str]:
    """Return exact-length `clip_count` list preserving empty `""` slots for Gemini completion."""
    n = max(1, int(clip_count or 1))
    if isinstance(raw_scenes, list) and len(raw_scenes) > 0:
        slots = [str(x or "").strip() for x in raw_scenes[:n]]
        if len(slots) < n:
            slots.extend([""] * (n - len(slots)))
        return slots
    vp = str(video_prompt_fallback or "").strip()
    if re.search(r"---\s*CẢNH\s*\d+\s*---", vp, flags=re.IGNORECASE):
        parts = re.split(r"---\s*CẢNH\s*\d+\s*---", vp, flags=re.IGNORECASE)
        slots = [p.strip() for p in parts[1 : 1 + n]]
        if len(slots) < n:
            slots.extend([""] * (n - len(slots)))
        return slots
    return ([vp] + [""] * (n - 1)) if vp else [""] * n


def _strip_scene_heading(text: str) -> str:
    s = str(text or "").strip()
    s = re.sub(r"^(?:---\s*)?(?:cảnh|scene)\s*\d+(?:\s*\([^)]*\))?\s*(?:---|:|-|–|—)\s*", "", s, flags=re.IGNORECASE)
    return s.strip()


def _normalize_product_rel_path(raw: Any, default_subdir: str = "garments") -> str:
    clean = str(raw or "").strip().replace("\\", "/").lstrip("/")
    if not clean or clean == "Mặc định":
        return ""
    if "/" in clean:
        subdir, filename = clean.split("/", 1)
        if subdir not in VALID_INPUT_SUBDIRS:
            raise ValueError(f"Thư mục sản phẩm không hợp lệ: {subdir}")
        base = os.path.basename(filename)
        if not base:
            return ""
        return f"{subdir}/{base}"
    base = os.path.basename(clean)
    return f"{default_subdir}/{base}" if base else ""


def load_product_info_map() -> dict[str, dict[str, str]]:
    """Load garment/product metadata keyed by rel_path (e.g. 'garments/ao.webp')."""
    with _PRODUCT_INFO_LOCK:
        if not os.path.isfile(PRODUCT_INFO_PATH):
            return {}
        try:
            with open(PRODUCT_INFO_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            return {}
        if not isinstance(raw, dict):
            return {}
        out: dict[str, dict[str, str]] = {}
        for k, v in raw.items():
            try:
                norm_k = _normalize_product_rel_path(k)
            except ValueError:
                continue
            if not norm_k:
                continue
            if isinstance(v, dict):
                info = str(v.get("info") or "").strip()[:4000]
                updated_at = str(v.get("updated_at") or "").strip()
            else:
                info = str(v or "").strip()[:4000]
                updated_at = ""
            if info:
                out[norm_k] = {"info": info, "updated_at": updated_at}
        return out


def get_product_info(rel_path: Any) -> str:
    try:
        norm_k = _normalize_product_rel_path(rel_path)
    except ValueError:
        return ""
    if not norm_k:
        return ""
    return str(load_product_info_map().get(norm_k, {}).get("info") or "")


def save_product_info(rel_path: Any, info: Any) -> dict[str, dict[str, str]]:
    norm_k = _normalize_product_rel_path(rel_path)
    if not norm_k:
        raise ValueError("Thiếu đường dẫn ảnh sản phẩm để lưu thông tin.")
    cleaned = str(info or "").strip()[:4000]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _PRODUCT_INFO_LOCK:
        data = load_product_info_map()
        if cleaned:
            data[norm_k] = {"info": cleaned, "updated_at": now_str}
        else:
            data.pop(norm_k, None)
        _atomic_write_json(PRODUCT_INFO_PATH, data)
        return dict(data)


def save_product_info_batch(items: dict[str, Any]) -> dict[str, dict[str, str]]:
    if not isinstance(items, dict):
        raise ValueError("Dữ liệu thông tin sản phẩm không hợp lệ.")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _PRODUCT_INFO_LOCK:
        data = load_product_info_map()
        for raw_k, raw_v in items.items():
            norm_k = _normalize_product_rel_path(raw_k)
            if not norm_k:
                continue
            cleaned = str(raw_v or "").strip()[:4000]
            if cleaned:
                data[norm_k] = {"info": cleaned, "updated_at": now_str}
            else:
                data.pop(norm_k, None)
        _atomic_write_json(PRODUCT_INFO_PATH, data)
        return dict(data)


def delete_product_info(rel_path: Any) -> None:
    try:
        norm_k = _normalize_product_rel_path(rel_path)
    except ValueError:
        return
    if not norm_k:
        return
    with _PRODUCT_INFO_LOCK:
        data = load_product_info_map()
        if norm_k in data:
            data.pop(norm_k, None)
            _atomic_write_json(PRODUCT_INFO_PATH, data)


def _guess_image_mime(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(ext, "image/jpeg")


def _load_gemini_image_part(rel_or_abs: str, default_subdir: str = "garments"):
    """Load an image file as a google.genai Part (or None if missing/too large)."""
    clean = str(rel_or_abs or "").strip()
    if not clean or clean == "Mặc định":
        return None
    path = clean if os.path.isabs(clean) else resolve_input_media_path(clean, default_subdir)
    if not path or not os.path.isfile(path):
        return None
    try:
        if os.path.getsize(path) > 10 * 1024 * 1024:
            return None
        with open(path, "rb") as fh:
            raw = fh.read()
        if not raw:
            return None
    except OSError:
        return None
    from google.genai import types

    return types.Part.from_bytes(data=raw, mime_type=_guess_image_mime(path))


def _call_gemini_json(
    *,
    contents: list[Any],
    schema: Any,
    purpose: str,
    model_chain: tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash"),
    on_model_try: Any = None,
) -> dict[str, Any]:
    if PROJECT_ROOT not in sys.path:
        sys.path.insert(0, PROJECT_ROOT)
    from google import genai
    from google.genai import types
    from shared.core.gemini_keys import (
        GeminiKeyRotatableError,
        execute_with_gemini_keys,
        is_gemini_key_rotatable_error,
    )

    def _run_with_key(api_key: str) -> dict[str, Any]:
        client = genai.Client(api_key=api_key)
        gen_cfg = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
        )
        last_model_err: Exception | None = None
        for model_name in model_chain:
            if callable(on_model_try):
                try:
                    on_model_try(model_name)
                except Exception:
                    pass
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=gen_cfg,
                )
                parsed = json.loads(response.text or "{}")
                if isinstance(parsed, dict):
                    return parsed
                raise RuntimeError(f"Gemini ({model_name}) trả về JSON không hợp lệ.")
            except GeminiKeyRotatableError:
                raise
            except Exception as exc:
                msg = str(exc)
                low = msg.lower()
                if any(
                    tok in low
                    for tok in ("404", "not_found", "no longer available", "503", "unavailable", "overloaded")
                ):
                    last_model_err = exc
                    continue
                status_code = 429 if "429" in msg or "quota" in low else (403 if "403" in msg else 0)
                should_rot, reason, cd_sec = is_gemini_key_rotatable_error(status_code, msg[:240])
                if should_rot or any(
                    tok in low for tok in ("429", "quota", "resource_exhausted", "api_key_invalid", "403")
                ):
                    raise GeminiKeyRotatableError(
                        msg[:240],
                        status_code=status_code or 429,
                        reason=reason or "quota_or_key_error",
                        cooldown_seconds=cd_sec or 300,
                    ) from exc
                raise
        assert last_model_err is not None
        raise last_model_err

    return execute_with_gemini_keys(_run_with_key, purpose=purpose)


def describe_garment_product_info(garment_ref: str) -> dict[str, Any]:
    """Use Gemini Vision to analyze a garment photo and draft concise Vietnamese product info."""
    norm_k = _normalize_product_rel_path(garment_ref, default_subdir="garments")
    if not norm_k:
        raise ValueError("Chưa chọn ảnh quần áo để AI phân tích.")
    img_part = _load_gemini_image_part(norm_k, "garments")
    if img_part is None:
        raise FileNotFoundError(f"Không tìm thấy ảnh sản phẩm: {norm_k}")

    from google.genai import types

    prompt = (
        "Hãy quan sát kỹ ảnh trang phục/sản phẩm thời trang này và viết 1 đoạn thông tin sản phẩm ngắn gọn, "
        "thực tế bằng tiếng Việt (3–5 ý gọn trên 1–3 dòng) để dùng làm tài liệu tạo video review bán hàng Affiliate:\n"
        "- Tên loại sản phẩm & màu sắc chính\n"
        "- Kiểu dáng / form dáng (ôm, suông, chữ A, cổ vuông, tay bồng...)\n"
        "- Chất liệu vải & chi tiết nổi bật nhìn thấy trên ảnh (nút, bèo, ren, họa tiết, đường may...)\n"
        "- Gợi ý dịp mặc / phong cách (đi làm, đi chơi, dự tiệc, dạo phố...)\n"
        "KHÔNG bịa giá tiền hay thương hiệu nếu không thấy trên ảnh. KHÔNG dùng markdown ** hay tiêu đề thừa."
    )
    schema = types.Schema(
        type=types.Type.OBJECT,
        properties={
            "info": types.Schema(
                type=types.Type.STRING,
                description="Mô tả thông tin sản phẩm ngắn gọn bằng tiếng Việt",
            )
        },
        required=["info"],
    )
    try:
        res = _call_gemini_json(
            contents=[img_part, prompt],
            schema=schema,
            purpose="Affiliate Describe Garment Product",
        )
    except Exception as exc:
        raise RuntimeError(f"Gemini không phân tích được ảnh sản phẩm: {exc}") from exc
    info_text = str(res.get("info") or "").strip()[:4000]
    if not info_text:
        raise RuntimeError("Gemini trả về thông tin sản phẩm trống.")
    return {"status": "success", "rel_path": norm_k, "info": info_text}


def _estimate_spoken_vi_word_budget(unit_sec: int) -> tuple[int, int, str]:
    """Return `(min_words, max_words, sentence_hint)` calibrated to ~4.8 syllables/sec + natural breaths for 3-15s."""
    sec = _normalize_flow_video_clip_seconds(unit_sec)
    # Empirically validated on Google Flow: ~64–74 Vietnamese words fills a 15s clip cleanly at ~4.8 syllables/sec
    # with brief natural breath intakes (~4.25–4.95 words/sec effective pace across all 3s–15s durations).
    min_words = max(12, int(round(sec * 4.25)))
    max_words = max(min_words + 4, int(round(sec * 4.95)))
    if sec <= 4:
        sent_hint = "1 câu ngắn"
    elif sec <= 7:
        sent_hint = "1–2 câu ngắn (14–20 tiếng/câu)"
    elif sec <= 10:
        sent_hint = "2–3 câu ngắn (14–22 tiếng/câu)"
    else:
        sent_hint = "3–4 câu ngắn (15–22 tiếng/câu)"
    return min_words, max_words, sent_hint


def _orientation_label_for_ratio(aspect_ratio: str) -> str:
    r = str(aspect_ratio or "9:16").strip()
    if r == "1:1":
        return "square"
    m = re.match(r"^\s*(\d+)\s*:\s*(\d+)\s*$", r)
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        if w > h:
            return "horizontal"
        if h > w:
            return "vertical"
    return "vertical"


def _is_auto_character_voice(voice_raw: str) -> bool:
    """Return True when the user chose not to pick a fixed Flow voice (auto-match voice to the on-screen model)."""
    v = str(voice_raw or "").strip().lower()
    return v in {"", "__none__", "none", "auto"}


def _age_en_label(age_group: str = "Người lớn") -> str:
    age_l = str(age_group or "").strip().lower()
    if "trẻ em" in age_l:
        return "child"
    if "người già" in age_l:
        return "mature older"
    return "young"


def _describe_voice_for_audio_block(voice_raw: str, age_group: str = "Người lớn") -> str:
    """Turn a Flow voice label (e.g. 'Algenib — Nam, trầm khàn, tông thấp') into a clean English Audio description."""
    v = str(voice_raw or "").strip()
    age_en = _age_en_label(age_group)
    if _is_auto_character_voice(v):
        return f"natural conversational {age_en} Vietnamese voice matching the on-screen model's exact gender and age"

    # Look up English tone from FLOW_VOICE_CATALOG when matching a known Flow voice
    eng_desc = ""
    try:
        _ensure_affiliate_on_syspath()
        from modules.automation.flow_custom_runner import FLOW_VOICE_CATALOG, extract_flow_voice_name

        vname = extract_flow_voice_name(v)
        if vname:
            for cname, en_d, _ in FLOW_VOICE_CATALOG:
                if cname.lower() == vname.lower():
                    eng_desc = en_d
                    break
    except Exception:
        pass

    gender_en = "person"
    if eng_desc.lower().startswith("female") or re.search(r"\bnữ\b", v, re.IGNORECASE):
        gender_en = "female"
    elif eng_desc.lower().startswith("male") or re.search(r"\bnam\b", v, re.IGNORECASE):
        gender_en = "male"

    tone_tail = ""
    if eng_desc:
        parts = [p.strip() for p in eng_desc.split(",")[1:] if p.strip()]
        if parts:
            tone_tail = f" ({', '.join(parts)})"
    elif "—" in v:
        vi_tail = v.split("—", 1)[1].strip()
        if vi_tail:
            tone_tail = f" ({vi_tail})"

    return f"natural conversational {age_en} Vietnamese {gender_en} voice{tone_tail}"


def _extract_spoken_vi_dialogue(scene_text: str) -> str:
    """Extract Vietnamese spoken dialogue text (prefers `Spoken dialogue (Vietnamese): "..."`)."""
    txt = str(scene_text or "").strip()
    if not txt:
        return ""
    m = re.search(r'Spoken\s+dialogue[^:]*:\s*["“]([^"”]+)["”]', txt, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    quotes = re.findall(r'["“]([^"”]+)["”]', txt)
    if quotes:
        return " ".join(q.strip() for q in quotes if q.strip())
    if ":" in txt:
        return txt.rsplit(":", 1)[1].strip()
    return ""


def _count_spoken_vi_words(scene_text: str) -> int:
    """Count Vietnamese words/syllables of spoken dialogue (prefers `Spoken dialogue (Vietnamese): "..."`)."""
    joined = _extract_spoken_vi_dialogue(scene_text)
    if not joined:
        return 0
    return len(re.findall(r"[^\s.,!?;:\"'“”()\-–—]+", joined))


def _max_spoken_sentence_words(scene_text: str) -> int:
    """Return the word count of the longest single sentence in spoken dialogue (catches run-on stutter risk)."""
    joined = _extract_spoken_vi_dialogue(scene_text)
    if not joined:
        return 0
    max_w = 0
    for seg in re.split(r"[.!?…]+", joined):
        cnt = len(re.findall(r"[^\s.,!?;:\"'“”()\-–—]+", seg))
        if cnt > max_w:
            max_w = cnt
    return max_w


def _sanitize_spoken_audio_phrases(scene_text: str) -> str:
    """Replace Audio phrasing known to trigger Google Flow speech repetition (`continuous speech`, etc.)."""
    txt = str(scene_text or "").strip()
    if not txt:
        return txt
    return re.sub(
        r"\b(?:continuous|non-?stop)\s+speech\b",
        "clear natural pacing with brief breath pauses between sentences, no repeated words",
        txt,
        flags=re.IGNORECASE,
    )


def _scene_motion_pacing_guide(unit_sec: int) -> str:
    if unit_sec <= 5:
        return (
            f"Thời lượng ngắn ({unit_sec}s): chọn đúng 1 hành động tự nhiên phù hợp với sản phẩm và tư thế ảnh gốc "
            f"(thoát khỏi dáng tĩnh ngay lập tức, chuyển động dứt khoát khớp nhịp {unit_sec}s)."
        )
    if unit_sec <= 10:
        return (
            f"Thời lượng vừa ({unit_sec}s): phối hợp 2 động tác liên tiếp tự nhiên phù hợp chính món đồ trong Ảnh 2 "
            f"(thoát khỏi dáng tĩnh ngay đầu clip, khoe chi tiết/phom dáng nổi bật của sản phẩm, kết tự nhiên ở mốc {unit_sec}s)."
        )
    return (
        f"Thời lượng dài ({unit_sec}s): xây dựng 3–4 chuyển động vi mô tự nhiên nối tiếp nhau xuyên suốt trọn {unit_sec}s "
        "(thoát khỏi dáng tĩnh ngay đầu clip, cử chỉ tay và chuyển động cơ thể phù hợp với chính loại trang phục/sản phẩm đó "
        f"như khoe phom, chạm chất liệu, xoay góc hoặc chỉ chi tiết nổi bật), kết mượt mà ở mốc {unit_sec}s mà không bị đứng im."
    )


def generate_affiliate_prompts_with_gemini(
    *,
    model_ref: str = "",
    garment_ref: str = "",
    product_info: str = "",
    age_group: str = "Người lớn",
    aspect_ratio: str = "9:16",
    clip_seconds: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
    scene_count: int = 1,
    speech_mode: str = "silent",
    character_voice: str = "",
    style_note: str = "",
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Generate Flow image-tryon prompt + multi-scene video prompts tuned for 3-15s clips & speech/voice."""
    started_ts = time.monotonic()
    unit_sec = _normalize_flow_video_clip_seconds(clip_seconds)
    n_scenes = max(1, min(4, int(scene_count or 1)))
    mode_speech = "spoken" if str(speech_mode or "").strip().lower() == "spoken" else "silent"
    raw_voice = str(character_voice or "").strip()[:200]
    is_auto_voice = _is_auto_character_voice(raw_voice)
    voice_clean = "" if is_auto_voice else raw_voice
    ratio_clean = str(aspect_ratio or "9:16").strip() or "9:16"
    age_clean = str(age_group or "Người lớn").strip() or "Người lớn"
    extra_note = str(style_note or "").strip()[:600]
    est_gen_sec = 6 + n_scenes * 2 + (5 if mode_speech == "spoken" else 0)

    def _emit(step: int, stage: str, pct: int, label: str, *, eta_sec: int | None = None, model: str = "") -> None:
        if not callable(progress_cb):
            return
        ev: dict[str, Any] = {
            "type": "progress",
            "step": step,
            "total_steps": 4,
            "stage": stage,
            "pct": max(0, min(100, int(pct))),
            "label": label,
            "elapsed_sec": round(max(0.0, time.monotonic() - started_ts), 1),
        }
        if eta_sec is not None:
            ev["eta_sec"] = max(0, int(eta_sec))
        if model:
            ev["model"] = model
        try:
            progress_cb(ev)
        except Exception:
            pass

    _emit(
        1,
        "prepare",
        10,
        "Đang đọc ảnh mẫu, ảnh sản phẩm & thông tin...",
        eta_sec=est_gen_sec,
    )

    info_text = str(product_info or "").strip()
    norm_garment = ""
    if garment_ref:
        try:
            norm_garment = _normalize_product_rel_path(garment_ref, default_subdir="garments")
        except ValueError:
            norm_garment = ""
    if not info_text and norm_garment:
        info_text = get_product_info(norm_garment)

    contents: list[Any] = []
    model_part = _load_gemini_image_part(model_ref, "models") if model_ref else None
    garment_part = _load_gemini_image_part(norm_garment or garment_ref, "garments") if (norm_garment or garment_ref) else None
    media_notes: list[str] = []
    if model_part is not None:
        contents.append("Ảnh 1 (Người mẫu chuẩn):")
        contents.append(model_part)
        media_notes.append("Đã đính kèm Ảnh 1 (người mẫu)")
    if garment_part is not None:
        contents.append("Ảnh 2 (Trang phục / sản phẩm cần mặc & review):")
        contents.append(garment_part)
        media_notes.append("Đã đính kèm Ảnh 2 (sản phẩm)")

    min_words, max_words, sent_hint = _estimate_spoken_vi_word_budget(unit_sec)
    target_mid = (min_words + max_words) // 2
    orient = _orientation_label_for_ratio(ratio_clean)
    age_en = _age_en_label(age_clean)
    voice_en = _describe_voice_for_audio_block(voice_clean, age_clean)
    voice_display = voice_clean if not is_auto_voice else "tự khớp theo giới tính & độ tuổi thật của mẫu trong Ảnh 1"
    pacing_guide = _scene_motion_pacing_guide(unit_sec)

    if mode_speech == "spoken":
        visual_density_rule = (
            f"Với cảnh dài {unit_sec}s, phần mô tả hình ảnh/chuyển động tiếng Anh phải viết ít nhất 2–3 câu rõ diễn tiến đầu → giữa → cuối clip "
            "(KHÔNG viết cụt lủn 1 câu 10–15 từ để nửa sau clip bị rỗng hành động và dễ lặp giọng). "
            if unit_sec >= 8
            else f"Viết rõ 1–2 câu tiếng Anh mô tả diễn tiến cử chỉ dứt khoát khớp trọn {unit_sec}s. "
        )
        if is_auto_voice:
            audio_voice_rule = (
                f"Tự quan sát đúng **giới tính và độ tuổi thật của nhân vật trong Ảnh 1** để ghi chính xác giọng của chính nhân vật đó "
                f"(nếu Ảnh 1 là nam → `natural conversational {age_en} Vietnamese male voice`, nếu Ảnh 1 là nữ → `natural conversational {age_en} Vietnamese female voice`; "
                "TUYỆT ĐỐI KHÔNG gán giọng nữ cho mẫu nam hay giọng nam cho mẫu nữ), "
            )
        else:
            audio_voice_rule = (
                f"Giọng `{voice_en}` (KHÔNG ghi tên mã giọng kiểu '{voice_clean.split('—')[0].strip()}'), "
            )
        speech_block = (
            f"CHẾ ĐỘ VIDEO: REVIEW CÓ NÓI ({voice_display}) — {unit_sec} giây/cảnh.\n"
            "QUY TẮC ÁP ĐẶT:\n"
            f"1. **Lời thoại đủ số giây & chống lặp chữ (BẮT BUỘC):** Với mỗi cảnh dài ĐÚNG {unit_sec} giây (tốc độ đọc ~4.8 tiếng/giây + lấy hơi ngắn), "
            f"phần lời thoại tiếng Việt đặt cuối mỗi cảnh dưới dạng `Spoken dialogue (Vietnamese): \"...\"` PHẢI dài trong khoảng **{min_words}–{max_words} tiếng/từ tiếng Việt** "
            f"(mục tiêu ~{target_mid} tiếng, chia thành {sent_hint}) để nói xuyên suốt hết {unit_sec}s — không ngắn hơn {min_words} tiếng và không vượt quá {max_words} tiếng.\n"
            "   - **Chống vấp/lặp chữ trên Google Flow:** Ngắt câu gọn gàng bằng dấu chấm `.` — mỗi câu chỉ dài **14–22 tiếng** (tuyệt đối KHÔNG viết câu lê thê >24 tiếng trước dấu chấm). "
            "Không lặp lại cùng từ nhấn mạnh ở hai vế gần nhau (tránh kiểu `cực kỳ ... cực tốt`, `rất ... rất ...`), tránh kéo đuôi từ đệm dài (`luôn đó ạ`, `nha mọi người ơi`). "
            "Nội dung bám sát Thông tin sản phẩm & Ảnh 2, không lặp ý giữa các cảnh.\n"
            f"2. **Cảnh & sự liền mạch:** Viết chỉ đạo hình ảnh, chuyển động và khối `Audio:` bằng tiếng Anh rõ ràng (đúng {unit_sec}s, {orient} {ratio_clean}). "
            "Bám đúng bối cảnh, ánh sáng, phong cách, nhân vật và trang phục thật trong Ảnh 1 & Ảnh 2 (không tự đổi nền hay áp cứng phong cách khác). "
            + (
                "Cảnh 1 bắt đầu từ ảnh tham chiếu; các cảnh sau nối tiếp trực tiếp từ khung hình cuối (`exact last frame`) của cảnh trước.\n"
                if n_scenes > 1
                else "Bắt đầu trực tiếp từ ảnh tham chiếu.\n"
            )
            + f"3. **Chuyển động & nhân vật trực tiếp nói vào camera (BẮT BUỘC):** {pacing_guide} {visual_density_rule}"
            "Trong phần mô tả hình ảnh tiếng Anh PHẢI ghi rõ **chính người mẫu trong khung hình đang trực tiếp nói vào ống kính** (`speaking directly into the camera throughout the clip with natural mouth and jaw movement and crisp, accurate lip-sync matching every spoken word — strictly on-camera direct speech, NOT silently smiling with off-screen voiceover`). "
            "Thoát khỏi tư thế tĩnh ngay đầu cảnh, cử chỉ tay/cơ thể và biểu cảm tự nhiên phù hợp chính loại sản phẩm trong ảnh, "
            "chuyển động liên tục song song với lời nói tới hết giây cuối (không đứng yên).\n"
            f"4. **Âm thanh (`Audio:`):** {audio_voice_rule}"
            "**bắt buộc là tiếng nói trực tiếp của chính nhân vật đang xuất hiện trên khung hình (`on-camera direct speech from the model in the frame, strictly no off-screen narrator or voiceover`)**, "
            "nhịp nói rõ ràng ~4.8 syllables/sec có lấy hơi ngắn tự nhiên giữa các câu (`clear natural pacing with brief breath pauses between sentences, no stutter, no repeated words, no background music`), "
            "TUYỆT ĐỐI KHÔNG dùng cụm `continuous speech` (dễ khiến AI đọc lặp lại từ giữa câu), âm thanh khớp không gian thực tế của ảnh"
            + (", giữ liền mạch cùng giọng từ cảnh trước (`seamless vocal continuity`).\n" if n_scenes > 1 else ".\n")
        )
    else:
        speech_block = (
            f"CHẾ ĐỘ VIDEO: REVIEW KHÔNG NÓI — {unit_sec} giây/cảnh.\n"
            "QUY TẮC ÁP ĐẶT:\n"
            f"1. **Không thoại (BẮT BUỘC):** Miệng khép tự nhiên hoặc mỉm cười nhẹ (`strictly no talking, no lip movement`), "
            "khối `Audio:` chỉ giữ âm thanh môi trường tự nhiên tương ứng với bối cảnh ảnh (`zero speech, zero voiceover, no background music`).\n"
            f"2. **Cảnh & sự liền mạch:** Viết mỗi cảnh bằng tiếng Anh rõ ràng (đúng {unit_sec}s, {orient} {ratio_clean}), giữ đúng 100% bối cảnh, ánh sáng, phong cách, "
            "nhân vật và trang phục thật trong Ảnh 1 & Ảnh 2. "
            + (
                "Cảnh 1 bắt đầu từ ảnh tham chiếu; các cảnh sau nối tiếp trực tiếp từ khung hình cuối (`exact last frame`) của cảnh trước.\n"
                if n_scenes > 1
                else "Bắt đầu trực tiếp từ ảnh tham chiếu.\n"
            )
            + f"3. **Chuyển động của mẫu:** {pacing_guide} Thoát khỏi tư thế tĩnh ngay đầu cảnh, chuyển động và cử chỉ mượt mà xuyên suốt hết {unit_sec}s "
            "phù hợp đúng loại trang phục/sản phẩm để làm nổi bật form dáng, chất liệu và chi tiết trong Thông tin sản phẩm.\n"
        )

    info_block = (
        f"THÔNG TIN SẢN PHẨM CẦN LÀM NỔI BẬT:\n{info_text}\n\n"
        if info_text
        else "THÔNG TIN SẢN PHẨM: Chưa nhập chữ — hãy bám sát chi tiết trang phục, màu sắc, cổ áo, họa tiết, phom dáng quan sát được trên Ảnh 2.\n\n"
    )
    style_block = f"Ghi chú phong cách thêm từ người dùng: {extra_note}\n\n" if extra_note else ""

    instruction = (
        f"Bạn là chuyên gia đạo diễn & viết prompt video Affiliate UGC thời trang chuẩn cho Google Flow.\n"
        f"Thông số video:\n"
        f"- Tổng số cảnh: {n_scenes} cảnh liên tiếp (mỗi cảnh dài ĐÚNG {unit_sec} giây, tổng ~{n_scenes * unit_sec} giây).\n"
        f"- Tỷ lệ khung hình: {ratio_clean} ({orient}) · Nhóm mẫu: {age_clean}.\n"
        f"- Dữ liệu ảnh: {', '.join(media_notes) if media_notes else 'Chưa đính kèm ảnh'}.\n"
        f"- Pacing guide: {pacing_guide}\n\n"
        f"{info_block}"
        f"{speech_block}\n"
        f"{style_block}"
        "YÊU CẦU BẮT BUỘC:\n"
        "1. `image_prompt`: 1 câu tiếng Việt ngắn gọn để Google Flow ghép trang phục từ ảnh thứ hai lên đúng người mẫu ảnh thứ nhất (giữ nguyên khuôn mặt, tóc, vóc dáng, bối cảnh và ánh sáng gốc, tỷ lệ "
        f"{ratio_clean}, nhóm mẫu {age_clean}).\n"
        f"2. `scenes`: mảng gồm ĐÚNG {n_scenes} chuỗi (từ Cảnh 1 đến Cảnh {n_scenes}).\n"
        "   - Mọi cảnh PHẢI giữ nguyên tuyệt đối bối cảnh, ánh sáng, khuôn mặt/tóc/vóc dáng nhân vật và trang phục (không đổi nền, không đổi đồ, không thêm đạo cụ lạ).\n"
        "   - Mỗi cảnh là 1 đoạn 1 dòng liền mạch (KHÔNG chứa ký tự xuống dòng \\n bên trong 1 cảnh, KHÔNG ghi 'Cảnh 1:', 'Clip 1:', '--- CẢNH 1 ---', dấu gạch đầu dòng hay markdown).\n"
        f"3. Trả về đúng JSON object {{\"image_prompt\": \"...\", \"scenes\": [...]}}."
    )
    contents.append(instruction)

    from google.genai import types

    schema = types.Schema(
        type=types.Type.OBJECT,
        properties={
            "image_prompt": types.Schema(
                type=types.Type.STRING,
                description="Prompt ghép ảnh người mẫu mặc sản phẩm",
            ),
            "scenes": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(type=types.Type.STRING),
                description=f"Đúng {n_scenes} prompt chuyển động cho từng cảnh {unit_sec}s",
            ),
        },
        required=["image_prompt", "scenes"],
    )

    _emit(
        2,
        "generate",
        30,
        f"Đang gửi sang Gemini tạo {n_scenes} cảnh × {unit_sec}s...",
        eta_sec=max(4, est_gen_sec - 1),
    )

    def _call_gemini_tracked(
        *,
        contents_arg: list[Any],
        purpose_arg: str,
        step_num: int,
        stage_name: str,
        pct_val: int,
        label_fn: Any,
        eta_val: int,
    ) -> dict[str, Any]:
        call_kwargs: dict[str, Any] = {
            "contents": contents_arg,
            "schema": schema,
            "purpose": purpose_arg,
        }
        if callable(progress_cb):
            import inspect

            try:
                sig = inspect.signature(_call_gemini_json)
                accepts_hook = "on_model_try" in sig.parameters
            except Exception:
                accepts_hook = False
            if accepts_hook:
                call_kwargs["on_model_try"] = lambda m_name: _emit(
                    step_num,
                    stage_name,
                    pct_val,
                    label_fn(m_name),
                    eta_sec=eta_val,
                    model=m_name,
                )
        return _call_gemini_json(**call_kwargs)

    try:
        res = _call_gemini_tracked(
            contents_arg=contents,
            purpose_arg="Affiliate Generate Prompts",
            step_num=2,
            stage_name="generate",
            pct_val=36,
            label_fn=lambda m_name: f"Gemini ({m_name}) đang phân tích ảnh & viết {n_scenes} cảnh × {unit_sec}s...",
            eta_val=max(4, est_gen_sec - 2),
        )
    except Exception as exc:
        raise RuntimeError(f"Không thể gọi Gemini tạo prompt: {exc}") from exc

    raw_scenes = res.get("scenes")
    if not isinstance(raw_scenes, list) or len(raw_scenes) < n_scenes:
        got = len(raw_scenes) if isinstance(raw_scenes, list) else 0
        raise RuntimeError(f"Gemini trả về thiếu cảnh ({got}/{n_scenes}).")
    cleaned_scenes: list[str] = []
    for idx in range(n_scenes):
        one = _strip_scene_heading(str(raw_scenes[idx] or ""))
        one = re.sub(r"\s*\r?\n\s*", " ", one).strip()
        if not one:
            raise RuntimeError(f"Gemini trả về prompt trống ở cảnh {idx + 1}.")
        cleaned_scenes.append(one)
    img_prompt = re.sub(r"\s*\r?\n\s*", " ", str(res.get("image_prompt") or "")).strip()

    # Enforce spoken dialogue length + anti-stutter sentence structure: sanitize risky Audio phrases and run 1
    # targeted calibration pass if any scene misses `min_words..max_words` or has a >26-word run-on sentence.
    did_calibrate = False
    if mode_speech == "spoken":
        cleaned_scenes = [_sanitize_spoken_audio_phrases(sc) for sc in cleaned_scenes]
        adjust_report: list[str] = []
        for idx, sc in enumerate(cleaned_scenes, start=1):
            w_cnt = _count_spoken_vi_words(sc)
            max_sent = _max_spoken_sentence_words(sc)
            issues: list[str] = []
            if w_cnt < min_words:
                issues.append(
                    f"hiện chỉ có {w_cnt} tiếng (QUÁ NGẮN cho {unit_sec}s, thiếu ít nhất {min_words - w_cnt} tiếng; mở rộng lên ĐỦ {min_words}–{max_words} tiếng)"
                )
            elif w_cnt > max_words + 6:
                issues.append(
                    f"hiện có {w_cnt} tiếng (HƠI DÀI cho {unit_sec}s, dễ bị cắt chữ cuối; rút gọn về ĐÚNG {min_words}–{max_words} tiếng)"
                )
            if max_sent > 26:
                issues.append(
                    f"có câu kéo dài tới {max_sent} tiếng trước dấu chấm (dễ gây lặp chữ/vấp giọng trên Flow; tách lại thành các câu ngắn gọn 14–22 tiếng/câu ngăn bằng dấu chấm `.`, bỏ từ đệm thừa/lặp)"
                )
            if issues:
                adjust_report.append(f"- Cảnh {idx}: " + "; ".join(issues) + ".")
        if adjust_report:
            did_calibrate = True
            _emit(
                3,
                "calibrate",
                70,
                f"Đang hậu kiểm & tinh chỉnh lời thoại ({len(adjust_report)}/{n_scenes} cảnh — đủ giây & chống lặp chữ)...",
                eta_sec=max(4, 3 + n_scenes * 2),
            )
            cal_prompt = (
                f"CHẾ ĐỘ REVIEW CÓ NÓI ({voice_display}) — Tổng số cảnh: {n_scenes} (mỗi cảnh dài ĐÚNG {unit_sec} giây).\n"
                f"{info_block}"
                "Một số cảnh vừa tạo có lời thoại chưa khớp ngưỡng chuẩn Google Flow (~4.8 tiếng/giây, câu ngắn gọn chống lặp chữ):\n"
                + "\n".join(adjust_report)
                + "\n\nDanh sách prompt hiện tại:\n"
                + "\n".join(f"{i + 1}. {sc}" for i, sc in enumerate(cleaned_scenes))
                + "\n\nYÊU CẦU HIỆU CHỈNH BẮT BUỘC:\n"
                f"1. Trả về ĐÚNG {n_scenes} cảnh trong JSON `{{\"image_prompt\": ..., \"scenes\": [...]}}` (giữ nguyên `image_prompt`).\n"
                f"2. GIỮ NGUYÊN toàn bộ cấu trúc hình ảnh (nhân vật tự nói trực tiếp vào ống kính khớp khẩu hình), chuyển động và khối `Audio:` (không dùng cụm `continuous speech`), CHỈ điều chỉnh phần `Spoken dialogue (Vietnamese): \"...\"` của các cảnh cần sửa sao cho mỗi cảnh đạt ĐÚNG {min_words}–{max_words} tiếng (mục tiêu ~{target_mid} tiếng, {sent_hint}, mỗi câu tối đa 22 tiếng ngăn bằng dấu chấm `.`, không lặp từ nhấn mạnh gần nhau).\n"
                "3. KHÔNG ghi 'Cảnh 1:', 'Clip 1:', KHÔNG xuống dòng bên trong 1 cảnh."
            )
            try:
                exp_res = _call_gemini_tracked(
                    contents_arg=[cal_prompt],
                    purpose_arg="Affiliate Expand Spoken Prompts",
                    step_num=3,
                    stage_name="calibrate",
                    pct_val=76,
                    label_fn=lambda m_name: f"Gemini ({m_name}) đang cân chỉnh độ dài lời thoại & ngắt câu ngắn...",
                    eta_val=max(3, 2 + n_scenes * 2),
                )
                exp_raw = exp_res.get("scenes")
                if isinstance(exp_raw, list) and len(exp_raw) >= n_scenes:
                    def _penalty(sc_txt: str) -> tuple[int, int]:
                        wc = _count_spoken_vi_words(sc_txt)
                        word_dist = 0 if (min_words <= wc <= max_words) else ((min_words - wc) if wc < min_words else (wc - max_words))
                        sent_over = max(0, _max_spoken_sentence_words(sc_txt) - 24)
                        return (word_dist, sent_over)

                    for idx in range(n_scenes):
                        cand = _strip_scene_heading(str(exp_raw[idx] or ""))
                        cand = _sanitize_spoken_audio_phrases(re.sub(r"\s*\r?\n\s*", " ", cand).strip())
                        if not cand:
                            continue
                        if _count_spoken_vi_words(cand) > 0 and _penalty(cand) < _penalty(cleaned_scenes[idx]):
                            cleaned_scenes[idx] = cand
            except Exception:
                pass
        else:
            _emit(
                3,
                "calibrate",
                92,
                "Lời thoại đạt chuẩn ngay lần đầu (đủ giây · ngắt câu gọn)",
                eta_sec=1,
            )
    else:
        _emit(
            3,
            "calibrate",
            92,
            "Đang hoàn thiện & định dạng prompt từng cảnh...",
            eta_sec=1,
        )

    elapsed_sec = round(max(0.1, time.monotonic() - started_ts), 1)
    _emit(
        4,
        "done",
        100,
        f"Hoàn tất tạo {n_scenes} cảnh × {unit_sec}s trong {elapsed_sec}s!",
        eta_sec=0,
    )

    return {
        "status": "success",
        "image_prompt": img_prompt,
        "scenes": cleaned_scenes,
        "motion_prompt_multiline": "\n".join(cleaned_scenes),
        "used_product_info": info_text,
        "clip_seconds": unit_sec,
        "scene_count": n_scenes,
        "speech_mode": mode_speech,
        "character_voice": voice_clean if mode_speech == "spoken" else "",
        "elapsed_sec": elapsed_sec,
        "calibrated": did_calibrate,
    }


def complete_missing_scene_prompts(
    scene_prompts: list[str],
    *,
    aspect_ratio: str = "9:16",
    image_prompt: str = "",
    age_group: str = "Người lớn",
    clip_seconds: int = 8,
    product_info: str = "",
    speech_mode: str = "silent",
    character_voice: str = "",
) -> list[str]:
    """Fill empty slots in `scene_prompts` via Gemini while preserving user-provided slots verbatim."""
    slots = [str(s or "").strip() for s in (scene_prompts or [])]
    total = len(slots)
    if total == 0:
        return []
    if not any(slots):
        raise ValueError("Phải có ít nhất 1 prompt cảnh để tạo video.")
    missing_indices = [i for i, s in enumerate(slots) if not s]
    if not missing_indices:
        return list(slots)

    scene_lines = []
    for i, s in enumerate(slots):
        t_start = i * clip_seconds
        t_end = (i + 1) * clip_seconds
        if s:
            scene_lines.append(f"- Cảnh {i + 1} ({t_start}-{t_end}s) [ĐÃ NHẬP — GIỮ NGUYÊN]: {s}")
        else:
            scene_lines.append(f"- Cảnh {i + 1} ({t_start}-{t_end}s) [TRỐNG — CẦN VIẾT]")

    img_ctx = str(image_prompt or "").strip()
    ctx_block = f"Mô tả ảnh gốc (mẫu + trang phục + bối cảnh): {img_ctx}\n" if img_ctx else ""
    info_clean = str(product_info or "").strip()
    if info_clean:
        ctx_block += f"Thông tin sản phẩm cần làm nổi bật: {info_clean}\n"
    orient_c = _orientation_label_for_ratio(aspect_ratio)
    pacing_c = _scene_motion_pacing_guide(clip_seconds)
    if str(speech_mode or "").strip().lower() == "spoken":
        v_raw = str(character_voice or "").strip()
        is_auto_v = _is_auto_character_voice(v_raw)
        v_en = (
            "the exact same on-screen model's natural conversational Vietnamese voice matching their gender and age from the previous scene"
            if is_auto_v
            else _describe_voice_for_audio_block(v_raw, age_group)
        )
        min_w, max_w, sent_hint = _estimate_spoken_vi_word_budget(clip_seconds)
        visual_density_c = (
            f"Với cảnh dài {clip_seconds}s, viết ít nhất 2–3 câu tiếng Anh rõ diễn tiến chuyển động đầu → giữa → cuối clip (không viết cụt lủn 1 câu). "
            if clip_seconds >= 8
            else ""
        )
        ctx_block += (
            f"Chế độ review CÓ NÓI trực tiếp xuyên suốt trọn vẹn {clip_seconds}s ({orient_c} {aspect_ratio}):\n"
            f"- Viết phần chỉ đạo hình ảnh, chuyển động nối tiếp từ exact last frame cảnh trước (giữ đúng bối cảnh, ánh sáng, phong cách và sản phẩm của cảnh đã nhập — KHÔNG áp cứng 1 bối cảnh cố định) và ghi rõ chính người mẫu trên khung hình đang nói trực tiếp vào ống kính khớp khẩu hình (`speaking directly into the camera with crisp, accurate lip-sync — strictly on-camera speech, NOT off-screen voiceover`). {visual_density_c}\n"
            f"- Khối `Audio:`: giữ liền mạch cùng giọng `{v_en}` (tiếng nói trực tiếp của chính nhân vật trên khung hình, KHÔNG phải thuyết minh ngoài hình), nhịp nói rõ ~4.8 syllables/sec có lấy hơi ngắn tự nhiên giữa các câu (`clear natural pacing with brief breath pauses between sentences, no stutter, no repeated words, no background music`), TUYỆT ĐỐI KHÔNG dùng cụm `continuous speech`, khớp không gian âm thanh cảnh trước.\n"
            f"- Kết thúc mỗi cảnh [TRỐNG] bằng `Spoken dialogue (Vietnamese): \"...\"` dài ĐỦ {min_w}–{max_w} tiếng/từ tiếng Việt ({sent_hint}, mỗi câu ngắn gọn 14–22 tiếng ngăn bằng dấu chấm `.`, KHÔNG viết câu kéo dài >24 tiếng, không lặp từ nhấn mạnh gần nhau, không kéo từ đệm thừa).\n"
            f"- Pacing: {pacing_c}\n"
        )
    else:
        ctx_block += (
            f"Chế độ review KHÔNG NÓI ({clip_seconds}s/cảnh, {orient_c} {aspect_ratio}): viết mỗi cảnh [TRỐNG] bằng tiếng Anh nối tiếp mượt từ exact last frame của cảnh trước "
            "(giữ đúng bối cảnh, ánh sáng, phong cách và sản phẩm của cảnh đã nhập), ghi rõ không nói chuyện/không mấp máy miệng (`strictly no talking, no lip movement`) "
            "và khối `Audio:` chỉ có âm thanh môi trường tự nhiên phù hợp bối cảnh (`zero speech, zero voiceover, no background music`).\n"
            f"- Pacing: {pacing_c}\n"
        )
    instruction = (
        f"Bạn là đạo diễn hình ảnh viết prompt tạo video AI thời trang (Google Flow), tổng cộng {total} cảnh liên tiếp "
        f"(mỗi cảnh ĐÚNG {clip_seconds} giây, tỷ lệ khung hình {aspect_ratio}, nhóm mẫu: {age_group}).\n"
        f"{ctx_block}"
        "Cơ chế dựng: mỗi cảnh sau dùng khung hình cuối cùng (last frame) của cảnh liền trước làm ảnh đầu vào.\n\n"
        "Danh sách cảnh hiện tại:\n"
        + "\n".join(scene_lines)
        + "\n\nYêu cầu BẮT BUỘC:\n"
        "1. GIỮ NGUYÊN TUYỆT ĐỐI bối cảnh/phông nền, ánh sáng, không gian, nhân vật/người mẫu (khuôn mặt, tóc, vóc dáng, màu da) "
        "và quần áo/trang phục/phụ kiện (màu sắc, kiểu dáng, chất liệu, họa tiết). Tuyệt đối KHÔNG đổi nền, đổi người, đổi đồ hay thêm đạo cụ lạ.\n"
        "2. TIẾP NỐI MƯỢT MÀ & ĂN KHỚP với cảnh liền trước (và nếu có cảnh liền sau đã nhập, phải dẫn tư thế/góc máy nối tự nhiên vào cảnh liền sau đó). "
        "Hành động phải diễn tiến liên tục theo thời gian, KHÔNG cắt sang địa điểm khác và KHÔNG lặp y nguyên động tác của cảnh trước.\n"
        "3. KHÔNG sửa đổi nội dung các cảnh [ĐÃ NHẬP]; chỉ viết mới cho các cảnh [TRỐNG].\n"
        "4. Mỗi cảnh [TRỐNG] là 1 đoạn 1 dòng liền mạch (KHÔNG chứa ký tự xuống dòng \\n bên trong 1 cảnh, KHÔNG ghi tiêu đề 'Cảnh X:', 'Clip X:', '--- CẢNH X ---', dấu gạch đầu dòng hay markdown).\n"
        f"5. Trả về đúng JSON object {{\"scenes\": [...]}} gồm ĐÚNG {total} chuỗi theo thứ tự từ Cảnh 1 đến Cảnh {total}."
    )

    if PROJECT_ROOT not in sys.path:
        sys.path.insert(0, PROJECT_ROOT)
    from google import genai
    from google.genai import types
    from shared.core.gemini_keys import (
        GeminiKeyRotatableError,
        execute_with_gemini_keys,
        is_gemini_key_rotatable_error,
    )

    model_chain = ("gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash")

    def _run_with_key(api_key: str) -> list[str]:
        client = genai.Client(api_key=api_key)
        gen_cfg = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "scenes": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description=f"Đúng {total} prompt theo thứ tự từ Cảnh 1 đến Cảnh {total}",
                    )
                },
                required=["scenes"],
            ),
        )
        last_model_err: Exception | None = None
        for model_name in model_chain:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=instruction,
                    config=gen_cfg,
                )
                payload = json.loads(response.text or "{}")
                raw_out = payload.get("scenes") if isinstance(payload, dict) else None
                if not isinstance(raw_out, list) or len(raw_out) != total:
                    got_len = len(raw_out) if isinstance(raw_out, list) else 0
                    raise RuntimeError(f"Gemini ({model_name}) trả về sai số cảnh ({got_len}/{total}).")
                merged = list(slots)
                is_spoken_mode = str(speech_mode or "").strip().lower() == "spoken"
                for idx in missing_indices:
                    cand = _strip_scene_heading(str(raw_out[idx] or ""))
                    if is_spoken_mode:
                        cand = _sanitize_spoken_audio_phrases(cand)
                    if not cand:
                        raise RuntimeError(f"Gemini ({model_name}) trả về prompt trống cho cảnh {idx + 1}.")
                    merged[idx] = cand
                return merged
            except GeminiKeyRotatableError:
                raise
            except Exception as exc:
                msg = str(exc)
                low = msg.lower()
                if any(tok in low for tok in ("404", "not_found", "no longer available", "503", "unavailable", "overloaded")):
                    last_model_err = exc
                    continue
                status_code = 429 if "429" in msg or "quota" in low else (403 if "403" in msg else 0)
                should_rot, reason, cd_sec = is_gemini_key_rotatable_error(status_code, msg[:240])
                if should_rot or any(
                    tok in low for tok in ("429", "quota", "resource_exhausted", "api_key_invalid", "403")
                ):
                    raise GeminiKeyRotatableError(
                        msg[:240],
                        status_code=status_code or 429,
                        reason=reason or "quota_or_key_error",
                        cooldown_seconds=cd_sec or 300,
                    ) from exc
                raise
        assert last_model_err is not None
        raise last_model_err

    missing_labels = ", ".join(str(i + 1) for i in missing_indices)
    try:
        return execute_with_gemini_keys(_run_with_key, purpose="Affiliate Scene Prompt Completion")
    except Exception as exc:
        raise RuntimeError(f"Không thể gọi Gemini bổ sung prompt cảnh còn thiếu ({missing_labels}): {exc}") from exc


def analyze_motion_from_video(video_filename: str) -> dict[str, Any]:
    """Analyze a reference video via Gemini Multi-Key Pool and save Prompt_<stem>.txt."""
    if not video_filename or video_filename == "Mặc định":
        raise ValueError("Chưa chọn video mẫu để phân tích.")

    video_path = safe_join_under(os.path.join(AFFILIATE_INPUTS_DIR, "videos"), os.path.basename(video_filename))
    if not os.path.isfile(video_path):
        raise FileNotFoundError(f"Không tìm thấy video mẫu: {video_filename}")

    motion_txt_path = os.path.join(AFFILIATE_PROMPTS_DIR, "motion_analysis.txt")
    prompt_instruction = (
        "Analyze this video in cinematic detail and write 1 concrete English video-generation "
        "prompt describing subject motion, camera angle, lighting, and environment."
    )
    if os.path.isfile(motion_txt_path):
        try:
            with open(motion_txt_path, "r", encoding="utf-8") as f:
                loaded = f.read().strip()
            if loaded:
                prompt_instruction = loaded
        except OSError:
            pass

    from google import genai
    from google.genai import types
    from shared.core.gemini_keys import (
        GeminiKeyRotatableError,
        execute_with_gemini_keys,
        is_gemini_key_rotatable_error,
    )

    def _run_with_key(api_key: str) -> list[str]:
        client = genai.Client(api_key=api_key)
        uploaded_file = None
        try:
            uploaded_file = client.files.upload(file=video_path)
            wait_deadline = time.time() + 180
            while getattr(uploaded_file.state, "name", "") == "PROCESSING":
                if time.time() > wait_deadline:
                    raise RuntimeError("Gemini xử lý video quá lâu (>180s).")
                time.sleep(3)
                uploaded_file = client.files.get(name=uploaded_file.name)

            if getattr(uploaded_file.state, "name", "") == "FAILED":
                raise RuntimeError("Gemini báo lỗi khi đọc file video mẫu.")

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[uploaded_file, prompt_instruction],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "scenes": types.Schema(
                                type=types.Type.ARRAY,
                                items=types.Schema(type=types.Type.STRING),
                                description="Danh sách prompt tiếng Anh cho từng phân cảnh",
                            )
                        },
                    ),
                ),
            )
            payload = json.loads(response.text or "{}")
            scenes = [str(s).strip() for s in (payload.get("scenes") or []) if str(s).strip()]
            if not scenes:
                raise RuntimeError("Gemini không trả về phân cảnh prompt nào.")
            return scenes
        except GeminiKeyRotatableError:
            raise
        except Exception as exc:
            msg = str(exc)
            status_code = 429 if "429" in msg or "quota" in msg.lower() else (403 if "403" in msg else 0)
            should_rot, reason, cd_sec = is_gemini_key_rotatable_error(status_code, msg[:240])
            if should_rot or any(
                tok in msg.lower() for tok in ("429", "quota", "resource_exhausted", "api_key_invalid", "403")
            ):
                raise GeminiKeyRotatableError(
                    msg[:240],
                    status_code=status_code or 429,
                    reason=reason or "quota_or_key_error",
                    cooldown_seconds=cd_sec or 300,
                ) from exc
            raise
        finally:
            if uploaded_file is not None:
                try:
                    client.files.delete(name=uploaded_file.name)
                except Exception:
                    pass

    scenes = execute_with_gemini_keys(_run_with_key, purpose="Affiliate Motion Analysis")

    stem = os.path.splitext(os.path.basename(video_path))[0]
    formatted_lines = [
        f"🎞️ BỘ PROMPT TỪ VIDEO: {os.path.basename(video_path)}",
        "=" * 50,
        "",
    ]
    for idx, scene in enumerate(scenes, start=1):
        formatted_lines.append(f"--- CẢNH {idx} ---")
        formatted_lines.append(scene)
        formatted_lines.append("")
    formatted_text = "\n".join(formatted_lines).strip()

    prompt_out_path = os.path.join(AFFILIATE_PROMPTS_DIR, f"Prompt_{stem}.txt")
    with open(prompt_out_path, "w", encoding="utf-8") as f:
        f.write(formatted_text + "\n")

    return {
        "status": "success",
        "video_file": os.path.basename(video_path),
        "scenes": scenes,
        "prompt": formatted_text,
        "saved_file": os.path.basename(prompt_out_path),
    }


def _mux_audio_onto_video(video_path: str, audio_path: str) -> str:
    """Overlay voice audio onto rendered video (matching video length)."""
    if not audio_path or not os.path.isfile(audio_path):
        return video_path
    tmp_out = video_path + ".muxed.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        video_path,
        "-i",
        audio_path,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        tmp_out,
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        try:
            if os.path.exists(tmp_out):
                os.remove(tmp_out)
        except OSError:
            pass
        raise RuntimeError(f"Lỗi ghép Audio FFmpeg: {proc.stderr[-300:]}")
    os.replace(tmp_out, video_path)
    return video_path


class AffiliateQueueService:
    """Thread-safe persistent queue & background render runner for Affiliate jobs."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._queue: list[dict[str, Any]] = self._load_queue()
        self._is_rendering = False
        self._cancel_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._cooldown_remaining_sec: int = 0

    def _load_queue(self) -> list[dict[str, Any]]:
        if not os.path.isfile(QUEUE_PATH):
            return []
        try:
            with open(QUEUE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                # Recover any job stuck in 'processing' after a server restart
                for item in data:
                    if isinstance(item, dict) and item.get("status") == "processing":
                        item["status"] = "pending"
                        item["note"] = "Khôi phục sau khi khởi động lại server"
                return data
        except Exception:
            pass
        return []

    def _persist_locked(self) -> None:
        try:
            _atomic_write_json(QUEUE_PATH, self._queue)
        except Exception:
            pass

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "queue": [dict(item) for item in self._queue],
                "is_rendering": self._is_rendering,
                "cooldown_remaining_sec": int(self._cooldown_remaining_sec),
                "settings": load_affiliate_settings(),
            }

    def _build_job_record(
        self,
        raw_job: dict[str, Any],
        settings: dict[str, Any],
        row_index: int,
        *,
        existing_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(raw_job, dict):
            raise ValueError("Dữ liệu job không hợp lệ.")
        engine = str(raw_job.get("video_engine") or settings["video_engine"]).strip().lower()
        if engine not in VALID_ENGINES:
            engine = settings["video_engine"]

        flow_mode = str(raw_job.get("flow_mode") or settings["flow_mode"]).strip()
        if flow_mode not in VALID_FLOW_MODES:
            flow_mode = settings["flow_mode"]

        aspect_ratio = str(raw_job.get("flow_aspect_ratio") or settings["flow_aspect_ratio"]).strip()
        if aspect_ratio not in VALID_ASPECT_RATIOS:
            aspect_ratio = settings["flow_aspect_ratio"]
        flow_image_model = _normalize_flow_image_model(
            raw_job.get("flow_image_model"), default=settings["flow_image_model"]
        )
        flow_video_model = _normalize_flow_video_model(
            raw_job.get("flow_video_model"), default=settings["flow_video_model"]
        )
        raw_dur_str = str(raw_job.get("duration") or "").strip()
        raw_clip_in = raw_job.get("flow_video_clip_seconds")
        if raw_clip_in is not None and str(raw_clip_in).strip() != "":
            flow_video_clip_seconds = _normalize_flow_video_clip_seconds(
                raw_clip_in, default=settings["flow_video_clip_seconds"]
            )
        else:
            dm = re.search(r"(\d+)", raw_dur_str)
            d_val = int(dm.group(1)) if dm else 0
            if flow_mode == "custom_main_flow" and d_val in {15, 30, 45, 60}:
                flow_video_clip_seconds = 15
            elif flow_mode == "custom_main_flow" and d_val in {8, 16, 24, 32}:
                flow_video_clip_seconds = 8
            else:
                flow_video_clip_seconds = _normalize_flow_video_clip_seconds(
                    settings.get("flow_video_clip_seconds"), default=DEFAULT_FLOW_VIDEO_CLIP_SECONDS
                )
        flow_image_output_count = _normalize_flow_output_count(
            raw_job.get("flow_image_output_count"), default=settings["flow_image_output_count"]
        )

        flow_browser = str(raw_job.get("flow_browser") or settings.get("flow_browser") or "firefox").strip().lower()
        if flow_browser not in VALID_FLOW_BROWSERS:
            flow_browser = "firefox"
        flow_url = str(raw_job.get("flow_url") or settings["flow_url"]).strip() or DEFAULT_FLOW_URL
        use_nano = (
            bool(raw_job["use_nano_banana"])
            if "use_nano_banana" in raw_job
            else bool(settings["use_nano_banana"])
        )

        raw_garments = raw_job.get("garment_images") or []
        if isinstance(raw_garments, str):
            raw_garments = [x.strip() for x in raw_garments.split(",") if x.strip()]

        job_id = str(raw_job.get("id") or f"aff_{int(time.time())}_{uuid.uuid4().hex[:6]}").strip()
        if existing_ids is not None:
            while not job_id or job_id in existing_ids:
                job_id = f"aff_{int(time.time())}_{uuid.uuid4().hex[:6]}"

        job = {
            "id": job_id,
            "row_index": row_index,
            "image_file": str(raw_job.get("image_file") or "Mặc định"),
            "garment_images": [str(g) for g in raw_garments if str(g).strip()],
            "background_image": str(raw_job.get("background_image") or ""),
            "video_file": str(raw_job.get("video_file") or "Mặc định"),
            "audio_file": str(raw_job.get("audio_file") or "Mặc định"),
            "video_engine": engine,
            "flow_browser": flow_browser,
            "flow_url": flow_url,
            "flow_mode": flow_mode,
            "flow_aspect_ratio": aspect_ratio,
            "flow_image_model": flow_image_model,
            "flow_video_model": flow_video_model,
            "flow_video_clip_seconds": flow_video_clip_seconds,
            "flow_image_output_count": flow_image_output_count,
            "age_group": str(raw_job.get("age_group") or "Người lớn"),
            "duration": str(
                raw_job.get("duration")
                or (
                    f"{flow_video_clip_seconds}s"
                    if flow_mode == "custom_main_flow"
                    else ("8s" if flow_mode == "fashion_tryon" else "15s")
                )
            ),
            "fashion_only_image": bool(raw_job.get("fashion_only_image", False)),
            "product_info": str(raw_job.get("product_info") or "").strip()[:4000],
            "speech_mode": (
                "spoken"
                if str(raw_job.get("speech_mode") or settings.get("review_speech_mode") or "silent").strip().lower()
                == "spoken"
                else "silent"
            ),
            "character_voice": (
                ""
                if _is_auto_character_voice(
                    raw_job.get("character_voice")
                    if "character_voice" in raw_job
                    else settings.get("review_character_voice")
                )
                else str(
                    raw_job.get("character_voice")
                    if "character_voice" in raw_job
                    else settings.get("review_character_voice")
                ).strip()[:200]
            ),
            "product_ad_config": dict(raw_job.get("product_ad_config") or {}),
            "custom_workflow": dict(raw_job.get("custom_workflow") or {}) if raw_job.get("custom_workflow") else None,
            "use_nano_banana": use_nano,
            "upload_drive": bool(
                raw_job.get("upload_drive", settings.get("upload_drive", False))
            ),
            "prompt": str(raw_job.get("prompt") or "").strip(),
            "video_prompt": str(raw_job.get("video_prompt") or "").strip(),
            "video_scene_prompts": (
                [str(x or "").strip() for x in raw_job.get("video_scene_prompts")]
                if isinstance(raw_job.get("video_scene_prompts"), list)
                else []
            ),
            "outfit": str(raw_job.get("outfit") or "").strip(),
            "status": "pending",
            "note": f"Sẵn sàng ({'Google Flow' if engine == 'flow' else 'Grok AI'} · {flow_mode})",
            "progress": 0,
            "output_file": "",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        raw_scene_in = raw_job.get("video_scene_prompts")
        if (
            engine == "flow"
            and flow_mode == "custom_main_flow"
            and not bool(raw_job.get("fashion_only_image", False))
            and isinstance(raw_scene_in, list)
            and len(raw_scene_in) > 0
            and not any(str(x or "").strip() for x in raw_scene_in)
            and not str(raw_job.get("video_prompt") or "").strip()
        ):
            raise ValueError("Phải có ít nhất 1 prompt cảnh để tạo video.")
        return job

    def enqueue_job(self, raw_job: dict[str, Any]) -> dict[str, Any]:
        settings = load_affiliate_settings()
        with self._lock:
            existing_ids = {str(q.get("id") or "") for q in self._queue}
            job = self._build_job_record(raw_job, settings, len(self._queue) + 1, existing_ids=existing_ids)
            self._queue.append(job)
            self._persist_locked()
            return dict(job)

    def enqueue_batch(self, raw_jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not isinstance(raw_jobs, list) or not raw_jobs:
            raise ValueError("Danh sách job hàng loạt đang trống.")
        if len(raw_jobs) > MAX_BATCH_ENQUEUE_SIZE:
            raise ValueError(f"Tối đa {MAX_BATCH_ENQUEUE_SIZE} job mỗi lần thêm hàng loạt.")
        settings = load_affiliate_settings()
        with self._lock:
            existing_ids = {str(q.get("id") or "") for q in self._queue}
            base_idx = len(self._queue)
            built: list[dict[str, Any]] = []
            for offset, raw_job in enumerate(raw_jobs, start=1):
                try:
                    job = self._build_job_record(
                        raw_job, settings, base_idx + offset, existing_ids=existing_ids
                    )
                except ValueError as exc:
                    raise ValueError(f"Dòng {offset}: {exc}") from exc
                existing_ids.add(job["id"])
                built.append(job)
            self._queue.extend(built)
            self._persist_locked()
            return [dict(item) for item in built]

    def remove_job(self, job_id: str) -> bool:
        with self._lock:
            before = len(self._queue)
            self._queue = [
                q for q in self._queue if not (str(q.get("id")) == str(job_id) and q.get("status") != "processing")
            ]
            removed = len(self._queue) < before
            if removed:
                for idx, item in enumerate(self._queue, start=1):
                    item["row_index"] = idx
                self._persist_locked()
            return removed

    def clear_finished(self) -> int:
        with self._lock:
            before = len(self._queue)
            self._queue = [q for q in self._queue if q.get("status") in {"pending", "processing"}]
            for idx, item in enumerate(self._queue, start=1):
                item["row_index"] = idx
            self._persist_locked()
            return before - len(self._queue)

    def _update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        note: str | None = None,
        progress: int | None = None,
        output_file: str | None = None,
        video_scene_prompts: list[str] | None = None,
    ) -> None:
        with self._lock:
            for item in self._queue:
                if item.get("id") == job_id:
                    if status is not None:
                        item["status"] = status
                    if note is not None:
                        item["note"] = note
                        append_affiliate_log(f"[{job_id}] {note}")
                    if progress is not None:
                        item["progress"] = progress
                    if output_file is not None:
                        item["output_file"] = output_file
                    if video_scene_prompts is not None:
                        item["video_scene_prompts"] = list(video_scene_prompts)
                    self._persist_locked()
                    return

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._is_rendering and self._worker_thread and self._worker_thread.is_alive():
                return {"status": "already_running"}
            self._cancel_event.clear()
            self._is_rendering = True
            self._worker_thread = threading.Thread(target=self._run_loop, daemon=True)
            self._worker_thread.start()
            return {"status": "started"}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._cancel_event.set()
            self._is_rendering = False
        return {"status": "stopped"}

    def _next_pending_job(self) -> dict[str, Any] | None:
        with self._lock:
            for item in self._queue:
                if item.get("status") == "pending":
                    return dict(item)
        return None

    def _wait_between_jobs(self, next_job: dict[str, Any]) -> None:
        cooldown = _normalize_job_cooldown_sec(load_affiliate_settings().get("job_cooldown_sec"), default=0)
        if cooldown <= 0 or self._cancel_event.is_set():
            return
        next_id = str(next_job.get("id") or "")
        append_affiliate_log(f"⏸️ Nghỉ {cooldown}s giữa các tiến trình trước khi chạy {next_id}...")
        with self._lock:
            for item in self._queue:
                if item.get("id") == next_id and item.get("status") == "pending":
                    item["note"] = f"⏸️ Đang nghỉ {cooldown}s giữa các tiến trình..."
                    self._persist_locked()
                    break
            self._cooldown_remaining_sec = cooldown
        deadline = time.monotonic() + float(cooldown)
        try:
            while not self._cancel_event.is_set():
                rem = deadline - time.monotonic()
                if rem <= 0.0:
                    break
                with self._lock:
                    self._cooldown_remaining_sec = max(1, int(rem + 0.999))
                if self._cancel_event.wait(timeout=min(0.5, rem)):
                    break
        finally:
            with self._lock:
                self._cooldown_remaining_sec = 0

    def _run_loop(self) -> None:
        _ensure_affiliate_on_syspath()
        active_flow_session = None
        try:
            while not self._cancel_event.is_set():
                job = self._next_pending_job()
                if not job:
                    break
                engine = str(job.get("video_engine") or "flow").strip().lower()
                needs_nano = bool(job.get("use_nano_banana"))
                if engine == "flow":
                    flow_browser = str(
                        job.get("flow_browser") or load_affiliate_settings().get("flow_browser") or "firefox"
                    ).strip().lower()
                    if flow_browser not in VALID_FLOW_BROWSERS:
                        flow_browser = "firefox"
                    flow_mode_req = str(job.get("flow_mode") or "fashion_tryon").strip()
                    flow_zoom = 0.5 if flow_mode_req == "custom_main_flow" else 1.0
                    profile_dir = (
                        AFFILIATE_FLOW_FIREFOX_PROFILE_DIR
                        if flow_browser == "firefox"
                        else AFFILIATE_FLOW_PROFILE_DIR
                    )
                    if (
                        active_flow_session is None
                        or getattr(active_flow_session, "browser_engine", "") != flow_browser
                        or abs(float(getattr(active_flow_session, "zoom", 1.0)) - flow_zoom) > 1e-3
                    ):
                        if active_flow_session is not None:
                            active_flow_session.close()
                        if flow_browser == "firefox":
                            from modules.automation.flow_selenium_firefox_bot import SeleniumFirefoxFlowSession

                            active_flow_session = SeleniumFirefoxFlowSession(
                                profile_dir, AFFILIATE_DOWNLOADS_DIR, zoom=flow_zoom
                            )
                        else:
                            from modules.automation.flow_video_bot import FlowBrowserSession

                            active_flow_session = FlowBrowserSession(
                                profile_dir, browser_engine="chrome", zoom=flow_zoom
                            )
                    self._execute_job(job, flow_session=active_flow_session)
                else:
                    # Close persistent Flow Chrome before Grok to keep RAM clean
                    if active_flow_session is not None:
                        active_flow_session.close()
                        active_flow_session = None
                    self._execute_job(job, flow_session=None)
                if not self._cancel_event.is_set():
                    upcoming = self._next_pending_job()
                    if upcoming is not None:
                        self._wait_between_jobs(upcoming)
        finally:
            if active_flow_session is not None:
                active_flow_session.close()
            with self._lock:
                self._is_rendering = False
                self._cooldown_remaining_sec = 0

    def _execute_job(self, job: dict[str, Any], *, flow_session: Any = None) -> None:
        _ensure_affiliate_on_syspath()
        job_id = str(job["id"])
        engine = str(job.get("video_engine") or "flow").strip().lower()
        engine_label = "Google Flow" if engine == "flow" else "Grok AI"

        self._update_job(
            job_id,
            status="processing",
            note=f"[{engine_label}] Đang khởi tạo job...",
            progress=5,
        )

        temp_files: list[str] = []
        temp_dirs: list[str] = []
        want_video = False
        img_exts = (".png", ".jpg", ".jpeg", ".webp", ".gif")
        tmp_flow_root = os.path.join(AFFILIATE_BASE_DIR, "assets", "tmp_flow")

        def _is_under_dir(path: str, root: str) -> bool:
            try:
                abs_root = os.path.abspath(root)
                return os.path.commonpath([os.path.abspath(path), abs_root]) == abs_root
            except ValueError:
                return False

        def _cleanup_intermediate_images(paths: list[str]) -> None:
            for p in paths:
                if not p or not str(p).lower().endswith(img_exts):
                    continue
                name = os.path.basename(p)
                is_safe = _is_under_dir(p, tmp_flow_root) or (
                    _is_under_dir(p, AFFILIATE_DOWNLOADS_DIR)
                    and (name.startswith("FlowGen_") or name.endswith("_AnhGhep.png"))
                )
                if is_safe and os.path.isfile(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass

        try:
            image_file = str(job.get("image_file") or "")
            video_file = str(job.get("video_file") or "")
            audio_file = str(job.get("audio_file") or "")

            image_path = resolve_input_media_path(image_file, "images")
            video_path = resolve_input_media_path(video_file, "videos")
            audio_path = resolve_input_media_path(audio_file, "audios")

            # Resolve prompts: prefer job.prompt, fall back to saved Prompt_<video_stem>.txt
            prompt_raw = str(job.get("prompt") or "").strip()
            if not prompt_raw and video_path:
                stem = os.path.splitext(os.path.basename(video_path))[0]
                saved_txt = os.path.join(AFFILIATE_PROMPTS_DIR, f"Prompt_{stem}.txt")
                if os.path.isfile(saved_txt):
                    with open(saved_txt, "r", encoding="utf-8") as f:
                        prompt_raw = f.read().strip()

            flow_mode = str(job.get("flow_mode") or "fashion_tryon").strip()
            prompts = parse_scene_prompts(prompt_raw, outfit=str(job.get("outfit") or ""))
            if not prompts and not (engine == "flow" and flow_mode in {"product_ad", "fashion_tryon", "custom_main_flow"}):
                raise RuntimeError(
                    "Chưa có Prompt để tạo video! Hãy nhập Prompt hoặc bấm 'Phân tích Video → Tạo Prompt' trước."
                )

            garment_paths = [
                resolve_input_media_path(g, "images")
                for g in (job.get("garment_images") or [])
                if g and g != "Mặc định"
            ]
            bg_file = str(job.get("background_image") or "")
            bg_path = resolve_input_media_path(bg_file, "images") if bg_file and bg_file != "Mặc định" else ""

            # Optional Step 1: Nano Banana pose-swap ONLY for Grok AI (Google Flow never needs Nano Banana)
            source_image_for_video = image_path
            if (
                engine != "flow"
                and job.get("use_nano_banana")
                and video_path
                and os.path.isfile(video_path)
                and image_path
                and os.path.isfile(image_path)
            ):
                self._update_job(
                    job_id,
                    note="Đang trích xuất frame đầu từ video mẫu...",
                    progress=15,
                )
                import cv2

                cap = cv2.VideoCapture(video_path)
                ret, frame = cap.read()
                cap.release()
                if not ret:
                    raise RuntimeError("Không trích xuất được frame đầu từ video mẫu.")

                frame_path = os.path.join(AFFILIATE_DOWNLOADS_DIR, f"frame_extract_{job_id}.png")
                cv2.imwrite(frame_path, frame)
                temp_files.append(frame_path)

                self._update_job(
                    job_id,
                    note="Đang chạy Nano Banana sao chép dáng nhân vật...",
                    progress=25,
                )
                from modules.automation.web_flow_bot import run_google_labs_flow

                nano_res = run_google_labs_flow(frame_path, {"nhan_vat": image_path})
                if nano_res.get("status") != "success" or not nano_res.get("files"):
                    raise RuntimeError(f"Nano Banana lỗi: {nano_res.get('message', 'Không tạo được ảnh')}")
                source_image_for_video = nano_res["files"][0]
                temp_files.extend(nano_res["files"])

            if self._cancel_event.is_set():
                raise RuntimeError("USER_CANCEL")

            img_stem = (
                os.path.splitext(os.path.basename(image_path))[0]
                if image_path
                else "NoImg"
            )
            vid_stem = (
                os.path.splitext(os.path.basename(video_path))[0]
                if video_path
                else datetime.now().strftime("%H%M%S")
            )
            prefix = "Flow" if engine == "flow" else "Grok"
            output_name = f"Output_{prefix}_{img_stem}_{vid_stem}_{int(time.time())}.mp4"

            def _on_progress(stage: str, note: str) -> None:
                prog = 45
                s_up = stage.upper()
                if "UPLOAD" in s_up:
                    prog = 40
                elif "RENDER" in s_up or "CẢNH" in s_up:
                    prog = 60
                elif "TẢI" in s_up or "LƯU" in s_up:
                    prog = 80
                elif "HOÀN TẤT" in s_up:
                    prog = 90
                self._update_job(job_id, note=f"[{stage}] {note}", progress=prog)

            only_image_req = bool(job.get("fashion_only_image", False))
            video_prompt_clean = "" if only_image_req else str(job.get("video_prompt") or "").strip()
            raw_scene_list = [] if only_image_req else (
                [str(x or "").strip() for x in (job.get("video_scene_prompts") or [])]
                if isinstance(job.get("video_scene_prompts"), list)
                else []
            )
            has_any_scene_prompt = any(raw_scene_list)
            custom_wf: dict[str, Any] | None = None
            has_custom_video_step = False
            if engine == "flow" and flow_mode == "custom_main_flow":
                custom_wf = job.get("custom_workflow") or load_custom_flow_workflow()
                has_wf_video_val = any(
                    str(s.get("action")) == "fill_video_prompt" and str(s.get("value") or "").strip()
                    for s in (custom_wf.get("steps") or [])
                )
                if not only_image_req and len(raw_scene_list) > 0 and not has_any_scene_prompt and not video_prompt_clean and not has_wf_video_val:
                    want_video = True
                    raise RuntimeError("Phải có ít nhất 1 prompt cảnh để tạo video.")
                has_custom_video_step = bool(video_prompt_clean) or has_any_scene_prompt or has_wf_video_val
            want_video = (not only_image_req) and (
                not (engine == "flow" and flow_mode == "custom_main_flow") or has_custom_video_step
            )

            if engine == "flow":
                from modules.automation.flow_video_bot import generate_flow_video_batch

                flow_browser = str(
                    job.get("flow_browser") or load_affiliate_settings().get("flow_browser") or "firefox"
                ).strip().lower()
                if flow_browser not in VALID_FLOW_BROWSERS:
                    flow_browser = "firefox"
                if flow_mode == "custom_main_flow":
                    from modules.automation.flow_custom_runner import (
                        extract_flow_voice_name,
                        run_custom_flow_workflow,
                    )

                    wf = custom_wf or load_custom_flow_workflow()
                    img_tmp_dir = ""
                    if want_video:
                        os.makedirs(tmp_flow_root, exist_ok=True)
                        safe_job = re.sub(r"[^A-Za-z0-9_.-]+", "_", job_id)[:48] or "job"
                        img_tmp_dir = tempfile.mkdtemp(prefix=f"{safe_job}_", dir=tmp_flow_root)
                        temp_dirs.append(img_tmp_dir)

                    clip_sec = _normalize_flow_video_clip_seconds(
                        job.get("flow_video_clip_seconds"),
                        default=DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
                    )
                    selected_flow_voice = (
                        extract_flow_voice_name(job.get("character_voice"))
                        if (want_video and str(job.get("speech_mode") or "").strip().lower() == "spoken")
                        else ""
                    )
                    if selected_flow_voice:
                        append_affiliate_log(
                            f"[{job_id}] [GIỌNG FLOW] Đã chọn giọng '{selected_flow_voice}' → bot sẽ tự vào '+' → 'Giọng nói' double-click chọn sau khi chọn ảnh."
                        )
                    clip_count, target_sec = (
                        _calc_flow_clip_count(job.get("duration"), clip_seconds=clip_sec)
                        if want_video
                        else (1, clip_sec)
                    )
                    if clip_count <= 1:
                        single_vp = video_prompt_clean or (next((s for s in raw_scene_list if s), "") if want_video else "")
                        bot_result = run_custom_flow_workflow(
                            workflow=wf,
                            flow_browser=flow_browser,
                            flow_url=str(job.get("flow_url") or DEFAULT_MAIN_FLOW_URL),
                            prompt_text=prompts[0] if prompts else prompt_raw,
                            video_prompt_text=single_vp,
                            model_path=source_image_for_video,
                            garment_path=garment_paths[0] if garment_paths else "",
                            base_output_name=output_name,
                            download_dir=AFFILIATE_DOWNLOADS_DIR,
                            image_download_dir=img_tmp_dir,
                            session=flow_session,
                            aspect_ratio=str(job.get("flow_aspect_ratio") or "9:16"),
                            image_model=_normalize_flow_image_model(job.get("flow_image_model")),
                            video_model=_normalize_flow_video_model(job.get("flow_video_model")),
                            video_clip_seconds=clip_sec,
                            image_output_count=_normalize_flow_output_count(job.get("flow_image_output_count")),
                            flow_voice=selected_flow_voice,
                            progress_callback=_on_progress,
                            check_cancel_callback=self._cancel_event.is_set,
                        )
                    else:
                        from modules.automation.flow_custom_runner import build_continuation_video_workflow
                        from modules.video_core.video_editor import extract_last_frame

                        scene_slots = _normalize_video_scene_prompts(raw_scene_list, video_prompt_clean, clip_count)
                        if not any(scene_slots):
                            raise RuntimeError("Phải có ít nhất 1 prompt cảnh để tạo video.")
                        missing_nums = [str(i + 1) for i, s in enumerate(scene_slots) if not s]
                        if missing_nums:
                            self._update_job(
                                job_id,
                                note=f"[GEMINI] Đang bổ sung prompt cho cảnh còn thiếu ({', '.join(missing_nums)}/{clip_count})...",
                                progress=8,
                            )
                            job_product_info = str(job.get("product_info") or "").strip()
                            if not job_product_info and (job.get("garment_images") or []):
                                job_product_info = get_product_info((job.get("garment_images") or [""])[0])
                            resolved_scenes = complete_missing_scene_prompts(
                                scene_slots,
                                aspect_ratio=str(job.get("flow_aspect_ratio") or "9:16"),
                                image_prompt=prompts[0] if prompts else prompt_raw,
                                age_group=str(job.get("age_group") or "Người lớn"),
                                clip_seconds=clip_sec,
                                product_info=job_product_info,
                                speech_mode=str(job.get("speech_mode") or "silent"),
                                character_voice=str(job.get("character_voice") or ""),
                            )
                            self._update_job(
                                job_id,
                                note=f"[GEMINI] Đã bổ sung xong prompt cảnh {', '.join(missing_nums)}/{clip_count} (giữ nguyên nền · nhân vật · quần áo).",
                                progress=9,
                                video_scene_prompts=resolved_scenes,
                            )
                            for s_idx, s_txt in enumerate(resolved_scenes, start=1):
                                tag = "Gemini" if str(s_idx) in missing_nums else "Bạn nhập"
                                append_affiliate_log(f"[{job_id}] [CẢNH {s_idx}/{clip_count} · {tag}] {s_txt}")
                        else:
                            resolved_scenes = scene_slots
                        clip_stem = os.path.splitext(output_name)[0]
                        collected_clips: list[str] = []
                        carry_frame_path = ""
                        active_project_url = ""
                        all_seen_video_ids: set[str] = set()
                        bot_result = {"status": "error", "message": "Chưa tạo được clip nào.", "files": []}
                        self._update_job(
                            job_id,
                            note=f"[NỐI CLIP] Thời lượng {target_sec}s → sẽ tạo {clip_count} clip (~{clip_sec}s/clip) liên tiếp trong cùng 1 project Flow bằng frame cuối rồi ghép FFmpeg.",
                            progress=10,
                        )
                        for clip_idx in range(1, clip_count + 1):
                            if self._cancel_event.is_set():
                                bot_result = {"status": "error", "message": "USER_CANCEL", "files": []}
                                break
                            clip_vp = re.sub(
                                r"(thời\s*lượng\s*)\d+\s*s",
                                rf"\g<1>{clip_sec}s",
                                resolved_scenes[clip_idx - 1],
                                flags=re.IGNORECASE,
                            ).strip()
                            clip_name = f"{clip_stem}_clip{clip_idx}.mp4"
                            clip_base_prog = 10 + int(((clip_idx - 1) / clip_count) * 75)
                            clip_span = max(5, int(75 / clip_count))

                            def _make_clip_cb(c_idx: int, c_base: int, c_span: int):
                                def _cb(stage: str, note: str) -> None:
                                    s_up = stage.upper()
                                    frac = 0.4
                                    if "UPLOAD" in s_up:
                                        frac = 0.35
                                    elif "RENDER" in s_up or "CHỜ VIDEO" in s_up:
                                        frac = 0.65
                                    elif "TẢI" in s_up or "LƯU" in s_up:
                                        frac = 0.85
                                    elif "HOÀN TẤT" in s_up:
                                        frac = 0.95
                                    self._update_job(
                                        job_id,
                                        note=f"[CLIP {c_idx}/{clip_count}] [{stage}] {note}",
                                        progress=min(86, c_base + int(c_span * frac)),
                                    )
                                return _cb

                            if clip_idx == 1:
                                clip_wf = wf
                                clip_url = str(job.get("flow_url") or DEFAULT_MAIN_FLOW_URL)
                            elif _is_flow_project_url(active_project_url):
                                clip_wf = build_continuation_video_workflow(
                                    wf, reuse_project=True, project_url=active_project_url
                                )
                                clip_url = active_project_url
                                append_affiliate_log(
                                    f"[{job_id}] [CLIP {clip_idx}/{clip_count}] Tiếp tục ngay trong project hiện tại (không tạo project mới): {active_project_url}"
                                )
                            else:
                                clip_wf = build_continuation_video_workflow(wf, reuse_project=False)
                                clip_url = str(job.get("flow_url") or DEFAULT_MAIN_FLOW_URL)

                            clip_res = run_custom_flow_workflow(
                                workflow=clip_wf,
                                flow_browser=flow_browser,
                                flow_url=clip_url,
                                prompt_text=(prompts[0] if prompts else prompt_raw) if clip_idx == 1 else "",
                                video_prompt_text=clip_vp,
                                model_path=source_image_for_video if clip_idx == 1 else "",
                                garment_path=(garment_paths[0] if garment_paths else "") if clip_idx == 1 else "",
                                base_output_name=clip_name,
                                download_dir=AFFILIATE_DOWNLOADS_DIR,
                                image_download_dir=img_tmp_dir,
                                video_download_dir=img_tmp_dir,
                                initial_generated_image_path=carry_frame_path,
                                initial_seen_video_ids=sorted(all_seen_video_ids),
                                session=flow_session,
                                aspect_ratio=str(job.get("flow_aspect_ratio") or "9:16"),
                                image_model=_normalize_flow_image_model(job.get("flow_image_model")),
                                video_model=_normalize_flow_video_model(job.get("flow_video_model")),
                                video_clip_seconds=clip_sec,
                                image_output_count=_normalize_flow_output_count(job.get("flow_image_output_count")),
                                flow_voice=selected_flow_voice,
                                progress_callback=_make_clip_cb(clip_idx, clip_base_prog, clip_span),
                                check_cancel_callback=self._cancel_event.is_set,
                            )
                            _cleanup_intermediate_images(list((clip_res or {}).get("files") or []))
                            if self._cancel_event.is_set() or (clip_res or {}).get("message") == "USER_CANCEL":
                                bot_result = {"status": "error", "message": "USER_CANCEL", "files": []}
                                break
                            if (clip_res or {}).get("status") != "success":
                                c_err = (clip_res or {}).get("message") or f"Cảnh {clip_idx}/{clip_count} thất bại."
                                bot_result = {
                                    "status": "error",
                                    "message": f"Cảnh {clip_idx}/{clip_count}: {c_err}",
                                    "files": [],
                                }
                                break
                            clip_vids = [
                                p for p in ((clip_res or {}).get("files") or [])
                                if p and os.path.isfile(p) and not str(p).lower().endswith(img_exts)
                            ]
                            if not clip_vids:
                                bot_result = {
                                    "status": "error",
                                    "message": f"Cảnh {clip_idx}/{clip_count}: không tạo/tải được video clip.",
                                    "files": [],
                                }
                                break
                            clip_path = clip_vids[-1]
                            collected_clips.append(clip_path)
                            cand_proj = str(
                                (clip_res or {}).get("project_url")
                                or getattr(flow_session, "loaded_url", "")
                                or ""
                            ).strip()
                            if _is_flow_project_url(cand_proj):
                                active_project_url = cand_proj
                            all_seen_video_ids.update(
                                str(v).strip()
                                for v in ((clip_res or {}).get("seen_video_ids") or [])
                                if str(v or "").strip()
                            )
                            if clip_idx < clip_count:
                                frame_out = os.path.join(img_tmp_dir, f"FlowFrame_c{clip_idx}_{uuid.uuid4().hex[:4]}.png")
                                carry_frame_path = extract_last_frame(clip_path, frame_out)
                                self._update_job(
                                    job_id,
                                    note=f"[CLIP {clip_idx}/{clip_count}] Đã trích xuất frame cuối ({os.path.basename(carry_frame_path)}) để tạo tiếp cảnh {clip_idx + 1}/{clip_count}...",
                                    progress=min(87, clip_base_prog + clip_span),
                                )
                        else:
                            bot_result = {"status": "success", "files": collected_clips}
                elif flow_browser == "firefox":
                    from modules.automation.flow_selenium_firefox_bot import generate_flow_video_batch_selenium

                    bot_result = generate_flow_video_batch_selenium(
                        image_src=source_image_for_video,
                        prompts=prompts,
                        base_output_name=output_name,
                        flow_url=str(job.get("flow_url") or DEFAULT_FLOW_URL),
                        flow_mode=flow_mode,
                        aspect_ratio=str(job.get("flow_aspect_ratio") or "9:16"),
                        garment_images=garment_paths,
                        age_group=str(job.get("age_group") or "Người lớn"),
                        duration=str(job.get("duration") or ("8s" if flow_mode == "fashion_tryon" else "15s")),
                        fashion_only_image=bool(job.get("fashion_only_image", False)),
                        progress_callback=_on_progress,
                        check_cancel_callback=self._cancel_event.is_set,
                        session=flow_session,
                    )
                else:
                    from modules.automation.flow_video_bot import generate_flow_video_batch

                    bot_result = generate_flow_video_batch(
                        image_src=source_image_for_video,
                        prompts=prompts,
                        base_output_name=output_name,
                        flow_url=str(job.get("flow_url") or DEFAULT_FLOW_URL),
                        flow_mode=flow_mode,
                        flow_browser="chrome",
                        aspect_ratio=str(job.get("flow_aspect_ratio") or "9:16"),
                        garment_images=garment_paths,
                        age_group=str(job.get("age_group") or "Người lớn"),
                        duration=str(job.get("duration") or ("8s" if flow_mode == "fashion_tryon" else "15s")),
                        fashion_only_image=bool(job.get("fashion_only_image", False)),
                        background_image=bg_path,
                        product_ad_config=dict(job.get("product_ad_config") or {}),
                        progress_callback=_on_progress,
                        check_cancel_callback=self._cancel_event.is_set,
                        session=flow_session,
                    )
            else:
                from modules.automation.grok_bot import generate_veo_video_batch

                bot_result = generate_veo_video_batch(
                    image_src=source_image_for_video,
                    prompts=prompts,
                    base_output_name=output_name,
                    progress_callback=_on_progress,
                    check_cancel_callback=self._cancel_event.is_set,
                )

            if want_video and isinstance(bot_result, dict):
                _cleanup_intermediate_images(list(bot_result.get("files") or []))

            if self._cancel_event.is_set():
                raise RuntimeError("USER_CANCEL")

            if bot_result.get("status") != "success":
                err_msg = bot_result.get("message") or f"{engine_label} thực thi lỗi."
                partial = [
                    p for p in (bot_result.get("files") or [])
                    if p and os.path.isfile(p) and not _is_under_dir(p, tmp_flow_root)
                ]
                if want_video:
                    partial = [p for p in partial if not p.lower().endswith(img_exts)]
                if partial and err_msg != "USER_CANCEL":
                    saved_name = os.path.basename(partial[-1])
                    self._update_job(
                        job_id,
                        status="failed",
                        note=f"⚠️ Đã tải {saved_name} (xem Tab Thành phẩm), nhưng lỗi bước tiếp theo: {err_msg}",
                        progress=0,
                        output_file=saved_name,
                    )
                    return
                raise RuntimeError(err_msg)
            if not bot_result.get("files"):
                if not want_video and engine == "flow" and flow_mode == "custom_main_flow":
                    self._update_job(
                        job_id,
                        status="completed",
                        note="✅ Hoàn tất quy trình tùy chỉnh trên Google Flow (không có file xuất)",
                        progress=100,
                        output_file="",
                    )
                    return
                raise RuntimeError(bot_result.get("message") or f"{engine_label} không trả về video.")

            raw_files = list(bot_result["files"])
            image_files = [p for p in raw_files if p.lower().endswith(img_exts)]
            scene_files = [p for p in raw_files if not p.lower().endswith(img_exts)]
            if want_video:
                image_files = []
                if not scene_files:
                    raise RuntimeError(f"{engine_label} không tạo/tải được video kết quả (chỉ có ảnh trung gian).")
            is_image_output = not scene_files and bool(image_files)
            if is_image_output:
                final_video_path = image_files[-1]
            else:
                final_video_path = os.path.join(AFFILIATE_DOWNLOADS_DIR, output_name)
                if len(scene_files) > 1 or os.path.abspath(scene_files[0]) != os.path.abspath(final_video_path):
                    self._update_job(
                        job_id,
                        note=f"Đang ghép {len(scene_files)} cảnh bằng FFmpeg...",
                        progress=90,
                    )
                    from modules.video_core.video_editor import concat_videos

                    final_video_path = concat_videos(scene_files, final_video_path)

                if audio_path and os.path.isfile(audio_path):
                    self._update_job(
                        job_id,
                        note=f"Đang ghép âm thanh voice ({os.path.basename(audio_path)})...",
                        progress=94,
                    )
                    _mux_audio_onto_video(final_video_path, audio_path)

            final_note = f"✅ Hoàn tất ({engine_label}) → {os.path.basename(final_video_path)}"
            if job.get("upload_drive"):
                try:
                    self._update_job(job_id, note="Đang upload Google Drive...", progress=97)
                    from modules.video_core.post_processing import upload_video_to_drive

                    drive_link = upload_video_to_drive(final_video_path, os.path.basename(final_video_path))
                    final_note = f"✅ Xong ({engine_label}) + Drive: {drive_link}"
                except Exception as drv_err:
                    final_note = f"✅ Đã lưu local ({os.path.basename(final_video_path)}) — Drive bỏ qua: {drv_err}"

            self._update_job(
                job_id,
                status="completed",
                note=final_note,
                progress=100,
                output_file=os.path.basename(final_video_path),
            )
        except Exception as exc:
            msg = str(exc)
            if msg == "USER_CANCEL":
                self._update_job(
                    job_id,
                    status="pending",
                    note="Đã tạm dừng theo yêu cầu",
                    progress=0,
                )
            else:
                err_fields: dict[str, Any] = {
                    "status": "failed",
                    "note": f"Lỗi: {msg}",
                    "progress": 0,
                }
                if want_video:
                    err_fields["output_file"] = ""
                self._update_job(job_id, **err_fields)
        finally:
            for tmp in temp_files:
                try:
                    if tmp and os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass
            for td in temp_dirs:
                try:
                    if td and os.path.isdir(td):
                        shutil.rmtree(td, ignore_errors=True)
                except OSError:
                    pass


affiliate_queue_service = AffiliateQueueService()


# =========================================================================
# Affiliate Chrome Profile Management (Google Flow + Grok AI)
# =========================================================================

_CHROME_LAUNCHED: dict[str, subprocess.Popen[Any]] = {}
_CHROME_LOCK = threading.RLock()
_LOCK_FILES = (
    "SingletonLock",
    "SingletonCookie",
    "SingletonSocket",
    "DevToolsActivePort",
    "parent.lock",
    ".parentlock",
    "lock",
)


def _affiliate_chrome_specs() -> dict[str, dict[str, Any]]:
    settings = load_affiliate_settings()
    flow_url = str(settings.get("flow_url") or DEFAULT_FLOW_URL).strip() or DEFAULT_FLOW_URL
    return {
        "google_flow_firefox": {
            "id": "google_flow_firefox",
            "engine": "firefox",
            "label": "Google Flow (Mozilla Firefox · Selenium)",
            "subtitle": "Profile Mozilla Firefox 161.0 chính thức trên máy (chạy qua Selenium chuẩn)",
            "dir": AFFILIATE_FLOW_FIREFOX_PROFILE_DIR,
            "login_url": flow_url,
            "cookie_hosts": ("%google.com%", "%flow.google.com%"),
            "cookie_names": ("SID", "__Secure-1PSID", "__Secure-3PSID", "SAPISID"),
        },
        "google_flow": {
            "id": "google_flow",
            "engine": "chrome",
            "label": "Google Flow (Chrome cũ)",
            "subtitle": "Profile Chrome riêng cho flow.google.com (giữ lại dự phòng)",
            "dir": AFFILIATE_FLOW_PROFILE_DIR,
            "login_url": flow_url,
            "cookie_hosts": ("%google.com%", "%flow.google.com%"),
            "cookie_names": ("SID", "__Secure-1PSID", "__Secure-3PSID", "SAPISID"),
        },
        "grok": {
            "id": "grok",
            "engine": "chrome",
            "label": "Grok AI",
            "subtitle": "Profile trình duyệt riêng cho grok.com/imagine (tạo video bằng Grok)",
            "dir": AFFILIATE_GROK_PROFILE_DIR,
            "login_url": "https://grok.com/imagine",
            "cookie_hosts": ("%grok.com%", "%x.ai%", "%x.com%"),
            "cookie_names": ("sso", "sso-rw", "auth_token", "x-anonuserid"),
        },
    }


def _is_profile_in_use(profile_id: str, profile_dir: str) -> bool:
    with _CHROME_LOCK:
        proc = _CHROME_LAUNCHED.get(profile_id)
        if proc is not None:
            if proc.poll() is None:
                return True
            _CHROME_LAUNCHED.pop(profile_id, None)
    # Check active system processes referencing this profile dir
    norm_dir = os.path.abspath(profile_dir)
    try:
        out = subprocess.check_output(["ps", "-eo", "args"], text=True, timeout=3)
        for line in out.splitlines():
            low = line.lower()
            if norm_dir in line and ("firefox" in low or "chrome" in low or "chromium" in low):
                return True
    except Exception:
        pass
    return False


def _dir_size_mb(path: str) -> float:
    total = 0
    if not os.path.isdir(path):
        return 0.0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
    return round(total / (1024 * 1024), 1)


def _check_profile_session(profile_dir: str, hosts: tuple[str, ...], names: tuple[str, ...]) -> bool:
    # 1. Firefox cookies.sqlite (moz_cookies table)
    ff_db = os.path.join(profile_dir, "cookies.sqlite")
    if os.path.isfile(ff_db):
        try:
            now_s = int(time.time())
            conn = sqlite3.connect(f"file:{ff_db}?mode=ro", uri=True)
            try:
                host_clause = " OR ".join(["host LIKE ?"] * len(hosts))
                name_placeholders = ", ".join(["?"] * len(names))
                rows = conn.execute(
                    f"SELECT expiry FROM moz_cookies WHERE ({host_clause}) AND name IN ({name_placeholders})",
                    (*hosts, *names),
                ).fetchall()
            finally:
                conn.close()
            for (exp_val,) in rows:
                if not exp_val or int(exp_val) == 0:
                    return True
                exp_s = int(exp_val) // 1000 if int(exp_val) > 10**12 else int(exp_val)
                if exp_s > now_s:
                    return True
            return False
        except Exception:
            pass

    # 2. Chromium Cookies sqlite
    cookie_dbs = (
        os.path.join(profile_dir, "Default", "Network", "Cookies"),
        os.path.join(profile_dir, "Default", "Cookies"),
    )
    now_chrome_us = int((time.time() + 11644473600) * 1_000_000)
    for ck_path in cookie_dbs:
        if not os.path.isfile(ck_path):
            continue
        try:
            with open(ck_path, "rb") as f:
                head = f.read(16)
            if not head.startswith(b"SQLite format 3"):
                return len(head) > 0
            conn = sqlite3.connect(f"file:{ck_path}?mode=ro", uri=True)
            try:
                host_clause = " OR ".join(["host_key LIKE ?"] * len(hosts))
                name_placeholders = ", ".join(["?"] * len(names))
                rows = conn.execute(
                    f"SELECT expires_utc FROM cookies WHERE ({host_clause}) AND name IN ({name_placeholders})",
                    (*hosts, *names),
                ).fetchall()
            finally:
                conn.close()
            for (exp_us,) in rows:
                if not exp_us or int(exp_us) == 0 or int(exp_us) > now_chrome_us:
                    return True
            return False
        except Exception:
            continue
    return False


def _last_modified_str(path: str) -> str:
    if not os.path.isdir(path):
        return ""
    latest = 0.0
    for cand in (
        os.path.join(path, "cookies.sqlite"),
        os.path.join(path, "prefs.js"),
        os.path.join(path, "Default", "Network", "Cookies"),
        os.path.join(path, "Default", "Cookies"),
        os.path.join(path, "Default", "Preferences"),
        path,
    ):
        if os.path.exists(cand):
            try:
                latest = max(latest, os.path.getmtime(cand))
            except OSError:
                pass
    return datetime.fromtimestamp(latest).strftime("%H:%M %d/%m/%Y") if latest > 0 else ""


def list_affiliate_chrome_profiles() -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = []
    for pid, spec in _affiliate_chrome_specs().items():
        pdir = spec["dir"]
        try:
            os.makedirs(pdir, exist_ok=True)
        except OSError:
            pass
        in_use = _is_profile_in_use(pid, pdir)
        has_session = _check_profile_session(pdir, spec["cookie_hosts"], spec["cookie_names"])
        status = "in_use" if in_use else ("ready" if has_session else "not_logged_in")
        profiles.append(
            {
                "id": pid,
                "engine": spec.get("engine", "chrome"),
                "label": spec["label"],
                "subtitle": spec["subtitle"],
                "path": pdir,
                "login_url": spec["login_url"],
                "in_use": in_use,
                "has_session": has_session,
                "status": status,
                "size_mb": _dir_size_mb(pdir),
                "last_used": _last_modified_str(pdir),
            }
        )
    return profiles


def _resolve_firefox_binary() -> str:
    # Prefer official Mozilla Firefox installed on the machine (used by Selenium + geckodriver)
    for cand in ("/snap/bin/firefox", "/usr/bin/firefox", "/usr/bin/firefox-esr"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    for name in ("firefox", "firefox-esr"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("Không tìm thấy Mozilla Firefox chính thức trên máy.")


def _resolve_chrome_binary() -> str:
    # Prefer real google-chrome so Google OAuth / Flow sign-in works cleanly; fall back to Playwright Chromium
    for cand in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(cand)
        if found:
            return found
    ms_cache = Path.home() / ".cache" / "ms-playwright"
    if ms_cache.is_dir():
        for cand in sorted(ms_cache.glob("chromium-*/chrome-linux*/chrome"), reverse=True):
            if cand.is_file():
                return str(cand)
    raise RuntimeError("Không tìm thấy Google Chrome hoặc Chromium trên máy.")


def _cleanup_profile_locks(profile_dir: str) -> None:
    os.makedirs(profile_dir, exist_ok=True)
    for lock_name in _LOCK_FILES:
        lf = os.path.join(profile_dir, lock_name)
        if os.path.exists(lf) or os.path.islink(lf):
            try:
                os.unlink(lf)
            except OSError:
                pass
    pref_path = os.path.join(profile_dir, "Default", "Preferences")
    if os.path.isfile(pref_path):
        try:
            with open(pref_path, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)
            prof = data.setdefault("profile", {})
            prof["exit_type"] = "Normal"
            prof["exited_cleanly"] = True
            with open(pref_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            pass


def open_affiliate_chrome_profile(profile_id: str, custom_url: str = "") -> dict[str, Any]:
    specs = _affiliate_chrome_specs()
    if profile_id not in specs:
        raise ValueError(f"Profile '{profile_id}' không hợp lệ.")
    spec = specs[profile_id]
    pdir = spec["dir"]
    engine = spec.get("engine", "chrome")
    browser_name = "Firefox" if engine == "firefox" else "Chrome"
    if _is_profile_in_use(profile_id, pdir):
        raise RuntimeError(f"{browser_name} '{spec['label']}' đang mở sẵn rồi — hãy đóng cửa sổ cũ trước khi mở lại.")

    _cleanup_profile_locks(pdir)
    target_url = str(custom_url or spec["login_url"]).strip() or spec["login_url"]
    if engine == "firefox":
        browser = _resolve_firefox_binary()
        cmd = [
            browser,
            "-profile",
            pdir,
            "-no-remote",
            target_url,
        ]
    else:
        browser = _resolve_chrome_binary()
        cmd = [
            browser,
            f"--user-data-dir={pdir}",
            "--profile-directory=Default",
            "--password-store=basic",
            "--use-mock-keychain",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-session-crashed-bubble",
            "--hide-crash-restore-bubble",
            target_url,
        ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    with _CHROME_LOCK:
        _CHROME_LAUNCHED[profile_id] = proc
    return {
        "status": "success",
        "profile_id": profile_id,
        "pid": proc.pid,
        "url": target_url,
        "message": f"Đã mở {browser_name} {spec['label']} → {target_url}",
    }


def _normalize_cookie_list(raw_cookies: str) -> list[dict[str, Any]]:
    data = json.loads(raw_cookies)
    if isinstance(data, dict) and isinstance(data.get("cookies"), list):
        data = data["cookies"]
    if not isinstance(data, list) or not data:
        raise ValueError("Cookie JSON phải là mảng JSON hợp lệ (export từ Cookie-Editor / EditThisCookie).")

    same_site_map = {
        "no_restriction": "None",
        "none": "None",
        "lax": "Lax",
        "strict": "Strict",
        "unspecified": "Lax",
    }
    normalized: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        value = str(item.get("value") or "")
        domain = str(item.get("domain") or "").strip()
        if not (name and domain):
            continue
        ck: dict[str, Any] = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": str(item.get("path") or "/"),
            "secure": bool(item.get("secure", True)),
            "httpOnly": bool(item.get("httpOnly", False)),
            "sameSite": same_site_map.get(str(item.get("sameSite") or "lax").lower(), "Lax"),
        }
        if ck["sameSite"] == "None":
            ck["secure"] = True
        exp = item.get("expirationDate") or item.get("expires")
        if exp and not item.get("session"):
            try:
                ck["expires"] = float(exp)
            except (TypeError, ValueError):
                pass
        normalized.append(ck)
    if not normalized:
        raise ValueError("Không tìm thấy cookie hợp lệ nào trong chuỗi JSON.")
    return normalized


def import_affiliate_cookies(profile_id: str, raw_cookies: str) -> dict[str, Any]:
    specs = _affiliate_chrome_specs()
    if profile_id not in specs:
        raise ValueError(f"Profile Chrome '{profile_id}' không hợp lệ.")
    spec = specs[profile_id]
    pdir = spec["dir"]
    if _is_profile_in_use(profile_id, pdir):
        raise RuntimeError(f"Hãy đóng cửa sổ Chrome '{spec['label']}' trước khi nạp Cookie JSON.")

    cookies = _normalize_cookie_list(raw_cookies)
    _cleanup_profile_locks(pdir)

    from playwright.sync_api import sync_playwright

    engine = spec.get("engine", "chrome")
    with sync_playwright() as p:
        ctx = None
        last_err = None
        if engine == "firefox":
            try:
                ctx = p.firefox.launch_persistent_context(user_data_dir=pdir, headless=True)
            except Exception as exc:
                last_err = exc
        else:
            for channel in ("chrome", None):
                try:
                    kw: dict[str, Any] = {
                        "user_data_dir": pdir,
                        "headless": True,
                        "args": [
                            "--profile-directory=Default",
                            "--password-store=basic",
                            "--use-mock-keychain",
                        ],
                    }
                    if channel:
                        kw["channel"] = channel
                    ctx = p.chromium.launch_persistent_context(**kw)
                    break
                except Exception as exc:
                    last_err = exc
        if ctx is None:
            raise RuntimeError(f"Không thể mở profile để nạp cookie: {last_err}")
        try:
            ctx.add_cookies(cookies)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.wait_for_timeout(400)
        finally:
            ctx.close()

    has_session = _check_profile_session(pdir, spec["cookie_hosts"], spec["cookie_names"])
    return {
        "status": "success",
        "profile_id": profile_id,
        "added": len(cookies),
        "has_session": has_session,
        "message": f"Đã nạp {len(cookies)} cookie vào profile {spec['label']}.",
    }


def reset_affiliate_chrome_profile(profile_id: str) -> dict[str, Any]:
    specs = _affiliate_chrome_specs()
    if profile_id not in specs:
        raise ValueError(f"Profile Chrome '{profile_id}' không hợp lệ.")
    spec = specs[profile_id]
    pdir = spec["dir"]
    if _is_profile_in_use(profile_id, pdir):
        raise RuntimeError(f"Chrome '{spec['label']}' đang chạy — hãy đóng cửa sổ trước khi reset.")
    if os.path.isdir(pdir):
        shutil.rmtree(pdir)
    os.makedirs(pdir, exist_ok=True)
    return {
        "status": "success",
        "profile_id": profile_id,
        "message": f"Đã xóa phiên cũ của Chrome {spec['label']}. Bạn có thể bấm 'Mở & Đăng nhập' tài khoản mới.",
    }


# =========================================================================
# Companion Mode (Normal Chrome + Auto Downloads Watcher + Post-processing)
# =========================================================================

_WATCH_VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm")
_WATCH_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
_TEMP_DOWNLOAD_SUFFIXES = (".crdownload", ".part", ".tmp", ".download", ".opdownload")


def _sanitize_output_filename(raw_name: str, fallback_ext: str = ".mp4") -> str:
    base = os.path.basename(str(raw_name or "").strip())
    stem, ext = os.path.splitext(base)
    clean_stem = re.sub(r"[^0-9A-Za-zÀ-ỹà-ỹ_\-\. ]+", "_", stem).strip(" ._-")
    if not clean_stem:
        clean_stem = f"Flow_{int(time.time())}"
    clean_ext = ext.lower() if ext else fallback_ext
    return f"{clean_stem}{clean_ext}"


def _unique_output_path(dest_name: str) -> str:
    os.makedirs(AFFILIATE_DOWNLOADS_DIR, exist_ok=True)
    safe_name = _sanitize_output_filename(dest_name)
    stem, ext = os.path.splitext(safe_name)
    candidate = safe_join_under(AFFILIATE_DOWNLOADS_DIR, safe_name)
    if not os.path.exists(candidate):
        return candidate
    ts = datetime.now().strftime("%H%M%S")
    candidate = safe_join_under(AFFILIATE_DOWNLOADS_DIR, f"{stem}_{ts}{ext}")
    idx = 2
    while os.path.exists(candidate):
        candidate = safe_join_under(AFFILIATE_DOWNLOADS_DIR, f"{stem}_{ts}_{idx}{ext}")
        idx += 1
    return candidate


def _is_watchable_file(filename: str, include_images: bool) -> bool:
    if not filename or filename.startswith("."):
        return False
    lower = filename.lower()
    if lower.endswith(_TEMP_DOWNLOAD_SUFFIXES):
        return False
    if lower.endswith(_WATCH_VIDEO_EXTS):
        return True
    if include_images and lower.endswith(_WATCH_IMAGE_EXTS):
        return True
    return False


class DownloadsWatcherService:
    """Watches user's normal Chrome Downloads folder and auto-imports finished Flow outputs."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._known_keys: set[tuple[str, int, int]] = set()
        self._imported_sources: set[str] = set()
        self._pending_sizes: dict[str, tuple[int, float]] = {}
        self._recent_imports: deque[dict[str, Any]] = deque(maxlen=40)
        self._last_error: str = ""
        self._active_watch_dir: str = ""
        self._started_at: float = 0.0

    def _snapshot_dir_locked(self, watch_dir: str) -> set[tuple[str, int, int]]:
        keys: set[tuple[str, int, int]] = set()
        if not watch_dir or not os.path.isdir(watch_dir):
            return keys
        try:
            for name in os.listdir(watch_dir):
                fpath = os.path.join(watch_dir, name)
                if not os.path.isfile(fpath):
                    continue
                st = os.stat(fpath)
                keys.add((name, int(st.st_size), int(st.st_mtime)))
        except OSError:
            pass
        return keys

    def start_if_enabled(self) -> None:
        settings = load_affiliate_settings()
        if settings.get("watch_enabled", True):
            self.reconfigure(
                enabled=True,
                watch_dir=settings["watch_dir"],
                auto_mux_audio=settings.get("watch_auto_mux_audio", ""),
                include_images=bool(settings.get("watch_include_images", True)),
            )

    def reconfigure(
        self,
        *,
        enabled: bool | None = None,
        watch_dir: str | None = None,
        auto_mux_audio: str | None = None,
        include_images: bool | None = None,
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        if enabled is not None:
            updates["watch_enabled"] = bool(enabled)
        if watch_dir is not None:
            updates["watch_dir"] = str(watch_dir).strip() or DEFAULT_WATCH_DIR
        if auto_mux_audio is not None:
            updates["watch_auto_mux_audio"] = str(auto_mux_audio).strip()
        if include_images is not None:
            updates["watch_include_images"] = bool(include_images)
        settings = save_affiliate_settings(updates) if updates else load_affiliate_settings()

        with self._lock:
            target_dir = settings["watch_dir"]
            want_on = bool(settings["watch_enabled"])
            was_running = self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()
            dir_changed = target_dir != self._active_watch_dir

            if not want_on:
                self._stop_event.set()
                self._pending_sizes.clear()
                append_affiliate_log("⏸️ Đã tạm tắt tự động gom file từ Downloads.")
            else:
                if (not was_running) or dir_changed:
                    self._active_watch_dir = target_dir
                    self._known_keys = self._snapshot_dir_locked(target_dir)
                    self._pending_sizes.clear()
                    self._last_error = ""
                    self._started_at = time.time()
                    if not was_running:
                        self._stop_event.clear()
                        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
                        self._thread.start()
                    append_affiliate_log(f"👀 Đang tự động theo dõi thư mục Downloads: {target_dir}")
        return self.get_status()

    def _import_path_internal(
        self,
        src_path: str,
        *,
        audio_filename: str = "",
        source_tag: str = "auto_watch",
    ) -> dict[str, Any]:
        if not os.path.isfile(src_path):
            raise FileNotFoundError(f"Không tìm thấy file nguồn: {src_path}")
        orig_name = os.path.basename(src_path)
        stem, ext = os.path.splitext(orig_name)
        lower_ext = ext.lower()
        is_video = lower_ext in _WATCH_VIDEO_EXTS
        is_image = lower_ext in _WATCH_IMAGE_EXTS
        if not (is_video or is_image):
            raise ValueError(f"Định dạng file không hỗ trợ: {orig_name}")

        dest_prefix = "Flow_" if not orig_name.lower().startswith("flow_") else ""
        dest_path = _unique_output_path(f"{dest_prefix}{stem}{lower_ext}")
        shutil.copy2(src_path, dest_path)

        muxed_audio = ""
        if is_video and audio_filename and audio_filename != "Mặc định":
            try:
                audio_path = resolve_input_media_path(audio_filename, "audios")
                if audio_path and os.path.isfile(audio_path):
                    _mux_audio_onto_video(dest_path, audio_path)
                    muxed_audio = os.path.basename(audio_path)
            except Exception as mux_err:
                append_affiliate_log(f"⚠️ Không ghép được voice ({audio_filename}) cho {os.path.basename(dest_path)}: {mux_err}")

        out_name = os.path.basename(dest_path)
        item = {
            "filename": out_name,
            "source_name": orig_name,
            "media_type": "video" if is_video else "image",
            "size": os.path.getsize(dest_path),
            "muxed_audio": muxed_audio,
            "source_tag": source_tag,
            "imported_at": datetime.now().strftime("%H:%M:%S %d/%m/%Y"),
            "url": f"/api/affiliate/output-file/{out_name}",
        }
        with self._lock:
            self._imported_sources.add(orig_name)
            self._recent_imports.appendleft(item)
        voice_msg = f" + ghép voice {muxed_audio}" if muxed_audio else ""
        append_affiliate_log(f"📥 Đã gom từ Downloads → {out_name}{voice_msg}")
        return item

    def import_candidate(self, filename: str, audio_filename: str = "") -> dict[str, Any]:
        settings = load_affiliate_settings()
        watch_dir = settings["watch_dir"]
        if not os.path.isdir(watch_dir):
            raise FileNotFoundError(f"Thư mục theo dõi không tồn tại: {watch_dir}")
        src_path = safe_join_under(watch_dir, os.path.basename(filename))
        chosen_audio = str(audio_filename or settings.get("watch_auto_mux_audio") or "").strip()
        return self._import_path_internal(src_path, audio_filename=chosen_audio, source_tag="manual_import")

    def list_candidates(self, limit: int = 20) -> list[dict[str, Any]]:
        settings = load_affiliate_settings()
        watch_dir = settings["watch_dir"]
        include_images = bool(settings.get("watch_include_images", True))
        if not os.path.isdir(watch_dir):
            return []
        rows: list[tuple[float, dict[str, Any]]] = []
        with self._lock:
            imported_set = set(self._imported_sources)
        try:
            for name in os.listdir(watch_dir):
                if not _is_watchable_file(name, include_images):
                    continue
                fpath = os.path.join(watch_dir, name)
                if not os.path.isfile(fpath):
                    continue
                try:
                    st = os.stat(fpath)
                except OSError:
                    continue
                if st.st_size <= 0:
                    continue
                is_video = name.lower().endswith(_WATCH_VIDEO_EXTS)
                rows.append(
                    (
                        st.st_mtime,
                        {
                            "filename": name,
                            "media_type": "video" if is_video else "image",
                            "size": st.st_size,
                            "mtime": st.st_mtime,
                            "modified_at": datetime.fromtimestamp(st.st_mtime).strftime("%H:%M %d/%m/%Y"),
                            "already_imported": name in imported_set,
                        },
                    )
                )
        except OSError as exc:
            with self._lock:
                self._last_error = str(exc)
            return []
        rows.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in rows[: max(1, min(limit, 50))]]

    def get_status(self) -> dict[str, Any]:
        settings = load_affiliate_settings()
        watch_dir = settings["watch_dir"]
        with self._lock:
            running = bool(
                settings.get("watch_enabled", True)
                and self._thread is not None
                and self._thread.is_alive()
                and not self._stop_event.is_set()
            )
            recent = list(self._recent_imports)
            last_err = self._last_error
        return {
            "enabled": bool(settings.get("watch_enabled", True)),
            "running": running,
            "watch_dir": watch_dir,
            "dir_exists": os.path.isdir(watch_dir),
            "auto_mux_audio": settings.get("watch_auto_mux_audio", ""),
            "include_images": bool(settings.get("watch_include_images", True)),
            "recent_imports": recent,
            "imported_count": len(recent),
            "last_error": last_err,
            "candidates": self.list_candidates(limit=20),
        }

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                settings = load_affiliate_settings()
                if not settings.get("watch_enabled", True):
                    break
                watch_dir = settings["watch_dir"]
                include_images = bool(settings.get("watch_include_images", True))
                auto_audio = str(settings.get("watch_auto_mux_audio") or "").strip()

                if not os.path.isdir(watch_dir):
                    with self._lock:
                        self._last_error = f"Thư mục không tồn tại: {watch_dir}"
                    self._stop_event.wait(3.0)
                    continue

                with self._lock:
                    self._last_error = ""
                    known = self._known_keys

                now = time.time()
                current_names: set[str] = set()
                for name in os.listdir(watch_dir):
                    if not _is_watchable_file(name, include_images):
                        continue
                    fpath = os.path.join(watch_dir, name)
                    if not os.path.isfile(fpath):
                        continue
                    try:
                        st = os.stat(fpath)
                    except OSError:
                        continue
                    if st.st_size < 1024:
                        continue
                    current_names.add(name)
                    key = (name, int(st.st_size), int(st.st_mtime))
                    if key in known:
                        continue
                    # Wait until file size is stable across at least 1.5s so partial Chrome downloads are never copied
                    prev = self._pending_sizes.get(name)
                    if prev is None or prev[0] != st.st_size:
                        self._pending_sizes[name] = (st.st_size, now)
                        continue
                    if (now - prev[1]) < 1.5:
                        continue
                    # Double-check no corresponding .crdownload/.part file exists
                    if any(os.path.exists(fpath + sfx) for sfx in _TEMP_DOWNLOAD_SUFFIXES):
                        continue
                    try:
                        self._import_path_internal(fpath, audio_filename=auto_audio, source_tag="auto_watch")
                    except Exception as imp_err:
                        append_affiliate_log(f"⚠️ Lỗi gom file {name}: {imp_err}")
                    finally:
                        with self._lock:
                            self._known_keys.add(key)
                        self._pending_sizes.pop(name, None)

                # Prune vanished pending items
                for stale in [k for k in list(self._pending_sizes) if k not in current_names]:
                    self._pending_sizes.pop(stale, None)
            except Exception as exc:
                with self._lock:
                    self._last_error = str(exc)
            self._stop_event.wait(2.0)


downloads_watcher = DownloadsWatcherService()


def mux_existing_output(output_filename: str, audio_filename: str) -> dict[str, Any]:
    """Overlay voice audio onto an existing output video, producing a new voiced MP4."""
    src_video = safe_join_under(AFFILIATE_DOWNLOADS_DIR, os.path.basename(output_filename))
    if not os.path.isfile(src_video):
        raise FileNotFoundError(f"Không tìm thấy video thành phẩm: {output_filename}")
    if not src_video.lower().endswith(_WATCH_VIDEO_EXTS):
        raise ValueError("Chỉ hỗ trợ ghép âm thanh vào file video (.mp4 / .mov / .webm / .mkv).")

    audio_path = resolve_input_media_path(audio_filename, "audios")
    if not audio_path or not os.path.isfile(audio_path):
        raise FileNotFoundError(f"Không tìm thấy file Voice Audio: {audio_filename}")

    stem, _ = os.path.splitext(os.path.basename(src_video))
    aud_stem = os.path.splitext(os.path.basename(audio_path))[0]
    new_path = _unique_output_path(f"{stem}_Voice_{aud_stem}.mp4")
    shutil.copy2(src_video, new_path)
    try:
        _mux_audio_onto_video(new_path, audio_path)
    except Exception:
        try:
            if os.path.exists(new_path):
                os.remove(new_path)
        except OSError:
            pass
        raise
    out_name = os.path.basename(new_path)
    append_affiliate_log(f"🎙️ Đã ghép voice ({os.path.basename(audio_path)}) → {out_name}")
    return {
        "status": "success",
        "filename": out_name,
        "url": f"/api/affiliate/output-file/{out_name}",
        "size": os.path.getsize(new_path),
    }


def rename_existing_output(old_filename: str, new_filename: str) -> dict[str, Any]:
    old_path = safe_join_under(AFFILIATE_DOWNLOADS_DIR, os.path.basename(old_filename))
    if not os.path.isfile(old_path):
        raise FileNotFoundError(f"Không tìm thấy file: {old_filename}")
    _, old_ext = os.path.splitext(old_path)
    clean_new = _sanitize_output_filename(new_filename, fallback_ext=old_ext or ".mp4")
    if not os.path.splitext(clean_new)[1]:
        clean_new = clean_new + (old_ext or ".mp4")
    new_path = safe_join_under(AFFILIATE_DOWNLOADS_DIR, clean_new)
    if os.path.abspath(new_path) == os.path.abspath(old_path):
        return {"status": "success", "filename": os.path.basename(old_path)}
    if os.path.exists(new_path):
        raise FileExistsError(f"Tên file '{clean_new}' đã tồn tại.")
    os.rename(old_path, new_path)
    return {"status": "success", "filename": os.path.basename(new_path)}


def save_uploaded_output(raw_filename: str, content: bytes, audio_filename: str = "") -> dict[str, Any]:
    _, ext = os.path.splitext(raw_filename or "video.mp4")
    lower_ext = (ext or ".mp4").lower()
    if lower_ext not in (_WATCH_VIDEO_EXTS + _WATCH_IMAGE_EXTS):
        raise ValueError(f"Định dạng file không hỗ trợ: {raw_filename}")
    dest_path = _unique_output_path(raw_filename)
    with open(dest_path, "wb") as f:
        f.write(content)
    muxed_audio = ""
    if lower_ext in _WATCH_VIDEO_EXTS and audio_filename and audio_filename != "Mặc định":
        audio_path = resolve_input_media_path(audio_filename, "audios")
        if audio_path and os.path.isfile(audio_path):
            _mux_audio_onto_video(dest_path, audio_path)
            muxed_audio = os.path.basename(audio_path)
    out_name = os.path.basename(dest_path)
    append_affiliate_log(f"📤 Đã thêm trực tiếp vào Thành Phẩm: {out_name}")
    return {
        "filename": out_name,
        "media_type": "video" if lower_ext in _WATCH_VIDEO_EXTS else "image",
        "size": os.path.getsize(dest_path),
        "muxed_audio": muxed_audio,
        "url": f"/api/affiliate/output-file/{out_name}",
    }
