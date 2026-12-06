"""Auto-Knowledge Harvester — URL, Specialized RSS, YouTube Subtitles & Google Trends VN.

Tự động thu thập tri thức chuyên ngành và bối cảnh xu hướng cho từng kênh:
1. Học tức thì từ 1 URL bất kỳ (bài phân tích chuyên sâu, văn bản pháp luật, link YouTube/Shorts lấy phụ đề).
2. Quản lý nguồn RSS chuyên ngành + Google Trends Việt Nam cho từng kênh (có bộ nguồn uy tín mặc định cho cả 6 kênh).
3. Chống học trùng URL (`harvested_urls`), lọc lệch chủ đề kênh, giới hạn sản lượng thẻ/ngày chống loãng kho.
4. Tự động chưng cất text sạch sang `KnowledgeVault` (Gemini + fallback offline).
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import sqlite3
import statistics
import tempfile
import threading
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from bs4 import BeautifulSoup

from shared.core.learning.knowledge_vault import (
    DEFAULT_KNOWLEDGE_DB_PATH,
    GLOBAL_CHANNEL_ID,
    KnowledgeVault,
    _clean_channel_id,
    _utc_now,
    detect_topic_domains,
)


VALID_SOURCE_TYPES = ("rss", "google_trends", "url", "youtube", "tiktok_channel", "tiktok_video")
VALID_CHANNEL_TYPES = (
    "news_media",
    "publisher_rss",
    "trend_feed",
    "competitor_news",
    "finance_analysis",
    "beauty_health",
    "auto_review",
    "sports_commentary",
    "entertainment_news",
    "creator_commentary",
)
VALID_LIST_STATUSES = ("allowed", "excluded")
DEFAULT_ALLOWED_COUNTRIES = ("VN",)
DEFAULT_ALLOWED_LANGUAGES = ("vi",)

CHANNEL_TOPIC_CONFIG: dict[str, dict[str, Any]] = {
    "Adsupnews": {
        "default_topic": "thoi_su_doi_song",
        "allowed_domains": {
            "weather", "traffic_law", "automotive", "finance", "real_estate",
            "beauty_health", "tech_ai", "sports", "showbiz",
        },
        "disallowed_domains": {"cooking", "gaming"},
    },
    "taichinh24444h": {
        "default_topic": "tai_chinh_kinh_doanh",
        "allowed_domains": {"finance", "real_estate", "tech_ai"},
        "disallowed_domains": {"cooking", "gaming", "showbiz", "sports", "beauty_health", "weather"},
    },
    "tintucthammy24h": {
        "default_topic": "tham_my_suc_khoe",
        "allowed_domains": {"beauty_health"},
        "disallowed_domains": {"cooking", "gaming", "sports", "automotive", "traffic_law", "finance", "real_estate"},
    },
    "gbn.car.24h": {
        "default_topic": "oto_xe_may",
        "allowed_domains": {"automotive", "traffic_law", "tech_ai"},
        "disallowed_domains": {"cooking", "gaming", "showbiz", "beauty_health", "sports"},
    },
    "adsup_sport": {
        "default_topic": "the_thao_bong_da",
        "allowed_domains": {"sports"},
        "disallowed_domains": {"cooking", "gaming", "finance", "real_estate", "beauty_health", "automotive"},
    },
    "showbiz124h": {
        "default_topic": "giai_tri_showbiz",
        "allowed_domains": {"showbiz"},
        "disallowed_domains": {"cooking", "gaming", "finance", "real_estate", "automotive", "weather"},
    },
    "_global": {
        "default_topic": "tin_tuc_viet_nam",
        "allowed_domains": {
            "weather", "traffic_law", "automotive", "finance", "real_estate",
            "beauty_health", "tech_ai", "sports", "showbiz",
        },
        "disallowed_domains": {"cooking", "gaming"},
    },
}

_TOPIC_ALIAS_TO_DOMAIN: dict[str, str] = {
    "thoi_su": "traffic_law",
    "thoi_su_doi_song": "traffic_law",
    "thoi_tiet": "weather",
    "tai_chinh": "finance",
    "tai_chinh_kinh_doanh": "finance",
    "kinh_doanh": "finance",
    "chung_khoan": "finance",
    "bat_dong_san": "real_estate",
    "tham_my": "beauty_health",
    "tham_my_suc_khoe": "beauty_health",
    "suc_khoe": "beauty_health",
    "oto": "automotive",
    "oto_xe_may": "automotive",
    "xe_co": "automotive",
    "the_thao": "sports",
    "the_thao_bong_da": "sports",
    "bong_da": "sports",
    "giai_tri": "showbiz",
    "giai_tri_showbiz": "showbiz",
    "showbiz": "showbiz",
    "cong_nghe": "tech_ai",
    "nau_an": "cooking",
    "am_thuc": "cooking",
    "cooking": "cooking",
    "game": "gaming",
    "gaming": "gaming",
    "esports": "gaming",
}

_FOREIGN_HOST_COUNTRY: dict[str, str] = {
    "nytimes.com": "US",
    "cnn.com": "US",
    "foxnews.com": "US",
    "cnbc.com": "US",
    "wsj.com": "US",
    "espn.com": "US",
    "bloomberg.com": "US",
    "bbc.com": "GB",
    "bbc.co.uk": "GB",
    "theguardian.com": "GB",
    "reuters.com": "US",
    "nhk.or.jp": "JP",
    "koreaherald.com": "KR",
    "bangkokpost.com": "TH",
    "scmp.com": "HK",
    "xinhuanet.com": "CN",
    "douyin.com": "CN",
}

_FOREIGN_TLD_COUNTRY: dict[str, str] = {
    ".cn": "CN",
    ".jp": "JP",
    ".kr": "KR",
    ".th": "TH",
    ".id": "ID",
    ".my": "MY",
    ".sg": "SG",
    ".ru": "RU",
    ".uk": "GB",
    ".de": "DE",
    ".fr": "FR",
    ".es": "ES",
    ".br": "BR",
    ".in": "IN",
    ".ph": "PH",
}

_VN_DIACRITIC_RE = re.compile(
    r"[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]",
    re.IGNORECASE,
)
_EN_STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "your", "have",
    "are", "was", "were", "will", "would", "about", "what", "how", "why",
    "today", "market", "breaking", "news", "watch", "into", "more", "best",
    "here", "just", "they", "their", "been", "could", "should", "after",
    "before", "because", "people", "world", "american", "dollar", "stocks",
}
_VI_COMMON_WORDS = {
    "của", "không", "người", "những", "trong", "được", "việt", "với", "này",
    "khi", "các", "một", "cho", "vào", "nhưng", "đã", "đang", "từ", "trên",
    "bạn", "cách", "làm", "giá", "tin", "mới", "tại", "sau", "trước", "nếu",
    "nhiều", "hơn", "nhất", "khiến", "bất", "ngờ", "giây", "đầu", "kênh",
}
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL = 15
_HARVEST_LOCK = threading.RLock()


DEFAULT_KNOWLEDGE_SOURCES: tuple[dict[str, Any], ...] = (
    # Adsupnews — Thời sự, đời sống, pháp luật + Google Trends VN
    {
        "channel_id": "Adsupnews",
        "source_type": "google_trends",
        "label": "Google Trends Việt Nam (Xu hướng 24h)",
        "url": "https://trends.google.com/trending/rss?geo=VN",
        "max_items_per_run": 1,
        "country": "VN",
        "language": "vi",
        "topic": "thoi_su_doi_song",
        "channel_type": "trend_feed",
        "priority": 5,
    },
    {
        "channel_id": "Adsupnews",
        "source_type": "rss",
        "label": "VnExpress — Thời sự",
        "url": "https://vnexpress.net/rss/thoi-su.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "thoi_su_doi_song",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "Adsupnews",
        "source_type": "rss",
        "label": "Tuổi Trẻ — Pháp luật",
        "url": "https://tuoitre.vn/rss/phap-luat.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "thoi_su_doi_song",
        "channel_type": "publisher_rss",
        "priority": 4,
    },
    # taichinh24444h — Tài chính, vàng, chứng khoán, ngân hàng
    {
        "channel_id": "taichinh24444h",
        "source_type": "rss",
        "label": "VnExpress — Kinh doanh",
        "url": "https://vnexpress.net/rss/kinh-doanh.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "tai_chinh_kinh_doanh",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "taichinh24444h",
        "source_type": "rss",
        "label": "CafeF — Tài chính Ngân hàng",
        "url": "https://cafef.vn/tai-chinh-ngan-hang.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "tai_chinh_kinh_doanh",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "taichinh24444h",
        "source_type": "rss",
        "label": "CafeF — Thị trường chứng khoán",
        "url": "https://cafef.vn/thi-truong-chung-khoan.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "tai_chinh_kinh_doanh",
        "channel_type": "publisher_rss",
        "priority": 4,
    },
    # tintucthammy24h — Thẩm mỹ, da liễu, sức khỏe
    {
        "channel_id": "tintucthammy24h",
        "source_type": "rss",
        "label": "VnExpress — Sức khỏe",
        "url": "https://vnexpress.net/rss/suc-khoe.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "tham_my_suc_khoe",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "tintucthammy24h",
        "source_type": "rss",
        "label": "Dân Trí — Sức khỏe",
        "url": "https://dantri.com.vn/rss/suc-khoe.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "tham_my_suc_khoe",
        "channel_type": "publisher_rss",
        "priority": 4,
    },
    # gbn.car.24h — Ô tô, xe điện, xe máy
    {
        "channel_id": "gbn.car.24h",
        "source_type": "rss",
        "label": "VnExpress — Ô tô Xe máy",
        "url": "https://vnexpress.net/rss/oto-xe-may.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "oto_xe_may",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "gbn.car.24h",
        "source_type": "rss",
        "label": "Dân Trí — Ô tô Xe máy",
        "url": "https://dantri.com.vn/rss/o-to-xe-may.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "oto_xe_may",
        "channel_type": "publisher_rss",
        "priority": 4,
    },
    # adsup_sport — Thể thao, bóng đá
    {
        "channel_id": "adsup_sport",
        "source_type": "rss",
        "label": "VnExpress — Thể thao",
        "url": "https://vnexpress.net/rss/the-thao.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "the_thao_bong_da",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "adsup_sport",
        "source_type": "rss",
        "label": "Dân Trí — Thể thao",
        "url": "https://dantri.com.vn/rss/the-thao.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "the_thao_bong_da",
        "channel_type": "publisher_rss",
        "priority": 4,
    },
    # showbiz124h — Giải trí, nghệ sĩ
    {
        "channel_id": "showbiz124h",
        "source_type": "rss",
        "label": "VnExpress — Giải trí",
        "url": "https://vnexpress.net/rss/giai-tri.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "giai_tri_showbiz",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "showbiz124h",
        "source_type": "rss",
        "label": "Dân Trí — Giải trí",
        "url": "https://dantri.com.vn/rss/giai-tri.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "giai_tri_showbiz",
        "channel_type": "publisher_rss",
        "priority": 4,
    },
)


def _canonicalize_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    # Cho phép dán nhanh @theanh28entertainment hoặc @beatvn -> chuẩn hóa thành link kênh TikTok
    if re.fullmatch(r"@[A-Za-z0-9._-]{2,60}", raw):
        raw = f"https://www.tiktok.com/{raw}"
    parsed = urllib.parse.urlsplit(raw)
    if not parsed.scheme:
        raw = f"https://{raw}"
        parsed = urllib.parse.urlsplit(raw)
    # Strip tracking query params like utm_*, fbclid, TikTok share params
    q_pairs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith("utm_")
        and k.lower() not in {"fbclid", "gclid", "ref", "is_from_webapp", "sender_device", "lang"}
    ]
    clean_query = urllib.parse.urlencode(q_pairs)
    clean_path = parsed.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit(
        (parsed.scheme.lower(), parsed.netloc.lower(), clean_path, clean_query, "")
    )


def _url_hash(channel_id: str, url: str) -> str:
    key = f"{_clean_channel_id(channel_id).lower()}|{_canonicalize_url(url)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def is_youtube_url(url: str) -> bool:
    low = str(url or "").strip().lower()
    return any(
        host in low
        for host in (
            "youtube.com/watch",
            "youtube.com/shorts/",
            "youtu.be/",
            "m.youtube.com/watch",
            "youtube.com/live/",
        )
    )


def is_tiktok_video_url(url: str) -> bool:
    low = str(url or "").strip().lower()
    if any(host in low for host in ("vt.tiktok.com/", "vm.tiktok.com/")):
        return True
    return "tiktok.com/" in low and bool(re.search(r"/(?:video|photo)/\d+", low))


def is_tiktok_channel_url(url: str) -> bool:
    raw = str(url or "").strip()
    if re.fullmatch(r"@[A-Za-z0-9._-]{2,60}", raw):
        return True
    low = raw.lower()
    if is_tiktok_video_url(low):
        return False
    return "tiktok.com/@" in low


def is_tiktok_url(url: str) -> bool:
    return is_tiktok_video_url(url) or is_tiktok_channel_url(url)


def _extract_tiktok_handle(url: str) -> str:
    m = re.search(r"(?:tiktok\.com/)?@([A-Za-z0-9._-]+)", str(url or "").strip(), re.I)
    return m.group(1) if m else ""


def _parse_video_timestamp(raw: Any) -> datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, (int, float)):
        val = float(raw)
        if not math.isfinite(val) or val <= 0:
            return None
        if val > 1e12:  # milliseconds
            val /= 1000.0
        try:
            return datetime.fromtimestamp(val, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(raw).strip()
    if not text:
        return None
    if text.isdigit():
        return _parse_video_timestamp(int(text))
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def compute_relative_viral_score(
    item: Mapping[str, Any],
    *,
    channel_median_views: float | None = None,
    channel_posts: list[Mapping[str, Any]] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute channel-relative viral_score normalized by channel median, age, and engagement (P3 #15).

    Ensures a 100k-view breakout on a small channel (median 10k -> 10x) outranks a 1M-view
    routine video on a mega channel (median 1M -> 1x), adjusted for recency velocity and
    share/save/comment engagement rate.
    """
    views = max(0.0, float(item.get("view_count") or item.get("play_count") or item.get("views") or 0.0))
    likes = max(0.0, float(item.get("like_count") or item.get("digg_count") or item.get("likes") or 0.0))
    comments = max(0.0, float(item.get("comment_count") or item.get("comments") or 0.0))
    shares = max(0.0, float(item.get("share_count") or item.get("shares") or 0.0))
    saves = max(0.0, float(item.get("save_count") or item.get("collect_count") or item.get("saves") or 0.0))
    duration = max(0.0, float(item.get("duration") or 0.0))

    # 1) Channel baseline median views (floor at 100 to prevent divide-by-zero noise)
    median_views: float
    if channel_median_views is not None and float(channel_median_views) > 0:
        median_views = max(100.0, float(channel_median_views))
    elif channel_posts:
        post_views = [
            float(p.get("view_count") or p.get("play_count") or p.get("views") or 0.0)
            for p in channel_posts
            if float(p.get("view_count") or p.get("play_count") or p.get("views") or 0.0) > 0
        ]
        median_views = max(100.0, float(statistics.median(post_views))) if post_views else max(100.0, views)
    else:
        median_views = max(100.0, views)

    relative_view_ratio = views / median_views if views > 0 else 0.0
    # Full reliability (1.0) once views >= 10,000; smoothly damps tiny <10k noise without favoring mega channels
    scale_reliability = min(1.0, math.log10(max(10.0, views)) / 4.0) if views > 0 else 0.0

    # 2) Engagement rate adjustment (shares & saves weighted highest)
    weighted_eng = likes * 1.0 + comments * 3.0 + shares * 5.0 + saves * 4.0
    engagement_rate = min(0.50, weighted_eng / views) if views > 0 else 0.0
    engagement_multiplier = 0.75 + min(1.50, (engagement_rate / 0.06) * 0.45)

    # 3) Video age adjustment (faster velocity on fresher videos scores higher than stale totals)
    current_dt = now or datetime.now(timezone.utc)
    if current_dt.tzinfo is None:
        current_dt = current_dt.replace(tzinfo=timezone.utc)
    pub_dt = _parse_video_timestamp(
        item.get("timestamp") or item.get("create_time") or item.get("published_at")
    )
    age_hours: float | None = None
    age_multiplier = 1.0
    if pub_dt is not None:
        age_hours = max(1.0, (current_dt - pub_dt).total_seconds() / 3600.0)
        ref_hours = 48.0
        if age_hours < ref_hours:
            age_multiplier = min(1.60, (ref_hours / age_hours) ** 0.25)
        else:
            age_multiplier = max(0.55, 1.0 / (1.0 + math.log2(age_hours / ref_hours) * 0.18))

    # 4) Mild editorial newsroom duration preference (12s..180s)
    duration_factor = 1.10 if 12.0 <= duration <= 180.0 else 1.0

    viral_score = round(
        relative_view_ratio * scale_reliability * engagement_multiplier * age_multiplier * duration_factor,
        4,
    )
    return {
        "viral_score": viral_score,
        "views": int(views),
        "channel_median_views": round(median_views, 2),
        "relative_view_ratio": round(relative_view_ratio, 4),
        "engagement_rate": round(engagement_rate, 5),
        "engagement_multiplier": round(engagement_multiplier, 4),
        "age_hours": round(age_hours, 2) if age_hours is not None else None,
        "age_multiplier": round(age_multiplier, 4),
    }


def rank_competitor_videos(
    posts: list[Mapping[str, Any]],
    *,
    channel_median_views: float | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Rank competitor posts by channel-relative viral_score descending (P3 #15)."""
    items = [dict(p) for p in posts if isinstance(p, Mapping)]
    if not items:
        return []
    if channel_median_views is None:
        pos_views = [
            float(p.get("view_count") or p.get("play_count") or p.get("views") or 0.0)
            for p in items
            if float(p.get("view_count") or p.get("play_count") or p.get("views") or 0.0) > 0
        ]
        computed_median = float(statistics.median(pos_views)) if pos_views else None
    else:
        computed_median = float(channel_median_views)

    scored: list[dict[str, Any]] = []
    for item in items:
        metrics = compute_relative_viral_score(
            item,
            channel_median_views=computed_median,
            now=now,
        )
        enriched = dict(item)
        enriched["viral_score"] = metrics["viral_score"]
        enriched["viral_metrics"] = metrics
        scored.append(enriched)
    scored.sort(key=lambda x: (float(x.get("viral_score") or 0.0), int(x.get("view_count") or 0)), reverse=True)
    return scored


def _viral_engagement_score(
    item: Mapping[str, Any],
    *,
    channel_median_views: float | None = None,
    now: datetime | None = None,
) -> float:
    """Backward-compatible helper returning channel-relative viral_score (P3 #15)."""
    return float(
        compute_relative_viral_score(
            item,
            channel_median_views=channel_median_views,
            now=now,
        )["viral_score"]
    )


def fetch_tiktok_channel_top_videos(channel_url: str, *, scan_limit: int = 15) -> list[dict[str, Any]]:
    """Quét danh sách video gần đây của kênh đối thủ TikTok (qua RapidAPI) và xếp hạng theo viral_score tương đối."""
    from shared.services.tiktok_rapidapi import get_user_posts

    clean_url = _canonicalize_url(channel_url)
    posts = get_user_posts(clean_url, limit=max(5, min(30, int(scan_limit))))
    if not posts:
        return []
    return rank_competitor_videos(posts)


# ------------------------------------------------------------------
# P3 #16: Competitor Market, Language, Country & Industry Filtering
# ------------------------------------------------------------------
def _parse_str_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return list(dict.fromkeys(str(x).strip().lower() for x in parsed if str(x).strip()))
            except Exception:
                pass
        return list(dict.fromkeys(p.strip().lower() for p in re.split(r"[,;\n]+", stripped) if p.strip()))
    if isinstance(raw, (list, tuple, set)):
        return list(dict.fromkeys(str(x).strip().lower() for x in raw if str(x).strip()))
    return []


def detect_text_language(text: str) -> str:
    """Deterministic lightweight language detector focusing on Vietnamese vs non-Vietnamese content."""
    clean = re.sub(r"https?://\S+|@\S+|#\S+", " ", str(text or ""))
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return "unknown"

    # Non-Latin script detection first
    non_space = re.sub(r"\s+", "", clean)
    total_chars = max(1, len(non_space))
    cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", non_space))
    kana_cnt = len(re.findall(r"[\u3040-\u30ff]", non_space))
    hangul_cnt = len(re.findall(r"[\uac00-\ud7af]", non_space))
    thai_cnt = len(re.findall(r"[\u0e00-\u0e7f]", non_space))
    cyrillic_cnt = len(re.findall(r"[\u0400-\u04ff]", non_space))
    arabic_cnt = len(re.findall(r"[\u0600-\u06ff]", non_space))

    if kana_cnt >= 3:
        return "ja"
    if cjk_cnt / total_chars >= 0.12 or cjk_cnt >= 4:
        return "zh"
    if hangul_cnt / total_chars >= 0.12 or hangul_cnt >= 4:
        return "ko"
    if thai_cnt / total_chars >= 0.12 or thai_cnt >= 4:
        return "th"
    if cyrillic_cnt / total_chars >= 0.12 or cyrillic_cnt >= 4:
        return "ru"
    if arabic_cnt / total_chars >= 0.12 or arabic_cnt >= 4:
        return "ar"

    words = re.findall(r"[0-9a-zA-ZÀ-ỹ]+", clean.lower())
    alpha_words = [w for w in words if any(ch.isalpha() for ch in w)]
    if len(alpha_words) < 4:
        return "vi" if _VN_DIACRITIC_RE.search(clean) else "unknown"

    vn_diacritics = len(_VN_DIACRITIC_RE.findall(clean))
    vn_word_hits = sum(1 for w in alpha_words if w in _VI_COMMON_WORDS)
    en_word_hits = sum(1 for w in alpha_words if w in _EN_STOPWORDS)

    if vn_diacritics / total_chars >= 0.015 or (vn_diacritics >= 2 and vn_word_hits >= 1) or vn_word_hits >= 3:
        return "vi"
    if en_word_hits >= 3 or (len(alpha_words) >= 6 and en_word_hits >= 2 and en_word_hits / len(alpha_words) >= 0.18):
        return "en"
    if vn_diacritics == 0 and len(alpha_words) >= 10:
        return "other"
    return "unknown"


def _infer_url_country(url: str) -> str:
    host = urllib.parse.urlsplit(str(url or "").strip()).netloc.lower().removeprefix("www.")
    if not host:
        return ""
    if host.endswith(".vn"):
        return "VN"
    if host in _FOREIGN_HOST_COUNTRY:
        return _FOREIGN_HOST_COUNTRY[host]
    for domain, country in _FOREIGN_HOST_COUNTRY.items():
        if host.endswith(f".{domain}"):
            return country
    for tld, country in _FOREIGN_TLD_COUNTRY.items():
        if host.endswith(tld):
            return country
    return ""


def evaluate_competitor_market_fit(
    *,
    channel_id: str,
    url: str = "",
    title: str = "",
    text: str = "",
    source_meta: Mapping[str, Any] | None = None,
    candidate_meta: Mapping[str, Any] | None = None,
    allowed_countries: tuple[str, ...] = DEFAULT_ALLOWED_COUNTRIES,
    allowed_languages: tuple[str, ...] = DEFAULT_ALLOWED_LANGUAGES,
    check_topic: bool = True,
) -> dict[str, Any]:
    """Enforce P3 #16: filter competitor/source by country, language, topic, allowlist/blocklist.

    Blocks non-Vietnam market content, non-Vietnamese language, excluded/blocklisted sources,
    and off-industry content from entering the Knowledge Vault automatically.
    """
    cid = _clean_channel_id(channel_id)
    src = dict(source_meta) if isinstance(source_meta, Mapping) else {}
    cand = dict(candidate_meta) if isinstance(candidate_meta, Mapping) else {}
    clean_url = str(url or src.get("url") or "").strip()
    handle = str(cand.get("username") or _extract_tiktok_handle(clean_url) or "").strip().lower()
    host = urllib.parse.urlsplit(clean_url).netloc.lower().removeprefix("www.")
    combined_surface = f"{clean_url} @{handle} {title} {text[:1500]}".lower()

    allowed_c = {str(c).strip().upper() for c in allowed_countries if str(c).strip()}
    allowed_l = {str(l).strip().lower() for l in allowed_languages if str(l).strip()}

    # 1) Explicit excluded list_status or blocklist
    list_status = str(src.get("list_status") or "allowed").strip().lower()
    if list_status == "excluded":
        return {
            "passed": False,
            "reason": "excluded_competitor",
            "detail": "Nguồn/đối thủ đang nằm trong danh sách loại trừ (list_status=excluded).",
            "detected_country": str(src.get("country") or "VN").upper(),
            "detected_language": str(src.get("language") or "vi").lower(),
            "detected_domains": [],
        }

    blocklist = _parse_str_list(src.get("blocklist") or src.get("blocklist_json"))
    for blocked in blocklist:
        clean_b = blocked.lstrip("@")
        if not clean_b:
            continue
        if clean_b == handle or clean_b in host or clean_b in combined_surface:
            return {
                "passed": False,
                "reason": "blocked_by_blocklist",
                "detail": f"Nội dung/đối thủ khớp danh sách loại trừ ('{blocked}').",
                "detected_country": str(src.get("country") or "").upper(),
                "detected_language": str(src.get("language") or "").lower(),
                "detected_domains": [],
            }

    allowlist = _parse_str_list(src.get("allowlist") or src.get("allowlist_json"))
    if allowlist:
        matched_allow = any(
            (a.lstrip("@") == handle) or (a.lstrip("@") in host) or (a.lstrip("@") in combined_surface)
            for a in allowlist
            if a.lstrip("@")
        )
        if not matched_allow:
            return {
                "passed": False,
                "reason": "not_in_allowlist",
                "detail": f"Nội dung/đối thủ không nằm trong danh sách cho phép ({', '.join(allowlist[:5])}).",
                "detected_country": str(src.get("country") or "").upper(),
                "detected_language": str(src.get("language") or "").lower(),
                "detected_domains": [],
            }

    # 2) Country / market gate (Vietnam only by default)
    src_country = str(src.get("country") or "").strip().upper()
    cand_country = str(cand.get("region") or cand.get("country") or "").strip().upper()
    url_country = _infer_url_country(clean_url)
    detected_country = cand_country or src_country or url_country or "VN"
    for c_val in (src_country, cand_country, url_country):
        if c_val and c_val not in allowed_c:
            return {
                "passed": False,
                "reason": "outside_vietnam_market",
                "detail": f"Nội dung ngoài thị trường cho phép ({c_val} ∉ {sorted(allowed_c)}).",
                "detected_country": c_val,
                "detected_language": str(src.get("language") or "").lower(),
                "detected_domains": [],
            }

    # 3) Language gate (Vietnamese only by default)
    src_lang = str(src.get("language") or "").strip().lower()
    cand_lang = str(cand.get("language") or "").strip().lower()
    text_sample = f"{title} {text[:1200]}".strip()
    inferred_lang = detect_text_language(text_sample) if text_sample else ""
    detected_language = inferred_lang if inferred_lang and inferred_lang != "unknown" else (cand_lang or src_lang or "vi")
    for l_val in (src_lang, cand_lang):
        if l_val and l_val not in allowed_l:
            return {
                "passed": False,
                "reason": "non_vietnamese_language",
                "detail": f"Ngôn ngữ nguồn/đối thủ không thuộc danh sách cho phép ({l_val} ∉ {sorted(allowed_l)}).",
                "detected_country": detected_country,
                "detected_language": l_val,
                "detected_domains": [],
            }
    if inferred_lang and inferred_lang != "unknown" and inferred_lang not in allowed_l:
        return {
            "passed": False,
            "reason": "non_vietnamese_language",
            "detail": f"Phát hiện ngôn ngữ ngoài tiếng Việt ('{inferred_lang}') trong nội dung.",
            "detected_country": detected_country,
            "detected_language": inferred_lang,
            "detected_domains": [],
        }

    # 4) Topic / Industry fit gate
    detected_domains = sorted(detect_topic_domains(text_sample)) if text_sample else []
    if check_topic:
        ch_cfg = CHANNEL_TOPIC_CONFIG.get(cid) or CHANNEL_TOPIC_CONFIG.get("_global", {})
        allowed_domains = set(ch_cfg.get("allowed_domains") or set())
        disallowed_domains = set(ch_cfg.get("disallowed_domains") or set())

        # Check explicit source topic declaration against channel industry
        src_topic = str(src.get("topic") or "").strip().lower()
        src_topic_domain = _TOPIC_ALIAS_TO_DOMAIN.get(src_topic, "")
        if src_topic_domain and disallowed_domains and src_topic_domain in disallowed_domains:
            return {
                "passed": False,
                "reason": "off_topic_industry",
                "detail": f"Chủ đề nguồn '{src_topic}' ({src_topic_domain}) lệch ngành với kênh {cid}.",
                "detected_country": detected_country,
                "detected_language": detected_language,
                "detected_domains": detected_domains,
            }

        if detected_domains and allowed_domains:
            det_set = set(detected_domains)
            if not (det_set & allowed_domains) and (det_set & disallowed_domains):
                return {
                    "passed": False,
                    "reason": "off_topic_industry",
                    "detail": f"Nội dung thuộc lĩnh vực {detected_domains}, lệch ngành với kênh {cid}.",
                    "detected_country": detected_country,
                    "detected_language": detected_language,
                    "detected_domains": detected_domains,
                }

        if text_sample and cid not in {GLOBAL_CHANNEL_ID, "Adsupnews"}:
            if not _is_on_topic_for_channel(cid, title, text[:700]):
                return {
                    "passed": False,
                    "reason": "off_topic_industry",
                    "detail": f"Nội dung bị bộ định tuyến ngành đánh dấu lệch chủ đề kênh {cid}.",
                    "detected_country": detected_country,
                    "detected_language": detected_language,
                    "detected_domains": detected_domains,
                }

    return {
        "passed": True,
        "reason": "ok",
        "detail": "Đạt tiêu chuẩn thị trường Việt Nam & đúng ngành kênh.",
        "detected_country": detected_country,
        "detected_language": detected_language,
        "detected_domains": detected_domains,
    }


def _download_binary_limited(url: str, dest_path: Path, *, max_bytes: int = 35 * 1024 * 1024, timeout: float = 25.0) -> None:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Referer": "https://www.tiktok.com/",
        },
    )
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("Video đối thủ quá lớn (>35MB), bỏ qua để tối ưu tốc độ.")
            out.write(chunk)


def extract_tiktok_video_knowledge_text(
    video_url: str,
    *,
    candidate_meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Tải ngắn video TikTok đối thủ (qua RapidAPI / yt-dlp) → tách lời thoại Whisper → dựng bản phân tích cho Gemini."""
    from shared.modules.whisper_transcriber import extract_transcript_from_media
    from shared.services.tiktok_rapidapi import get_video_info

    clean_url = _canonicalize_url(video_url)
    meta: dict[str, Any] = dict(candidate_meta) if isinstance(candidate_meta, Mapping) else {}
    play_url = str(meta.get("rapid_play_url") or meta.get("play") or "").strip()

    if not play_url or not meta.get("title"):
        info = get_video_info(clean_url) or {}
        if isinstance(info, Mapping):
            play_url = play_url or str(info.get("play") or info.get("hdplay") or "").strip()
            meta.setdefault("title", info.get("title") or info.get("desc") or "")
            meta.setdefault("view_count", info.get("play_count") or 0)
            meta.setdefault("like_count", info.get("digg_count") or 0)
            meta.setdefault("comment_count", info.get("comment_count") or 0)
            meta.setdefault("share_count", info.get("share_count") or 0)
            meta.setdefault("duration", info.get("duration") or 0)
            author = info.get("author") if isinstance(info.get("author"), Mapping) else {}
            if author.get("unique_id"):
                meta.setdefault("username", str(author["unique_id"]).lstrip("@"))

    # Fallback sang yt-dlp nếu RapidAPI không trả được link tải trực tiếp (VD: link rút gọn vt.tiktok.com)
    if not play_url:
        try:
            import yt_dlp

            opts = {"skip_download": True, "quiet": True, "no_warnings": True, "socket_timeout": 15}
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl_info = ydl.extract_info(clean_url, download=False) or {}
            play_url = str(ydl_info.get("url") or "").strip()
            meta.setdefault("title", ydl_info.get("description") or ydl_info.get("title") or "")
            meta.setdefault("view_count", ydl_info.get("view_count") or 0)
            meta.setdefault("like_count", ydl_info.get("like_count") or 0)
            meta.setdefault("comment_count", ydl_info.get("comment_count") or 0)
            meta.setdefault("duration", ydl_info.get("duration") or 0)
            if ydl_info.get("uploader"):
                meta.setdefault("username", str(ydl_info["uploader"]).lstrip("@"))
        except Exception:
            pass

    handle = str(meta.get("username") or _extract_tiktok_handle(clean_url) or "tiktok_competitor")
    caption = re.sub(r"\s+", " ", str(meta.get("title") or meta.get("caption") or "")).strip()
    views = int(meta.get("view_count") or 0)
    likes = int(meta.get("like_count") or 0)
    comments = int(meta.get("comment_count") or 0)
    duration = int(meta.get("duration") or 0)

    transcript = ""
    if play_url:
        with tempfile.TemporaryDirectory(prefix="tk_learn_") as tmp_dir:
            tmp_mp4 = Path(tmp_dir) / "source.mp4"
            try:
                _download_binary_limited(play_url, tmp_mp4)
                transcript = extract_transcript_from_media(
                    str(tmp_mp4),
                    model_name="base",
                    language="vi",
                )
            except Exception as exc:
                print(f"   ⚠️ Không tách được lời thoại video TikTok đối thủ ({clean_url}): {exc}")

    parts = [
        f"VIDEO TIKTOK VIRAL CỦA ĐỐI THỦ (@{handle}):",
        f"- Đường dẫn: {clean_url}",
        f"- Chỉ số tương tác: {views:,} views | {likes:,} likes | {comments:,} comments | thời lượng {duration}s",
    ]
    if caption:
        parts.append(f"- Caption / Hook hiển thị: {caption[:600]}")
    if transcript:
        parts.append(f"- Lời thoại đầy đủ (Transcript Whisper):\n{transcript[:6000]}")
    elif len(caption) < 40:
        raise ValueError(
            f"Không lấy được lời thoại hay nội dung đủ dài từ video TikTok {clean_url} "
            "(hãy kiểm tra lại RapidAPI key trong config/rapid_api.json)."
        )

    full_text = "\n".join(parts)[:8000]
    words = len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", full_text))
    return {
        "url": clean_url,
        "title": (caption[:120] or f"Video viral @{handle}"),
        "username": handle,
        "views": views,
        "likes": likes,
        "comments": comments,
        "has_transcript": bool(transcript),
        "text": full_text,
        "word_count": words,
    }


def _http_fetch_text(url: str, *, timeout: float = 15.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read()
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")


def extract_article_text_from_html(html_text: str, *, url: str = "") -> dict[str, Any]:
    """Extract clean article title + body text from raw HTML."""
    soup = BeautifulSoup(str(html_text or ""), "lxml")

    title = ""
    og_title = soup.find("meta", attrs={"property": "og:title"})
    if og_title and og_title.get("content"):
        title = str(og_title["content"]).strip()
    if not title:
        h1 = soup.find("h1")
        if h1:
            title = h1.get_text(" ", strip=True)
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)

    description = ""
    meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find(
        "meta", attrs={"property": "og:description"}
    )
    if meta_desc and meta_desc.get("content"):
        description = str(meta_desc["content"]).strip()

    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg"]):
        tag.decompose()

    # Prefer well-known Vietnamese newsroom containers first
    container = None
    for selector in (
        "article.fck_detail",
        "div.singular-content",
        "div.detail-content",
        "div.detail__content",
        "div.article-body",
        "article",
        "main",
    ):
        found = soup.select_one(selector)
        if found and len(found.get_text(" ", strip=True)) >= 200:
            container = found
            break
    root = container or soup.body or soup

    paragraphs: list[str] = []
    seen: set[str] = set()
    for p in root.find_all(["p", "h2", "h3", "li"]):
        txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
        if len(txt) < 25:
            continue
        low = txt.lower()
        if any(
            junk in low
            for junk in (
                "đăng nhập để bình luận",
                "xem thêm:",
                "theo dõi chúng tôi",
                "bản quyền thuộc về",
                "tòa soạn:",
            )
        ):
            continue
        if txt not in seen:
            seen.add(txt)
            paragraphs.append(txt)

    body = "\n".join(paragraphs[:40])
    if len(body) < 120:
        body = re.sub(r"\s+", " ", root.get_text(" ", strip=True)).strip()[:5000]

    combined_parts = [p for p in (title, description, body) if p]
    full_text = "\n\n".join(combined_parts)[:8000]
    words = len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", full_text))
    return {
        "url": url,
        "title": title[:200],
        "description": description[:400],
        "text": full_text,
        "word_count": words,
    }


def _strip_vtt_and_json3_subtitles(raw_sub: str) -> str:
    """Clean WebVTT / SRT / YouTube JSON3 subtitle payload into readable prose."""
    text = str(raw_sub or "").strip()
    if not text:
        return ""
    if text.startswith("{"):
        try:
            data = json.loads(text)
            segs: list[str] = []
            for ev in data.get("events") or []:
                for seg in ev.get("segs") or []:
                    utf8 = str(seg.get("utf8") or "").strip()
                    if utf8 and utf8 != "\n":
                        segs.append(utf8)
            return re.sub(r"\s+", " ", " ".join(segs)).strip()
        except Exception:
            pass

    lines: list[str] = []
    prev = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if re.match(r"^\d+$", line):
            continue
        if "-->" in line:
            continue
        cleaned = re.sub(r"<[^>]+>", "", line)
        cleaned = html.unescape(cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned or cleaned == prev:
            continue
        lines.append(cleaned)
        prev = cleaned
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def extract_youtube_knowledge_text(
    url: str,
    *,
    fetch_fn: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Extract title + Vietnamese/English subtitles (or description fallback) from a YouTube URL."""
    import yt_dlp

    fetcher = fetch_fn or _http_fetch_text
    opts = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["vi", "en"],
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 15,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}

    title = str(info.get("title") or "").strip()
    uploader = str(info.get("uploader") or info.get("channel") or "").strip()
    description = str(info.get("description") or "").strip()[:1200]

    sub_text = ""
    for bucket in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        if not isinstance(bucket, Mapping):
            continue
        for lang in ("vi", "vi-VN", "en", "en-US"):
            tracks = bucket.get(lang)
            if not isinstance(tracks, list) or not tracks:
                continue
            # Prefer vtt or json3
            chosen = next(
                (t for t in tracks if isinstance(t, Mapping) and t.get("ext") in {"vtt", "json3"} and t.get("url")),
                next((t for t in tracks if isinstance(t, Mapping) and t.get("url")), None),
            )
            if chosen:
                try:
                    raw_sub = fetcher(str(chosen["url"]))
                    cleaned = _strip_vtt_and_json3_subtitles(raw_sub)
                    if len(cleaned) >= 40:
                        sub_text = cleaned
                        break
                except Exception:
                    continue
        if sub_text:
            break

    parts = [f"Video YouTube: {title}" if title else ""]
    if uploader:
        parts.append(f"Kênh: {uploader}")
    if sub_text:
        parts.append(f"Nội dung lời thoại:\n{sub_text[:6500]}")
    elif description:
        parts.append(f"Mô tả video:\n{description}")

    full_text = "\n\n".join(p for p in parts if p).strip()[:8000]
    words = len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", full_text))
    return {
        "url": url,
        "title": title[:200],
        "uploader": uploader,
        "has_subtitles": bool(sub_text),
        "text": full_text,
        "word_count": words,
    }


def _strip_html_tags(text: str) -> str:
    if not text:
        return ""
    unescaped = html.unescape(str(text))
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", cleaned).strip()


def parse_rss_feed(xml_text: str, *, is_google_trends: bool = False) -> list[dict[str, Any]]:
    """Parse RSS 2.0, Atom, and Google Trends VN RSS XML into normalized entries."""
    raw = str(xml_text or "").strip()
    if not raw:
        return []
    # Strip BOM or leading garbage before XML tag
    start = raw.find("<")
    if start > 0:
        raw = raw[start:]
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"RSS/XML không hợp lệ: {exc}") from exc

    def _local_name(tag: str) -> str:
        return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()

    items: list[dict[str, Any]] = []

    # RSS 2.0 (<rss><channel><item>...)
    rss_items = [el for el in root.iter() if _local_name(el.tag) == "item"]
    if rss_items:
        for item in rss_items:
            title = ""
            link = ""
            summary = ""
            pub_date = ""
            traffic = ""
            news_headlines: list[str] = []
            news_urls: list[str] = []
            for child in item:
                lname = _local_name(child.tag)
                ctext = (child.text or "").strip()
                if lname == "title" and not title:
                    title = _strip_html_tags(ctext)
                elif lname == "link" and not link:
                    link = ctext
                elif lname in {"description", "summary"} and not summary:
                    summary = _strip_html_tags(ctext)
                elif lname in {"pubdate", "published", "updated"} and not pub_date:
                    pub_date = ctext
                elif lname == "approx_traffic":
                    traffic = ctext
                elif lname == "news_item":
                    for sub in child:
                        slname = _local_name(sub.tag)
                        stext = (sub.text or "").strip()
                        if slname == "news_item_title" and stext:
                            news_headlines.append(_strip_html_tags(stext))
                        elif slname == "news_item_url" and stext:
                            news_urls.append(stext)

            if is_google_trends and not summary and news_headlines:
                summary = " | ".join(news_headlines[:3])
            resolved_url = news_urls[0] if (is_google_trends and news_urls and not link) else link
            if title or resolved_url:
                items.append(
                    {
                        "title": title[:220],
                        "url": resolved_url,
                        "summary": summary[:500],
                        "pub_date": pub_date,
                        "traffic": traffic,
                        "news_headlines": news_headlines[:3],
                    }
                )
        return items

    # Atom (<feed><entry>...)
    atom_entries = [el for el in root.iter() if _local_name(el.tag) == "entry"]
    for entry in atom_entries:
        title = ""
        link = ""
        summary = ""
        pub_date = ""
        for child in entry:
            lname = _local_name(child.tag)
            ctext = (child.text or "").strip()
            if lname == "title" and not title:
                title = _strip_html_tags(ctext)
            elif lname == "link" and not link:
                href = child.attrib.get("href", "").strip()
                if href:
                    link = href
            elif lname in {"summary", "content"} and not summary:
                summary = _strip_html_tags(ctext)
            elif lname in {"updated", "published"} and not pub_date:
                pub_date = ctext
        if title or link:
            items.append(
                {
                    "title": title[:220],
                    "url": link,
                    "summary": summary[:500],
                    "pub_date": pub_date,
                    "traffic": "",
                    "news_headlines": [],
                }
            )
    return items


def _is_on_topic_for_channel(channel_id: str, title: str, text_preview: str = "") -> bool:
    """Chặn bài báo RSS lệch ngành lọt vào Kho Tri Thức của kênh chuyên biệt."""
    cid = _clean_channel_id(channel_id)
    if not cid or cid == GLOBAL_CHANNEL_ID or cid.lower() == "adsupnews":
        return True
    try:
        from apps.creator_vnego.channel_router import route_vnego_video

        dec = route_vnego_video(
            title=str(title or "")[:240],
            transcript=str(text_preview or "")[:700],
            use_ai=False,
        )
        if dec.get("should_skip"):
            return False
        routed = _clean_channel_id(dec.get("channel_id")).lower()
        conf = float(dec.get("confidence", 0.0) or 0.0)
        if routed and routed != cid.lower() and conf >= 0.78:
            return False
    except Exception:
        return True
    return True


class KnowledgeHarvester:
    """Automated knowledge harvester backed by `knowledge_vault.db`."""

    def __init__(
        self,
        db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH,
        *,
        vault: KnowledgeVault | None = None,
        fetch_fn: Callable[[str], str] | None = None,
        youtube_extract_fn: Callable[[str], dict[str, Any]] | None = None,
        tiktok_posts_fn: Callable[[str, int], list[dict[str, Any]]] | None = None,
        tiktok_extract_fn: Callable[[str, Mapping[str, Any] | None], dict[str, Any]] | None = None,
        gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
    ):
        self.db_path = Path(db_path)
        self.vault = vault or KnowledgeVault(db_path=self.db_path)
        self._fetch_fn = fetch_fn or _http_fetch_text
        self._youtube_extract_fn = youtube_extract_fn or (
            lambda u: extract_youtube_knowledge_text(u, fetch_fn=self._fetch_fn)
        )
        self._tiktok_posts_fn = tiktok_posts_fn or (
            lambda u, lim: fetch_tiktok_channel_top_videos(u, scan_limit=lim)
        )
        self._tiktok_extract_fn = tiktok_extract_fn or (
            lambda u, meta=None: extract_tiktok_video_knowledge_text(u, candidate_meta=meta)
        )
        self._gemini_fn = gemini_fn
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _ensure_schema(self) -> None:
        with _HARVEST_LOCK, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    url TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    max_items_per_run INTEGER NOT NULL DEFAULT 2,
                    country TEXT NOT NULL DEFAULT 'VN',
                    language TEXT NOT NULL DEFAULT 'vi',
                    topic TEXT NOT NULL DEFAULT '',
                    channel_type TEXT NOT NULL DEFAULT 'news_media',
                    priority INTEGER NOT NULL DEFAULT 3,
                    allowlist_json TEXT NOT NULL DEFAULT '[]',
                    blocklist_json TEXT NOT NULL DEFAULT '[]',
                    list_status TEXT NOT NULL DEFAULT 'allowed',
                    last_harvested_at TEXT NOT NULL DEFAULT '',
                    last_status TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    total_entries_created INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(channel_id, url)
                );

                CREATE INDEX IF NOT EXISTS idx_ks_channel
                    ON knowledge_sources(channel_id, enabled);

                CREATE TABLE IF NOT EXISTS harvested_urls (
                    url_hash TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    source_id INTEGER,
                    entries_created INTEGER NOT NULL DEFAULT 0,
                    harvested_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_hu_channel_time
                    ON harvested_urls(channel_id, harvested_at DESC);
                """
            )
            # Safe schema migration for P3 #16 competitor/market columns
            ks_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(knowledge_sources)").fetchall()
            }
            ks_migrations: list[tuple[str, str]] = [
                ("country", "TEXT NOT NULL DEFAULT 'VN'"),
                ("language", "TEXT NOT NULL DEFAULT 'vi'"),
                ("topic", "TEXT NOT NULL DEFAULT ''"),
                ("channel_type", "TEXT NOT NULL DEFAULT 'news_media'"),
                ("priority", "INTEGER NOT NULL DEFAULT 3"),
                ("allowlist_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("blocklist_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("list_status", "TEXT NOT NULL DEFAULT 'allowed'"),
            ]
            for col_name, col_def in ks_migrations:
                if col_name not in ks_cols:
                    conn.execute(f"ALTER TABLE knowledge_sources ADD COLUMN {col_name} {col_def}")
            # Backfill default topic on legacy rows with empty topic
            for ch_id, cfg in CHANNEL_TOPIC_CONFIG.items():
                conn.execute(
                    "UPDATE knowledge_sources SET topic = ? WHERE channel_id = ? AND topic = ''",
                    (cfg["default_topic"], ch_id),
                )

    @staticmethod
    def _row_to_source(row: sqlite3.Row) -> dict[str, Any]:
        row_keys = set(row.keys())
        cid = str(row["channel_id"])
        default_topic = (CHANNEL_TOPIC_CONFIG.get(cid) or CHANNEL_TOPIC_CONFIG["_global"])["default_topic"]
        stype = str(row["source_type"])
        default_ch_type = (
            "publisher_rss"
            if stype == "rss"
            else "trend_feed"
            if stype == "google_trends"
            else "competitor_news"
            if stype in {"tiktok_channel", "tiktok_video", "youtube"}
            else "news_media"
        )
        return {
            "id": int(row["id"]),
            "channel_id": cid,
            "source_type": stype,
            "label": str(row["label"]),
            "url": str(row["url"]),
            "enabled": bool(row["enabled"]),
            "max_items_per_run": int(row["max_items_per_run"] or 2),
            # P3 #16 competitor & market metadata
            "country": str(row["country"] or "VN").upper() if "country" in row_keys else "VN",
            "language": str(row["language"] or "vi").lower() if "language" in row_keys else "vi",
            "topic": str(row["topic"] or default_topic) if "topic" in row_keys else default_topic,
            "channel_type": (
                str(row["channel_type"] or default_ch_type)
                if "channel_type" in row_keys
                else default_ch_type
            ),
            "priority": max(1, min(5, int(row["priority"] or 3))) if "priority" in row_keys else 3,
            "allowlist": _parse_str_list(row["allowlist_json"]) if "allowlist_json" in row_keys else [],
            "blocklist": _parse_str_list(row["blocklist_json"]) if "blocklist_json" in row_keys else [],
            "list_status": (
                str(row["list_status"] or "allowed").lower()
                if "list_status" in row_keys
                else "allowed"
            ),
            "last_harvested_at": str(row["last_harvested_at"] or ""),
            "last_status": str(row["last_status"] or ""),
            "last_error": str(row["last_error"] or ""),
            "total_entries_created": int(row["total_entries_created"] or 0),
            "created_at": str(row["created_at"] or ""),
        }

    @staticmethod
    def _row_to_history(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "url_hash": str(row["url_hash"]),
            "channel_id": str(row["channel_id"]),
            "url": str(row["url"]),
            "title": str(row["title"] or ""),
            "source_id": int(row["source_id"]) if row["source_id"] is not None else None,
            "entries_created": int(row["entries_created"] or 0),
            "harvested_at": str(row["harvested_at"] or ""),
        }

    # ------------------------------------------------------------------
    # Source Registry CRUD
    # ------------------------------------------------------------------
    def seed_default_sources(self) -> dict[str, int]:
        """Insert curated default Vietnamese RSS & Google Trends VN sources (idempotent)."""
        created = 0
        existing = 0
        now = _utc_now()
        with _HARVEST_LOCK, self._connect() as conn:
            for item in DEFAULT_KNOWLEDGE_SOURCES:
                cid = _clean_channel_id(item["channel_id"])
                url = _canonicalize_url(item["url"])
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO knowledge_sources (
                        channel_id, source_type, label, url, enabled,
                        max_items_per_run, country, language, topic,
                        channel_type, priority, allowlist_json, blocklist_json,
                        list_status, created_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, '[]', '[]', 'allowed', ?)
                    """,
                    (
                        cid,
                        item["source_type"],
                        item["label"],
                        url,
                        int(item.get("max_items_per_run") or 2),
                        str(item.get("country") or "VN").upper(),
                        str(item.get("language") or "vi").lower(),
                        str(item.get("topic") or (CHANNEL_TOPIC_CONFIG.get(cid) or CHANNEL_TOPIC_CONFIG["_global"])["default_topic"]),
                        str(item.get("channel_type") or "publisher_rss"),
                        max(1, min(5, int(item.get("priority") or 4))),
                        now,
                    ),
                )
                if cur.rowcount > 0:
                    created += 1
                else:
                    existing += 1
        return {"created": created, "existing": existing, "total": len(DEFAULT_KNOWLEDGE_SOURCES)}

    def ensure_default_sources(self) -> None:
        with _HARVEST_LOCK, self._connect() as conn:
            cnt = int(conn.execute("SELECT COUNT(*) FROM knowledge_sources").fetchone()[0])
        if cnt == 0:
            self.seed_default_sources()

    def list_sources(
        self,
        *,
        channel_id: str | None = None,
        include_global: bool = True,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            cid = _clean_channel_id(channel_id)
            if include_global and cid != GLOBAL_CHANNEL_ID:
                clauses.append("(channel_id = ? OR channel_id = ?)")
                params.extend([cid, GLOBAL_CHANNEL_ID])
            else:
                clauses.append("channel_id = ?")
                params.append(cid)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM knowledge_sources {where} ORDER BY channel_id ASC, priority DESC, enabled DESC, id ASC"
        with _HARVEST_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_source(r) for r in rows]

    def add_source(
        self,
        *,
        channel_id: str,
        url: str,
        source_type: str = "",
        label: str = "",
        max_items_per_run: int = 2,
        country: str = "VN",
        language: str = "vi",
        topic: str = "",
        channel_type: str = "",
        priority: int = 3,
        allowlist: list[str] | str | None = None,
        blocklist: list[str] | str | None = None,
        list_status: str = "allowed",
    ) -> tuple[dict[str, Any], bool]:
        cid = _clean_channel_id(channel_id)
        clean_url = _canonicalize_url(url)
        if not clean_url or not clean_url.startswith(("http://", "https://")):
            raise ValueError("URL nguồn học không hợp lệ (cần bắt đầu bằng http:// hoặc https://).")

        stype = str(source_type or "").strip().lower()
        if not stype:
            if "trends.google.com" in clean_url:
                stype = "google_trends"
            elif is_tiktok_video_url(clean_url):
                stype = "tiktok_video"
            elif is_tiktok_channel_url(clean_url):
                stype = "tiktok_channel"
            elif is_youtube_url(clean_url):
                stype = "youtube"
            elif clean_url.endswith((".rss", ".xml")) or "/rss" in clean_url or "feed" in clean_url:
                stype = "rss"
            else:
                stype = "url"
        if stype not in VALID_SOURCE_TYPES:
            stype = "rss"

        host = urllib.parse.urlsplit(clean_url).netloc
        tk_handle = _extract_tiktok_handle(clean_url)
        default_label = (
            f"TikTok Đối Thủ @{tk_handle}"
            if stype == "tiktok_channel" and tk_handle
            else f"Video TikTok @{tk_handle}"
            if stype == "tiktok_video" and tk_handle
            else f"{host} ({stype})"
        )
        clean_label = str(label or "").strip()[:120] or default_label
        max_items = max(1, min(6, int(max_items_per_run or 2)))
        clean_country = str(country or "VN").strip().upper()[:8] or "VN"
        clean_language = str(language or "vi").strip().lower()[:8] or "vi"
        default_topic = (CHANNEL_TOPIC_CONFIG.get(cid) or CHANNEL_TOPIC_CONFIG["_global"])["default_topic"]
        clean_topic = str(topic or default_topic).strip().lower()[:80] or default_topic
        default_ch_type = (
            "publisher_rss"
            if stype == "rss"
            else "trend_feed"
            if stype == "google_trends"
            else "competitor_news"
            if stype in {"tiktok_channel", "tiktok_video", "youtube"}
            else "news_media"
        )
        clean_ch_type = str(channel_type or default_ch_type).strip().lower()[:60] or default_ch_type
        if clean_ch_type not in VALID_CHANNEL_TYPES:
            clean_ch_type = default_ch_type
        clean_priority = max(1, min(5, int(priority or 3)))
        clean_allow = _parse_str_list(allowlist)
        clean_block = _parse_str_list(blocklist)
        clean_list_status = str(list_status or "allowed").strip().lower()
        if clean_list_status not in VALID_LIST_STATUSES:
            clean_list_status = "allowed"
        now = _utc_now()

        with _HARVEST_LOCK, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM knowledge_sources WHERE channel_id = ? AND url = ?",
                (cid, clean_url),
            ).fetchone()
            if existing is not None:
                return self._row_to_source(existing), False

            cur = conn.execute(
                """
                INSERT INTO knowledge_sources (
                    channel_id, source_type, label, url, enabled,
                    max_items_per_run, country, language, topic,
                    channel_type, priority, allowlist_json, blocklist_json,
                    list_status, created_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    stype,
                    clean_label,
                    clean_url,
                    max_items,
                    clean_country,
                    clean_language,
                    clean_topic,
                    clean_ch_type,
                    clean_priority,
                    json.dumps(clean_allow, ensure_ascii=False),
                    json.dumps(clean_block, ensure_ascii=False),
                    clean_list_status,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._row_to_source(row), True

    def update_source(
        self,
        source_id: int,
        *,
        label: str | None = None,
        country: str | None = None,
        language: str | None = None,
        topic: str | None = None,
        channel_type: str | None = None,
        priority: int | None = None,
        allowlist: list[str] | str | None = None,
        blocklist: list[str] | str | None = None,
        list_status: str | None = None,
        max_items_per_run: int | None = None,
        enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Update competitor profile, market metadata, priority or allowlist/blocklist (P3 #16)."""
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy nguồn học #{source_id}.")
            cur = self._row_to_source(row)

            new_label = str(label).strip()[:120] if label is not None and str(label).strip() else cur["label"]
            new_country = str(country).strip().upper()[:8] if country is not None and str(country).strip() else cur["country"]
            new_lang = str(language).strip().lower()[:8] if language is not None and str(language).strip() else cur["language"]
            new_topic = str(topic).strip().lower()[:80] if topic is not None and str(topic).strip() else cur["topic"]
            new_ch_type = cur["channel_type"]
            if channel_type is not None and str(channel_type).strip().lower() in VALID_CHANNEL_TYPES:
                new_ch_type = str(channel_type).strip().lower()
            new_priority = max(1, min(5, int(priority))) if priority is not None else cur["priority"]
            new_allow = _parse_str_list(allowlist) if allowlist is not None else cur["allowlist"]
            new_block = _parse_str_list(blocklist) if blocklist is not None else cur["blocklist"]
            new_list_status = cur["list_status"]
            if list_status is not None and str(list_status).strip().lower() in VALID_LIST_STATUSES:
                new_list_status = str(list_status).strip().lower()
            new_max = max(1, min(6, int(max_items_per_run))) if max_items_per_run is not None else cur["max_items_per_run"]
            new_enabled = (1 if enabled else 0) if enabled is not None else (1 if cur["enabled"] else 0)

            conn.execute(
                """
                UPDATE knowledge_sources
                SET label = ?, country = ?, language = ?, topic = ?, channel_type = ?,
                    priority = ?, allowlist_json = ?, blocklist_json = ?,
                    list_status = ?, max_items_per_run = ?, enabled = ?
                WHERE id = ?
                """,
                (
                    new_label,
                    new_country,
                    new_lang,
                    new_topic,
                    new_ch_type,
                    new_priority,
                    json.dumps(new_allow, ensure_ascii=False),
                    json.dumps(new_block, ensure_ascii=False),
                    new_list_status,
                    new_max,
                    new_enabled,
                    int(source_id),
                ),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            return self._row_to_source(updated)

    def toggle_source(self, source_id: int, enabled: bool) -> dict[str, Any]:
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy nguồn học #{source_id}.")
            conn.execute(
                "UPDATE knowledge_sources SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, int(source_id)),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            return self._row_to_source(updated)

    def delete_source(self, source_id: int) -> bool:
        with _HARVEST_LOCK, self._connect() as conn:
            cur = conn.execute("DELETE FROM knowledge_sources WHERE id = ?", (int(source_id),))
            return cur.rowcount > 0

    def list_harvest_history(
        self,
        *,
        channel_id: str | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            clauses.append("channel_id = ?")
            params.append(_clean_channel_id(channel_id))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM harvested_urls {where} ORDER BY harvested_at DESC LIMIT ?"
        params.append(max(1, min(int(limit), 200)))
        with _HARVEST_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_history(r) for r in rows]

    def _is_already_harvested(self, channel_id: str, url: str) -> bool:
        h = _url_hash(channel_id, url)
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM harvested_urls WHERE url_hash = ?", (h,)).fetchone()
            return row is not None

    def _record_harvested(
        self,
        *,
        channel_id: str,
        url: str,
        title: str,
        entries_created: int,
        source_id: int | None = None,
    ) -> None:
        h = _url_hash(channel_id, url)
        with _HARVEST_LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO harvested_urls (
                    url_hash, channel_id, url, title, source_id, entries_created, harvested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    h,
                    _clean_channel_id(channel_id),
                    _canonicalize_url(url),
                    str(title or "")[:220],
                    source_id,
                    int(entries_created),
                    _utc_now(),
                ),
            )

    def _today_created_for_channel(self, channel_id: str) -> int:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(entries_created), 0)
                FROM harvested_urls
                WHERE channel_id = ? AND harvested_at LIKE ?
                """,
                (_clean_channel_id(channel_id), f"{today_prefix}%"),
            ).fetchone()
            return int(row[0] or 0)

    # ------------------------------------------------------------------
    # Harvest Execution
    # ------------------------------------------------------------------
    def harvest_tiktok_channel(
        self,
        *,
        channel_id: str,
        channel_url: str,
        max_items: int = 2,
        source_label: str = "",
        source_id: int | None = None,
        source_meta: Mapping[str, Any] | None = None,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
        check_market_fit: bool = True,
    ) -> dict[str, Any]:
        """Quét top video đột biến (viral_score tương đối theo median kênh) của đối thủ đúng thị trường VN & đúng ngành."""
        cid = _clean_channel_id(channel_id)
        clean_channel_url = _canonicalize_url(channel_url)
        handle = _extract_tiktok_handle(clean_channel_url) or "tiktok_competitor"
        limit = max(1, min(6, int(max_items or 2)))

        # P3 #16: Check source-level market/country/language/exclude policy before scanning
        if check_market_fit and source_meta:
            src_fit = evaluate_competitor_market_fit(
                channel_id=cid,
                url=clean_channel_url,
                source_meta=source_meta,
                check_topic=True,
            )
            if not src_fit["passed"]:
                return {
                    "status": "skipped_market_filter",
                    "filter_reason": src_fit["reason"],
                    "filter_detail": src_fit["detail"],
                    "source_kind": "tiktok_channel",
                    "channel_id": cid,
                    "url": clean_channel_url,
                    "title": f"Kênh TikTok @{handle} (bị lọc thị trường/ngành)",
                    "processed_items": 0,
                    "created": 0,
                    "reinforced": 0,
                    "skipped_duplicate": 0,
                    "skipped_market_filter": 1,
                    "studied_titles": [],
                    "errors": [],
                }

        candidates = self._tiktok_posts_fn(clean_channel_url, max(12, limit * 6))
        if not candidates:
            raise ValueError(
                f"Không quét được video từ kênh TikTok @{handle} "
                "(kiểm tra lại username hoặc RapidAPI key trong config/rapid_api.json)."
            )

        # P3 #15: Rank by channel-relative viral_score (normalized by channel median, video age & engagement)
        ranked = rank_competitor_videos(candidates)

        today_cnt = self._today_created_for_channel(cid)
        processed = 0
        total_created = 0
        total_reinforced = 0
        skipped_dup = 0
        skipped_market = 0
        errors: list[str] = []
        studied_titles: list[str] = []

        for cand in ranked:
            if processed >= limit:
                break
            if today_cnt + total_created >= daily_cap:
                break
            vid_url = _canonicalize_url(str(cand.get("url") or ""))
            if not vid_url:
                continue
            if self._is_already_harvested(cid, vid_url):
                skipped_dup += 1
                continue
            try:
                out = self.harvest_single_url(
                    channel_id=cid,
                    url=vid_url,
                    source_label=source_label or f"TikTok Đối Thủ @{handle}",
                    source_id=source_id,
                    source_meta=source_meta,
                    force=False,
                    check_topic=True,
                    check_market_fit=check_market_fit,
                    candidate_meta=cand,
                )
                if out.get("status") in {"skipped_market_filter", "skipped_off_topic"}:
                    skipped_market += 1
                    continue
                if out.get("status") == "ok":
                    processed += 1
                    total_created += int(out.get("created") or 0)
                    total_reinforced += int(out.get("reinforced") or 0)
                    studied_titles.append(str(out.get("title") or vid_url))
            except Exception as item_err:
                errors.append(f"{vid_url}: {item_err}")

        return {
            "status": "ok" if (processed > 0 or not errors) else "error",
            "source_kind": "tiktok_channel",
            "channel_id": cid,
            "url": clean_channel_url,
            "title": f"Kênh TikTok @{handle} ({processed} video viral)",
            "processed_items": processed,
            "created": total_created,
            "reinforced": total_reinforced,
            "skipped_duplicate": skipped_dup,
            "skipped_market_filter": skipped_market,
            "studied_titles": studied_titles,
            "errors": errors,
        }

    def harvest_single_url(
        self,
        *,
        channel_id: str,
        url: str,
        source_label: str = "",
        source_id: int | None = None,
        source_meta: Mapping[str, Any] | None = None,
        force: bool = False,
        check_topic: bool = False,
        check_market_fit: bool = True,
        candidate_meta: Mapping[str, Any] | None = None,
        published_at: str = "",
        publisher_name: str = "",
    ) -> dict[str, Any]:
        """Fetch a webpage, YouTube video, TikTok video, or TikTok competitor channel and distill patterns into KnowledgeVault."""
        cid = _clean_channel_id(channel_id)
        clean_url = _canonicalize_url(url)
        if not clean_url or not clean_url.startswith(("http://", "https://")):
            raise ValueError("URL không hợp lệ (cần bắt đầu bằng http://, https:// hoặc @username TikTok).")

        # Nếu dán thẳng link kênh TikTok (@theanh28, @beatvn) -> tự quét top video đột biến tương đối của kênh đó!
        if is_tiktok_channel_url(clean_url):
            return self.harvest_tiktok_channel(
                channel_id=cid,
                channel_url=clean_url,
                max_items=2,
                source_label=source_label,
                source_id=source_id,
                source_meta=source_meta,
                check_market_fit=check_market_fit,
            )

        if not force and self._is_already_harvested(cid, clean_url):
            return {
                "status": "skipped_duplicate",
                "channel_id": cid,
                "url": clean_url,
                "created": 0,
                "reinforced": 0,
                "entries": [],
            }

        is_tk_video = is_tiktok_video_url(clean_url)
        is_yt = is_youtube_url(clean_url)
        if is_tk_video:
            extracted = self._tiktok_extract_fn(clean_url, candidate_meta)
            kind_hint = "competitor_video"
            source_kind = "tiktok_video"
            prefix = "TikTok"
            ev_key = f"video:{clean_url}"
        elif is_yt:
            extracted = self._youtube_extract_fn(clean_url)
            kind_hint = "competitor_video"
            source_kind = "youtube"
            prefix = "YouTube"
            ev_key = f"video:{clean_url}"
        else:
            raw_html = self._fetch_fn(clean_url)
            extracted = extract_article_text_from_html(raw_html, url=clean_url)
            kind_hint = "publisher_article"
            source_kind = "url"
            prefix = "URL"
            ev_key = f"article:{clean_url}"

        title = str(extracted.get("title") or "").strip()
        text = str(extracted.get("text") or "").strip()
        if len(text) < 60:
            raise ValueError(f"Không trích xuất đủ nội dung sạch từ {clean_url} (quá ngắn hoặc bị chặn).")

        # P3 #16: Market (VN), language (vi), allowlist/blocklist & industry filter —
        # foreign or off-industry content NEVER automatically enters the Knowledge Vault!
        if check_market_fit:
            merged_cand: dict[str, Any] = dict(candidate_meta) if isinstance(candidate_meta, Mapping) else {}
            if extracted.get("username") and not merged_cand.get("username"):
                merged_cand["username"] = extracted["username"]
            if extracted.get("region") and not merged_cand.get("region"):
                merged_cand["region"] = extracted["region"]
            if extracted.get("country") and not merged_cand.get("country"):
                merged_cand["country"] = extracted["country"]
            if extracted.get("language") and not merged_cand.get("language"):
                merged_cand["language"] = extracted["language"]
            fit = evaluate_competitor_market_fit(
                channel_id=cid,
                url=clean_url,
                title=title,
                text=text,
                source_meta=source_meta,
                candidate_meta=merged_cand,
                check_topic=bool(check_topic or kind_hint == "competitor_video"),
            )
            if not fit["passed"]:
                self._record_harvested(
                    channel_id=cid,
                    url=clean_url,
                    title=f"[Lọc P3: {fit['reason']}] {title}"[:220],
                    entries_created=0,
                    source_id=source_id,
                )
                return {
                    "status": "skipped_market_filter" if fit["reason"] != "off_topic_industry" else "skipped_off_topic",
                    "filter_reason": fit["reason"],
                    "filter_detail": fit["detail"],
                    "detected_country": fit["detected_country"],
                    "detected_language": fit["detected_language"],
                    "channel_id": cid,
                    "url": clean_url,
                    "title": title,
                    "created": 0,
                    "reinforced": 0,
                    "entries": [],
                }
        elif check_topic and not _is_on_topic_for_channel(cid, title, text[:700]):
            self._record_harvested(
                channel_id=cid,
                url=clean_url,
                title=f"[Lệch chủ đề] {title}",
                entries_created=0,
                source_id=source_id,
            )
            return {
                "status": "skipped_off_topic",
                "channel_id": cid,
                "url": clean_url,
                "title": title,
                "created": 0,
                "reinforced": 0,
                "entries": [],
            }

        label = source_label or title or urllib.parse.urlsplit(clean_url).netloc
        host = urllib.parse.urlsplit(clean_url).netloc.lower().removeprefix("www.")
        resolved_publisher = str(publisher_name or "").strip()
        if not resolved_publisher:
            if is_tk_video:
                uname = str(extracted.get("username") or _extract_tiktok_handle(clean_url) or "").strip()
                resolved_publisher = f"TikTok @{uname}" if uname else "TikTok"
            elif is_yt:
                resolved_publisher = str(extracted.get("uploader") or "YouTube").strip()
            else:
                resolved_publisher = host or label
        resolved_pub_at = str(published_at or extracted.get("published_at") or "").strip() or _utc_now()
        related_vids = [clean_url] if (is_tk_video or is_yt) else []

        # P3 #17: NEVER store raw long competitor transcript or full caption in evidence_excerpt!
        if kind_hint == "competitor_video":
            v_views = int(extracted.get("views") or (candidate_meta or {}).get("view_count") or 0)
            v_score = (candidate_meta or {}).get("viral_score")
            score_note = f", viral_score={float(v_score):.2f}" if v_score is not None else ""
            excerpt = (
                f"Quan sát pattern cấu trúc từ {resolved_publisher} "
                f"({v_views:,} views{score_note}) — chỉ trích xuất pattern kỹ thuật, không lưu lời thoại gốc."
            )
        else:
            excerpt = re.sub(r"\s+", " ", text).strip()[:320]

        distilled = self.vault.distill_raw_knowledge(
            channel_id=cid,
            raw_text=text,
            source_type=kind_hint,
            source_label=f"{prefix}: {label}",
            evidence_key=ev_key,
            source_url=clean_url,
            publisher_name=resolved_publisher,
            published_at=resolved_pub_at,
            evidence_excerpt=excerpt,
            related_videos=related_vids,
            verification_method="unverified_observation",
            gemini_fn=self._gemini_fn,
            allow_heuristic_fallback=False,
        )
        self._record_harvested(
            channel_id=cid,
            url=clean_url,
            title=title or label,
            entries_created=int(distilled.get("created") or 0),
            source_id=source_id,
        )
        return {
            "status": "ok",
            "source_kind": source_kind,
            "title": title,
            "url": clean_url,
            "word_count": int(extracted.get("word_count") or 0),
            "viral_score": (candidate_meta or {}).get("viral_score"),
            "viral_metrics": (candidate_meta or {}).get("viral_metrics"),
            **distilled,
        }

    def harvest_source(
        self,
        source_id: int,
        *,
        max_items: int | None = None,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
    ) -> dict[str, Any]:
        """Run harvesting for 1 registered source (RSS / Google Trends / URL / YouTube)."""
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
        if row is None:
            raise ValueError(f"Không tìm thấy nguồn học #{source_id}.")

        src = self._row_to_source(row)
        cid = src["channel_id"]
        stype = src["source_type"]
        limit = max(1, int(max_items or src["max_items_per_run"] or 2))

        # P3 #16: Enforce competitor/market policy at source level before harvesting
        src_fit = evaluate_competitor_market_fit(
            channel_id=cid,
            url=src["url"],
            source_meta=src,
            check_topic=True,
        )
        if not src_fit["passed"]:
            with _HARVEST_LOCK, self._connect() as conn:
                conn.execute(
                    "UPDATE knowledge_sources SET last_harvested_at = ?, last_status = ?, last_error = ? WHERE id = ?",
                    (_utc_now(), "skipped_market_filter", src_fit["detail"][:260], int(src["id"])),
                )
            return {
                "source_id": src["id"],
                "channel_id": cid,
                "label": src["label"],
                "source_type": stype,
                "status": "skipped_market_filter",
                "filter_reason": src_fit["reason"],
                "filter_detail": src_fit["detail"],
                "processed_items": 0,
                "created": 0,
                "reinforced": 0,
                "skipped_duplicate": 0,
                "skipped_off_topic": 1 if src_fit["reason"] == "off_topic_industry" else 0,
                "skipped_market_filter": 1,
                "errors": [],
            }

        today_cnt = self._today_created_for_channel(cid)
        if today_cnt >= daily_cap:
            return {
                "source_id": src["id"],
                "channel_id": cid,
                "label": src["label"],
                "source_type": stype,
                "status": "skipped_daily_cap",
                "processed_items": 0,
                "created": 0,
                "reinforced": 0,
                "skipped_duplicate": 0,
                "skipped_off_topic": 0,
                "daily_cap": daily_cap,
                "errors": [],
            }

        total_created = 0
        total_reinforced = 0
        processed = 0
        skipped_dup = 0
        skipped_off_topic = 0
        skipped_market_filter = 0
        errors: list[str] = []

        try:
            if stype in {"url", "youtube", "tiktok_video"}:
                out = self.harvest_single_url(
                    channel_id=cid,
                    url=src["url"],
                    source_label=src["label"],
                    source_id=src["id"],
                    source_meta=src,
                    force=False,
                    check_topic=True,
                    check_market_fit=True,
                )
                total_created += int(out.get("created") or 0)
                total_reinforced += int(out.get("reinforced") or 0)
                processed = 1 if out.get("status") == "ok" else 0
                if out.get("status") == "skipped_duplicate":
                    skipped_dup += 1
                elif out.get("status") in {"skipped_market_filter", "skipped_off_topic"}:
                    skipped_market_filter += 1

            elif stype == "tiktok_channel":
                out = self.harvest_tiktok_channel(
                    channel_id=cid,
                    channel_url=src["url"],
                    max_items=limit,
                    source_label=src["label"],
                    source_id=src["id"],
                    source_meta=src,
                    daily_cap=daily_cap,
                    check_market_fit=True,
                )
                processed = int(out.get("processed_items") or 0)
                total_created += int(out.get("created") or 0)
                total_reinforced += int(out.get("reinforced") or 0)
                skipped_dup += int(out.get("skipped_duplicate") or 0)
                skipped_market_filter += int(out.get("skipped_market_filter") or 0)
                errors.extend(out.get("errors") or [])

            elif stype == "google_trends":
                xml_text = self._fetch_fn(src["url"])
                trends = parse_rss_feed(xml_text, is_google_trends=True)[:10]
                if not trends:
                    raise ValueError("Google Trends RSS không trả về xu hướng nào.")
                today_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                sep = "&" if "?" in src["url"] else "?"
                pseudo_url = f"{src['url']}{sep}_harvest_day={today_key}"
                if self._is_already_harvested(cid, pseudo_url):
                    skipped_dup = 1
                else:
                    lines = [f"Tổng hợp Google Trends Việt Nam ngày {today_key}:"]
                    for idx, tr in enumerate(trends, 1):
                        traffic_str = f" ({tr['traffic']})" if tr.get("traffic") else ""
                        news_str = f" — {tr['summary']}" if tr.get("summary") else ""
                        lines.append(f"{idx}. {tr['title']}{traffic_str}{news_str}")
                    briefing = "\n".join(lines)
                    distilled = self.vault.distill_raw_knowledge(
                        channel_id=cid,
                        raw_text=briefing,
                        source_type="trend_signal",
                        source_label=f"Google Trends VN ({today_key})",
                        evidence_key=f"trend:{pseudo_url}",
                        source_url=src["url"],
                        publisher_name="Google Trends VN",
                        published_at=_utc_now(),
                        evidence_excerpt=re.sub(r"\s+", " ", briefing).strip()[:320],
                        verification_method="unverified_observation",
                        gemini_fn=self._gemini_fn,
                        allow_heuristic_fallback=False,
                    )
                    total_created += int(distilled.get("created") or 0)
                    total_reinforced += int(distilled.get("reinforced") or 0)
                    processed = 1
                    self._record_harvested(
                        channel_id=cid,
                        url=pseudo_url,
                        title=f"Google Trends VN {today_key} ({len(trends)} chủ đề nóng)",
                        entries_created=total_created,
                        source_id=src["id"],
                    )

            else:  # rss
                xml_text = self._fetch_fn(src["url"])
                feed_items = parse_rss_feed(xml_text, is_google_trends=False)
                for item in feed_items:
                    if processed >= limit:
                        break
                    if today_cnt + total_created >= daily_cap:
                        break
                    item_url = str(item.get("url") or "").strip()
                    if not item_url:
                        continue
                    if self._is_already_harvested(cid, item_url):
                        skipped_dup += 1
                        continue
                    try:
                        out = self.harvest_single_url(
                            channel_id=cid,
                            url=item_url,
                            source_label=f"{src['label']} — {item.get('title', '')}",
                            source_id=src["id"],
                            source_meta=src,
                            force=False,
                            check_topic=True,
                            check_market_fit=True,
                            published_at=str(item.get("pub_date") or ""),
                            publisher_name=str(src["label"] or ""),
                        )
                        if out.get("status") == "skipped_off_topic":
                            skipped_off_topic += 1
                            continue
                        if out.get("status") == "skipped_market_filter":
                            skipped_market_filter += 1
                            continue
                        if out.get("status") == "ok":
                            processed += 1
                            total_created += int(out.get("created") or 0)
                            total_reinforced += int(out.get("reinforced") or 0)
                    except Exception as item_err:
                        errors.append(f"{item_url}: {item_err}")

            status_str = "ok" if not errors else ("partial" if processed > 0 else "error")
            last_err = "; ".join(errors[:2])[:260]
        except Exception as exc:
            status_str = "error"
            last_err = str(exc)[:260]
            errors.append(last_err)

        with _HARVEST_LOCK, self._connect() as conn:
            conn.execute(
                """
                UPDATE knowledge_sources
                SET last_harvested_at = ?, last_status = ?, last_error = ?,
                    total_entries_created = total_entries_created + ?
                WHERE id = ?
                """,
                (_utc_now(), status_str, last_err, int(total_created), int(src["id"])),
            )

        return {
            "source_id": src["id"],
            "channel_id": cid,
            "label": src["label"],
            "source_type": stype,
            "status": status_str,
            "processed_items": processed,
            "created": total_created,
            "reinforced": total_reinforced,
            "skipped_duplicate": skipped_dup,
            "skipped_off_topic": skipped_off_topic,
            "skipped_market_filter": skipped_market_filter,
            "errors": errors,
        }

    def harvest_channel(
        self,
        channel_id: str | None = None,
        *,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
    ) -> dict[str, Any]:
        """Run all enabled sources for one channel (or all channels when channel_id is omitted)."""
        self.ensure_default_sources()
        sources = self.list_sources(channel_id=channel_id, include_global=bool(channel_id))
        enabled_sources = [s for s in sources if s["enabled"]]

        results: list[dict[str, Any]] = []
        total_created = 0
        total_reinforced = 0
        for src in enabled_sources:
            res = self.harvest_source(src["id"], daily_cap=daily_cap)
            results.append(res)
            total_created += int(res.get("created") or 0)
            total_reinforced += int(res.get("reinforced") or 0)

        return {
            "ran_at": _utc_now(),
            "channel_id": _clean_channel_id(channel_id) if channel_id else "ALL",
            "sources_ran": len(results),
            "created": total_created,
            "reinforced": total_reinforced,
            "results": results,
        }


def run_daily_knowledge_harvest(
    *,
    db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH,
    channel_id: str | None = None,
) -> dict[str, Any]:
    """Entrypoint for daily automatic knowledge harvesting across enabled RSS/Trends sources."""
    harvester = KnowledgeHarvester(db_path=db_path)
    return harvester.harvest_channel(channel_id=channel_id)
