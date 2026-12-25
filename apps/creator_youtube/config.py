"""Persistent configuration, URL normalization, round-robin allocator & history for YouTube Shorts."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
import re
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(APP_DIR))
DATA_DIR = os.path.join(APP_DIR, "data")
TEMP_DIR = os.path.join(APP_DIR, "temp")
SOURCES_PATH = os.path.join(DATA_DIR, "youtube_sources.json")
HISTORY_PATH = os.path.join(DATA_DIR, "youtube_history.json")
COOKIES_PATH = os.path.join(DATA_DIR, "youtube_cookies.txt")
VN_TZ = timezone(timedelta(hours=7))

VALID_DISTRIBUTION_MODES = {"round_robin", "broadcast", "auto_route"}
DEFAULT_LOOKBACK_DAYS = 180  # 6 months
DEFAULT_MAX_VIDEOS_PER_RUN = 10
DEFAULT_MIN_DURATION_SEC = 5
DEFAULT_MAX_DURATION_SEC = 180

_YOUTUBE_HOST_RE = re.compile(r"^(?:www\.|m\.)?(?:youtube\.com|youtu\.be)$", re.IGNORECASE)
_HANDLE_RE = re.compile(r"^@[A-Za-z0-9._-]{2,80}$")
_THREAD_STATE_LOCK = threading.RLock()
_LEASE_TTL_SECONDS = 1200  # 20 minutes stale lease cleanup safeguard


@contextmanager
def _youtube_state_lock(path_hint: str | None = None):
    """Cross-process + in-process lock protecting YouTube JSON state and worker leases."""
    base_dir = os.path.dirname(os.path.abspath(path_hint or HISTORY_PATH))
    os.makedirs(base_dir, exist_ok=True)
    lock_path = os.path.join(base_dir, ".youtube_state.lock")
    with _THREAD_STATE_LOCK:
        if fcntl is None:
            yield
            return
        with open(lock_path, "a+", encoding="utf-8") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                try:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _leases_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(HISTORY_PATH)), "youtube_runtime_leases.json")


def _load_active_leases_unlocked(now_ts: float | None = None) -> dict[str, Any]:
    now = now_ts if now_ts is not None else time.time()
    path = _leases_path()
    raw: dict[str, Any] = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                parsed = json.load(fh)
            if isinstance(parsed, dict):
                raw = parsed
        except Exception:
            raw = {}

    clean_videos: dict[str, dict[str, Any]] = {}
    for key, meta in (raw.get("videos") or {}).items():
        if not isinstance(meta, dict):
            continue
        pid = int(meta.get("pid") or 0)
        ts = float(meta.get("ts") or 0.0)
        if now - ts <= _LEASE_TTL_SECONDS and _is_pid_alive(pid):
            clean_videos[str(key)] = meta

    clean_channels: dict[str, list[dict[str, Any]]] = {}
    for ch_key, entries in (raw.get("channels") or {}).items():
        if not isinstance(entries, list):
            continue
        alive_entries = [
            m
            for m in entries
            if isinstance(m, dict)
            and now - float(m.get("ts") or 0.0) <= _LEASE_TTL_SECONDS
            and _is_pid_alive(int(m.get("pid") or 0))
        ]
        if alive_entries:
            clean_channels[str(ch_key).lower()] = alive_entries

    return {"videos": clean_videos, "channels": clean_channels}


def _save_leases_unlocked(state: dict[str, Any]) -> None:
    _atomic_write_json(_leases_path(), state)


def _atomic_write_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".yt_", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def normalize_youtube_shorts_url(raw_url: Any) -> tuple[str, str]:
    """Normalize a YouTube channel URL or @handle into its canonical `/shorts` URL + display name.

    Returns ``(shorts_url, derived_name)``. Raises ``ValueError`` for invalid URLs.
    """
    raw = str(raw_url or "").strip()
    if not raw:
        raise ValueError("Hãy nhập link kênh YouTube (VD: https://www.youtube.com/@TenKenh).")

    if _HANDLE_RE.match(raw):
        return f"https://www.youtube.com/{raw}/shorts", raw

    candidate = raw if re.match(r"^https?://", raw, re.IGNORECASE) else f"https://{raw}"
    parsed = urlsplit(candidate)
    host = (parsed.netloc or "").lower()
    if not _YOUTUBE_HOST_RE.match(host):
        raise ValueError("Link không phải kênh YouTube hợp lệ (youtube.com/@... hoặc youtube.com/channel/...).")

    segments = [seg for seg in (parsed.path or "").split("/") if seg]
    if not segments:
        raise ValueError("Link YouTube thiếu tên hoặc ID kênh (VD: youtube.com/@TenKenh).")

    first = segments[0]
    first_lower = first.lower()
    if first_lower in {"watch", "shorts", "live", "playlist", "results", "feed"}:
        raise ValueError(
            "Hãy nhập link TRANG KÊNH YouTube (VD: https://www.youtube.com/@TenKenh), không phải link 1 video lẻ."
        )

    if first.startswith("@"):
        base_path = f"/{first}"
        derived_name = first
    elif first_lower in {"channel", "c", "user"} and len(segments) >= 2:
        base_path = f"/{first_lower}/{segments[1]}"
        derived_name = segments[1]
    else:
        # Custom vanity path like youtube.com/SomeChannelName
        base_path = f"/{first}"
        derived_name = first

    shorts_url = urlunsplit(("https", "www.youtube.com", f"{base_path}/shorts", "", ""))
    return shorts_url, derived_name


def sanitize_youtube_source(raw: dict[str, Any], *, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate and normalize a YouTube Shorts source record."""
    base = dict(existing or {})
    raw_url = raw.get("channel_url") if "channel_url" in raw else raw.get("url", base.get("channel_url", ""))
    shorts_url, derived_name = normalize_youtube_shorts_url(raw_url)

    name = str(raw.get("name") if "name" in raw else base.get("name") or "").strip() or derived_name

    dist_mode = str(
        raw.get("distribution_mode") if "distribution_mode" in raw else base.get("distribution_mode") or "round_robin"
    ).strip().lower()
    if dist_mode not in VALID_DISTRIBUTION_MODES:
        dist_mode = "round_robin"

    raw_targets = raw.get("target_channels") if "target_channels" in raw else base.get("target_channels", [])
    target_channels: list[str] = []
    if isinstance(raw_targets, list):
        seen_ch: set[str] = set()
        for ch in raw_targets:
            clean_ch = str(ch or "").strip().lstrip("@")
            if clean_ch and clean_ch.lower() not in seen_ch:
                seen_ch.add(clean_ch.lower())
                target_channels.append(clean_ch)

    def _clamped_int(key: str, default: int, lo: int, hi: int) -> int:
        val = raw.get(key) if key in raw else base.get(key, default)
        try:
            parsed = int(val)
        except (TypeError, ValueError):
            parsed = default
        return max(lo, min(hi, parsed))

    lookback_days = _clamped_int("lookback_days", DEFAULT_LOOKBACK_DAYS, 0, 730)
    max_videos_per_run = _clamped_int("max_videos_per_run", DEFAULT_MAX_VIDEOS_PER_RUN, 1, 200)
    min_duration_sec = _clamped_int("min_duration_sec", DEFAULT_MIN_DURATION_SEC, 3, 120)
    max_duration_sec = _clamped_int("max_duration_sec", DEFAULT_MAX_DURATION_SEC, max(min_duration_sec + 5, 15), 600)

    edit_mode = str(
        raw.get("edit_mode") if "edit_mode" in raw else base.get("edit_mode") or "hook_then_original"
    ).strip() or "hook_then_original"

    skip_topic_filter = bool(
        raw.get("skip_topic_filter") if "skip_topic_filter" in raw else base.get("skip_topic_filter", True)
    )
    is_active = bool(raw.get("is_active") if "is_active" in raw else base.get("is_active", True))
    owner = str(raw.get("owner") if "owner" in raw else base.get("owner") or "admin").strip() or "admin"

    try:
        cursor = max(0, int(raw.get("round_robin_cursor", base.get("round_robin_cursor", 0)) or 0))
    except (TypeError, ValueError):
        cursor = 0

    return {
        "id": str(base.get("id") or raw.get("id") or f"yt_{uuid.uuid4().hex[:8]}"),
        "name": name,
        "channel_url": shorts_url,
        "distribution_mode": dist_mode,
        "target_channels": target_channels,  # empty list => distribute to ALL enabled channels
        "lookback_days": lookback_days,
        "max_videos_per_run": max_videos_per_run,
        "min_duration_sec": min_duration_sec,
        "max_duration_sec": max_duration_sec,
        "edit_mode": edit_mode,
        "skip_topic_filter": skip_topic_filter,
        "round_robin_cursor": cursor,
        "is_active": is_active,
        "owner": owner,
        "created_at": str(base.get("created_at") or datetime.now(VN_TZ).isoformat()),
        "updated_at": datetime.now(VN_TZ).isoformat(),
    }


def load_youtube_sources() -> list[dict[str, Any]]:
    if not os.path.exists(SOURCES_PATH):
        return []
    try:
        with open(SOURCES_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def save_youtube_sources(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    _atomic_write_json(SOURCES_PATH, sources)
    return load_youtube_sources()


def upsert_youtube_source(raw: dict[str, Any], *, source_id: str | None = None) -> dict[str, Any]:
    with _youtube_state_lock(SOURCES_PATH):
        sources = load_youtube_sources()
        existing = None
        existing_idx = -1
        if source_id:
            for idx, item in enumerate(sources):
                if str(item.get("id")) == str(source_id):
                    existing = item
                    existing_idx = idx
                    break
        record = sanitize_youtube_source(raw, existing=existing)

        # Prevent duplicate channel_url for same owner on create
        if existing_idx < 0:
            url_lower = record["channel_url"].lower()
            owner_lower = record["owner"].lower()
            for idx, item in enumerate(sources):
                if (
                    str(item.get("channel_url") or "").lower() == url_lower
                    and str(item.get("owner") or "admin").lower() == owner_lower
                ):
                    record["id"] = str(item.get("id") or record["id"])
                    record["created_at"] = str(item.get("created_at") or record["created_at"])
                    record["round_robin_cursor"] = int(item.get("round_robin_cursor") or 0)
                    sources[idx] = record
                    save_youtube_sources(sources)
                    return record
            sources.append(record)
        else:
            sources[existing_idx] = record

        save_youtube_sources(sources)
        return record


def delete_youtube_source(source_id: str) -> bool:
    with _youtube_state_lock(SOURCES_PATH):
        sources = load_youtube_sources()
        remaining = [s for s in sources if str(s.get("id")) != str(source_id)]
        if len(remaining) == len(sources):
            return False
        save_youtube_sources(remaining)
        return True


def update_source_cursor(source_id: str, next_cursor: int) -> None:
    with _youtube_state_lock(SOURCES_PATH):
        sources = load_youtube_sources()
        changed = False
        for item in sources:
            if str(item.get("id")) == str(source_id):
                item["round_robin_cursor"] = max(0, int(next_cursor))
                item["updated_at"] = datetime.now(VN_TZ).isoformat()
                changed = True
                break
        if changed:
            save_youtube_sources(sources)


def load_youtube_history() -> list[dict[str, Any]]:
    if not os.path.exists(HISTORY_PATH):
        return []
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def is_youtube_video_processed(
    video_id: str,
    target_channel: str = "",
    *,
    distribution_mode: str = "round_robin",
    history: list[dict[str, Any]] | None = None,
) -> bool:
    """Check whether a YouTube Short has already been handled.

    - In `round_robin` mode: a video processed for ANY channel counts as done (prevents duplicate content across channels).
    - In `broadcast` mode: checks the `(video_id, target_channel)` pair so each target channel receives its own render.
    """
    vid = str(video_id or "").strip()
    if not vid:
        return False
    ch_lower = str(target_channel or "").strip().lstrip("@").lower()
    rows = history if history is not None else load_youtube_history()
    for row in rows:
        if str(row.get("video_id") or "").strip() != vid:
            continue
        status = str(row.get("status") or "").strip().lower()
        if status == "failed":
            # Allow retries on transient failures
            continue
        if distribution_mode == "broadcast" and ch_lower:
            row_ch = str(row.get("target_channel") or "").strip().lstrip("@").lower()
            if row_ch == ch_lower:
                return True
        else:
            return True
    return False


def _extract_yt_id_from_url(raw_url: Any) -> str:
    text = str(raw_url or "").strip()
    if not text:
        return ""
    m = re.search(r"/shorts/([A-Za-z0-9_-]{6,20})", text) or re.search(r"[?&]v=([A-Za-z0-9_-]{6,20})", text)
    return m.group(1) if m else ""


def collect_processed_youtube_video_ids(
    *,
    distribution_mode: str = "round_robin",
    target_channels: list[str] | None = None,
    history: list[dict[str, Any]] | None = None,
    ledger_path: str | None = None,
) -> set[str]:
    """Return the set of YouTube video_ids already taken so new runs skip them completely.

    Combines `youtube_history.json` (status done/duplicate/skip) and `data/production_ledger.jsonl`
    (source_type == 'youtube') so videos are never duplicated across runs even when changing channel
    selection or batch size.
    """
    rows = history if history is not None else load_youtube_history()
    target_lowers = {
        str(c or "").strip().lstrip("@").lower()
        for c in (target_channels or [])
        if str(c or "").strip()
    }

    done_channels_by_vid: dict[str, set[str]] = {}
    any_done_vids: set[str] = set()

    for row in rows:
        status = str(row.get("status") or "").strip().lower()
        if status == "failed":
            continue
        rvid = str(row.get("video_id") or "").strip()
        if not rvid:
            continue
        any_done_vids.add(rvid)
        rch = str(row.get("target_channel") or "").strip().lstrip("@").lower()
        if rch:
            done_channels_by_vid.setdefault(rvid, set()).add(rch)

    # Also cross-check unified production_ledger.jsonl for completed YouTube renders
    resolved_ledger = ledger_path or os.path.join(PROJECT_ROOT, "data", "production_ledger.jsonl")
    if os.path.exists(resolved_ledger):
        try:
            with open(resolved_ledger, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if '"youtube"' not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if str(obj.get("source_type") or "").strip().lower() != "youtube":
                        continue
                    rvid = _extract_yt_id_from_url(obj.get("source_url"))
                    if not rvid:
                        continue
                    any_done_vids.add(rvid)
                    rch = str(obj.get("channel_id") or "").strip().lstrip("@").lower()
                    if rch:
                        done_channels_by_vid.setdefault(rvid, set()).add(rch)
        except Exception:
            pass

    if distribution_mode == "broadcast" and target_lowers:
        return {
            rvid
            for rvid, done_set in done_channels_by_vid.items()
            if target_lowers.issubset(done_set)
        }
    return any_done_vids


def record_youtube_history(entry: dict[str, Any]) -> None:
    with _youtube_state_lock(HISTORY_PATH):
        history = load_youtube_history()
        item = dict(entry)
        item.setdefault("processed_at", datetime.now(VN_TZ).isoformat())
        vid = str(item.get("video_id") or "").strip()
        ch_lower = str(item.get("target_channel") or "").strip().lstrip("@").lower()
        filtered = [
            row
            for row in history
            if not (
                vid
                and str(row.get("video_id") or "").strip() == vid
                and str(row.get("target_channel") or "").strip().lstrip("@").lower() == ch_lower
            )
        ]
        filtered.insert(0, item)
        _atomic_write_json(HISTORY_PATH, filtered[:3000])


def count_completed_by_channel(source_id: str, history: list[dict[str, Any]] | None = None) -> dict[str, int]:
    """Return {channel_lower: done_count} for a source so round-robin stays strictly balanced."""
    rows = history if history is not None else load_youtube_history()
    counts: dict[str, int] = {}
    sid = str(source_id or "").strip()
    for row in rows:
        if sid and str(row.get("source_id") or "").strip() != sid:
            continue
        if str(row.get("status") or "").strip().lower() != "done":
            continue
        ch_lower = str(row.get("target_channel") or "").strip().lstrip("@").lower()
        if ch_lower:
            counts[ch_lower] = counts.get(ch_lower, 0) + 1
    return counts


def select_next_round_robin_channel(
    channels: list[str],
    cursor: int,
    completed_counts: dict[str, int],
    *,
    busy_channels: set[str] | None = None,
) -> tuple[str, int]:
    """Pick the channel with the fewest completed videos (breaking ties via `cursor`), returning `(channel, next_cursor)`.

    When `busy_channels` is provided (from live parallel YouTube worker leases), idle channels are
    strictly preferred first so concurrent workers automatically spread onto distinct Chrome profiles
    without blocking each other on `SingletonLock`.
    """
    clean = [str(c).strip().lstrip("@") for c in channels if str(c).strip()]
    if not clean:
        return "", 0
    busy = {str(c).strip().lstrip("@").lower() for c in (busy_channels or set()) if str(c).strip()}
    n = len(clean)
    start = cursor % n

    def _pick_from(indices: list[int]) -> int:
        best_idx = indices[0]
        best_count = completed_counts.get(clean[best_idx].lower(), 0)
        for idx in indices[1:]:
            cnt = completed_counts.get(clean[idx].lower(), 0)
            if cnt < best_count:
                best_count = cnt
                best_idx = idx
        return best_idx

    ordered_indices = [(start + offset) % n for offset in range(n)]
    idle_indices = [idx for idx in ordered_indices if clean[idx].lower() not in busy]
    chosen_idx = _pick_from(idle_indices if idle_indices else ordered_indices)
    return clean[chosen_idx], (chosen_idx + 1) % n


def claim_youtube_processing_slot(
    *,
    source_id: str,
    video_id: str,
    target_channels: list[str],
    distribution_mode: str = "round_robin",
    cursor: int = 0,
    use_global_counts: bool = True,
    pid: int | None = None,
    preferred_channel: str = "",
) -> tuple[str, list[str], int]:
    """Atomically claim `(video_id, channels)` across parallel YouTube worker processes.

    Returns `(status, chosen_channels, next_cursor)` where `status` is `"claimed"`, `"duplicate"`, or `"none"`.
    - Prevents 2 concurrent workers from rendering the exact same YouTube `video_id`.
    - Spreads concurrent workers onto idle target channels (avoiding Chrome profile lock contention)
      while keeping overall channel counts strictly balanced.
    - When `distribution_mode == "auto_route"` and `preferred_channel` is in `target_channels`, claims
      that exact topic-matched channel while keeping cross-worker video deduplication intact.
    """
    worker_pid = int(pid or os.getpid())
    vid = str(video_id or "").strip()
    clean_targets = [str(c).strip().lstrip("@") for c in target_channels if str(c).strip()]
    if not vid or not clean_targets:
        return "none", [], cursor

    with _youtube_state_lock(HISTORY_PATH):
        now = time.time()
        leases = _load_active_leases_unlocked(now)
        history = load_youtube_history()
        active_videos: dict[str, dict[str, Any]] = leases["videos"]
        active_channels: dict[str, list[dict[str, Any]]] = leases["channels"]

        if distribution_mode == "broadcast":
            pending_chs: list[str] = []
            for ch in clean_targets:
                ch_lower = ch.lower()
                if is_youtube_video_processed(vid, ch, distribution_mode="broadcast", history=history):
                    continue
                lease_key = f"{vid}::{ch_lower}"
                holder = active_videos.get(lease_key)
                if holder and int(holder.get("pid") or 0) != worker_pid:
                    continue
                pending_chs.append(ch)
            if not pending_chs:
                return "duplicate", [], cursor
            # Order idle channels first so this worker avoids busy Chrome profiles while starting
            busy_set = {
                ch_k
                for ch_k, entries in active_channels.items()
                if any(int(e.get("pid") or 0) != worker_pid for e in entries)
            }
            ordered = sorted(pending_chs, key=lambda c: (1 if c.lower() in busy_set else 0))
            for ch in ordered:
                ch_lower = ch.lower()
                active_videos[f"{vid}::{ch_lower}"] = {
                    "pid": worker_pid,
                    "source_id": source_id,
                    "ts": now,
                }
                active_channels.setdefault(ch_lower, []).append(
                    {"pid": worker_pid, "source_id": source_id, "video_id": vid, "ts": now}
                )
            _save_leases_unlocked(leases)
            return "claimed", ordered, cursor

        # round_robin / auto_route mode (1 video -> 1 channel)
        if is_youtube_video_processed(vid, distribution_mode=distribution_mode, history=history):
            return "duplicate", [], cursor
        holder = active_videos.get(vid)
        if holder and int(holder.get("pid") or 0) != worker_pid:
            return "duplicate", [], cursor

        preferred_clean = str(preferred_channel or "").strip().lstrip("@")
        matched_preferred = next(
            (c for c in clean_targets if c.lower() == preferred_clean.lower()),
            "",
        ) if preferred_clean else ""

        if distribution_mode == "auto_route":
            if not matched_preferred:
                # A02: Never fall back to blind round-robin when auto_route found no topic-eligible channel
                return "off_topic", [], cursor
            chosen_ch = matched_preferred
            next_cursor = cursor
        else:
            counts = dict(count_completed_by_channel("" if use_global_counts else source_id, history=history))
            busy_set: set[str] = set()
            for ch_k, entries in active_channels.items():
                other_entries = [e for e in entries if int(e.get("pid") or 0) != worker_pid]
                if other_entries:
                    busy_set.add(ch_k)
                    counts[ch_k] = counts.get(ch_k, 0) + len(other_entries)

            chosen_ch, next_cursor = select_next_round_robin_channel(
                clean_targets,
                cursor,
                counts,
                busy_channels=busy_set,
            )
        if not chosen_ch:
            return "none", [], cursor

        ch_lower = chosen_ch.lower()
        active_videos[vid] = {
            "pid": worker_pid,
            "source_id": source_id,
            "channel": chosen_ch,
            "ts": now,
        }
        active_channels.setdefault(ch_lower, []).append(
            {"pid": worker_pid, "source_id": source_id, "video_id": vid, "ts": now}
        )
        _save_leases_unlocked(leases)
        return "claimed", [chosen_ch], next_cursor


def release_youtube_processing_slot(
    *,
    video_id: str,
    channels: list[str],
    distribution_mode: str = "round_robin",
    pid: int | None = None,
) -> None:
    """Release previously claimed video & channel leases once processing finishes (or errors)."""
    worker_pid = int(pid or os.getpid())
    vid = str(video_id or "").strip()
    if not vid:
        return
    with _youtube_state_lock(HISTORY_PATH):
        leases = _load_active_leases_unlocked()
        active_videos: dict[str, dict[str, Any]] = leases["videos"]
        active_channels: dict[str, list[dict[str, Any]]] = leases["channels"]

        if distribution_mode == "broadcast":
            for ch in channels:
                lease_key = f"{vid}::{str(ch).strip().lstrip('@').lower()}"
                holder = active_videos.get(lease_key)
                if holder and int(holder.get("pid") or 0) == worker_pid:
                    active_videos.pop(lease_key, None)
        else:
            holder = active_videos.get(vid)
            if holder and int(holder.get("pid") or 0) == worker_pid:
                active_videos.pop(vid, None)

        for ch in channels:
            ch_lower = str(ch).strip().lstrip("@").lower()
            entries = active_channels.get(ch_lower)
            if not entries:
                continue
            kept = [
                e
                for e in entries
                if not (int(e.get("pid") or 0) == worker_pid and str(e.get("video_id") or "") == vid)
            ]
            if kept:
                active_channels[ch_lower] = kept
            else:
                active_channels.pop(ch_lower, None)

        _save_leases_unlocked(leases)


def resolve_available_channels_for_youtube(
    *,
    owner_username: str | None = None,
    is_admin: bool = True,
) -> list[str]:
    """Return all registered target channels accessible to this owner."""
    from shared.core.channels.registry import get_all_target_channels

    routing_rules_path = os.path.join(PROJECT_ROOT, "config", "channel_routing_rules.json")
    all_channels = get_all_target_channels(
        routing_rules_path=routing_rules_path,
        project_root=PROJECT_ROOT,
    )
    if is_admin or not owner_username:
        return all_channels

    try:
        users_db = os.environ.get("HUB_USERS_DB_PATH") or os.path.join(PROJECT_ROOT, "data", "hub_users.json")
        if not os.path.exists(users_db):
            return all_channels
        with open(users_db, "r", encoding="utf-8") as fh:
            store = json.load(fh) or {}
        users = store.get("users") or {}
        owner_norm = str(owner_username or "").strip().lower()
        user = users.get(owner_norm)
        if user and str(user.get("role") or "").lower() == "admin":
            return all_channels
        channel_owners = store.get("channel_owners") or {}
        owned = [
            str(ch).strip().lstrip("@")
            for ch, owner in channel_owners.items()
            if str(owner or "").strip().lower() == owner_norm and str(ch).strip()
        ]
        if not owned and isinstance(user, dict):
            owned = [str(c).strip().lstrip("@") for c in (user.get("owned_channels") or []) if str(c).strip()]
        owned_lower = {c.lower() for c in owned}
        filtered = [c for c in all_channels if c.lower() in owned_lower]
        return filtered or owned
    except Exception:
        return all_channels


_YOUTUBE_COOKIE_DOMAINS = ("youtube.com", "google.com", "googlevideo.com", "youtu.be")
_YOUTUBE_AUTH_COOKIE_NAMES = {
    "SAPISID",
    "__Secure-3PAPISID",
    "__Secure-1PAPISID",
    "LOGIN_INFO",
    "SID",
    "HSID",
    "SSID",
    "__Secure-3PSID",
    "__Secure-1PSID",
}


def _is_youtube_cookie_domain(domain: str) -> bool:
    clean = str(domain or "").strip().lower().lstrip(".")
    return any(clean == d or clean.endswith(f".{d}") for d in _YOUTUBE_COOKIE_DOMAINS)


def resolve_youtube_cookies_file() -> str:
    """Return path to an existing non-empty Netscape YouTube cookies file (env override or default)."""
    env_path = str(os.getenv("YOUTUBE_COOKIES_FILE") or "").strip()
    for candidate in (env_path, COOKIES_PATH):
        if candidate and os.path.isfile(candidate) and os.path.getsize(candidate) > 32:
            return candidate
    return ""


def _parse_netscape_cookie_lines(text: str) -> list[tuple[str, str, str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str, str, str]] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        http_only = line.startswith("#HttpOnly_")
        body = line[len("#HttpOnly_") :] if http_only else line
        parts = body.split("\t")
        if len(parts) < 7:
            continue
        domain, flag, path, secure, expires, name, value = parts[:7]
        if not domain or not name:
            continue
        if not _is_youtube_cookie_domain(domain):
            continue
        out_domain = f"#HttpOnly_{domain}" if http_only else domain
        rows.append((out_domain, flag, path or "/", secure or "TRUE", expires or "0", name, value))
    return rows


def _convert_json_cookies_to_netscape(raw_list: list[Any]) -> list[tuple[str, str, str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str, str, str]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        domain = str(item.get("domain") or "").strip()
        name = str(item.get("name") or "").strip()
        value = str(item.get("value") or "")
        if not domain or not name or not _is_youtube_cookie_domain(domain):
            continue
        include_sub = "TRUE" if domain.startswith(".") else "FALSE"
        path = str(item.get("path") or "/").strip() or "/"
        secure = "TRUE" if bool(item.get("secure", True)) else "FALSE"
        raw_exp = item.get("expirationDate") if item.get("expirationDate") is not None else item.get("expires", 0)
        try:
            expires_int = max(0, int(float(raw_exp or 0)))
        except (TypeError, ValueError):
            expires_int = 0
        rows.append((domain, include_sub, path, secure, str(expires_int), name, value))
    return rows


def save_youtube_cookies(raw_text: str, *, cookies_path: str | None = None) -> dict[str, Any]:
    """Accept Cookie-Editor JSON array OR Netscape `cookies.txt` and persist Netscape file for yt-dlp."""
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("Chưa nhập nội dung Cookie YouTube (dán JSON từ Cookie-Editor hoặc file cookies.txt).")

    rows: list[tuple[str, str, str, str, str, str, str]] = []
    source_format = "netscape"
    if text.startswith("[") or text.startswith("{"):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON Cookie không hợp lệ: {exc}") from exc
        if isinstance(parsed, dict) and isinstance(parsed.get("cookies"), list):
            parsed = parsed["cookies"]
        if not isinstance(parsed, list):
            raise ValueError("JSON Cookie phải là danh sách mảng [...] xuất từ Cookie-Editor.")
        rows = _convert_json_cookies_to_netscape(parsed)
        source_format = "json"
    else:
        rows = _parse_netscape_cookie_lines(text)
        source_format = "netscape"

    if not rows:
        raise ValueError(
            "Không tìm thấy cookie thuộc youtube.com / google.com hợp lệ. "
            "Hãy mở youtube.com đã đăng nhập rồi xuất cookie bằng Cookie-Editor (JSON) hoặc Get cookies.txt LOCALLY."
        )

    cookie_names = {r[5] for r in rows}
    has_auth = bool(cookie_names & _YOUTUBE_AUTH_COOKIE_NAMES)

    target_path = cookies_path or COOKIES_PATH
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    lines = [
        "# Netscape HTTP Cookie File",
        "# Generated by Adsup Central Hub for yt-dlp",
        "",
        *("\t".join(row) for row in rows),
        "",
    ]
    with _youtube_state_lock(target_path):
        fd, tmp_path = tempfile.mkstemp(prefix=".yt_ck_", suffix=".tmp", dir=os.path.dirname(target_path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, target_path)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    return {
        "has_cookies": True,
        "cookie_count": len(rows),
        "has_auth_cookie": has_auth,
        "source_format": source_format,
        "file_path": target_path,
        "updated_at": datetime.now(VN_TZ).isoformat(),
    }


def get_youtube_cookies_status(*, cookies_path: str | None = None) -> dict[str, Any]:
    """Inspect current YouTube cookies file status without exposing cookie values."""
    target_path = cookies_path or resolve_youtube_cookies_file()
    if not target_path or not os.path.isfile(target_path):
        return {
            "has_cookies": False,
            "cookie_count": 0,
            "has_auth_cookie": False,
            "updated_at": None,
            "file_path": cookies_path or COOKIES_PATH,
        }
    try:
        with open(target_path, "r", encoding="utf-8", errors="ignore") as fh:
            content = fh.read()
        rows = _parse_netscape_cookie_lines(content)
        cookie_names = {r[5] for r in rows}
        mtime = datetime.fromtimestamp(os.path.getmtime(target_path), tz=timezone.utc).astimezone(VN_TZ).isoformat()
        return {
            "has_cookies": len(rows) > 0,
            "cookie_count": len(rows),
            "has_auth_cookie": bool(cookie_names & _YOUTUBE_AUTH_COOKIE_NAMES),
            "updated_at": mtime,
            "file_path": target_path,
        }
    except Exception:
        return {
            "has_cookies": False,
            "cookie_count": 0,
            "has_auth_cookie": False,
            "updated_at": None,
            "file_path": target_path,
        }


def delete_youtube_cookies(*, cookies_path: str | None = None) -> bool:
    target_path = cookies_path or COOKIES_PATH
    with _youtube_state_lock(target_path):
        if os.path.isfile(target_path):
            try:
                os.remove(target_path)
                return True
            except OSError:
                return False
        return False


def preview_youtube_routing_migration(
    sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Read-only migration preview for YouTube sources still on round_robin / skip_topic_filter=True.

    Never mutates production `youtube_sources.json`; returns exact recommended diffs for human sign-off.
    """
    records = list(sources) if sources is not None else load_youtube_sources()
    recommendations: list[dict[str, Any]] = []
    for src in records:
        if not isinstance(src, dict):
            continue
        cur_mode = str(src.get("distribution_mode") or "round_robin").strip().lower()
        cur_skip = bool(src.get("skip_topic_filter", True))
        targets = list(src.get("target_channels") or [])
        needs_change = (cur_mode != "auto_route") or cur_skip
        recommendations.append(
            {
                "id": str(src.get("id") or ""),
                "name": str(src.get("name") or ""),
                "channel_url": str(src.get("channel_url") or ""),
                "target_channels": targets,
                "current": {
                    "distribution_mode": cur_mode,
                    "skip_topic_filter": cur_skip,
                },
                "recommended": {
                    "distribution_mode": "auto_route",
                    "skip_topic_filter": False,
                },
                "needs_change": needs_change,
                "reason": (
                    "Bật auto_route + tắt skip_topic_filter để chống phân phối bài lệch chủ đề sang kênh ngách."
                    if needs_change
                    else "Đã ở cấu hình phân luồng chủ đề an toàn."
                ),
            }
        )
    return {
        "dry_run": True,
        "total_sources": len(recommendations),
        "sources_needing_change": sum(1 for r in recommendations if r["needs_change"]),
        "recommendations": recommendations,
    }
