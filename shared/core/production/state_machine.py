"""Unified Pipeline State Machine & structured failure lifecycle.

Unifies:
1. In-flight stage progression (``PipelineLifecycle`` — formerly ``shared/core/runtime/pipeline_state.py``)
2. Persisted production job finite state machine (``PipelineStateMachine``) with explicit
   allowed transitions, non-retryable failure guards, and auditable transition history.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from shared.contracts.events import PipelineTransitionEvent
from shared.contracts.production_job import ProductionJobState, StateTransitionRecord

PIPELINE_STAGES: tuple[str, ...] = (
    "selected",
    "scripted",
    "validated",
    "voiced",
    "rendered",
    "qa_passed",
    "uploaded",
    "published",
    "measured",
)

DEFAULT_ERROR_CODES: dict[str, str] = {
    "selected": "SOURCE_SELECTION_FAILED",
    "scripted": "SCRIPT_GENERATION_FAILED",
    "validated": "CONTENT_VALIDATION_FAILED",
    "voiced": "TTS_FAILED",
    "rendered": "RENDER_FAILED",
    "qa_passed": "VIDEO_QA_FAILED",
    "uploaded": "UPLOAD_FAILED",
    "published": "PUBLISH_FAILED",
    "measured": "METRICS_FAILED",
}

NON_RETRYABLE_CODES: set[str] = {
    "CONTENT_VALIDATION_FAILED",
    "EVIDENCE_VALIDATION_FAILED",
    "RIGHTS_VALIDATION_FAILED",
    "SAFE_ZONE_FAILED",
    "WATERMARK_DETECTED",
    "FREEZE_FRAME_DETECTED",
    "MEDIA_REQUIRED",
    "VISUAL_PLAN_INVALID",
}

VALID_JOB_STATES: frozenset[str] = frozenset(state.value for state in ProductionJobState)

# Explicit directed state transition graph covering both Hub ProductionJobs
# and linear pipeline workflows (Article, Facebook, VneGo, TikTok).
# Note: ``media_required`` intentionally CANNOT transition directly to
# ``preview_ready``, ``rendered``, ``final_ready``, ``uploaded``, or ``published``
# (enforces P4 #21 at the state-machine boundary).
ALLOWED_JOB_TRANSITIONS: dict[str, frozenset[str]] = {
    ProductionJobState.SELECTED.value: frozenset(
        {"ingested", "imported", "scripted", "validated", "blocked", "rejected", "failed"}
    ),
    ProductionJobState.INGESTED.value: frozenset(
        {"imported", "scripted", "validated", "needs_review", "blocked", "rejected", "failed"}
    ),
    ProductionJobState.IMPORTED.value: frozenset(
        {
            "scripted",
            "validated",
            "needs_review",
            "blocked",
            "rejected",
            "media_planned",
            "media_required",
            "assets_partial",
            "graphics_only",
            "assets_ready",
            "preview_ready",
            "final_ready",
            "qa_failed",
            "failed",
        }
    ),
    ProductionJobState.SCRIPTED.value: frozenset(
        {"validated", "needs_review", "blocked", "rejected", "failed"}
    ),
    ProductionJobState.VALIDATED.value: frozenset(
        {
            "media_planned",
            "media_required",
            "assets_partial",
            "graphics_only",
            "assets_ready",
            "voiced",
            "preview_ready",
            "final_ready",
            "failed",
        }
    ),
    ProductionJobState.NEEDS_REVIEW.value: frozenset(
        {
            "imported",
            "validated",
            "assets_ready",
            "assets_partial",
            "graphics_only",
            "media_required",
            "blocked",
            "rejected",
            "failed",
        }
    ),
    ProductionJobState.BLOCKED.value: frozenset(
        {"needs_review", "imported", "validated", "rejected"}
    ),
    ProductionJobState.REJECTED.value: frozenset({"imported", "needs_review"}),
    ProductionJobState.MEDIA_PLANNED.value: frozenset(
        {"media_required", "assets_partial", "graphics_only", "assets_ready", "failed"}
    ),
    ProductionJobState.MEDIA_REQUIRED.value: frozenset(
        {
            "assets_partial",
            "assets_ready",
            "graphics_only",
            "imported",
            "needs_review",
            "rejected",
            "failed",
        }
    ),
    ProductionJobState.ASSETS_PARTIAL.value: frozenset(
        {
            "assets_ready",
            "media_required",
            "graphics_only",
            "voiced",
            "preview_ready",
            "final_ready",
            "qa_failed",
            "failed",
        }
    ),
    ProductionJobState.GRAPHICS_ONLY.value: frozenset(
        {
            "assets_ready",
            "assets_partial",
            "media_required",
            "voiced",
            "preview_ready",
            "final_ready",
            "qa_failed",
            "failed",
        }
    ),
    ProductionJobState.ASSETS_READY.value: frozenset(
        {
            "voiced",
            "preview_ready",
            "rendered",
            "final_ready",
            "media_required",
            "assets_partial",
            "graphics_only",
            "qa_failed",
            "failed",
        }
    ),
    ProductionJobState.VOICED.value: frozenset(
        {"preview_ready", "rendered", "final_ready", "qa_failed", "failed"}
    ),
    ProductionJobState.PREVIEW_READY.value: frozenset(
        {
            "final_ready",
            "rendered",
            "voiced",
            "assets_ready",
            "assets_partial",
            "graphics_only",
            "media_required",
            "qa_failed",
            "failed",
        }
    ),
    ProductionJobState.RENDERED.value: frozenset(
        {"final_ready", "qa_passed", "qa_failed", "uploaded", "media_required", "failed"}
    ),
    ProductionJobState.FINAL_READY.value: frozenset(
        {
            "qa_passed",
            "qa_failed",
            "uploaded",
            "published",
            "preview_ready",
            "assets_ready",
            "media_required",
            "failed",
        }
    ),
    ProductionJobState.QA_FAILED.value: frozenset(
        {
            "assets_ready",
            "assets_partial",
            "graphics_only",
            "media_required",
            "imported",
            "needs_review",
            "preview_ready",
            "final_ready",
            "rejected",
            "failed",
        }
    ),
    ProductionJobState.QA_PASSED.value: frozenset(
        {"uploaded", "published", "final_ready", "failed"}
    ),
    ProductionJobState.UPLOADED.value: frozenset({"published", "measured", "failed"}),
    ProductionJobState.PUBLISHED.value: frozenset({"measured", "failed"}),
    ProductionJobState.MEASURED.value: frozenset(),
    ProductionJobState.FAILED.value: frozenset(
        {"imported", "needs_review", "media_required", "assets_ready", "assets_partial", "rejected"}
    ),
}


def is_valid_job_state(state: str) -> bool:
    return str(state or "").strip() in VALID_JOB_STATES


class InvalidStateTransitionError(ValueError):
    """Raised when a strict PipelineStateMachine transition violates the transition table."""

    def __init__(
        self,
        from_state: str,
        to_state: str,
        *,
        job_id: str = "",
        reason: str = "",
    ) -> None:
        self.job_id = str(job_id or "")
        self.from_state = str(from_state or "")
        self.to_state = str(to_state or "")
        self.reason = str(reason or "")
        detail = f" ({self.reason})" if self.reason else ""
        prefix = f"[{self.job_id}] " if self.job_id else ""
        super().__init__(
            f"{prefix}Invalid pipeline state transition: {self.from_state!r} -> {self.to_state!r}{detail}"
        )


@dataclass(frozen=True)
class PipelineFailure:
    status: str
    stage: str
    error_code: str
    retryable: bool
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PipelineStageError(RuntimeError):
    def __init__(
        self,
        stage: str,
        error_code: str,
        message: str,
        *,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.stage = stage
        self.error_code = error_code
        self.retryable = (
            error_code not in NON_RETRYABLE_CODES
            if retryable is None
            else bool(retryable)
        )


class PipelineLifecycle:
    """In-flight linear stage tracker for a single pipeline execution run."""

    def __init__(self, pipeline: str, item_id: str = "") -> None:
        self.pipeline = str(pipeline or "unknown")
        self.item_id = str(item_id or "")
        self.status = "selected"
        self.history = ["selected"]
        self.failure: PipelineFailure | None = None

    def advance(self, stage: str) -> str:
        if stage not in PIPELINE_STAGES:
            raise ValueError(f"Unknown pipeline stage: {stage}")
        if self.failure:
            raise ValueError("Cannot advance a failed pipeline")
        current_index = PIPELINE_STAGES.index(self.status)
        target_index = PIPELINE_STAGES.index(stage)
        if target_index < current_index:
            raise ValueError(f"Pipeline cannot move backward: {self.status} -> {stage}")
        self.status = stage
        if not self.history or self.history[-1] != stage:
            self.history.append(stage)
        return stage

    def fail(
        self,
        *,
        stage: str | None = None,
        error_code: str = "",
        message: str = "",
        retryable: bool | None = None,
    ) -> PipelineFailure:
        failed_stage = stage if stage in PIPELINE_STAGES else self.status
        code = error_code or DEFAULT_ERROR_CODES.get(failed_stage, "PIPELINE_FAILED")
        can_retry = code not in NON_RETRYABLE_CODES if retryable is None else bool(retryable)
        self.failure = PipelineFailure(
            status="failed",
            stage=failed_stage,
            error_code=code,
            retryable=can_retry,
            message=str(message or code),
        )
        return self.failure

    def fail_from_exception(self, exc: Exception) -> PipelineFailure:
        if isinstance(exc, PipelineStageError):
            return self.fail(
                stage=exc.stage,
                error_code=exc.error_code,
                retryable=exc.retryable,
                message=str(exc),
            )
        return self.fail(message=str(exc))

    def event(self, **extra: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "pipeline": self.pipeline,
            "item_id": self.item_id,
            "status": "failed" if self.failure else self.status,
            "stage": self.failure.stage if self.failure else self.status,
            "history": list(self.history),
        }
        if self.failure:
            payload.update(self.failure.to_dict())
        payload.update(extra)
        return payload


class PipelineStateMachine:
    """Finite state machine governing persisted ProductionJob state transitions."""

    def __init__(
        self,
        *,
        transitions: dict[str, frozenset[str]] | None = None,
        event_sink: Callable[[PipelineTransitionEvent], None] | None = None,
    ) -> None:
        self._transitions = transitions or ALLOWED_JOB_TRANSITIONS
        self._event_sink = event_sink

    def allowed_targets(self, current_state: str) -> frozenset[str]:
        clean = str(current_state or "").strip()
        return self._transitions.get(clean, frozenset())

    def can_transition(self, current_state: str, target_state: str) -> bool:
        src = str(current_state or "").strip()
        dst = str(target_state or "").strip()
        if not src or not dst:
            return False
        if src == dst:
            return dst in VALID_JOB_STATES
        if src not in VALID_JOB_STATES or dst not in VALID_JOB_STATES:
            return False
        return dst in self._transitions.get(src, frozenset())

    def is_retryable_error(self, error_code: str) -> bool:
        code = str(error_code or "").strip()
        return code not in NON_RETRYABLE_CODES

    def transition(
        self,
        current_state: str,
        target_state: str,
        *,
        job_id: str = "",
        channel_id: str = "",
        pipeline: str = "production",
        event: str = "status_changed",
        actor: str = "system",
        reason: str = "",
        error_code: str = "",
        strict: bool = True,
    ) -> StateTransitionRecord:
        """Validate and record a transition from ``current_state`` to ``target_state``."""
        src = str(current_state or "").strip() or ProductionJobState.IMPORTED.value
        dst = str(target_state or "").strip()
        if not dst:
            raise InvalidStateTransitionError(src, dst, job_id=job_id, reason="target state is empty")

        allowed = self.can_transition(src, dst)
        if strict and not allowed:
            if dst not in VALID_JOB_STATES:
                msg = f"unknown target state {dst!r}"
            elif src not in VALID_JOB_STATES:
                msg = f"unknown source state {src!r}"
            else:
                msg = f"allowed from {src!r}: {sorted(self.allowed_targets(src))}"
            raise InvalidStateTransitionError(src, dst, job_id=job_id, reason=msg)

        now = datetime.now(timezone.utc).isoformat()
        record = StateTransitionRecord(
            from_state=src,
            to_state=dst,
            event=str(event or "status_changed"),
            actor=str(actor or "system"),
            reason=str(reason or ("" if allowed else "soft_compat_transition")),
            error_code=str(error_code or ""),
            timestamp=now,
        )
        if self._event_sink is not None:
            self._event_sink(
                PipelineTransitionEvent(
                    job_id=str(job_id or ""),
                    from_state=src,
                    to_state=dst,
                    event=record.event,
                    pipeline=pipeline,
                    channel_id=str(channel_id or ""),
                    actor=record.actor,
                    reason=record.reason,
                    error_code=record.error_code,
                    occurred_at=now,
                )
            )
        return record
