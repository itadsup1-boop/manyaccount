"""Policies for publishing rendered videos to Google Sheets & Drive."""

from __future__ import annotations

from shared.core.publishing.policies import resolve_target_sheet_name


def resolve_publish_target_sheet(channel_id: str) -> str:
    return resolve_target_sheet_name(channel_id)
