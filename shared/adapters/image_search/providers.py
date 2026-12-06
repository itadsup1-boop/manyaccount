"""Adapters wrapping Pexels/Pixabay stock search and web news image search."""

from __future__ import annotations

from typing import Any


class StockMediaAdapter:
    """Implements ``StockMediaPort`` using Pexels / Pixabay provider."""

    def search_media(
        self,
        query: str,
        *,
        media_type: str = "photo",
        per_page: int = 8,
        orientation: str = "portrait",
    ) -> list[dict[str, Any]]:
        from apps.creator_article.stock_provider import search_stock

        results = search_stock(
            query,
            media_type=media_type,
            per_page=per_page,
            orientation=orientation,
        )
        return list(results or [])


class WebImageSearchAdapter:
    """Implements ``ImageSearchPort`` using article web image searcher."""

    def search_images(
        self,
        query: str,
        *,
        limit: int = 5,
        country: str = "Vietnam",
        exclusions: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        from apps.creator_article import image_searcher

        fn = getattr(image_searcher, "search_images", None) or getattr(
            image_searcher, "search_web_images", None
        )
        if not callable(fn):
            return []
        try:
            return list(fn(query, max_results=limit) or [])
        except TypeError:
            return list(fn(query) or [])
