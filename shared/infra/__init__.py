"""Platform runtime infrastructure: paths, settings, database helpers, logging, process runner.

Rules:
- May import ONLY Python stdlib (no imports from ``shared.core``, ``shared.application``,
  ``shared.adapters``, ``apps``, or ``adsup_central_hub``).
"""

from shared.infra.database import (
    append_jsonl_record,
    atomic_write_json,
    load_json_safe,
    open_sqlite_connection,
)
from shared.infra.logging import get_logger
from shared.infra.paths import (
    ALL_MANAGED_STORAGE_KEYS,
    ARCHIVES_DIR,
    ASSETS_DIR,
    CHANNELS_ASSETS_DIR,
    CONFIG_DIR,
    DATA_DIR,
    PRODUCTION_JOBS_DIR,
    PROJECT_ROOT,
    ROUTING_RULES_JSON,
    SHARED_DATA_DIR,
    SHARED_LOGS_DIR,
    all_managed_storage_paths,
    channel_state_path,
)
from shared.infra.process_runner import ProcessResult, run_process
from shared.infra.settings import (
    AI_PROVIDER_CONFIG_PATH,
    get_env_bool,
    get_env_float,
    get_env_int,
    get_env_str,
)

__all__ = [
    "AI_PROVIDER_CONFIG_PATH",
    "ALL_MANAGED_STORAGE_KEYS",
    "ARCHIVES_DIR",
    "ASSETS_DIR",
    "CHANNELS_ASSETS_DIR",
    "CONFIG_DIR",
    "DATA_DIR",
    "PRODUCTION_JOBS_DIR",
    "PROJECT_ROOT",
    "ROUTING_RULES_JSON",
    "SHARED_DATA_DIR",
    "SHARED_LOGS_DIR",
    "ProcessResult",
    "all_managed_storage_paths",
    "append_jsonl_record",
    "atomic_write_json",
    "channel_state_path",
    "get_env_bool",
    "get_env_float",
    "get_env_int",
    "get_env_str",
    "get_logger",
    "load_json_safe",
    "open_sqlite_connection",
    "run_process",
]
