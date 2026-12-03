"""Unified Database & Storage package for TiktokNews.

Consolidates all persistence concerns under `shared/database/`:
- `paths`          : Canonical paths for SQLite DBs, JSONL telemetry, JSON stores, archives
- `jsonl_store`    : Thread-safe JSONL append with automatic size-based gzip rotation
- `state_store`    : Atomic JSON read/write helpers & channel state helpers
- `sqlite_vectors` : Semantic Vector DB (`semantic_vectors.db`) & story/video dedup stores
- `learning_store` : Playbooks, channel learning, SQLite performance metrics & production ledger
- `supabase_repo`  : Shared Supabase client & `system_configs` repository helpers
- `maintenance`    : Storage health report, log rotation, archive pruning & SQLite WAL checkpoint
"""

from __future__ import annotations

from shared.database.jsonl_store import (
    DEFAULT_KEEP_TAIL_LINES,
    DEFAULT_MAX_ARCHIVES,
    DEFAULT_MAX_BYTES,
    append_jsonl_rotating,
    read_jsonl_tail,
    rotate_jsonl_if_needed,
)
from shared.database.maintenance import get_storage_health, run_storage_maintenance
from shared.database.paths import (
    ARCHIVES_DIR,
    DATA_DIR,
    PERFORMANCE_SQLITE_DB,
    PIPELINE_EVENTS_LOG,
    PRODUCTION_LEDGER_LOG,
    QUALITY_LOG,
    SEMANTIC_VECTORS_DB,
    all_managed_storage_paths,
    channel_state_path,
)
from shared.database.state_store import (
    load_channel_state,
    read_json_safe,
    save_channel_state,
    write_json_atomic,
)

__all__ = [
    "ARCHIVES_DIR",
    "DATA_DIR",
    "PERFORMANCE_SQLITE_DB",
    "PIPELINE_EVENTS_LOG",
    "PRODUCTION_LEDGER_LOG",
    "QUALITY_LOG",
    "SEMANTIC_VECTORS_DB",
    "DEFAULT_KEEP_TAIL_LINES",
    "DEFAULT_MAX_ARCHIVES",
    "DEFAULT_MAX_BYTES",
    "all_managed_storage_paths",
    "channel_state_path",
    "append_jsonl_rotating",
    "read_jsonl_tail",
    "rotate_jsonl_if_needed",
    "read_json_safe",
    "write_json_atomic",
    "load_channel_state",
    "save_channel_state",
    "get_storage_health",
    "run_storage_maintenance",
]
