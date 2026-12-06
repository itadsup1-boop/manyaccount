"""Port interfaces for ProductionJob persistence and local/remote asset storage."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ProductionJobRepositoryPort(Protocol):
    """Persists production jobs, immutable artifacts, and state history."""

    def job_exists(self, job_id: str, *, jobs_dir: str | None = None) -> bool: ...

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
    ) -> tuple[str, bool]: ...

    def load_job(self, job_id: str, *, jobs_dir: str | None = None) -> dict[str, Any] | None: ...

    def save_job_meta(
        self, job_id: str, meta: dict[str, Any], *, jobs_dir: str | None = None
    ) -> dict[str, Any] | None: ...

    def load_job_artifact(
        self, job_id: str, artifact: str, *, jobs_dir: str | None = None
    ) -> dict[str, Any] | None: ...

    def save_job_artifact(
        self, job_id: str, artifact: str, payload: Any, *, jobs_dir: str | None = None
    ) -> bool: ...

    def job_file_path(
        self, job_id: str, filename: str, *, jobs_dir: str | None = None
    ) -> str | None: ...

    def list_jobs(
        self, limit: int = 50, *, jobs_dir: str | None = None
    ) -> list[dict[str, Any]]: ...


@runtime_checkable
class AssetStoragePort(Protocol):
    """Resolves and persists downloaded media assets for a production job."""

    def resolve_asset_path(self, job_id: str, filename: str) -> str | None: ...

    def store_asset_bytes(self, job_id: str, filename: str, data: bytes) -> str: ...
