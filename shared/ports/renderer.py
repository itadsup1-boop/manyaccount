"""Port interfaces for video preview and final rendering engines (FFmpeg, Hyperframes)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class PreviewRendererPort(Protocol):
    """Renders fast visual preview videos for operator inspection."""

    def render_preview(
        self,
        job_id: str,
        *,
        jobs_dir: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


@runtime_checkable
class VideoRendererPort(Protocol):
    """Renders broadcast-ready final videos with TTS, BGM, subtitles, and VideoQA."""

    def render_final(
        self,
        job_id: str,
        *,
        jobs_dir: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...
