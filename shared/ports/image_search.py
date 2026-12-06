"""Port interfaces for real-photo / stock media search providers."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ImageSearchPort(Protocol):
    """Searches web/news image providers for editorial visual assets."""

    def search_images(
        self,
        query: str,
        *,
        limit: int = 5,
        country: str = "Vietnam",
        exclusions: list[str] | None = None,
    ) -> list[dict[str, Any]]: ...


@runtime_checkable
class StockMediaPort(Protocol):
    """Searches licensed stock photo/video providers (Pexels, Pixabay, etc.)."""

    def search_media(
        self,
        query: str,
        *,
        media_type: str = "photo",
        per_page: int = 8,
        orientation: str = "portrait",
    ) -> list[dict[str, Any]]: ...
