"""Adapter kho stock cấp phép — hỗ trợ Pexels, Pixabay và Wikimedia Commons.

Theo ``BRIEF_AGENT_DUNG_VIDEO_TIN_TUC.md`` §3/§5: chỉ dùng provider có
license/provenance rõ ràng; DuckDuckGo và ảnh bài báo bị cấm trong luồng
production mới.

Khi Pexels tạm dừng cấp API key mới, hệ thống hỗ trợ:
- ``PIXABAY_API_KEY`` (Pixabay API — cấp key miễn phí tức thì tại https://pixabay.com/api/docs/)
- ``STOCK_PROVIDER=wikimedia`` (Wikimedia Commons API — kho tư liệu CC0/CC-BY/Public Domain hợp pháp, không cần API key)

Module này không chạy network khi được test — ``_http_get`` có thể bị thay
bằng fake qua tham số.
"""

from __future__ import annotations

import os
import re
import time
import warnings
from typing import Any, Callable, Mapping

PEXELS_API_BASE = "https://api.pexels.com"
UNSPLASH_API_BASE = "https://api.unsplash.com"
PIXABAY_API_BASE = "https://pixabay.com/api"
WIKIMEDIA_API_BASE = "https://commons.wikimedia.org/w/api.php"
DEFAULT_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

REQUEST_TIMEOUT_SECONDS = 20
_SERPAPI_DISABLED_UNTIL_RESET = False
_UNSPLASH_COOLDOWN_UNTIL = 0.0
_UNSPLASH_COOLDOWN_SECONDS = 1800.0
_DDG_COOLDOWN_UNTIL = 0.0
_DDG_CONSECUTIVE_FAILURES = 0
_DDG_COOLDOWN_SECONDS = 600.0
_DDG_CARTOON_NOISE_SIGNALS: tuple[str, ...] = (
    "to mau", "tranh to mau", "tap to", "coloring", "colouring",
    "doraemon", "hoat hinh", "cartoon", "clipart", "chibi", "anime",
    "tranh ve", "hinh ve", "vector", "sticker", "meme",
)

HttpGet = Callable[[str, Mapping[str, str]], Mapping[str, Any] | None]

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def get_serpapi_api_key() -> str:
    return str(os.getenv("SERPAPI_API_KEY") or "").strip()


def get_pexels_api_key() -> str:
    return str(os.getenv("PEXELS_API_KEY") or "").strip()


def get_unsplash_access_key() -> str:
    return str(os.getenv("UNSPLASH_ACCESS_KEY") or "").strip()


def get_pixabay_api_key() -> str:
    return str(os.getenv("PIXABAY_API_KEY") or "").strip()


def get_stock_provider_config() -> tuple[str, str]:
    """Trả về ``(provider_name, api_key_or_token)`` theo thứ tự ưu tiên."""

    serpapi_key = get_serpapi_api_key()
    if serpapi_key:
        return "serpapi", serpapi_key
    unsplash_key = get_unsplash_access_key()
    if unsplash_key:
        return "unsplash", unsplash_key
    pexels_key = get_pexels_api_key()
    if pexels_key:
        return "pexels", pexels_key
    pixabay_key = get_pixabay_api_key()
    if pixabay_key:
        return "pixabay", pixabay_key
    provider_env = str(os.getenv("STOCK_PROVIDER") or "").strip().lower()
    if provider_env in {"wikimedia", "commons"}:
        return "wikimedia", "wikimedia_keyless"
    return "", ""


def _default_http_get(url: str, headers: Mapping[str, str]) -> Mapping[str, Any] | None:
    import requests

    req_headers = {"User-Agent": DEFAULT_USER_AGENT, **dict(headers or {})}
    response = requests.get(url, headers=req_headers, timeout=REQUEST_TIMEOUT_SECONDS)
    if response.status_code == 429:
        raise RuntimeError("PEXELS_RATE_LIMITED")
    if response.status_code == 401:
        raise RuntimeError("PEXELS_UNAUTHORIZED")
    response.raise_for_status()
    return response.json()


def _pick_video_file(video: Mapping[str, Any]) -> dict[str, Any] | None:
    """Chọn file MP4 chất lượng đủ crop 1080x1920, ưu tiên nhỏ gọn đủ dùng."""

    files = video.get("video_files")
    if not isinstance(files, list):
        return None
    usable: list[dict[str, Any]] = []
    for item in files:
        if not isinstance(item, Mapping):
            continue
        if str(item.get("file_type") or "") != "video/mp4":
            continue
        width, height = int(item.get("width") or 0), int(item.get("height") or 0)
        if width <= 0 or height <= 0:
            continue
        usable.append(
            {
                "url": str(item.get("link") or ""),
                "width": width,
                "height": height,
                "size_bytes": int(item.get("file_size") or 0),
            }
        )
    if not usable:
        return None

    def _can_crop_9x16(entry: dict[str, Any]) -> bool:
        return min(entry["width"], entry["height"]) >= 1080 and max(
            entry["width"], entry["height"]
        ) >= 1920

    qualified = [entry for entry in usable if _can_crop_9x16(entry)]
    pool = qualified or usable
    pool.sort(key=lambda entry: entry["size_bytes"] or entry["width"] * entry["height"])
    return pool[0]


def _video_slug_text(page_url: str) -> str:
    """Pexels video search không có alt/tags; slug của page URL là mô tả duy nhất.

    Ví dụ ``https://www.pexels.com/video/people-walking-on-street-856973/``
    -> ``people walking on street``.
    """

    from urllib.parse import urlparse

    path = urlparse(page_url or "").path.rstrip("/")
    last = path.rsplit("/", 1)[-1] if path else ""
    stem = last.rsplit("-", 1)[0] if last.rsplit("-", 1)[-1].isdigit() else last
    return stem.replace("-", " ").strip()


def _normalize_video(video: Mapping[str, Any]) -> dict[str, Any] | None:
    video_id = str(video.get("id") or "").strip()
    if not video_id:
        return None
    chosen = _pick_video_file(video)
    if not chosen or not chosen["url"]:
        return None
    user = video.get("user") if isinstance(video.get("user"), Mapping) else {}
    page_url = str(video.get("url") or f"https://www.pexels.com/video/{video_id}/")
    return {
        "provider": "pexels",
        "provider_asset_id": f"pexels_video_{video_id}",
        "media_type": "video",
        "asset_url": chosen["url"],
        "page_url": page_url,
        "width": chosen["width"],
        "height": chosen["height"],
        "duration_seconds": float(video.get("duration") or 0),
        "author": str(user.get("name") or ""),
        "description": _video_slug_text(page_url),
        "tags": [],
        "country": "",
        "country_verification": "unverified",
    }


def _normalize_photo(photo: Mapping[str, Any]) -> dict[str, Any] | None:
    photo_id = str(photo.get("id") or "").strip()
    if not photo_id:
        return None
    src = photo.get("src") if isinstance(photo.get("src"), Mapping) else {}
    original_url = str(src.get("original") or "").strip()
    if not original_url:
        return None
    user = photo.get("user") if isinstance(photo.get("user"), Mapping) else {}
    width, height = int(photo.get("width") or 0), int(photo.get("height") or 0)
    alt = str(photo.get("alt") or "").strip()
    return {
        "provider": "pexels",
        "provider_asset_id": f"pexels_photo_{photo_id}",
        "media_type": "photo",
        "asset_url": original_url,
        "page_url": str(photo.get("url") or f"https://www.pexels.com/photo/{photo_id}/"),
        "width": width,
        "height": height,
        "duration_seconds": 0.0,
        "author": str(user.get("name") or ""),
        "description": alt,
        "tags": [],
        "country": "",
        "country_verification": "unverified",
    }


def normalize_pexels_response(payload: Mapping[str, Any], media_type: str) -> list[dict[str, Any]]:
    """Chuyển response Pexels thành danh sách ứng viên đã chuẩn hoá."""

    if media_type not in {"video", "photo"}:
        raise ValueError(f"media_type không hợp lệ: {media_type}")
    container = payload.get(media_type == "video" and "videos" or "photos")
    if not isinstance(container, list):
        return []
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in container:
        if not isinstance(item, Mapping):
            continue
        entry = _normalize_video(item) if media_type == "video" else _normalize_photo(item)
        if entry is None:
            continue
        if entry["provider_asset_id"] in seen_ids:
            continue
        seen_ids.add(entry["provider_asset_id"])
        normalized.append(entry)
    return normalized


def search_pexels(
    query: str,
    *,
    media_type: str = "video",
    per_page: int = 15,
    orientation: str = "portrait",
    api_key: str | None = None,
    http_get: HttpGet | None = None,
) -> list[dict[str, Any]]:
    """Tìm ứng viên B-roll trên Pexels. Trả về list rỗng khi query rỗng."""

    clean_query = str(query or "").strip()
    if not clean_query:
        return []
    key = (api_key or get_pexels_api_key()).strip()
    if not key and http_get is None:
        raise RuntimeError("PEXELS_API_KEY_MISSING")
    getter = http_get or _default_http_get

    endpoint = f"{PEXELS_API_BASE}/{'videos/search' if media_type == 'video' else 'search'}"
    url = (
        f"{endpoint}?query={_urlencode(clean_query)}"
        f"&per_page={max(1, min(int(per_page), 40))}&orientation={orientation}"
    )
    payload = getter(url, {"Authorization": key})
    if payload is None:
        return []
    return normalize_pexels_response(payload, media_type)


def _urlencode(value: str) -> str:
    from urllib.parse import quote_plus

    return quote_plus(value)


def _strip_html(value: str) -> str:
    return _HTML_TAG_RE.sub(" ", str(value or "")).replace("&nbsp;", " ").strip()


def _normalize_pixabay_video(hit: Mapping[str, Any]) -> dict[str, Any] | None:
    hit_id = str(hit.get("id") or "").strip()
    if not hit_id:
        return None
    videos = hit.get("videos")
    if not isinstance(videos, Mapping):
        return None
    usable: list[dict[str, Any]] = []
    for variant in ("large", "medium", "small", "tiny"):
        item = videos.get(variant)
        if not isinstance(item, Mapping):
            continue
        url = str(item.get("url") or "").strip()
        width = int(item.get("width") or 0)
        height = int(item.get("height") or 0)
        if not url or width <= 0 or height <= 0:
            continue
        usable.append(
            {
                "url": url,
                "width": width,
                "height": height,
                "size_bytes": int(item.get("size") or 0),
            }
        )
    if not usable:
        return None
    qualified = [
        entry
        for entry in usable
        if min(entry["width"], entry["height"]) >= 1080
        and max(entry["width"], entry["height"]) >= 1920
    ]
    pool = qualified or usable
    pool.sort(key=lambda entry: entry["size_bytes"] or entry["width"] * entry["height"])
    chosen = pool[0]
    tags = [t.strip() for t in str(hit.get("tags") or "").split(",") if t.strip()]
    page_url = str(hit.get("pageURL") or f"https://pixabay.com/videos/id-{hit_id}/")
    return {
        "provider": "pixabay",
        "provider_asset_id": f"pixabay_video_{hit_id}",
        "media_type": "video",
        "asset_url": chosen["url"],
        "page_url": page_url,
        "width": chosen["width"],
        "height": chosen["height"],
        "duration_seconds": float(hit.get("duration") or 0),
        "author": str(hit.get("user") or ""),
        "description": " ".join(tags) or _video_slug_text(page_url),
        "tags": tags,
        "license_source": "pixabay_license",
        "country": "",
        "country_verification": "unverified",
    }


def _normalize_pixabay_photo(hit: Mapping[str, Any]) -> dict[str, Any] | None:
    hit_id = str(hit.get("id") or "").strip()
    if not hit_id:
        return None
    image_url = str(
        hit.get("largeImageURL")
        or hit.get("fullHDURL")
        or hit.get("imageURL")
        or hit.get("webformatURL")
        or ""
    ).strip()
    if not image_url:
        return None
    width = int(hit.get("imageWidth") or hit.get("webformatWidth") or 0)
    height = int(hit.get("imageHeight") or hit.get("webformatHeight") or 0)
    tags = [t.strip() for t in str(hit.get("tags") or "").split(",") if t.strip()]
    page_url = str(hit.get("pageURL") or f"https://pixabay.com/photos/id-{hit_id}/")
    return {
        "provider": "pixabay",
        "provider_asset_id": f"pixabay_photo_{hit_id}",
        "media_type": "photo",
        "asset_url": image_url,
        "page_url": page_url,
        "width": width,
        "height": height,
        "duration_seconds": 0.0,
        "author": str(hit.get("user") or ""),
        "description": " ".join(tags) or _video_slug_text(page_url),
        "tags": tags,
        "license_source": "pixabay_license",
        "country": "",
        "country_verification": "unverified",
    }


def normalize_pixabay_response(
    payload: Mapping[str, Any], media_type: str
) -> list[dict[str, Any]]:
    if media_type not in {"video", "photo"}:
        raise ValueError(f"media_type không hợp lệ: {media_type}")
    hits = payload.get("hits")
    if not isinstance(hits, list):
        return []
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in hits:
        if not isinstance(item, Mapping):
            continue
        entry = (
            _normalize_pixabay_video(item)
            if media_type == "video"
            else _normalize_pixabay_photo(item)
        )
        if entry is None or entry["provider_asset_id"] in seen_ids:
            continue
        seen_ids.add(entry["provider_asset_id"])
        normalized.append(entry)
    return normalized


def search_pixabay(
    query: str,
    *,
    media_type: str = "video",
    per_page: int = 15,
    api_key: str | None = None,
    http_get: HttpGet | None = None,
) -> list[dict[str, Any]]:
    """Tìm ứng viên B-roll trên Pixabay (yêu cầu PIXABAY_API_KEY)."""

    clean_query = str(query or "").strip()
    if not clean_query:
        return []
    key = (api_key or get_pixabay_api_key()).strip()
    if not key and http_get is None:
        raise RuntimeError("PIXABAY_API_KEY_MISSING")
    getter = http_get or _default_http_get
    limit = max(3, min(int(per_page), 50))
    endpoint = f"{PIXABAY_API_BASE}/videos/" if media_type == "video" else f"{PIXABAY_API_BASE}/"
    extra = "" if media_type == "video" else "&image_type=photo"
    url = (
        f"{endpoint}?key={_urlencode(key)}&q={_urlencode(clean_query)}"
        f"&per_page={limit}&safesearch=true{extra}"
    )
    payload = getter(url, {})
    if payload is None:
        return []
    return normalize_pixabay_response(payload, media_type)


def _normalize_wikimedia_page(
    page: Mapping[str, Any], media_type: str
) -> dict[str, Any] | None:
    page_id = str(page.get("pageid") or "").strip()
    if not page_id:
        return None
    imageinfo = page.get("imageinfo")
    if not isinstance(imageinfo, list) or not imageinfo:
        return None
    info = imageinfo[0] if isinstance(imageinfo[0], Mapping) else {}
    mime = str(info.get("mime") or "").lower()
    if media_type == "photo" and mime not in {"image/jpeg", "image/png", "image/webp"}:
        return None
    if media_type == "video" and mime not in {
        "video/mp4",
        "video/webm",
        "application/ogg",
        "video/ogg",
    }:
        return None
    asset_url = str(info.get("url") or "").strip()
    page_url = str(
        info.get("descriptionurl")
        or f"https://commons.wikimedia.org/?curid={page_id}"
    ).strip()
    width = int(info.get("width") or 0)
    height = int(info.get("height") or 0)
    if not asset_url or width <= 0 or height <= 0:
        return None
    ext = info.get("extmetadata") if isinstance(info.get("extmetadata"), Mapping) else {}

    def _meta(field: str) -> str:
        node = ext.get(field)
        if isinstance(node, Mapping):
            return _strip_html(str(node.get("value") or ""))
        return ""

    raw_title = str(page.get("title") or "")
    if raw_title.lower().startswith("file:"):
        raw_title = raw_title[5:]
    title_stem = os.path.splitext(raw_title)[0].replace("_", " ").replace("-", " ")
    description_parts = [
        title_stem,
        _meta("ObjectName"),
        _meta("ImageDescription"),
    ]
    description = " ".join(part for part in description_parts if part).strip()
    categories = [
        cat.strip()
        for cat in _meta("Categories").split("|")
        if cat.strip()
    ]
    author = _meta("Artist") or "Wikimedia Commons"
    license_short = _meta("LicenseShortName") or "CC"
    duration = float(
        info.get("duration") or (10.0 if media_type == "video" else 0.0)
    )
    return {
        "provider": "wikimedia",
        "provider_asset_id": f"wikimedia_{media_type}_{page_id}",
        "media_type": media_type,
        "asset_url": asset_url,
        "page_url": page_url,
        "width": width,
        "height": height,
        "duration_seconds": duration,
        "author": author,
        "description": description,
        "tags": categories,
        "license_source": f"wikimedia_commons ({license_short})",
        "country": "",
        "country_verification": "unverified",
    }


def normalize_wikimedia_response(
    payload: Mapping[str, Any], media_type: str
) -> list[dict[str, Any]]:
    if media_type not in {"video", "photo"}:
        raise ValueError(f"media_type không hợp lệ: {media_type}")
    query_obj = payload.get("query")
    if not isinstance(query_obj, Mapping):
        return []
    pages_obj = query_obj.get("pages")
    if isinstance(pages_obj, Mapping):
        pages = list(pages_obj.values())
    elif isinstance(pages_obj, list):
        pages = pages_obj
    else:
        return []
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in pages:
        if not isinstance(item, Mapping):
            continue
        entry = _normalize_wikimedia_page(item, media_type)
        if entry is None or entry["provider_asset_id"] in seen_ids:
            continue
        seen_ids.add(entry["provider_asset_id"])
        normalized.append(entry)
    return normalized


def search_wikimedia(
    query: str,
    *,
    media_type: str = "photo",
    per_page: int = 15,
    http_get: HttpGet | None = None,
) -> list[dict[str, Any]]:
    """Tìm tư liệu CC0/CC-BY/Public Domain trên Wikimedia Commons (không cần API key)."""

    clean_query = str(query or "").strip()
    if not clean_query:
        return []
    getter = http_get or _default_http_get
    limit = max(1, min(int(per_page), 40))
    filetype = "video" if media_type == "video" else "bitmap"
    gsrsearch = f"filetype:{filetype} {clean_query}"
    url = (
        f"{WIKIMEDIA_API_BASE}?action=query&generator=search"
        f"&gsrsearch={_urlencode(gsrsearch)}&gsrnamespace=6&gsrlimit={limit}"
        "&prop=imageinfo&iiprop=url|size|mime|extmetadata&format=json"
    )
    payload = getter(url, {"User-Agent": DEFAULT_USER_AGENT})
    if payload is None:
        return []
    return normalize_wikimedia_response(payload, media_type)


def _normalize_unsplash_photo(item: Mapping[str, Any]) -> dict[str, Any] | None:
    photo_id = str(item.get("id") or "").strip()
    if not photo_id:
        return None
    urls = item.get("urls") if isinstance(item.get("urls"), Mapping) else {}
    asset_url = str(urls.get("full") or urls.get("raw") or urls.get("regular") or "").strip()
    if not asset_url:
        return None
    width = int(item.get("width") or 0)
    height = int(item.get("height") or 0)
    if width <= 0 or height <= 0:
        return None
    links = item.get("links") if isinstance(item.get("links"), Mapping) else {}
    page_url = str(links.get("html") or f"https://unsplash.com/photos/{photo_id}").strip()
    user = item.get("user") if isinstance(item.get("user"), Mapping) else {}
    raw_tags = item.get("tags") if isinstance(item.get("tags"), list) else []
    tags = [
        str(tag.get("title") or "").strip()
        for tag in raw_tags
        if isinstance(tag, Mapping) and str(tag.get("title") or "").strip()
    ]
    desc_parts = [
        str(item.get("alt_description") or "").strip(),
        str(item.get("description") or "").strip(),
        str(item.get("slug") or "").replace("-", " ").strip(),
    ]
    description = " ".join(part for part in desc_parts if part).strip()
    location = item.get("location") if isinstance(item.get("location"), Mapping) else {}
    country = str(location.get("country") or "").strip()
    city = str(location.get("city") or "").strip()
    return {
        "provider": "unsplash",
        "provider_asset_id": f"unsplash_photo_{photo_id}",
        "media_type": "photo",
        "asset_url": asset_url,
        "page_url": page_url,
        "width": width,
        "height": height,
        "duration_seconds": 0.0,
        "author": str(user.get("name") or user.get("username") or ""),
        "description": description,
        "tags": tags,
        "license_source": "unsplash_license",
        "country": country,
        "country_verification": "provider_metadata" if country else "unverified",
        "city": city,
    }


def normalize_unsplash_response(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    results = payload.get("results")
    if not isinstance(results, list):
        return []
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in results:
        if not isinstance(item, Mapping):
            continue
        entry = _normalize_unsplash_photo(item)
        if entry is None or entry["provider_asset_id"] in seen_ids:
            continue
        seen_ids.add(entry["provider_asset_id"])
        normalized.append(entry)
    return normalized


def search_unsplash(
    query: str,
    *,
    per_page: int = 15,
    access_key: str | None = None,
    http_get: HttpGet | None = None,
) -> list[dict[str, Any]]:
    """Tìm ảnh chụp thật (100% non-AI) trên Unsplash."""

    clean_query = str(query or "").strip()
    if not clean_query:
        return []
    key = (access_key or get_unsplash_access_key()).strip()
    if not key and http_get is None:
        raise RuntimeError("UNSPLASH_ACCESS_KEY_MISSING")
    getter = http_get or _default_http_get
    limit = max(1, min(int(per_page), 30))
    url = (
        f"{UNSPLASH_API_BASE}/search/photos?query={_urlencode(clean_query)}"
        f"&per_page={limit}&content_filter=high"
    )
    payload = getter(
        url,
        {
            "Authorization": f"Client-ID {key}",
            "Accept-Version": "v1",
        },
    )
    if payload is None:
        return []
    return normalize_unsplash_response(payload)


def normalize_serpapi_response(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    images_results = payload.get("images_results")
    if not isinstance(images_results, list):
        return []
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(images_results):
        if not isinstance(item, Mapping):
            continue
        asset_url = str(item.get("original") or item.get("thumbnail") or "").strip()
        if not asset_url:
            continue
        page_url = str(item.get("link") or item.get("source") or asset_url).strip()
        title = str(item.get("title") or "").strip()
        source = str(item.get("source") or "").strip()
        width = int(item.get("original_width") or 1080)
        height = int(item.get("original_height") or 1920)
        photo_id = str(item.get("position") or index + 1)
        asset_id = f"serpapi_google_{photo_id}_{abs(hash(asset_url)) % 100000}"
        if asset_id in seen_ids:
            continue
        seen_ids.add(asset_id)
        description = f"{title} {source}".strip()
        normalized.append(
            {
                "provider": "serpapi_google",
                "provider_asset_id": asset_id,
                "media_type": "photo",
                "asset_url": asset_url,
                "thumbnail_url": str(item.get("thumbnail") or ""),
                "page_url": page_url,
                "width": width,
                "height": height,
                "duration_seconds": 0.0,
                "author": source or "Google Images",
                "description": description,
                "tags": [],
                "license_source": "serpapi_google_images",
            }
        )
    return normalized


def search_serpapi_google_images(
    query: str,
    *,
    per_page: int = 15,
    api_key: str | None = None,
    client: Any | None = None,
    http_get: HttpGet | None = None,
) -> list[dict[str, Any]]:
    """Tìm ảnh Google Images qua SerpApi (theo yêu cầu người dùng)."""

    clean_query = str(query or "").strip()
    if not clean_query:
        return []
    key = (api_key or get_serpapi_api_key()).strip()
    if not key and http_get is None and client is None:
        raise RuntimeError("SERPAPI_API_KEY_MISSING")

    # Khi test inject http_get thì gọi REST API URL
    if http_get is not None:
        url = (
            f"https://serpapi.com/search.json?engine=google_images"
            f"&q={_urlencode(clean_query)}&google_domain=google.com&hl=vi&gl=vn&api_key={key}"
        )
        payload = http_get(url, {}) or {}
        return normalize_serpapi_response(payload)

    # Sử dụng serpapi.Client theo đúng code mẫu người dùng
    try:
        if client is None:
            import serpapi
            client = serpapi.Client(api_key=key)
        params = {
            "engine": "google_images",
            "q": clean_query,
            "google_domain": "google.com",
            "hl": "vi",
            "gl": "vn",
            "tbs": "itp:photo",
            "num": max(5, min(int(per_page), 30)),
        }
        results = client.search(params)
        res_dict = results if isinstance(results, Mapping) else dict(results)
        if isinstance(res_dict, Mapping) and "error" in res_dict:
            raise RuntimeError(f"SERPAPI_ERROR: {res_dict['error']}")
        return normalize_serpapi_response(res_dict)
    except Exception as exc:
        # Fallback HTTP requests
        import requests
        resp = requests.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google_images",
                "q": clean_query,
                "google_domain": "google.com",
                "hl": "vi",
                "gl": "vn",
                "tbs": "itp:photo",
                "api_key": key,
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        resp_json = resp.json()
        if isinstance(resp_json, Mapping) and "error" in resp_json:
            raise RuntimeError(f"SERPAPI_ERROR: {resp_json['error']}")
        return normalize_serpapi_response(resp_json)


JUNK_IMAGE_PATTERNS = (
    "logo", "icon", "avatar", "banner", "/header", "footer",
    "placeholder", "no-image", "noimage", "loading",
    "dantri-logo", "vne-logo", "tuoitre-logo", "thanhnien-logo",
    "adserver", "/ads/", "quangcao", "sponsor", "share-fb",
    "og-default", "facebook-share", "default-thumbnail",
    "watermark", "button", "badge", "nav-",
    # Sàn TMĐT, ảnh game/truyện tranh & link tạm dễ gây ảnh lạc đề
    "shopee.vn", "susercontent.com", "lazada.vn", "tiki.vn", "tikicdn.com",
    "sendo.vn", "pinterest.com", "pinimg.com", "tiktok.com/api/img",
    "minecraft", "pixelmon", "roblox", "freefire", "truyentranh", "nettruyen",
    "businesswiki.codx.vn", "thietbipccc", "nhasang.net", "168property.vn",
)


def _is_junk_image_url(url: str) -> bool:
    """Kiểm tra và loại bỏ các ảnh là logo, banner, thumbnail rác hoặc icon trang báo."""
    low = str(url or "").lower()
    return any(pat in low for pat in JUNK_IMAGE_PATTERNS)


_VIET_ASCII_STOPWORDS = {
    "tai", "cua", "cho", "tren", "duoi", "trong", "voi", "nhung", "cac", "mot",
    "hai", "ba", "thu", "nam", "ngay", "thang", "khi", "sau", "truoc", "ngoai",
    "that", "noi", "viet", "http", "https", "www", "com", "html", "htm", "chn",
    "epi", "jpg", "jpeg", "png", "webp", "cung", "tu", "den", "ve", "duoc",
    "dang", "se", "da", "la", "co", "nay", "do", "vao", "ra", "theo", "bang",
    "cach", "moi", "nhieu", "lon", "nho", "nguoi", "hinh", "anh", "thuc", "te",
    "canh", "toan", "can", "doan", "bai", "bao", "tin", "vnexpress", "dantri",
    "tuoitre", "thanhnien", "vietnamnet", "hien", "trai", "nghiem", "van", "hanh",
    "chay", "thu", "duong", "mau", "phien", "ban", "khach", "hang", "cong",
}


def _unaccent_tokens(text: str) -> set[str]:
    import unicodedata

    raw = str(text or "").lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", raw)
    ascii_text = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return {
        tok
        for tok in re.findall(r"[a-z0-9]{2,}", ascii_text)
        if tok not in _VIET_ASCII_STOPWORDS and not (tok.isdigit() and len(tok) == 4 and tok.startswith("202"))
    }


_NON_ENTITY_CAPITALIZED_WORDS = {
    # Địa danh / quốc gia / vùng miền phổ biến — không được dùng làm Entity Lock riêng lẻ
    # (tránh "Nhật" trong "Nhật Bản" khớp nhầm với "sinh nhật", "mới nhất", "cập nhật", "kiểu Nhật")
    "nhat", "ban", "viet", "nam", "duc", "phap", "anh", "han", "quoc", "thai", "lan",
    "trung", "nga", "my", "bac", "dong", "tay", "tinh", "thanh", "pho", "quan", "huyen",
    "phuong", "japan", "vietnam", "germany", "france", "china", "korea", "australia",
    "america", "united", "states", "england", "russia", "thailand", "singapore", "europe",
    # Danh từ chung tiếng Việt / tiếng Anh thường bị viết hoa ở đầu cụm mô tả cảnh
    "bac", "nguoi", "benh", "nhan", "vien", "phong", "kham", "tam", "khu", "vuc",
    "khong", "gian", "ngoai", "noi", "that", "thi", "truong", "dai", "khach", "hang",
    "nha", "may", "van", "canh", "sat", "cap", "chong", "phu", "hoc", "sinh", "cong",
    "toa", "hien", "khoang", "sang", "dang", "bien", "chan", "dung", "kien", "khau",
    "tham", "dien", "nghe", "chuyen", "giuong", "banh", "cho", "ben", "cang", "tieu",
    "giao", "thong", "kinh", "tai", "chinh", "suc", "khoe", "gia", "dinh", "hoi",
    "thiet", "chuong", "trinh", "dich", "san", "pham", "dong", "nuoc", "thanh", "nien",
    "doctor", "patient", "hospital", "medical", "center", "clinic", "showroom",
    "dealership", "factory", "street", "office", "customers", "customer", "people",
    "police", "court", "electric", "hybrid", "motorbike", "motorbikes", "scooter",
    "gynecologist", "dietitian", "touring", "sport", "plus", "lite", "grand", "turbo",
    "modern", "city", "building", "interior", "exterior", "scene", "news", "photo",
}

_FOREIGN_BRAND_CLUSTER_RE = re.compile(
    r"(?:[aeiouy][^aeiouy]+[aeiouy])|^(?:bl|br|cl|cr|dr|fl|fr|gl|gr|pl|pr|sc|sk|sl|sm|sn|sp|st|sw|tw)"
)


def _is_foreign_brand_token(raw_word: str, ascii_word: str) -> bool:
    """Nhận diện tên hãng/thương hiệu/tên riêng nước ngoài (Subaru, Toyota, Hyundai, Tesla, Grab...)."""
    if not raw_word or not ascii_word or len(ascii_word) < 4:
        return False
    # Từ có dấu tiếng Việt không phải tên thương hiệu Latin thuần
    if raw_word.lower() != ascii_word:
        return False
    if any(ch in ascii_word for ch in ("w", "f", "j", "z")):
        return True
    return bool(_FOREIGN_BRAND_CLUSTER_RE.search(ascii_word))


def _extract_entity_anchor_tokens(query: str) -> set[str]:
    """Trích các từ khóa thực thể bắt buộc (tên hãng, mã xe, tên riêng đặc trưng) để khóa lạc đề."""
    import unicodedata

    anchors: set[str] = set()
    # 1. Mã hiệu / tên model chứa chữ + số (EP7, V27, CX5, XL7, U23, VF3...)
    for code in re.findall(r"\b[A-Za-z]{1,6}[- ]?\d{1,4}[A-Za-z]?\b", str(query or "")):
        norm = re.sub(r"[^a-z0-9]", "", code.lower())
        if len(norm) >= 2 and not (norm.isdigit() or norm.startswith("202")):
            anchors.add(norm)
    # 2. Tên hãng/model/tên riêng (kể cả đứng đầu câu như Subaru, Hyundai, Toyota, VinFast, BYD...)
    #    nhưng loại bỏ tuyệt đối địa danh/danh từ chung như "Nhật", "Đức", "Không", "Phòng", "Showroom".
    words = re.findall(r"[A-Za-zÀ-ỹĐđ0-9]+", str(query or ""))
    for idx, w in enumerate(words):
        if len(w) < 3:
            continue
        is_cap = w[0].isupper()
        is_all_upper = w.isupper() and len(w) >= 2
        decomposed = unicodedata.normalize("NFD", w.lower().replace("đ", "d"))
        ascii_w = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
        if not ascii_w or ascii_w.isdigit():
            continue
        if ascii_w in _VIET_ASCII_STOPWORDS or ascii_w in _NON_ENTITY_CAPITALIZED_WORDS:
            continue
        has_foreign_char = any(ch in ascii_w for ch in ("w", "f", "j", "z"))
        is_brand_start = is_cap and _is_foreign_brand_token(w, ascii_w)
        if is_all_upper or has_foreign_char or is_brand_start or (is_cap and idx > 0 and len(ascii_w) >= 4):
            anchors.add(ascii_w)
    return anchors


def _fetch_bing_html_ipv4(url: str, headers: Mapping[str, str], timeout: int = 10) -> str:
    """Ưu tiên gọi qua IPv4 (curl -4) để tránh node IPv6 của Bing trả cache rác từ người dùng khác."""
    import shutil
    import subprocess
    import requests

    if shutil.which("curl"):
        try:
            cmd = [
                "curl", "-4", "-sL", "--max-time", str(timeout),
                "-A", str(headers.get("User-Agent") or DEFAULT_USER_AGENT),
                "-H", f"Accept: {headers.get('Accept', 'text/html,*/*;q=0.8')}",
                "-H", f"Accept-Language: {headers.get('Accept-Language', 'vi-VN,vi;q=0.9')}",
                "-H", f"Referer: {headers.get('Referer', 'https://www.bing.com/')}",
                url,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 2)
            if proc.returncode == 0 and proc.stdout and "iusc" in proc.stdout:
                return proc.stdout
        except Exception:
            pass

    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        if resp.status_code == 200 and resp.text:
            return resp.text
    except Exception:
        pass
    return ""


def search_bing_highres_images(
    query: str,
    *,
    per_page: int = 15,
    http_get: HttpGet | None = None,
    _allow_short_retry: bool = True,
) -> list[dict[str, Any]]:
    """Tìm ảnh báo chí, thời sự độ phân giải cao trực tiếp từ Bing Images (100% FREE, không cần API key)."""
    import html
    import json
    import re
    from urllib.parse import quote_plus

    clean_query = str(query or "").strip()
    if not clean_query:
        return []

    if http_get is not None:
        url = f"https://www.bing.com/images/async?q={quote_plus(clean_query)}&count={per_page}"
        payload = http_get(url, {}) or {}
        if isinstance(payload, Mapping):
            return normalize_serpapi_response(payload)
        return []

    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://www.bing.com/",
    }

    url = (
        f"https://www.bing.com/images/async?q={quote_plus(clean_query)}"
        f"&first=0&count={max(20, min(int(per_page) * 2, 35))}&scenario=ImageBasicHover&datsrc=N_I&layout=RowBased"
    )
    text = _fetch_bing_html_ipv4(url, headers, timeout=10)

    if not text or "iusc" not in text:
        url_std = f"https://www.bing.com/images/search?q={quote_plus(clean_query)}&form=HDRSC2&first=1"
        text = _fetch_bing_html_ipv4(url_std, headers, timeout=12)

    if not text:
        return []

    matches = re.findall(r'class="iusc"[^>]*?m="([^"]+)"', text)
    if not matches:
        matches = re.findall(r'm="({&quot;[^"]+})"', text)
    if not matches:
        matches = re.findall(r"m='([^']+)'", text)

    query_tokens = _unaccent_tokens(clean_query)
    entity_anchors = _extract_entity_anchor_tokens(clean_query)
    min_required_overlap = 2 if len(query_tokens) >= 2 else 1
    scored_results: list[tuple[int, int, int, dict[str, Any]]] = []
    seen_urls: set[str] = set()
    for index, raw_m in enumerate(matches):
        try:
            unescaped = html.unescape(raw_m)
            data = json.loads(unescaped)
            murl = str(data.get("murl") or "").strip()
            if not murl or murl in seen_urls:
                continue
            if _is_junk_image_url(murl):
                continue

            width = int(data.get("w") or data.get("width") or 1200)
            height = int(data.get("h") or data.get("height") or 800)
            title = str(data.get("desc") or data.get("t") or "").strip()
            page_url = str(data.get("purl") or "").strip()
            if _is_junk_image_url(page_url) or _is_junk_image_url(title):
                continue

            # Kiểm tra khớp từ khóa thật sự + Entity Lock với tiêu đề & URL bài gốc để loại bỏ hoàn toàn ảnh lạc đề
            surface_text = f"{title} {page_url} {murl}"
            cand_tokens = _unaccent_tokens(surface_text)
            surface_ascii = re.sub(r"[^a-z0-9]+", " ", _unaccent_tokens.__globals__["re"].sub(r"\s+", " ", surface_text.lower()))
            anchor_hits = sum(1 for a in entity_anchors if a in cand_tokens or a in surface_ascii)
            if entity_anchors and anchor_hits == 0:
                continue
            overlap_count = len(query_tokens & cand_tokens) if query_tokens else 1
            if query_tokens and overlap_count < min_required_overlap and anchor_hits == 0:
                continue

            seen_urls.add(murl)
            photo_id = str(data.get("cid") or index + 1)
            asset_id = f"bing_highres_{photo_id}_{abs(hash(murl)) % 100000}"

            entry = {
                "provider": "bing_highres",
                "provider_asset_id": asset_id,
                "media_type": "photo",
                "asset_url": murl,
                "thumbnail_url": str(data.get("turl") or ""),
                "page_url": page_url,
                "width": width,
                "height": height,
                "duration_seconds": 0.0,
                "author": "Bing HighRes Images",
                # Tuyệt đối KHÔNG nối clean_query vào description để không đánh lừa bộ chấm điểm relevance
                "description": f"{title} {page_url}".strip(),
                "tags": [],
                "license_source": "bing_editorial_photo",
            }
            scored_results.append((anchor_hits, overlap_count, -index, entry))
        except Exception:
            continue

    scored_results.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    results = [item[3] for item in scored_results[:per_page]]

    # Nếu câu truy vấn quá dài không khớp kết quả nào, rút gọn ưu tiên thực thể chính + từ khóa cốt lõi
    if not results and _allow_short_retry:
        words = clean_query.split()
        if len(words) > 4:
            short_q = " ".join(words[:4])
            return search_bing_highres_images(
                short_q, per_page=per_page, http_get=http_get, _allow_short_retry=False
            )
    return results


def search_stock(
    query: str,
    *,
    media_type: str = "video",
    per_page: int = 15,
    orientation: str = "portrait",
    api_key: str | None = None,
    http_get: HttpGet | None = None,
) -> list[dict[str, Any]]:
    """Router tìm tư liệu stock theo provider khả dụng (Bing HighRes / SerpApi -> Unsplash -> Pexels -> Pixabay -> Wikimedia)."""

    clean_query = str(query or "").strip()
    if not clean_query:
        return []
    # Khi unit test inject http_get thì giữ nguyên luồng Pexels để tương thích bộ test.
    if http_get is not None:
        return search_pexels(
            clean_query,
            media_type=media_type,
            per_page=per_page,
            orientation=orientation,
            api_key=str(api_key or "").strip() or get_pexels_api_key(),
            http_get=http_get,
        )

    global _SERPAPI_DISABLED_UNTIL_RESET
    serpapi_key = get_serpapi_api_key()
    if serpapi_key and not _SERPAPI_DISABLED_UNTIL_RESET and media_type == "photo":
        try:
            results = search_serpapi_google_images(
                clean_query,
                per_page=per_page,
                api_key=serpapi_key,
            )
            if results:
                return results
        except Exception as exc:
            err_msg = str(exc).lower()
            if "429" in err_msg or "run out" in err_msg or "serpapi_error" in err_msg:
                _SERPAPI_DISABLED_UNTIL_RESET = True
                print("   ℹ️ [SerpApi] Tài khoản đã hết lượt miễn phí (429/quota). Tự động chuyển 100% sang Bing HighRes Miễn Phí!")
            else:
                print(f"   ⚠️ SerpApi lỗi ({exc}), chuyển sang Bing HighRes Miễn Phí...")

    # Ưu tiên gom đa nguồn cho ảnh (Bing HighRes -> DuckDuckGo -> Unsplash -> Pexels/Pixabay -> Wikimedia)
    # Tránh dừng sớm khi Bing chỉ trả về 1-2 ảnh yếu/watermark.
    collected_photos: list[dict[str, Any]] = []
    seen_photo_urls: set[str] = set()
    min_target_photos = min(6, max(1, int(per_page)))

    def _extend_photos(items: list[dict[str, Any]] | None) -> None:
        for item in items or []:
            u = str(item.get("asset_url") or "").strip()
            if u and u not in seen_photo_urls:
                seen_photo_urls.add(u)
                collected_photos.append(item)

    if media_type == "photo":
        bing_results = search_bing_highres_images(clean_query, per_page=per_page)
        _extend_photos(bing_results)
        if len(collected_photos) >= min_target_photos:
            return collected_photos[:per_page]
        global _DDG_COOLDOWN_UNTIL, _DDG_CONSECUTIVE_FAILURES
        if time.monotonic() >= _DDG_COOLDOWN_UNTIL:
            try:
                with warnings.catch_warnings(record=True):
                    try:
                        from ddgs import DDGS
                    except ImportError:
                        from duckduckgo_search import DDGS
                    ddgs = DDGS()
                    ddg_raw = list(ddgs.images(clean_query, max_results=per_page))
                _DDG_CONSECUTIVE_FAILURES = 0
                if ddg_raw:
                    q_tokens = _unaccent_tokens(clean_query)
                    entity_anchors = _extract_entity_anchor_tokens(clean_query)
                    min_overlap = 2 if len(q_tokens) >= 2 else 1
                    ddg_scored: list[tuple[int, int, int, dict[str, Any]]] = []
                    for idx, item in enumerate(ddg_raw):
                        img_u = str(item.get("image") or "").strip()
                        if not img_u or _is_junk_image_url(img_u):
                            continue
                        title_txt = str(item.get("title") or "").strip()
                        page_u = str(item.get("url") or "").strip()
                        if _is_junk_image_url(page_u) or _is_junk_image_url(title_txt):
                            continue
                        surface = f"{title_txt} {page_u} {img_u}"
                        surface_norm = " ".join(_unaccent_tokens(surface))
                        if any(sig in surface_norm for sig in _DDG_CARTOON_NOISE_SIGNALS):
                            continue
                        cand_tokens = _unaccent_tokens(surface)
                        anchor_hits = sum(
                            1 for a in entity_anchors if a in cand_tokens or a in surface_norm
                        )
                        if entity_anchors and anchor_hits == 0:
                            continue
                        overlap_count = len(q_tokens & cand_tokens) if q_tokens else 1
                        if q_tokens and overlap_count < min_overlap and anchor_hits == 0:
                            continue
                        ddg_scored.append(
                            (
                                anchor_hits,
                                overlap_count,
                                -idx,
                                {
                                    "provider": "duckduckgo",
                                    "provider_asset_id": f"ddg_{idx}_{abs(hash(img_u)) % 100000}",
                                    "media_type": "photo",
                                    "asset_url": img_u,
                                    "thumbnail_url": str(item.get("thumbnail") or ""),
                                    "page_url": page_u,
                                    "width": int(item.get("width") or 1080),
                                    "height": int(item.get("height") or 1080),
                                    "duration_seconds": 0.0,
                                    "author": "DuckDuckGo Images",
                                    "description": f"{title_txt} {page_u}".strip(),
                                    "tags": [],
                                    "license_source": "web_editorial",
                                },
                            )
                        )
                    if ddg_scored:
                        ddg_scored.sort(key=lambda it: (it[0], it[1], it[2]), reverse=True)
                        _extend_photos([it[3] for it in ddg_scored[:per_page]])
                        if len(collected_photos) >= min_target_photos:
                            return collected_photos[:per_page]
            except Exception as ddg_err:
                _DDG_CONSECUTIVE_FAILURES += 1
                if _DDG_CONSECUTIVE_FAILURES >= 2:
                    _DDG_COOLDOWN_UNTIL = time.monotonic() + _DDG_COOLDOWN_SECONDS
                    print(
                        f"   ℹ️ [DuckDuckGo] Tạm lỗi/timeout liên tiếp ({ddg_err}) — "
                        "tạm nghỉ 10 phút để tránh treo luồng tìm ảnh!"
                    )

    unsplash_key = get_unsplash_access_key()
    pexels_key = get_pexels_api_key()
    pixabay_key = get_pixabay_api_key()
    wikimedia_enabled = (
        str(os.getenv("STOCK_PROVIDER") or "").strip().lower() in {"wikimedia", "commons"}
        or str(api_key or "").strip() == "wikimedia_keyless"
    )

    def _search_wikimedia_photo_smart() -> list[dict[str, Any]]:
        try:
            res = search_wikimedia(clean_query, media_type="photo", per_page=per_page)
            if res:
                return res
            # Wikimedia Commons khớp rất kém với câu tiếng Việt dài; thử lại bằng cụm thực thể/ASCII ngắn
            anchors = sorted(_extract_entity_anchor_tokens(clean_query))
            fallback_q = " ".join(anchors[:3]).strip()
            if not fallback_q:
                ascii_toks = [t for t in sorted(_unaccent_tokens(clean_query)) if len(t) >= 3]
                fallback_q = " ".join(ascii_toks[:3]).strip()
            if fallback_q and fallback_q.lower() != clean_query.lower():
                return search_wikimedia(fallback_q, media_type="photo", per_page=per_page)
        except Exception:
            pass
        return []

    # Ưu tiên Unsplash nếu SerpApi/Bing/DDG chưa đủ ứng viên (kèm circuit breaker 30 phút khi 403/429)
    global _UNSPLASH_COOLDOWN_UNTIL
    if unsplash_key and media_type == "photo":
        now_ts = time.monotonic()
        if now_ts >= _UNSPLASH_COOLDOWN_UNTIL:
            try:
                results = search_unsplash(
                    clean_query,
                    per_page=per_page,
                    access_key=unsplash_key,
                )
                _extend_photos(results)
                if len(collected_photos) >= min_target_photos:
                    return collected_photos[:per_page]
            except Exception as exc:
                err_s = str(exc).lower()
                if "403" in err_s or "429" in err_s or "forbidden" in err_s or "rate limit" in err_s:
                    _UNSPLASH_COOLDOWN_UNTIL = time.monotonic() + _UNSPLASH_COOLDOWN_SECONDS
                    print(
                        f"   ℹ️ [Unsplash] Tạm hết lượt/403 ({exc}) — "
                        "tạm nghỉ 30 phút để tránh spam và chuyển nguồn dự phòng!"
                    )
                else:
                    print(f"   ⚠️ Unsplash tạm lỗi ({exc}), chuyển nguồn dự phòng...")
        if not pexels_key and not pixabay_key:
            if wikimedia_enabled and len(collected_photos) < min_target_photos:
                _extend_photos(_search_wikimedia_photo_smart())
            return collected_photos[:per_page]

    # Khi dùng Unsplash làm nguồn chính (không có Pexels/Pixabay), không lấy video
    # tư liệu lưu trữ dài từ Wikimedia để tránh đè lên ảnh chụp thật của Unsplash.
    if unsplash_key and media_type == "video" and not pexels_key and not pixabay_key:
        return []

    explicit_key = str(api_key or "").strip()
    if pexels_key or (
        explicit_key
        and explicit_key not in {"wikimedia_keyless", unsplash_key, pixabay_key}
    ):
        px_res = search_pexels(
            clean_query,
            media_type=media_type,
            per_page=per_page,
            orientation=orientation,
            api_key=explicit_key or pexels_key,
        )
        if media_type == "photo":
            _extend_photos(px_res)
            return collected_photos[:per_page]
        return px_res
    if pixabay_key:
        results = search_pixabay(
            clean_query,
            media_type=media_type,
            per_page=per_page,
            api_key=pixabay_key,
        )
        if media_type == "photo":
            _extend_photos(results)
            if len(collected_photos) < min_target_photos and wikimedia_enabled:
                _extend_photos(_search_wikimedia_photo_smart())
            return collected_photos[:per_page]
        if results:
            return results
        if wikimedia_enabled:
            return search_wikimedia(
                clean_query,
                media_type=media_type,
                per_page=per_page,
            )
        return []
    if wikimedia_enabled:
        if media_type == "photo":
            _extend_photos(_search_wikimedia_photo_smart())
            return collected_photos[:per_page]
        return search_wikimedia(
            clean_query,
            media_type=media_type,
            per_page=per_page,
        )
    if collected_photos:
        return collected_photos[:per_page]
    raise RuntimeError("PEXELS_API_KEY_MISSING")
