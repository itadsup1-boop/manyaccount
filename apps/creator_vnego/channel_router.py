"""Strangler compatibility shim delegating to ``shared.core.channels.router``.

Forwards ``apps.creator_vnego.config`` runtime attributes (``ROUTING_RULES_PATH``,
``PROJECT_ROOT``) so legacy callers and tests that monkeypatch ``vnego_config``
keep 100% identical behavior.
"""

from __future__ import annotations

from typing import Any

from apps.creator_vnego import config as _vnego_config
from shared.core.channels import router as _router

ALL_TARGET_CHANNELS = _vnego_config.ALL_TARGET_CHANNELS
CHANNEL_RULES = _router.CHANNEL_RULES
LEGAL_NEWS_GUARD_KEYWORDS = _router.LEGAL_NEWS_GUARD_KEYWORDS
SHOWBIZ_PERSON_REQUIRED_KEYWORDS = _router.SHOWBIZ_PERSON_REQUIRED_KEYWORDS
SKIP_KEYWORDS = _router.SKIP_KEYWORDS
PURE_NICHE_TIKTOK_HINTS = _router.PURE_NICHE_TIKTOK_HINTS
resolve_tiktok_source_hint = _router.resolve_tiktok_source_hint


def get_effective_channel_rules() -> dict[str, dict[str, Any]]:
    return _router.get_effective_channel_rules(
        routing_rules_path=_vnego_config.ROUTING_RULES_PATH
    )


def route_vnego_video(
    *,
    title: str,
    category: str = "",
    transcript: str = "",
    description: str = "",
    enabled_channels: list[str] | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    return _router.route_vnego_video(
        title=title,
        category=category,
        transcript=transcript,
        description=description,
        enabled_channels=enabled_channels,
        use_ai=use_ai,
        routing_rules_path=_vnego_config.ROUTING_RULES_PATH,
        project_root=_vnego_config.PROJECT_ROOT,
    )


def route_tiktok_video(
    *,
    caption: str,
    transcript: str = "",
    source_url: str = "",
    default_channel: str = "",
    enabled_channels: list[str] | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    return _router.route_tiktok_video(
        caption=caption,
        transcript=transcript,
        source_url=source_url,
        default_channel=default_channel,
        enabled_channels=enabled_channels,
        use_ai=use_ai,
        routing_rules_path=_vnego_config.ROUTING_RULES_PATH,
        project_root=_vnego_config.PROJECT_ROOT,
    )


__all__ = [
    "ALL_TARGET_CHANNELS",
    "CHANNEL_RULES",
    "LEGAL_NEWS_GUARD_KEYWORDS",
    "PURE_NICHE_TIKTOK_HINTS",
    "SHOWBIZ_PERSON_REQUIRED_KEYWORDS",
    "SKIP_KEYWORDS",
    "get_effective_channel_rules",
    "resolve_tiktok_source_hint",
    "route_tiktok_video",
    "route_vnego_video",
]
