"""Command handler coordinating PublishingService and ProductionJobService state transitions."""

from __future__ import annotations

from typing import Any

from shared.application.publish_video.commands import PublishRenderedVideoCommand
from shared.core.production.job_service import ProductionJobService
from shared.core.publishing.service import PublishingService


class PublishVideoHandlers:
    def __init__(
        self,
        *,
        publishing_service: PublishingService,
        job_service: ProductionJobService | None = None,
    ) -> None:
        self.publishing_service = publishing_service
        self.job_service = job_service

    def handle_publish_rendered_video(self, cmd: PublishRenderedVideoCommand) -> dict[str, Any]:
        result = self.publishing_service.publish_rendered_video(
            local_video_path=cmd.local_video_path,
            ai_result=cmd.ai_result,
            source_url=cmd.source_url,
            channel_id=cmd.channel_id,
            sheet_url=cmd.sheet_url,
            drive_folder_id=cmd.drive_folder_id,
            source_name=cmd.source_name,
        )
        if self.job_service and cmd.job_id and result.get("drive_link"):
            self.job_service.transition_status(
                cmd.job_id,
                "uploaded",
                event="drive_and_sheet_uploaded",
                reason=str(result.get("drive_link") or ""),
                strict=False,
                jobs_dir=cmd.jobs_dir,
            )
        return result
