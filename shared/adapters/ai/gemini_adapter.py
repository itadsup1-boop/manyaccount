"""Gemini Web/API adapters implementing Video & Article script generation ports."""

from __future__ import annotations

from typing import Any


class GeminiVideoAdapter:
    """Implements ``VideoScriptGeneratorPort`` via Gemini automation/API."""

    provider_name: str = "gemini"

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
    ) -> dict[str, Any] | None:
        from apps.creator_facebook.gemini_automator import analyze_video_with_gemini

        return analyze_video_with_gemini(
            video_path=video_path,
            caption=caption,
            extra_content=extra_content,
            profile_id=profile_id,
            repair_instruction=repair_instruction,
            source_type=source_type,
            experiment_content_key=experiment_content_key,
            edit_mode=edit_mode,
            whisper_transcript=whisper_transcript,
            hide_chrome=hide_chrome,
        )


class GeminiArticleAdapter:
    """Implements ``ArticleScriptGeneratorPort`` via Gemini automation/API."""

    provider_name: str = "gemini"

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
    ) -> dict[str, Any] | None:
        from apps.creator_facebook.gemini_automator import analyze_video_with_gemini

        return analyze_video_with_gemini(
            video_path="",
            caption=f"Tiêu đề: {article_title}\n\nNội dung bài báo:\n{article_content}",
            extra_content=extra_content,
            profile_id=id_tiktok,
            repair_instruction=repair_instruction,
            source_type="article",
            experiment_content_key=article_url,
            hide_chrome=hide_chrome,
        )
