"""Inventory and safe lifecycle operations for Chromium profiles used by pipelines."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence


TRANSIENT_NAMES = {
    "Cache",
    "Code Cache",
    "GPUCache",
    "GrShaderCache",
    "ShaderCache",
    "DawnCache",
    "GraphiteDawnCache",
    "DawnGraphiteCache",
    "DawnWebGPUCache",
    "BrowserMetrics",
    "Crashpad",
    "SingletonCookie",
    "SingletonLock",
    "SingletonSocket",
    "DevToolsActivePort",
}
LOCK_FILE_NAMES = (
    "SingletonCookie",
    "SingletonLock",
    "SingletonSocket",
    "DevToolsActivePort",
)
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


@dataclass(frozen=True)
class SourceSpec:
    source_id: str
    label: str
    auth_family: str
    tools: tuple[str, ...]
    description: str
    root: Path
    matcher: Callable[[str], bool]
    prefix: str = ""
    login_url: str = "https://chatgpt.com/"
    shared_names: tuple[str, ...] = ()
    allow_clone: bool = True


class ChromeProfileManager:
    """Central profile registry with guarded clone/sync/open/delete operations."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).resolve()
        chatgpt_root = self.project_root / "data" / "chrome_profiles" / "chatgpt"
        self.sources: dict[str, SourceSpec] = {
            "chatgpt_general": SourceSpec(
                "chatgpt_general",
                "ChatGPT Video (FB · YouTube · TikTok · Nhà Báo)",
                "chatgpt",
                ("Tool Facebook", "Tool YouTube Shorts", "Tool TikTok", "Video Nhà Báo", "Telegram Bot"),
                "Viết Hook & kịch bản cho tất cả luồng Video (Facebook, YouTube Shorts, TikTok, Nhà Báo, TeleBot).",
                chatgpt_root,
                lambda name: name == "chrome_chatgpt" or (
                    name.startswith("chrome_chatgpt_") and not name.startswith("chrome_article_chatgpt_")
                ),
                prefix="chrome_chatgpt_",
                shared_names=("chrome_chatgpt",),
            ),
            "chatgpt_article": SourceSpec(
                "chatgpt_article",
                "ChatGPT Bài Báo AI",
                "chatgpt",
                ("Tool Bài Báo AI",),
                "Dùng riêng cho Tool Bài Báo AI (tách thư mục riêng để chạy song song không xung đột khóa Chrome với luồng Video).",
                chatgpt_root,
                lambda name: name == "chrome_article_chatgpt" or name.startswith("chrome_article_chatgpt_"),
                prefix="chrome_article_chatgpt_",
                shared_names=("chrome_article_chatgpt",),
            ),
            "gemini": SourceSpec(
                "gemini",
                "Gemini Web",
                "gemini",
                ("Gemini Web Provider",),
                "Phiên trình duyệt gemini.google.com khi chọn nhà cung cấp AI là Gemini Web.",
                self.project_root / "data" / "chrome_profiles" / "gemini",
                lambda name: name == "chrome_gemini" or name.startswith("chrome_gemini_"),
                prefix="chrome_gemini_",
                login_url="https://gemini.google.com/",
                shared_names=("chrome_gemini",),
            ),
            "tiktok_upload": SourceSpec(
                "tiktok_upload",
                "TikTok Upload / AI Studio",
                "tiktok_upload",
                ("TikTok Uploader", "Google AI Studio"),
                "Phiên trình duyệt phục vụ tool upload TikTok & Google AI Studio.",
                self.project_root / "data" / "chrome_profiles" / "tiktok_upload",
                lambda name: bool(SAFE_NAME_RE.fullmatch(name)),
                login_url="https://aistudio.google.com/",
                shared_names=("manual_shared_profile",),
            ),
            "affiliate_flow": SourceSpec(
                "affiliate_flow",
                "Tool Affiliate (Google Flow)",
                "google_flow",
                ("Tool Video Affiliate",),
                "Phiên trình duyệt Google Flow (flow.google.com) dùng riêng cho Tool Video Affiliate — không phụ thuộc Nano Banana.",
                self.project_root.parent / "Video Affiliate" / "assets",
                lambda name: name == "google_flow",
                login_url="https://flow.google.com/",
                allow_clone=False,
            ),
            "affiliate_grok": SourceSpec(
                "affiliate_grok",
                "Tool Affiliate (Grok)",
                "grok",
                ("Tool Video Affiliate",),
                "Phiên trình duyệt grok.com dùng cố định cho Tool Video Affiliate.",
                self.project_root.parent / "Video Affiliate" / "assets",
                lambda name: name == "grok",
                login_url="https://grok.com/imagine",
                allow_clone=False,
            ),
            "affiliate_nano": SourceSpec(
                "affiliate_nano",
                "Tool Affiliate (Nano Banana - cũ)",
                "gemini",
                ("Tool Video Affiliate (Grok)",),
                "Phiên trình duyệt tạo ảnh Nano Banana (chỉ dùng tùy chọn khi chạy Grok AI).",
                self.project_root.parent / "Video Affiliate" / "assets",
                lambda name: name == "nano_banana",
                login_url="https://labs.google/fx/tools/flow",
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
    def _has_session(path: Path, auth_family: str = "") -> bool:
        cookie_dbs = (
            path / "Default" / "Network" / "Cookies",
            path / "Default" / "Cookies",
        )
        if auth_family == "chatgpt":
            for ck_path in cookie_dbs:
                if not ck_path.is_file():
                    continue
                try:
                    head = ck_path.read_bytes()[:16]
                except OSError:
                    continue
                # Non-SQLite synthetic test fixture fallback
                if not head.startswith(b"SQLite format 3"):
                    return len(head) > 0
                try:
                    now_chrome_us = int((time.time() + 11644473600) * 1_000_000)
                    conn = sqlite3.connect(f"file:{ck_path}?mode=ro", uri=True)
                    try:
                        rows = conn.execute(
                            "SELECT hex(substr(encrypted_value, 1, 3)), length(value), expires_utc "
                            "FROM cookies "
                            "WHERE (host_key LIKE '%chatgpt.com%' OR host_key LIKE '%openai.com%') "
                            "AND name LIKE '%session-token%'"
                        ).fetchall()
                    finally:
                        conn.close()
                    for enc_hex, plain_len, exp_us in rows:
                        if exp_us and int(exp_us) > 0 and int(exp_us) < now_chrome_us:
                            continue
                        prefix = bytes.fromhex(enc_hex).decode("ascii", errors="ignore") if enc_hex else ""
                        # Playwright Chromium (--password-store=basic) only reads v10 or plaintext cookies;
                        # v11 OS-keyring cookies from system google-chrome appear logged-out to Playwright.
                        if prefix == "v10" or (not prefix and int(plain_len or 0) > 0):
                            return True
                    return False
                except sqlite3.Error:
                    return False
            return False

        if auth_family == "google_flow":
            for ck_path in cookie_dbs:
                if not ck_path.is_file():
                    continue
                try:
                    head = ck_path.read_bytes()[:16]
                except OSError:
                    continue
                if not head.startswith(b"SQLite format 3"):
                    return len(head) > 0
                try:
                    now_chrome_us = int((time.time() + 11644473600) * 1_000_000)
                    conn = sqlite3.connect(f"file:{ck_path}?mode=ro", uri=True)
                    try:
                        rows = conn.execute(
                            "SELECT expires_utc FROM cookies "
                            "WHERE (host_key LIKE '%google.com%') "
                            "AND name IN ('SID', '__Secure-1PSID', '__Secure-3PSID', 'SAPISID')"
                        ).fetchall()
                    finally:
                        conn.close()
                    for (exp_us,) in rows:
                        if not exp_us or int(exp_us) == 0 or int(exp_us) > now_chrome_us:
                            return True
                    return False
                except sqlite3.Error:
                    return False
            return False

        candidates = (
            *cookie_dbs,
            path / "Default" / "Local Storage",
            path / "Default" / "IndexedDB",
        )
        return any(candidate.exists() for candidate in candidates)

    @staticmethod
    def _resolve_playwright_chromium_binary() -> str | None:
        ms_cache = Path.home() / ".cache" / "ms-playwright"
        if ms_cache.is_dir():
            candidates = sorted(ms_cache.glob("chromium-*/chrome-linux*/chrome"), reverse=True)
            for cand in candidates:
                if cand.is_file():
                    return str(cand)
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                exe = p.chromium.executable_path
                if exe and os.path.isfile(exe):
                    return exe
        except Exception:
            pass
        return None

    @staticmethod
    def _prepare_profile_for_launch(target: Path) -> None:
        target.mkdir(parents=True, exist_ok=True)
        for lock_name in LOCK_FILE_NAMES:
            lock_file = target / lock_name
            if lock_file.exists() or lock_file.is_symlink():
                try:
                    lock_file.unlink()
                except OSError:
                    pass
        pref_path = target / "Default" / "Preferences"
        if pref_path.is_file():
            try:
                data = json.loads(pref_path.read_text(encoding="utf-8", errors="replace"))
                prof = data.setdefault("profile", {})
                prof["exit_type"] = "Normal"
                prof["exited_cleanly"] = True
                pref_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass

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
        needle = f"--user-data-dir={path.resolve()}"
        exact_tail = str(path.resolve())
        proc_root = Path("/proc")
        if not proc_root.exists():
            return False
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                args = [
                    part.decode(errors="ignore")
                    for part in (entry / "cmdline").read_bytes().split(b"\x00")
                    if part
                ]
            except OSError:
                continue
            for idx, arg in enumerate(args):
                if arg == needle:
                    return True
                if arg == "--user-data-dir" and idx + 1 < len(args) and args[idx + 1] == exact_tail:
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

    @staticmethod
    def _describe_profile_tools(spec: SourceSpec, folder_name: str, channel: str, is_shared: bool) -> tuple[list[str], str]:
        if spec.source_id == "chatgpt_general":
            if is_shared:
                return (
                    ["Profile Gốc Dùng Chung", "Facebook", "YouTube Shorts", "TikTok", "Nhà Báo"],
                    "Profile ChatGPT gốc (mẫu) — đăng nhập tại đây rồi nhân bản sang các kênh khác.",
                )
            if channel == "telebot":
                return (
                    ["Telegram Bot"],
                    "Profile ChatGPT dùng riêng khi gửi link dựng video qua Telegram Bot.",
                )
            return (
                ["Tool Facebook", "Tool YouTube Shorts", "Tool TikTok", "Video Nhà Báo"],
                f"Profile ChatGPT viết nội dung cho kênh @{channel} ở 4 tool Video (Facebook, YouTube Shorts, TikTok, Nhà Báo).",
            )
        if spec.source_id == "chatgpt_article":
            if is_shared:
                return (["Tool Bài Báo AI (Gốc)"], "Profile ChatGPT mẫu cho Tool Bài Báo AI.")
            return (
                ["Tool Bài Báo AI"],
                f"Profile ChatGPT dùng riêng cho kênh @{channel} khi chạy Tool Bài Báo AI.",
            )
        return (list(spec.tools), spec.description)

    def _list_known_channels(self) -> list[str]:
        channels_dir = self.project_root / "assets" / "channels"
        found: list[str] = []
        if channels_dir.is_dir():
            for p in sorted(channels_dir.iterdir(), key=lambda x: x.name.lower()):
                if p.is_dir() and not p.name.startswith(".") and SAFE_NAME_RE.fullmatch(p.name):
                    found.append(p.name)
        return found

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
                    has_session = self._has_session(path, spec.auth_family)
                    is_shared = path.name in spec.shared_names
                    channel = path.name.removeprefix(spec.prefix) if (spec.prefix and not is_shared) else path.name
                    tools, role_desc = self._describe_profile_tools(spec, path.name, channel, is_shared)
                    profiles.append(
                        {
                            "key": f"{spec.source_id}:{path.name}",
                            "source_id": spec.source_id,
                            "source_label": spec.label,
                            "auth_family": spec.auth_family,
                            "used_by_tools": tools,
                            "role_description": role_desc,
                            "name": path.name,
                            "channel": channel,
                            "path": str(path),
                            "size_bytes": self._size_bytes(path),
                            "last_used_at": self._last_used(path),
                            "has_session": has_session,
                            "is_running": running,
                            "is_shared": is_shared,
                            "can_clone": spec.allow_clone,
                            "status": "in_use" if running else ("ready" if has_session else "needs_login"),
                        }
                    )
                    count += 1
            source_rows.append(
                {
                    "id": spec.source_id,
                    "label": spec.label,
                    "auth_family": spec.auth_family,
                    "tools": list(spec.tools),
                    "description": spec.description,
                    "count": count,
                }
            )
        return {
            "profiles": profiles,
            "sources": source_rows,
            "known_channels": self._list_known_channels(),
        }

    @staticmethod
    def _copy_profile_dir(source: Path, target: Path, *, overwrite: bool = False) -> None:
        def ignore(_directory: str, names: list[str]) -> set[str]:
            return {name for name in names if name in TRANSIENT_NAMES or name.endswith(".lock")}

        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if not overwrite:
                raise FileExistsError("Profile đích đã tồn tại.")
            shutil.rmtree(target)
        shutil.copytree(source, target, ignore=ignore)
        for lock_name in LOCK_FILE_NAMES:
            lock_file = target / lock_name
            if lock_file.exists() or lock_file.is_symlink():
                try:
                    lock_file.unlink()
                except OSError:
                    pass

    def clone_profile(
        self,
        source_id: str,
        profile_name: str,
        target_channel: str,
        actor: str,
        *,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        spec, source = self._resolve(source_id, profile_name)
        if not spec.allow_clone:
            raise ValueError("Nguồn này dùng một profile cố định và không hỗ trợ nhân bản.")
        channel = str(target_channel or "").strip().lstrip("@")
        if not SAFE_NAME_RE.fullmatch(channel):
            raise ValueError("Tên kênh chỉ được dùng chữ, số, dấu chấm, gạch ngang hoặc gạch dưới.")
        target_name = (
            channel
            if (channel in spec.shared_names or (spec.prefix and channel.startswith(spec.prefix)))
            else (f"{spec.prefix}{channel}" if spec.prefix else channel)
        )
        _, target = self._resolve(source_id, target_name, must_exist=False)
        if source.resolve() == target.resolve():
            raise ValueError("Không thể nhân bản profile đè lên chính nó.")
        if target.exists() and not overwrite:
            raise FileExistsError("Profile đích đã tồn tại.")
        if self._is_running_path(source):
            raise RuntimeError("Profile nguồn đang mở trình duyệt; hãy đóng trình duyệt nguồn trước khi nhân bản.")
        if target.exists() and self._is_running_path(target):
            raise RuntimeError(f"Profile đích {target.name} đang được sử dụng; hãy đóng trước khi ghi đè.")

        self._copy_profile_dir(source, target, overwrite=overwrite)
        self._audit(
            "clone",
            actor,
            source_id=source_id,
            source=source.name,
            target=target.name,
            overwrite=overwrite,
        )
        return {"status": "success", "profile_name": target.name}

    def sync_to_targets(
        self,
        source_id: str,
        profile_name: str,
        target_keys: Sequence[str],
        actor: str,
        *,
        new_channels: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Clone one working Chrome profile onto 1 or many existing profiles (including cross-tool same auth_family)."""
        src_spec, source_dir = self._resolve(source_id, profile_name)
        if not src_spec.allow_clone:
            raise ValueError("Nguồn này dùng một profile cố định và không hỗ trợ nhân bản.")
        if self._is_running_path(source_dir):
            raise RuntimeError(
                f"Profile nguồn '{profile_name}' đang mở Chrome/Playwright — hãy tắt tiến trình đang dùng trước khi nhân bản để không lỗi cookie."
            )

        resolved_targets: list[tuple[SourceSpec, Path, str]] = []
        seen_paths: set[Path] = set()

        for raw_key in target_keys:
            key_str = str(raw_key or "").strip()
            if ":" not in key_str:
                continue
            t_source_id, t_profile_name = key_str.split(":", 1)
            t_spec, t_path = self._resolve(t_source_id.strip(), t_profile_name.strip(), must_exist=False)
            if not t_spec.allow_clone:
                raise ValueError(f"Profile đích '{t_profile_name}' không hỗ trợ ghi đè.")
            if t_spec.auth_family != src_spec.auth_family:
                raise ValueError(
                    f"Không thể nhân bản chéo khác nền tảng đăng nhập ({src_spec.label} -> {t_spec.label})."
                )
            if t_path.resolve() == source_dir.resolve() or t_path.resolve() in seen_paths:
                continue
            seen_paths.add(t_path.resolve())
            resolved_targets.append((t_spec, t_path, f"{t_spec.source_id}:{t_path.name}"))

        for raw_ch in new_channels:
            clean_ch = str(raw_ch or "").strip().lstrip("@")
            if not clean_ch:
                continue
            if not SAFE_NAME_RE.fullmatch(clean_ch):
                raise ValueError(f"Tên kênh '{clean_ch}' không hợp lệ.")
            t_name = f"{src_spec.prefix}{clean_ch}" if src_spec.prefix else clean_ch
            _, t_path = self._resolve(source_id, t_name, must_exist=False)
            if t_path.resolve() == source_dir.resolve() or t_path.resolve() in seen_paths:
                continue
            seen_paths.add(t_path.resolve())
            resolved_targets.append((src_spec, t_path, f"{src_spec.source_id}:{t_path.name}"))

        if not resolved_targets:
            raise ValueError("Hãy tích chọn ít nhất 1 profile đích để nhân bản sang.")

        cloned: list[str] = []
        skipped_running: list[str] = []
        for t_spec, t_path, label_key in resolved_targets:
            if t_path.exists() and self._is_running_path(t_path):
                skipped_running.append(t_path.name)
                continue
            self._copy_profile_dir(source_dir, t_path, overwrite=True)
            cloned.append(t_path.name)
            self._audit(
                "sync_clone",
                actor,
                source_key=f"{source_id}:{profile_name}",
                target_key=label_key,
            )

        return {
            "status": "success",
            "source_profile": profile_name,
            "cloned": cloned,
            "cloned_count": len(cloned),
            "skipped_running": skipped_running,
        }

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
        spec, target = self._resolve(source_id, profile_name, must_exist=False)
        if target.exists() and self._is_running_path(target):
            raise RuntimeError("Profile này đang được một tiến trình khác sử dụng.")
        self._prepare_profile_for_launch(target)

        # Google Flow / Grok need genuine Google Chrome first so Google OAuth doesn't reject test Chromium.
        # ChatGPT prefers Playwright's bundled Chromium so v10 cookies match Playwright automation 100%.
        if spec.auth_family in {"google_flow", "grok"}:
            browser = (
                shutil.which("google-chrome")
                or shutil.which("google-chrome-stable")
                or self._resolve_playwright_chromium_binary()
                or shutil.which("chromium")
            )
        else:
            browser = (
                self._resolve_playwright_chromium_binary()
                or shutil.which("chromium")
                or shutil.which("google-chrome")
                or shutil.which("google-chrome-stable")
            )
        if not browser:
            raise RuntimeError("Không tìm thấy trình duyệt Chromium của Playwright hoặc Google Chrome trên máy.")
        command = [
            browser,
            f"--user-data-dir={target}",
            "--password-store=basic",
            "--use-mock-keychain",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "--disable-session-crashed-bubble",
            "--hide-crash-restore-bubble",
            spec.login_url,
        ]
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        with self._lock:
            self._launched[f"{source_id}:{profile_name}"] = process
        self._audit("open", actor, source_id=source_id, profile=profile_name, pid=process.pid, browser=browser)
        return {"status": "success", "pid": process.pid}

    def import_cookies(
        self,
        source_id: str,
        profile_name: str,
        raw_cookies: str,
        actor: str,
        *,
        target_keys: Sequence[str] = (),
    ) -> dict[str, Any]:
        spec, target = self._resolve(source_id, profile_name, must_exist=False)
        if spec.auth_family != "chatgpt":
            raise ValueError("Nạp nhanh Cookie JSON hiện chỉ áp dụng cho các profile ChatGPT.")
        if target.exists() and self._is_running_path(target):
            raise RuntimeError("Profile đang mở trình duyệt; hãy đóng cửa sổ trước khi nạp cookie.")
        self._prepare_profile_for_launch(target)
        from shared.core.runtime.chatgpt_cookie_importer import import_cookies_to_profile_dir

        imported = import_cookies_to_profile_dir(str(target), raw_cookies)
        synced_count = 0
        if target_keys:
            sync_res = self.sync_to_targets(source_id, profile_name, target_keys, actor)
            synced_count = int(sync_res.get("cloned_count") or 0)
        self._audit(
            "import_cookies",
            actor,
            source_id=source_id,
            profile=profile_name,
            added=imported.get("added", 0),
            synced_count=synced_count,
        )
        return {
            "status": "success",
            "added": imported.get("added", 0),
            "synced_count": synced_count,
        }
