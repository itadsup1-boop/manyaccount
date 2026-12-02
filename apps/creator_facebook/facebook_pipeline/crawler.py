"""Điều phối Playwright crawler cho Page và Group."""

from __future__ import annotations

from typing import Any

from filelock import FileLock, Timeout

from .auth import (
    SESSION_LOCK_PATH,
    STORAGE_STATE_PATH,
    browser_context_options,
    chromium_launch_options,
    facebook_login_status,
    get_session_lock_path,
    get_storage_state_path,
    save_browser_storage,
)
from .group_crawler import crawl_group_video_posts
from .page_crawler import crawl_page_videos
from .source_config import (
    SOURCE_TYPE_GROUP,
    build_crawl_url,
    normalize_source_type,
)


def _login_blocked(page: Any) -> bool:
    url = str(page.url or "").lower()
    if "/login" in url or "/checkpoint" in url:
        return True
    return page.locator('form[action*="login"], input[name="email"]').count() > 0


def crawl_facebook_videos(
    source_url: str,
    max_videos: int = 10,
    *,
    source_type: str | None = None,
    max_age_hours: int = 0,
    channel_id: str | None = None,
    last_video_id: str | None = None,
    known_video_ids: set[str] | None = None,
) -> list[dict]:
    from playwright.sync_api import sync_playwright

    resolved_type = normalize_source_type(source_type, source_url)
    crawl_url = build_crawl_url(source_url, resolved_type)
    state_path = get_storage_state_path(channel_id, fallback_to_shared=True)
    via_status = facebook_login_status(channel_id)
    active_channel_for_save = channel_id if via_status.get("using_channel_via") else None
    via_label = f"Via kênh {channel_id}" if via_status.get("using_channel_via") else "Via chung"
    print(f"🕷️ Cào {resolved_type}: {crawl_url} [{via_label} - UID: {via_status.get('c_user') or 'chưa rõ'}]")
    if resolved_type == SOURCE_TYPE_GROUP and not state_path.exists():
        print("   ❌ Chưa có phiên Facebook. Hãy bấm 'Đăng nhập Facebook'.")
        return []

    lock_path = get_session_lock_path(active_channel_for_save)
    lock = FileLock(str(lock_path))
    try:
        with lock.acquire(timeout=30):
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    **chromium_launch_options(headless=True)
                )
                context = browser.new_context(
                    **browser_context_options(channel_id, fallback_to_shared=True)
                )
                page = context.new_page()
                if resolved_type == SOURCE_TYPE_GROUP:
                    # Group feed cần tải poster/ảnh để virtualized list tính đúng chiều cao khi cuộn
                    page.route(
                        "**/*.{woff,woff2}",
                        lambda route: route.abort(),
                    )
                else:
                    page.route(
                        "**/*.{png,jpg,jpeg,gif,svg,woff,woff2}",
                        lambda route: route.abort(),
                    )
                try:
                    nav_url = crawl_url
                    if resolved_type == SOURCE_TYPE_GROUP and "sorting_setting=" not in nav_url:
                        sep = "&" if "?" in nav_url else "?"
                        nav_url = f"{nav_url}{sep}sorting_setting=CHRONOLOGICAL"
                    page.goto(nav_url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(3500)
                    if _login_blocked(page):
                        print(f"   ❌ Phiên Facebook ({via_label}) hết hạn hoặc đang bị checkpoint.")
                        return []
                    if resolved_type == SOURCE_TYPE_GROUP:
                        videos = crawl_group_video_posts(
                            page,
                            source_url=crawl_url,
                            max_videos=max_videos,
                            max_age_hours=max_age_hours,
                            last_video_id=last_video_id,
                            known_video_ids=known_video_ids,
                        )
                    else:
                        videos = crawl_page_videos(
                            page,
                            max_videos,
                            last_video_id=last_video_id,
                            known_video_ids=known_video_ids,
                        )
                    save_browser_storage(context, channel_id=active_channel_for_save)
                finally:
                    browser.close()
    except Timeout:
        print("   ❌ Phiên Facebook đang được tiến trình khác sử dụng.")
        return []

    print(f"   ✅ Cào được {len(videos)} bài có video")
    for index, video in enumerate(videos, start=1):
        print(
            f"      {index}. [{video['video_id']}] "
            f"{str(video.get('caption') or '')[:60]}..."
        )
    return videos
