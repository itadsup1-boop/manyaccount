"""Quản lý phiên Via Facebook (hỗ trợ Mỗi Kênh 1 Via riêng + Via chung dự phòng)."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
COOKIE_DIR = PACKAGE_ROOT / "data" / "fb_cookies"
STORAGE_STATE_PATH = COOKIE_DIR / "fb_state.json"
NETSCAPE_COOKIE_PATH = COOKIE_DIR / "fb_cookies.txt"
SESSION_LOCK_PATH = COOKIE_DIR / "facebook_session.lock"


def sanitize_channel_via_id(channel_id: str | None) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(channel_id or "").replace("@", "").strip()).strip("_")
    if clean.lower() in {"", "shared", "default", "common", "all"}:
        return ""
    return clean


def get_storage_state_path(
    channel_id: str | None = None,
    *,
    fallback_to_shared: bool = False,
) -> Path:
    """Trả về đường dẫn file fb_state cho kênh (hoặc fallback về Via chung nếu kênh chưa có Via riêng)."""
    clean = sanitize_channel_via_id(channel_id)
    if not clean:
        return STORAGE_STATE_PATH
    channel_path = COOKIE_DIR / f"fb_state_{clean}.json"
    if fallback_to_shared and not _is_storage_file_logged_in(channel_path) and STORAGE_STATE_PATH.exists():
        return STORAGE_STATE_PATH
    return channel_path


def get_netscape_cookie_path(
    channel_id: str | None = None,
    *,
    fallback_to_shared: bool = False,
) -> Path:
    clean = sanitize_channel_via_id(channel_id)
    if not clean:
        return NETSCAPE_COOKIE_PATH
    channel_cookie = COOKIE_DIR / f"fb_cookies_{clean}.txt"
    if fallback_to_shared and not channel_cookie.exists() and NETSCAPE_COOKIE_PATH.exists():
        return NETSCAPE_COOKIE_PATH
    return channel_cookie


def get_session_lock_path(channel_id: str | None = None) -> Path:
    clean = sanitize_channel_via_id(channel_id)
    if not clean:
        return SESSION_LOCK_PATH
    return COOKIE_DIR / f"facebook_session_{clean}.lock"


def _storage_data(path: Path = STORAGE_STATE_PATH) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _is_storage_file_logged_in(path: Path) -> bool:
    if not path.exists():
        return False
    data = _storage_data(path)
    now = time.time()
    user_cookie = next(
        (
            item
            for item in data.get("cookies", [])
            if item.get("name") == "c_user" and "facebook.com" in item.get("domain", "")
        ),
        None,
    )
    if not user_cookie:
        return False
    expires = float(user_cookie.get("expires") or 0)
    return expires <= 0 or expires > now


def facebook_login_status(channel_id: str | None = None) -> dict[str, Any]:
    clean = sanitize_channel_via_id(channel_id)
    target_path = get_storage_state_path(clean, fallback_to_shared=False)
    using_channel_via = bool(clean and _is_storage_file_logged_in(target_path))
    active_path = target_path if (not clean or target_path.exists()) else STORAGE_STATE_PATH
    if clean and not using_channel_via and _is_storage_file_logged_in(STORAGE_STATE_PATH):
        active_path = STORAGE_STATE_PATH

    data = _storage_data(active_path)
    now = time.time()
    user_cookie = next(
        (
            item
            for item in data.get("cookies", [])
            if item.get("name") == "c_user" and "facebook.com" in item.get("domain", "")
        ),
        None,
    )
    expires = float((user_cookie or {}).get("expires") or 0)
    logged_in = bool(user_cookie) and (expires <= 0 or expires > now)
    expires_at = ""
    if expires > 0:
        expires_at = datetime.fromtimestamp(expires, tz=timezone.utc).isoformat()
    c_user = str((user_cookie or {}).get("value") or "")

    # Thống kê nhanh danh sách các kênh đã có Via riêng + Via chung ("")
    shared_logged_in = _is_storage_file_logged_in(STORAGE_STATE_PATH)
    channel_vias: dict[str, dict[str, Any]] = {
        "": {"logged_in": shared_logged_in},
    }
    if COOKIE_DIR.exists():
        for file_path in sorted(COOKIE_DIR.glob("fb_state_*.json")):
            ch_key = file_path.stem.replace("fb_state_", "", 1)
            ch_data = _storage_data(file_path)
            ch_cookie = next(
                (
                    item
                    for item in ch_data.get("cookies", [])
                    if item.get("name") == "c_user" and "facebook.com" in item.get("domain", "")
                ),
                None,
            )
            ch_exp = float((ch_cookie or {}).get("expires") or 0)
            ch_ok = bool(ch_cookie) and (ch_exp <= 0 or ch_exp > now)
            channel_vias[ch_key] = {
                "logged_in": ch_ok,
                "c_user": str((ch_cookie or {}).get("value") or ""),
            }

    return {
        "logged_in": logged_in,
        "c_user": c_user,
        "channel_id": clean or "shared",
        "using_channel_via": using_channel_via,
        "has_own_via": using_channel_via,
        "expires_at": expires_at,
        "storage_state_exists": active_path.exists(),
        "channel_vias": channel_vias,
    }


def has_valid_facebook_session(
    channel_id: str | None = None,
    *,
    fallback_to_shared: bool = True,
) -> bool:
    clean = sanitize_channel_via_id(channel_id)
    if clean:
        ch_path = get_storage_state_path(clean, fallback_to_shared=False)
        if _is_storage_file_logged_in(ch_path):
            return True
        if not fallback_to_shared:
            return False
    return _is_storage_file_logged_in(STORAGE_STATE_PATH)


def export_netscape_cookies(
    storage_data: dict[str, Any] | None = None,
    channel_id: str | None = None,
) -> None:
    state_path = get_storage_state_path(channel_id, fallback_to_shared=False)
    netscape_path = get_netscape_cookie_path(channel_id, fallback_to_shared=False)
    data = storage_data or _storage_data(state_path)
    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    lines = ["# Netscape HTTP Cookie File", "# Exported for Facebook yt-dlp"]
    for cookie in data.get("cookies", []):
        domain = str(cookie.get("domain") or "")
        name = str(cookie.get("name") or "")
        if not domain or not name:
            continue
        include_subdomains = "TRUE" if domain.startswith(".") else "FALSE"
        secure = "TRUE" if cookie.get("secure") else "FALSE"
        expires = int(float(cookie.get("expires") or 0))
        path = str(cookie.get("path") or "/")
        value = str(cookie.get("value") or "").replace("\t", "")
        lines.append(
            "\t".join((domain, include_subdomains, path, secure, str(expires), name, value))
        )
    netscape_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_browser_storage(context: Any, channel_id: str | None = None) -> None:
    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    state_path = get_storage_state_path(channel_id, fallback_to_shared=False)
    state = context.storage_state(path=str(state_path))
    export_netscape_cookies(state if isinstance(state, dict) else None, channel_id=channel_id)


def browser_context_options(
    channel_id: str | None = None,
    *,
    fallback_to_shared: bool = True,
) -> dict[str, Any]:
    options: dict[str, Any] = {
        "user_agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "Chrome/126.0.0.0 Safari/537.36"
        ),
        "viewport": {"width": 1920, "height": 1080},
        "locale": "vi-VN",
        "timezone_id": "Asia/Ho_Chi_Minh",
    }
    state_path = get_storage_state_path(channel_id, fallback_to_shared=fallback_to_shared)
    if state_path.exists():
        options["storage_state"] = str(state_path)
    return options


def chromium_launch_options(*, headless: bool) -> dict[str, Any]:
    """Ưu tiên Chrome hệ thống; headless-shell đi kèm Playwright hay SIGTRAP Linux."""

    options: dict[str, Any] = {
        "headless": headless,
        "args": [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
        ],
    }
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if chrome:
        options["executable_path"] = chrome
    return options


def parse_facebook_cookies(raw_input: str) -> list[dict[str, Any]]:
    """Hỗ trợ mọi định dạng Cookie Via Facebook:
    - Chuỗi Via phổ biến: ``UID|PASS|2FA|c_user=1000...; xs=...`` hoặc ``c_user=...; xs=...``
    - JSON từ Cookie-Editor / J2Team Cookies / EditThisCookie
    - Netscape TSV
    """
    from shared.core.chatgpt_cookie_importer import parse_and_normalize_cookies

    text = str(raw_input or "").strip()
    if not text:
        raise ValueError("Chưa nhập nội dung Cookie Via Facebook.")

    # Nếu người dùng dán cả dòng Via dạng UID|PASS|2FA|c_user=...;xs=...
    if "|" in text and "c_user=" in text and not text.startswith(("[", "{")):
        for segment in text.split("|"):
            if "c_user=" in segment and "xs=" in segment:
                text = segment.strip()
                break

    cookies = parse_and_normalize_cookies(text, default_domain=".facebook.com")
    # Đảm bảo domain của cookie Facebook là .facebook.com
    for c in cookies:
        if "domain" in c and "facebook.com" not in str(c["domain"]):
            c["domain"] = ".facebook.com"
    return cookies


def import_facebook_cookies_to_storage(
    raw_cookie_text: str,
    channel_id: str | None = None,
) -> dict[str, Any]:
    """Xóa sạch toàn bộ cookie/phiên cũ rồi nạp Cookie Via Facebook mới vào fb_state_<channel>.json."""
    cookies = parse_facebook_cookies(raw_cookie_text)
    state_path = get_storage_state_path(channel_id, fallback_to_shared=False)
    netscape_path = get_netscape_cookie_path(channel_id, fallback_to_shared=False)
    COOKIE_DIR.mkdir(parents=True, exist_ok=True)

    # Xóa hoàn toàn file cookie & phiên cũ để tránh lẫn lộn Via cũ với Via mới
    for old_path in (state_path, netscape_path):
        if old_path.exists():
            try:
                old_path.unlink()
            except OSError:
                pass

    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    default_exp = int(time.time() + 365 * 86400)
    for c in cookies:
        name = str(c.get("name") or "").strip()
        if not name:
            continue
        domain = str(c.get("domain") or ".facebook.com")
        if not domain.startswith(".") and "facebook.com" in domain:
            domain = "." + domain
        exp = float(c.get("expires") or default_exp)
        entry = {
            "name": name,
            "value": str(c.get("value") or ""),
            "domain": domain,
            "path": str(c.get("path") or "/"),
            "expires": exp if exp > 0 else default_exp,
            "httpOnly": bool(c.get("httpOnly", name in {"xs", "datr", "fr", "sb"})),
            "secure": True,
            "sameSite": str(c.get("sameSite") or "None"),
        }
        by_key[(name, domain)] = entry

    new_state = {
        "cookies": list(by_key.values()),
        "origins": [],
    }
    state_path.write_text(json.dumps(new_state, ensure_ascii=False, indent=2), encoding="utf-8")
    export_netscape_cookies(new_state, channel_id=channel_id)
    status = facebook_login_status(channel_id)
    return {
        "status": "success",
        "added": len(by_key),
        "cleared_old": True,
        **status,
    }


_FB_COOKIE_WIDGET_JS = r"""
(() => {
    const mountFbWidget = () => {
        if (document.getElementById('__adsup_fb_cookie_widget')) return;
        const container = document.createElement('div');
        container.id = '__adsup_fb_cookie_widget';
        container.style.cssText = 'position:fixed;top:14px;right:18px;z-index:2147483647;font-family:system-ui,-apple-system,sans-serif;';

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.innerHTML = '🍪 Dán Cookie Via Facebook';
        btn.style.cssText = 'background:linear-gradient(135deg,#2563eb,#1d4ed8);color:#fff;border:none;border-radius:999px;padding:10px 18px;font-size:14px;font-weight:700;cursor:pointer;box-shadow:0 6px 20px rgba(37,99,235,0.45);display:flex;align-items:center;gap:8px;';

        const modal = document.createElement('div');
        modal.style.cssText = 'display:none;margin-top:10px;width:440px;background:#0f172a;color:#f8fafc;border:1px solid #334155;border-radius:14px;padding:16px;box-shadow:0 20px 45px rgba(0,0,0,0.65);';
        modal.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                <strong style="font-size:15px;color:#60a5fa;">🍪 Nạp Cookie Via Facebook trực tiếp</strong>
                <button type="button" id="__adsup_fb_close" style="background:transparent;border:none;color:#94a3b8;font-size:18px;cursor:pointer;">✕</button>
            </div>
            <p style="font-size:12px;color:#cbd5e1;margin:0 0 10px 0;line-height:1.45;">
                Dán chuỗi Cookie Via (<code>c_user=...; xs=...</code>, dòng <code>UID|PASS|2FA|COOKIE</code> hoặc JSON từ Cookie-Editor / J2Team):
            </p>
            <textarea id="__adsup_fb_input" rows="7" placeholder="c_user=1000...; xs=...; fr=...; datr=..." style="width:100%;box-sizing:border-box;background:#1e293b;color:#e2e8f0;border:1px solid #475569;border-radius:8px;padding:10px;font-family:monospace;font-size:12px;resize:vertical;"></textarea>
            <div id="__adsup_fb_status" style="font-size:12px;margin-top:8px;min-height:18px;"></div>
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:10px;">
                <button type="button" id="__adsup_fb_submit" style="background:#2563eb;color:#fff;border:none;border-radius:8px;padding:8px 16px;font-size:13px;font-weight:700;cursor:pointer;">✅ Nạp Cookie Via & Tải lại</button>
            </div>
        `;

        container.appendChild(btn);
        container.appendChild(modal);
        (document.body || document.documentElement).appendChild(container);

        btn.addEventListener('click', () => {
            modal.style.display = modal.style.display === 'none' ? 'block' : 'none';
        });
        modal.querySelector('#__adsup_fb_close').addEventListener('click', () => {
            modal.style.display = 'none';
        });
        modal.querySelector('#__adsup_fb_submit').addEventListener('click', async () => {
            const raw = modal.querySelector('#__adsup_fb_input').value.trim();
            const statusEl = modal.querySelector('#__adsup_fb_status');
            if (!raw) {
                statusEl.style.color = '#f87171';
                statusEl.textContent = '⚠️ Vui lòng dán cookie Via trước!';
                return;
            }
            statusEl.style.color = '#38bdf8';
            statusEl.textContent = '⏳ Đang nạp Cookie Via...';
            try {
                const res = await window.__adsupImportFbCookies(raw);
                if (res && res.ok) {
                    statusEl.style.color = '#34d399';
                    statusEl.textContent = `✅ Đã nạp ${res.count} cookie (UID: ${res.c_user || 'OK'})! Đang tải lại...`;
                    setTimeout(() => { window.location.href = 'https://www.facebook.com/'; }, 700);
                } else {
                    statusEl.style.color = '#f87171';
                    statusEl.textContent = '❌ Lỗi: ' + ((res && res.error) || 'Cookie không hợp lệ');
                }
            } catch (err) {
                statusEl.style.color = '#f87171';
                statusEl.textContent = '❌ Lỗi: ' + err.message;
            }
        });
    };
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', mountFbWidget);
    } else {
        mountFbWidget();
    }
    setInterval(mountFbWidget, 1500);
})();
"""


def _attach_fb_cookie_widget(context: Any, channel_id: str | None = None) -> None:
    def _on_import(_source: Any, raw_text: str) -> dict[str, Any]:
        try:
            res = import_facebook_cookies_to_storage(raw_text, channel_id=channel_id)
            state_path = get_storage_state_path(channel_id, fallback_to_shared=False)
            data = _storage_data(state_path)
            # Xóa sạch toàn bộ cookie & localStorage cũ trong trình duyệt trước khi nạp cookie mới
            try:
                context.clear_cookies()
            except Exception:
                pass
            for p in getattr(context, "pages", []) or []:
                try:
                    p.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch (_) {} }")
                except Exception:
                    pass
            for c in data.get("cookies", []):
                try:
                    context.add_cookies([c])
                except Exception:
                    pass
            return {"ok": True, "count": res.get("added", 0), "c_user": res.get("c_user", "")}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    try:
        context.expose_binding("__adsupImportFbCookies", _on_import)
    except Exception:
        pass
    try:
        context.add_init_script(_FB_COOKIE_WIDGET_JS)
    except Exception:
        pass


def login_facebook_interactive(
    timeout_seconds: int = 600,
    channel_id: str | None = None,
) -> dict[str, Any]:
    """Mở Chromium có giao diện và tự lưu cookie khi phát hiện ``c_user``."""

    from playwright.sync_api import sync_playwright

    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    lock_path = get_session_lock_path(channel_id)
    state_path = get_storage_state_path(channel_id, fallback_to_shared=False)
    lock = FileLock(str(lock_path))
    try:
        with lock.acquire(timeout=2):
            label = sanitize_channel_via_id(channel_id) or "Via Chung"
            print(f"🌐 Đang mở Facebook cho [{label}]. Hãy đăng nhập hoặc bấm '🍪 Dán Cookie Via Facebook'...")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    **chromium_launch_options(headless=False)
                )
                context = browser.new_context(
                    **browser_context_options(channel_id, fallback_to_shared=False)
                )
                _attach_fb_cookie_widget(context, channel_id=channel_id)
                page = context.new_page()
                page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
                deadline = time.monotonic() + timeout_seconds
                while time.monotonic() < deadline:
                    cookies = context.cookies("https://www.facebook.com/")
                    logged_in = any(cookie.get("name") == "c_user" for cookie in cookies)
                    blocked = "/checkpoint" in page.url or "/login" in page.url
                    if logged_in and not blocked:
                        save_browser_storage(context, channel_id=channel_id)
                        browser.close()
                        print(f"✅ Đã lưu phiên Facebook [{label}]: {state_path}")
                        return facebook_login_status(channel_id)
                    if not context.pages or all(item.is_closed() for item in context.pages):
                        break
                    page.wait_for_timeout(1000)
                try:
                    browser.close()
                except Exception:
                    pass
    except Timeout as exc:
        raise RuntimeError("Một crawler hoặc cửa sổ đăng nhập Facebook của kênh này đang chạy.") from exc
    raise RuntimeError("Chưa phát hiện đăng nhập Facebook hoặc đã hết thời gian chờ.")


def open_facebook_browse(channel_id: str | None = None) -> dict[str, Any]:
    """Mở cửa sổ Facebook theo từng kênh (hoặc Via chung) giữ mở tới khi người dùng tự đóng."""

    from playwright.sync_api import sync_playwright

    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    lock_path = get_session_lock_path(channel_id)
    state_path = get_storage_state_path(channel_id, fallback_to_shared=False)
    save_lock = FileLock(str(lock_path))
    label = sanitize_channel_via_id(channel_id) or "Via Chung"

    def _has_session_cookie(context: Any) -> bool:
        try:
            cookies = context.cookies("https://www.facebook.com/")
        except Exception:
            return False
        return any(cookie.get("name") == "c_user" for cookie in cookies)

    def _save_session(context: Any) -> None:
        try:
            with save_lock.acquire(timeout=5):
                save_browser_storage(context, channel_id=channel_id)
            print(f"✅ Đã lưu phiên Facebook [{label}]: {state_path}")
        except Timeout:
            print("   ⚠️ Lock phiên đang bận — bỏ lượt lưu cookie này.")
        except Exception as exc:
            print(f"   ⚠️ Lưu phiên Facebook lỗi: {exc}")

    print(f"🌐 Mở trình duyệt Facebook cho [{label}] (giữ mở đến khi bạn tự đóng cửa sổ)...")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**chromium_launch_options(headless=False))
        context = browser.new_context(
            **browser_context_options(channel_id, fallback_to_shared=False)
        )
        _attach_fb_cookie_widget(context, channel_id=channel_id)
        page = context.new_page()
        page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
        saved_logged = False
        while True:
            try:
                pages = context.pages
            except Exception:
                break
            if not pages or all(item.is_closed() for item in pages):
                break
            logged_in = _has_session_cookie(context)
            if logged_in and not saved_logged:
                _save_session(context)
                saved_logged = True
            elif not logged_in:
                saved_logged = False
            time.sleep(2)
        if _has_session_cookie(context):
            _save_session(context)
        try:
            browser.close()
        except Exception:
            pass
    return facebook_login_status(channel_id)
