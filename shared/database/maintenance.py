"""Storage health report, automatic JSONL rotation/archiving, and SQLite WAL maintenance."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shared.database.jsonl_store import (
    DEFAULT_KEEP_TAIL_LINES,
    DEFAULT_MAX_ARCHIVES,
    DEFAULT_MAX_BYTES,
    rotate_jsonl_if_needed,
)
from shared.database.paths import (
    ARCHIVES_DIR,
    PERFORMANCE_SQLITE_DB,
    PIPELINE_EVENTS_LOG,
    PRODUCTION_JOBS_DIR,
    QUALITY_LOG,
    SEMANTIC_VECTORS_DB,
    all_managed_storage_paths,
)

_JOB_ID_SAFE_RE = re.compile(r"^prod_[A-Za-z0-9_-]{4,64}$")
_HEAVY_MEDIA_SUBDIRS = ("assets", "voice", "render", "frames", "tmp")
_HEAVY_MEDIA_EXTENSIONS = frozenset({
    ".mp4", ".mov", ".mkv", ".webm", ".avi",
    ".wav", ".mp3", ".aac", ".m4a", ".flac",
    ".jpg", ".jpeg", ".png", ".webp", ".bmp",
    ".ass", ".srt",
})
_PUBLISHED_JOB_STATUSES = frozenset({"final_ready", "published", "uploaded", "completed", "approved"})


def _checkpoint_sqlite(db_path: Path) -> dict[str, Any]:
    if not db_path.is_file():
        return {"exists": False, "path": str(db_path)}
    try:
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            res = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            return {
                "exists": True,
                "path": str(db_path),
                "size_bytes": db_path.stat().st_size,
                "checkpoint": list(res) if res else [],
            }
        finally:
            conn.close()
    except Exception as exc:
        return {"exists": True, "path": str(db_path), "error": str(exc)}


def get_storage_health() -> dict[str, Any]:
    """Return sizes and status for all managed databases, logs, JSON state files, and archives."""
    files: dict[str, dict[str, Any]] = {}
    total_bytes = 0
    for name, path in all_managed_storage_paths().items():
        exists = path.is_file()
        size = path.stat().st_size if exists else 0
        total_bytes += size
        files[name] = {
            "path": str(path),
            "exists": exists,
            "size_bytes": size,
            "size_mb": round(size / (1024 * 1024), 3),
        }

    archives_info: list[dict[str, Any]] = []
    archives_bytes = 0
    if ARCHIVES_DIR.is_dir():
        for p in sorted(ARCHIVES_DIR.glob("*.gz"), key=lambda x: x.stat().st_mtime, reverse=True):
            sz = p.stat().st_size
            archives_bytes += sz
            archives_info.append(
                {
                    "name": p.name,
                    "size_bytes": sz,
                    "size_mb": round(sz / (1024 * 1024), 3),
                }
            )

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_managed_mb": round(total_bytes / (1024 * 1024), 3),
        "archives_count": len(archives_info),
        "archives_total_mb": round(archives_bytes / (1024 * 1024), 3),
        "rotation_threshold_mb": round(DEFAULT_MAX_BYTES / (1024 * 1024), 2),
        "files": files,
        "archives": archives_info[:20],
    }


def _dir_size_and_count(path: Path) -> tuple[int, int]:
    total_bytes = 0
    file_count = 0
    if not path.is_dir():
        return 0, 0
    for base, _dirs, files in os.walk(path):
        for fname in files:
            fpath = os.path.join(base, fname)
            try:
                total_bytes += os.path.getsize(fpath)
                file_count += 1
            except OSError:
                continue
    return total_bytes, file_count


def cleanup_production_job_media(
    job_id: str,
    *,
    jobs_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Xóa file media nặng (mp4/wav/ảnh/assets/voice/render) của 1 production job, giữ 100% file .json lịch sử."""
    clean_id = str(job_id or "").strip()
    if not _JOB_ID_SAFE_RE.match(clean_id):
        return {"job_id": clean_id, "removed_files": 0, "freed_bytes": 0, "freed_mb": 0.0, "skipped": "invalid_job_id"}

    base_dir = Path(jobs_dir) if jobs_dir is not None else PRODUCTION_JOBS_DIR
    job_dir = base_dir / clean_id
    if not job_dir.is_dir():
        return {"job_id": clean_id, "removed_files": 0, "freed_bytes": 0, "freed_mb": 0.0, "skipped": "not_found"}

    freed_bytes = 0
    removed_files = 0

    for sub in _HEAVY_MEDIA_SUBDIRS:
        sub_path = job_dir / sub
        if sub_path.is_dir():
            sub_bytes, sub_count = _dir_size_and_count(sub_path)
            try:
                shutil.rmtree(sub_path, ignore_errors=False)
                freed_bytes += sub_bytes
                removed_files += sub_count
            except OSError:
                shutil.rmtree(sub_path, ignore_errors=True)

    try:
        for entry in list(job_dir.iterdir()):
            if not entry.is_file():
                continue
            if entry.suffix.lower() in _HEAVY_MEDIA_EXTENSIONS:
                try:
                    sz = entry.stat().st_size
                    entry.unlink()
                    freed_bytes += sz
                    removed_files += 1
                except OSError:
                    continue
    except OSError:
        pass

    return {
        "job_id": clean_id,
        "removed_files": removed_files,
        "freed_bytes": freed_bytes,
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
    }


def cleanup_stale_production_jobs(
    *,
    jobs_dir: Path | str | None = None,
    max_age_days_published: float = 1.0,
    max_age_days_stale: float = 3.0,
) -> dict[str, Any]:
    """Dọn media nặng của các production job đã hoàn thành hoặc bỏ dở quá hạn (giữ nguyên toàn bộ .json)."""
    base_dir = Path(jobs_dir) if jobs_dir is not None else PRODUCTION_JOBS_DIR
    if not base_dir.is_dir():
        return {"jobs_cleaned": 0, "removed_files": 0, "freed_bytes": 0, "freed_mb": 0.0}

    now = time.time()
    jobs_cleaned = 0
    total_removed = 0
    total_freed = 0

    for entry in base_dir.iterdir():
        if not entry.is_dir() or not _JOB_ID_SAFE_RE.match(entry.name):
            continue
        try:
            age_days = (now - entry.stat().st_mtime) / 86400.0
        except OSError:
            continue

        status = ""
        job_json = entry / "job.json"
        if job_json.is_file():
            try:
                status = str(json.loads(job_json.read_text(encoding="utf-8")).get("status") or "").strip().lower()
            except Exception:
                status = ""

        should_clean = (
            (status in _PUBLISHED_JOB_STATUSES and age_days >= max_age_days_published)
            or age_days >= max_age_days_stale
        )
        if not should_clean:
            continue

        res = cleanup_production_job_media(entry.name, jobs_dir=base_dir)
        if res.get("removed_files", 0) > 0:
            jobs_cleaned += 1
            total_removed += int(res["removed_files"])
            total_freed += int(res["freed_bytes"])

    return {
        "jobs_cleaned": jobs_cleaned,
        "removed_files": total_removed,
        "freed_bytes": total_freed,
        "freed_mb": round(total_freed / (1024 * 1024), 2),
    }


def run_storage_maintenance(
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    keep_tail_lines: int = DEFAULT_KEEP_TAIL_LINES,
    max_archives: int = DEFAULT_MAX_ARCHIVES,
    force_rotate: bool = False,
    jsonl_targets: tuple[Path, ...] | None = None,
    sqlite_targets: tuple[Path, ...] | None = None,
    clean_production_media: bool = True,
    production_jobs_dir: Path | str | None = None,
    max_age_days_published: float = 1.0,
    max_age_days_stale: float = 3.0,
) -> dict[str, Any]:
    """Rotate oversized JSONL telemetry logs into gzip archives, checkpoint SQLite WAL DBs, and prune stale job media."""
    targets = jsonl_targets or (PIPELINE_EVENTS_LOG, QUALITY_LOG)
    rotations: dict[str, dict[str, Any]] = {}
    for p in targets:
        rotations[p.name] = rotate_jsonl_if_needed(
            p,
            max_bytes=max_bytes,
            keep_tail_lines=keep_tail_lines,
            max_archives=max_archives,
            force=force_rotate,
        )

    dbs = sqlite_targets or (SEMANTIC_VECTORS_DB, PERFORMANCE_SQLITE_DB)
    sqlite_results: dict[str, dict[str, Any]] = {}
    for db in dbs:
        sqlite_results[db.name] = _checkpoint_sqlite(db)

    prod_cleanup: dict[str, Any] = {"skipped": True}
    should_clean_prod = clean_production_media and (
        production_jobs_dir is not None or (jsonl_targets is None and sqlite_targets is None)
    )
    if should_clean_prod:
        prod_cleanup = cleanup_stale_production_jobs(
            jobs_dir=production_jobs_dir,
            max_age_days_published=max_age_days_published,
            max_age_days_stale=max_age_days_stale,
        )

    return {
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rotations": rotations,
        "sqlite": sqlite_results,
        "production_jobs_cleanup": prod_cleanup,
    }
