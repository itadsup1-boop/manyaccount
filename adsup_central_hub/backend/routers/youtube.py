"""YouTube Shorts multi-channel crawler & pipeline routes (`/api/youtube/*`)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys
import threading
from typing import Any
from fastapi import APIRouter, HTTPException, Request

from adsup_central_hub.backend.core.auth_service import (
    assert_channel_access,
    can_access_channel,
    get_request_user,
    is_admin_user,
)
from adsup_central_hub.backend.core.deps import PROJECT_ROOT
from adsup_central_hub.backend.core.process_manager import register_process, stop_process_tree

router = APIRouter(tags=["youtube"])

_VN_TZ = timezone(timedelta(hours=7))
_workers_lock = threading.RLock()
youtube_process = None
youtube_workers: dict[str, dict[str, Any]] = {}
youtube_logs: list[str] = ["[Hệ thống] Sẵn sàng chạy đa luồng riêng biệt cho từng kênh YouTube Shorts..."]


def _now_iso() -> str:
    return datetime.now(_VN_TZ).isoformat(timespec="seconds")


def _append_global_log(line: str) -> None:
    global youtube_logs
    with _workers_lock:
        youtube_logs.append(line)
        if len(youtube_logs) > 500:
            youtube_logs = youtube_logs[-360:]


def _is_entry_alive(entry: dict[str, Any] | None) -> bool:
    if not entry:
        return False
    proc = entry.get("process")
    return bool(proc is not None and proc.poll() is None)


def _sync_legacy_youtube_process_unlocked() -> None:
    global youtube_process
    alive = [e for e in youtube_workers.values() if _is_entry_alive(e)]
    youtube_process = alive[-1]["process"] if alive else None


def _stream_youtube_worker_output(source_id: str, source_name: str, proc: Any) -> None:
    stdout = getattr(proc, "stdout", None)
    try:
        if stdout is not None:
            readline = getattr(stdout, "readline", None)
            iterator = iter(readline, "") if callable(readline) else iter(stdout)
            for raw_line in iterator:
                if not raw_line:
                    break
                clean = str(raw_line).rstrip("\n")
                with _workers_lock:
                    entry = youtube_workers.get(source_id)
                    if entry is not None and entry.get("process") is proc:
                        buf = entry["logs"]
                        buf.append(clean)
                        if len(buf) > 350:
                            entry["logs"] = buf[-250:]
                _append_global_log(f"[{source_name}] {clean}")
    except Exception:
        pass
    finally:
        exit_code = None
        try:
            exit_code = proc.poll()
            if exit_code is None:
                exit_code = proc.wait(timeout=1)
        except Exception:
            pass
        with _workers_lock:
            entry = youtube_workers.get(source_id)
            if entry is not None and entry.get("process") is proc and exit_code is not None:
                entry["exit_code"] = exit_code
                if not entry.get("finished_at"):
                    entry["finished_at"] = _now_iso()
                register_process(f"youtube_process:{source_id}", None)
            _sync_legacy_youtube_process_unlocked()


def _can_access_source(user: dict | None, source: dict) -> bool:
    if user is None or is_admin_user(user):
        return True
    owner = str(source.get("owner") or "admin").strip().lower()
    return owner == str(user.get("username") or "").strip().lower()


def _assert_target_channels_allowed(user: dict | None, target_channels: list[str]) -> None:
    if user is None or is_admin_user(user):
        return
    for ch in target_channels:
        assert_channel_access(user, ch)


def _resolve_requested_sources(user: dict | None, body: dict) -> list[dict[str, Any]]:
    """Resolve and authorize the YouTube source records to spawn as independent workers.

    - If `source_ids` or `source_id` is passed: verifies every ID exists (404) and belongs to `user` (403).
    - If omitted: returns all active YouTube sources accessible to `user`.
    """
    from apps.creator_youtube.config import load_youtube_sources

    raw_ids: list[str] = []
    if isinstance(body.get("source_ids"), list):
        raw_ids.extend(str(item or "").strip() for item in body["source_ids"])
    single_id = str(body.get("source_id") or "").strip()
    if single_id:
        raw_ids.append(single_id)

    clean_ids: list[str] = []
    for sid in raw_ids:
        if sid and sid not in clean_ids:
            clean_ids.append(sid)

    all_sources = load_youtube_sources()
    if not clean_ids:
        return [
            s
            for s in all_sources
            if s.get("is_active", True) and _can_access_source(user, s)
        ]

    by_id = {str(s.get("id")): s for s in all_sources}
    resolved: list[dict[str, Any]] = []
    for sid in clean_ids:
        existing = by_id.get(sid)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy nguồn YouTube ({sid}).")
        if not _can_access_source(user, existing):
            raise HTTPException(status_code=403, detail="Bạn không có quyền chạy nguồn YouTube này.")
        resolved.append(existing)
    return resolved


def _compute_per_source_limits(
    sources: list[dict[str, Any]],
    *,
    limit: int | None,
    limit_mode: str = "total",
) -> dict[str, int | None]:
    """Calculate each independent worker's `--limit` quota.

    - `limit_mode == "source_default"` or `limit is None`: each worker uses its own source's saved `max_videos_per_run`.
    - `limit_mode == "per_source"` or only 1 source: each worker gets `limit`.
    - `limit_mode == "total"` with N > 1 sources: splits `limit` evenly across all N workers (min 1 per worker).
    """
    n = len(sources)
    if n == 0:
        return {}
    if limit_mode == "source_default" or limit is None or int(limit) <= 0:
        return {str(s.get("id")): None for s in sources}

    clean_limit = max(1, min(200, int(limit)))
    if limit_mode == "per_source" or n == 1:
        return {str(s.get("id")): clean_limit for s in sources}

    base_q, rem = divmod(clean_limit, n)
    out: dict[str, int | None] = {}
    for idx, src in enumerate(sources):
        sid = str(src.get("id"))
        out[sid] = max(1, base_q + (1 if idx < rem else 0))
    return out


def _launch_single_source_worker(
    source_rec: dict[str, Any],
    *,
    loop_mode: bool = False,
    interval_min: int = 60,
    owner_username: str = "",
    limit: int | None = None,
    target_channels: list[str] | None = None,
    distribution_mode: str = "",
) -> tuple[str, dict[str, Any]]:
    """Launch ONE independent OS worker process dedicated strictly to `source_rec`."""
    sid = str(source_rec.get("id") or "").strip()
    sname = str(source_rec.get("name") or sid)
    owner = str(source_rec.get("owner") or owner_username or "admin").strip()
    effective_limit = (
        max(1, min(200, int(limit)))
        if limit is not None and int(limit) > 0
        else int(source_rec.get("max_videos_per_run") or 10)
    )

    with _workers_lock:
        existing = youtube_workers.get(sid)
        if _is_entry_alive(existing):
            return "already_running", {
                "source_id": sid,
                "source_name": sname,
                "pid": existing["pid"],
            }

        mode_txt = f"tự động lặp {interval_min}p" if loop_mode else "chạy 1 lượt"
        header_line = (
            f"[Hệ thống] Khởi động luồng riêng cho nguồn \"{sname}\" "
            f"({mode_txt} | mục tiêu {effective_limit} bài mới)..."
        )

        script_path = os.path.join(PROJECT_ROOT, "apps", "creator_youtube", "youtube_pipeline.py")
        cmd = [sys.executable, "-u", script_path, "--loop" if loop_mode else "--once", "--source-id", sid]
        if loop_mode:
            cmd.extend(["--interval", str(max(10, min(720, int(interval_min or 60))))])
        if owner_username:
            cmd.extend(["--owner", owner_username])
        if limit is not None and int(limit) > 0:
            cmd.extend(["--limit", str(max(1, min(200, int(limit))))])
        if target_channels is not None:
            clean_chs = [str(c).strip().lstrip("@") for c in target_channels if str(c).strip()]
            cmd.extend(["--channels", ",".join(clean_chs) if clean_chs else "ALL"])
        if distribution_mode in {"round_robin", "broadcast", "auto_route"}:
            cmd.extend(["--mode", distribution_mode])

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        popen_kwargs: dict[str, Any] = {
            "cwd": PROJECT_ROOT,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
            "env": env,
        }
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True

        proc = subprocess.Popen(cmd, **popen_kwargs)
        pgid: int | None = None
        if os.name != "nt":
            try:
                pgid = os.getpgid(proc.pid)
            except Exception:
                pgid = None

        entry: dict[str, Any] = {
            "source_id": sid,
            "source_name": sname,
            "owner": owner,
            "process": proc,
            "pgid": pgid,
            "pid": proc.pid,
            "mode": "loop" if loop_mode else "once",
            "limit": effective_limit,
            "target_channels": list(target_channels) if target_channels is not None else None,
            "started_at": _now_iso(),
            "finished_at": None,
            "exit_code": None,
            "logs": [header_line],
        }
        youtube_workers[sid] = entry
        register_process(f"youtube_process:{sid}", proc)
        _sync_legacy_youtube_process_unlocked()

    _append_global_log(f"[{sname}] {header_line}")
    threading.Thread(
        target=_stream_youtube_worker_output,
        args=(sid, sname, proc),
        daemon=True,
    ).start()
    return "started", {
        "source_id": sid,
        "source_name": sname,
        "pid": proc.pid,
        "limit": effective_limit,
    }


def _launch_youtube_workers(
    sources: list[dict[str, Any]],
    *,
    loop_mode: bool = False,
    interval_min: int = 60,
    owner_username: str = "",
    limit: int | None = None,
    limit_mode: str = "total",
    target_channels: list[str] | None = None,
    distribution_mode: str = "",
) -> dict[str, Any]:
    """Launch an independent concurrent worker process for EACH source in `sources`."""
    if not sources:
        return {"status": "error", "message": "Không có nguồn YouTube Shorts nào đang bật để chạy."}

    per_source_limits = _compute_per_source_limits(sources, limit=limit, limit_mode=limit_mode)
    started: list[dict[str, Any]] = []
    already_running: list[dict[str, Any]] = []

    for src in sources:
        sid = str(src.get("id") or "")
        state_flag, info = _launch_single_source_worker(
            src,
            loop_mode=loop_mode,
            interval_min=interval_min,
            owner_username=owner_username,
            limit=per_source_limits.get(sid),
            target_channels=target_channels,
            distribution_mode=distribution_mode,
        )
        if state_flag == "started":
            started.append(info)
        else:
            already_running.append(info)

    if not started:
        names = ", ".join(x["source_name"] for x in already_running)
        return {
            "status": "error",
            "message": f"Các nguồn đã chọn đang chạy rồi ({names})!",
            "already_running": already_running,
        }

    return {
        "status": "success",
        "pid": started[0]["pid"],
        "pids": {item["source_id"]: item["pid"] for item in started},
        "started_count": len(started),
        "already_running_count": len(already_running),
        "started": started,
        "already_running": already_running,
    }


def _stop_single_worker_unlocked(entry: dict[str, Any]) -> bool:
    proc = entry.get("process")
    if proc is None or proc.poll() is not None:
        return False
    sid = str(entry.get("source_id") or "")
    sname = str(entry.get("source_name") or sid)
    pgid = entry.get("pgid")
    try:
        if pgid is not None and os.name != "nt":
            stop_process_tree(proc, pgid, timeout_seconds=5)
        else:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    entry["finished_at"] = _now_iso()
    try:
        entry["exit_code"] = proc.poll()
    except Exception:
        pass
    stop_msg = f"[Hệ thống] Đã dừng luồng nguồn \"{sname}\" theo yêu cầu."
    entry["logs"].append(stop_msg)
    register_process(f"youtube_process:{sid}", None)
    _append_global_log(f"[{sname}] {stop_msg}")
    return True


@router.get("/api/youtube/sources")
def list_youtube_sources(request: Request):
    from apps.creator_youtube.config import (
        count_completed_by_channel,
        load_youtube_history,
        load_youtube_sources,
        resolve_available_channels_for_youtube,
    )

    user = get_request_user(request)
    is_admin = user is None or is_admin_user(user)
    username = str((user or {}).get("username") or "admin")

    all_channels = resolve_available_channels_for_youtube(owner_username=username, is_admin=is_admin)
    history = load_youtube_history()
    visible_sources = []
    with _workers_lock:
        worker_states = {
            sid: (_is_entry_alive(entry), entry.get("pid") if _is_entry_alive(entry) else None)
            for sid, entry in youtube_workers.items()
        }
    for src in load_youtube_sources():
        if not _can_access_source(user, src):
            continue
        sid = str(src.get("id") or "")
        counts = count_completed_by_channel(sid, history=history)
        running_flag, running_pid = worker_states.get(sid, (False, None))
        visible_sources.append(
            {
                **src,
                "completed_total": sum(counts.values()),
                "completed_by_channel": counts,
                "is_running": running_flag,
                "worker_pid": running_pid,
            }
        )

    return {
        "sources": visible_sources,
        "all_channels": all_channels,
        "total": len(visible_sources),
    }


@router.post("/api/youtube/sources")
async def create_youtube_source(request: Request):
    from apps.creator_youtube.config import upsert_youtube_source

    user = get_request_user(request)
    is_admin = user is None or is_admin_user(user)
    username = str((user or {}).get("username") or "admin")

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Payload không hợp lệ.")

    raw_targets = body.get("target_channels") if isinstance(body.get("target_channels"), list) else []
    _assert_target_channels_allowed(user, [str(c) for c in raw_targets])

    payload = dict(body)
    payload["owner"] = username if not is_admin else str(body.get("owner") or username or "admin")

    try:
        saved = upsert_youtube_source(payload)
        return {"status": "success", "source": saved}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/api/youtube/sources/{source_id}")
async def update_youtube_source(source_id: str, request: Request):
    from apps.creator_youtube.config import load_youtube_sources, upsert_youtube_source

    user = get_request_user(request)
    existing = next((s for s in load_youtube_sources() if str(s.get("id")) == str(source_id)), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy nguồn YouTube.")
    if not _can_access_source(user, existing):
        raise HTTPException(status_code=403, detail="Bạn không có quyền sửa nguồn YouTube này.")

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Payload không hợp lệ.")

    if isinstance(body.get("target_channels"), list):
        _assert_target_channels_allowed(user, [str(c) for c in body["target_channels"]])

    # Prevent customer from changing owner
    patch = dict(body)
    if user is not None and not is_admin_user(user):
        patch["owner"] = existing.get("owner", user.get("username", ""))

    try:
        saved = upsert_youtube_source(patch, source_id=source_id)
        return {"status": "success", "source": saved}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/api/youtube/sources/{source_id}")
def remove_youtube_source(source_id: str, request: Request):
    from apps.creator_youtube.config import delete_youtube_source, load_youtube_sources

    user = get_request_user(request)
    existing = next((s for s in load_youtube_sources() if str(s.get("id")) == str(source_id)), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy nguồn YouTube.")
    if not _can_access_source(user, existing):
        raise HTTPException(status_code=403, detail="Bạn không có quyền xóa nguồn YouTube này.")

    with _workers_lock:
        entry = youtube_workers.get(str(source_id))
        if _is_entry_alive(entry):
            _stop_single_worker_unlocked(entry)
            _sync_legacy_youtube_process_unlocked()
    delete_youtube_source(source_id)
    return {"status": "success"}


@router.post("/api/youtube/preview/{source_id}")
def preview_youtube_source_videos(source_id: str, request: Request, max_items: int = 0):
    from apps.creator_youtube.config import load_youtube_sources
    from apps.creator_youtube.youtube_pipeline import preview_youtube_source

    user = get_request_user(request)
    existing = next((s for s in load_youtube_sources() if str(s.get("id")) == str(source_id)), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy nguồn YouTube.")
    if not _can_access_source(user, existing):
        raise HTTPException(status_code=403, detail="Bạn không có quyền quét nguồn YouTube này.")

    effective_max = int(max_items) if int(max_items or 0) > 0 else int(existing.get("max_videos_per_run") or 10)
    try:
        result = preview_youtube_source(existing, max_items=max(1, min(100, effective_max)))
        return {"status": "success", **result}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi quét kênh YouTube Shorts: {exc}") from exc


@router.get("/api/youtube/history")
def get_youtube_history(request: Request, limit: int = 120):
    from apps.creator_youtube.config import load_youtube_history

    user = get_request_user(request)
    rows = load_youtube_history()
    if user is not None and not is_admin_user(user):
        rows = [
            r
            for r in rows
            if can_access_channel(user, str(r.get("target_channel") or ""))
        ]
    return {"items": rows[: max(1, min(limit, 500))], "total": len(rows)}


@router.post("/api/youtube/start_once")
async def start_youtube_once(request: Request):
    user = get_request_user(request)
    body: dict[str, Any] = {}
    limit_val: int | None = None
    limit_mode = "total"
    target_channels: list[str] | None = None
    dist_mode = ""
    try:
        parsed = await request.json()
        if isinstance(parsed, dict):
            body = parsed
            raw_limit = body.get("limit") if body.get("limit") is not None else body.get("max_videos_per_run")
            if raw_limit not in (None, ""):
                limit_val = max(1, min(200, int(raw_limit)))
            raw_lmode = str(body.get("limit_mode") or "").strip().lower()
            if raw_lmode in {"total", "per_source", "source_default"}:
                limit_mode = raw_lmode
            if "target_channels" in body and isinstance(body.get("target_channels"), list):
                target_channels = [str(c).strip().lstrip("@") for c in body["target_channels"] if str(c).strip()]
                _assert_target_channels_allowed(user, target_channels)
            raw_mode = str(body.get("distribution_mode") or "").strip().lower()
            if raw_mode in {"round_robin", "broadcast", "auto_route"}:
                dist_mode = raw_mode
    except HTTPException:
        raise
    except Exception:
        pass

    sources = _resolve_requested_sources(user, body)
    owner_filter = "" if (user is None or is_admin_user(user)) else str(user.get("username") or "")
    return _launch_youtube_workers(
        sources,
        loop_mode=False,
        owner_username=owner_filter,
        limit=limit_val,
        limit_mode=limit_mode,
        target_channels=target_channels,
        distribution_mode=dist_mode,
    )


@router.post("/api/youtube/start")
async def start_youtube_loop(request: Request):
    user = get_request_user(request)
    body: dict[str, Any] = {}
    interval_min = 60
    limit_val: int | None = None
    limit_mode = "total"
    target_channels: list[str] | None = None
    dist_mode = ""
    try:
        parsed = await request.json()
        if isinstance(parsed, dict):
            body = parsed
            interval_min = int(body.get("interval_minutes") or 60)
            raw_limit = body.get("limit") if body.get("limit") is not None else body.get("max_videos_per_run")
            if raw_limit not in (None, ""):
                limit_val = max(1, min(200, int(raw_limit)))
            raw_lmode = str(body.get("limit_mode") or "").strip().lower()
            if raw_lmode in {"total", "per_source", "source_default"}:
                limit_mode = raw_lmode
            if "target_channels" in body and isinstance(body.get("target_channels"), list):
                target_channels = [str(c).strip().lstrip("@") for c in body["target_channels"] if str(c).strip()]
                _assert_target_channels_allowed(user, target_channels)
            raw_mode = str(body.get("distribution_mode") or "").strip().lower()
            if raw_mode in {"round_robin", "broadcast", "auto_route"}:
                dist_mode = raw_mode
    except HTTPException:
        raise
    except Exception:
        pass

    sources = _resolve_requested_sources(user, body)
    owner_filter = "" if (user is None or is_admin_user(user)) else str(user.get("username") or "")
    return _launch_youtube_workers(
        sources,
        loop_mode=True,
        interval_min=interval_min,
        owner_username=owner_filter,
        limit=limit_val,
        limit_mode=limit_mode,
        target_channels=target_channels,
        distribution_mode=dist_mode,
    )


@router.post("/api/youtube/stop")
async def stop_youtube_worker(request: Request, source_id: str = ""):
    user = get_request_user(request)
    target_sid = str(source_id or "").strip()
    if not target_sid:
        try:
            body = await request.json()
            if isinstance(body, dict):
                target_sid = str(body.get("source_id") or "").strip()
        except Exception:
            pass

    stopped_ids: list[str] = []
    with _workers_lock:
        if target_sid:
            entry = youtube_workers.get(target_sid)
            if not entry:
                return {"status": "idle", "stopped_ids": []}
            if not _can_access_source(user, {"owner": entry.get("owner", "admin")}):
                raise HTTPException(status_code=403, detail="Bạn không có quyền dừng nguồn YouTube này.")
            if _stop_single_worker_unlocked(entry):
                stopped_ids.append(target_sid)
        else:
            for sid, entry in list(youtube_workers.items()):
                if not _can_access_source(user, {"owner": entry.get("owner", "admin")}):
                    continue
                if _stop_single_worker_unlocked(entry):
                    stopped_ids.append(sid)
        _sync_legacy_youtube_process_unlocked()

    if stopped_ids:
        return {"status": "success", "stopped_ids": stopped_ids, "stopped_count": len(stopped_ids)}
    return {"status": "idle", "stopped_ids": [], "stopped_count": 0}


@router.get("/api/youtube/status")
def get_youtube_status(request: Request):
    user = get_request_user(request)
    workers_payload: list[dict[str, Any]] = []
    running_pids: list[int] = []

    with _workers_lock:
        for sid, entry in youtube_workers.items():
            if not _can_access_source(user, {"owner": entry.get("owner", "admin")}):
                continue
            alive = _is_entry_alive(entry)
            if alive and entry.get("pid"):
                running_pids.append(int(entry["pid"]))
            elif not alive and not entry.get("finished_at"):
                entry["finished_at"] = _now_iso()
                try:
                    entry["exit_code"] = entry["process"].poll()
                except Exception:
                    pass
                register_process(f"youtube_process:{sid}", None)

            workers_payload.append(
                {
                    "source_id": sid,
                    "source_name": entry.get("source_name") or sid,
                    "is_running": alive,
                    "pid": entry.get("pid") if alive else None,
                    "mode": entry.get("mode") or "once",
                    "limit": entry.get("limit"),
                    "started_at": entry.get("started_at"),
                    "finished_at": entry.get("finished_at"),
                    "exit_code": entry.get("exit_code"),
                    "logs": list(entry.get("logs") or [])[-150:],
                }
            )
        _sync_legacy_youtube_process_unlocked()
        merged_logs = list(youtube_logs[-200:])

    # Sort running workers first, newest started_at first within each group
    workers_payload.sort(
        key=lambda w: (
            0 if w["is_running"] else 1,
            -(datetime.fromisoformat(w["started_at"]).timestamp() if w.get("started_at") else 0.0),
        )
    )

    is_any_running = len(running_pids) > 0
    return {
        "is_running": is_any_running,
        "running_count": len(running_pids),
        "pid": running_pids[0] if running_pids else None,
        "logs": merged_logs,
        "workers": workers_payload,
    }


@router.get("/api/youtube/cookies/status")
def youtube_cookies_status():
    from apps.creator_youtube.config import get_youtube_cookies_status

    return get_youtube_cookies_status()


@router.post("/api/youtube/cookies")
async def upload_youtube_cookies(request: Request):
    from apps.creator_youtube.config import save_youtube_cookies

    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        raise HTTPException(status_code=403, detail="Chỉ quản trị viên mới có quyền cập nhật Cookie YouTube máy chủ.")

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Payload không hợp lệ.")
    raw_text = str(body.get("raw_cookies") or body.get("cookies") or "").strip()
    try:
        info = save_youtube_cookies(raw_text)
        return {"status": "success", **info}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/api/youtube/cookies")
def clear_youtube_cookies(request: Request):
    from apps.creator_youtube.config import delete_youtube_cookies

    user = get_request_user(request)
    if user is not None and not is_admin_user(user):
        raise HTTPException(status_code=403, detail="Chỉ quản trị viên mới có quyền xóa Cookie YouTube máy chủ.")

    removed = delete_youtube_cookies()
    return {"status": "success", "removed": removed}
