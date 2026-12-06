"""Port-driven domain service coordinating video upload, sheet persistence, and notifications."""

from __future__ import annotations

from typing import Any

from shared.core.publishing.policies import resolve_target_sheet_name
from shared.ports.notifier import NotifierPort
from shared.ports.publisher import DriveUploadPort, SheetPublisherPort


class PublishingService:
    """Orchestrates publishing through hexagonal Ports without coupling to SDKs."""

    def __init__(
        self,
        *,
        drive_uploader: DriveUploadPort,
        sheet_publisher: SheetPublisherPort,
        notifier: NotifierPort | None = None,
    ) -> None:
        self.drive_uploader = drive_uploader
        self.sheet_publisher = sheet_publisher
        self.notifier = notifier

    def publish_rendered_video(
        self,
        *,
        local_video_path: str,
        ai_result: dict[str, Any],
        source_url: str,
        channel_id: str,
        sheet_url: str = "",
        drive_folder_id: str | None = None,
        source_name: str = "",
    ) -> dict[str, Any]:
        sheet_name = resolve_target_sheet_name(channel_id)
        row_resp = self.sheet_publisher.save_script_row(
            ai_result=ai_result,
            source_url=source_url,
            channel_id=channel_id,
            sheet_name=sheet_name,
            sheet_url=sheet_url,
            source_name=source_name,
        )
        row_idx = row_resp.get("row") if isinstance(row_resp, dict) else None
        drive_link = self.drive_uploader.upload_video(
            local_video_path,
            folder_id=drive_folder_id,
            channel_id=channel_id,
        )
        sheet_updated = False
        if row_idx and drive_link:
            sheet_updated = self.sheet_publisher.update_drive_link(
                row=int(row_idx),
                drive_link=drive_link,
                sheet_name=sheet_name,
                sheet_url=sheet_url,
            )
        if self.notifier and drive_link:
            self.notifier.send_message(
                f"✅ Video kênh @{channel_id} đã tải lên Drive: {drive_link}",
                channel_id=channel_id,
                level="info",
                metadata={"row": row_idx, "drive_link": drive_link, "sheet_name": sheet_name},
            )
        return {
            "row": row_idx,
            "drive_link": drive_link,
            "sheet_name": sheet_name,
            "sheet_updated": sheet_updated,
        }
