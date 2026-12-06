"""AI provider adapters implementing ``shared.ports.ai_provider`` protocols."""

from shared.adapters.ai.chatgpt_adapter import ChatGPTArticleAdapter, ChatGPTVideoAdapter
from shared.adapters.ai.gemini_adapter import GeminiArticleAdapter, GeminiVideoAdapter
from shared.adapters.ai.registry import ensure_default_providers_registered

__all__ = [
    "ChatGPTArticleAdapter",
    "ChatGPTVideoAdapter",
    "GeminiArticleAdapter",
    "GeminiVideoAdapter",
    "ensure_default_providers_registered",
]
