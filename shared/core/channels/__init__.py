"""Pure domain package for Channel Registry and Automatic Content Channel Routing.

Architecture rule:
- Imports ONLY stdlib, ``shared.contracts``, ``shared.ports``, and ``shared.infra``.
- Eliminates inverted ``shared -> apps.creator_vnego.channel_router`` dependencies.
"""

from shared.core.channels.registry import (
    ALL_TARGET_CHANNELS,
    ROUTING_RULES_PATH,
    get_all_target_channels,
    load_custom_routing_rules,
)
from shared.core.channels.router import (
    CHANNEL_RULES,
    LEGAL_NEWS_GUARD_KEYWORDS,
    PURE_NICHE_TIKTOK_HINTS,
    SHOWBIZ_PERSON_REQUIRED_KEYWORDS,
    SKIP_KEYWORDS,
    get_effective_channel_rules,
    resolve_tiktok_source_hint,
    route_tiktok_video,
    route_vnego_video,
)

__all__ = [
    "ALL_TARGET_CHANNELS",
    "CHANNEL_RULES",
    "LEGAL_NEWS_GUARD_KEYWORDS",
    "PURE_NICHE_TIKTOK_HINTS",
    "ROUTING_RULES_PATH",
    "SHOWBIZ_PERSON_REQUIRED_KEYWORDS",
    "SKIP_KEYWORDS",
    "get_all_target_channels",
    "get_effective_channel_rules",
    "load_custom_routing_rules",
    "resolve_tiktok_source_hint",
    "route_tiktok_video",
    "route_vnego_video",
]
