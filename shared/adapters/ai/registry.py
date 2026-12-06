"""Composition bootstrap registering default AI adapters into ``ai_provider_factory``."""

from __future__ import annotations

from shared.adapters.ai.chatgpt_adapter import ChatGPTArticleAdapter, ChatGPTVideoAdapter
from shared.adapters.ai.gemini_adapter import GeminiArticleAdapter, GeminiVideoAdapter

_REGISTERED = False


def ensure_default_providers_registered() -> None:
    """Register default ChatGPT & Gemini adapters into the pure core factory once."""
    global _REGISTERED
    if _REGISTERED:
        return
    from shared.core.runtime.ai_provider_factory import (
        register_article_provider,
        register_video_provider,
    )

    register_video_provider("chatgpt", ChatGPTVideoAdapter(), overwrite=False)
    register_video_provider("gemini", GeminiVideoAdapter(), overwrite=False)
    register_article_provider("chatgpt", ChatGPTArticleAdapter(), overwrite=False)
    register_article_provider("gemini", GeminiArticleAdapter(), overwrite=False)
    _REGISTERED = True
