"""Versioned cross-module domain contracts (DTOs, schemas, states, events).

Architecture rule:
- ``shared.contracts`` MUST depend ONLY on Python stdlib (zero imports from
  ``shared.core``, ``shared.ports``, ``shared.adapters``, ``shared.application``,
  ``apps``, or ``adsup_central_hub``).
"""

from shared.contracts.events import (
    DomainEvent,
    JobStatusChangedEvent,
    PipelineFailureEvent,
    PipelineTransitionEvent,
)
from shared.contracts.news_video_v2 import (
    BEAT_ROLES,
    CLAIM_TYPES,
    CONFIDENCE_LEVELS,
    HOOK_TYPES,
    NEWS_VIDEO_CONTRACT_VERSION,
    STORY_TYPES,
    EvidenceClaimV2,
    HookVariantV2,
    NewsVideoContractV2,
    ScriptBeatV2,
)
from shared.contracts.production_job import (
    JOB_ARTIFACTS,
    JOB_ID_PATTERN,
    PipelineFailureRecord,
    ProductionJobMeta,
    ProductionJobState,
    StateTransitionRecord,
)
from shared.contracts.visual_plan_v2 import (
    BLOCKING_ASSET_STATUSES,
    BRIEF_REQUIRED_FIELDS,
    DEFAULT_EXCLUSIONS,
    INTENTIONAL_GRAPHIC_KINDS,
    VALID_ASSET_STATUSES,
    VALID_CAMERA_MOTIONS,
    VALID_CAPTION_REGIONS,
    VALID_CROP_MODES,
    VALID_FALLBACK_PLANS,
    VALID_VISUAL_ROLES,
    VISUAL_PLAN_CONTRACT_VERSION,
    AssetManifestEntryV2,
    BeatVisualPlanV2,
    VisualPlanContractV2,
    VisualSearchBriefV2,
)

__all__ = [
    "BEAT_ROLES",
    "BLOCKING_ASSET_STATUSES",
    "BRIEF_REQUIRED_FIELDS",
    "CLAIM_TYPES",
    "CONFIDENCE_LEVELS",
    "DEFAULT_EXCLUSIONS",
    "HOOK_TYPES",
    "INTENTIONAL_GRAPHIC_KINDS",
    "JOB_ARTIFACTS",
    "JOB_ID_PATTERN",
    "NEWS_VIDEO_CONTRACT_VERSION",
    "STORY_TYPES",
    "VALID_ASSET_STATUSES",
    "VALID_CAMERA_MOTIONS",
    "VALID_CAPTION_REGIONS",
    "VALID_CROP_MODES",
    "VALID_FALLBACK_PLANS",
    "VALID_VISUAL_ROLES",
    "VISUAL_PLAN_CONTRACT_VERSION",
    "AssetManifestEntryV2",
    "BeatVisualPlanV2",
    "DomainEvent",
    "EvidenceClaimV2",
    "HookVariantV2",
    "JobStatusChangedEvent",
    "NewsVideoContractV2",
    "PipelineFailureEvent",
    "PipelineFailureRecord",
    "PipelineTransitionEvent",
    "ProductionJobMeta",
    "ProductionJobState",
    "ScriptBeatV2",
    "StateTransitionRecord",
    "VisualPlanContractV2",
    "VisualSearchBriefV2",
]
