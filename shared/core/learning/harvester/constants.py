"""Constants, default source seeds, and market-fit rules for KnowledgeHarvester."""

from __future__ import annotations

import re
import threading
from typing import Any

__all__ = [
    "CHANNEL_TOPIC_CONFIG",
    "DEFAULT_ALLOWED_COUNTRIES",
    "DEFAULT_ALLOWED_LANGUAGES",
    "DEFAULT_KNOWLEDGE_SOURCES",
    "DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL",
    "DEFAULT_USER_AGENT",
    "VALID_CHANNEL_TYPES",
    "VALID_LIST_STATUSES",
    "VALID_SOURCE_TYPES",
    "_EN_STOPWORDS",
    "_FOREIGN_HOST_COUNTRY",
    "_FOREIGN_TLD_COUNTRY",
    "_HARVEST_LOCK",
    "_TOPIC_ALIAS_TO_DOMAIN",
    "_VI_COMMON_WORDS",
    "_VN_DIACRITIC_RE",
]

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


