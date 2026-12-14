"""YouTube Shorts crawler with yt-dlp primary and browser-based MP4 fallback."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import html as html_lib
import os
import re
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from apps.creator_youtube.config import VN_TZ, normalize_youtube_shorts_url
from apps.creator_youtube.ytsave_downloader import download_via_ytsave


def _parse_upload_datetime(info: dict[str, Any]) -> datetime | None:
    """Parse upload datetime from yt-dlp or HTML metadata (`timestamp`, `release_timestamp`, `upload_date`)."""
    for ts_key in ("timestamp", "release_timestamp"):
        raw_ts = info.get(ts_key)
        if raw_ts not in (None, ""):
            try:
                return datetime.fromtimestamp(float(raw_ts), tz=timezone.utc).astimezone(VN_TZ)
            except (TypeError, ValueError, OSError):
                pass
    raw_date = str(info.get("upload_date") or "").strip()
    if len(raw_date) == 8 and raw_date.isdigit():
        try:
            return datetime.strptime(raw_date, "%Y%m%d").replace(tzinfo=VN_TZ)
        except ValueError:
            pass
    if len(raw_date) >= 10 and raw_date[4] == "-" and raw_date[7] == "-":
        try:
            return datetime.strptime(raw_date[:10], "%Y-%m-%d").replace(tzinfo=VN_TZ)
        except ValueError:
            pass
    return None


def _parse_iso8601_duration(raw: str) -> float | None:
    """Parse ISO-8601 duration like PT42S or PT1M15S into seconds."""
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", str(raw or "").strip(), re.I)
    if not m:
        return None
    h = int(m.group(1) or 0)
    mi = int(m.group(2) or 0)
    s = int(m.group(3) or 0)
    total = h * 3600 + mi * 60 + s
    return float(total) if total > 0 else None


def _parse_html_short_meta(page_html: str) -> dict[str, Any]:
    """Extract upload_date, duration, title, description quickly from raw YouTube HTML."""
    if not page_html:
        return {}
    out: dict[str, Any] = {}

    # Upload / publish date
    date_match = (
        re.search(r'"publishDate"\s*:\s*"(\d{4}-\d{2}-\d{2})', page_html)
        or re.search(r'"uploadDate"\s*:\s*"(\d{4}-\d{2}-\d{2})', page_html)
        or re.search(r'itemprop="uploadDate"\s+content="(\d{4}-\d{2}-\d{2})', page_html)
        or re.search(r'itemprop="datePublished"\s+content="(\d{4}-\d{2}-\d{2})', page_html)
    )
    if date_match:
        out["upload_date"] = date_match.group(1).replace("-", "")

    # Duration
    len_match = re.search(r'"lengthSeconds"\s*:\s*"(\d+)"', page_html)
    if len_match:
        out["duration"] = float(len_match.group(1))
    else:
        iso_match = re.search(r'itemprop="duration"\s+content="(PT[^"]+)"', page_html)
        if iso_match:
            parsed_dur = _parse_iso8601_duration(iso_match.group(1))
            if parsed_dur is not None:
                out["duration"] = parsed_dur

    # Title & Description
    title_match = re.search(r'<meta\s+name="title"\s+content="([^"]+)"', page_html)
    if title_match:
        out["title"] = html_lib.unescape(title_match.group(1)).strip()

    desc_match = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', page_html)
    if desc_match:
        out["description"] = html_lib.unescape(desc_match.group(1)).strip()

    view_match = re.search(r'"viewCount"\s*:\s*"(\d+)"', page_html)
    if view_match:
        out["view_count"] = int(view_match.group(1))

    return out


def _probe_single_short_meta_http(video_url: str) -> dict[str, Any]:
    """Fast ~0.3s HTTP metadata probe avoiding yt-dlp JS/format resolution overhead."""
    req = urllib.request.Request(
        video_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            # Read up to 1.2MB so ytInitialPlayerResponse (publishDate/lengthSeconds) is included
            raw = resp.read(1_200_000).decode("utf-8", errors="ignore")
        return _parse_html_short_meta(raw)
    except Exception:
        return {}


def _probe_single_short_meta_ytdlp(video_url: str) -> dict[str, Any]:
    """Fallback yt-dlp metadata probe with tight timeouts."""
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "ignoreerrors": True,
        "noplaylist": True,
        "socket_timeout": 10,
        "retries": 1,
        "extractor_retries": 1,
        "check_formats": False,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(video_url, download=False)
            return info if isinstance(info, dict) else {}
    except Exception:
        return {}


def _probe_single_short_meta(video_url: str) -> dict[str, Any]:
    """Fetch lightweight metadata (upload_date, duration, description) fast via HTTP with yt-dlp fallback."""
    fast = _probe_single_short_meta_http(video_url)
    if fast.get("upload_date") and fast.get("duration") is not None:
        return fast
    fallback = _probe_single_short_meta_ytdlp(video_url)
    if fallback:
        merged = dict(fast)
        merged.update({k: v for k, v in fallback.items() if v not in (None, "")})
        return merged
    return fast


def crawl_youtube_shorts(
    channel_url: str,
    *,
    lookback_days: int = 180,
    max_scan: int = 120,
    max_items: int = 60,
    min_duration_sec: int = 5,
    max_duration_sec: int = 180,
    skip_video_ids: set[str] | None = None,
    verbose: bool = False,
    probe_fn=None,
    flat_extract_fn=None,
) -> dict[str, Any]:
    """Crawl a YouTube channel's `/shorts` tab and collect Shorts published within `lookback_days` (default 6 months).

    Returns ``{"channel_name": str, "shorts_url": str, "items": list[dict], "scanned_total": int}``.
    """
    shorts_url, derived_name = normalize_youtube_shorts_url(channel_url)
    now_dt = datetime.now(VN_TZ)
    eff_lookback = int(lookback_days or 0)
    cutoff_dt = (now_dt - timedelta(days=eff_lookback)) if eff_lookback > 0 else None
    skip_ids = {str(x).strip() for x in (skip_video_ids or set()) if str(x).strip()}

    if verbose:
        print(f"   🔎 Đang tải danh sách Shorts từ {shorts_url} (tối đa {max_scan} mục)...", flush=True)

    if flat_extract_fn is not None:
        playlist_info = flat_extract_fn(shorts_url, max_scan)
    else:
        import yt_dlp

        flat_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "playlistend": max(20, min(1500, int(max_scan))),
            "ignoreerrors": True,
            "socket_timeout": 15,
            "retries": 1,
            "extractor_retries": 1,
        }
        with yt_dlp.YoutubeDL(flat_opts) as ydl:
            playlist_info = ydl.extract_info(shorts_url, download=False) or {}

    if not isinstance(playlist_info, dict):
        playlist_info = {}

    channel_name = (
        str(
            playlist_info.get("channel")
            or playlist_info.get("uploader")
            or playlist_info.get("title")
            or derived_name
        )
        .replace(" - Shorts", "")
        .strip()
        or derived_name
    )
    raw_entries = [e for e in (playlist_info.get("entries") or []) if isinstance(e, dict)]

    # Pre-filter unavailable/duplicate/already-processed entries BEFORE probing any network metadata!
    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    skipped_known = 0
    for entry in raw_entries:
        vid = str(entry.get("id") or "").strip()
        if not vid or vid in seen_ids:
            continue
        seen_ids.add(vid)
        if vid in skip_ids:
            skipped_known += 1
            continue
        live_status = str(entry.get("live_status") or "").lower()
        if live_status in {"is_live", "is_upcoming"}:
            continue
        title = str(entry.get("title") or "").strip()
        if title in {"[Private video]", "[Deleted video]"}:
            continue
        candidates.append(entry)

    if verbose:
        print(
            f"   📋 Lấy được {len(raw_entries)} Shorts từ kênh "
            f"(bỏ qua {skipped_known} đã dựng trước đó, còn {len(candidates)} ứng viên). "
            f"Đang kiểm tra ngày đăng & thời lượng...",
            flush=True,
        )

    meta_prober = probe_fn or _probe_single_short_meta
    use_parallel = probe_fn is None and len(candidates) > 1
    collected: list[dict[str, Any]] = []
    consecutive_too_old = 0
    probed_count = 0

    def _consume_entry(entry: dict[str, Any], full_meta: dict[str, Any] | None) -> bool:
        """Process one entry + optional probed metadata. Returns True if caller should stop early."""
        nonlocal consecutive_too_old
        vid = str(entry.get("id") or "").strip()
        title = str(entry.get("title") or "").strip()
        video_url = f"https://www.youtube.com/shorts/{vid}"
        duration = entry.get("duration")
        upload_dt = _parse_upload_datetime(entry)
        description = str(entry.get("description") or "").strip()
        view_count = entry.get("view_count")

        if full_meta:
            if not title:
                title = str(full_meta.get("title") or "").strip()
            if full_meta.get("duration") is not None:
                duration = full_meta.get("duration")
            if not description:
                description = str(full_meta.get("description") or "").strip()
            if view_count is None:
                view_count = full_meta.get("view_count")
            if upload_dt is None:
                upload_dt = _parse_upload_datetime(full_meta)

        if upload_dt is not None:
            if cutoff_dt is not None and upload_dt < cutoff_dt:
                consecutive_too_old += 1
                if consecutive_too_old >= 3:
                    return True
                return False
            consecutive_too_old = 0
            age_days = max(0.0, (now_dt - upload_dt).total_seconds() / 86400.0)
            upload_date_str = upload_dt.strftime("%Y-%m-%d")
        else:
            age_days = None
            upload_date_str = ""

        dur_sec = 0.0
        if duration not in (None, ""):
            try:
                dur_sec = float(duration)
            except (TypeError, ValueError):
                dur_sec = 0.0
        if dur_sec > 0 and (dur_sec < min_duration_sec or dur_sec > max_duration_sec):
            return False

        thumbnails = entry.get("thumbnails") if isinstance(entry.get("thumbnails"), list) else []
        thumb_url = str(
            entry.get("thumbnail")
            or (thumbnails[-1].get("url") if thumbnails and isinstance(thumbnails[-1], dict) else "")
            or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        )

        collected.append(
            {
                "video_id": vid,
                "url": video_url,
                "title": title or f"YouTube Short {vid}",
                "description": description[:600],
                "duration": round(dur_sec, 1),
                "upload_date": upload_date_str,
                "age_days": round(age_days, 1) if age_days is not None else None,
                "view_count": int(view_count) if isinstance(view_count, (int, float)) else None,
                "thumbnail": thumb_url,
                "channel_name": channel_name,
            }
        )
        return False

    if not use_parallel:
        for entry in candidates:
            if len(collected) >= max_items:
                break
            vid = str(entry.get("id") or "").strip()
            needs_probe = (_parse_upload_datetime(entry) is None) or (entry.get("duration") is None)
            full_meta = meta_prober(f"https://www.youtube.com/shorts/{vid}") if needs_probe else None
            if needs_probe:
                probed_count += 1
            if _consume_entry(entry, full_meta):
                break
    else:
        batch_size = 5
        idx = 0
        with ThreadPoolExecutor(max_workers=batch_size) as pool:
            while idx < len(candidates) and len(collected) < max_items:
                needed = max_items - len(collected)
                take = min(batch_size, max(1, needed), len(candidates) - idx)
                batch = candidates[idx : idx + take]
                idx += take

                probe_targets: list[tuple[int, str]] = []
                for b_i, entry in enumerate(batch):
                    if (_parse_upload_datetime(entry) is None) or (entry.get("duration") is None):
                        vid = str(entry.get("id") or "").strip()
                        probe_targets.append((b_i, f"https://www.youtube.com/shorts/{vid}"))

                probed_map: dict[int, dict[str, Any]] = {}
                if probe_targets:
                    futures = {pool.submit(meta_prober, url): b_i for b_i, url in probe_targets}
                    for fut, b_i in futures.items():
                        try:
                            probed_map[b_i] = fut.result(timeout=15) or {}
                        except Exception:
                            probed_map[b_i] = {}
                    probed_count += len(probe_targets)

                stop_early = False
                for b_i, entry in enumerate(batch):
                    if len(collected) >= max_items:
                        break
                    if _consume_entry(entry, probed_map.get(b_i)):
                        stop_early = True
                        break

                if verbose:
                    print(
                        f"   ⏳ Đã kiểm tra {probed_count} Shorts mới → hợp lệ: {len(collected)}/{max_items}",
                        flush=True,
                    )
                if stop_early:
                    break

    return {
        "channel_name": channel_name,
        "shorts_url": shorts_url,
        "items": collected,
        "scanned_total": len(raw_entries),
        "skipped_known_count": skipped_known,
    }


def _compute_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _probe_media_dimensions(path: str) -> tuple[int, int, float]:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height:format=duration",
                "-of",
                "default=noprint_wrappers=1",
                path,
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=15,
        )
        w, h, dur = 0, 0, 0.0
        for line in out.splitlines():
            if line.startswith("width="):
                w = int(float(line.split("=", 1)[1]))
            elif line.startswith("height="):
                h = int(float(line.split("=", 1)[1]))
            elif line.startswith("duration="):
                dur = float(line.split("=", 1)[1])
        return w, h, dur
    except Exception:
        return 0, 0, 0.0


def cleanup_youtube_download_artifacts(output_dir: str, video_id: str) -> int:
    """Remove every yt-dlp/YTSave artifact for one video, including partial files."""
    clean_id = str(video_id or "").strip()
    if not clean_id or not os.path.isdir(output_dir):
        return 0
    prefix = f"yt_{clean_id}."
    removed = 0
    for name in os.listdir(output_dir):
        if not name.startswith(prefix):
            continue
        path = os.path.join(output_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            os.remove(path)
            removed += 1
        except OSError as cleanup_error:
            print(f"   ⚠️ [YouTube] Không xóa được file tạm {name}: {cleanup_error}")
    return removed


def download_youtube_short(item: dict[str, Any], output_dir: str) -> dict[str, Any] | None:
    """Download a Short via yt-dlp, then YTSave as a browser fallback."""
    import yt_dlp

    os.makedirs(output_dir, exist_ok=True)
    vid = str(item.get("video_id") or "").strip()
    video_url = str(item.get("url") or f"https://www.youtube.com/shorts/{vid}").strip()
    if not vid:
        return None

    out_tmpl = os.path.join(output_dir, f"yt_{vid}.%(ext)s")
    target_mp4 = os.path.join(output_dir, f"yt_{vid}.mp4")

    # Remove stale partial files
    if os.path.exists(target_mp4):
        try:
            os.remove(target_mp4)
        except OSError:
            pass

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "outtmpl": out_tmpl,
        "merge_output_format": "mp4",
        "format": (
            "bestvideo[ext=mp4][vcodec^=avc1][height<=1920]+bestaudio[ext=m4a]/"
            "bestvideo[height<=1920]+bestaudio/"
            "best[ext=mp4]/best"
        ),
        "socket_timeout": 30,
        "retries": 2,
    }

    info: dict[str, Any] = {}
    provider = "yt-dlp"
    yt_dlp_failed = False
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            extracted = ydl.extract_info(video_url, download=True)
            if isinstance(extracted, dict):
                info = extracted
    except Exception as exc:
        print(f"   ❌ [YouTube] yt-dlp tải {video_url} lỗi: {exc}")
        yt_dlp_failed = True

    final_path = target_mp4 if os.path.exists(target_mp4) else ""
    if not final_path:
        for fname in os.listdir(output_dir):
            if fname.startswith(f"yt_{vid}.") and not fname.endswith((".part", ".ytdl")):
                final_path = os.path.join(output_dir, fname)
                break

    if yt_dlp_failed or not final_path or not os.path.exists(final_path) or os.path.getsize(final_path) < 32_000:
        if not yt_dlp_failed:
            print(f"   ❌ [YouTube] File yt-dlp rỗng hoặc không hợp lệ: {video_url}")
        fallback = download_via_ytsave(video_url, vid, output_dir, max_height=1080)
        if not fallback:
            return None
        final_path = str(fallback["path"])
        provider = "ytsave"
        info = {}

    w, h, dur = _probe_media_dimensions(final_path)
    if provider == "ytsave" and (w <= 0 or h <= 0 or dur <= 0):
        print("   ❌ [YTSave] File nhận được không vượt qua kiểm tra ffprobe")
        try:
            os.remove(final_path)
        except OSError:
            pass
        return None
    if dur <= 0:
        dur = float(info.get("duration") or item.get("duration") or 0.0)
    if w <= 0:
        w = int(info.get("width") or 1080)
    if h <= 0:
        h = int(info.get("height") or 1920)

    return {
        "path": final_path,
        "hash": _compute_sha256(final_path),
        "title": str(info.get("title") or item.get("title") or "").strip(),
        "duration": round(dur, 2),
        "width": w,
        "height": h,
        "provider": provider,
    }
