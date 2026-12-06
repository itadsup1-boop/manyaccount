"""Pure domain service coordinating ProductionJob persistence and PipelineStateMachine.

Architecture rule:
- Depends ONLY on ``shared.contracts``, ``shared.ports``, and
  ``shared.core.production.state_machine`` (zero adapter or filesystem imports).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from shared.core.production.state_machine import PipelineStateMachine
from shared.ports.asset_repository import ProductionJobRepositoryPort

MAX_STATE_HISTORY_ENTRIES = 100


def compute_job_id(document: Any, channel_id: str = "") -> str:
    """Compute a deterministic idempotent ``prod_<hash12>`` job identifier."""
    canonical = json.dumps(
        {"channel_id": channel_id, "document": document},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return "prod_" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


class ProductionJobService:
    """Domain service wrapping ``ProductionJobRepositoryPort`` + ``PipelineStateMachine``."""

    def __init__(
        self,
        repository: ProductionJobRepositoryPort,
        state_machine: PipelineStateMachine | None = None,
    ) -> None:
        self.repository = repository
        self.state_machine = state_machine or PipelineStateMachine()

    def create_or_get_job(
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
        return self.repository.save_job(
            document,
            channel_id=channel_id,
            validation=validation,
            storyboard=storyboard,
            status=status,
            source_url=source_url,
            jobs_dir=jobs_dir,
        )

    def transition_status(
        self,
        job_id: str,
        target_status: str,
        *,
        event: str = "status_changed",
        actor: str = "system",
        reason: str = "",
        error_code: str = "",
        strict: bool = True,
        jobs_dir: str | None = None,
    ) -> dict[str, Any] | None:
        """Transition a persisted job's status through ``PipelineStateMachine``."""
        meta = self.repository.load_job(job_id, jobs_dir=jobs_dir)
        if meta is None:
            return None

        current_status = str(meta.get("status") or "imported").strip() or "imported"
        clean_target = str(target_status or "").strip() or current_status

        record = self.state_machine.transition(
            current_status,
            clean_target,
            job_id=job_id,
            channel_id=str(meta.get("channel_id") or ""),
            event=event,
            actor=actor,
            reason=reason,
            error_code=error_code,
            strict=strict,
        )

        meta["status"] = record.to_state
        meta["updated_at"] = record.timestamp or datetime.now(timezone.utc).isoformat()
        history = list(meta.get("state_history") or [])
        history.append(record.to_dict())
        if len(history) > MAX_STATE_HISTORY_ENTRIES:
            history = history[-MAX_STATE_HISTORY_ENTRIES:]
        meta["state_history"] = history
        return self.repository.save_job_meta(job_id, meta, jobs_dir=jobs_dir)

    def approve_job(
        self,
        job_id: str,
        *,
        actor: str = "operator",
        reason: str = "operator_approved",
        jobs_dir: str | None = None,
    ) -> dict[str, Any] | None:
        """Operator approval restoring a ``needs_review`` job to its media-readiness state."""
        meta = self.repository.load_job(job_id, jobs_dir=jobs_dir)
        if meta is None:
            return None
        media_plan = self.repository.load_job_artifact(job_id, "media_plan", jobs_dir=jobs_dir) or {}
        plan_status = str(media_plan.get("status") or "")
        status_map = {
            "ready": "assets_ready",
            "partial": "assets_partial",
            "graphics_only": "graphics_only",
        }
        restored = status_map.get(plan_status, "imported")
        updated = self.transition_status(
            job_id,
            restored,
            event="operator_approved",
            actor=actor,
            reason=reason,
            strict=False,
            jobs_dir=jobs_dir,
        )
        if updated is None:
            return None
        updated["operator_approved"] = True
        updated["approved_at"] = datetime.now(timezone.utc).isoformat()
        return self.repository.save_job_meta(job_id, updated, jobs_dir=jobs_dir)

    def get_history(self, job_id: str, *, jobs_dir: str | None = None) -> list[dict[str, Any]]:
        meta = self.repository.load_job(job_id, jobs_dir=jobs_dir)
        if not meta:
            return []
        return list(meta.get("state_history") or [])
