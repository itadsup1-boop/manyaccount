"""Command DTOs for Social-to-Video workflows."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteSocialVideoCommand:
    source_kind: str  # "vnego" | "tiktok" | "facebook"
    title_or_caption: str
    category: str = ""
    transcript: str = ""
    description: str = ""
    source_url: str = ""
    default_channel: str = ""
    use_ai: bool = True
