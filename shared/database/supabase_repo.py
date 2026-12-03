"""Unified Supabase repository facade (re-exports existing shared client for backward compatibility)."""

from __future__ import annotations

from typing import Any

from shared.services import supabase_api


def get_supabase_client():
    """Return the shared Supabase client instance (or None if unavailable)."""
    return getattr(supabase_api, "supabase", None)


def get_system_config_value(config_name: str, default: Any = None) -> Any:
    """Safely fetch `config_value` for a given `config_name` from `system_configs`."""
    client = get_supabase_client()
    if client is None:
        return default
    try:
        res = (
            client.table("system_configs")
            .select("config_value")
            .eq("config_name", config_name)
            .execute()
        )
        if not res.data:
            return default
        val = res.data[0].get("config_value")
        return default if val is None else val
    except Exception:
        return default


def upsert_system_config_value(config_name: str, config_value: Any) -> bool:
    """Upsert `config_value` in Supabase `system_configs` table."""
    client = get_supabase_client()
    if client is None:
        return False
    try:
        existing = (
            client.table("system_configs")
            .select("config_name")
            .eq("config_name", config_name)
            .execute()
        )
        if existing.data:
            client.table("system_configs").update({"config_value": config_value}).eq(
                "config_name", config_name
            ).execute()
        else:
            client.table("system_configs").insert(
                {"config_name": config_name, "config_value": config_value}
            ).execute()
        return True
    except Exception:
        return False


__all__ = [
    "supabase_api",
    "get_supabase_client",
    "get_system_config_value",
    "upsert_system_config_value",
]
