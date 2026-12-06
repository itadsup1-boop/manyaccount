"""Filesystem adapter for ProductionJob persistence backed by PipelineStateMachine.

Each job is stored under ``data/production_jobs/prod_<hash12>/`` containing:
- ``job.json`` (metadata + ``state_history``)
- ``source.json``, ``validation.json``, ``storyboard.json``,
  ``media_plan.json``, ``assets_manifest.json``
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from shared.contracts.events import PipelineTransitionEvent
from shared.contracts.production_job import JOB_ARTIFACTS, JOB_ID_PATTERN
from shared.core.production.job_service import ProductionJobService, compute_job_id
from shared.core.production.state_machine import PipelineStateMachine
from shared.infra.database import append_jsonl_record, atomic_write_json, load_json_safe
from shared.infra.paths import PIPELINE_EVENTS_LOG, PRODUCTION_JOBS_DIR, PROJECT_ROOT

DEFAULT_JOBS_DIR = str(PRODUCTION_JOBS_DIR)
JOBS_DIR = os.environ.get("PRODUCTION_JOBS_DIR") or DEFAULT_JOBS_DIR
JOB_ID_RE = JOB_ID_PATTERN
ARTIFACTS = JOB_ARTIFACTS


def _atomic_write_json(path: str, payload: Any) -> None:
    atomic_write_json(path, payload)


def _jobs_dir(override: str | None = None) -> str:
    directory = override or JOBS_DIR
    os.makedirs(directory, exist_ok=True)
    return directory


def _safe_job_dir(job_id: str, override: str | None = None) -> str | None:
    if not JOB_ID_RE.match(str(job_id or "")):
        return None
    return os.path.join(_jobs_dir(override), job_id)


def _emit_transition_event(event: PipelineTransitionEvent) -> None:
    """Optionally log state machine transitions to ``pipeline_events.jsonl`` when enabled."""
    if os.environ.get("DISABLE_PIPELINE_EVENT_SINK", "").strip().lower() in {"1", "true", "yes"}:
        return
    try:
        if os.environ.get("ENABLE_PIPELINE_EVENT_SINK", "").strip().lower() in {"1", "true", "yes"}:
            append_jsonl_record(PIPELINE_EVENTS_LOG, event.to_dict())
    except OSError:
        pass


class FileSystemProductionJobRepository:
    """Implements ``ProductionJobRepositoryPort`` on local filesystem directories."""

    def __init__(self, base_dir: str | None = None) -> None:
        self._base_dir = base_dir

    def _resolve_dir(self, jobs_dir: str | None = None) -> str:
        return _jobs_dir(jobs_dir or self._base_dir)

    def _resolve_job_dir(self, job_id: str, jobs_dir: str | None = None) -> str | None:
        return _safe_job_dir(job_id, jobs_dir or self._base_dir)

    def job_exists(self, job_id: str, *, jobs_dir: str | None = None) -> bool:
        directory = self._resolve_job_dir(job_id, jobs_dir)
        return bool(directory) and os.path.isfile(os.path.join(directory, "job.json"))

    def save_job(
        self,
        document: Any,
        *,
        channel_id: str = "",
        validation: dict[str, Any] | None = None,
        storyboard: dict[str, Any] | None = None,
        status: str = "imported",
        source_url: str = "",
        jobs_dir: str | None = None,
    ) -> tuple[str, bool]:
        """Save a new production job; if ``job_id`` already exists, return it untouched."""
        clean_channel = str(channel_id or "").replace("@", "").strip()
        job_id = compute_job_id(document, clean_channel)
        directory = self._resolve_job_dir(job_id, jobs_dir)
        if directory is None:
            raise ValueError("job_id không hợp lệ")

        existing = self.load_job(job_id, jobs_dir=jobs_dir)
        if existing is not None:
            return job_id, False

        now = datetime.now(timezone.utc).isoformat()
        initial_status = str(status or "imported").strip() or "imported"
        job_meta = {
            "job_id": job_id,
            "schema": "locked_script_v1",
            "status": initial_status,
            "channel_id": clean_channel,
            "source_url": str(source_url or (document or {}).get("source_url") or "")
            if isinstance(document, dict)
            else str(source_url or ""),
            "beat_count": (validation or {}).get("beat_count", 0),
            "passed": bool((validation or {}).get("passed", False)),
            "created_at": now,
            "updated_at": now,
            "state_history": [
                {
                    "from_state": "",
                    "to_state": initial_status,
                    "event": "job_created",
                    "actor": "system",
                    "reason": "",
                    "error_code": "",
                    "timestamp": now,
                }
            ],
        }

        _atomic_write_json(os.path.join(directory, "source.json"), document)
        _atomic_write_json(os.path.join(directory, "validation.json"), validation or {})
        _atomic_write_json(os.path.join(directory, "storyboard.json"), storyboard or {})
        _atomic_write_json(os.path.join(directory, "job.json"), job_meta)
        return job_id, True

    def load_job(self, job_id: str, *, jobs_dir: str | None = None) -> dict[str, Any] | None:
        directory = self._resolve_job_dir(job_id, jobs_dir)
        if not directory:
            return None
        loaded = load_json_safe(os.path.join(directory, "job.json"), default=None)
        return loaded if isinstance(loaded, dict) else None

    def save_job_meta(
        self, job_id: str, meta: dict[str, Any], *, jobs_dir: str | None = None
    ) -> dict[str, Any] | None:
        directory = self._resolve_job_dir(job_id, jobs_dir)
        if directory is None:
            return None
        _atomic_write_json(os.path.join(directory, "job.json"), meta)
        return meta

    def load_job_artifact(
        self, job_id: str, artifact: str, *, jobs_dir: str | None = None
    ) -> dict[str, Any] | None:
        if artifact not in ARTIFACTS:
            return None
        directory = self._resolve_job_dir(job_id, jobs_dir)
        if not directory:
            return None
        return load_json_safe(os.path.join(directory, f"{artifact}.json"), default=None)

    def save_job_artifact(
        self, job_id: str, artifact: str, payload: Any, *, jobs_dir: str | None = None
    ) -> bool:
        if artifact not in ARTIFACTS:
            return False
        directory = self._resolve_job_dir(job_id, jobs_dir)
        if not directory:
            return False
        _atomic_write_json(os.path.join(directory, f"{artifact}.json"), payload)
        return True

    def job_file_path(
        self, job_id: str, filename: str, *, jobs_dir: str | None = None
    ) -> str | None:
        directory = self._resolve_job_dir(job_id, jobs_dir)
        if directory is None:
            return None
        path = os.path.join(directory, os.path.basename(str(filename)))
        return path if os.path.isfile(path) else None

    def list_jobs(
        self, limit: int = 50, *, jobs_dir: str | None = None
    ) -> list[dict[str, Any]]:
        directory = self._resolve_dir(jobs_dir)
        items: list[dict[str, Any]] = []
        try:
            entries = sorted(os.listdir(directory))
        except OSError:
            return []
        for name in entries:
            meta = self.load_job(name, jobs_dir=jobs_dir)
            if meta is None:
                continue
            items.append(meta)
        items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return items[: max(1, int(limit))]


_DEFAULT_REPO = FileSystemProductionJobRepository()
_DEFAULT_STATE_MACHINE = PipelineStateMachine(event_sink=_emit_transition_event)
_DEFAULT_SERVICE = ProductionJobService(_DEFAULT_REPO, _DEFAULT_STATE_MACHINE)


def get_default_job_service() -> ProductionJobService:
    return _DEFAULT_SERVICE


def job_exists(job_id: str, *, jobs_dir: str | None = None) -> bool:
    return _DEFAULT_REPO.job_exists(job_id, jobs_dir=jobs_dir)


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
    return _DEFAULT_SERVICE.create_or_get_job(
        document,
        channel_id=channel_id,
        validation=validation,
        storyboard=storyboard,
        status=status,
        source_url=source_url,
        jobs_dir=jobs_dir,
    )


def load_job(job_id: str, *, jobs_dir: str | None = None) -> dict[str, Any] | None:
    return _DEFAULT_REPO.load_job(job_id, jobs_dir=jobs_dir)


def load_job_artifact(
    job_id: str, artifact: str, *, jobs_dir: str | None = None
) -> dict[str, Any] | None:
    return _DEFAULT_REPO.load_job_artifact(job_id, artifact, jobs_dir=jobs_dir)


def job_file_path(
    job_id: str, filename: str, *, jobs_dir: str | None = None
) -> str | None:
    return _DEFAULT_REPO.job_file_path(job_id, filename, jobs_dir=jobs_dir)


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
    """Strictly validate and persist a ProductionJob state transition."""
    return _DEFAULT_SERVICE.transition_status(
        job_id,
        status,
        event=event,
        actor=actor,
        reason=reason,
        error_code=error_code,
        strict=strict,
        jobs_dir=jobs_dir,
    )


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
    """Backward-compatible job status update routed through ``PipelineStateMachine``.

    Defaults to ``strict=False`` (soft-compat) for legacy callers while still
    persisting ``state_history``; new workflow code should call
    ``transition_job_status(..., strict=True)``.
    """
    return _DEFAULT_SERVICE.transition_status(
        job_id,
        status,
        event=event,
        actor=actor,
        reason=reason,
        error_code=error_code,
        strict=strict,
        jobs_dir=jobs_dir,
    )


def approve_job(
    job_id: str,
    *,
    actor: str = "operator",
    reason: str = "operator_approved",
    jobs_dir: str | None = None,
) -> dict[str, Any] | None:
    return _DEFAULT_SERVICE.approve_job(
        job_id, actor=actor, reason=reason, jobs_dir=jobs_dir
    )


def list_jobs(limit: int = 50, *, jobs_dir: str | None = None) -> list[dict[str, Any]]:
    return _DEFAULT_REPO.list_jobs(limit=limit, jobs_dir=jobs_dir)
