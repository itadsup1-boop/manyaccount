"""Pure domain package for Production Job lifecycle and unified Pipeline State Machine.

Architecture rule:
- Imports ONLY stdlib, ``shared.contracts``, ``shared.ports``, and ``shared.infra``.
- ZERO imports from ``shared.adapters``, ``apps``, or ``adsup_central_hub``.
"""

from shared.core.production.job_service import ProductionJobService, compute_job_id
from shared.core.production.state_machine import (
    ALLOWED_JOB_TRANSITIONS,
    DEFAULT_ERROR_CODES,
    NON_RETRYABLE_CODES,
    PIPELINE_STAGES,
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
    "InvalidStateTransitionError",
    "PipelineFailure",
    "PipelineLifecycle",
    "PipelineStageError",
    "PipelineStateMachine",
    "ProductionJobService",
    "compute_job_id",
    "is_valid_job_state",
]
