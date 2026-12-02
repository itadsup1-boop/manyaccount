"""Crawler nguồn Facebook Page/Reels cũ, tách khỏi bộ quét Group."""

from __future__ import annotations

import re
from typing import Any, Iterable

from .source_config import extract_video_id

_PAGE_LINK_EXTRACTOR_JS = r"""
() => {
  const root = document.querySelector('[role="main"]') || document.body;
  const isIgnored = el => Boolean(
    el.closest(
      '[role="banner"], [role="navigation"], [role="dialog"], [role="menu"], ' +
      '[role="complementary"], aside, ' +
      '[aria-label*="Thông báo" i], [aria-label*="Notification" i]'
    )
  );
  return Array.from(root.querySelectorAll('a[href]'))
    .filter(a => !isIgnored(a))
    .filter(a => {
      const href = String(a.href || '');
      if (!/\/videos\/|\/watch\/\?v=|\/reel\//.test(href)) return false;
      // Loại bỏ hoàn toàn link từ thông báo / bình luận nhắc tên
      if (/[?&](?:comment_id|notif_id|notif_t|reply_comment_id)=/i.test(href)) return false;
      const text = (a.innerText || '').trim();
      if (/^(?:Unread|Chưa đọc)/i.test(text)) return false;
      if (/(?:mentioned you|đã nhắc đến bạn|replied to your|đã trả lời bình luận)/i.test(text)) return false;
      return true;
    })
    .map(a => ({
      href: a.href,
      text: (a.innerText || a.getAttribute('aria-label') || '').trim().slice(0, 500),
    }));
}
"""

_VIEW_COUNT_ONLY_RE = re.compile(
    r"^\s*\d+(?:[.,]\d+)?\s*(?:k|m|b|nghìn|triệu|tr|views?|lượt xem)?\s*$",
    re.IGNORECASE,
)


def _clean_page_caption(raw_text: str) -> str:
    text = " ".join(str(raw_text or "").split()).strip()
    if not text or _VIEW_COUNT_ONLY_RE.match(text):
        return ""
    return text


def crawl_page_videos(
    page: Any,
    max_videos: int,
    *,
    last_video_id: str | None = None,
    known_video_ids: Iterable[str] | None = None,
) -> list[dict]:
    known_set = {str(v).strip() for v in (known_video_ids or []) if str(v).strip()}
    clean_last = str(last_video_id or "").strip()
    if clean_last:
        known_set.add(clean_last)

    videos: list[dict] = []
    seen_all: list[str] = []
    seen_set: set[str] = set()
    consecutive_old = 0
    hit_checkpoint = False

    for scroll_idx in range(5):
        raw_links = page.evaluate(_PAGE_LINK_EXTRACTOR_JS)
        for link in raw_links or []:
            video_id = extract_video_id(link.get("href"))
            if not video_id or video_id in seen_set or len(video_id) < 6:
                continue
            seen_set.add(video_id)
            seen_all.append(video_id)
            position = len(seen_all)

            if video_id in known_set:
                # 1-2 video đầu trên Page có thể là bài ghim (Pinned).
                # Nếu gặp bài cũ ở vị trí >= 3 hoặc gặp 2 bài cũ liên tiếp thì đã chạm mốc lần trước.
                consecutive_old += 1
                if (clean_last and video_id == clean_last and position > 1) or consecutive_old >= 2 or position > 3:
                    print(f"   📌 [Page] Đã chạm mốc bài cũ [{video_id}] từ lần quét trước → dừng cuộn sớm.")
                    hit_checkpoint = True
                    break
                continue

            consecutive_old = 0
            videos.append(
                {
                    "video_id": video_id,
                    "url": f"https://www.facebook.com/watch/?v={video_id}",
                    "caption": _clean_page_caption(link.get("text") or ""),
                    "published_at": "",
                    "source_type": "page",
                }
            )
            if len(videos) >= max_videos:
                break

        if len(videos) >= max_videos or hit_checkpoint or scroll_idx >= 4:
            break
        page.evaluate("window.scrollBy(0, 1100)")
        page.wait_for_timeout(1400)

    return videos
