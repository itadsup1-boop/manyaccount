"""Before-vs-after & day-by-day impact comparison for Hermes self-learning prompts.

Combines:
1. Hermes Playbook version history (``data/ai_learning_playbooks.json`` — including
   ``prompt_lessons``, ``do_rules``, and ``avoid_rules``) and Prompt Optimizer directives
   (``data/ai_prompt_directives.json``).
2. Unified production output timestamps (``data/production_ledger.jsonl`` plus
   pre-ledger history from ``data/pipeline_events.jsonl`` and ``data/quality_log.jsonl``).
3. Synced TikTok video performance + daily overview growth series
   (``data/analytics_synced_snapshots.json`` — ``views``, ``likes``, ``comments``,
   ``shares``, and ``followers_gained`` per calendar day from ``:4000``).

All file reads are signature-cached by ``(mtime_ns, size)`` so requests stay fast.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from shared.core.runtime.production_stats import CHANNEL_LABELS, DEFAULT_CHANNELS

VN_TZ = timezone(timedelta(hours=7))

VALID_MODES = {"last_content_change", "latest_approval", "first_hermes"}
VALID_WINDOWS: dict[str, float | None] = {
    "1d": 1.0,
    "3d": 3.0,
    "7d": 7.0,
    "all": None,
}

SOURCE_KEYS = (
    "article",
    "tiktok",
    "facebook_page",
    "facebook_group",
    "vnego",
    "youtube",
)

DAILY_TIMELINE_DAYS = 14

_CACHE: dict[str, dict[str, Any]] = {}


def _file_sig(path: Path) -> tuple[bool, int, int]:
    if not path.exists():
        return (False, 0, 0)
    try:
        st = path.stat()
        return (True, st.st_mtime_ns, st.st_size)
    except OSError:
        return (False, 0, 0)


def _norm_ch(channel_id: str | None) -> str:
    return str(channel_id or "").strip().lstrip("@").lower()


def _parse_utc(raw: Any) -> datetime | None:
    if not raw:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _to_vn_iso(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone(VN_TZ).isoformat(timespec="seconds")


def _to_utc_iso(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _to_vn_date(dt: datetime) -> str:
    return dt.astimezone(VN_TZ).strftime("%Y-%m-%d")


def _safe_pct_delta(before: float | None, after: float | None) -> float | None:
    if before is None or after is None:
        return None
    if before <= 0:
        return None
    return round(((after - before) / before) * 100.0, 1)


def _norm_lesson(text: str) -> str:
    return " ".join(str(text or "").strip().lower().split())


def _clean_str_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if str(x).strip()]


def _normalize_source_type(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in {"article", "news", "rss", "baibao"}:
        return "article"
    if val in {"tiktok", "tiktok_matrix"}:
        return "tiktok"
    if val in {"facebook_page", "fb_page", "facebook"}:
        return "facebook_page"
    if val in {"facebook_group", "fb_group"}:
        return "facebook_group"
    if val in {"vnego", "news_video", "nhabao", "video_nhabao"}:
        return "vnego"
    if val in {"youtube", "youtube_shorts", "ytb"}:
        return "youtube"
    return "other"


def _load_json_cached(path: Path, cache_key: str) -> Any:
    sig = _file_sig(path)
    entry = _CACHE.get(cache_key)
    if entry is not None and entry.get("sig") == sig:
        return entry.get("data")
    data: Any = {}
    if sig[0]:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                data = json.load(fh)
        except Exception:
            data = {}
    _CACHE[cache_key] = {"sig": sig, "data": data}
    return data


def _load_production_events(project_root: str) -> list[tuple[str, str, datetime]]:
    """Return cached list of (channel_norm, source_type, created_at_utc)."""
    root = Path(project_root)
    ledger_path = root / "data" / "production_ledger.jsonl"
    art_path = root / "data" / "pipeline_events.jsonl"
    tt_path = root / "data" / "quality_log.jsonl"

    sig = (_file_sig(ledger_path), _file_sig(art_path), _file_sig(tt_path))
    cache_key = f"prod_events::{root.resolve()}"
    cached = _CACHE.get(cache_key)
    if cached is not None and cached.get("sig") == sig:
        return cached["data"]

    events: list[tuple[str, str, datetime]] = []
    seen_content_ids: set[str] = set()
    earliest_ledger_utc: datetime | None = None

    if ledger_path.exists():
        with open(ledger_path, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                ch_norm = _norm_ch(obj.get("channel_id"))
                dt = _parse_utc(obj.get("created_at") or obj.get("ts"))
                if not ch_norm or dt is None:
                    continue
                cid = str(obj.get("content_id") or "").strip()
                if cid:
                    if cid in seen_content_ids:
                        continue
                    seen_content_ids.add(cid)
                src = _normalize_source_type(obj.get("source_type"))
                events.append((ch_norm, src, dt))
                if earliest_ledger_utc is None or dt < earliest_ledger_utc:
                    earliest_ledger_utc = dt

    # Supplement pre-ledger history (strictly before ledger start) for v1 baseline.
    if art_path.exists():
        with open(art_path, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if '"article"' not in line or '"done"' not in line or '"completed"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if obj.get("pipeline") == "article" and obj.get("stage") == "done" and obj.get("event") == "completed":
                    ch_norm = _norm_ch(obj.get("channel_id"))
                    dt = _parse_utc(obj.get("ts"))
                    if ch_norm and dt is not None:
                        if earliest_ledger_utc is None or dt < earliest_ledger_utc:
                            events.append((ch_norm, "article", dt))

    if tt_path.exists():
        with open(tt_path, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if '"tiktok_matrix"' not in line or '"uploaded"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                st = obj.get("st") or obj.get("status")
                if obj.get("pl") == "tiktok_matrix" and st == "uploaded":
                    ch_norm = _norm_ch(obj.get("src"))
                    dt = _parse_utc(obj.get("ts"))
                    if ch_norm and dt is not None:
                        if earliest_ledger_utc is None or dt < earliest_ledger_utc:
                            events.append((ch_norm, "tiktok", dt))

    events.sort(key=lambda item: item[2])
    _CACHE[cache_key] = {"sig": sig, "data": events}
    return events


def _load_analytics_data(project_root: str) -> tuple[str, dict[str, dict[str, Any]]]:
    """Return (synced_at_vn_iso, {channel_norm: {videos, daily_metrics, followers, ...}})."""
    root = Path(project_root)
    snap_path = root / "data" / "analytics_synced_snapshots.json"
    sig = _file_sig(snap_path)
    cache_key = f"analytics_data::{root.resolve()}"
    cached = _CACHE.get(cache_key)
    if cached is not None and cached.get("sig") == sig:
        return cached["data"]

    raw = _load_json_cached(snap_path, f"raw_snap::{root.resolve()}")
    synced_at_dt = _parse_utc(raw.get("synced_at")) if isinstance(raw, dict) else None
    synced_at_vn = _to_vn_iso(synced_at_dt) if synced_at_dt else str((raw or {}).get("synced_at") or "")

    by_channel: dict[str, dict[str, Any]] = {}
    channels_map = raw.get("channels") if isinstance(raw, dict) else None
    if isinstance(channels_map, dict):
        for raw_cid, cm in channels_map.items():
            if not isinstance(cm, dict):
                continue
            ch_norm = _norm_ch(cm.get("channel_id") or raw_cid)
            if not ch_norm:
                continue
            parsed_videos: list[dict[str, Any]] = []
            for v in cm.get("videos") or []:
                if not isinstance(v, dict):
                    continue
                dt = _parse_utc(v.get("posted_at") or v.get("published_at") or v.get("created_at"))
                if dt is None:
                    continue
                views = int(v.get("views") or 0)
                likes = int(v.get("likes") or 0)
                comments = int(v.get("comments") or 0)
                shares = int(v.get("shares") or 0)
                score = float(v.get("performance_score") or v.get("score") or 0.0)
                l1k = v.get("likes_per_1000")
                c1k = v.get("comments_per_1000")
                s1k = v.get("shares_per_1000")
                if l1k is not None or c1k is not None or s1k is not None:
                    eng_1k = float(l1k or 0.0) + float(c1k or 0.0) + float(s1k or 0.0)
                elif views > 0:
                    eng_1k = ((likes + comments + shares) / views) * 1000.0
                else:
                    eng_1k = 0.0
                parsed_videos.append(
                    {
                        "posted_at_utc": dt,
                        "posted_at_vn": _to_vn_iso(dt),
                        "posted_date_vn": _to_vn_date(dt),
                        "views": views,
                        "likes": likes,
                        "comments": comments,
                        "shares": shares,
                        "growth12h_views": int(v.get("growth12h_views") or 0),
                        "growth24h_views": int(v.get("growth24h_views") or 0),
                        "score": score,
                        "engagement_per_1k": eng_1k,
                        "playbook_version": int(v.get("playbook_version") or 0),
                        "prompt_attribution": str(v.get("prompt_attribution") or "timestamp_inferred"),
                        "title": str(v.get("title") or "").strip(),
                        "video_url": str(v.get("video_url") or "").strip(),
                        "source_type": _normalize_source_type(v.get("source_type")),
                    }
                )
            parsed_videos.sort(key=lambda item: item["posted_at_utc"])

            daily_map: dict[str, dict[str, Any]] = {}
            for row in cm.get("daily_metrics") or []:
                if not isinstance(row, dict):
                    continue
                d_str = str(row.get("date") or "").strip()[:10]
                if not d_str:
                    continue
                daily_map[d_str] = {
                    "date": d_str,
                    "videos_posted": int(row.get("videos_posted") or 0),
                    "views": int(row.get("views") or 0),
                    "likes": int(row.get("likes") or 0),
                    "comments": int(row.get("comments") or 0),
                    "shares": int(row.get("shares") or 0),
                    "followers_gained": int(row.get("followers_gained") or 0),
                }

            snap_col_dt = _parse_utc(cm.get("snapshot_collected_at"))
            by_channel[ch_norm] = {
                "videos": parsed_videos,
                "daily_by_date": daily_map,
                "followers": int(cm.get("followers") or 0),
                "growth12h_followers": int(cm.get("growth12h_followers") or 0),
                "growth24h_followers": int(cm.get("growth24h_followers") or 0),
                "growth24h_likes": int(cm.get("growth24h_likes") or 0),
                "videos_posted_today": int(cm.get("videos_posted_today") or 0),
                "snapshot_collected_at": _to_vn_iso(snap_col_dt) if snap_col_dt else "",
                "overview": cm.get("overview") if isinstance(cm.get("overview"), dict) else {},
            }

    result = (synced_at_vn, by_channel)
    _CACHE[cache_key] = {"sig": sig, "data": result}
    return result


def _diff_string_lists(before_list: list[str], after_list: list[str]) -> dict[str, Any]:
    before_clean = [str(x).strip() for x in before_list if str(x).strip()]
    after_clean = [str(x).strip() for x in after_list if str(x).strip()]
    before_norms = {_norm_lesson(x) for x in before_clean}
    after_norms = {_norm_lesson(x) for x in after_clean}

    added = [x for x in after_clean if _norm_lesson(x) not in before_norms]
    removed = [x for x in before_clean if _norm_lesson(x) not in after_norms]
    kept = [x for x in after_clean if _norm_lesson(x) in before_norms]
    changed = bool(added or removed) or (len(before_clean) == 0 and len(after_clean) > 0)
    return {
        "changed": changed,
        "added": added,
        "removed": removed,
        "kept": kept,
        "before": before_clean,
        "after": after_clean,
    }


def _build_channel_milestones(
    playbook_state: dict[str, Any] | None,
    directive_state: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Build chronological Hermes prompt change milestones (Playbook + Prompt Directives)."""
    milestones: list[dict[str, Any]] = []

    raw_versions = list((playbook_state or {}).get("versions") or [])
    if not raw_versions and isinstance((playbook_state or {}).get("active_playbook"), dict):
        raw_versions = [playbook_state["active_playbook"]]

    parsed_pb: list[tuple[datetime, dict[str, Any]]] = []
    for item in raw_versions:
        if not isinstance(item, dict):
            continue
        dt = _parse_utc(item.get("approved_at") or item.get("created_at"))
        if dt is None:
            continue
        parsed_pb.append((dt, item))
    parsed_pb.sort(key=lambda pair: pair[0])

    prev_pb_lessons: list[str] | None = None
    prev_do_rules: list[str] | None = None
    prev_avoid_rules: list[str] | None = None
    prev_pb_ver: int | None = None
    for idx, (dt, item) in enumerate(parsed_pb):
        ver = int(item.get("version") or (idx + 1))
        lessons = _clean_str_list(item.get("prompt_lessons"))
        do_rules = _clean_str_list(item.get("do_rules"))
        avoid_rules = _clean_str_list(item.get("avoid_rules"))

        if prev_pb_lessons is None:
            lessons_diff = {
                "changed": True,
                "added": lessons,
                "removed": [],
                "kept": [],
                "before": [],
                "after": lessons,
            }
            do_diff = {
                "changed": bool(do_rules),
                "added": do_rules,
                "removed": [],
                "kept": [],
                "before": [],
                "after": do_rules,
            }
            avoid_diff = {
                "changed": bool(avoid_rules),
                "added": avoid_rules,
                "removed": [],
                "kept": [],
                "before": [],
                "after": avoid_rules,
            }
        else:
            lessons_diff = _diff_string_lists(prev_pb_lessons, lessons)
            do_diff = _diff_string_lists(prev_do_rules or [], do_rules)
            avoid_diff = _diff_string_lists(prev_avoid_rules or [], avoid_rules)

        any_changed = bool(lessons_diff["changed"] or do_diff["changed"] or avoid_diff["changed"])
        change_id = f"playbook:v{ver}:{dt.strftime('%Y%m%dT%H%M%SZ')}"
        milestones.append(
            {
                "change_id": change_id,
                "kind": "playbook",
                "version": ver,
                "prev_version": prev_pb_ver,
                "label": f"Playbook v{ver}",
                "changed_at_utc_dt": dt,
                "changed_at_utc": _to_utc_iso(dt),
                "changed_at": _to_vn_iso(dt),
                "changed_date_vn": _to_vn_date(dt),
                "model_used": str(item.get("model_used") or "hermes").strip(),
                "sample_size": int(item.get("valid_sample_size") or item.get("sample_size") or 0),
                "content_changed": any_changed,
                "lessons_count": len(lessons),
                "do_rules": do_rules,
                "avoid_rules": avoid_rules,
                "prompt_lessons": lessons,
                "summary": str(item.get("summary") or "").strip()[:240],
                "diff": {
                    "added": lessons_diff["added"],
                    "removed": lessons_diff["removed"],
                    "kept": lessons_diff["kept"],
                    "before_lessons": lessons_diff["before"],
                    "after_lessons": lessons_diff["after"],
                    "do_rules": do_diff,
                    "avoid_rules": avoid_diff,
                },
            }
        )
        prev_pb_lessons = lessons
        prev_do_rules = do_rules
        prev_avoid_rules = avoid_rules
        prev_pb_ver = ver

    # Approved Prompt Optimizer directives
    if isinstance(directive_state, dict):
        dir_entries: list[tuple[datetime, int, str]] = []
        for h in directive_state.get("history") or []:
            if not isinstance(h, dict):
                continue
            dt = _parse_utc(h.get("updated_at"))
            text = str(h.get("directive") or "").strip()
            ver = int(h.get("version") or 0)
            if dt is not None and text:
                dir_entries.append((dt, ver, text))
        active_ver = int(directive_state.get("active_version") or 0)
        active_text = str(directive_state.get("active_directive") or "").strip()
        active_dt = _parse_utc(directive_state.get("active_updated_at"))
        if active_ver > 0 and active_text and active_dt is not None:
            dir_entries.append((active_dt, active_ver, active_text))

        dir_entries.sort(key=lambda item: item[0])
        prev_lines: list[str] | None = None
        prev_dver: int | None = None
        for dt, ver, text in dir_entries:
            lines = [ln.strip().lstrip("-• ").strip() for ln in text.splitlines() if ln.strip()]
            if prev_lines is None:
                diff = {
                    "changed": True,
                    "added": lines,
                    "removed": [],
                    "kept": [],
                    "before": [],
                    "after": lines,
                }
            else:
                diff = _diff_string_lists(prev_lines, lines)
            empty_rules = {"changed": False, "added": [], "removed": [], "kept": [], "before": [], "after": []}
            change_id = f"directive:v{ver}:{dt.strftime('%Y%m%dT%H%M%SZ')}"
            milestones.append(
                {
                    "change_id": change_id,
                    "kind": "directive",
                    "version": ver,
                    "prev_version": prev_dver,
                    "label": f"Chỉ đạo Prompt v{ver}",
                    "changed_at_utc_dt": dt,
                    "changed_at_utc": _to_utc_iso(dt),
                    "changed_at": _to_vn_iso(dt),
                    "changed_date_vn": _to_vn_date(dt),
                    "model_used": "prompt_optimizer",
                    "sample_size": 0,
                    "content_changed": bool(diff["changed"]),
                    "lessons_count": len(lines),
                    "do_rules": [],
                    "avoid_rules": [],
                    "prompt_lessons": lines,
                    "summary": "Cập nhật khối Chỉ đạo nội dung tối ưu cho ChatGPT.",
                    "diff": {
                        "added": diff["added"],
                        "removed": diff["removed"],
                        "kept": diff["kept"],
                        "before_lessons": diff["before"],
                        "after_lessons": diff["after"],
                        "do_rules": empty_rules,
                        "avoid_rules": empty_rules,
                    },
                }
            )
            prev_lines = lines
            prev_dver = ver

    milestones.sort(key=lambda m: m["changed_at_utc_dt"])
    return milestones


def _select_milestone(
    milestones: list[dict[str, Any]],
    *,
    mode: str,
    explicit_change_id: str = "",
) -> dict[str, Any] | None:
    if not milestones:
        return None
    if explicit_change_id:
        for m in milestones:
            if m["change_id"] == explicit_change_id:
                return m
    if mode == "first_hermes":
        return milestones[0]
    if mode == "latest_approval":
        return milestones[-1]
    changed_list = [m for m in milestones if m.get("content_changed")]
    return changed_list[-1] if changed_list else milestones[-1]


def _summarize_production(
    events: list[tuple[str, str, datetime]],
    span_days: float,
) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    for _, src, _ in events:
        counts[src] += 1
    article = int(counts.get("article", 0))
    tiktok = int(counts.get("tiktok", 0))
    fb_page = int(counts.get("facebook_page", 0))
    fb_group = int(counts.get("facebook_group", 0))
    vnego = int(counts.get("vnego", 0))
    youtube = int(counts.get("youtube", 0))
    other = int(counts.get("other", 0))
    total = article + tiktok + fb_page + fb_group + vnego + youtube + other
    rate_days = max(span_days, 0.25) if span_days > 0 else 0.0
    per_day = round(total / rate_days, 1) if rate_days > 0 else 0.0
    return {
        "total": total,
        "per_day": per_day,
        "days": round(span_days, 2),
        "by_source": {
            "article": article,
            "tiktok": tiktok,
            "facebook_page": fb_page,
            "facebook_group": fb_group,
            "facebook": fb_page + fb_group,
            "vnego": vnego,
            "youtube": youtube,
        },
    }


def _aggregate_daily_followers_in_range(
    daily_by_date: dict[str, dict[str, Any]],
    start_utc: datetime | None,
    end_utc: datetime,
    *,
    include_end_date: bool,
) -> tuple[int | None, int]:
    """Sum daily followers_gained over matching VN calendar dates in [start, end]."""
    if not daily_by_date:
        return None, 0
    end_date = _to_vn_date(end_utc)
    start_date = _to_vn_date(start_utc) if start_utc is not None else ""
    total = 0
    matched_days = 0
    for d_str, row in daily_by_date.items():
        if start_date and d_str < start_date:
            continue
        if include_end_date:
            if d_str > end_date:
                continue
        else:
            if d_str >= end_date:
                continue
        total += int(row.get("followers_gained") or 0)
        matched_days += 1
    if matched_days == 0:
        return None, 0
    return total, matched_days


def _summarize_tiktok(
    videos: list[dict[str, Any]],
    span_days: float,
    *,
    followers_gained: int | None = None,
    followers_days: int = 0,
) -> dict[str, Any]:
    count = len(videos)
    rate_days = max(span_days, 0.25) if span_days > 0 else 0.0
    followers_per_day = (
        round(followers_gained / max(1, followers_days), 1)
        if followers_gained is not None and followers_days > 0
        else None
    )
    if count == 0:
        return {
            "videos_count": 0,
            "videos_per_day": 0.0,
            "total_views": 0,
            "median_views": 0.0,
            "avg_views": 0.0,
            "total_likes": 0,
            "avg_likes": 0.0,
            "likes_per_1000": 0.0,
            "total_comments": 0,
            "avg_comments": 0.0,
            "comments_per_1000": 0.0,
            "total_shares": 0,
            "avg_shares": 0.0,
            "shares_per_1000": 0.0,
            "followers_gained": followers_gained,
            "followers_per_day": followers_per_day,
            "followers_days": followers_days,
            "median_score": 0.0,
            "avg_engagement_per_1k": 0.0,
            "views_1k_plus_count": 0,
            "views_1k_plus_rate": 0.0,
            "exact_tagged_videos": 0,
            "top_video": None,
        }
    views_list = [int(v["views"]) for v in videos]
    likes_list = [int(v["likes"]) for v in videos]
    comments_list = [int(v["comments"]) for v in videos]
    shares_list = [int(v["shares"]) for v in videos]
    scores_list = [float(v["score"]) for v in videos]
    eng_list = [float(v["engagement_per_1k"]) for v in videos]
    total_views = sum(views_list)
    total_likes = sum(likes_list)
    total_comments = sum(comments_list)
    total_shares = sum(shares_list)
    v1k = sum(1 for vw in views_list if vw >= 1000)
    exact_tagged = sum(1 for v in videos if int(v.get("playbook_version") or 0) > 0)
    top_v = max(videos, key=lambda v: (int(v["views"]), float(v["score"])))
    return {
        "videos_count": count,
        "videos_per_day": round(count / rate_days, 1) if rate_days > 0 else 0.0,
        "total_views": total_views,
        "median_views": round(float(statistics.median(views_list)), 0),
        "avg_views": round(total_views / count, 0),
        "total_likes": total_likes,
        "avg_likes": round(total_likes / count, 1),
        "likes_per_1000": round((total_likes / total_views) * 1000.0, 1) if total_views > 0 else 0.0,
        "total_comments": total_comments,
        "avg_comments": round(total_comments / count, 1),
        "comments_per_1000": round((total_comments / total_views) * 1000.0, 2) if total_views > 0 else 0.0,
        "total_shares": total_shares,
        "avg_shares": round(total_shares / count, 1),
        "shares_per_1000": round((total_shares / total_views) * 1000.0, 1) if total_views > 0 else 0.0,
        "followers_gained": followers_gained,
        "followers_per_day": followers_per_day,
        "followers_days": followers_days,
        "median_score": round(float(statistics.median(scores_list)), 1),
        "avg_engagement_per_1k": round(sum(eng_list) / count, 1),
        "views_1k_plus_count": v1k,
        "views_1k_plus_rate": round((v1k / count) * 100.0, 1),
        "exact_tagged_videos": exact_tagged,
        "top_video": {
            "title": top_v["title"][:120],
            "views": int(top_v["views"]),
            "posted_at": top_v["posted_at_vn"],
            "video_url": top_v["video_url"],
        },
    }


def _evaluate_verdict(
    before_prod: dict[str, Any],
    after_prod: dict[str, Any],
    before_tt: dict[str, Any],
    after_tt: dict[str, Any],
    delta: dict[str, Any],
) -> tuple[str, str]:
    if after_prod["total"] == 0 and after_tt["videos_count"] == 0:
        return ("waiting_after", "Chờ dữ liệu sau đổi")
    if before_prod["total"] == 0 and before_tt["videos_count"] == 0:
        return ("missing_before", "Thiếu dữ liệu trước đổi")

    if before_tt["videos_count"] >= 3 and after_tt["videos_count"] >= 3:
        mv_pct = delta["median_views_pct"]
        ms_pct = delta["median_score_pct"]
        if mv_pct is not None and (mv_pct >= 15.0 or (mv_pct >= 5.0 and (ms_pct or 0.0) >= 10.0)):
            return ("improved_strong", "Cải thiện rõ")
        if (mv_pct is not None and mv_pct >= 3.0) or (ms_pct is not None and ms_pct >= 5.0):
            return ("improved", "Tăng nhẹ")
        if mv_pct is not None and (mv_pct <= -20.0 or (mv_pct <= -15.0 and (ms_pct or 0.0) <= -5.0)):
            return ("declined", "Suy giảm")
        if mv_pct is not None and mv_pct < -5.0:
            return ("watch", "Cần theo dõi")
        return ("stable", "Ổn định")

    rate_pct = delta["produced_per_day_pct"]
    if after_tt["videos_count"] < 3:
        if rate_pct is not None and rate_pct >= 10.0:
            return ("improved", "Tăng sản lượng · chờ sync view")
        if rate_pct is not None and rate_pct <= -15.0:
            return ("watch", "Giảm sản lượng · chờ sync view")
        return ("waiting_after", "Chờ thêm mẫu TikTok")
    return ("stable", "Ổn định")


def _compute_version_periods(
    milestones: list[dict[str, Any]],
    ch_prod: list[tuple[str, str, datetime]],
    ch_videos: list[dict[str, Any]],
    now_utc: datetime,
) -> list[dict[str, Any]]:
    if not milestones:
        return []

    periods: list[dict[str, Any]] = []
    first_dt = milestones[0]["changed_at_utc_dt"]

    pre_prod = [e for e in ch_prod if e[2] < first_dt]
    pre_vids = [v for v in ch_videos if v["posted_at_utc"] < first_dt]
    if pre_prod or pre_vids:
        earliest_pre = min(
            [e[2] for e in pre_prod] + [v["posted_at_utc"] for v in pre_vids],
            default=first_dt,
        )
        span_days = max((first_dt - earliest_pre).total_seconds() / 86400.0, 0.25)
        p_sum = _summarize_production(pre_prod, span_days)
        t_sum = _summarize_tiktok(pre_vids, span_days)
        periods.append(
            {
                "change_id": "pre_hermes",
                "kind": "baseline",
                "version": 0,
                "label": "Trước Hermes (Prompt gốc)",
                "start_at": _to_vn_iso(earliest_pre),
                "end_at": _to_vn_iso(first_dt),
                "duration_days": round(span_days, 1),
                "content_changed": False,
                "model_used": "default",
                "produced_total": p_sum["total"],
                "produced_per_day": p_sum["per_day"],
                "tiktok_videos": t_sum["videos_count"],
                "median_views": t_sum["median_views"],
                "avg_likes": t_sum["avg_likes"],
                "avg_comments": t_sum["avg_comments"],
                "median_score": t_sum["median_score"],
            }
        )

    for idx, m in enumerate(milestones):
        start_dt = m["changed_at_utc_dt"]
        end_dt = milestones[idx + 1]["changed_at_utc_dt"] if idx + 1 < len(milestones) else now_utc
        if end_dt < start_dt:
            end_dt = start_dt
        span_days = max((end_dt - start_dt).total_seconds() / 86400.0, 0.0)
        seg_prod = [e for e in ch_prod if start_dt <= e[2] < end_dt]
        seg_vids = [v for v in ch_videos if start_dt <= v["posted_at_utc"] < end_dt]
        p_sum = _summarize_production(seg_prod, span_days)
        t_sum = _summarize_tiktok(seg_vids, span_days)
        periods.append(
            {
                "change_id": m["change_id"],
                "kind": m["kind"],
                "version": m["version"],
                "label": m["label"],
                "start_at": _to_vn_iso(start_dt),
                "end_at": _to_vn_iso(end_dt) if idx + 1 < len(milestones) else "Hiện tại",
                "duration_days": round(span_days, 1),
                "content_changed": bool(m["content_changed"]),
                "model_used": m["model_used"],
                "produced_total": p_sum["total"],
                "produced_per_day": p_sum["per_day"],
                "tiktok_videos": t_sum["videos_count"],
                "median_views": t_sum["median_views"],
                "avg_likes": t_sum["avg_likes"],
                "avg_comments": t_sum["avg_comments"],
                "median_score": t_sum["median_score"],
            }
        )
    return periods


def _format_day_label(date_str: str, today_str: str, yesterday_str: str) -> str:
    short = f"{date_str[8:10]}/{date_str[5:7]}" if len(date_str) >= 10 else date_str
    if date_str == today_str:
        return f"Hôm nay ({short})"
    if date_str == yesterday_str:
        return f"Hôm qua ({short})"
    return short


def _build_channel_daily_timeline(
    *,
    milestones: list[dict[str, Any]],
    ch_prod: list[tuple[str, str, datetime]],
    ch_videos: list[dict[str, Any]],
    daily_by_date: dict[str, dict[str, Any]],
    now_utc: datetime,
    days: int = DAILY_TIMELINE_DAYS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build 14-day timeline tying View/Like/Comment/Share/Follow to each day's Hermes Prompt + Do/Avoid rules."""
    now_vn = now_utc.astimezone(VN_TZ)
    today_str = now_vn.strftime("%Y-%m-%d")
    yesterday_str = (now_vn - timedelta(days=1)).strftime("%Y-%m-%d")

    date_list = [
        (now_vn - timedelta(days=offset)).strftime("%Y-%m-%d")
        for offset in range(days - 1, -1, -1)
    ]

    # Group local production counts & posted videos by VN date
    prod_by_date: Counter[str] = Counter(_to_vn_date(e[2]) for e in ch_prod)
    vids_by_date: dict[str, list[dict[str, Any]]] = {}
    for v in ch_videos:
        vids_by_date.setdefault(v["posted_date_vn"], []).append(v)

    pb_milestones = [m for m in milestones if m["kind"] == "playbook"]

    chron_rows: list[dict[str, Any]] = []
    for d_str in date_list:
        y, mo, da = int(d_str[0:4]), int(d_str[5:7]), int(d_str[8:10])
        end_of_day_utc = datetime(y, mo, da, 23, 59, 59, tzinfo=VN_TZ).astimezone(timezone.utc)

        api_row = daily_by_date.get(d_str)
        day_vids = vids_by_date.get(d_str, [])
        if api_row is not None:
            videos_posted = int(api_row["videos_posted"])
            views = int(api_row["views"])
            likes = int(api_row["likes"])
            comments = int(api_row["comments"])
            shares = int(api_row["shares"])
            followers_gained: int | None = int(api_row["followers_gained"])
            data_source = "api_daily_overview"
        else:
            videos_posted = len(day_vids)
            views = sum(int(v["views"]) for v in day_vids)
            likes = sum(int(v["likes"]) for v in day_vids)
            comments = sum(int(v["comments"]) for v in day_vids)
            shares = sum(int(v["shares"]) for v in day_vids)
            followers_gained = None
            data_source = "video_posted_fallback"

        denom = max(1, videos_posted) if videos_posted > 0 else 0
        views_per_video = round(views / denom, 0) if denom else 0.0
        likes_per_video = round(likes / denom, 1) if denom else 0.0
        comments_per_video = round(comments / denom, 2) if denom else 0.0
        shares_per_video = round(shares / denom, 1) if denom else 0.0

        # Active Hermes Playbook at end of day D
        active_pb = None
        for m in pb_milestones:
            if m["changed_at_utc_dt"] <= end_of_day_utc:
                active_pb = m
            else:
                break

        day_changes = [
            {
                "change_id": m["change_id"],
                "kind": m["kind"],
                "version": m["version"],
                "label": m["label"],
                "changed_at": m["changed_at"],
                "content_changed": bool(m["content_changed"]),
                "model_used": m["model_used"],
            }
            for m in milestones
            if m.get("changed_date_vn") == d_str
        ]

        chron_rows.append(
            {
                "date": d_str,
                "day_label": _format_day_label(d_str, today_str, yesterday_str),
                "is_today": d_str == today_str,
                "is_yesterday": d_str == yesterday_str,
                "data_source": data_source,
                "produced_total": int(prod_by_date.get(d_str, 0)),
                "videos_posted": videos_posted,
                "views": views,
                "views_per_video": views_per_video,
                "likes": likes,
                "likes_per_video": likes_per_video,
                "comments": comments,
                "comments_per_video": comments_per_video,
                "shares": shares,
                "shares_per_video": shares_per_video,
                "followers_gained": followers_gained,
                "active_playbook_version": int(active_pb["version"]) if active_pb else 0,
                "active_playbook_label": active_pb["label"] if active_pb else "Chưa bật Hermes",
                "active_model_used": active_pb["model_used"] if active_pb else "",
                "prompt_changed_today": len(day_changes) > 0,
                "prompt_content_changed_today": any(c["content_changed"] for c in day_changes),
                "changed_milestones": day_changes,
                "prompt_lessons": list(active_pb["prompt_lessons"]) if active_pb else [],
                "do_rules": list(active_pb["do_rules"]) if active_pb else [],
                "avoid_rules": list(active_pb["avoid_rules"]) if active_pb else [],
            }
        )

    # Compute Day-over-Day (DoD) deltas vs previous calendar day
    for idx, row in enumerate(chron_rows):
        prev = chron_rows[idx - 1] if idx > 0 else None
        row["views_dod_pct"] = _safe_pct_delta(prev["views"], row["views"]) if prev else None
        row["views_per_video_dod_pct"] = (
            _safe_pct_delta(prev["views_per_video"], row["views_per_video"]) if prev else None
        )
        row["likes_dod_pct"] = _safe_pct_delta(prev["likes"], row["likes"]) if prev else None
        row["comments_dod_pct"] = _safe_pct_delta(prev["comments"], row["comments"]) if prev else None
        row["followers_dod_pct"] = (
            _safe_pct_delta(prev["followers_gained"], row["followers_gained"])
            if prev and prev["followers_gained"] is not None and row["followers_gained"] is not None
            else None
        )

    comparison = _build_daily_comparison(chron_rows)
    return list(reversed(chron_rows)), comparison


def _avg_metric(rows: list[dict[str, Any]], key: str, digits: int = 1) -> float | None:
    vals = [r[key] for r in rows if r.get(key) is not None]
    if not vals:
        return None
    return round(sum(float(x) for x in vals) / len(vals), digits)


def _build_daily_comparison(chron_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare Today vs Yesterday vs average of the 7 prior full days (D-8 .. D-2)."""
    today = chron_rows[-1] if chron_rows else None
    yesterday = chron_rows[-2] if len(chron_rows) >= 2 else None
    prior_window = chron_rows[-9:-2] if len(chron_rows) >= 3 else []

    prior_avg = {
        "days_count": len(prior_window),
        "produced_total": _avg_metric(prior_window, "produced_total", 1) or 0.0,
        "videos_posted": _avg_metric(prior_window, "videos_posted", 1) or 0.0,
        "views": _avg_metric(prior_window, "views", 0) or 0.0,
        "views_per_video": _avg_metric(prior_window, "views_per_video", 0) or 0.0,
        "likes": _avg_metric(prior_window, "likes", 1) or 0.0,
        "likes_per_video": _avg_metric(prior_window, "likes_per_video", 1) or 0.0,
        "comments": _avg_metric(prior_window, "comments", 1) or 0.0,
        "comments_per_video": _avg_metric(prior_window, "comments_per_video", 2) or 0.0,
        "shares": _avg_metric(prior_window, "shares", 1) or 0.0,
        "followers_gained": _avg_metric(prior_window, "followers_gained", 1),
    }

    def _pair_pct(base: dict[str, Any] | None, cur: dict[str, Any] | None) -> dict[str, float | None]:
        if not base or not cur:
            return {
                "views": None,
                "views_per_video": None,
                "likes": None,
                "likes_per_video": None,
                "comments": None,
                "comments_per_video": None,
                "shares": None,
                "followers_gained": None,
            }
        return {
            "views": _safe_pct_delta(base.get("views"), cur.get("views")),
            "views_per_video": _safe_pct_delta(base.get("views_per_video"), cur.get("views_per_video")),
            "likes": _safe_pct_delta(base.get("likes"), cur.get("likes")),
            "likes_per_video": _safe_pct_delta(base.get("likes_per_video"), cur.get("likes_per_video")),
            "comments": _safe_pct_delta(base.get("comments"), cur.get("comments")),
            "comments_per_video": _safe_pct_delta(base.get("comments_per_video"), cur.get("comments_per_video")),
            "shares": _safe_pct_delta(base.get("shares"), cur.get("shares")),
            "followers_gained": _safe_pct_delta(base.get("followers_gained"), cur.get("followers_gained")),
        }

    # Diff Hermes prompt/do/avoid rules: Today vs Yesterday & Today vs 7 days ago
    week_ago = chron_rows[-8] if len(chron_rows) >= 8 else (chron_rows[0] if chron_rows else None)
    prompt_vs_yesterday = None
    prompt_vs_week_ago = None
    if today and yesterday:
        l_d = _diff_string_lists(yesterday.get("prompt_lessons") or [], today.get("prompt_lessons") or [])
        d_d = _diff_string_lists(yesterday.get("do_rules") or [], today.get("do_rules") or [])
        a_d = _diff_string_lists(yesterday.get("avoid_rules") or [], today.get("avoid_rules") or [])
        prompt_vs_yesterday = {
            "changed": bool(l_d["changed"] or d_d["changed"] or a_d["changed"]),
            "lessons": l_d,
            "do_rules": d_d,
            "avoid_rules": a_d,
        }
    if today and week_ago:
        l_d = _diff_string_lists(week_ago.get("prompt_lessons") or [], today.get("prompt_lessons") or [])
        d_d = _diff_string_lists(week_ago.get("do_rules") or [], today.get("do_rules") or [])
        a_d = _diff_string_lists(week_ago.get("avoid_rules") or [], today.get("avoid_rules") or [])
        prompt_vs_week_ago = {
            "base_date": week_ago["date"],
            "base_label": week_ago.get("active_playbook_label", ""),
            "changed": bool(l_d["changed"] or d_d["changed"] or a_d["changed"]),
            "lessons": l_d,
            "do_rules": d_d,
            "avoid_rules": a_d,
        }

    return {
        "today": today,
        "yesterday": yesterday,
        "prev_7d_avg": prior_avg,
        "today_vs_yesterday_pct": _pair_pct(yesterday, today),
        "yesterday_vs_prev7d_pct": _pair_pct(prior_avg, yesterday),
        "today_vs_prev7d_pct": _pair_pct(prior_avg, today),
        "prompt_vs_yesterday": prompt_vs_yesterday,
        "prompt_vs_week_ago": prompt_vs_week_ago,
    }


def _aggregate_system_daily_timeline(
    channels_out: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Aggregate per-channel 14-day daily rows into a system-wide daily timeline."""
    by_date: dict[str, dict[str, Any]] = {}
    for ch in channels_out:
        for row in ch.get("daily_timeline") or []:
            d = row["date"]
            acc = by_date.setdefault(
                d,
                {
                    "date": d,
                    "day_label": row["day_label"],
                    "is_today": row["is_today"],
                    "is_yesterday": row["is_yesterday"],
                    "data_source": "video_posted_fallback",
                    "produced_total": 0,
                    "videos_posted": 0,
                    "views": 0,
                    "likes": 0,
                    "comments": 0,
                    "shares": 0,
                    "followers_gained": 0,
                    "has_followers_api": False,
                    "prompt_changed_channels": [],
                    "prompt_content_changed_channels": [],
                },
            )
            acc["produced_total"] += int(row["produced_total"])
            acc["videos_posted"] += int(row["videos_posted"])
            acc["views"] += int(row["views"])
            acc["likes"] += int(row["likes"])
            acc["comments"] += int(row["comments"])
            acc["shares"] += int(row["shares"])
            if row.get("followers_gained") is not None:
                acc["followers_gained"] += int(row["followers_gained"])
                acc["has_followers_api"] = True
                acc["data_source"] = "api_daily_overview"
            if row.get("prompt_changed_today"):
                acc["prompt_changed_channels"].append(
                    {
                        "channel_id": ch["channel_id"],
                        "channel_name": ch["channel_name"],
                        "label": (row.get("changed_milestones") or [{}])[-1].get("label", ""),
                        "content_changed": bool(row.get("prompt_content_changed_today")),
                    }
                )
            if row.get("prompt_content_changed_today"):
                acc["prompt_content_changed_channels"].append(ch["channel_id"])

    chron: list[dict[str, Any]] = []
    for d in sorted(by_date.keys()):
        acc = by_date[d]
        vp = acc["videos_posted"]
        denom = max(1, vp) if vp > 0 else 0
        chron.append(
            {
                "date": d,
                "day_label": acc["day_label"],
                "is_today": acc["is_today"],
                "is_yesterday": acc["is_yesterday"],
                "data_source": acc["data_source"],
                "produced_total": acc["produced_total"],
                "videos_posted": vp,
                "views": acc["views"],
                "views_per_video": round(acc["views"] / denom, 0) if denom else 0.0,
                "likes": acc["likes"],
                "likes_per_video": round(acc["likes"] / denom, 1) if denom else 0.0,
                "comments": acc["comments"],
                "comments_per_video": round(acc["comments"] / denom, 2) if denom else 0.0,
                "shares": acc["shares"],
                "shares_per_video": round(acc["shares"] / denom, 1) if denom else 0.0,
                "followers_gained": acc["followers_gained"] if acc["has_followers_api"] else None,
                "prompt_changed_today": len(acc["prompt_changed_channels"]) > 0,
                "prompt_content_changed_today": len(acc["prompt_content_changed_channels"]) > 0,
                "prompt_changed_channels": acc["prompt_changed_channels"],
            }
        )

    for idx, row in enumerate(chron):
        prev = chron[idx - 1] if idx > 0 else None
        row["views_dod_pct"] = _safe_pct_delta(prev["views"], row["views"]) if prev else None
        row["views_per_video_dod_pct"] = (
            _safe_pct_delta(prev["views_per_video"], row["views_per_video"]) if prev else None
        )
        row["likes_dod_pct"] = _safe_pct_delta(prev["likes"], row["likes"]) if prev else None
        row["comments_dod_pct"] = _safe_pct_delta(prev["comments"], row["comments"]) if prev else None
        row["followers_dod_pct"] = (
            _safe_pct_delta(prev["followers_gained"], row["followers_gained"])
            if prev and prev["followers_gained"] is not None and row["followers_gained"] is not None
            else None
        )

    return list(reversed(chron)), _build_daily_comparison(chron)


def _serialize_milestone(m: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in m.items() if k != "changed_at_utc_dt"}


def get_hermes_prompt_impact(
    project_root: str,
    *,
    mode: str = "last_content_change",
    window: str = "3d",
    channel_id: str = "",
    channel_change_ids: dict[str, str] | None = None,
    allowed_channels: set[str] | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Compare production volume and View/Like/Comment/Share/Follow before vs after & day-by-day."""
    norm_mode = mode if mode in VALID_MODES else "last_content_change"
    norm_window = window if window in VALID_WINDOWS else "3d"
    win_days = VALID_WINDOWS[norm_window]
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)

    root = Path(project_root)
    playbooks_raw = _load_json_cached(root / "data" / "ai_learning_playbooks.json", f"pb::{root.resolve()}")
    directives_raw = _load_json_cached(root / "data" / "ai_prompt_directives.json", f"dir::{root.resolve()}")
    prod_events = _load_production_events(project_root)
    synced_at_vn, analytics_by_ch = _load_analytics_data(project_root)

    pb_by_norm: dict[str, tuple[str, dict[str, Any]]] = {}
    if isinstance(playbooks_raw, dict):
        for raw_cid, st in playbooks_raw.items():
            if isinstance(st, dict):
                n = _norm_ch(st.get("channel_id") or raw_cid)
                if n:
                    pb_by_norm[n] = (str(st.get("channel_id") or raw_cid), st)

    dir_by_norm: dict[str, dict[str, Any]] = {}
    if isinstance(directives_raw, dict):
        for raw_cid, st in directives_raw.items():
            if isinstance(st, dict):
                n = _norm_ch(st.get("channel_id") or raw_cid)
                if n:
                    dir_by_norm[n] = st

    candidate_ids: list[str] = list(DEFAULT_CHANNELS)
    seen_norms = {_norm_ch(ch) for ch in candidate_ids}
    for n, (orig_cid, _) in pb_by_norm.items():
        if n not in seen_norms:
            candidate_ids.append(orig_cid)
            seen_norms.add(n)

    normalized_allowed = (
        {_norm_ch(ch) for ch in allowed_channels if _norm_ch(ch)}
        if allowed_channels is not None
        else None
    )
    if normalized_allowed is not None:
        candidate_ids = [ch for ch in candidate_ids if _norm_ch(ch) in normalized_allowed]
        existing = {_norm_ch(ch) for ch in candidate_ids}
        for raw_ch in sorted(allowed_channels or ()):
            clean_ch = str(raw_ch or "").strip().lstrip("@")
            if clean_ch and _norm_ch(clean_ch) not in existing:
                candidate_ids.append(clean_ch)
                existing.add(_norm_ch(clean_ch))

    target_ch_norm = _norm_ch(channel_id)
    if target_ch_norm:
        candidate_ids = [ch for ch in candidate_ids if _norm_ch(ch) == target_ch_norm]

    norm_overrides = {
        _norm_ch(k): str(v).strip()
        for k, v in (channel_change_ids or {}).items()
        if _norm_ch(k) and str(v or "").strip()
    }

    prod_by_ch: dict[str, list[tuple[str, str, datetime]]] = {}
    for item in prod_events:
        prod_by_ch.setdefault(item[0], []).append(item)

    channels_out: list[dict[str, Any]] = []
    pooled_before_videos: list[dict[str, Any]] = []
    pooled_after_videos: list[dict[str, Any]] = []
    sum_before_prod = 0
    sum_after_prod = 0
    sum_before_rate = 0.0
    sum_after_rate = 0.0
    sum_before_by_source: Counter[str] = Counter()
    sum_after_by_source: Counter[str] = Counter()
    sum_followers_current = 0
    sum_growth24h_followers = 0
    sum_before_followers: int | None = None
    sum_after_followers: int | None = None
    sum_before_followers_rate = 0.0
    sum_after_followers_rate = 0.0
    has_any_daily_followers = False
    verdict_counts: Counter[str] = Counter()

    for cid in candidate_ids:
        ch_norm = _norm_ch(cid)
        pb_state = pb_by_norm.get(ch_norm, (cid, {}))[1]
        dir_state = dir_by_norm.get(ch_norm)
        milestones = _build_channel_milestones(pb_state, dir_state)
        selected = _select_milestone(
            milestones,
            mode=norm_mode,
            explicit_change_id=norm_overrides.get(ch_norm, ""),
        )
        ch_prod = prod_by_ch.get(ch_norm, [])
        ch_an = analytics_by_ch.get(ch_norm) or {}
        ch_videos = ch_an.get("videos") or []
        daily_by_date = ch_an.get("daily_by_date") or {}
        followers_cur = int(ch_an.get("followers") or 0)
        g24_followers = int(ch_an.get("growth24h_followers") or 0)
        sum_followers_current += followers_cur
        sum_growth24h_followers += g24_followers

        daily_timeline, daily_comparison = _build_channel_daily_timeline(
            milestones=milestones,
            ch_prod=ch_prod,
            ch_videos=ch_videos,
            daily_by_date=daily_by_date,
            now_utc=ref_now,
        )

        if selected is None:
            channels_out.append(
                {
                    "channel_id": cid,
                    "channel_name": CHANNEL_LABELS.get(cid, cid),
                    "hermes_enabled": bool(pb_state.get("enabled", False)),
                    "hermes_mode": str(pb_state.get("mode") or "semi_auto"),
                    "active_version": int(pb_state.get("active_version") or 0),
                    "followers": followers_cur,
                    "growth24h_followers": g24_followers,
                    "has_pending_playbook": bool(pb_state.get("pending_playbook")),
                    "has_pending_directive": bool((dir_state or {}).get("pending_directive")),
                    "milestones_count": 0,
                    "content_changes_count": 0,
                    "selected_milestone": None,
                    "milestones": [],
                    "before": None,
                    "after": None,
                    "delta": None,
                    "after_window_incomplete": False,
                    "verdict": "no_prompt_change",
                    "verdict_label": "Chưa có lịch sử đổi Prompt",
                    "version_periods": [],
                    "daily_timeline": daily_timeline,
                    "daily_comparison": daily_comparison,
                }
            )
            verdict_counts["no_prompt_change"] += 1
            continue

        cutoff_utc: datetime = selected["changed_at_utc_dt"]
        if win_days is not None:
            before_start = cutoff_utc - timedelta(days=win_days)
            after_end = min(ref_now, cutoff_utc + timedelta(days=win_days))
            before_days = float(win_days)
            after_days = max((after_end - cutoff_utc).total_seconds() / 86400.0, 0.0)
            incomplete_after = after_days < (win_days * 0.75)
        else:
            before_start = None
            after_end = ref_now
            before_candidates = [e[2] for e in ch_prod if e[2] < cutoff_utc] + [
                v["posted_at_utc"] for v in ch_videos if v["posted_at_utc"] < cutoff_utc
            ]
            earliest_b = min(before_candidates, default=cutoff_utc)
            before_days = max((cutoff_utc - earliest_b).total_seconds() / 86400.0, 0.25) if before_candidates else 0.0
            after_days = max((after_end - cutoff_utc).total_seconds() / 86400.0, 0.0)
            incomplete_after = after_days < 1.0

        b_prod = [
            e for e in ch_prod if e[2] < cutoff_utc and (before_start is None or e[2] >= before_start)
        ]
        a_prod = [e for e in ch_prod if cutoff_utc <= e[2] <= after_end]

        b_vids = [
            v
            for v in ch_videos
            if v["posted_at_utc"] < cutoff_utc and (before_start is None or v["posted_at_utc"] >= before_start)
        ]
        a_vids = [v for v in ch_videos if cutoff_utc <= v["posted_at_utc"] <= after_end]

        b_fol, b_fol_days = _aggregate_daily_followers_in_range(
            daily_by_date, before_start, cutoff_utc, include_end_date=False
        )
        a_fol, a_fol_days = _aggregate_daily_followers_in_range(
            daily_by_date, cutoff_utc, after_end, include_end_date=True
        )

        before_prod_sum = _summarize_production(b_prod, before_days)
        after_prod_sum = _summarize_production(a_prod, after_days)
        before_tt_sum = _summarize_tiktok(
            b_vids, before_days, followers_gained=b_fol, followers_days=b_fol_days
        )
        after_tt_sum = _summarize_tiktok(
            a_vids, after_days, followers_gained=a_fol, followers_days=a_fol_days
        )

        fol_diff = (
            (after_tt_sum["followers_gained"] - before_tt_sum["followers_gained"])
            if before_tt_sum["followers_gained"] is not None and after_tt_sum["followers_gained"] is not None
            else None
        )
        fol_rate_diff = (
            round(after_tt_sum["followers_per_day"] - before_tt_sum["followers_per_day"], 1)
            if before_tt_sum["followers_per_day"] is not None and after_tt_sum["followers_per_day"] is not None
            else None
        )

        delta = {
            "produced_total_diff": after_prod_sum["total"] - before_prod_sum["total"],
            "produced_total_pct": _safe_pct_delta(before_prod_sum["total"], after_prod_sum["total"]),
            "produced_per_day_diff": round(after_prod_sum["per_day"] - before_prod_sum["per_day"], 1),
            "produced_per_day_pct": _safe_pct_delta(before_prod_sum["per_day"], after_prod_sum["per_day"]),
            "tiktok_videos_diff": after_tt_sum["videos_count"] - before_tt_sum["videos_count"],
            "median_views_diff": round(after_tt_sum["median_views"] - before_tt_sum["median_views"], 0),
            "median_views_pct": _safe_pct_delta(before_tt_sum["median_views"], after_tt_sum["median_views"]),
            "avg_views_diff": round(after_tt_sum["avg_views"] - before_tt_sum["avg_views"], 0),
            "avg_views_pct": _safe_pct_delta(before_tt_sum["avg_views"], after_tt_sum["avg_views"]),
            "total_likes_diff": after_tt_sum["total_likes"] - before_tt_sum["total_likes"],
            "avg_likes_pct": _safe_pct_delta(before_tt_sum["avg_likes"], after_tt_sum["avg_likes"]),
            "likes_per_1000_diff": round(after_tt_sum["likes_per_1000"] - before_tt_sum["likes_per_1000"], 1),
            "total_comments_diff": after_tt_sum["total_comments"] - before_tt_sum["total_comments"],
            "avg_comments_pct": _safe_pct_delta(before_tt_sum["avg_comments"], after_tt_sum["avg_comments"]),
            "comments_per_1000_diff": round(
                after_tt_sum["comments_per_1000"] - before_tt_sum["comments_per_1000"], 2
            ),
            "total_shares_diff": after_tt_sum["total_shares"] - before_tt_sum["total_shares"],
            "avg_shares_pct": _safe_pct_delta(before_tt_sum["avg_shares"], after_tt_sum["avg_shares"]),
            "followers_gained_diff": fol_diff,
            "followers_per_day_diff": fol_rate_diff,
            "followers_per_day_pct": _safe_pct_delta(
                before_tt_sum["followers_per_day"], after_tt_sum["followers_per_day"]
            ),
            "median_score_diff": round(after_tt_sum["median_score"] - before_tt_sum["median_score"], 1),
            "median_score_pct": _safe_pct_delta(before_tt_sum["median_score"], after_tt_sum["median_score"]),
            "engagement_per_1k_diff": round(
                after_tt_sum["avg_engagement_per_1k"] - before_tt_sum["avg_engagement_per_1k"], 1
            ),
            "engagement_per_1k_pct": _safe_pct_delta(
                before_tt_sum["avg_engagement_per_1k"], after_tt_sum["avg_engagement_per_1k"]
            ),
            "views_1k_plus_rate_diff": round(
                after_tt_sum["views_1k_plus_rate"] - before_tt_sum["views_1k_plus_rate"], 1
            ),
        }

        verdict_code, verdict_label = _evaluate_verdict(
            before_prod_sum, after_prod_sum, before_tt_sum, after_tt_sum, delta
        )
        verdict_counts[verdict_code] += 1

        sum_before_prod += before_prod_sum["total"]
        sum_after_prod += after_prod_sum["total"]
        sum_before_rate += before_prod_sum["per_day"]
        sum_after_rate += after_prod_sum["per_day"]
        if before_tt_sum["followers_gained"] is not None or after_tt_sum["followers_gained"] is not None:
            has_any_daily_followers = True
            sum_before_followers = (sum_before_followers or 0) + (before_tt_sum["followers_gained"] or 0)
            sum_after_followers = (sum_after_followers or 0) + (after_tt_sum["followers_gained"] or 0)
            sum_before_followers_rate += before_tt_sum["followers_per_day"] or 0.0
            sum_after_followers_rate += after_tt_sum["followers_per_day"] or 0.0
        for sk in SOURCE_KEYS:
            sum_before_by_source[sk] += before_prod_sum["by_source"].get(sk, 0)
            sum_after_by_source[sk] += after_prod_sum["by_source"].get(sk, 0)
        pooled_before_videos.extend(b_vids)
        pooled_after_videos.extend(a_vids)

        periods = _compute_version_periods(milestones, ch_prod, ch_videos, ref_now)

        channels_out.append(
            {
                "channel_id": cid,
                "channel_name": CHANNEL_LABELS.get(cid, cid),
                "hermes_enabled": bool(pb_state.get("enabled", False)),
                "hermes_mode": str(pb_state.get("mode") or "semi_auto"),
                "active_version": int(pb_state.get("active_version") or 0),
                "followers": followers_cur,
                "growth24h_followers": g24_followers,
                "has_pending_playbook": bool(pb_state.get("pending_playbook")),
                "has_pending_directive": bool((dir_state or {}).get("pending_directive")),
                "milestones_count": len(milestones),
                "content_changes_count": sum(1 for m in milestones if m.get("content_changed")),
                "selected_milestone": _serialize_milestone(selected),
                "milestones": [_serialize_milestone(m) for m in reversed(milestones)],
                "before": {
                    "start_at": _to_vn_iso(before_start) if before_start else "Từ đầu",
                    "end_at": _to_vn_iso(cutoff_utc),
                    "produced": before_prod_sum,
                    "tiktok": before_tt_sum,
                },
                "after": {
                    "start_at": _to_vn_iso(cutoff_utc),
                    "end_at": _to_vn_iso(after_end),
                    "produced": after_prod_sum,
                    "tiktok": after_tt_sum,
                },
                "delta": delta,
                "after_window_incomplete": incomplete_after,
                "verdict": verdict_code,
                "verdict_label": verdict_label,
                "version_periods": list(reversed(periods)),
                "daily_timeline": daily_timeline,
                "daily_comparison": daily_comparison,
            }
        )

    pooled_before_tt = _summarize_tiktok(pooled_before_videos, win_days or 1.0)
    pooled_after_tt = _summarize_tiktok(pooled_after_videos, win_days or 1.0)
    sys_daily_timeline, sys_daily_comparison = _aggregate_system_daily_timeline(channels_out)

    def _source_dict(cnt: Counter[str]) -> dict[str, int]:
        fbp = int(cnt.get("facebook_page", 0))
        fbg = int(cnt.get("facebook_group", 0))
        return {
            "article": int(cnt.get("article", 0)),
            "tiktok": int(cnt.get("tiktok", 0)),
            "facebook_page": fbp,
            "facebook_group": fbg,
            "facebook": fbp + fbg,
            "vnego": int(cnt.get("vnego", 0)),
            "youtube": int(cnt.get("youtube", 0)),
        }

    sum_before_rate_r = round(sum_before_rate, 1)
    sum_after_rate_r = round(sum_after_rate, 1)
    sum_bf_rate_r = round(sum_before_followers_rate, 1) if has_any_daily_followers else None
    sum_af_rate_r = round(sum_after_followers_rate, 1) if has_any_daily_followers else None

    return {
        "generated_at": _to_vn_iso(ref_now),
        "analytics_synced_at": synced_at_vn,
        "has_daily_api_series": has_any_daily_followers,
        "mode": norm_mode,
        "window": norm_window,
        "summary": {
            "channels_total": len(channels_out),
            "channels_with_changes": sum(1 for c in channels_out if c["milestones_count"] > 0),
            "channels_improved": int(verdict_counts["improved_strong"] + verdict_counts["improved"]),
            "channels_stable": int(verdict_counts["stable"]),
            "channels_declined": int(verdict_counts["declined"] + verdict_counts["watch"]),
            "channels_waiting": int(
                verdict_counts["waiting_after"] + verdict_counts["missing_before"] + verdict_counts["no_prompt_change"]
            ),
            "followers_current": sum_followers_current,
            "growth24h_followers": sum_growth24h_followers,
            "before_followers_gained": sum_before_followers,
            "after_followers_gained": sum_after_followers,
            "before_followers_per_day": sum_bf_rate_r,
            "after_followers_per_day": sum_af_rate_r,
            "followers_per_day_pct": _safe_pct_delta(sum_bf_rate_r, sum_af_rate_r),
            "before_produced_total": sum_before_prod,
            "after_produced_total": sum_after_prod,
            "produced_total_pct": _safe_pct_delta(sum_before_prod, sum_after_prod),
            "before_produced_per_day": sum_before_rate_r,
            "after_produced_per_day": sum_after_rate_r,
            "produced_per_day_diff": round(sum_after_rate_r - sum_before_rate_r, 1),
            "produced_per_day_pct": _safe_pct_delta(sum_before_rate_r, sum_after_rate_r),
            "before_by_source": _source_dict(sum_before_by_source),
            "after_by_source": _source_dict(sum_after_by_source),
            "before_tiktok_videos": pooled_before_tt["videos_count"],
            "after_tiktok_videos": pooled_after_tt["videos_count"],
            "before_median_views": pooled_before_tt["median_views"],
            "after_median_views": pooled_after_tt["median_views"],
            "median_views_diff": round(pooled_after_tt["median_views"] - pooled_before_tt["median_views"], 0),
            "median_views_pct": _safe_pct_delta(pooled_before_tt["median_views"], pooled_after_tt["median_views"]),
            "before_avg_views": pooled_before_tt["avg_views"],
            "after_avg_views": pooled_after_tt["avg_views"],
            "avg_views_pct": _safe_pct_delta(pooled_before_tt["avg_views"], pooled_after_tt["avg_views"]),
            "before_total_likes": pooled_before_tt["total_likes"],
            "after_total_likes": pooled_after_tt["total_likes"],
            "before_avg_likes": pooled_before_tt["avg_likes"],
            "after_avg_likes": pooled_after_tt["avg_likes"],
            "avg_likes_pct": _safe_pct_delta(pooled_before_tt["avg_likes"], pooled_after_tt["avg_likes"]),
            "before_total_comments": pooled_before_tt["total_comments"],
            "after_total_comments": pooled_after_tt["total_comments"],
            "before_avg_comments": pooled_before_tt["avg_comments"],
            "after_avg_comments": pooled_after_tt["avg_comments"],
            "avg_comments_pct": _safe_pct_delta(pooled_before_tt["avg_comments"], pooled_after_tt["avg_comments"]),
            "before_total_shares": pooled_before_tt["total_shares"],
            "after_total_shares": pooled_after_tt["total_shares"],
            "before_avg_shares": pooled_before_tt["avg_shares"],
            "after_avg_shares": pooled_after_tt["avg_shares"],
            "avg_shares_pct": _safe_pct_delta(pooled_before_tt["avg_shares"], pooled_after_tt["avg_shares"]),
            "before_median_score": pooled_before_tt["median_score"],
            "after_median_score": pooled_after_tt["median_score"],
            "median_score_diff": round(pooled_after_tt["median_score"] - pooled_before_tt["median_score"], 1),
            "median_score_pct": _safe_pct_delta(pooled_before_tt["median_score"], pooled_after_tt["median_score"]),
            "before_engagement_per_1k": pooled_before_tt["avg_engagement_per_1k"],
            "after_engagement_per_1k": pooled_after_tt["avg_engagement_per_1k"],
            "engagement_per_1k_pct": _safe_pct_delta(
                pooled_before_tt["avg_engagement_per_1k"], pooled_after_tt["avg_engagement_per_1k"]
            ),
            "before_views_1k_plus_rate": pooled_before_tt["views_1k_plus_rate"],
            "after_views_1k_plus_rate": pooled_after_tt["views_1k_plus_rate"],
            "views_1k_plus_rate_diff": round(
                pooled_after_tt["views_1k_plus_rate"] - pooled_before_tt["views_1k_plus_rate"], 1
            ),
        },
        "daily_timeline": sys_daily_timeline,
        "daily_comparison": sys_daily_comparison,
        "channels": channels_out,
    }
