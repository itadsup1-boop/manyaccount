"""Thread-safe JSONL store with automatic size-based rotation and gzip archiving.

Prevents append-only telemetry files (`pipeline_events.jsonl`, `quality_log.jsonl`)
from growing unbounded while keeping the latest N live records available for fast
dashboard/error queries.
"""

from __future__ import annotations

import gzip
import json
import os
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from shared.database.paths import ARCHIVES_DIR

DEFAULT_MAX_BYTES = int(float(os.getenv("JSONL_MAX_MB", "8")) * 1024 * 1024)
DEFAULT_KEEP_TAIL_LINES = int(os.getenv("JSONL_KEEP_TAIL_LINES", "3000"))
DEFAULT_MAX_ARCHIVES = int(os.getenv("JSONL_MAX_ARCHIVES", "10"))

_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}


def _lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def rotate_jsonl_if_needed(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    keep_tail_lines: int = DEFAULT_KEEP_TAIL_LINES,
    archive_dir: str | Path | None = None,
    max_archives: int = DEFAULT_MAX_ARCHIVES,
    force: bool = False,
) -> dict[str, Any]:
    """Archive older lines of a JSONL file to gzip when it exceeds `max_bytes`.

    Keeps the newest `keep_tail_lines` lines live in the original file atomically
    so dashboards and recent-error queries never lose fresh data.
    """
    target = Path(path)
    lock = _lock_for(target)
    with lock:
        if not target.is_file():
            return {"rotated": False, "reason": "missing", "path": str(target)}
        size_before = target.stat().st_size
        if not force and size_before < max_bytes:
            return {
                "rotated": False,
                "reason": "below_threshold",
                "path": str(target),
                "size_before": size_before,
            }

        resolved_archive_dir = Path(archive_dir) if archive_dir else (target.parent / "archives" if target.parent != ARCHIVES_DIR.parent else ARCHIVES_DIR)
        resolved_archive_dir.mkdir(parents=True, exist_ok=True)

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        archive_path = resolved_archive_dir / f"{target.stem}_{stamp}.jsonl.gz"

        keep_count = max(0, int(keep_tail_lines))
        tail: deque[str] = deque(maxlen=keep_count) if keep_count > 0 else deque()
        archived_lines = 0

        with target.open("r", encoding="utf-8", errors="replace") as src, gzip.open(
            archive_path, "wt", encoding="utf-8", compresslevel=6
        ) as gz:
            for line in src:
                if keep_count > 0:
                    if len(tail) == keep_count:
                        gz.write(tail.popleft())
                        archived_lines += 1
                    tail.append(line)
                else:
                    gz.write(line)
                    archived_lines += 1

        if archived_lines == 0:
            try:
                archive_path.unlink(missing_ok=True)
            except OSError:
                pass
            return {
                "rotated": False,
                "reason": "fewer_lines_than_tail",
                "path": str(target),
                "size_before": size_before,
            }

        tmp_path = target.with_suffix(target.suffix + f".{os.getpid()}.tmp")
        with tmp_path.open("w", encoding="utf-8") as dst:
            dst.writelines(tail)
        os.replace(tmp_path, target)

        # Prune oldest archives beyond max_archives for this stem
        pruned = 0
        if max_archives > 0:
            archives = sorted(
                resolved_archive_dir.glob(f"{target.stem}_*.jsonl.gz"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in archives[max_archives:]:
                try:
                    old.unlink(missing_ok=True)
                    pruned += 1
                except OSError:
                    pass

        size_after = target.stat().st_size if target.is_file() else 0
        return {
            "rotated": True,
            "path": str(target),
            "archive_path": str(archive_path),
            "archived_lines": archived_lines,
            "kept_lines": len(tail),
            "size_before": size_before,
            "size_after": size_after,
            "archive_size": archive_path.stat().st_size if archive_path.is_file() else 0,
            "pruned_archives": pruned,
        }


def append_jsonl_rotating(
    path: str | Path,
    entry: Mapping[str, Any],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    keep_tail_lines: int = DEFAULT_KEEP_TAIL_LINES,
    archive_dir: str | Path | None = None,
) -> str:
    """Thread-safe append of one JSON line with automatic rotation when file exceeds `max_bytes`."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(dict(entry), ensure_ascii=False) + "\n"
    lock = _lock_for(target)
    with lock:
        with target.open("a", encoding="utf-8") as fh:
            fh.write(line)
        try:
            if max_bytes > 0 and target.stat().st_size >= max_bytes:
                rotate_jsonl_if_needed(
                    target,
                    max_bytes=max_bytes,
                    keep_tail_lines=keep_tail_lines,
                    archive_dir=archive_dir,
                )
        except OSError:
            pass
    return line


def read_jsonl_tail(path: str | Path, *, limit: int = 200) -> list[dict[str, Any]]:
    """Read the newest `limit` valid JSON objects from a JSONL file."""
    target = Path(path)
    if not target.is_file():
        return []
    buf: deque[str] = deque(maxlen=max(1, int(limit)))
    with _lock_for(target):
        with target.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if s:
                    buf.append(s)
    items: list[dict[str, Any]] = []
    for raw in buf:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                items.append(obj)
        except Exception:
            continue
    return items
