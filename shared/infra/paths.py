"""Canonical path registry for the entire TiktokNews workspace.

Provides one single source of truth for every SQLite DB, JSONL telemetry log,
JSON state file, config directory, and asset directory without duplicating
relative path math across layers.

``shared/database/paths.py`` re-exports all symbols from this module for
backward compatibility.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
ARCHIVES_DIR = DATA_DIR / "archives"
CONFIG_DIR = PROJECT_ROOT / "config"
ASSETS_DIR = PROJECT_ROOT / "assets"
CHANNELS_ASSETS_DIR = ASSETS_DIR / "channels"
SHARED_DATA_DIR = PROJECT_ROOT / "shared" / "data"
SHARED_ASSETS_DIR = PROJECT_ROOT / "shared" / "assets"
SHARED_LOGS_DIR = PROJECT_ROOT / "shared" / "logs"
VNEGO_DATA_DIR = PROJECT_ROOT / "apps" / "creator_vnego" / "data"
FACEBOOK_DATA_DIR = PROJECT_ROOT / "apps" / "creator_facebook" / "data"
PRODUCTION_JOBS_DIR = DATA_DIR / "production_jobs"

# SQLite databases
SEMANTIC_VECTORS_DB = DATA_DIR / "semantic_vectors.db"
KNOWLEDGE_VAULT_DB = DATA_DIR / "knowledge_vault.db"
VIDEO_DECISION_LOG_DB = DATA_DIR / "video_decision_logs.db"
PERFORMANCE_SQLITE_DB = Path(
    os.getenv("PERFORMANCE_DB_PATH") or str(DATA_DIR / "performance.sqlite3")
)

# JSONL append-only telemetry / ledger logs
PIPELINE_EVENTS_LOG = DATA_DIR / "pipeline_events.jsonl"
QUALITY_LOG = Path(
    os.getenv("QUALITY_LOG_PATH") or str(DATA_DIR / "quality_log.jsonl")
)
PRODUCTION_LEDGER_LOG = DATA_DIR / "production_ledger.jsonl"

# JSON state & learning stores
AI_LEARNING_PLAYBOOKS_JSON = DATA_DIR / "ai_learning_playbooks.json"
CHANNEL_LEARNING_JSON = DATA_DIR / "channel_learning.json"
ANALYTICS_SNAPSHOTS_JSON = DATA_DIR / "analytics_synced_snapshots.json"
STORY_FINGERPRINTS_JSON = DATA_DIR / "story_fingerprints.json"
VIDEO_VECTORS_JSON = DATA_DIR / "video_vectors.json"
ARTICLE_PROCESSED_LINKS_JSON = DATA_DIR / "article_processed_links.json"
VNEGO_CONFIG_JSON = VNEGO_DATA_DIR / "vnego_config.json"
VNEGO_HISTORY_JSON = VNEGO_DATA_DIR / "vnego_history.json"
CHANNEL_EDITORIAL_PROFILES_JSON = CONFIG_DIR / "channel_editorial_profiles.json"
ROUTING_RULES_JSON = CONFIG_DIR / "channel_routing_rules.json"
AI_PROVIDER_CONFIG_JSON = CONFIG_DIR / "ai_provider.json"

ALL_MANAGED_STORAGE_KEYS: tuple[str, ...] = (
    "semantic_vectors_db",
    "performance_db",
    "pipeline_events_log",
    "quality_log",
    "production_ledger",
    "ai_learning_playbooks",
    "channel_learning",
    "analytics_snapshots",
    "story_fingerprints",
    "video_vectors",
    "article_processed_links",
    "vnego_history",
)


def channel_state_path(channel_id: str) -> Path:
    clean = str(channel_id or "").replace("@", "").strip()
    return SHARED_DATA_DIR / clean / "state.json"


def channel_config_path(channel_id: str) -> Path:
    clean = str(channel_id or "").replace("@", "").strip()
    return CHANNELS_ASSETS_DIR / clean / "config.json"


def all_managed_storage_paths() -> dict[str, Path]:
    return {
        "semantic_vectors_db": SEMANTIC_VECTORS_DB,
        "performance_db": PERFORMANCE_SQLITE_DB,
        "pipeline_events_log": PIPELINE_EVENTS_LOG,
        "quality_log": QUALITY_LOG,
        "production_ledger": PRODUCTION_LEDGER_LOG,
        "ai_learning_playbooks": AI_LEARNING_PLAYBOOKS_JSON,
        "channel_learning": CHANNEL_LEARNING_JSON,
        "analytics_snapshots": ANALYTICS_SNAPSHOTS_JSON,
        "story_fingerprints": STORY_FINGERPRINTS_JSON,
        "video_vectors": VIDEO_VECTORS_JSON,
        "article_processed_links": ARTICLE_PROCESSED_LINKS_JSON,
        "vnego_history": VNEGO_HISTORY_JSON,
    }
