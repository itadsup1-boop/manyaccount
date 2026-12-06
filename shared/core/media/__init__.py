"""Pure domain package for Visual Search Briefs, Bilingual Queries, 6-Gate Real-Photo Filter,
Media Readiness Gate, and Visual Plan Schema Validation (P4 #18-#22).
"""

from shared.core.media.brief_builder import (
    _clean_phrase,
    _detect_country_and_location,
    _location_to_en,
    _location_to_vi,
    _norm_lower,
    _strip_accents,
    _translate_phrase_to_en,
    build_visual_search_brief,
    format_visual_search_brief_text,
    is_visual_search_brief_complete,
)
from shared.core.media.constants import (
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
    VISUAL_PLAN_SCHEMA_VERSION,
)
from shared.core.media.photo_filter import (
    RealPhotoFilterReport,
    check_context_match,
    check_watermark_signals,
    detect_ai_or_3d_signals,
    filter_real_photo_asset,
    measure_image_sharpness,
)
from shared.core.media.query_builder import (
    generate_search_queries_from_brief,
    is_vague_or_long_query,
)
from shared.core.media.readiness import (
    build_beat_visual_plan,
    evaluate_job_media_readiness,
    is_intentional_text_only_beat,
    resolve_beat_asset_status,
    validate_visual_plan_schema,
)

__all__ = [
    "BLOCKING_ASSET_STATUSES",
    "BRIEF_REQUIRED_FIELDS",
    "DEFAULT_EXCLUSIONS",
    "INTENTIONAL_GRAPHIC_KINDS",
    "VALID_ASSET_STATUSES",
    "VALID_CAMERA_MOTIONS",
    "VALID_CAPTION_REGIONS",
    "VALID_CROP_MODES",
    "VALID_FALLBACK_PLANS",
    "VALID_VISUAL_ROLES",
    "VISUAL_PLAN_SCHEMA_VERSION",
    "RealPhotoFilterReport",
    "build_beat_visual_plan",
    "build_visual_search_brief",
    "check_context_match",
    "check_watermark_signals",
    "detect_ai_or_3d_signals",
    "evaluate_job_media_readiness",
    "filter_real_photo_asset",
    "format_visual_search_brief_text",
    "generate_search_queries_from_brief",
    "is_intentional_text_only_beat",
    "is_vague_or_long_query",
    "is_visual_search_brief_complete",
    "measure_image_sharpness",
    "resolve_beat_asset_status",
    "validate_visual_plan_schema",
]
