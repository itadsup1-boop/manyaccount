"""Versioned Production Job & State Machine contracts."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping

JOB_ID_PATTERN = re.compile(r"^prod_[0-9a-f]{12}$")

JOB_ARTIFACTS: tuple[str, ...] = (
    "source",
    "validation",
    "storyboard",
    "media_plan",
    "assets_manifest",
)


class ProductionJobState(str, Enum):
    """Canonical production states unifying Hub ProductionJob & PipelineLifecycle."""

    # Ingestion / Script / Validation states
    SELECTED = "selected"
    INGESTED = "ingested"
    IMPORTED = "imported"
    SCRIPTED = "scripted"
    VALIDATED = "validated"
    NEEDS_REVIEW = "needs_review"
    BLOCKED = "blocked"
    REJECTED = "rejected"

    # Media Planning & Asset Readiness states
    MEDIA_PLANNED = "media_planned"
    MEDIA_REQUIRED = "media_required"
    ASSETS_PARTIAL = "assets_partial"
    GRAPHICS_ONLY = "graphics_only"
    ASSETS_READY = "assets_ready"

    # Voice, Render & QA states
    VOICED = "voiced"
    PREVIEW_READY = "preview_ready"
    RENDERED = "rendered"
    FINAL_READY = "final_ready"
    QA_PASSED = "qa_passed"
    QA_FAILED = "qa_failed"

    # Distribution & Measurement states
    UPLOADED = "uploaded"
    PUBLISHED = "published"
    MEASURED = "measured"
    FAILED = "failed"


@dataclass(frozen=True)
class StateTransitionRecord:
    from_state: str
    to_state: str
    event: str = "status_changed"
    actor: str = "system"
    reason: str = ""
    error_code: str = ""
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PipelineFailureRecord:
    status: str
    stage: str
    error_code: str
    retryable: bool
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProductionJobMeta:
    job_id: str
    schema: str = "locked_script_v1"
    status: str = ProductionJobState.IMPORTED.value
    channel_id: str = ""
    source_url: str = ""
    beat_count: int = 0
    passed: bool = False
    created_at: str = ""
    updated_at: str = ""
    state_history: list[dict[str, Any]] = field(default_factory=list)
    operator_approved: bool = False
    approved_at: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ProductionJobMeta":
        known = {
            "job_id",
            "schema",
            "status",
            "channel_id",
            "source_url",
            "beat_count",
            "passed",
            "created_at",
            "updated_at",
            "state_history",
            "operator_approved",
            "approved_at",
        }
        extra = {k: v for k, v in data.items() if k not in known}
        return cls(
            job_id=str(data.get("job_id") or ""),
            schema=str(data.get("schema") or "locked_script_v1"),
            status=str(data.get("status") or ProductionJobState.IMPORTED.value),
            channel_id=str(data.get("channel_id") or ""),
            source_url=str(data.get("source_url") or ""),
            beat_count=int(data.get("beat_count") or 0),
            passed=bool(data.get("passed", False)),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            state_history=list(data.get("state_history") or []),
            operator_approved=bool(data.get("operator_approved", False)),
            approved_at=str(data.get("approved_at") or ""),
            extra=extra,
        )

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "job_id": self.job_id,
            "schema": self.schema,
            "status": self.status,
            "channel_id": self.channel_id,
            "source_url": self.source_url,
            "beat_count": self.beat_count,
            "passed": self.passed,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        if self.state_history:
            payload["state_history"] = list(self.state_history)
        if self.operator_approved:
            payload["operator_approved"] = True
        if self.approved_at:
            payload["approved_at"] = self.approved_at
        payload.update(self.extra)
        return payload
