"""Atomic JSON state persistence helpers for channel states, configs, and histories."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from shared.database.paths import channel_state_path

_STATE_LOCK = threading.RLock()


def read_json_safe(path: str | Path, default: Any = None) -> Any:
    """Read a JSON file safely, returning `default` if missing or malformed."""
    target = Path(path)
    if not target.is_file():
        return default
    with _STATE_LOCK:
        try:
            return json.loads(target.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            return default


def write_json_atomic(path: str | Path, payload: Any, *, indent: int = 2) -> Path:
    """Atomically write JSON via temp file + `os.replace` to prevent partial/corrupted state."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with _STATE_LOCK:
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{target.stem}_", suffix=".tmp", dir=str(target.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=indent)
                fh.write("\n")
            os.replace(tmp_name, target)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.remove(tmp_name)
                except OSError:
                    pass
    return target


def load_channel_state(channel_id: str) -> dict[str, Any]:
    data = read_json_safe(channel_state_path(channel_id), default={})
    return data if isinstance(data, dict) else {}


def save_channel_state(channel_id: str, state: dict[str, Any]) -> Path:
    return write_json_atomic(channel_state_path(channel_id), state)
