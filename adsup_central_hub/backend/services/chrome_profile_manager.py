"""Inventory and safe lifecycle operations for Chromium profiles used by pipelines."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


TRANSIENT_NAMES = {
    "Cache",
    "Code Cache",
    "GPUCache",
    "GrShaderCache",
    "ShaderCache",
    "DawnCache",
    "BrowserMetrics",
    "Crashpad",
    "SingletonCookie",
    "SingletonLock",
    "SingletonSocket",
    "DevToolsActivePort",
}
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


@dataclass(frozen=True)
class SourceSpec:
    source_id: str
    label: str
    root: Path
    matcher: Callable[[str], bool]
    prefix: str = ""
    login_url: str = "https://chatgpt.com/"
    shared_names: tuple[str, ...] = ()
    allow_clone: bool = True


class ChromeProfileManager:
    """Central profile registry with guarded clone/open/delete operations."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).resolve()
        chatgpt_root = self.project_root / "data" / "chrome_profiles" / "chatgpt"
        self.sources: dict[str, SourceSpec] = {
            "chatgpt_general": SourceSpec(
                "chatgpt_general",
                "ChatGPT nội dung",
                chatgpt_root,
                lambda name: name == "chrome_chatgpt" or (
                    name.startswith("chrome_chatgpt_") and not name.startswith("chrome_article_chatgpt_")
                ),
                prefix="chrome_chatgpt_",
                shared_names=("chrome_chatgpt",),
            ),
            "chatgpt_article": SourceSpec(
                "chatgpt_article",
                "ChatGPT bài báo",
                chatgpt_root,
                lambda name: name.startswith("chrome_article_chatgpt_"),
                prefix="chrome_article_chatgpt_",
            ),
            "gemini": SourceSpec(
                "gemini",
                "Gemini",
                self.project_root / "data" / "chrome_profiles" / "gemini",
                lambda name: name == "chrome_gemini" or name.startswith("chrome_gemini_"),
                prefix="chrome_gemini_",
                login_url="https://gemini.google.com/",
                shared_names=("chrome_gemini",),
            ),
            "tiktok_upload": SourceSpec(
                "tiktok_upload",
                "TikTok Upload / AI Studio",
                self.project_root / "data" / "chrome_profiles" / "tiktok_upload",
                lambda name: bool(SAFE_NAME_RE.fullmatch(name)),
                login_url="https://aistudio.google.com/",
                shared_names=("manual_shared_profile",),
            ),
            "affiliate_grok": SourceSpec(
                "affiliate_grok",
                "Affiliate Grok",
                self.project_root.parent / "Video Affiliate" / "assets",
                lambda name: name == "grok",
                login_url="https://grok.com/",
                allow_clone=False,
            ),
            "affiliate_nano": SourceSpec(
                "affiliate_nano",
                "Affiliate Nano Banana",
                self.project_root.parent / "Video Affiliate" / "assets",
                lambda name: name == "nano_banana",
                login_url="https://gemini.google.com/",
                allow_clone=False,
            ),
        }
        self.audit_path = self.project_root / "data" / "chrome_profile_audit.jsonl"
        self._launched: dict[str, subprocess.Popen[Any]] = {}
        self._lock = threading.RLock()

    @staticmethod
    def _size_bytes(path: Path) -> int:
        total = 0
        try:
            for root, _, files in os.walk(path):
                for name in files:
                    try:
                        total += (Path(root) / name).stat().st_size
                    except OSError:
                        continue
        except OSError:
            return 0
        return total

    @staticmethod
    def _has_session(path: Path) -> bool:
        candidates = (
            path / "Default" / "Network" / "Cookies",
            path / "Default" / "Cookies",
            path / "Default" / "Local Storage",
            path / "Default" / "IndexedDB",
        )
        return any(candidate.exists() for candidate in candidates)

    @staticmethod
    def _last_used(path: Path) -> str | None:
        candidates = [path / "Local State", path / "Default" / "Preferences", path]
        timestamps = []
        for candidate in candidates:
            try:
                timestamps.append(candidate.stat().st_mtime)
            except OSError:
                continue
        if not timestamps:
            return None
        return datetime.fromtimestamp(max(timestamps), tz=timezone.utc).isoformat()

    @staticmethod
    def _is_running_path(path: Path) -> bool:
        needle = str(path.resolve())
        proc_root = Path("/proc")
        if not proc_root.exists():
            return False
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="ignore")
            except OSError:
                continue
            if needle in cmdline:
                return True
        return False

    def _spec(self, source_id: str) -> SourceSpec:
        spec = self.sources.get(source_id)
        if not spec:
            raise ValueError("Nguồn profile không hợp lệ.")
        return spec

    def _resolve(self, source_id: str, profile_name: str, *, must_exist: bool = True) -> tuple[SourceSpec, Path]:
        spec = self._spec(source_id)
        name = str(profile_name or "").strip()
        if not SAFE_NAME_RE.fullmatch(name) or not spec.matcher(name):
            raise ValueError("Tên profile không hợp lệ với nguồn đã chọn.")
        target = (spec.root / name).resolve()
        root = spec.root.resolve()
        if target.parent != root:
            raise ValueError("Đường dẫn profile nằm ngoài thư mục cho phép.")
        if must_exist and not target.is_dir():
            raise FileNotFoundError("Không tìm thấy profile.")
        return spec, target

    def _audit(self, action: str, actor: str, **details: Any) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "actor": actor,
            "action": action,
            **details,
        }
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def list_profiles(self) -> dict[str, Any]:
        profiles: list[dict[str, Any]] = []
        source_rows = []
        for spec in self.sources.values():
            count = 0
            if spec.root.is_dir():
                for path in sorted(spec.root.iterdir(), key=lambda item: item.name.lower()):
                    if not path.is_dir() or not spec.matcher(path.name):
                        continue
                    running = self._is_running_path(path)
                    has_session = self._has_session(path)
                    profiles.append(
                        {
                            "key": f"{spec.source_id}:{path.name}",
                            "source_id": spec.source_id,
                            "source_label": spec.label,
                            "name": path.name,
                            "channel": path.name.removeprefix(spec.prefix) if spec.prefix else path.name,
                            "path": str(path),
                            "size_bytes": self._size_bytes(path),
                            "last_used_at": self._last_used(path),
                            "has_session": has_session,
                            "is_running": running,
                            "is_shared": path.name in spec.shared_names,
                            "can_clone": spec.allow_clone,
                            "status": "in_use" if running else ("ready" if has_session else "needs_login"),
                        }
                    )
                    count += 1
            source_rows.append({"id": spec.source_id, "label": spec.label, "count": count})
        return {"profiles": profiles, "sources": source_rows}

    def clone_profile(self, source_id: str, profile_name: str, target_channel: str, actor: str) -> dict[str, Any]:
        spec, source = self._resolve(source_id, profile_name)
        if not spec.allow_clone:
            raise ValueError("Nguồn này dùng một profile cố định và không hỗ trợ nhân bản.")
        channel = str(target_channel or "").strip().lstrip("@")
        if not SAFE_NAME_RE.fullmatch(channel):
            raise ValueError("Tên kênh chỉ được dùng chữ, số, dấu chấm, gạch ngang hoặc gạch dưới.")
        target_name = f"{spec.prefix}{channel}" if spec.prefix else channel
        _, target = self._resolve(source_id, target_name, must_exist=False)
        if target.exists():
            raise FileExistsError("Profile đích đã tồn tại.")
        if self._is_running_path(source):
            raise RuntimeError("Profile nguồn đang được sử dụng; hãy đóng trình duyệt trước khi nhân bản.")

        def ignore(_directory: str, names: list[str]) -> set[str]:
            return {name for name in names if name in TRANSIENT_NAMES or name.endswith(".lock")}

        spec.root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, ignore=ignore)
        self._audit("clone", actor, source_id=source_id, source=source.name, target=target.name)
        return {"status": "success", "profile_name": target.name}

    def delete_profile(self, source_id: str, profile_name: str, confirmation: str, actor: str) -> dict[str, Any]:
        spec, target = self._resolve(source_id, profile_name)
        if confirmation != profile_name:
            raise ValueError("Chuỗi xác nhận không khớp tên profile.")
        if self._is_running_path(target):
            raise RuntimeError("Profile đang được sử dụng; không thể xóa.")
        if profile_name in spec.shared_names:
            children = [p for p in spec.root.iterdir() if p.is_dir() and spec.matcher(p.name) and p.name != profile_name]
            if children:
                raise RuntimeError("Không thể xóa profile dùng chung khi vẫn còn profile con của nguồn này.")
        shutil.rmtree(target)
        self._audit("delete", actor, source_id=source_id, profile=profile_name)
        return {"status": "success"}

    def open_profile(self, source_id: str, profile_name: str, actor: str) -> dict[str, Any]:
        spec, target = self._resolve(source_id, profile_name)
        if self._is_running_path(target):
            raise RuntimeError("Profile này đang được một tiến trình khác sử dụng.")
        browser = shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium")
        if not browser:
            raise RuntimeError("Không tìm thấy Google Chrome hoặc Chromium trên máy.")
        command = [browser, f"--user-data-dir={target}", "--no-first-run", spec.login_url]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        with self._lock:
            self._launched[f"{source_id}:{profile_name}"] = process
        self._audit("open", actor, source_id=source_id, profile=profile_name, pid=process.pid)
        return {"status": "success", "pid": process.pid}
