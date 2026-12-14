#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════
  chatgpt_logger.py — Bộ ghi log chi tiết cho các lượt gọi ChatGPT

  Lưu vết toàn bộ:
  - Prompt gửi đi
  - Raw response từ ChatGPT UI
  - JSON result sau khi parse
  - Metadata kênh (id_tiktok), URL bài viết/nguồn, timestamp, status
═══════════════════════════════════════════════════════
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
CHATGPT_LOG_DIR = os.path.join(PROJECT_ROOT, "data", "chatgpt_logs")
HISTORY_LOG_PATH = os.path.join(CHATGPT_LOG_DIR, "chatgpt_history.jsonl")

_LOG_LOCK = threading.Lock()
try:
    _HISTORY_MAX_BYTES = max(
        1024 * 1024,
        int(float(os.getenv("CHATGPT_HISTORY_MAX_MB", "5")) * 1024 * 1024),
    )
except (TypeError, ValueError):
    _HISTORY_MAX_BYTES = 5 * 1024 * 1024
try:
    _HISTORY_KEEP_LINES = max(
        100, int(os.getenv("CHATGPT_HISTORY_KEEP_LINES", "5000"))
    )
except (TypeError, ValueError):
    _HISTORY_KEEP_LINES = 5000

try:
    _SUCCESS_LOGS_PER_CHANNEL = max(
        1, int(os.getenv("CHATGPT_SUCCESS_LOGS_PER_CHANNEL", "100"))
    )
except (TypeError, ValueError):
    _SUCCESS_LOGS_PER_CHANNEL = 100
try:
    _FAILURE_LOGS_PER_CHANNEL = max(
        1, int(os.getenv("CHATGPT_FAILURE_LOGS_PER_CHANNEL", "30"))
    )
except (TypeError, ValueError):
    _FAILURE_LOGS_PER_CHANNEL = 30
try:
    _READER_DEBUG_LOGS_TOTAL = max(
        1, int(os.getenv("CHATGPT_READER_DEBUG_LOGS_TOTAL", "30"))
    )
except (TypeError, ValueError):
    _READER_DEBUG_LOGS_TOTAL = 30
try:
    _LOG_CLEANUP_INTERVAL_SECONDS = max(
        0, int(os.getenv("CHATGPT_LOG_CLEANUP_INTERVAL_SECONDS", "300"))
    )
except (TypeError, ValueError):
    _LOG_CLEANUP_INTERVAL_SECONDS = 300


def prune_chatgpt_logs(
    *,
    force: bool = False,
    log_dir: str | os.PathLike[str] | None = None,
    success_keep_per_channel: int = _SUCCESS_LOGS_PER_CHANNEL,
    failure_keep_per_channel: int = _FAILURE_LOGS_PER_CHANNEL,
    reader_debug_keep_total: int = _READER_DEBUG_LOGS_TOTAL,
) -> dict[str, int]:
    """Delete old per-request ChatGPT logs while preserving recent learning data.

    Successful logs are still consumed by Hermes, prompt audit, and the legacy
    production-ledger fallback, so they are bounded per channel instead of
    being deleted immediately. Failure and reader-debug evidence use smaller
    independent budgets. A process lock prevents concurrent workers from
    pruning the same directory at once.
    """
    root = Path(log_dir or CHATGPT_LOG_DIR)
    if not root.is_dir():
        return {"deleted": 0, "kept": 0, "bytes_freed": 0}

    lock_path = root / ".retention.lock"
    stamp_path = root / ".retention.stamp"
    lock_handle = None
    try:
        lock_handle = lock_path.open("a+")
        try:
            import fcntl

            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, BlockingIOError, OSError):
            return {"deleted": 0, "kept": 0, "bytes_freed": 0}

        if not force and _LOG_CLEANUP_INTERVAL_SECONDS > 0 and stamp_path.exists():
            try:
                if time.time() - stamp_path.stat().st_mtime < _LOG_CLEANUP_INTERVAL_SECONDS:
                    return {"deleted": 0, "kept": 0, "bytes_freed": 0}
            except OSError:
                pass

        grouped: dict[tuple[str, str], list[tuple[float, Path, int]]] = defaultdict(list)
        debug_files: list[tuple[float, Path, int]] = []
        for entry in root.iterdir():
            if not entry.is_file():
                continue
            name = entry.name
            try:
                stat = entry.stat()
            except OSError:
                continue
            item = (stat.st_mtime, entry, stat.st_size)
            if name.startswith(("reader_debug_", "article_reader_debug_")) and name.endswith(".json"):
                debug_files.append(item)
                continue
            if not (name.startswith("chatgpt_") and name.endswith(".json")):
                continue
            channel = "general"
            status = "UNKNOWN"
            try:
                payload = json.loads(entry.read_text(encoding="utf-8", errors="replace"))
                if isinstance(payload, Mapping):
                    channel = _sanitize_id(str(payload.get("id_tiktok") or "general"))
                    status = str(payload.get("status") or "UNKNOWN").strip().upper()
            except Exception:
                match = re.match(r"^chatgpt_\d{8}_\d{6}_\d+_(.+)\.json$", name)
                if match:
                    channel = _sanitize_id(match.group(1))
            bucket = "success" if status == "SUCCESS" else "failure"
            grouped[(channel, bucket)].append(item)

        deleted = 0
        bytes_freed = 0
        kept = 0

        def _prune(items: list[tuple[float, Path, int]], keep_limit: int) -> None:
            nonlocal deleted, bytes_freed, kept
            ordered = sorted(items, key=lambda value: value[0], reverse=True)
            limit = max(0, int(keep_limit))
            kept += min(len(ordered), limit)
            for _, path, size in ordered[limit:]:
                try:
                    path.unlink(missing_ok=True)
                    deleted += 1
                    bytes_freed += size
                except OSError:
                    pass

        for (_, bucket), items in grouped.items():
            _prune(
                items,
                success_keep_per_channel if bucket == "success" else failure_keep_per_channel,
            )
        _prune(debug_files, reader_debug_keep_total)
        try:
            stamp_path.touch()
        except OSError:
            pass
        return {"deleted": deleted, "kept": kept, "bytes_freed": bytes_freed}
    finally:
        if lock_handle is not None:
            try:
                lock_handle.close()
            except OSError:
                pass


def compact_chatgpt_history(*, force: bool = False) -> dict[str, int | bool]:
    """Keep only the newest summary lines once history exceeds its size budget."""
    path = Path(HISTORY_LOG_PATH)
    if not path.is_file():
        return {"compacted": False, "kept_lines": 0, "bytes_freed": 0}
    try:
        size_before = path.stat().st_size
    except OSError:
        return {"compacted": False, "kept_lines": 0, "bytes_freed": 0}
    if not force and size_before <= _HISTORY_MAX_BYTES:
        return {"compacted": False, "kept_lines": 0, "bytes_freed": 0}

    tail: deque[str] = deque(maxlen=_HISTORY_KEEP_LINES)
    try:
        with path.open("r", encoding="utf-8", errors="replace") as source:
            for line in source:
                if line.strip():
                    tail.append(line)
        temp_path = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
        with temp_path.open("w", encoding="utf-8") as target:
            target.writelines(tail)
        os.replace(temp_path, path)
        size_after = path.stat().st_size
        return {
            "compacted": True,
            "kept_lines": len(tail),
            "bytes_freed": max(0, size_before - size_after),
        }
    except OSError:
        return {"compacted": False, "kept_lines": 0, "bytes_freed": 0}


def _sanitize_id(id_tiktok: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(id_tiktok or "").replace("@", "").strip()).strip("_") or "general"


def save_chatgpt_log(
    prompt: str,
    raw_response: str,
    parsed_result: Mapping[str, Any] | None = None,
    *,
    id_tiktok: str = "",
    source_url: str = "",
    source_type: str = "article",
    status: str = "SUCCESS",
    error_message: str | None = None,
) -> str:
    """
    Lưu log tương tác ChatGPT vào:
    1. Single JSON file: data/chatgpt_logs/chatgpt_{timestamp}_{clean_id}.json
    2. Stream JSONL file: data/chatgpt_logs/chatgpt_history.jsonl
    3. Trả về đường dẫn file log JSON đơn lẻ.
    """
    os.makedirs(CHATGPT_LOG_DIR, exist_ok=True)

    clean_id = _sanitize_id(id_tiktok)
    now = datetime.now().astimezone()
    timestamp_str = now.strftime("%Y%m%d_%H%M%S_%f")
    iso_time = now.isoformat(timespec="seconds")

    log_entry = {
        "timestamp": iso_time,
        "source_type": str(source_type or "article"),
        "id_tiktok": clean_id,
        "source_url": str(source_url or ""),
        "status": str(status or "SUCCESS"),
        "error_message": str(error_message) if error_message else None,
        "prompt": str(prompt or ""),
        "raw_response": str(raw_response or ""),
        "parsed_result": dict(parsed_result) if parsed_result is not None else None,
    }

    # 1. Lưu file JSON riêng cho lượt gọi này
    single_file_name = f"chatgpt_{timestamp_str}_{clean_id}.json"
    single_file_path = os.path.join(CHATGPT_LOG_DIR, single_file_name)

    try:
        with open(single_file_path, "w", encoding="utf-8") as f:
            json.dump(log_entry, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"      ⚠️ Lỗi lưu file ChatGPT log riêng: {e}")

    # 2. Ghi dòng tổng hợp vào chatgpt_history.jsonl
    history_summary = {
        "ts": iso_time,
        "source_type": source_type,
        "id_tiktok": clean_id,
        "source_url": source_url,
        "status": status,
        "error_message": str(error_message) if error_message else None,
        "prompt_len": len(prompt or ""),
        "raw_response_len": len(raw_response or ""),
        "log_file": single_file_name,
        "hook_summary": str(parsed_result.get("hook", ""))[:80] if isinstance(parsed_result, dict) else "",
    }

    with _LOG_LOCK:
        try:
            with open(HISTORY_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(history_summary, ensure_ascii=False) + "\n")
            compact_chatgpt_history()
        except Exception as e:
            print(f"      ⚠️ Lỗi ghi history ChatGPT log: {e}")

    # 3. Đồng bộ sự kiện vào pipeline_events.jsonl nếu có module quality_log
    try:
        from shared.core.quality_log import append_pipeline_event
        append_pipeline_event(
            pipeline=f"chatgpt_{source_type}",
            item_id=source_url or clean_id,
            stage="ai_script",
            event="chatgpt_logged",
            channel_id=clean_id,
            message=f"ChatGPT [{status}] Log saved: {single_file_name}",
            error_code="" if status == "SUCCESS" else status,
            metadata={
                "log_file": single_file_name,
                "status": status,
                "prompt_len": len(prompt or ""),
                "response_len": len(raw_response or ""),
            },
        )
    except Exception:
        pass

    try:
        prune_chatgpt_logs()
    except Exception as cleanup_error:
        print(f"      ⚠️ Không tự dọn được ChatGPT logs: {cleanup_error}")

    return single_file_path
