"""Domain events emitted by the Pipeline State Machine and application workflows."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class DomainEvent:
    event_type: str
    occurred_at: str = field(default_factory=utc_now_iso)
    pipeline: str = ""
    channel_id: str = ""
    item_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PipelineTransitionEvent:
    job_id: str
    from_state: str
    to_state: str
    event: str = "state_transition"
    pipeline: str = "production"
    channel_id: str = ""
    actor: str = "system"
    reason: str = ""
    error_code: str = ""
    occurred_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PipelineFailureEvent:
    job_id: str
    stage: str
    error_code: str
    retryable: bool
    message: str
    pipeline: str = "production"
    channel_id: str = ""
    occurred_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class JobStatusChangedEvent:
    job_id: str
    previous_status: str
    new_status: str
    channel_id: str = ""
    actor: str = "system"
    reason: str = ""
    occurred_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
