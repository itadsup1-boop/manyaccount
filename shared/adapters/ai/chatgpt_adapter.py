"""ChatGPT Web Playwright adapters implementing Video & Article script generation ports.

Wraps the battle-tested Playwright engines without modifying any DOM selectors or
retry timings, while keeping ``shared.core`` completely decoupled from ``apps.*``.
"""

from __future__ import annotations

from typing import Any


class ChatGPTVideoAdapter:
    """Implements ``VideoScriptGeneratorPort`` via ChatGPT Web automation."""

    provider_name: str = "chatgpt"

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
        from apps.creator_facebook.chatgpt_automator import analyze_video_with_chatgpt

        return analyze_video_with_chatgpt(
            video_path=video_path,
            caption=caption,
            is_tele_bot=is_tele_bot,
            extra_content=extra_content,
            profile_id=profile_id,
            repair_instruction=repair_instruction,
            source_type=source_type,
            experiment_content_key=experiment_content_key,
            edit_mode=edit_mode,
            whisper_transcript=whisper_transcript,
            hide_chrome=hide_chrome,
        )


class ChatGPTArticleAdapter:
    """Implements ``ArticleScriptGeneratorPort`` via ChatGPT Web article automation."""

    provider_name: str = "chatgpt"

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
        try:
            from apps.creator_article.article_chatgpt_automator import (
                analyze_article_with_chatgpt,
            )
        except ImportError:
            return None

        merged_article_data = dict(article_data) if isinstance(article_data, dict) else {}
        if article_title and not merged_article_data.get("title"):
            merged_article_data["title"] = article_title
        if article_content and not (
            merged_article_data.get("clean_content") or merged_article_data.get("content")
        ):
            merged_article_data["clean_content"] = article_content
        if article_url and not merged_article_data.get("source_url"):
            merged_article_data["source_url"] = article_url

        return analyze_article_with_chatgpt(
            article_url=article_url,
            id_tiktok=id_tiktok,
            extra_content=extra_content,
            repair_instruction=repair_instruction,
            hide_chrome=hide_chrome,
            article_data=merged_article_data,
        )
