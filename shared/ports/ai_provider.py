"""Port interfaces for AI script & media analysis providers (ChatGPT, Gemini, Mock)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class VideoScriptGeneratorPort(Protocol):
    """Generates structured short-video scripts from a source video/caption."""

    provider_name: str

    def analyze_video(
        self,
        *,
        video_path: str,
        caption: str,
        is_tele_bot: bool = False,
        extra_content: str = "",
        profile_id: str | None = None,
        repair_instruction: str = "",
        source_type: str = "tiktok",
        experiment_content_key: str = "",
        edit_mode: str = "",
        whisper_transcript: str = "",
        hide_chrome: bool = False,
    ) -> dict[str, Any] | None: ...


@runtime_checkable
class ArticleScriptGeneratorPort(Protocol):
    """Generates structured short-video scripts from a news article."""

    provider_name: str

    def analyze_article(
        self,
        *,
        article_title: str,
        article_content: str,
        article_url: str = "",
        id_tiktok: str = "",
        repair_instruction: str = "",
        extra_content: str = "",
        hide_chrome: bool = False,
        article_data: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None: ...


@runtime_checkable
class AIProviderPort(VideoScriptGeneratorPort, ArticleScriptGeneratorPort, Protocol):
    """Unified port for providers supporting both video and article script generation."""
