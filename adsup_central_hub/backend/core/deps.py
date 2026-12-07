"""Shared runtime dependencies: paths, env loading, Supabase client, content profiles, and services."""

from __future__ import annotations

import os
import sys
import threading

from dotenv import load_dotenv

# Resolve TiktokNews project root (backend/core/deps.py -> 4 levels up)
PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from shared.core.prompt_builder import (  # noqa: E402
    DEFAULT_CONTENT_PROFILE,
    extract_operator_overrides,
    get_content_profile,
    merge_content_profiles,
)
from shared.core.quality_log import DEFAULT_QUALITY_LOG_PATH  # noqa: E402
from shared.services.performance_store import DEFAULT_PERFORMANCE_DB  # noqa: E402
from adsup_central_hub.backend.services.facebook_auth import FacebookAuthManager  # noqa: E402
from adsup_central_hub.backend.services.facebook_group_review import (  # noqa: E402
    FacebookGroupReviewService,
)

ENV_FILE = os.path.join(PROJECT_ROOT, ".env")
# The project .env is the source of truth for a local run. Override stale shell variables.
load_dotenv(ENV_FILE, override=True)

PERFORMANCE_DB_PATH = os.getenv("PERFORMANCE_DB_PATH", DEFAULT_PERFORMANCE_DB)
QUALITY_LOG_PATH = os.getenv("QUALITY_LOG_PATH", DEFAULT_QUALITY_LOG_PATH)

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

supabase_client = None
_supabase_key_is_placeholder = not SUPABASE_KEY or SUPABASE_KEY.startswith("your_")
if SUPABASE_URL and SUPABASE_KEY and not _supabase_key_is_placeholder:
    try:
        from supabase import create_client

        supabase_client = create_client(SUPABASE_URL, SUPABASE_KEY)
    except BaseException as e:
        print(f"Error connecting to Supabase: {e}")

# Reuse the client used by the existing desktop pipelines when local .env still has placeholder.
if supabase_client is None:
    try:
        from shared.services.supabase_api import supabase as shared_supabase

        supabase_client = shared_supabase
        print("Using shared Supabase client; set SUPABASE_KEY in .env to override it.")
    except Exception as e:
        print(f"Shared Supabase client unavailable: {e}")

SUPABASE_LOCK = threading.RLock()


def run_supabase_query(fn, *, retries: int = 2):
    """Execute a synchronous Supabase query under a lock with automatic retry on transient HTTP drops."""
    last_err = None
    for attempt in range(max(1, retries)):
        try:
            with SUPABASE_LOCK:
                return fn()
        except Exception as exc:
            last_err = exc
            if attempt + 1 >= retries:
                raise
    raise last_err


facebook_auth_manager = FacebookAuthManager(PROJECT_ROOT)
facebook_group_review_service = FacebookGroupReviewService(
    supabase_client,
    os.getenv("DRIVE_FOLDER_ID") or os.getenv("GDRIVE_FOLDER_ID") or "",
)

TIKTOK_CONTENT_PROFILES_CONFIG_KEY = "tiktok_content_profiles"
ARTICLE_PROCESSED_LINKS_CONFIG_KEY = "article_processed_links"


def get_tiktok_content_profiles() -> dict:
    if not supabase_client:
        return {}
    try:
        res = (
            supabase_client.table("system_configs")
            .select("config_value")
            .eq("config_name", TIKTOK_CONTENT_PROFILES_CONFIG_KEY)
            .execute()
        )
        if not res.data:
            return {}
        value = res.data[0].get("config_value") or {}
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def save_tiktok_content_profile(tiktok_id: str, content_profile) -> None:
    profiles = get_tiktok_content_profiles()
    profiles[tiktok_id] = extract_operator_overrides(tiktok_id, content_profile)
    existing = (
        supabase_client.table("system_configs")
        .select("config_name")
        .eq("config_name", TIKTOK_CONTENT_PROFILES_CONFIG_KEY)
        .execute()
    )
    payload = {"config_value": profiles}
    if existing.data:
        supabase_client.table("system_configs").update(payload).eq(
            "config_name", TIKTOK_CONTENT_PROFILES_CONFIG_KEY
        ).execute()
    else:
        supabase_client.table("system_configs").insert(
            {"config_name": TIKTOK_CONTENT_PROFILES_CONFIG_KEY, **payload}
        ).execute()


def attach_tiktok_content_profiles(accounts):
    profiles = get_tiktok_content_profiles()
    for account in accounts or []:
        tiktok_id = account.get("tiktok_id")
        if tiktok_id:
            account["content_profile"] = get_content_profile(
                tiktok_id,
                profiles.get(tiktok_id, {}),
                account.get("content_profile", {}),
                include_runtime=False,
            )
    return accounts


def get_synced_content_profile(channel_id: str):
    """Profile trung tâm cộng override đã lưu, không có default viết cứng tại Hub."""
    clean_id = str(channel_id or "").replace("@", "").strip()
    synced = {}
    try:
        synced = get_tiktok_content_profiles().get(clean_id, {})
    except Exception:
        synced = {}
    return get_content_profile(clean_id, synced, include_runtime=False)


__all__ = [
    "PROJECT_ROOT",
    "ENV_FILE",
    "PERFORMANCE_DB_PATH",
    "QUALITY_LOG_PATH",
    "SUPABASE_URL",
    "SUPABASE_KEY",
    "SUPABASE_LOCK",
    "run_supabase_query",
    "supabase_client",
    "facebook_auth_manager",
    "facebook_group_review_service",
    "DEFAULT_CONTENT_PROFILE",
    "extract_operator_overrides",
    "get_content_profile",
    "merge_content_profiles",
    "TIKTOK_CONTENT_PROFILES_CONFIG_KEY",
    "ARTICLE_PROCESSED_LINKS_CONFIG_KEY",
    "get_tiktok_content_profiles",
    "save_tiktok_content_profile",
    "attach_tiktok_content_profiles",
    "get_synced_content_profile",
]
