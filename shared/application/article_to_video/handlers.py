"""Command handlers executing Article-to-Video use cases via pure Ports & State Machine."""

from __future__ import annotations

from typing import Any

from shared.application.article_to_video.commands import (
    ApproveJobCommand,
    ImportLockedScriptCommand,
    RenderFinalVideoCommand,
    RenderPreviewCommand,
    VerifyMediaReadinessCommand,
)
from shared.application.article_to_video.policies import (
    MediaReadinessDecision,
    evaluate_render_gates,
    resolve_initial_import_status,
)
from shared.core.editorial.locked_script import build_storyboard, validate_locked_script
from shared.core.production.job_service import ProductionJobService
from shared.core.production.state_machine import PipelineStageError
from shared.ports.renderer import PreviewRendererPort, VideoRendererPort


class ArticleToVideoHandlers:
    """Stateless command handlers wired to injected repository & renderer ports."""

    def __init__(
        self,
        *,
        job_service: ProductionJobService,
        preview_renderer: PreviewRendererPort | None = None,
        video_renderer: VideoRendererPort | None = None,
    ) -> None:
        self.job_service = job_service
        self.preview_renderer = preview_renderer
        self.video_renderer = video_renderer

    def handle_import_locked_script(self, cmd: ImportLockedScriptCommand) -> dict[str, Any]:
        channel = str(cmd.channel_id or "").replace("@", "").strip()
        report = validate_locked_script(
            cmd.document,
            profile=cmd.editorial_profile,
            channel_id=channel,
        )
        storyboard = build_storyboard(cmd.document, report=report)
        initial_status = resolve_initial_import_status(
            validation_passed=report.passed,
            evidence_passed=cmd.evidence_passed,
        )
        job_id, created = self.job_service.create_or_get_job(
            cmd.document,
            channel_id=channel,
            validation=report.to_dict(),
            storyboard=storyboard,
            status=initial_status,
            source_url=cmd.source_url,
            jobs_dir=cmd.jobs_dir,
        )
        return {
            "job_id": job_id,
            "created": created,
            "status": initial_status,
            "validation": report.to_dict(),
            "storyboard": storyboard,
        }

    def handle_approve_job(self, cmd: ApproveJobCommand) -> dict[str, Any] | None:
        return self.job_service.approve_job(
            cmd.job_id,
            actor=cmd.actor,
            reason=cmd.reason,
            jobs_dir=cmd.jobs_dir,
        )

    def handle_verify_media_readiness(
        self, cmd: VerifyMediaReadinessCommand
    ) -> MediaReadinessDecision:
        repo = self.job_service.repository
        media_plan = repo.load_job_artifact(cmd.job_id, "media_plan", jobs_dir=cmd.jobs_dir) or {}
        manifest = repo.load_job_artifact(cmd.job_id, "assets_manifest", jobs_dir=cmd.jobs_dir) or []
        decision = evaluate_render_gates(
            media_plan,
            manifest=manifest if isinstance(manifest, list) else [],
            job_dir=cmd.job_dir,
        )
        self.job_service.transition_status(
            cmd.job_id,
            decision.target_job_status,
            event="media_readiness_checked",
            error_code=decision.error_code,
            strict=False,
            jobs_dir=cmd.jobs_dir,
        )
        return decision

    def handle_render_preview(self, cmd: RenderPreviewCommand) -> dict[str, Any]:
        if self.preview_renderer is None:
            raise RuntimeError("PreviewRendererPort is not configured")
        result = self.preview_renderer.render_preview(
            cmd.job_id, jobs_dir=cmd.jobs_dir, options=cmd.options
        )
        self.job_service.transition_status(
            cmd.job_id,
            "preview_ready",
            event="preview_rendered",
            strict=False,
            jobs_dir=cmd.jobs_dir,
        )
        return result

    def handle_render_final(self, cmd: RenderFinalVideoCommand) -> dict[str, Any]:
        if self.video_renderer is None:
            raise RuntimeError("VideoRendererPort is not configured")
        try:
            result = self.video_renderer.render_final(
                cmd.job_id, jobs_dir=cmd.jobs_dir, options=cmd.options
            )
        except Exception as err:
            text = str(err)
            if text.startswith("MEDIA_REQUIRED"):
                self.job_service.transition_status(
                    cmd.job_id,
                    "media_required",
                    event="render_blocked_media_required",
                    error_code="MEDIA_REQUIRED",
                    strict=False,
                    jobs_dir=cmd.jobs_dir,
                )
                raise PipelineStageError("rendered", "MEDIA_REQUIRED", text) from err
            if text.startswith("QA_FAILED"):
                self.job_service.transition_status(
                    cmd.job_id,
                    "qa_failed",
                    event="video_qa_failed",
                    error_code="VIDEO_QA_FAILED",
                    strict=False,
                    jobs_dir=cmd.jobs_dir,
                )
                raise PipelineStageError("qa_passed", "VIDEO_QA_FAILED", text) from err
            raise

        self.job_service.transition_status(
            cmd.job_id,
            "final_ready",
            event="final_rendered",
            strict=False,
            jobs_dir=cmd.jobs_dir,
        )
        return result
