"""Live production statistics aggregator across Article, TikTok, Facebook Page, and Facebook Group."""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

VN_TZ = timezone(timedelta(hours=7))

CHANNEL_LABELS: dict[str, str] = {
    "Adsupnews": "Adsup News",
    "showbiz124h": "Showbiz24h News",
    "tintucthammy24h": "Thẩm mỹ 24h",
    "taichinh24444h": "Tài chính 24h",
    "gbn.car.24h": "Tin tức xe hơi 24h",
    "adsup_sport": "Adsup Sport",
}

DEFAULT_CHANNELS: list[str] = [
    "Adsupnews",
    "showbiz124h",
    "tintucthammy24h",
    "taichinh24444h",
    "gbn.car.24h",
    "adsup_sport",
]

_ARTICLE_CACHE: dict[str, Any] = {"sig": None, "data": None}
_TIKTOK_CACHE: dict[str, Any] = {"sig": None, "data": None}
_FB_CACHE: dict[str, Any] = {"ts": 0.0, "today": "", "data": None}
_FB_CACHE_TTL = 20.0


def _vn_now() -> datetime:
    return datetime.now(VN_TZ)


def _today_bounds_vn() -> tuple[str, str]:
    now = _vn_now()
    today_str = now.strftime("%Y-%m-%d")
    start_vn = datetime(now.year, now.month, now.day, 0, 0, 0, tzinfo=VN_TZ)
    start_utc = start_vn.astimezone(timezone.utc).isoformat()
    return today_str, start_utc


def _file_sig(path: str, today_str: str) -> tuple[Any, ...]:
    if not os.path.exists(path):
        return (False, 0, 0, today_str)
    st = os.stat(path)
    return (True, st.st_mtime_ns, st.st_size, today_str)


def _parse_article_stats(project_root: str, today_str: str) -> dict[str, Any]:
    path = os.path.join(project_root, "data", "pipeline_events.jsonl")
    sig = _file_sig(path, today_str)
    if _ARTICLE_CACHE["sig"] == sig and _ARTICLE_CACHE["data"] is not None:
        return _ARTICLE_CACHE["data"]

    all_by_ch: Counter[str] = Counter()
    today_by_ch: Counter[str] = Counter()
    last_ts = ""

    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if '"article"' not in line or '"done"' not in line or '"completed"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                if o.get("pipeline") == "article" and o.get("stage") == "done" and o.get("event") == "completed":
                    ch = str(o.get("channel_id") or "unknown")
                    ts = str(o.get("ts") or "")
                    all_by_ch[ch] += 1
                    if ts.startswith(today_str):
                        today_by_ch[ch] += 1
                    if ts > last_ts:
                        last_ts = ts

    data = {
        "all_by_ch": dict(all_by_ch),
        "today_by_ch": dict(today_by_ch),
        "last_ts": last_ts,
    }
    _ARTICLE_CACHE["sig"] = sig
    _ARTICLE_CACHE["data"] = data
    return data


def _parse_tiktok_stats(project_root: str, today_str: str) -> dict[str, Any]:
    path = os.path.join(project_root, "data", "quality_log.jsonl")
    sig = _file_sig(path, today_str)
    if _TIKTOK_CACHE["sig"] == sig and _TIKTOK_CACHE["data"] is not None:
        return _TIKTOK_CACHE["data"]

    all_by_ch: Counter[str] = Counter()
    today_by_ch: Counter[str] = Counter()
    last_ts = ""

    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if '"tiktok_matrix"' not in line or '"uploaded"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                st = o.get("st") or o.get("status")
                if o.get("pl") == "tiktok_matrix" and st == "uploaded":
                    ch = str(o.get("src") or "unknown")
                    ts = str(o.get("ts") or "")
                    all_by_ch[ch] += 1
                    if ts.startswith(today_str):
                        today_by_ch[ch] += 1
                    if ts > last_ts:
                        last_ts = ts

    data = {
        "all_by_ch": dict(all_by_ch),
        "today_by_ch": dict(today_by_ch),
        "last_ts": last_ts,
    }
    _TIKTOK_CACHE["sig"] = sig
    _TIKTOK_CACHE["data"] = data
    return data


def _fetch_all_supabase(sb: Any, table: str, select_cols: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    page_size = 1000
    offset = 0
    while True:
        res = sb.table(table).select(select_cols).range(offset, offset + page_size - 1).execute()
        batch = res.data or []
        rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return rows


def _to_vn_iso(ts_str: str) -> str:
    if not ts_str:
        return ""
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(VN_TZ).isoformat(timespec="seconds")
    except Exception:
        return ts_str


def _fetch_facebook_stats(today_str: str, start_utc: str, force: bool = False) -> dict[str, Any]:
    now_mono = time.monotonic()
    if (
        not force
        and _FB_CACHE["data"] is not None
        and _FB_CACHE["today"] == today_str
        and (now_mono - _FB_CACHE["ts"]) < _FB_CACHE_TTL
    ):
        return _FB_CACHE["data"]

    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_KEY", "").strip()
    if not url or not key:
        return {
            "page_all_by_ch": {},
            "page_today_by_ch": {},
            "group_all_by_ch": {},
            "group_today_by_ch": {},
            "pages": [],
            "group_queue": {"pending": 0, "approved": 0},
            "last_ts": "",
            "error": "Missing SUPABASE credentials",
        }

    try:
        from supabase import create_client

        sb = create_client(url, key)
        fb_sources = _fetch_all_supabase(sb, "facebook_sources", "id,source_name")
        fb_src_map = {s["id"]: s for s in fb_sources}
        fb_videos = _fetch_all_supabase(sb, "facebook_videos", "id,source_id,status,created_at")

        fbg_sources = _fetch_all_supabase(sb, "facebook_group_sources", "id,id_tiktok,source_name")
        fbg_src_map = {s["id"]: s for s in fbg_sources}
        fbg_videos = _fetch_all_supabase(sb, "facebook_group_videos", "id,source_id,status,created_at")

        page_all_by_ch: Counter[str] = Counter()
        page_today_by_ch: Counter[str] = Counter()
        page_all_by_name: Counter[str] = Counter()
        page_today_by_name: Counter[str] = Counter()
        last_ts = ""

        for v in fb_videos:
            if v.get("status") != "completed":
                continue
            src = fb_src_map.get(v.get("source_id"), {})
            page_name = str(src.get("source_name") or "unknown")
            target_ch = str(src.get("id_tiktok") or "Adsupnews").strip() or "Adsupnews"
            created_vn = _to_vn_iso(str(v.get("created_at") or ""))
            page_all_by_ch[target_ch] += 1
            page_all_by_name[page_name] += 1
            if created_vn.startswith(today_str):
                page_today_by_ch[target_ch] += 1
                page_today_by_name[page_name] += 1
            if created_vn > last_ts:
                last_ts = created_vn

        group_all_by_ch: Counter[str] = Counter()
        group_today_by_ch: Counter[str] = Counter()
        group_queue: Counter[str] = Counter()

        for v in fbg_videos:
            st = str(v.get("status") or "")
            if st in ("pending", "approved"):
                group_queue[st] += 1
                continue
            if st != "completed":
                continue
            src = fbg_src_map.get(v.get("source_id"), {})
            target_ch = str(src.get("id_tiktok") or "Adsupnews").strip() or "Adsupnews"
            created_vn = _to_vn_iso(str(v.get("created_at") or ""))
            group_all_by_ch[target_ch] += 1
            if created_vn.startswith(today_str):
                group_today_by_ch[target_ch] += 1
            if created_vn > last_ts:
                last_ts = created_vn

        pages = [
            {
                "source_name": name,
                "today": int(page_today_by_name.get(name, 0)),
                "all_time": int(cnt),
            }
            for name, cnt in page_all_by_name.most_common()
        ]

        data = {
            "page_all_by_ch": dict(page_all_by_ch),
            "page_today_by_ch": dict(page_today_by_ch),
            "group_all_by_ch": dict(group_all_by_ch),
            "group_today_by_ch": dict(group_today_by_ch),
            "pages": pages,
            "group_queue": {
                "pending": int(group_queue.get("pending", 0)),
                "approved": int(group_queue.get("approved", 0)),
            },
            "last_ts": last_ts,
            "error": "",
        }
        _FB_CACHE["ts"] = now_mono
        _FB_CACHE["today"] = today_str
        _FB_CACHE["data"] = data
        return data
    except Exception as exc:
        if _FB_CACHE["data"] is not None:
            fallback = dict(_FB_CACHE["data"])
            fallback["error"] = f"Using cached FB stats ({exc})"
            return fallback
        return {
            "page_all_by_ch": {},
            "page_today_by_ch": {},
            "group_all_by_ch": {},
            "group_today_by_ch": {},
            "pages": [],
            "group_queue": {"pending": 0, "approved": 0},
            "last_ts": "",
            "error": str(exc),
        }


def get_live_production_stats(
    project_root: str,
    force: bool = False,
    allowed_channels: set[str] | None = None,
) -> dict[str, Any]:
    """Return full real-time production counts for Today (VN) and All-Time by source and channel."""
    today_str, start_utc = _today_bounds_vn()
    art = _parse_article_stats(project_root, today_str)
    tt = _parse_tiktok_stats(project_root, today_str)
    fb = _fetch_facebook_stats(today_str, start_utc, force=force)

    normalized_allowed = (
        {str(ch or "").strip().lstrip("@").lower() for ch in allowed_channels if str(ch or "").strip()}
        if allowed_channels is not None
        else None
    )

    all_channel_ids = list(DEFAULT_CHANNELS)
    for mapping in (
        art["all_by_ch"],
        tt["all_by_ch"],
        fb["page_all_by_ch"],
        fb["group_all_by_ch"],
    ):
        for ch in mapping.keys():
            if ch and ch != "unknown" and ch not in all_channel_ids:
                all_channel_ids.append(ch)

    if normalized_allowed is not None:
        all_channel_ids = [
            ch for ch in all_channel_ids if ch.strip().lstrip("@").lower() in normalized_allowed
        ]
        # Also include customer-owned channels that have 0 videos yet so they see their channels on dashboard
        existing_norms = {ch.strip().lstrip("@").lower() for ch in all_channel_ids}
        for raw_allowed in sorted(allowed_channels or ()):
            clean_ch = str(raw_allowed or "").strip().lstrip("@")
            if clean_ch and clean_ch.lower() not in existing_norms:
                all_channel_ids.append(clean_ch)
                existing_norms.add(clean_ch.lower())

    channels = []
    for ch in all_channel_ids:
        t_art = int(art["today_by_ch"].get(ch, 0))
        t_tt = int(tt["today_by_ch"].get(ch, 0))
        t_fb_p = int(fb["page_today_by_ch"].get(ch, 0))
        t_fb_g = int(fb["group_today_by_ch"].get(ch, 0))
        t_fb = t_fb_p + t_fb_g

        a_art = int(art["all_by_ch"].get(ch, 0))
        a_tt = int(tt["all_by_ch"].get(ch, 0))
        a_fb_p = int(fb["page_all_by_ch"].get(ch, 0))
        a_fb_g = int(fb["group_all_by_ch"].get(ch, 0))
        a_fb = a_fb_p + a_fb_g

        channels.append(
            {
                "id": ch,
                "name": CHANNEL_LABELS.get(ch, ch),
                "today": {
                    "article": t_art,
                    "tiktok": t_tt,
                    "facebook_page": t_fb_p,
                    "facebook_group": t_fb_g,
                    "facebook": t_fb,
                    "total": t_art + t_tt + t_fb,
                },
                "all_time": {
                    "article": a_art,
                    "tiktok": a_tt,
                    "facebook_page": a_fb_p,
                    "facebook_group": a_fb_g,
                    "facebook": a_fb,
                    "total": a_art + a_tt + a_fb,
                },
            }
        )

    channels.sort(key=lambda c: (-c["all_time"]["total"], c["name"]))

    def _sum_bucket(bucket: str) -> dict[str, int]:
        art_sum = sum(c[bucket]["article"] for c in channels)
        tt_sum = sum(c[bucket]["tiktok"] for c in channels)
        fbp_sum = sum(c[bucket]["facebook_page"] for c in channels)
        fbg_sum = sum(c[bucket]["facebook_group"] for c in channels)
        fb_sum = fbp_sum + fbg_sum
        return {
            "article": art_sum,
            "tiktok": tt_sum,
            "facebook_page": fbp_sum,
            "facebook_group": fbg_sum,
            "facebook": fb_sum,
            "total": art_sum + tt_sum + fb_sum,
        }

    return {
        "updated_at": _vn_now().isoformat(timespec="seconds"),
        "today_date": today_str,
        "today": _sum_bucket("today"),
        "all_time": _sum_bucket("all_time"),
        "channels": channels,
        "facebook_pages": [] if normalized_allowed is not None else fb["pages"],
        "facebook_group_queue": (
            {"pending": 0, "approved": 0}
            if normalized_allowed is not None
            else fb["group_queue"]
        ),
        "last_activity": {
            "article": "" if normalized_allowed is not None and not channels else art["last_ts"],
            "tiktok": "" if normalized_allowed is not None and not channels else tt["last_ts"],
            "facebook": "" if normalized_allowed is not None and not channels else fb["last_ts"],
        },
        "supabase_warning": fb["error"],
    }
