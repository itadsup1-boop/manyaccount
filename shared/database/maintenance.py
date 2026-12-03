"""Storage health report, automatic JSONL rotation/archiving, and SQLite WAL maintenance."""

from __future__ import annotations

import sqlite3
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
    QUALITY_LOG,
    SEMANTIC_VECTORS_DB,
    all_managed_storage_paths,
)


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


def run_storage_maintenance(
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    keep_tail_lines: int = DEFAULT_KEEP_TAIL_LINES,
    max_archives: int = DEFAULT_MAX_ARCHIVES,
    force_rotate: bool = False,
    jsonl_targets: tuple[Path, ...] | None = None,
    sqlite_targets: tuple[Path, ...] | None = None,
) -> dict[str, Any]:
    """Rotate oversized JSONL telemetry logs into gzip archives and checkpoint SQLite WAL DBs."""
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

    return {
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rotations": rotations,
        "sqlite": sqlite_results,
    }
