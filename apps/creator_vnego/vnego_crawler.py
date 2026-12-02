"""Playwright crawler for VnExpress VNE-GO short vertical video feeds.

Features:
- Scrolls vertical Swiper feeds (`ArrowDown` + mouse wheel) across selected VNE-GO categories.
- Extracts rich DOM metadata from `<article class="item-ev">` (`data-vid`, `data-articleoriginal`,
  `data-vscaten`, `data-duration`, `data-is-live`, `.p-expand`, `.time-post`, `.btn-share[data-url]`).
- Captures HLS `.m3u8` URLs from network traffic and maps them deterministically to each video
  by date+slug matching against the thumbnail URL.
- Strictly filters videos published TODAY (`Asia/Ho_Chi_Minh`) so stale/old videos are never fetched.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from apps.creator_vnego.config import ALL_VNEGO_CATEGORIES, VN_TZ


def parse_vnego_time_post(
    time_text: str,
    *,
    now: datetime | None = None,
) -> tuple[datetime | None, bool, float | None]:
    """Parse Vietnamese relative/absolute time string from `p.time-post`.

    Returns ``(estimated_dt, is_today, age_hours)``.
    Examples:
    - ``"vừa xong"`` / ``"10 phút trước"`` / ``"2 giờ trước"`` → checks if ``estimated_dt.date() == now.date()``
    - ``"1 ngày trước"`` / ``"2 ngày trước"`` / ``"hôm qua"`` → ``is_today = False``
    - ``"30/11/2026"`` / ``"30/11"`` → compares calendar date with ``now.date()``
    """
    ref = now or datetime.now(VN_TZ)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=VN_TZ)
    raw = " ".join(str(time_text or "").strip().lower().split())
    if not raw:
        return None, False, None

    if any(tok in raw for tok in ("vừa xong", "vua xong", "mới đăng", "moi dang", "giây trước", "giay truoc")):
        return ref, True, 0.0

    m_min = re.search(r"(\d+)\s*(?:phút|phut|p)\s*(?:trước|truoc)?", raw)
    if m_min:
        mins = int(m_min.group(1))
        est = ref - timedelta(minutes=mins)
        return est, est.date() == ref.date(), round(mins / 60.0, 2)

    m_hr = re.search(r"(\d+)\s*(?:giờ|gio|h)\s*(?:trước|truoc)?", raw)
    if m_hr:
        hrs = int(m_hr.group(1))
        est = ref - timedelta(hours=hrs)
        return est, est.date() == ref.date(), float(hrs)

    if "hôm qua" in raw or "hom qua" in raw:
        est = ref - timedelta(days=1)
        return est, False, 24.0

    m_day = re.search(r"(\d+)\s*(?:ngày|ngay)\s*(?:trước|truoc)?", raw)
    if m_day:
        days = int(m_day.group(1))
        est = ref - timedelta(days=days)
        return est, False, float(days * 24)

    m_week = re.search(r"(\d+)\s*(?:tuần|tuan|tháng|thang|năm|nam)", raw)
    if m_week:
        return None, False, 999.0

    m_date = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", raw)
    if m_date:
        day = int(m_date.group(1))
        month = int(m_date.group(2))
        year_raw = m_date.group(3)
        year = ref.year if not year_raw else (2000 + int(year_raw) if len(year_raw) == 2 else int(year_raw))
        try:
            est = datetime(year, month, day, 12, 0, tzinfo=VN_TZ)
            age_h = max(0.0, (ref - est).total_seconds() / 3600.0)
            return est, est.date() == ref.date(), round(age_h, 2)
        except ValueError:
            return None, False, None

    return None, False, None


def _extract_media_slug(url: str) -> str:
    """Extract normalized `YYYY/MM/DD/<slug-prefix>` stem to match thumb ↔ m3u8."""
    path = urlsplit(str(url or "")).path
    m = re.search(r"(\d{4}/\d{2}/\d{2}/[a-z0-9-]+)", path.lower())
    if not m:
        return ""
    stem = m.group(1)
    # Strip trailing 10-digit unix timestamp which can differ by a few seconds between thumb & video
    stem = re.sub(r"-\d{8,12}$", "", stem)
    return stem.rstrip("-")


def _to_hd_m3u8(m3u8_url: str) -> str:
    """Convert VnExpress multi-bitrate master.m3u8 to direct highest-quality index-v1-a1.m3u8."""
    url = str(m3u8_url or "").strip()
    if not url:
        return ""
    if "/vne/master.m3u8" in url and "/mp4/," in url:
        # .../mp4/,240p,360p,480p,,/2026/11/30/<slug>/vne/master.m3u8
        # → .../mp4//2026/11/30/<slug>/index-v1-a1.m3u8 (full original HD stream!)
        hd = re.sub(r"/mp4/,[^/]+/", "/mp4//", url)
        hd = hd.replace("/vne/master.m3u8", "/index-v1-a1.m3u8")
        return hd
    return url


def _pick_best_m3u8(thumb_url: str, title_url: str, captured_m3u8: list[str]) -> tuple[str, str]:
    """Match a video card to its captured `(hd_m3u8, master_m3u8)`."""
    thumb_slug = _extract_media_slug(thumb_url)
    thumb_short = thumb_slug[:42] if thumb_slug else ""
    url_slug = ""
    if title_url:
        m = re.search(r"/([a-z0-9-]+)-\d+\.html", title_url.lower())
        if m:
            url_slug = m.group(1)[:32]

    matched_hd = ""
    matched_master = ""
    for u in captured_m3u8:
        slug = _extract_media_slug(u)
        hit = False
        if thumb_slug and slug and (slug == thumb_slug or slug.startswith(thumb_short) or thumb_slug.startswith(slug[:42])):
            hit = True
        elif url_slug and url_slug in u.lower():
            hit = True
        if not hit:
            continue
        if "/vne/master.m3u8" in u:
            matched_master = u
            if not matched_hd:
                matched_hd = _to_hd_m3u8(u)
        elif "/mp4//" in u and "index-v1-a1.m3u8" in u:
            matched_hd = u
        elif not matched_hd and "240p" not in u and "360p" not in u:
            matched_hd = u

    if not matched_hd and matched_master:
        matched_hd = _to_hd_m3u8(matched_master)
    return matched_hd, matched_master


def crawl_vnego_feeds(
    *,
    categories: list[str] | None = None,
    max_scrolls_per_feed: int = 8,
    only_today: bool = True,
    max_age_days: int = 0,
    min_duration_sec: int = 12,
    max_duration_sec: int = 240,
    max_items: int = 40,
) -> list[dict[str, Any]]:
    """Crawl VNE-GO category feeds and return fresh video metadata dicts."""
    from playwright.sync_api import sync_playwright

    cat_map = {c["slug"]: c for c in ALL_VNEGO_CATEGORIES}
    selected_slugs = [s for s in (categories or list(cat_map.keys())) if s in cat_map]
    if not selected_slugs:
        selected_slugs = ["discover"]

    now_vn = datetime.now(VN_TZ)
    collected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            viewport={"width": 1365, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            locale="vi-VN",
        )
        page = context.new_page()
        captured_m3u8: list[str] = []

        def _on_request(req: Any) -> None:
            u = str(req.url or "")
            if ".m3u8" in u and "vnecdn.net" in u and u not in captured_m3u8:
                captured_m3u8.append(u)

        page.on("request", _on_request)

        try:
            for slug in selected_slugs:
                if len(collected) >= max_items:
                    break
                feed = cat_map[slug]
                feed_url = feed["url"]
                print(f"   🌐 [VNE-GO] Quét mục [{feed['label']}]: {feed_url}")
                try:
                    page.goto(feed_url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(3200)
                except Exception as nav_err:
                    print(f"      ⚠️ Lỗi mở {feed_url}: {nav_err}")
                    continue

                feed_seen_vids: set[str] = set()
                old_streak = 0

                for scroll_idx in range(max(1, max_scrolls_per_feed)):
                    raw_articles = page.evaluate(
                        """() => {
                            return Array.from(document.querySelectorAll('article.item-ev')).map(el => {
                                const share = el.querySelector('.btn-share');
                                return {
                                    vid: (el.getAttribute('data-vid') || '').trim(),
                                    aid: (el.getAttribute('data-articleoriginal') || '').trim(),
                                    category: (el.getAttribute('data-vscaten') || '').trim(),
                                    vcate: (el.getAttribute('data-vcate') || '').trim(),
                                    duration: parseInt(el.getAttribute('data-duration') || '0', 10) || 0,
                                    ratio: (el.getAttribute('data-ratio') || '').trim(),
                                    is_live: parseInt(el.getAttribute('data-is-live') || '0', 10) || 0,
                                    title: (el.querySelector('.p-expand')?.textContent || share?.getAttribute('data-title') || '').trim(),
                                    time_post: (el.querySelector('.time-post')?.textContent || '').trim(),
                                    author: (el.querySelector('.author-short')?.textContent || '').trim(),
                                    url: (share?.getAttribute('data-url') || '').trim(),
                                    thumb: (el.querySelector('.thumb-ev img')?.getAttribute('src') || '').trim(),
                                };
                            });
                        }"""
                    )

                    new_in_step = 0
                    for art in raw_articles:
                        vid = str(art.get("vid") or "").strip()
                        aid = str(art.get("aid") or "").strip()
                        dedup_key = vid or aid or art.get("url", "")
                        if not dedup_key or dedup_key in feed_seen_vids:
                            continue
                        feed_seen_vids.add(dedup_key)
                        new_in_step += 1

                        if int(art.get("is_live") or 0) == 1:
                            continue

                        est_dt, is_today, age_hours = parse_vnego_time_post(
                            art.get("time_post", ""), now=now_vn
                        )
                        max_hours = float(max_age_days) * 24.0 if max_age_days > 0 else 0.0
                        if max_hours > 0:
                            within_window = age_hours is not None and age_hours <= max_hours
                        elif only_today:
                            within_window = is_today
                        else:
                            within_window = True

                        if not within_window:
                            old_streak += 1
                            continue
                        old_streak = 0

                        dur = int(art.get("duration") or 0)
                        if dur > 0 and (dur < min_duration_sec or dur > max_duration_sec):
                            continue

                        if dedup_key in seen_ids:
                            continue
                        seen_ids.add(dedup_key)

                        hd_m3u8, master_m3u8 = _pick_best_m3u8(
                            art.get("thumb", ""), art.get("url", ""), captured_m3u8
                        )
                        collected.append(
                            {
                                "source_portal": "vnego",
                                "source_label": "VnExpress VNE-GO",
                                "vid": vid,
                                "aid": aid,
                                "video_id": f"vnego_{vid or aid}",
                                "title": art.get("title", ""),
                                "description": "",
                                "category": art.get("category") or feed["label"],
                                "feed_slug": slug,
                                "vcate": art.get("vcate", ""),
                                "duration": dur,
                                "time_post": art.get("time_post", ""),
                                "published_at": est_dt.isoformat() if est_dt else "",
                                "age_hours": age_hours,
                                "is_today": is_today,
                                "author": art.get("author", ""),
                                "url": art.get("url") or feed_url,
                                "thumb": art.get("thumb", ""),
                                "hd_m3u8": hd_m3u8,
                                "master_m3u8": master_m3u8,
                                "referer": "https://vnexpress.net/",
                            }
                        )
                        if len(collected) >= max_items:
                            break

                    if len(collected) >= max_items or ((only_today or max_age_days > 0) and old_streak >= 4):
                        break

                    # Cuộn xuống video tiếp theo trong Swiper feed
                    try:
                        page.keyboard.press("ArrowDown")
                        page.wait_for_timeout(1200)
                        page.mouse.wheel(0, 900)
                        page.wait_for_timeout(1200)
                    except Exception:
                        break
                    if scroll_idx >= 2 and new_in_step == 0:
                        break

            # Pass cuối: gắn lại m3u8 cho các video mới bắt được sau khi cuộn
            for item in collected:
                if not item.get("hd_m3u8"):
                    hd, master = _pick_best_m3u8(item.get("thumb", ""), item.get("url", ""), captured_m3u8)
                    if hd:
                        item["hd_m3u8"] = hd
                    if master:
                        item["master_m3u8"] = master
        finally:
            context.close()
            browser.close()

    # Sắp xếp mới nhất lên trước theo age_hours
    collected.sort(key=lambda x: (x.get("age_hours") is None, x.get("age_hours") or 999.0))
    return collected
