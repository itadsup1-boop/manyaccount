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


def _calc_flow_clip_count(duration_raw: Any, *, clip_seconds: int = 8, max_clips: int = 4) -> tuple[int, int]:
    """Return `(clip_count, target_seconds)` for chaining 8s Flow clips (8s->1, 16s->2, 24s->3, 32s->4)."""
    m = re.search(r"(\d+)", str(duration_raw or ""))
    sec = int(m.group(1)) if m else clip_seconds
    if sec <= 0:
        sec = clip_seconds
    count = max(1, min(max_clips, (sec + clip_seconds - 1) // clip_seconds))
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

DEFAULT_SETTINGS: dict[str, Any] = {
    "video_engine": "flow",
    "flow_browser": "firefox",
    "flow_url": DEFAULT_FLOW_URL,
    "flow_mode": "fashion_tryon",
    "flow_aspect_ratio": "9:16",
    "flow_image_model": DEFAULT_FLOW_IMAGE_MODEL,
    "flow_video_model": DEFAULT_FLOW_VIDEO_MODEL,
    "flow_image_output_count": DEFAULT_FLOW_IMAGE_OUTPUT_COUNT,
    "use_nano_banana": False,
    "upload_drive": False,
    "watch_dir": DEFAULT_WATCH_DIR,
    "watch_enabled": True,
    "watch_auto_mux_audio": "",
    "watch_include_images": True,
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
    merged["flow_image_output_count"] = _normalize_flow_output_count(merged.get("flow_image_output_count"))
    merged["flow_url"] = str(merged.get("flow_url") or DEFAULT_FLOW_URL).strip() or DEFAULT_FLOW_URL
    merged["use_nano_banana"] = bool(merged.get("use_nano_banana", False))
    merged["upload_drive"] = bool(merged.get("upload_drive", False))
    watch_dir = str(merged.get("watch_dir") or DEFAULT_WATCH_DIR).strip() or DEFAULT_WATCH_DIR
    merged["watch_dir"] = os.path.expanduser(watch_dir)
    merged["watch_enabled"] = bool(merged.get("watch_enabled", True))
    merged["watch_auto_mux_audio"] = str(merged.get("watch_auto_mux_audio") or "").strip()
    merged["watch_include_images"] = bool(merged.get("watch_include_images", True))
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
    if "flow_image_output_count" in updates:
        current["flow_image_output_count"] = _normalize_flow_output_count(
            updates["flow_image_output_count"], default=current["flow_image_output_count"]
        )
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


def complete_missing_scene_prompts(
    scene_prompts: list[str],
    *,
    aspect_ratio: str = "9:16",
    image_prompt: str = "",
    age_group: str = "Người lớn",
    clip_seconds: int = 8,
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
    instruction = (
        f"Bạn là đạo diễn hình ảnh viết prompt tạo video AI thời trang (Google Flow), tổng cộng {total} cảnh liên tiếp "
        f"(mỗi cảnh ~{clip_seconds} giây, tỷ lệ khung hình {aspect_ratio}, nhóm mẫu: {age_group}).\n"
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
        "4. Dùng CÙNG NGÔN NGỮ với prompt người dùng đã nhập (tiếng Việt nếu người dùng nhập tiếng Việt, tiếng Anh nếu nhập tiếng Anh).\n"
        f"5. Mỗi cảnh [TRỐNG] viết 1 đoạn ngắn gọn (1-3 câu) mô tả 1 chuyển động/góc máy liên tục ~{clip_seconds} giây, "
        "nhắc rõ giữ nguyên nền, nhân vật và trang phục. KHÔNG ghi tiêu đề 'Cảnh X:', '--- CẢNH X ---', dấu gạch đầu dòng hay markdown.\n"
        f"6. Trả về đúng JSON object {{\"scenes\": [...]}} gồm ĐÚNG {total} chuỗi theo thứ tự từ Cảnh 1 đến Cảnh {total}."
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
                for idx in missing_indices:
                    cand = _strip_scene_heading(str(raw_out[idx] or ""))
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
                "settings": load_affiliate_settings(),
            }

    def enqueue_job(self, raw_job: dict[str, Any]) -> dict[str, Any]:
        settings = load_affiliate_settings()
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

        with self._lock:
            raw_garments = raw_job.get("garment_images") or []
            if isinstance(raw_garments, str):
                raw_garments = [x.strip() for x in raw_garments.split(",") if x.strip()]
            job = {
                "id": str(raw_job.get("id") or f"aff_{int(time.time())}_{uuid.uuid4().hex[:6]}"),
                "row_index": len(self._queue) + 1,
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
                "flow_image_output_count": flow_image_output_count,
                "age_group": str(raw_job.get("age_group") or "Người lớn"),
                "duration": str(raw_job.get("duration") or ("8s" if flow_mode in {"fashion_tryon", "custom_main_flow"} else "15s")),
                "fashion_only_image": bool(raw_job.get("fashion_only_image", False)),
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
            self._queue.append(job)
            self._persist_locked()
            return dict(job)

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
        finally:
            if active_flow_session is not None:
                active_flow_session.close()
            with self._lock:
                self._is_rendering = False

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
                    from modules.automation.flow_custom_runner import run_custom_flow_workflow

                    wf = custom_wf or load_custom_flow_workflow()
                    img_tmp_dir = ""
                    if want_video:
                        os.makedirs(tmp_flow_root, exist_ok=True)
                        safe_job = re.sub(r"[^A-Za-z0-9_.-]+", "_", job_id)[:48] or "job"
                        img_tmp_dir = tempfile.mkdtemp(prefix=f"{safe_job}_", dir=tmp_flow_root)
                        temp_dirs.append(img_tmp_dir)

                    clip_count, target_sec = _calc_flow_clip_count(job.get("duration")) if want_video else (1, 8)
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
                            image_output_count=_normalize_flow_output_count(job.get("flow_image_output_count")),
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
                            resolved_scenes = complete_missing_scene_prompts(
                                scene_slots,
                                aspect_ratio=str(job.get("flow_aspect_ratio") or "9:16"),
                                image_prompt=prompts[0] if prompts else prompt_raw,
                                age_group=str(job.get("age_group") or "Người lớn"),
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
                            note=f"[NỐI CLIP] Thời lượng {target_sec}s → sẽ tạo {clip_count} clip (~8s/clip) liên tiếp trong cùng 1 project Flow bằng frame cuối rồi ghép FFmpeg.",
                            progress=10,
                        )
                        for clip_idx in range(1, clip_count + 1):
                            if self._cancel_event.is_set():
                                bot_result = {"status": "error", "message": "USER_CANCEL", "files": []}
                                break
                            clip_vp = re.sub(
                                r"(thời\s*lượng\s*)\d+\s*s",
                                r"\g<1>8s",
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
                                image_output_count=_normalize_flow_output_count(job.get("flow_image_output_count")),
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
