"""Workflow facade routing social videos (VneGo / TikTok / Facebook) via ``shared.core.channels``."""

from __future__ import annotations

from typing import Any

from shared.application.social_to_video.commands import RouteSocialVideoCommand
from shared.core.channels.router import route_tiktok_video, route_vnego_video


class SocialToVideoWorkflow:
    def route_video(self, cmd: RouteSocialVideoCommand) -> dict[str, Any]:
        kind = str(cmd.source_kind or "").strip().lower()
        if kind == "tiktok":
            return route_tiktok_video(
                caption=cmd.title_or_caption,
                transcript=cmd.transcript,
                source_url=cmd.source_url,
                default_channel=cmd.default_channel,
                use_ai=cmd.use_ai,
            )
        return route_vnego_video(
            title=cmd.title_or_caption,
            category=cmd.category,
            transcript=cmd.transcript,
            description=cmd.description,
            use_ai=cmd.use_ai,
        )
