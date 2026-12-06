"""Application policies enforcing P0/P2 Hermes learning safety invariants."""

from __future__ import annotations

from typing import Mapping

AUTO_APPROVE_PROHIBITED = True
MIN_SAMPLE_PER_ARM = 30
PRODUCTION_PROMPT_ALLOWED_STATUSES: frozenset[str] = frozenset({"validated", "approved"})


def can_promote_to_production_prompt(entry: Mapping[str, object]) -> bool:
    """Only validated or operator-approved entries may influence production prompts (P0 #1)."""
    status = str(entry.get("status") or "").strip().lower()
    return status in PRODUCTION_PROMPT_ALLOWED_STATUSES


def is_experiment_sample_sufficient(
    control_count: int,
    treatment_count: int,
    *,
    min_per_arm: int = MIN_SAMPLE_PER_ARM,
) -> bool:
    """Require >= 30 control and >= 30 treatment videos before concluding (P2 #12)."""
    return int(control_count) >= min_per_arm and int(treatment_count) >= min_per_arm
