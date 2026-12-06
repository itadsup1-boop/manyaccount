"""Adapters implementing ``PreviewRendererPort`` and ``VideoRendererPort``."""

from __future__ import annotations

from typing import Any


class FFmpegVideoRendererAdapter:
    """Implements ``PreviewRendererPort`` and ``VideoRendererPort`` via FFmpeg pipeline."""

    def render_preview(
        self,
        job_id: str,
        *,
        jobs_dir: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from apps.creator_article.video_renderer import render_preview_for_job

        opts = dict(options or {})
        return render_preview_for_job(job_id, jobs_dir=jobs_dir, **opts)

    def render_final(
        self,
        job_id: str,
        *,
        jobs_dir: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from apps.creator_article.final_video import render_final_video

        opts = dict(options or {})
        return render_final_video(job_id, jobs_dir=jobs_dir, **opts)


class HyperframesRendererAdapter:
    """Implements ``VideoRendererPort`` using the Hyperframes template renderer."""

    def render_final(
        self,
        job_id: str,
        *,
        jobs_dir: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from apps.news_hyperframes.render_json import render_production_json

        opts = dict(options or {})
        return render_production_json(job_id=job_id, jobs_dir=jobs_dir, **opts)
