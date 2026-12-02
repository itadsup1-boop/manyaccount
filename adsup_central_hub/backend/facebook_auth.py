"""Quản lý tiến trình đăng nhập Via Facebook (hỗ trợ Mỗi Kênh 1 Via riêng) cho Central Hub."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from apps.creator_facebook.facebook_pipeline.auth import (
    facebook_login_status,
    import_facebook_cookies_to_storage,
    sanitize_channel_via_id,
)


class FacebookAuthManager:
    def __init__(self, project_root: str):
        self.project_root = Path(project_root)
        self.process: subprocess.Popen | None = None
        self.processes_by_channel: dict[str, subprocess.Popen] = {}

    def status(self, channel_id: str | None = None) -> dict[str, Any]:
        clean = sanitize_channel_via_id(channel_id)
        result = facebook_login_status(clean)
        proc = self.processes_by_channel.get(clean or "shared") or self.process
        result["login_running"] = bool(proc is not None and proc.poll() is None)
        if proc is not None and proc.poll() is not None:
            result["last_exit_code"] = proc.returncode
        return result

    def start_login(self, channel_id: str | None = None) -> dict[str, Any]:
        clean = sanitize_channel_via_id(channel_id)
        key = clean or "shared"
        proc = self.processes_by_channel.get(key)
        if proc is not None and proc.poll() is None:
            return {"status": "already_running", **self.status(clean)}
        entrypoint = (
            self.project_root / "apps" / "creator_facebook" / "fb_crawler.py"
        )
        cmd = [sys.executable, str(entrypoint), "browse"]
        if clean:
            cmd.append(clean)
        new_proc = subprocess.Popen(
            cmd,
            cwd=str(self.project_root),
            env=os.environ.copy(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.process = new_proc
        self.processes_by_channel[key] = new_proc
        return {"status": "started", **self.status(clean)}

    def import_cookies(self, raw_cookies: str, channel_id: str | None = None) -> dict[str, Any]:
        clean = sanitize_channel_via_id(channel_id)
        key = clean or "shared"
        # Nếu cửa sổ trình duyệt Via cũ của kênh này đang mở, đóng nó trước
        # để tránh việc trình duyệt cũ tự lưu đè cookie cũ khi đóng.
        proc = self.processes_by_channel.get(key)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            self.processes_by_channel.pop(key, None)
        return import_facebook_cookies_to_storage(raw_cookies, channel_id=clean)
