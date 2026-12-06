"""Port interfaces for TikTok / social performance analytics providers & stores."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class MetricsProviderPort(Protocol):
    """Fetches post-publish performance snapshots for TikTok videos/channels."""

    def fetch_channel_videos(
        self, channel_handle: str, *, limit: int = 20
    ) -> list[dict[str, Any]]: ...

    def fetch_video_metrics(self, video_url: str) -> dict[str, Any] | None: ...


@runtime_checkable
class PerformanceStorePort(Protocol):
    """Stores and queries collected video performance records."""

    def record_snapshot(self, record: dict[str, Any]) -> bool: ...

    def list_recent(
        self, *, channel_id: str = "", limit: int = 100
    ) -> list[dict[str, Any]]: ...
