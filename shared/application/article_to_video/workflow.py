"""High-level Article-to-Video workflow orchestrator facade."""

from __future__ import annotations

from typing import Any

from shared.application.article_to_video.commands import (
    ApproveJobCommand,
    ImportLockedScriptCommand,
    RenderFinalVideoCommand,
    RenderPreviewCommand,
    VerifyMediaReadinessCommand,
)
from shared.application.article_to_video.handlers import ArticleToVideoHandlers
from shared.application.article_to_video.policies import MediaReadinessDecision
from shared.core.production.job_service import ProductionJobService
from shared.ports.renderer import PreviewRendererPort, VideoRendererPort


class ArticleToVideoWorkflow:
    """Facade coordinating locked-script import, approval, readiness checks, and rendering."""

    def __init__(
        self,
        *,
        job_service: ProductionJobService,
        preview_renderer: PreviewRendererPort | None = None,
        video_renderer: VideoRendererPort | None = None,
    ) -> None:
        self.handlers = ArticleToVideoHandlers(
            job_service=job_service,
            preview_renderer=preview_renderer,
            video_renderer=video_renderer,
        )

    def import_locked_script(self, cmd: ImportLockedScriptCommand) -> dict[str, Any]:
        return self.handlers.handle_import_locked_script(cmd)

    def approve_job(self, cmd: ApproveJobCommand) -> dict[str, Any] | None:
        return self.handlers.handle_approve_job(cmd)

    def verify_media_readiness(self, cmd: VerifyMediaReadinessCommand) -> MediaReadinessDecision:
        return self.handlers.handle_verify_media_readiness(cmd)

    def render_preview(self, cmd: RenderPreviewCommand) -> dict[str, Any]:
        return self.handlers.handle_render_preview(cmd)

    def render_final(self, cmd: RenderFinalVideoCommand) -> dict[str, Any]:
        return self.handlers.handle_render_final(cmd)
