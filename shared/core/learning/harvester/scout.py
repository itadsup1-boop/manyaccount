"""URL normalization, P3 relative viral scoring, and competitor market-fit filtering."""

from __future__ import annotations

import hashlib
import json
import math
import re
import statistics
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Mapping

from shared.core.learning.harvester.constants import *  # noqa: F401, F403
from shared.core.learning.knowledge_vault import (
    GLOBAL_CHANNEL_ID,
    _clean_channel_id,
    detect_topic_domains,
)


def _is_on_topic_for_channel(channel_id: str, title: str, text_preview: str = "") -> bool:
    """Chặn bài báo RSS lệch ngành lọt vào Kho Tri Thức của kênh chuyên biệt."""
    cid = _clean_channel_id(channel_id)
    if not cid or cid == GLOBAL_CHANNEL_ID or cid.lower() == "adsupnews":
        return True
    try:
        from shared.core.channels.router import route_vnego_video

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

    # 0) P0 Mandatory Domestic Life Scope Gate — Scout & KnowledgeHarvester NEVER harvest
    # political, state-agency, policy, law, fine, court/legal, or non-Vietnam content!
    from shared.core.editorial.domestic_scope import (
        evaluate_domestic_life_scope,
        evaluate_source_category_scope,
    )

    if src and clean_url:
        cat_fit = evaluate_source_category_scope(
            url=clean_url,
            category=str(src.get("topic") or ""),
            label=str(src.get("label") or ""),
            source_type=str(src.get("source_type") or ""),
        )
        if not cat_fit.passed:
            return {
                "passed": False,
                "reason": "out_of_domestic_scope_category",
                "detail": cat_fit.reason,
                "detected_country": str(src.get("country") or "VN").upper(),
                "detected_language": str(src.get("language") or "vi").lower(),
                "detected_domains": [],
            }
    if title or text:
        item_scope = evaluate_domestic_life_scope(
            title=str(title or ""),
            body=str(text or "")[:2000],
            url=clean_url,
            source_type=str(src.get("source_type") or "scout"),
            stage="hermes_learning",
        )
        if item_scope.decision != "ALLOW":
            return {
                "passed": False,
                "reason": ("outside_vietnam_market" if item_scope.primary_category == "foreign_or_non_vietnam"
                           else f"out_of_domestic_scope:{item_scope.primary_category}"),
                "detail": item_scope.reason,
                "detected_country": str(src.get("country") or "VN").upper(),
                "detected_language": str(src.get("language") or "vi").lower(),
                "detected_domains": [],
            }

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
