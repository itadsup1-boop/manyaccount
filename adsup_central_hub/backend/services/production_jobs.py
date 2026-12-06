"""Strangler facade for Production Jobs backed by ``shared.adapters.storage.production_job_repo``
and the unified ``PipelineStateMachine`` in ``shared.core.production``.

Preserves 100% backward compatibility for all Hub API routers, desktop/article
callers, and unit tests (including ``JOBS_DIR`` monkeypatching and ``_safe_job_dir`` /
``_atomic_write_json`` helpers) while transparently recording ``state_history``
and supporting strict state-machine transitions via ``transition_job_status``.
"""

from __future__ import annotations

import os
from typing import Any

from shared.adapters.storage import production_job_repo as _repo
from shared.core.production.state_machine import InvalidStateTransitionError

PROJECT_ROOT = str(_repo.PROJECT_ROOT)
DEFAULT_JOBS_DIR = _repo.DEFAULT_JOBS_DIR
JOBS_DIR = os.environ.get("PRODUCTION_JOBS_DIR") or DEFAULT_JOBS_DIR
JOB_ID_RE = _repo.JOB_ID_RE
ARTIFACTS = _repo.ARTIFACTS

compute_job_id = _repo.compute_job_id
_atomic_write_json = _repo._atomic_write_json


def _resolve_jobs_dir(override: str | None = None) -> str:
    return override or JOBS_DIR


def _jobs_dir(override: str | None = None) -> str:
    return _repo._jobs_dir(_resolve_jobs_dir(override))


def _safe_job_dir(job_id: str, override: str | None = None) -> str | None:
    return _repo._safe_job_dir(job_id, _resolve_jobs_dir(override))


def job_exists(job_id: str, *, jobs_dir: str | None = None) -> bool:
    return _repo.job_exists(job_id, jobs_dir=_resolve_jobs_dir(jobs_dir))


def save_job(
    document: Any,
    *,
    channel_id: str = "",
    validation: dict[str, Any] | None = None,
    storyboard: dict[str, Any] | None = None,
    status: str = "imported",
    source_url: str = "",
    jobs_dir: str | None = None,
) -> tuple[str, bool]:
    return _repo.save_job(
        document,
        channel_id=channel_id,
        validation=validation,
        storyboard=storyboard,
        status=status,
        source_url=source_url,
        jobs_dir=_resolve_jobs_dir(jobs_dir),
    )


def load_job(job_id: str, *, jobs_dir: str | None = None) -> dict[str, Any] | None:
    return _repo.load_job(job_id, jobs_dir=_resolve_jobs_dir(jobs_dir))


def load_job_artifact(
    job_id: str, artifact: str, *, jobs_dir: str | None = None
) -> dict[str, Any] | None:
    return _repo.load_job_artifact(job_id, artifact, jobs_dir=_resolve_jobs_dir(jobs_dir))


def job_file_path(
    job_id: str, filename: str, *, jobs_dir: str | None = None
) -> str | None:
    return _repo.job_file_path(job_id, filename, jobs_dir=_resolve_jobs_dir(jobs_dir))


def set_job_status(
    job_id: str,
    status: str,
    *,
    jobs_dir: str | None = None,
    event: str = "status_changed",
    actor: str = "system",
    reason: str = "",
    error_code: str = "",
    strict: bool = False,
) -> dict[str, Any] | None:
    return _repo.set_job_status(
        job_id,
        status,
        jobs_dir=_resolve_jobs_dir(jobs_dir),
        event=event,
        actor=actor,
        reason=reason,
        error_code=error_code,
        strict=strict,
    )


def transition_job_status(
    job_id: str,
    status: str,
    *,
    event: str = "status_changed",
    actor: str = "system",
    reason: str = "",
    error_code: str = "",
    strict: bool = True,
    jobs_dir: str | None = None,
) -> dict[str, Any] | None:
    return _repo.transition_job_status(
        job_id,
        status,
        event=event,
        actor=actor,
        reason=reason,
        error_code=error_code,
        strict=strict,
        jobs_dir=_resolve_jobs_dir(jobs_dir),
    )


def approve_job(
    job_id: str,
    *,
    actor: str = "operator",
    reason: str = "operator_approved",
    jobs_dir: str | None = None,
) -> dict[str, Any] | None:
    return _repo.approve_job(
        job_id,
        actor=actor,
        reason=reason,
        jobs_dir=_resolve_jobs_dir(jobs_dir),
    )


def list_jobs(limit: int = 50, *, jobs_dir: str | None = None) -> list[dict[str, Any]]:
    return _repo.list_jobs(limit=limit, jobs_dir=_resolve_jobs_dir(jobs_dir))


__all__ = [
    "ARTIFACTS",
    "DEFAULT_JOBS_DIR",
    "JOB_ID_RE",
    "JOBS_DIR",
    "PROJECT_ROOT",
    "InvalidStateTransitionError",
    "_atomic_write_json",
    "_jobs_dir",
    "_safe_job_dir",
    "approve_job",
    "compute_job_id",
    "job_exists",
    "job_file_path",
    "list_jobs",
    "load_job",
    "load_job_artifact",
    "save_job",
    "set_job_status",
    "transition_job_status",
]
