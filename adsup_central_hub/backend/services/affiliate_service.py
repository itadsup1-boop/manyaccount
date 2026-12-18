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
PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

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

AFFILIATE_BASE_DIR = os.path.abspath(os.path.join(PROJECT_ROOT, "..", "Video Affiliate"))
AFFILIATE_INPUTS_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "inputs")
AFFILIATE_DOWNLOADS_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "downloads")
AFFILIATE_PROMPTS_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "prompts")
AFFILIATE_CONFIG_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "config")
AFFILIATE_FLOW_PROFILE_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "google_flow")
AFFILIATE_GROK_PROFILE_DIR = os.path.join(AFFILIATE_BASE_DIR, "assets", "grok")

SETTINGS_PATH = os.path.join(AFFILIATE_CONFIG_DIR, "affiliate_settings.json")
QUEUE_PATH = os.path.join(AFFILIATE_CONFIG_DIR, "affiliate_queue.json")
DEFAULT_FLOW_URL = (
    "https://flow.google.com/project/fd01a4a9-1a97-48bf-a3ff-6ab8762fa4a5"
    "/tool/091a7dee-d388-4d67-a81c-184042bd6fa3"
)

VALID_ENGINES = {"flow", "grok"}
VALID_FLOW_MODES = {
    "fashion_tryon",
    "product_ad",
    "custom_project",
    "frames_to_video",
    "ingredients_to_video",
}
VALID_ASPECT_RATIOS = {"9:16", "16:9", "1:1"}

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


DEFAULT_SETTINGS: dict[str, Any] = {
    "video_engine": "flow",
    "flow_url": DEFAULT_FLOW_URL,
    "flow_mode": "fashion_tryon",
    "flow_aspect_ratio": "9:16",
    "use_nano_banana": False,
    "upload_drive": False,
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
    if merged.get("flow_mode") not in VALID_FLOW_MODES:
        merged["flow_mode"] = "custom_project"
    if merged.get("flow_aspect_ratio") not in VALID_ASPECT_RATIOS:
        merged["flow_aspect_ratio"] = "9:16"
    merged["flow_url"] = str(merged.get("flow_url") or DEFAULT_FLOW_URL).strip() or DEFAULT_FLOW_URL
    merged["use_nano_banana"] = bool(merged.get("use_nano_banana", False))
    merged["upload_drive"] = bool(merged.get("upload_drive", False))
    return merged


def save_affiliate_settings(updates: dict[str, Any]) -> dict[str, Any]:
    current = load_affiliate_settings()
    if "video_engine" in updates and str(updates["video_engine"]).strip() in VALID_ENGINES:
        current["video_engine"] = str(updates["video_engine"]).strip()
    if "flow_url" in updates:
        url = str(updates["flow_url"] or "").strip()
        current["flow_url"] = url or DEFAULT_FLOW_URL
    if "flow_mode" in updates and str(updates["flow_mode"]).strip() in VALID_FLOW_MODES:
        current["flow_mode"] = str(updates["flow_mode"]).strip()
    if "flow_aspect_ratio" in updates and str(updates["flow_aspect_ratio"]).strip() in VALID_ASPECT_RATIOS:
        current["flow_aspect_ratio"] = str(updates["flow_aspect_ratio"]).strip()
    if "use_nano_banana" in updates:
        current["use_nano_banana"] = bool(updates["use_nano_banana"])
    if "upload_drive" in updates:
        current["upload_drive"] = bool(updates["upload_drive"])
    _atomic_write_json(SETTINGS_PATH, current)
    return current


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
                "flow_url": flow_url,
                "flow_mode": flow_mode,
                "flow_aspect_ratio": aspect_ratio,
                "age_group": str(raw_job.get("age_group") or "Người lớn"),
                "duration": str(raw_job.get("duration") or ("8s" if flow_mode == "fashion_tryon" else "15s")),
                "fashion_only_image": bool(raw_job.get("fashion_only_image", False)),
                "product_ad_config": dict(raw_job.get("product_ad_config") or {}),
                "use_nano_banana": use_nano,
                "upload_drive": bool(
                    raw_job.get("upload_drive", settings.get("upload_drive", False))
                ),
                "prompt": str(raw_job.get("prompt") or "").strip(),
                "outfit": str(raw_job.get("outfit") or "").strip(),
                "status": "pending",
                "note": f"Sẵn sàng ({'Google Flow' if engine == 'flow' else 'Grok AI'} · {flow_mode})",
                "progress": 0,
                "output_file": "",
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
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
                    if active_flow_session is None:
                        from modules.automation.flow_video_bot import FlowBrowserSession

                        active_flow_session = FlowBrowserSession(AFFILIATE_FLOW_PROFILE_DIR)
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
            if not prompts and not (engine == "flow" and flow_mode in {"product_ad", "fashion_tryon"}):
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

            if engine == "flow":
                from modules.automation.flow_video_bot import generate_flow_video_batch

                bot_result = generate_flow_video_batch(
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

            if self._cancel_event.is_set():
                raise RuntimeError("USER_CANCEL")

            if bot_result.get("status") != "success" or not bot_result.get("files"):
                raise RuntimeError(bot_result.get("message") or f"{engine_label} không trả về video.")

            scene_files = list(bot_result["files"])
            is_image_output = len(scene_files) == 1 and scene_files[0].lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
            if is_image_output:
                final_video_path = scene_files[0]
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
                self._update_job(
                    job_id,
                    status="failed",
                    note=f"Lỗi: {msg}",
                    progress=0,
                )
        finally:
            for tmp in temp_files:
                try:
                    if tmp and os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass


affiliate_queue_service = AffiliateQueueService()


# =========================================================================
# Affiliate Chrome Profile Management (Google Flow + Grok AI)
# =========================================================================

_CHROME_LAUNCHED: dict[str, subprocess.Popen[Any]] = {}
_CHROME_LOCK = threading.RLock()
_LOCK_FILES = ("SingletonLock", "SingletonCookie", "SingletonSocket", "DevToolsActivePort")


def _affiliate_chrome_specs() -> dict[str, dict[str, Any]]:
    settings = load_affiliate_settings()
    flow_url = str(settings.get("flow_url") or DEFAULT_FLOW_URL).strip() or DEFAULT_FLOW_URL
    return {
        "google_flow": {
            "id": "google_flow",
            "label": "Google Flow",
            "subtitle": "Profile Chrome riêng cho flow.google.com (dùng credit Google AI Pro/Ultra, không cần Nano Banana)",
            "dir": AFFILIATE_FLOW_PROFILE_DIR,
            "login_url": flow_url,
            "cookie_hosts": ("%google.com%", "%flow.google.com%"),
            "cookie_names": ("SID", "__Secure-1PSID", "__Secure-3PSID", "SAPISID"),
        },
        "grok": {
            "id": "grok",
            "label": "Grok AI",
            "subtitle": "Profile Chrome riêng cho grok.com/imagine (tạo video bằng Grok)",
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
    # Check active system processes referencing this user-data-dir
    norm_dir = os.path.abspath(profile_dir)
    try:
        out = subprocess.check_output(["ps", "-eo", "args"], text=True, timeout=3)
        for line in out.splitlines():
            if norm_dir in line and ("chrome" in line.lower() or "chromium" in line.lower()):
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
        os.makedirs(pdir, exist_ok=True)
        in_use = _is_profile_in_use(pid, pdir)
        has_session = _check_profile_session(pdir, spec["cookie_hosts"], spec["cookie_names"])
        status = "in_use" if in_use else ("ready" if has_session else "not_logged_in")
        profiles.append(
            {
                "id": pid,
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
        raise ValueError(f"Profile Chrome '{profile_id}' không hợp lệ.")
    spec = specs[profile_id]
    pdir = spec["dir"]
    if _is_profile_in_use(profile_id, pdir):
        raise RuntimeError(f"Chrome '{spec['label']}' đang mở sẵn rồi — hãy đóng cửa sổ cũ trước khi mở lại.")

    _cleanup_profile_locks(pdir)
    browser = _resolve_chrome_binary()
    target_url = str(custom_url or spec["login_url"]).strip() or spec["login_url"]
    cmd = [
        browser,
        f"--user-data-dir={pdir}",
        "--profile-directory=Default",
        "--password-store=basic",
        "--use-mock-keychain",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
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
        "message": f"Đã mở Chrome {spec['label']} → {target_url}",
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

    with sync_playwright() as p:
        ctx = None
        last_err = None
        for channel in ("chrome", None):
            try:
                kw: dict[str, Any] = {
                    "user_data_dir": pdir,
                    "headless": True,
                    "args": [
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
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
