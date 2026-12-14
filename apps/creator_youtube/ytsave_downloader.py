"""Best-effort YTSave browser fallback for authorised YouTube source videos.

The selectors and browser workflow live here so changes to the third-party site do
not leak into the YouTube crawler.  yt-dlp remains the primary downloader.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterable


DEFAULT_YTSAVE_URL = "https://app.ytsave.to/vi2/"
MIN_DOWNLOAD_BYTES = 32_000


def _env_bool(name: str, default: bool) -> bool:
    raw = str(os.getenv(name, "")).strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def parse_quality_height(text: str) -> int | None:
    """Return the vertical resolution from labels such as ``1080p``."""
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", str(text or ""), re.IGNORECASE)
    return int(match.group(1)) if match else None


def select_best_quality_index(labels: Iterable[str], max_height: int = 1080) -> int | None:
    """Choose the highest listed quality that does not exceed ``max_height``."""
    limit = min(max(144, int(max_height or 1080)), 1080)
    candidates: list[tuple[int, int]] = []
    for index, label in enumerate(labels):
        height = parse_quality_height(label)
        if height is not None and height <= limit:
            candidates.append((height, index))
    return max(candidates, default=(0, -1))[1] if candidates else None


def _apply_stealth(page: Any) -> None:
    try:
        from playwright_stealth import Stealth

        Stealth().apply_stealth_sync(page)
    except (ImportError, AttributeError, TypeError):
        pass


def _save_download(download: Any, output_path: Path) -> bool:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    download.save_as(str(output_path))
    return output_path.exists() and output_path.stat().st_size >= MIN_DOWNLOAD_BYTES


def download_via_ytsave(
    video_url: str,
    video_id: str,
    output_dir: str,
    *,
    max_height: int = 1080,
) -> dict[str, Any] | None:
    """Download the best MP4 at or below 1080p through YTSave using Playwright.

    This is intentionally a fallback.  It never solves CAPTCHAs and fails closed
    when Cloudflare or a site layout change prevents an automatic download.
    """
    if not _env_bool("YOUTUBE_YTSAVE_FALLBACK_ENABLED", True):
        return None

    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("   ⚠️ [YTSave] Chưa cài Playwright; bỏ qua phương án dự phòng")
        return None

    site_url = str(os.getenv("YOUTUBE_YTSAVE_URL") or DEFAULT_YTSAVE_URL).strip()
    timeout_sec = max(30, int(os.getenv("YOUTUBE_YTSAVE_TIMEOUT_SECONDS") or "150"))
    timeout_ms = timeout_sec * 1000
    max_height = min(max(144, int(max_height or 1080)), 1080)
    output_path = Path(output_dir) / f"yt_{video_id}.mp4"
    headless = _env_bool("YOUTUBE_YTSAVE_HEADLESS", True)

    try:
        print(f"   🔄 [YTSave] Thử tải dự phòng, chất lượng tối đa {max_height}p")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=headless,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                    "--no-sandbox",
                ],
            )
            context = browser.new_context(
                accept_downloads=True,
                viewport={"width": 1365, "height": 900},
                locale="vi-VN",
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
            )
            page = context.new_page()
            _apply_stealth(page)
            page.set_default_timeout(timeout_ms)

            page.goto(site_url, wait_until="domcontentloaded", timeout=timeout_ms)
            url_input = page.locator("#mn-url")
            url_input.wait_for(state="visible", timeout=timeout_ms)
            url_input.fill(video_url)
            page.locator("[data-dl-submit]").click()

            rows = page.locator(".dl-item")
            rows.first.wait_for(state="visible", timeout=timeout_ms)
            row_labels = [rows.nth(i).inner_text() for i in range(rows.count())]
            selected_index = select_best_quality_index(row_labels, max_height=max_height)
            if selected_index is None:
                print(f"   ❌ [YTSave] Không có bản MP4 nào từ 144p đến {max_height}p")
                context.close()
                browser.close()
                return None

            selected_row = rows.nth(selected_index)
            selected_height = parse_quality_height(row_labels[selected_index]) or max_height
            selected_button = selected_row.locator('[data-dl-act="get"]')
            selected_button.wait_for(state="visible", timeout=timeout_ms)

            # The first click may either download immediately or start a server-side
            # merge.  Capture the direct case first, then look for the final save link.
            download = None
            try:
                with page.expect_download(timeout=min(timeout_ms, 45_000)) as pending:
                    selected_button.click()
                download = pending.value
            except PlaywrightTimeoutError:
                final_selectors = (
                    'a[download]:visible, a[href*=".mp4"]:visible, '
                    'a:has-text("Lưu file"):visible, button:has-text("Lưu file"):visible'
                )
                final_control = page.locator(final_selectors).last
                final_control.wait_for(state="visible", timeout=max(30_000, timeout_ms - 45_000))
                with page.expect_download(timeout=max(30_000, timeout_ms - 45_000)) as pending:
                    final_control.click()
                download = pending.value

            ok = bool(download) and _save_download(download, output_path)
            context.close()
            browser.close()
            if not ok:
                if output_path.exists():
                    output_path.unlink()
                print("   ❌ [YTSave] File tải về rỗng hoặc không hợp lệ")
                return None

            print(
                f"   ✅ [YTSave] Đã tải {selected_height}p "
                f"({output_path.stat().st_size / 1024 / 1024:.1f} MB)"
            )
            return {
                "path": str(output_path),
                "provider": "ytsave",
                "selected_height": selected_height,
            }
    except Exception as exc:
        if output_path.exists() and output_path.stat().st_size < MIN_DOWNLOAD_BYTES:
            output_path.unlink()
        print(f"   ❌ [YTSave] Tải dự phòng lỗi: {str(exc)[:240]}")
        return None
