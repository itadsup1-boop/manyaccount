"""Thu thập chỉ số hiệu suất từ TikTok Analytics Dashboard (http://127.0.0.1:4000)
và khớp ngược với Sổ cái sản xuất (Production Ledger) cho toàn bộ các nguồn nội dung.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import statistics
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

VN_TZ = timezone(timedelta(hours=7))

from shared.core.production_ledger import (
    DEFAULT_LEDGER_PATH,
    extract_content_tags,
    load_historical_candidates_for_channel,
    normalize_match_text,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SYNCED_METRICS_PATH = PROJECT_ROOT / "data" / "analytics_synced_snapshots.json"
DEFAULT_ANALYTICS_BASE_URL = "http://127.0.0.1:4000"

# Bảng ánh xạ chuẩn giữa id_tiktok trên Adsup Central Hub <-> username/channelId trên TikTok Analytics Dashboard
HUB_TO_ANALYTICS_CHANNELS: dict[str, dict[str, str]] = {
    "Adsupnews": {
        "username": "adsup.news_",
        "channel_id": "cmqbrye080001pf9kr9jakgm3",
        "display_name": "Adsup News",
    },
    "adsup_sport": {
        "username": "adsup_sport8",
        "channel_id": "cmv4kvtqw0qi05tyd02a9i4em",
        "display_name": "Adsup Sport",
    },
    "gbn.car.24h": {
        "username": "gbn.car.24h",
        "channel_id": "cmqyl1t4j0kb214di0c47z0d0",
        "display_name": "Tin tức xe hơi 24h",
    },
    "tintucthammy24h": {
        "username": "tintucthammy24h",
        "channel_id": "cmqbuteus0000ht1apnq95ptc",
        "display_name": "Thẩm mỹ 24h",
    },
    "showbiz124h": {
        "username": "showbiz124h",
        "channel_id": "cmqbteqal007ucr0vz9nx3rad",
        "display_name": "Showbiz24h News",
    },
    "taichinh24444h": {
        "username": "taichinh24444h",
        "channel_id": "cmqbry8cj0000pf9k6cw7snbz",
        "display_name": "Tài chính 24h",
    },
}


def get_analytics_base_url() -> str:
    return (
        os.environ.get("ANALYTICS_API_BASE_URL")
        or DEFAULT_ANALYTICS_BASE_URL
    ).strip().rstrip("/")


def _http_get_json(url: str, *, timeout: float = 15.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "AdsupCentralHub/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def _optional_int(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        val = float(value)
        return val if math.isfinite(val) else None
    except (TypeError, ValueError):
        return None


def _pick_first_present(sources: tuple[Mapping[str, Any], ...], keys: tuple[str, ...]) -> Any:
    for src in sources:
        if not isinstance(src, Mapping):
            continue
        for key in keys:
            if key in src and src.get(key) is not None and str(src.get(key)).strip() != "":
                return src.get(key)
    return None


def _to_int(value: Any) -> int:
    try:
        return max(0, int(float(value or 0)))
    except (TypeError, ValueError):
        return 0


def _to_float(value: Any) -> float:
    try:
        val = float(value or 0.0)
        return val if math.isfinite(val) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _median(values: list[float]) -> float:
    clean = [v for v in values if math.isfinite(v)]
    return float(statistics.median(clean)) if clean else 0.0


def _title_tokens(text: Any) -> set[str]:
    norm = normalize_match_text(text)
    return {tok for tok in norm.split() if len(tok) >= 2}


def _match_score(analytics_title: str, ledger_item: Mapping[str, Any]) -> float:
    """Tính độ khớp giữa tiêu đề video trên TikTok và bản ghi sản xuất trong Ledger."""
    a_norm = normalize_match_text(analytics_title)
    if not a_norm:
        return 0.0
    candidates = [
        normalize_match_text(ledger_item.get("title_tiktok")),
        normalize_match_text(ledger_item.get("hook")),
    ]
    best = 0.0
    a_tokens = _title_tokens(a_norm)
    for cand in candidates:
        if not cand:
            continue
        if a_norm == cand:
            return 1.0
        if len(cand) >= 15 and (cand in a_norm or a_norm in cand):
            best = max(best, 0.9)
            continue
        c_tokens = _title_tokens(cand)
        if not a_tokens or not c_tokens:
            continue
        inter = len(a_tokens & c_tokens)
        if inter < 3:
            continue
        jaccard = inter / len(a_tokens | c_tokens)
        overlap = inter / min(len(a_tokens), len(c_tokens))
        score = max(jaccard, overlap * 0.85)
        best = max(best, score)
    return round(best, 4)


def compute_public_video_score(
    video: Mapping[str, Any],
    *,
    channel_median_views: float,
    channel_median_growth24h: float,
) -> float:
    """Chấm điểm hiệu suất chống ngoại lệ (0..100) cho dữ liệu công khai từ Analytics API.

    - 45% hiệu suất view tương đối so với trung vị kênh (nén log chống 1 bài viral ảo)
    - 15% tốc độ tăng trưởng 24h (growth24h.views)
    - 20% tỷ lệ share / 1.000 view
    - 10% tỷ lệ comment / 1.000 view
    - 10% tỷ lệ like / 1.000 view
    """
    views = _to_int(video.get("views"))
    if views <= 0:
        return 0.0
    likes = _to_int(video.get("likes"))
    comments = _to_int(video.get("comments"))
    shares = _to_int(video.get("shares"))
    growth24h_views = _to_int(video.get("growth24h_views"))

    baseline_views = max(100.0, float(channel_median_views or 0.0))
    rel_views = views / baseline_views
    # rel_views=1.0 -> ~22.5/45; rel_views=3.0 -> ~36/45; rel_views>=8.0 -> 45/45
    views_component = min(45.0, (math.log1p(rel_views) / math.log1p(8.0)) * 45.0)

    baseline_g24 = max(50.0, float(channel_median_growth24h or 0.0))
    if growth24h_views > 0:
        rel_g24 = growth24h_views / baseline_g24
        growth_component = min(15.0, (math.log1p(rel_g24) / math.log1p(5.0)) * 15.0)
    else:
        growth_component = min(15.0, views_component / 3.0)

    shares_per_1000 = min(50.0, (shares / views) * 1000.0)
    comments_per_1000 = min(30.0, (comments / views) * 1000.0)
    likes_per_1000 = min(150.0, (likes / views) * 1000.0)

    share_component = min(20.0, (shares_per_1000 / 15.0) * 20.0)
    comment_component = min(10.0, (comments_per_1000 / 8.0) * 10.0)
    like_component = min(10.0, (likes_per_1000 / 80.0) * 10.0)

    total = views_component + growth_component + share_component + comment_component + like_component
    return round(min(100.0, max(0.0, total)), 2)


def normalize_analytics_videos(
    raw_videos: list[Mapping[str, Any]],
    hub_channel_id: str,
    ledger_items: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Chuẩn hóa danh sách video từ `/api/videos` và khớp ngược metadata sản xuất."""
    ledger_items = ledger_items or []
    normalized: list[dict[str, Any]] = []

    for raw in raw_videos or []:
        if not isinstance(raw, Mapping):
            continue
        status = str(raw.get("sourceStatus") or "active").strip().lower()
        if status not in {"active", ""}:
            continue
        snap = raw.get("latestSnapshot") if isinstance(raw.get("latestSnapshot"), Mapping) else {}
        g24 = raw.get("growth24h") if isinstance(raw.get("growth24h"), Mapping) else {}
        g12 = raw.get("growth12h") if isinstance(raw.get("growth12h"), Mapping) else {}
        views = _to_int(snap.get("viewCount") if snap else raw.get("viewCount") or raw.get("views"))
        likes = _to_int(snap.get("likeCount") if snap else raw.get("likeCount") or raw.get("likes"))
        comments = _to_int(snap.get("commentCount") if snap else raw.get("commentCount") or raw.get("comments"))
        shares = _to_int(snap.get("shareCount") if snap else raw.get("shareCount") or raw.get("shares"))
        title = str(
            raw.get("title")
            or raw.get("caption")
            or raw.get("desc")
            or raw.get("description")
            or raw.get("videoTitle")
            or raw.get("text")
            or ""
        ).strip()
        posted_at = str(raw.get("postedAt") or raw.get("createdAt") or "").strip()

        # Khớp với Sổ cái sản xuất: ưu tiên khóa định danh chính xác (video_id / content_id / source_url)
        # trước khi mới fallback khớp mờ theo tiêu đề (fuzzy_title).
        raw_video_id = str(
            raw.get("id") or raw.get("tiktokVideoId") or raw.get("videoId") or ""
        ).strip()
        raw_content_id = str(raw.get("content_id") or raw.get("contentId") or "").strip()
        raw_video_url = str(raw.get("videoUrl") or raw.get("url") or "").strip()

        best_match: dict[str, Any] | None = None
        best_score = 0.0
        match_method = "unmatched"
        for cand in ledger_items:
            cand_vid = str(cand.get("video_id") or "").strip()
            cand_cid = str(cand.get("content_id") or "").strip()
            cand_url = str(cand.get("source_url") or "").strip()
            if (raw_content_id and cand_cid and raw_content_id == cand_cid) or (
                raw_video_id and cand_vid and raw_video_id == cand_vid
            ) or (raw_video_url and cand_url and raw_video_url == cand_url):
                best_match = cand
                best_score = 1.0
                match_method = "exact_id"
                break

        if best_match is None:
            for cand in ledger_items:
                ms = _match_score(title, cand)
                if ms > best_score:
                    best_score = ms
                    best_match = cand
            if best_score < 0.45:
                best_match = None
                best_score = 0.0
                match_method = "unmatched"
            else:
                match_method = "fuzzy_title"

        # Giữ trung thực None cho các chỉ số API công khai không cung cấp (tuyệt đối không ép về 0)
        metric_sources = (snap, raw)
        saves_val = _optional_int(_pick_first_present(metric_sources, ("saveCount", "collectCount", "saves")))
        follows_val = _optional_int(_pick_first_present(metric_sources, ("follows", "followersGained", "newFollowers")))
        retention_2s_val = _optional_float(_pick_first_present(metric_sources, ("retention_2s", "retention2s")))
        retention_6s_val = _optional_float(_pick_first_present(metric_sources, ("retention_6s", "retention6s")))
        avg_watch_val = _optional_float(
            _pick_first_present(metric_sources, ("average_watch_time", "averageWatchTime", "avgWatchTime"))
        )
        watched_full_val = _optional_float(
            _pick_first_present(metric_sources, ("watched_full_rate", "watchedFullRate", "completionRate"))
        )
        missing_fields = [
            field_name
            for field_name, val in (
                ("saves", saves_val),
                ("follows", follows_val),
                ("retention_2s", retention_2s_val),
                ("retention_6s", retention_6s_val),
                ("average_watch_time", avg_watch_val),
                ("watched_full_rate", watched_full_val),
            )
            if val is None
        ]

        matched_source_type = (
            str(best_match.get("source_type") or "").strip().lower()
            if best_match
            else "unattributed"
        )
        matched_hook = str(best_match.get("hook") or title) if best_match else title
        matched_script = str(best_match.get("script_voice") or "") if best_match else ""
        matched_story_type = str(best_match.get("story_type") or "") if best_match else ""
        matched_hook_type = str(best_match.get("hook_type") or "") if best_match else ""
        matched_edit_mode = str(best_match.get("edit_mode") or "") if best_match else ""
        matched_duration = _to_float(best_match.get("duration_sec")) if best_match else 0.0
        matched_tags = (
            dict(best_match.get("content_tags"))
            if best_match and isinstance(best_match.get("content_tags"), Mapping)
            else extract_content_tags(
                title_tiktok=title,
                hook=matched_hook,
                script_voice=matched_script,
                story_type=matched_story_type,
                hook_type=matched_hook_type,
                edit_mode=matched_edit_mode,
                have_frame=bool(best_match.get("have_frame")) if best_match else False,
                duration_sec=matched_duration,
                source_type=matched_source_type,
                channel_id=hub_channel_id,
            )
        )
        has_playbook_ver = bool(best_match and int(best_match.get("playbook_version") or 0) > 0)
        if match_method == "exact_id" and has_playbook_ver:
            prompt_attribution = "ledger_exact_id"
        elif match_method == "fuzzy_title" and has_playbook_ver:
            prompt_attribution = "ledger_fuzzy_title"
        else:
            prompt_attribution = "timestamp_inferred"

        normalized.append(
            {
                "video_id": raw_video_id,
                "channel_id": hub_channel_id,
                "title": title,
                "video_url": raw_video_url,
                "posted_at": posted_at,
                "views": views,
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "saves": saves_val,
                "follows": follows_val,
                "retention_2s": retention_2s_val,
                "retention_6s": retention_6s_val,
                "average_watch_time": avg_watch_val,
                "watched_full_rate": watched_full_val,
                "missing_fields": missing_fields,
                "growth12h_views": _to_int(g12.get("views")),
                "growth24h_views": _to_int(g24.get("views")),
                "growth24h_likes": _to_int(g24.get("likes")),
                "growth24h_comments": _to_int(g24.get("comments")),
                "growth24h_shares": _to_int(g24.get("shares")),
                "shares_per_1000": round((shares / views * 1000.0), 2) if views > 0 else 0.0,
                "comments_per_1000": round((comments / views * 1000.0), 2) if views > 0 else 0.0,
                "likes_per_1000": round((likes / views * 1000.0), 2) if views > 0 else 0.0,
                "matched": best_match is not None,
                "match_method": match_method,
                "match_confidence": round(best_score, 3) if best_match else 0.0,
                "playbook_version": int(best_match.get("playbook_version") or 0) if best_match else 0,
                "prompt_directive_version": (
                    int(best_match.get("prompt_directive_version") or 0) if best_match else 0
                ),
                "prompt_attribution": prompt_attribution,
                "source_type": matched_source_type,
                "source_name": str(best_match.get("source_name") or "") if best_match else "",
                "hook": matched_hook,
                "script_voice": matched_script,
                "story_type": matched_story_type,
                "hook_type": matched_tags.get("hook_type") or matched_hook_type,
                "tone": str(best_match.get("tone") or "") if best_match else "",
                "music_mood": str(best_match.get("music_mood") or "") if best_match else "",
                "edit_mode": matched_edit_mode,
                "duration_sec": matched_duration,
                "content_tags": matched_tags,
                "editorial_rubric_score": best_match.get("editorial_rubric_score") if best_match else None,
                "content_id": str(best_match.get("content_id") or raw_content_id) if best_match else raw_content_id,
            }
        )

    median_views = _median([float(v["views"]) for v in normalized if v["views"] > 0])
    median_g24 = _median([float(v["growth24h_views"]) for v in normalized if v["growth24h_views"] > 0])
    for item in normalized:
        item["performance_score"] = compute_public_video_score(
            item,
            channel_median_views=median_views,
            channel_median_growth24h=median_g24,
        )
    return normalized


def resolve_channel_mapping(base_url: str) -> dict[str, dict[str, str]]:
    """Kết hợp bảng ánh xạ cứng 6 kênh với danh sách động từ `GET /api/channels`."""
    mapping = {k: dict(v) for k, v in HUB_TO_ANALYTICS_CHANNELS.items()}
    try:
        remote_channels = _http_get_json(f"{base_url}/api/channels", timeout=8.0)
        if isinstance(remote_channels, list):
            by_username = {
                str(c.get("username") or "").strip().lower(): c
                for c in remote_channels
                if isinstance(c, Mapping)
            }
            for hub_id, info in mapping.items():
                uname = info["username"].lower()
                if uname in by_username:
                    rc = by_username[uname]
                    info["channel_id"] = str(rc.get("id") or info["channel_id"])
                    info["display_name"] = str(rc.get("displayName") or info["display_name"])
                    snap = rc.get("latestSnapshot") or {}
                    info["followers"] = str(_to_int(snap.get("followerCount")))
                    info["total_likes"] = str(_to_int(snap.get("totalLikeCount")))
                    info["snapshot_collected_at"] = str(snap.get("collectedAt") or "")
                    g12 = rc.get("growth12h") or {}
                    g24 = rc.get("growth24h") or {}
                    info["growth12h_followers"] = str(int(g12.get("followers", 0) or 0))
                    info["growth24h_followers"] = str(int(g24.get("followers", 0) or 0))
                    info["growth24h_likes"] = str(int(g24.get("likes", 0) or 0))
                    info["videos_posted_today"] = str(_to_int(rc.get("videosPostedToday")))
    except Exception:
        pass
    return mapping


def _fetch_daily_overview_series(
    resolved_base: str,
    analytics_cid: str,
    *,
    days: int = 14,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Fetch per-day growth (views, likes, comments, shares, followersGained) from Analytics API."""
    total_days = max(1, min(int(days or 14), 30))
    now_vn = (now_utc or datetime.now(timezone.utc)).astimezone(VN_TZ)
    dates = [
        (now_vn - timedelta(days=offset)).strftime("%Y-%m-%d")
        for offset in range(total_days - 1, -1, -1)
    ]

    def _fetch_one(day_str: str) -> dict[str, Any] | None:
        qs = urllib.parse.urlencode(
            {"channelId": analytics_cid, "startDate": day_str, "endDate": day_str}
        )
        try:
            ov = _http_get_json(f"{resolved_base}/api/dashboard/overview?{qs}", timeout=8.0)
            if not isinstance(ov, Mapping):
                return None
            return {
                "date": day_str,
                "videos_posted": _to_int(ov.get("videosPosted")),
                "views": _to_int(ov.get("periodViews")),
                "likes": _to_int(ov.get("periodLikes")),
                "comments": _to_int(ov.get("periodComments")),
                "shares": _to_int(ov.get("periodShares")),
                "followers_gained": int(ov.get("followersGained", 0) or 0),
            }
        except Exception:
            return None

    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(6, total_days)) as pool:
        for item in pool.map(_fetch_one, dates):
            if item is not None:
                rows.append(item)
    rows.sort(key=lambda r: r["date"])
    return rows


def sync_all_channels_metrics(
    *,
    base_url: str | None = None,
    timeframe: str = "month",
    days_for_best_hours: int = 30,
    daily_days: int = 14,
    save_path: str | Path = DEFAULT_SYNCED_METRICS_PATH,
    ledger_path: str | Path = DEFAULT_LEDGER_PATH,
) -> dict[str, Any]:
    """Kéo số liệu tất cả 6 kênh từ TikTok Analytics Dashboard và lưu bản snapshot hợp nhất."""
    resolved_base = (base_url or get_analytics_base_url()).rstrip("/")
    mapping = resolve_channel_mapping(resolved_base)
    now_dt = datetime.now(timezone.utc)
    end_date = now_dt.strftime("%Y-%m-%d")
    start_date = (now_dt - timedelta(days=max(1, int(days_for_best_hours)))).strftime("%Y-%m-%d")

    channels_out: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    for hub_id, info in mapping.items():
        analytics_cid = info["channel_id"]
        try:
            q_videos = urllib.parse.urlencode({"channelId": analytics_cid, "timeframe": timeframe})
            raw_videos = _http_get_json(f"{resolved_base}/api/videos?{q_videos}", timeout=15.0)
            if not isinstance(raw_videos, list):
                raw_videos = []

            q_period = urllib.parse.urlencode(
                {"channelId": analytics_cid, "startDate": start_date, "endDate": end_date}
            )
            try:
                best_hours_raw = _http_get_json(
                    f"{resolved_base}/api/dashboard/best-posting-times?{q_period}", timeout=10.0
                )
            except Exception:
                best_hours_raw = []
            try:
                overview_raw = _http_get_json(
                    f"{resolved_base}/api/dashboard/overview?{q_period}", timeout=10.0
                )
            except Exception:
                overview_raw = {}
            daily_metrics = (
                _fetch_daily_overview_series(
                    resolved_base,
                    analytics_cid,
                    days=daily_days,
                    now_utc=now_dt,
                )
                if int(daily_days or 0) > 0
                else []
            )

            ledger_items = load_historical_candidates_for_channel(
                hub_id, ledger_path=ledger_path
            )
            videos = normalize_analytics_videos(raw_videos, hub_id, ledger_items)
            scored_videos = sorted(
                videos, key=lambda v: (-v["performance_score"], -v["views"])
            )
            views_list = [float(v["views"]) for v in videos if v["views"] > 0]
            scores_list = [float(v["performance_score"]) for v in videos if v["views"] > 0]

            # Thống kê theo nguồn (article / facebook_page / facebook_group / tiktok / unattributed)
            by_source: dict[str, list[dict[str, Any]]] = {}
            for v in videos:
                by_source.setdefault(v["source_type"], []).append(v)
            source_breakdown = []
            for stype, group in sorted(by_source.items()):
                source_breakdown.append(
                    {
                        "source_type": stype,
                        "count": len(group),
                        "median_views": round(_median([float(x["views"]) for x in group]), 1),
                        "median_score": round(_median([float(x["performance_score"]) for x in group]), 2),
                        "avg_shares_per_1000": round(
                            sum(x["shares_per_1000"] for x in group) / max(1, len(group)), 2
                        ),
                    }
                )
            source_breakdown.sort(key=lambda x: (-x["median_score"], -x["count"]))

            top_hours = [
                {
                    "hour": int(h.get("hour", 0)),
                    "count": _to_int(h.get("count")),
                    "avg_views": round(_to_float(h.get("avgViews")), 1),
                    "avg_likes": round(_to_float(h.get("avgLikes")), 1),
                }
                for h in (best_hours_raw if isinstance(best_hours_raw, list) else [])
                if _to_int(h.get("count")) >= 1 and _to_float(h.get("avgViews")) > 0
            ][:5]

            matched_count = sum(1 for v in videos if v["matched"])
            channels_out[hub_id] = {
                "channel_id": hub_id,
                "analytics_channel_id": analytics_cid,
                "username": info["username"],
                "display_name": info["display_name"],
                "followers": _to_int(info.get("followers")),
                "growth12h_followers": int(info.get("growth12h_followers", 0) or 0),
                "growth24h_followers": int(info.get("growth24h_followers", 0) or 0),
                "growth24h_likes": int(info.get("growth24h_likes", 0) or 0),
                "videos_posted_today": _to_int(info.get("videos_posted_today")),
                "snapshot_collected_at": str(info.get("snapshot_collected_at") or ""),
                "overview": overview_raw if isinstance(overview_raw, Mapping) else {},
                "daily_metrics": daily_metrics,
                "total_videos": len(videos),
                "matched_videos": matched_count,
                "median_views": round(_median(views_list), 1),
                "median_score": round(_median(scores_list), 2),
                "best_posting_hours": top_hours,
                "source_breakdown": source_breakdown,
                "top_videos": scored_videos[:8],
                "bottom_videos": list(reversed(scored_videos[-8:])) if len(scored_videos) >= 4 else [],
                "videos": scored_videos,
                "synced_at": now_dt.isoformat(timespec="seconds"),
            }
        except Exception as err:
            errors.append(f"{hub_id}: {err}")

    result = {
        "synced_at": now_dt.isoformat(timespec="seconds"),
        "analytics_base_url": resolved_base,
        "timeframe": timeframe,
        "channels": channels_out,
        "errors": errors,
    }
    target = Path(save_path)
    # Bảo vệ dữ liệu cũ: nếu đồng bộ lỗi hoàn toàn (0 kênh) thì không ghi đè xóa mất snapshot cũ
    if not channels_out and target.is_file():
        existing = load_synced_metrics(target)
        if existing.get("channels"):
            existing["errors"] = errors
            return existing
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    try:
        from shared.core.runtime.decision_log import VideoDecisionLogStore

        VideoDecisionLogStore().sync_from_ledger_and_analytics(
            ledger_path=ledger_path,
            synced_metrics_path=target,
        )
    except Exception:
        pass
    return result


def compute_sync_staleness(
    synced_at: str | None,
    *,
    now_utc: datetime | None = None,
    stale_after_hours: float = 24.0,
) -> dict[str, Any]:
    """Check whether synced analytics data is stale (>24h by default)."""
    raw = str(synced_at or "").strip()
    if not raw:
        return {
            "sync_age_hours": None,
            "is_stale": True,
            "stale_warning": "Chưa có dữ liệu đồng bộ analytics (synced_at trống).",
        }
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        now_dt = now_utc or datetime.now(timezone.utc)
        age_hours = round(max(0.0, (now_dt - parsed.astimezone(timezone.utc)).total_seconds() / 3600.0), 2)
    except Exception:
        return {
            "sync_age_hours": None,
            "is_stale": True,
            "stale_warning": f"Không đọc được mốc thời gian synced_at='{raw}'.",
        }
    is_stale = age_hours > float(stale_after_hours)
    warning = (
        f"Dữ liệu analytics đã cũ {age_hours:.1f} giờ (vượt ngưỡng {stale_after_hours:.0f} giờ, synced_at={raw})."
        if is_stale
        else ""
    )
    return {
        "sync_age_hours": age_hours,
        "is_stale": is_stale,
        "stale_warning": warning,
    }


def load_synced_metrics(
    path: str | Path = DEFAULT_SYNCED_METRICS_PATH,
    *,
    stale_after_hours: float = 24.0,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        stale = compute_sync_staleness("", now_utc=now_utc, stale_after_hours=stale_after_hours)
        return {"synced_at": "", "channels": {}, "errors": [], **stale}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            stale = compute_sync_staleness("", now_utc=now_utc, stale_after_hours=stale_after_hours)
            return {"synced_at": "", "channels": {}, "errors": [], **stale}
        stale = compute_sync_staleness(
            data.get("synced_at"),
            now_utc=now_utc,
            stale_after_hours=stale_after_hours,
        )
        data.update(stale)
        return data
    except Exception:
        stale = compute_sync_staleness("", now_utc=now_utc, stale_after_hours=stale_after_hours)
        return {"synced_at": "", "channels": {}, "errors": [], **stale}
