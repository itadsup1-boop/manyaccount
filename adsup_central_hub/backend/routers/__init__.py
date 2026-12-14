"""Domain-grouped FastAPI routers for Adsup Central Hub."""

from adsup_central_hub.backend.routers import (
    affiliate,
    article,
    auth,
    channels,
    chrome_profiles,
    dashboard,
    facebook,
    learning,
    news_videos,
    system,
    tiktok,
    youtube,
)

ALL_ROUTERS = (
    dashboard.router,
    channels.router,
    chrome_profiles.router,
    article.router,
    facebook.router,
    tiktok.router,
    news_videos.router,
    youtube.router,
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
    "channels",
    "chrome_profiles",
    "dashboard",
    "facebook",
    "learning",
    "news_videos",
    "system",
    "tiktok",
    "youtube",
]
