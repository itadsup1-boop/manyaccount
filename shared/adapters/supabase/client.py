"""Supabase client adapter isolating SDK usage behind ``shared.adapters.supabase``."""

from __future__ import annotations

from typing import Any

from shared.services.supabase_api import SupabaseAPI


class SupabaseAdapter:
    """Thin adapter facade around ``SupabaseAPI`` for composition roots and workflows."""

    def __init__(self, client: SupabaseAPI | None = None) -> None:
        self._client = client or SupabaseAPI()

    @property
    def raw(self) -> SupabaseAPI:
        return self._client

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)
