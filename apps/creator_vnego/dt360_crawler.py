"""Fast REST API crawler for Dân Trí DT360 vertical short videos (`https://dantri.com.vn/dt360.htm`).

Uses Dân Trí's official category feed endpoint:
    GET https://webapi.dantri.com.vn/api/articles/recent-by-cate/1412/{offset}/{limit}?onlyId=false
No headless browser needed: returns exact ISO `distributionDate`, `durationInSeconds`,
`category.name`, `sapo`, `isPr`, and direct 1080p HLS `.m3u8` streams on `vcdn.dantri.com.vn`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import requests

from apps.creator_vnego.config import VN_TZ

DT360_CATE_ID = 1412
DT360_API_BASE = "https://webapi.dantri.com.vn/api/articles/recent-by-cate"
DT360_SITE_BASE = "https://dantri.com.vn"
DT360_VOD_BASE = "https://vcdn.dantri.com.vn"
DT360_IMG_BASE = "https://icdn.dantri.com.vn"


def _parse_iso_vn(raw: str) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        # Handle variable fractional seconds e.g. 2026-12-01T08:29:52.15
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        else:
            dt = dt.astimezone(VN_TZ)
        return dt
    except ValueError:
        return None


def _format_relative_vn(age_hours: float) -> str:
    if age_hours < 1.0:
        mins = max(1, int(round(age_hours * 60)))
        return f"{mins} phút trước"
    if age_hours < 24.0:
        return f"{int(round(age_hours))} giờ trước"
    days = max(1, int(round(age_hours / 24.0)))
    return f"{days} ngày trước"


def build_dt360_hls_urls(stream_local_path: str) -> tuple[str, str]:
    """Return `(hd_1080p_m3u8, master_playlist_m3u8)` from `videoInNews.streamLocalPath`."""
    rel = str(stream_local_path or "").strip()
    if not rel:
        return "", ""
    if rel.startswith("http"):
        master = rel
    else:
        if not rel.startswith("/"):
            rel = "/" + rel
        master = f"{DT360_VOD_BASE}{rel}"

    hd = master
    if master.endswith("/playlist.m3u8"):
        hd = master[: -len("/playlist.m3u8")] + "/1080p.m3u8"
    return hd, master


def crawl_dt360_feed(
    *,
    only_today: bool = True,
    max_age_days: int = 0,
    min_duration_sec: int = 12,
    max_duration_sec: int = 240,
    max_items: int = 40,
    max_pages: int = 6,
    page_size: int = 20,
) -> list[dict[str, Any]]:
    """Fetch fresh DT360 short videos via Dân Trí REST API with exact date & duration filtering."""
    now_vn = datetime.now(VN_TZ)
    max_hours = float(max_age_days) * 24.0 if max_age_days > 0 else 0.0
    collected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Referer": "https://dantri.com.vn/dt360.htm",
        "Accept": "application/json",
    }

    print(f"   🌐 [Dân Trí DT360] Quét API chính thức (cate={DT360_CATE_ID})...")
    for page_idx in range(max(1, max_pages)):
        if len(collected) >= max_items:
            break
        offset = page_idx * page_size
        api_url = f"{DT360_API_BASE}/{DT360_CATE_ID}/{offset}/{page_size}?onlyId=false"
        try:
            resp = requests.get(api_url, headers=headers, timeout=20)
            if resp.status_code != 200:
                print(f"      ⚠️ DT360 API HTTP {resp.status_code} tại offset={offset}")
                break
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                break
        except Exception as err:
            print(f"      ⚠️ Lỗi gọi DT360 API: {err}")
            break

        old_streak = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            aid = str(row.get("id") or "").strip()
            if not aid or aid in seen_ids:
                continue
            seen_ids.add(aid)

            if row.get("isPr"):
                continue

            video_info = row.get("videoInNews")
            if not isinstance(video_info, dict):
                continue
            stream_rel = str(video_info.get("streamLocalPath") or "").strip()
            if not stream_rel:
                continue

            pub_dt = _parse_iso_vn(str(row.get("distributionDate") or ""))
            if pub_dt is None:
                continue
            age_hours = max(0.0, (now_vn - pub_dt).total_seconds() / 3600.0)
            is_today = pub_dt.date() == now_vn.date()

            if max_hours > 0:
                within_window = age_hours <= max_hours
            elif only_today:
                within_window = is_today
            else:
                within_window = True

            if not within_window:
                old_streak += 1
                continue
            old_streak = 0

            dur = int(video_info.get("durationInSeconds") or 0)
            if dur > 0 and (dur < min_duration_sec or dur > max_duration_sec):
                continue

            hd_m3u8, master_m3u8 = build_dt360_hls_urls(stream_rel)
            local_path = str(row.get("localPath") or "").strip()
            full_url = (
                local_path
                if local_path.startswith("http")
                else f"{DT360_SITE_BASE}{local_path if local_path.startswith('/') else '/' + local_path}"
            )
            cat_obj = row.get("category") if isinstance(row.get("category"), dict) else {}
            category_name = str(cat_obj.get("name") or "DT360").strip()
            authors = row.get("listAuthor") if isinstance(row.get("listAuthor"), list) else []
            author_name = ", ".join(
                str(a.get("authorName") or "").strip()
                for a in authors
                if isinstance(a, dict) and a.get("authorName")
            )
            thumb_rel = str(row.get("imagePath") or video_info.get("avatar") or "").strip()
            thumb_url = (
                thumb_rel
                if thumb_rel.startswith("http")
                else (f"{DT360_IMG_BASE}{thumb_rel}" if thumb_rel else "")
            )
            sapo = str(row.get("sapo") or "").strip()
            if sapo.startswith("(Dân trí) -"):
                sapo = sapo[len("(Dân trí) -") :].strip()

            vid_num = str(video_info.get("id") or aid)
            collected.append(
                {
                    "source_portal": "dantri_dt360",
                    "source_label": "Dân Trí DT360",
                    "vid": f"dt360_{vid_num}",
                    "aid": f"dt360_{aid}",
                    "video_id": f"dt360_{aid}",
                    "title": str(row.get("title") or "").strip(),
                    "description": sapo,
                    "category": category_name,
                    "feed_slug": "dt360",
                    "vcate": str(cat_obj.get("id") or DT360_CATE_ID),
                    "duration": dur,
                    "time_post": _format_relative_vn(age_hours),
                    "published_at": pub_dt.isoformat(),
                    "age_hours": round(age_hours, 2),
                    "is_today": is_today,
                    "author": author_name,
                    "url": full_url,
                    "thumb": thumb_url,
                    "hd_m3u8": hd_m3u8,
                    "master_m3u8": master_m3u8,
                    "referer": "https://dantri.com.vn/",
                }
            )
            if len(collected) >= max_items:
                break

        if (only_today or max_age_days > 0) and old_streak >= 6:
            break

    collected.sort(key=lambda x: (x.get("age_hours") is None, x.get("age_hours") or 999.0))
    return collected
