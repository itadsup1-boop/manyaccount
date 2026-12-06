"""Typed environment & JSON configuration helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from shared.infra.database import atomic_write_json, load_json_safe
from shared.infra.paths import AI_PROVIDER_CONFIG_JSON, PRODUCTION_JOBS_DIR

AI_PROVIDER_CONFIG_PATH: Path = AI_PROVIDER_CONFIG_JSON


def get_env_str(name: str, default: str = "") -> str:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip()


def get_env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "y", "on"}


def get_env_int(name: str, default: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def get_env_float(name: str, default: float = 0.0) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def resolve_production_jobs_dir(override: str | Path | None = None) -> Path:
    if override:
        return Path(override)
    env_dir = get_env_str("PRODUCTION_JOBS_DIR")
    if env_dir:
        return Path(env_dir)
    return PRODUCTION_JOBS_DIR


def load_json_config(path: str | Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    loaded = load_json_safe(path, default=default if default is not None else {})
    return loaded if isinstance(loaded, dict) else dict(default or {})


def save_json_config(path: str | Path, payload: dict[str, Any]) -> None:
    atomic_write_json(path, payload)
