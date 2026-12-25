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
        "default_topic": "doi_song_trong_nuoc",
        "allowed_domains": {
            "weather", "automotive", "finance", "real_estate",
            "beauty_health", "tech_ai", "sports", "showbiz", "cooking",
        },
        "disallowed_domains": {"gaming", "traffic_law", "policy_law"},
    },
    "taichinh24444h": {
        "default_topic": "tai_chinh_kinh_doanh",
        "allowed_domains": {"finance", "real_estate", "tech_ai"},
        "disallowed_domains": {"cooking", "gaming", "showbiz", "sports", "beauty_health", "weather", "traffic_law", "policy_law"},
    },
    "tintucthammy24h": {
        "default_topic": "tham_my_suc_khoe",
        "allowed_domains": {"beauty_health"},
        "disallowed_domains": {"cooking", "gaming", "sports", "automotive", "traffic_law", "policy_law", "finance", "real_estate"},
    },
    "gbn.car.24h": {
        "default_topic": "oto_xe_may",
        "allowed_domains": {"automotive", "tech_ai"},
        "disallowed_domains": {"cooking", "gaming", "showbiz", "beauty_health", "sports", "traffic_law", "policy_law"},
    },
    "adsup_sport": {
        "default_topic": "the_thao_bong_da",
        "allowed_domains": {"sports"},
        "disallowed_domains": {"cooking", "gaming", "finance", "real_estate", "beauty_health", "automotive", "traffic_law", "policy_law"},
    },
    "showbiz124h": {
        "default_topic": "giai_tri_showbiz",
        "allowed_domains": {"showbiz"},
        "disallowed_domains": {"cooking", "gaming", "finance", "real_estate", "automotive", "weather", "traffic_law", "policy_law"},
    },
    "_global": {
        "default_topic": "doi_song_viet_nam",
        "allowed_domains": {
            "weather", "automotive", "finance", "real_estate",
            "beauty_health", "tech_ai", "sports", "showbiz", "cooking",
        },
        "disallowed_domains": {"gaming", "traffic_law", "policy_law"},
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
    # Adsupnews — Đời sống trong nước, gia đình, du lịch, ẩm thực (P0: loại bỏ Thời sự / Pháp luật)
    {
        "channel_id": "Adsupnews",
        "source_type": "rss",
        "label": "VnExpress — Đời sống Gia đình",
        "url": "https://vnexpress.net/rss/gia-dinh.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "doi_song_trong_nuoc",
        "channel_type": "publisher_rss",
        "priority": 5,
    },
    {
        "channel_id": "Adsupnews",
        "source_type": "rss",
        "label": "VnExpress — Du lịch & Ẩm thực",
        "url": "https://vnexpress.net/rss/du-lich.rss",
        "max_items_per_run": 2,
        "country": "VN",
        "language": "vi",
        "topic": "doi_song_trong_nuoc",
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


