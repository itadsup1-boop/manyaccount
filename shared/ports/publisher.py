"""Port interfaces for Google Drive, Google Sheets, and TikTok publishing."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class DriveUploadPort(Protocol):
    """Uploads rendered videos/artifacts to remote drive storage."""

    def upload_video(
        self,
        local_path: str,
        *,
        folder_id: str | None = None,
        channel_id: str = "",
    ) -> str | None: ...


@runtime_checkable
class SheetPublisherPort(Protocol):
    """Persists script metadata, Drive links, and pipeline statuses to Google Sheets."""

    def save_script_row(
        self,
        *,
        ai_result: dict[str, Any],
        source_url: str,
        channel_id: str,
        sheet_name: str = "tổng",
        sheet_url: str = "",
        source_name: str = "",
    ) -> dict[str, Any] | None: ...

    def update_drive_link(
        self,
        *,
        row: int,
        drive_link: str,
        sheet_name: str = "tổng",
        sheet_url: str = "",
    ) -> bool: ...

    def update_status(
        self,
        *,
        row: int,
        status: str,
        sheet_name: str = "tổng",
    ) -> bool: ...


@runtime_checkable
class SocialPublisherPort(Protocol):
    """Publishes or schedules finished videos to downstream social channels."""

    def publish_video(
        self,
        *,
        video_path: str,
        channel_id: str,
        title: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...
