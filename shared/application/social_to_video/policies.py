"""Policies governing social video routing decisions."""

from __future__ import annotations

from typing import Mapping


def should_skip_routing_decision(decision: Mapping[str, object]) -> bool:
    return bool(decision.get("should_skip", False)) or not str(
        decision.get("channel_id") or ""
    ).strip()
