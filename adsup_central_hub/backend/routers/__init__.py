"""Domain-grouped FastAPI routers for Adsup Central Hub."""

from adsup_central_hub.backend.routers import (
    affiliate,
    article,
    auth,
    dashboard,
    facebook,
    learning,
    news_videos,
    system,
    tiktok,
)

ALL_ROUTERS = (
    dashboard.router,
    article.router,
    facebook.router,
    tiktok.router,
    news_videos.router,
    affiliate.router,
    learning.router,
    system.router,
    auth.router,
)

__all__ = [
    "ALL_ROUTERS",
    "affiliate",
    "article",
    "auth",
    "dashboard",
    "facebook",
    "learning",
    "news_videos",
    "system",
    "tiktok",
]
