"""Pure domain package for Publishing rules and port-driven publishing orchestration.

Architecture rule:
- Imports ONLY stdlib, ``shared.contracts``, ``shared.ports``, and ``shared.infra``.
"""

from shared.core.publishing.policies import (
    DEFAULT_FACEBOOK_SHEET,
    DEFAULT_GENERAL_SHEET,
    build_article_sheet_payload,
    build_facebook_sheet_payload,
    resolve_target_sheet_name,
)
from shared.core.publishing.service import PublishingService

__all__ = [
    "DEFAULT_FACEBOOK_SHEET",
    "DEFAULT_GENERAL_SHEET",
    "PublishingService",
    "build_article_sheet_payload",
    "build_facebook_sheet_payload",
    "resolve_target_sheet_name",
]
