"""Unified facade for SQLite semantic vectors and story/video deduplication stores."""

from __future__ import annotations

from shared.core.semantic_vector_db import (
    DEFAULT_VECTOR_DB_PATH,
    SemanticMatchResult,
    backfill_from_story_fingerprints,
    compute_gemini_embedding,
    get_vector_db_stats,
    search_semantic_duplicate,
    upsert_story_vector,
)
from shared.core.story_dedup import (
    DEFAULT_STORY_STORE_PATH,
    StoryMatchResult,
    check_duplicate_story,
    record_processed_story,
)
from shared.core.video_vector_dedup import (
    DEFAULT_VIDEO_VECTOR_STORE_PATH,
    check_duplicate_video_vector,
    record_processed_video_vector,
)

__all__ = [
    "DEFAULT_VECTOR_DB_PATH",
    "DEFAULT_STORY_STORE_PATH",
    "DEFAULT_VIDEO_VECTOR_STORE_PATH",
    "SemanticMatchResult",
    "StoryMatchResult",
    "compute_gemini_embedding",
    "upsert_story_vector",
    "search_semantic_duplicate",
    "get_vector_db_stats",
    "backfill_from_story_fingerprints",
    "check_duplicate_story",
    "record_processed_story",
    "check_duplicate_video_vector",
    "record_processed_video_vector",
]
