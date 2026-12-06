"""Low-level persistence primitives: atomic JSON, JSONL append, SQLite connection."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Any, Mapping

_FILE_LOCKS_GUARD = threading.Lock()
_FILE_LOCKS: dict[str, threading.RLock] = {}


def _lock_for_path(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _FILE_LOCKS_GUARD:
        lock = _FILE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _FILE_LOCKS[key] = lock
        return lock


def atomic_write_json(path: str | Path, payload: Any, *, indent: int = 2) -> None:
    """Atomically write JSON to ``path`` using temp file + ``os.replace``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(target.parent), delete=False, suffix=".tmp"
    )
    try:
        with handle:
            json.dump(payload, handle, ensure_ascii=False, indent=indent)
        os.replace(handle.name, str(target))
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


def load_json_safe(path: str | Path, default: Any = None) -> Any:
    """Read JSON from ``path``; return ``default`` if missing or corrupted."""
    target = Path(path)
    if not target.is_file():
        return default
    try:
        with target.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def append_jsonl_record(path: str | Path, record: Mapping[str, Any]) -> None:
    """Thread-safe append of a single JSON object line to ``path``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(dict(record), ensure_ascii=False, default=str) + "\n"
    with _lock_for_path(target):
        with target.open("a", encoding="utf-8") as fh:
            fh.write(line)


def open_sqlite_connection(
    db_path: str | Path,
    *,
    timeout: float = 30.0,
    wal_mode: bool = True,
    row_factory: bool = True,
) -> sqlite3.Connection:
    """Open a SQLite connection configured with WAL + busy_timeout + Row factory."""
    target = Path(db_path)
    if str(db_path) != ":memory:":
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=timeout, check_same_thread=False)
    if row_factory:
        conn.row_factory = sqlite3.Row
    if wal_mode and str(db_path) != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
    return conn
