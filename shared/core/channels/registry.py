"""Channel registry: built-in channels + dynamically onboarded JSON routing rules."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from shared.infra.database import load_json_safe
from shared.infra.paths import PROJECT_ROOT as _PROJECT_ROOT_PATH
from shared.infra.paths import ROUTING_RULES_JSON

PROJECT_ROOT = str(_PROJECT_ROOT_PATH)
ROUTING_RULES_PATH = str(ROUTING_RULES_JSON)

ALL_TARGET_CHANNELS: list[str] = [
    "Adsupnews",
    "adsup_sport",
    "gbn.car.24h",
    "showbiz124h",
    "taichinh24444h",
    "tintucthammy24h",
]


def load_custom_routing_rules(
    routing_rules_path: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Load dynamically registered channel routing rules from JSON config."""
    target = Path(routing_rules_path) if routing_rules_path else Path(ROUTING_RULES_PATH)
    data = load_json_safe(target, default=None)
    if not isinstance(data, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for ch_id, rule in data.items():
        key = str(ch_id or "").strip()
        if not key or not isinstance(rule, dict):
            continue
        cleaned[key] = {
            "label": str(rule.get("label") or key).strip(),
            "categories": tuple(
                str(x).strip().lower() for x in (rule.get("categories") or []) if str(x).strip()
            ),
            "strong_keywords": tuple(
                str(x).strip().lower()
                for x in (rule.get("strong_keywords") or [])
                if str(x).strip()
            ),
            "medium_keywords": tuple(
                str(x).strip().lower()
                for x in (rule.get("medium_keywords") or [])
                if str(x).strip()
            ),
        }
    return cleaned


def get_all_target_channels(
    *,
    routing_rules_path: str | Path | None = None,
    project_root: str | Path | None = None,
) -> list[str]:
    """Return built-in channels plus any dynamically registered channels."""
    ordered: list[str] = list(ALL_TARGET_CHANNELS)
    seen = set(ordered)

    for ch_id in load_custom_routing_rules(routing_rules_path=routing_rules_path).keys():
        if ch_id not in seen:
            ordered.append(ch_id)
            seen.add(ch_id)

    root = str(project_root) if project_root else PROJECT_ROOT
    channels_root = os.path.join(root, "assets", "channels")
    if os.path.isdir(channels_root):
        try:
            for entry in sorted(os.listdir(channels_root)):
                full_dir = os.path.join(channels_root, entry)
                if (
                    os.path.isdir(full_dir)
                    and entry not in seen
                    and not entry.startswith(".")
                    and os.path.isfile(os.path.join(full_dir, "config.json"))
                ):
                    ordered.append(entry)
                    seen.add(entry)
        except Exception:
            pass
    return ordered
