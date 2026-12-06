"""High-level Publish-Video workflow facade."""

from __future__ import annotations

from typing import Any

from shared.application.publish_video.commands import PublishRenderedVideoCommand
from shared.application.publish_video.handlers import PublishVideoHandlers
from shared.core.production.job_service import ProductionJobService
from shared.core.publishing.service import PublishingService
from shared.ports.notifier import NotifierPort
from shared.ports.publisher import DriveUploadPort, SheetPublisherPort


class PublishVideoWorkflow:
    def __init__(
        self,
        *,
        drive_uploader: DriveUploadPort,
        sheet_publisher: SheetPublisherPort,
        notifier: NotifierPort | None = None,
        job_service: ProductionJobService | None = None,
    ) -> None:
        publishing_service = PublishingService(
            drive_uploader=drive_uploader,
            sheet_publisher=sheet_publisher,
            notifier=notifier,
        )
        self.handlers = PublishVideoHandlers(
            publishing_service=publishing_service,
            job_service=job_service,
        )

    def publish_rendered_video(self, cmd: PublishRenderedVideoCommand) -> dict[str, Any]:
        return self.handlers.handle_publish_rendered_video(cmd)
