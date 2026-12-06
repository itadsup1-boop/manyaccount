"""Adapters wrapping RapidAPI, ClipSaver, and TikTok webhook services behind Ports."""

from __future__ import annotations

from typing import Any

from shared.services import tiktok_clipssaver, tiktok_rapidapi, tool_tk_webhook


class TikTokRapidAPIAdapter:
    """Implements ``MetricsProviderPort`` using TikTok RapidAPI."""

    def fetch_channel_videos(
        self, channel_handle: str, *, limit: int = 20
    ) -> list[dict[str, Any]]:
        result = tiktok_rapidapi.get_user_posts(channel_handle, count=limit)
        if isinstance(result, list):
            return result
        if isinstance(result, dict):
            return list(result.get("videos") or result.get("items") or [])
        return []

    def fetch_video_metrics(self, video_url: str) -> dict[str, Any] | None:
        info = tiktok_rapidapi.get_video_info(video_url)
        return info if isinstance(info, dict) else None


class TikTokClipSaverAdapter:
    """Adapter around Playwright ClipSaver candidate scanner and downloader."""

    def list_candidates(self, channel_url: str, *, limit: int = 10) -> list[dict[str, Any]]:
        return list(tiktok_clipssaver.get_channel_video_candidates(channel_url, limit=limit) or [])

    def download_candidate(self, candidate: dict[str, Any], output_dir: str) -> str | None:
        return tiktok_clipssaver.download_candidate(candidate, output_dir)


class TikTokWebhookAdapter:
    """Adapter around downstream TikTok scheduler webhook notifications."""

    def notify_new_video(
        self,
        channel_id: str,
        drive_link: str,
        title: str = "",
        extra: dict[str, Any] | None = None,
    ) -> Any:
        return tool_tk_webhook.notify_new_video(channel_id, drive_link, title, extra or {})
