"""Stock and editorial web image search adapters implementing ``shared.ports.image_search``."""

from shared.adapters.image_search.providers import StockMediaAdapter, WebImageSearchAdapter

__all__ = ["StockMediaAdapter", "WebImageSearchAdapter"]
