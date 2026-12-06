"""Business policies governing Article-to-Video gates (P4 #21-#22 & Evidence gate)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from shared.core.media.readiness import (
    evaluate_job_media_readiness,
    validate_visual_plan_schema,
)


@dataclass(frozen=True)
class MediaReadinessDecision:
    ready_to_render: bool
    target_job_status: str
    error_code: str = ""
    missing_media_beats: tuple[int, ...] = ()
    schema_errors: tuple[dict[str, Any], ...] = ()
    readiness: dict[str, Any] = field(default_factory=dict)


def resolve_initial_import_status(*, validation_passed: bool, evidence_passed: bool) -> str:
    """Resolve initial ProductionJob status from validation & evidence gate outcomes."""
    if not validation_passed:
        return "blocked"
    if not evidence_passed:
        return "needs_review"
    return "imported"


def evaluate_render_gates(
    media_plan: Mapping[str, Any],
    *,
    manifest: Sequence[Mapping[str, Any]] | None = None,
    job_dir: str | None = None,
) -> MediaReadinessDecision:
    """Enforce P4 #21 (media_required) and P4 #22 (visual_plan schema) prior to render."""
    readiness = evaluate_job_media_readiness(
        media_plan,
        manifest=list(manifest or []),
        job_dir=job_dir,
    )
    if not readiness.get("ready_to_render"):
        return MediaReadinessDecision(
            ready_to_render=False,
            target_job_status="media_required",
            error_code="MEDIA_REQUIRED",
            missing_media_beats=tuple(readiness.get("missing_media_beats") or ()),
            readiness=readiness,
        )

    schema_check = validate_visual_plan_schema(
        media_plan,
        require_media_ready=True,
        job_dir=job_dir,
    )
    if not schema_check.get("passed"):
        return MediaReadinessDecision(
            ready_to_render=False,
            target_job_status="media_required",
            error_code="VISUAL_PLAN_INVALID",
            schema_errors=tuple(schema_check.get("errors") or ()),
            readiness=readiness,
        )

    return MediaReadinessDecision(
        ready_to_render=True,
        target_job_status="assets_ready",
        readiness=readiness,
    )
