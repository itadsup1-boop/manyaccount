"""Fast HTTP crawler for Tuổi Trẻ Video (`https://tuoitre.vn/video.htm`).

No headless browser required:
- Scrapes server-rendered HTML feeds (`/video.htm`, `/video/moi-nhat.htm`, `/video/tin-nong.htm`,
  `/video/the-gioi.htm`, `/video/the-thao.htm`, `/video/giai-tri.htm`, `/video/suc-khoe.htm`,
  `/video/cong-nghe.htm`, `/video/doi-thuong.htm`, `/video/30s-nong.htm`).
- Extracts direct MP4 URLs on `https://cdn2.tuoitre.vn/...` from `data-trailer` attributes and
  enriches fresh candidates with exact `VideoObject` JSON-LD metadata (`uploadDate`, `duration`,
  `description`, `contentUrl`) from the video detail page.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

import requests
from bs4 import BeautifulSoup

from apps.creator_vnego.config import VN_TZ

TUOITRE_SITE_BASE = "https://tuoitre.vn"
TUOITRE_CDN_BASE = "https://cdn2.tuoitre.vn"

TUOITRE_VIDEO_FEEDS: list[tuple[str, str]] = [
    ("/video/moi-nhat.htm", "Mới nhất"),
    ("/video/tin-nong.htm", "Tin nóng"),
    ("/video/30s-nong.htm", "30s nóng"),
    ("/video/the-gioi.htm", "Thế giới"),
    ("/video/the-thao.htm", "Thể thao"),
    ("/video/giai-tri.htm", "Giải trí"),
    ("/video/suc-khoe.htm", "Sức khỏe"),
    ("/video/cong-nghe.htm", "Công nghệ"),
    ("/video/doi-thuong.htm", "Đời thường"),
]

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": "https://tuoitre.vn/video.htm",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}


def build_tuoitre_mp4_url(trailer_or_content_url: str) -> str:
    """Convert `data-trailer` (e.g. `tuoitre/471584.../2026/12/2/abc.mp4`) or full URL into a direct MP4 URL."""
    raw = str(trailer_or_content_url or "").strip()
    if not raw:
        return ""
    if raw.lower().endswith(".gif.mp4"):
        return ""
    if raw.startswith("http://") or raw.startswith("https://"):
        return raw if ".mp4" in raw.lower() else ""
    rel = raw.lstrip("/")
    if rel.startswith("tuoitre/"):
        rel = rel[len("tuoitre/") :]
    if not rel or ".mp4" not in rel.lower():
        return ""
    return f"{TUOITRE_CDN_BASE}/{rel}"


def parse_tuoitre_duration(raw: str) -> int:
    """Parse `HH:MM:SS.xx`, `MM:SS`, or ISO-8601 `PT5M0.200S` into integer seconds."""
    text = str(raw or "").strip()
    if not text:
        return 0
    # ISO 8601 duration: PT1H2M3.5S / PT5M0.200S / PT45S
    m_iso = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$", text, flags=re.IGNORECASE)
    if m_iso and any(m_iso.groups()):
        h = int(m_iso.group(1) or 0)
        m = int(m_iso.group(2) or 0)
        s = float(m_iso.group(3) or 0.0)
        return int(round(h * 3600 + m * 60 + s))
    # Colon format: HH:MM:SS.xx or MM:SS
    parts = text.split(":")
    try:
        if len(parts) == 3:
            return int(round(int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])))
        if len(parts) == 2:
            return int(round(int(parts[0]) * 60 + float(parts[1])))
        return int(round(float(text)))
    except ValueError:
        return 0


def _parse_iso_vn(raw: str) -> datetime | None:
    text = str(raw or "").strip().replace("&#x2B;", "+")
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        else:
            dt = dt.astimezone(VN_TZ)
        return dt
    except ValueError:
        return None


def _parse_card_date_vn(time_text: str, mp4_url: str = "") -> datetime | None:
    """Extract approximate date from `dd/mm/yyyy` card label or `/YYYY/M/D/` CDN path."""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(time_text or ""))
    if m:
        try:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return datetime(y, mo, d, 12, 0, tzinfo=VN_TZ)
        except ValueError:
            pass
    m_cdn = re.search(r"/(202\d)/(\d{1,2})/(\d{1,2})/", str(mp4_url or ""))
    if m_cdn:
        try:
            y, mo, d = int(m_cdn.group(1)), int(m_cdn.group(2)), int(m_cdn.group(3))
            return datetime(y, mo, d, 12, 0, tzinfo=VN_TZ)
        except ValueError:
            pass
    return None


def _format_relative_vn(age_hours: float) -> str:
    if age_hours < 1.0:
        mins = max(1, int(round(age_hours * 60)))
        return f"{mins} phút trước"
    if age_hours < 24.0:
        return f"{int(round(age_hours))} giờ trước"
    days = max(1, int(round(age_hours / 24.0)))
    return f"{days} ngày trước"


def parse_tuoitre_video_detail_html(html: str) -> dict[str, Any]:
    """Extract `VideoObject` JSON-LD + meta fields from a Tuổi Trẻ video detail page."""
    soup = BeautifulSoup(html or "", "html.parser")
    meta: dict[str, Any] = {}

    for sc in soup.select('script[type="application/ld+json"]'):
        raw_txt = sc.get_text(strip=True)
        if "VideoObject" not in raw_txt:
            continue
        # Tuổi Trẻ sometimes embeds unescaped newlines inside JSON-LD description strings
        cleaned = re.sub(r"[\r\n]+", " ", raw_txt)
        try:
            obj = json.loads(cleaned)
        except Exception:
            # Regex fallback for malformed JSON-LD
            obj = {}
            for key in ("name", "description", "uploadDate", "duration", "contentUrl"):
                m = re.search(rf'"{key}"\s*:\s*"([^"]+)"', cleaned)
                if m:
                    obj[key] = m.group(1).strip()
        if isinstance(obj, dict) and (obj.get("@type") == "VideoObject" or obj.get("contentUrl")):
            if obj.get("name"):
                meta["title"] = str(obj["name"]).strip()
            if obj.get("description"):
                meta["description"] = str(obj["description"]).strip()
            if obj.get("uploadDate"):
                meta["upload_date"] = str(obj["uploadDate"]).strip()
            if obj.get("duration"):
                meta["duration"] = parse_tuoitre_duration(str(obj["duration"]))
            if obj.get("contentUrl"):
                meta["mp4_url"] = build_tuoitre_mp4_url(str(obj["contentUrl"]))
            thumbs = obj.get("thumbnailUrl")
            if isinstance(thumbs, list) and thumbs:
                meta["thumb"] = str(thumbs[0]).strip()
            elif isinstance(thumbs, str) and thumbs:
                meta["thumb"] = thumbs.strip()
            break

    if not meta.get("upload_date"):
        pub_tag = soup.select_one('meta[property="article:published_time"]')
        if pub_tag and pub_tag.get("content"):
            meta["upload_date"] = str(pub_tag.get("content")).strip()
    if not meta.get("description"):
        desc_tag = soup.select_one('meta[name="description"]')
        if desc_tag and desc_tag.get("content"):
            meta["description"] = str(desc_tag.get("content")).strip()
    if not meta.get("mp4_url"):
        player_div = soup.select_one("[data-filename]")
        if player_div and player_div.get("data-filename"):
            meta["mp4_url"] = build_tuoitre_mp4_url(str(player_div.get("data-filename")))
    return meta


def _fetch_detail_meta(url: str, session: requests.Session) -> dict[str, Any]:
    try:
        resp = session.get(url, headers=_HEADERS, timeout=15)
        if resp.status_code != 200:
            return {}
        return parse_tuoitre_video_detail_html(resp.text)
    except Exception:
        return {}


def crawl_tuoitre_video_feed(
    *,
    only_today: bool = True,
    max_age_days: int = 0,
    min_duration_sec: int = 12,
    max_duration_sec: int = 240,
    max_items: int = 35,
    feeds: list[tuple[str, str]] | None = None,
    enrich_detail: bool = True,
) -> list[dict[str, Any]]:
    """Crawl Tuổi Trẻ Video (`https://tuoitre.vn/video.htm`) with exact date, duration & MP4 extraction."""
    now_vn = datetime.now(VN_TZ)
    max_hours = float(max_age_days) * 24.0 if max_age_days > 0 else 0.0
    # Generous pre-filter window before detail enrichment (cards only show date, not exact hour)
    pre_filter_days = max(1, max_age_days + 1) if max_age_days > 0 else 1

    target_feeds = feeds or TUOITRE_VIDEO_FEEDS
    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    session = requests.Session()

    print(f"   🌐 [Tuổi Trẻ Video] Quét {len(target_feeds)} chuyên mục trên tuoitre.vn/video.htm...")
    for feed_path, feed_label in target_feeds:
        if len(candidates) >= max_items * 2:
            break
        url = f"{TUOITRE_SITE_BASE}{feed_path}"
        try:
            resp = session.get(url, headers=_HEADERS, timeout=18)
            if resp.status_code != 200:
                print(f"      ⚠️ Tuổi Trẻ Video HTTP {resp.status_code} tại {feed_path}")
                continue
        except Exception as err:
            print(f"      ⚠️ Lỗi gọi Tuổi Trẻ Video ({feed_path}): {err}")
            continue

        soup = BeautifulSoup(resp.text, "html.parser")
        anchors = soup.select("a.thumb-trailer[data-trailer], a[data-vid][href*='/video/']")
        for a in anchors:
            href = str(a.get("href") or "").strip()
            if not href or not re.search(r"-\d{5,}\.htm$", href):
                continue
            vid_raw = str(a.get("data-id") or a.get("data-vid") or "").strip()
            if not vid_raw:
                m_id = re.search(r"-(\d{5,})\.htm$", href)
                vid_raw = m_id.group(1) if m_id else ""
            if not vid_raw or vid_raw in seen_ids:
                continue

            title = str(a.get("title") or a.get_text(" ", strip=True) or "").strip()
            if not title or title.lower().startswith("trực tiếp"):
                continue

            mp4_url = build_tuoitre_mp4_url(str(a.get("data-trailer") or ""))
            if not mp4_url:
                continue

            parent = a.find_parent(class_=re.compile(r"box-category-item|item"))
            cat_el = parent.select_one(".box-category-category, .category-name") if parent else None
            time_el = parent.select_one(".time-ago, .box-category-time, [data-time]") if parent else None
            category_name = (cat_el.get_text(strip=True) if cat_el else "") or feed_label
            if category_name.lower() == "trực tiếp":
                continue

            dur = parse_tuoitre_duration(str(a.get("data-duration") or ""))
            if dur > 0 and (dur < min_duration_sec or dur > max_duration_sec):
                continue

            time_str = time_el.get_text(strip=True) if time_el else ""
            approx_dt = _parse_card_date_vn(time_str, mp4_url)
            if approx_dt is not None:
                day_diff = (now_vn.date() - approx_dt.date()).days
                if (only_today or max_age_days > 0) and day_diff > pre_filter_days:
                    continue

            full_url = href if href.startswith("http") else f"{TUOITRE_SITE_BASE}{href if href.startswith('/') else '/' + href}"
            thumb_url = str(a.get("data-thumb") or "").strip()
            if not thumb_url:
                img = a.select_one("img")
                if img:
                    thumb_url = str(img.get("data-src") or img.get("src") or "").strip()

            seen_ids.add(vid_raw)
            candidates.append(
                {
                    "vid_raw": vid_raw,
                    "title": title,
                    "category": category_name,
                    "feed_slug": feed_path.strip("/").replace(".htm", "").split("/")[-1],
                    "duration": dur,
                    "url": full_url,
                    "thumb": thumb_url,
                    "mp4_url": mp4_url,
                    "approx_dt": approx_dt,
                }
            )

    collected: list[dict[str, Any]] = []
    for cand in candidates:
        if len(collected) >= max_items:
            break
        detail = _fetch_detail_meta(cand["url"], session) if enrich_detail else {}
        pub_dt = _parse_iso_vn(str(detail.get("upload_date") or "")) or cand.get("approx_dt") or now_vn
        age_hours = max(0.0, (now_vn - pub_dt).total_seconds() / 3600.0)
        is_today = pub_dt.date() == now_vn.date()

        if max_hours > 0:
            within_window = age_hours <= max_hours
        elif only_today:
            within_window = is_today
        else:
            within_window = True
        if not within_window:
            continue

        dur = int(detail.get("duration") or cand["duration"] or 0)
        if dur > 0 and (dur < min_duration_sec or dur > max_duration_sec):
            continue

        mp4_url = str(detail.get("mp4_url") or cand["mp4_url"] or "").strip()
        if not mp4_url:
            continue

        vid_raw = cand["vid_raw"]
        collected.append(
            {
                "source_portal": "tuoitre_video",
                "source_label": "Tuổi Trẻ Video",
                "vid": f"ttv_{vid_raw}",
                "aid": f"ttv_{vid_raw}",
                "video_id": f"ttv_{vid_raw}",
                "title": str(detail.get("title") or cand["title"]).strip(),
                "description": str(detail.get("description") or "").strip(),
                "category": cand["category"],
                "feed_slug": cand["feed_slug"],
                "vcate": "tuoitre_video",
                "duration": dur,
                "time_post": _format_relative_vn(age_hours),
                "published_at": pub_dt.isoformat(),
                "age_hours": round(age_hours, 2),
                "is_today": is_today,
                "author": "Tuổi Trẻ TV",
                "url": cand["url"],
                "thumb": str(detail.get("thumb") or cand["thumb"] or "").strip(),
                "mp4_url": mp4_url,
                "hd_m3u8": "",
                "master_m3u8": "",
                "referer": "https://tuoitre.vn/",
            }
        )

    collected.sort(key=lambda x: (x.get("age_hours") is None, x.get("age_hours") or 999.0))
    return collected
