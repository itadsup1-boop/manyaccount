"""Immutable command DTOs for the Article-to-Video application workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ImportLockedScriptCommand:
    document: dict[str, Any]
    channel_id: str
    source_url: str = ""
    editorial_profile: dict[str, Any] | None = None
    evidence_passed: bool = True
    jobs_dir: str | None = None


@dataclass(frozen=True)
class ApproveJobCommand:
    job_id: str
    actor: str = "operator"
    reason: str = "operator_approved"
    jobs_dir: str | None = None


@dataclass(frozen=True)
class VerifyMediaReadinessCommand:
    job_id: str
    job_dir: str | None = None
    jobs_dir: str | None = None


@dataclass(frozen=True)
class RenderPreviewCommand:
    job_id: str
    jobs_dir: str | None = None
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RenderFinalVideoCommand:
    job_id: str
    jobs_dir: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
