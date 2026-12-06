"""Supabase technical adapter wrapping ``shared.services.supabase_api``."""

from shared.adapters.supabase.client import SupabaseAdapter, SupabaseAPI

__all__ = ["SupabaseAPI", "SupabaseAdapter"]
