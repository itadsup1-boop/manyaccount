"""Third-party web download fallbacks (SaveNow HTTP API + YTSave Playwright) for YouTube Shorts.

Primary downloader remains ``yt-dlp`` (with ``mediaconnect`` client). When ``yt-dlp`` is blocked
by YouTube bot-checks, ``download_via_ytsave`` cascades through:
1. ``download_via_savenow`` — Direct HTTP JSON API (``p.savenow.to`` / ``y2down.cc``), bypassing
   Cloudflare Turnstile completely and downloading 1080p MP4 in ~5-8s without launching Chromium.
2. ``_download_via_ytsave_browser`` — Playwright Chromium fallback on ``app.ytsave.to`` with
   instant Cloudflare Turnstile challenge detection (fails fast in <1s instead of hanging 20-150s).
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterable


DEFAULT_YTSAVE_URL = "https://app.ytsave.to/vi2/"
DEFAULT_SAVENOW_INIT_URL = "https://p.savenow.to/ajax/download.php"
DEFAULT_SAVENOW_API_KEY = "dfcb6d76f2f6a9894gjkege8a4ab232222"
YTSAVE_INPUT_SELECTOR = '#mn-url, input[name="url"], input[name="q"], input[type="url"]'
MIN_DOWNLOAD_BYTES = 32_000

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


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


def is_cloudflare_challenge(
    *,
    title: str = "",
    url: str = "",
    body_text: str = "",
    marker_count: int = 0,
) -> bool:
    """Detect Cloudflare Turnstile / Bot Fight challenge pages immediately."""
    if int(marker_count or 0) > 0:
        return True
    title_low = str(title or "").strip().lower()
    url_low = str(url or "").strip().lower()
    body_low = str(body_text or "").strip().lower()

    if any(t in title_low for t in ("just a moment", "chờ một chút", "attention required", "cloudflare")):
        return True
    if "/cdn-cgi/challenge-platform/" in url_low or "__cf_chl_" in url_low:
        return True
    challenge_phrases = (
        "performing security verification",
        "thực hiện xác minh bảo mật",
        "verify you are human",
        "xác minh bạn là con người",
        "checking your browser before accessing",
        "enable javascript and cookies to continue",
    )
    return any(p in body_low for p in challenge_phrases)


def download_via_savenow(
    video_url: str,
    video_id: str,
    output_dir: str,
    *,
    max_height: int = 1080,
    timeout_sec: int = 75,
) -> dict[str, Any] | None:
    """Download YouTube MP4 via SaveNow/Loader.to third-party web API (no Cloudflare Turnstile)."""
    if not _env_bool("YOUTUBE_SAVENOW_FALLBACK_ENABLED", True):
        return None

    limit = min(max(144, int(max_height or 1080)), 1080)
    quality_candidates = [q for q in (1080, 720, 480, 360) if q <= limit] or [360]
    output_path = Path(output_dir) / f"yt_{video_id}.mp4"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://y2down.cc/",
    }

    for fmt_height in quality_candidates:
        try:
            print(f"   🌐 [Web Fallback - SaveNow] Đang tải qua web bên thứ 3 ({fmt_height}p)...", flush=True)
            qs = urllib.parse.urlencode(
                {
                    "format": str(fmt_height),
                    "url": video_url,
                    "api": DEFAULT_SAVENOW_API_KEY,
                }
            )
            init_req = urllib.request.Request(f"{DEFAULT_SAVENOW_INIT_URL}?{qs}", headers=headers)
            with urllib.request.urlopen(init_req, timeout=15) as init_resp:
                init_data = json.loads(init_resp.read().decode("utf-8", errors="replace"))

            job_id = str(init_data.get("id") or "").strip()
            if not init_data.get("success") and not job_id:
                continue
            progress_url = str(
                init_data.get("progress_url")
                or (f"https://p.savenow.to/api/progress?id={urllib.parse.quote(job_id)}" if job_id else "")
            ).strip()
            if not progress_url:
                continue

            deadline = time.time() + max(20, int(timeout_sec))
            download_url = ""
            while time.time() < deadline:
                time.sleep(2.0)
                poll_req = urllib.request.Request(progress_url, headers=headers)
                with urllib.request.urlopen(poll_req, timeout=12) as poll_resp:
                    pdata = json.loads(poll_resp.read().decode("utf-8", errors="replace"))
                cand_dl = str(pdata.get("download_url") or "").strip()
                if cand_dl:
                    download_url = cand_dl
                    break
                text_state = str(pdata.get("text") or "").lower()
                if any(err_word in text_state for err_word in ("error", "failed", "unavailable")):
                    break

            if not download_url:
                continue

            tmp_path = output_path.with_suffix(".savenow.part")
            dl_req = urllib.request.Request(download_url, headers={"User-Agent": _USER_AGENT})
            with urllib.request.urlopen(dl_req, timeout=45) as dl_resp, open(tmp_path, "wb") as out_fh:
                while True:
                    chunk = dl_resp.read(131_072)
                    if not chunk:
                        break
                    out_fh.write(chunk)

            if tmp_path.exists() and tmp_path.stat().st_size >= MIN_DOWNLOAD_BYTES:
                tmp_path.replace(output_path)
                mb = output_path.stat().st_size / 1024 / 1024
                print(f"   ✅ [Web Fallback - SaveNow] Đã tải thành công {fmt_height}p ({mb:.1f} MB)", flush=True)
                return {
                    "path": str(output_path),
                    "provider": "savenow",
                    "selected_height": fmt_height,
                }
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        except Exception as exc:
            print(f"   ⚠️ [Web Fallback - SaveNow] Bản {fmt_height}p lỗi: {str(exc)[:160]}", flush=True)
            continue
    return None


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


def _download_via_ytsave_browser(
    video_url: str,
    video_id: str,
    output_dir: str,
    *,
    max_height: int = 1080,
) -> dict[str, Any] | None:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("   ⚠️ [YTSave] Chưa cài Playwright; bỏ qua phương án trình duyệt")
        return None

    site_url = str(os.getenv("YOUTUBE_YTSAVE_URL") or DEFAULT_YTSAVE_URL).strip()
    timeout_sec = max(30, int(os.getenv("YOUTUBE_YTSAVE_TIMEOUT_SECONDS") or "150"))
    timeout_ms = timeout_sec * 1000
    max_height = min(max(144, int(max_height or 1080)), 1080)
    output_path = Path(output_dir) / f"yt_{video_id}.mp4"
    headless = _env_bool("YOUTUBE_YTSAVE_HEADLESS", True)

    try:
        print(f"   🔄 [YTSave] Thử tải qua trình duyệt dự phòng, chất lượng tối đa {max_height}p")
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
                user_agent=_USER_AGENT,
            )
            page = context.new_page()
            _apply_stealth(page)
            page.set_default_timeout(timeout_ms)
            page_ready_timeout_ms = min(timeout_ms, 15_000)

            page.goto(site_url, wait_until="domcontentloaded", timeout=page_ready_timeout_ms)
            page.wait_for_timeout(800)

            cf_markers = page.locator(
                'input[name="cf-turnstile-response"], iframe[src*="challenges.cloudflare.com"], #challenge-running'
            ).count()
            body_preview = ""
            try:
                body_preview = page.inner_text("body")[:400]
            except Exception:
                pass
            if is_cloudflare_challenge(
                title=page.title(),
                url=page.url,
                body_text=body_preview,
                marker_count=cf_markers,
            ):
                print("   ⚠️ [YTSave] Trang app.ytsave.to đang bật Cloudflare Turnstile chặn trình duyệt ngầm -> bỏ qua ngay.")
                context.close()
                browser.close()
                return None

            url_input = page.locator(YTSAVE_INPUT_SELECTOR).first
            url_input.wait_for(state="visible", timeout=page_ready_timeout_ms)
            url_input.fill(video_url)
            submit_btn = page.locator('[data-dl-submit], button[type="submit"]').first
            submit_btn.click()

            rows = page.locator(".dl-item")
            rows.first.wait_for(state="visible", timeout=min(timeout_ms, 45_000))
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


def download_via_ytsave(
    video_url: str,
    video_id: str,
    output_dir: str,
    *,
    max_height: int = 1080,
) -> dict[str, Any] | None:
    """Download the best MP4 <= ``max_height`` via third-party web fallbacks (SaveNow API -> YTSave Browser)."""
    if not _env_bool("YOUTUBE_YTSAVE_FALLBACK_ENABLED", True):
        return None

    # 1. Fast non-Cloudflare third-party web API fallback (SaveNow / Loader.to)
    savenow_res = download_via_savenow(
        video_url,
        video_id,
        output_dir,
        max_height=max_height,
    )
    if savenow_res:
        return savenow_res

    # 2. Playwright browser fallback (YTSave) with instant Cloudflare Turnstile detection
    return _download_via_ytsave_browser(
        video_url,
        video_id,
        output_dir,
        max_height=max_height,
    )
