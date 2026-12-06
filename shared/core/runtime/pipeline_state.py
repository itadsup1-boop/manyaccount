"""Compatibility shim re-exporting unified pipeline state machine from ``shared.core.production``.

All existing imports of ``shared.core.runtime.pipeline_state``,
``shared.core.pipeline_state``, and ``core.pipeline_state`` resolve directly to
the single canonical implementation in ``shared.core.production.state_machine``.
"""

from shared.core.production.state_machine import (
    ALLOWED_JOB_TRANSITIONS,
    DEFAULT_ERROR_CODES,
    NON_RETRYABLE_CODES,
    PIPELINE_STAGES,
    VALID_JOB_STATES,
    InvalidStateTransitionError,
    PipelineFailure,
    PipelineLifecycle,
    PipelineStageError,
    PipelineStateMachine,
    is_valid_job_state,
)

__all__ = [
    "ALLOWED_JOB_TRANSITIONS",
    "DEFAULT_ERROR_CODES",
    "NON_RETRYABLE_CODES",
    "PIPELINE_STAGES",
    "VALID_JOB_STATES",
    "InvalidStateTransitionError",
    "PipelineFailure",
    "PipelineLifecycle",
    "PipelineStageError",
    "PipelineStateMachine",
    "is_valid_job_state",
]
