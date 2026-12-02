"""Crawler feed Facebook Group: chỉ nhận bài trong đúng nhóm và có video."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

from .source_config import extract_group_key, extract_video_id, parse_group_post_url


# Playwright chạy đoạn này trong trình duyệt. Facebook hiện đặt bài chính trong
# ``[aria-posinset]`` của feed; ``[role=article]`` thường là bình luận. Giữ
# fallback article để tương thích DOM cũ và các fixture kiểm thử.
GROUP_POST_EXTRACTOR_JS = r"""
({ expectedGroupKey }) => {
  const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
  const normGroupKey = String(expectedGroupKey || '').toLowerCase();

  const postRef = href => {
    try {
      const baseUrl = window.location.origin === 'null'
        ? 'https://www.facebook.com'
        : window.location.origin;
      const url = new URL(href, baseUrl);
      const match = url.pathname.match(/\/groups\/([^/]+)\/(?:posts|permalink)\/(\d+)/i);
      if (match) return { groupKey: match[1], postId: match[2], href: url.href };
      const group = url.pathname.match(/\/groups\/([^/]+)/i);
      const multi = url.searchParams.get('multi_permalinks');
      if (group && /^\d+$/.test(multi || '')) {
        return { groupKey: group[1], postId: multi, href: url.href };
      }
    } catch (_) {}
    return null;
  };

  const groupMemberHrefMatch = href => {
    try {
      const baseUrl = window.location.origin === 'null'
        ? 'https://www.facebook.com'
        : window.location.origin;
      const url = new URL(href, baseUrl);
      const match = url.pathname.match(/\/groups\/([^/]+)\/(?:user|permalink|posts|videos)\//i);
      if (match) return match[1];
    } catch (_) {}
    return '';
  };

  const videoIdFrom = href => {
    const text = String(href || '');
    for (const regex of [/\/videos\/(\d+)/i, /\/reel\/(\d+)/i, /[?&]v=(\d+)/i, /story_fbid=(\d+)/i]) {
      const match = text.match(regex);
      if (match) return match[1];
    }
    return '';
  };

  const isCommentArticle = el => {
    if (!el || el.nodeType !== 1) return false;
    if (el.hasAttribute('data-commentid')) return true;
    const aria = clean(el.getAttribute('aria-label')).toLowerCase();
    return (
      aria.startsWith('bình luận') ||
      aria.startsWith('comment') ||
      aria.startsWith('phản hồi') ||
      aria.startsWith('reply')
    );
  };

  const isInsideComment = (el, rootPost) => {
    let curr = el;
    while (curr && curr !== rootPost && curr !== document.body) {
      if (isCommentArticle(curr)) return true;
      if (curr.getAttribute && curr.getAttribute('role') === 'article' && curr !== rootPost) {
        return true;
      }
      curr = curr.parentElement;
    }
    return false;
  };

  const isRealPostVideoNode = videoEl => {
    const rect = typeof videoEl.getBoundingClientRect === 'function'
      ? videoEl.getBoundingClientRect()
      : { width: 0, height: 0 };
    if (rect.width > 0 && rect.height > 0 && (rect.width < 120 || rect.height < 120)) {
      return false;
    }
    return true;
  };

  // Tìm container gốc của bài đăng chứa video trong DOM Facebook Comet mới
  // (nơi bài đăng không còn gắn aria-posinset hay role="article", chỉ bình luận mới có role="article")
  const findPostRootFromVideo = mediaNode => {
    let curr = mediaNode.parentElement;
    let candidate = null;
    while (curr && curr !== document.body) {
      const role = curr.getAttribute ? curr.getAttribute('role') : '';
      if (role === 'feed' || role === 'main') break;
      if (curr.hasAttribute('aria-posinset')) return curr;
      if (role === 'article' && !isCommentArticle(curr)) return curr;

      const profileNames = curr.querySelectorAll('[data-ad-rendering-role="profile_name"]');
      if (profileNames.length === 1) {
        candidate = curr;
      } else if (profileNames.length > 1) {
        break;
      }
      curr = curr.parentElement;
    }
    return candidate;
  };

  const containerSet = new Set();
  for (const el of document.querySelectorAll('[role="feed"] [aria-posinset]')) {
    containerSet.add(el);
  }
  for (const el of document.querySelectorAll('[role="article"]')) {
    if (!isCommentArticle(el)) containerSet.add(el);
  }
  for (const mediaNode of document.querySelectorAll('[data-video-id], video')) {
    if (isInsideComment(mediaNode, document.body)) continue;
    const root = findPostRootFromVideo(mediaNode);
    if (root) containerSet.add(root);
  }

  const parseRelativeTimeIso = rootPost => {
    const timeLinks = Array.from(rootPost.querySelectorAll('a[aria-labelledby]'))
      .filter(a => !isInsideComment(a, rootPost));
    for (const a of timeLinks) {
      const labelId = a.getAttribute('aria-labelledby');
      const labelNode = labelId ? document.getElementById(labelId) : null;
      const text = clean(labelNode ? labelNode.textContent : a.textContent).toLowerCase();
      const m = text.match(/(\d+)\s*(phút|giờ|ngày|tuần|мин|min|hr|hour|day)/i);
      if (m) {
        const val = Number(m[1]);
        const unit = m[2];
        let hours = 0;
        if (/phút|min/i.test(unit)) hours = val / 60;
        else if (/giờ|hr|hour/i.test(unit)) hours = val;
        else if (/ngày|day/i.test(unit)) hours = val * 24;
        else if (/tuần/i.test(unit)) hours = val * 24 * 7;
        if (hours > 0) {
          return new Date(Date.now() - hours * 3600 * 1000).toISOString();
        }
      }
    }
    return '';
  };

  const results = [];
  for (const post of containerSet) {
    const nativeVideos = Array.from(post.querySelectorAll('video'))
      .filter(v => !isInsideComment(v, post) && isRealPostVideoNode(v));
    const videoIdNodes = Array.from(post.querySelectorAll('[data-video-id]'))
      .filter(n => !isInsideComment(n, post));
    const videoPlayerGroups = Array.from(
      post.querySelectorAll('[aria-label="Video player"], [aria-label="Phát video"]')
    ).filter(n => !isInsideComment(n, post));

    // Bắt buộc phải có player/video thật trong thân bài chính (ngoài bình luận)
    if (nativeVideos.length === 0 && videoIdNodes.length === 0 && videoPlayerGroups.length === 0) {
      continue;
    }

    const mainAnchors = Array.from(post.querySelectorAll('a[href]'))
      .filter(a => !isInsideComment(a, post));
    const allPostAnchors = Array.from(post.querySelectorAll('a[href]'));

    const hasPhotoLinks = mainAnchors.some(a =>
      /\/photo(?:s)?\/|[?&]fbid=|[?&]set=(?:pcb|gm)\./i.test(String(a.href || ''))
    );
    const hasVideoLinks = mainAnchors.some(a =>
      /\/videos\/|\/reel\/|\/watch\/?\?/i.test(String(a.href || ''))
    );
    if (hasPhotoLinks && !hasVideoLinks && videoIdNodes.length === 0 && nativeVideos.length === 0) {
      continue;
    }

    let videoId = '';
    for (const node of videoIdNodes) {
      const candidate = clean(node.getAttribute('data-video-id'));
      if (/^\d+$/.test(candidate)) { videoId = candidate; break; }
    }
    if (!videoId) {
      videoId = mainAnchors.map(anchor => videoIdFrom(anchor.href)).find(Boolean) || '';
    }

    // Tìm permalink của bài: ưu tiên link trong thân bài, sau đó lấy từ link ?comment_id= của bình luận thuộc bài này
    let ref = mainAnchors.map(anchor => postRef(anchor.href)).find(item =>
      item && item.groupKey.toLowerCase() === normGroupKey
    );
    if (!ref) {
      ref = allPostAnchors.map(anchor => postRef(anchor.href)).find(item =>
        item && item.groupKey.toLowerCase() === normGroupKey
      );
    }
    // Nếu bài mới đăng chưa có bình luận và Facebook ẩn href timestamp bằng ?__cft__,
    // kiểm tra link tác giả (/groups/<groupKey>/user/...) + data-video-id
    if (!ref && videoId) {
      const matchedGroupKey = mainAnchors
        .map(anchor => groupMemberHrefMatch(anchor.href))
        .find(gk => gk && gk.toLowerCase() === normGroupKey);
      if (matchedGroupKey) {
        ref = {
          groupKey: matchedGroupKey,
          postId: videoId,
          href: `https://www.facebook.com/groups/${matchedGroupKey}/posts/${videoId}`,
        };
      }
    }
    if (!ref) continue;

    // Ưu tiên lấy caption từ story_message / data-ad-preview="message"
    const messageNodes = Array.from(post.querySelectorAll(
      '[data-ad-rendering-role="story_message"], [data-ad-preview="message"], [data-ad-comet-preview="message"]'
    )).filter(n => !isInsideComment(n, post));
    let caption = clean(messageNodes.map(node => node.innerText || node.textContent).join(' '));
    if (!caption) {
      const directional = Array.from(post.querySelectorAll('[dir="auto"]'))
        .filter(n => !isInsideComment(n, post) && !n.closest('[data-ad-rendering-role="meta"], [data-ad-rendering-role="title"], [data-ad-rendering-role="description"]'))
        .map(node => clean(node.innerText || node.textContent))
        .filter(text => text.length >= 6);
      caption = directional.sort((a, b) => b.length - a.length)[0] || '';
    }

    let publishedAt = '';
    const timeNode = Array.from(post.querySelectorAll('time[datetime]'))
      .find(n => !isInsideComment(n, post));
    if (timeNode) publishedAt = clean(timeNode.getAttribute('datetime'));
    if (!publishedAt) {
      const unixNode = Array.from(post.querySelectorAll('[data-utime]'))
        .find(n => !isInsideComment(n, post));
      const unixValue = Number(unixNode && unixNode.getAttribute('data-utime'));
      if (Number.isFinite(unixValue) && unixValue > 0) {
        publishedAt = new Date(unixValue * 1000).toISOString();
      }
    }
    if (!publishedAt) {
      publishedAt = parseRelativeTimeIso(post);
    }

    results.push({
      group_key: ref.groupKey,
      post_id: ref.postId,
      post_url: ref.href,
      video_id: videoId || ref.postId,
      caption,
      published_at: publishedAt,
      has_native_video: true,
      is_photo_only: false,
    });
  }
  return results;
}
"""


def _published_datetime(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def build_group_video_items(
    candidates: Iterable[Mapping[str, Any]],
    *,
    source_url: str,
    max_videos: int,
    max_age_hours: int = 0,
    now: datetime | None = None,
    last_video_id: str | None = None,
    known_video_ids: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Lọc lần hai ở Python để DOM giả hoặc dữ liệu lỗi không lọt pipeline."""

    group_key = extract_group_key(source_url)
    if not group_key:
        return []
    cutoff = None
    if max_age_hours > 0:
        current = now or datetime.now(timezone.utc)
        cutoff = current.astimezone(timezone.utc) - timedelta(hours=max_age_hours)

    known_set = {str(v).strip() for v in (known_video_ids or []) if str(v).strip()}
    clean_last = str(last_video_id or "").strip()
    if clean_last:
        known_set.add(clean_last)

    unique: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        if not bool(candidate.get("has_native_video")):
            continue
        post_ref = parse_group_post_url(candidate.get("post_url"), group_key)
        if not post_ref:
            continue
        published = _published_datetime(candidate.get("published_at"))
        if cutoff and published and published < cutoff:
            continue
        raw_video_id = str(candidate.get("video_id") or "").strip()
        video_id = raw_video_id if raw_video_id.isdigit() else ""
        if not video_id:
            video_id = extract_video_id(candidate.get("post_url")) or post_ref.post_id
        # Bỏ qua ngay những bài/video đã lấy ở các lượt quét trước
        if video_id in known_set or post_ref.post_id in known_set:
            continue
        item = {
            "video_id": video_id,
            "post_id": post_ref.post_id,
            "group_id": post_ref.group_key,
            "url": post_ref.canonical_url,
            "post_url": post_ref.canonical_url,
            "caption": " ".join(str(candidate.get("caption") or "").split())[:2000],
            "published_at": published.isoformat() if published else "",
            "source_type": "group",
        }
        unique.setdefault(post_ref.post_id, item)

    def sort_key(item: Mapping[str, Any]) -> tuple[int, float]:
        parsed = _published_datetime(item.get("published_at"))
        return (1 if parsed else 0, parsed.timestamp() if parsed else 0.0)

    return sorted(unique.values(), key=sort_key, reverse=True)[:max_videos]


GROUP_AUTO_JOIN_JS = r"""
() => {
  const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
  const isInsideIgnoredArea = el => Boolean(
    el.closest('[role="feed"], [role="article"], [role="complementary"], aside')
  );

  const buttons = Array.from(document.querySelectorAll('[role="button"]'))
    .filter(btn => !isInsideIgnoredArea(btn));

  const memberLabels = new Set([
    'đã tham gia',
    'joined',
    'hủy yêu cầu',
    'cancel request',
    'đang chờ',
    'pending',
  ]);

  for (const btn of buttons) {
    const aria = clean(btn.getAttribute('aria-label')).toLowerCase();
    const text = clean(btn.innerText || btn.textContent).toLowerCase();
    if (memberLabels.has(aria) || memberLabels.has(text)) {
      return { status: 'already_member_or_pending', clicked: false, label: aria || text };
    }
  }

  const joinLabels = new Set(['tham gia nhóm', 'join group']);
  const joinBtn = buttons.find(btn => {
    const aria = clean(btn.getAttribute('aria-label')).toLowerCase();
    const text = clean(btn.innerText || btn.textContent).toLowerCase();
    return joinLabels.has(aria) || joinLabels.has(text);
  });

  if (!joinBtn) {
    return { status: 'no_join_button', clicked: false };
  }

  joinBtn.click();
  return {
    status: 'clicked_join',
    clicked: true,
    label: clean(joinBtn.getAttribute('aria-label') || joinBtn.innerText || 'Tham gia nhóm'),
  };
}
"""

GROUP_DIALOG_SUBMIT_JS = r"""
() => {
  const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
  const dialog = document.querySelector('[role="dialog"]');
  if (!dialog) return { has_dialog: false, submitted: false };

  // Tự động tích đồng ý nội quy nhóm nếu có checkbox trong popup
  const checkboxes = Array.from(
    dialog.querySelectorAll('input[type="checkbox"]:not(:checked), [role="checkbox"][aria-checked="false"]')
  );
  for (const cb of checkboxes) {
    try { cb.click(); } catch (_) {}
  }

  const submitLabels = new Set(['gửi', 'submit', 'tham gia nhóm', 'join group']);
  const dialogButtons = Array.from(dialog.querySelectorAll('[role="button"]'));
  const submitBtn = dialogButtons.find(btn => {
    const aria = clean(btn.getAttribute('aria-label')).toLowerCase();
    const text = clean(btn.innerText || btn.textContent).toLowerCase();
    return submitLabels.has(aria) || submitLabels.has(text);
  });

  if (submitBtn) {
    try {
      submitBtn.click();
      return { has_dialog: true, submitted: true };
    } catch (_) {}
  }
  return { has_dialog: true, submitted: false };
}
"""


def _dismiss_blocking_dialogs(page: Any) -> None:
    """Đóng popup modal (nếu còn treo sau khi bấm Tham gia nhóm) để không khóa cuộn feed."""
    try:
        closed = page.evaluate(
            """() => {
              const dialogs = Array.from(document.querySelectorAll('[role="dialog"]'));
              let count = 0;
              for (const d of dialogs) {
                const closeBtn = d.querySelector('[aria-label="Đóng"], [aria-label="Close"], [aria-label="Đóng hộp thoại"]');
                if (closeBtn) {
                  try { closeBtn.click(); count++; } catch (_) {}
                }
              }
              return count;
            }"""
        )
        if closed:
            page.wait_for_timeout(600)
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
    except Exception:
        pass


def ensure_group_joined(page: Any) -> dict[str, Any]:
    """Kiểm tra Via đã tham gia nhóm chưa; nếu chưa thì tự động bấm nút 'Tham gia nhóm'."""
    try:
        result = page.evaluate(GROUP_AUTO_JOIN_JS) or {}
        status = str(result.get("status") or "")
        if status == "already_member_or_pending":
            print(f"   ✅ [Group] Via đã ở trong nhóm (hoặc đang chờ duyệt: {result.get('label')}).")
            return result
        if result.get("clicked"):
            print("   🤝 [Group] Phát hiện Via chưa vào nhóm → Đã tự động ấn nút 'Tham gia nhóm'!")
            try:
                page.wait_for_timeout(1800)
                dialog_res = page.evaluate(GROUP_DIALOG_SUBMIT_JS) or {}
                if dialog_res.get("submitted"):
                    print("   📝 [Group] Đã tự động tích nội quy & bấm Gửi yêu cầu tham gia nhóm.")
                    page.wait_for_timeout(1200)
            except Exception:
                pass
            _dismiss_blocking_dialogs(page)
        return result
    except Exception as error:
        print(f"   ⚠️ [Group] Không kiểm tra được nút Tham gia nhóm: {error}")
        return {"status": "error", "clicked": False}


def crawl_group_video_posts(
    page: Any,
    *,
    source_url: str,
    max_videos: int,
    max_age_hours: int = 0,
    max_scrolls: int = 15,
    last_video_id: str | None = None,
    known_video_ids: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    ensure_group_joined(page)
    group_key = extract_group_key(source_url)
    collected: dict[str, Mapping[str, Any]] = {}
    stagnant_rounds = 0
    known_set = {str(v).strip() for v in (known_video_ids or []) if str(v).strip()}
    clean_last = str(last_video_id or "").strip()
    if clean_last:
        known_set.add(clean_last)
    seen_known_posts: set[str] = set()

    for scroll_index in range(max_scrolls + 1):
        raw = page.evaluate(GROUP_POST_EXTRACTOR_JS, {"expectedGroupKey": group_key})
        before = len(collected)
        hit_last_checkpoint = False
        for idx, candidate in enumerate(raw or []):
            post_id = str(candidate.get("post_id") or "")
            raw_vid = str(candidate.get("video_id") or "").strip()
            vid = raw_vid if raw_vid.isdigit() else (extract_video_id(candidate.get("post_url")) or post_id)
            if post_id:
                collected[post_id] = candidate
            if (vid and vid in known_set) or (post_id and post_id in known_set):
                seen_known_posts.add(post_id or vid)
                # Nếu gặp đúng bài checkpoint lần trước (và không phải 1 bài ghim đầu tiên) hoặc đã đụng >= 2 bài cũ
                if (clean_last and (vid == clean_last or post_id == clean_last) and idx >= 1) or len(seen_known_posts) >= 2:
                    hit_last_checkpoint = True

        if len(collected) == before:
            stagnant_rounds += 1
        else:
            stagnant_rounds = 0

        items = build_group_video_items(
            collected.values(),
            source_url=source_url,
            max_videos=max_videos,
            max_age_hours=max_age_hours,
            last_video_id=clean_last,
            known_video_ids=known_set,
        )
        if hit_last_checkpoint and scroll_index >= 1:
            print(
                f"   📌 [Group] Đã chạm mốc bài cũ từ lần quét trước "
                f"({len(seen_known_posts)} bài cũ đã nhận diện) → dừng cuộn sớm ở vòng {scroll_index + 1}."
            )
            return items
        enough_results = len(items) >= max_videos
        scanned_enough = scroll_index >= 6
        no_more_results = bool(collected) and scanned_enough and stagnant_rounds >= 4
        if enough_results or no_more_results or scroll_index >= max_scrolls:
            return items
        page.evaluate("window.scrollBy(0, Math.max(window.innerHeight * 0.85, 900))")
        page.wait_for_timeout(1300)
    return []
