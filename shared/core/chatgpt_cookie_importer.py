"""Bộ nạp Cookie trực tiếp cho ChatGPT Profile (hỗ trợ JSON Cookie-Editor, J2Team, Netscape, Header).

Vì Chromium của Playwright mặc định chặn cài tiện ích từ Chrome Web Store
(``--disable-extensions`` / "Chuyển sang Chrome để cài đặt các tiện ích"), module
này cung cấp:
1. Parser đa định dạng: JSON mảng từ Cookie-Editor / EditThisCookie, JSON object
   từ J2Team Cookies (``{"cookies": [...]}``), định dạng Netscape TSV, hoặc chuỗi
   ``key=value; key2=value2``.
2. Giao diện nút nổi **🍪 Dán Cookie ChatGPT** tiêm trực tiếp vào cửa sổ trình duyệt
   khi mở ``login_chatgpt_interactive`` để người dùng dán cookie ngay trên trang
   mà không cần cài bất kỳ extension nào.
3. Hàm ``import_cookies_to_profile_dir`` để nạp cookie trực tiếp từ Web Hub API.
"""

from __future__ import annotations

import json
import os
from typing import Any


def parse_and_normalize_cookies(
    raw_input: str | list | dict,
    default_domain: str = ".chatgpt.com",
) -> list[dict[str, Any]]:
    """Chuyển đổi chuỗi/JSON cookie bất kỳ thành danh sách chuẩn cho ``context.add_cookies``."""
    items: list[dict[str, Any]] = []

    if isinstance(raw_input, dict):
        if isinstance(raw_input.get("cookies"), list):
            items = list(raw_input["cookies"])
        elif "name" in raw_input and "value" in raw_input:
            items = [raw_input]
    elif isinstance(raw_input, list):
        items = list(raw_input)
    elif isinstance(raw_input, str):
        text = raw_input.strip()
        if not text:
            raise ValueError("Chưa nhập nội dung cookie.")
        if text.startswith("[") or text.startswith("{"):
            parsed = json.loads(text)
            return parse_and_normalize_cookies(parsed, default_domain=default_domain)

        # Kiểm tra định dạng Netscape (các dòng có >= 6 cột phân cách bằng tab)
        lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
        if any("\t" in line and len(line.split("\t")) >= 7 for line in lines):
            for line in lines:
                parts = line.split("\t")
                if len(parts) < 7:
                    continue
                domain, _flag, path, secure_str, expiry_str, name, value = parts[:7]
                try:
                    expires = float(expiry_str)
                except ValueError:
                    expires = -1
                items.append({
                    "name": name.strip(),
                    "value": value.strip(),
                    "domain": domain.strip() or default_domain,
                    "path": path.strip() or "/",
                    "secure": secure_str.strip().upper() == "TRUE",
                    "expirationDate": expires if expires > 0 else None,
                })
        else:
            # Định dạng raw Cookie header: name1=val1; name2=val2
            raw_header = text[7:].strip() if text.lower().startswith("cookie:") else text
            for pair in raw_header.split(";"):
                pair = pair.strip()
                if not pair or "=" not in pair:
                    continue
                k, v = pair.split("=", 1)
                k = k.strip()
                v = v.strip()
                if not k:
                    continue
                items.append({
                    "name": k,
                    "value": v,
                    "domain": default_domain,
                    "path": "/",
                    "secure": True,
                })

    normalized: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        value = str(item.get("value") if item.get("value") is not None else "")
        domain = str(item.get("domain") or default_domain).strip() or default_domain
        path = str(item.get("path") or "/").strip() or "/"

        secure = bool(item.get("secure", True))
        http_only = bool(item.get("httpOnly", False))

        # Chuẩn hóa sameSite theo đúng yêu cầu của Playwright: "Strict" | "Lax" | "None"
        raw_same_site = str(item.get("sameSite") or "").strip().lower()
        if raw_same_site in {"no_restriction", "none"}:
            same_site = "None"
            secure = True
        elif raw_same_site in {"strict"}:
            same_site = "Strict"
        elif raw_same_site in {"lax"}:
            same_site = "Lax"
        else:
            same_site = "Lax"

        # Chuẩn hóa tiền tố __Host- và __Secure- của trình duyệt Chromium:
        # Cookie __Host- bắt buộc dùng url (không được có domain) + path="/" + secure=True
        cookie_entry: dict[str, Any] = {
            "name": name,
            "value": value,
            "httpOnly": http_only,
            "secure": secure or name.startswith("__Secure-") or name.startswith("__Host-"),
            "sameSite": same_site,
        }

        if name.startswith("__Host-") or bool(item.get("hostOnly", False)):
            clean_host = domain.lstrip(".") or "chatgpt.com"
            cookie_entry["url"] = f"https://{clean_host}{path if path.startswith('/') else '/' + path}"
        else:
            cookie_entry["domain"] = domain
            cookie_entry["path"] = path

        raw_exp = item.get("expirationDate") if "expirationDate" in item else item.get("expires")
        if raw_exp is not None and not bool(item.get("session", False)):
            try:
                exp_val = float(raw_exp)
                if exp_val > 0:
                    cookie_entry["expires"] = exp_val
            except (TypeError, ValueError):
                pass

        normalized.append(cookie_entry)

    if not normalized:
        raise ValueError("Không tìm thấy cookie hợp lệ nào trong dữ liệu đã dán.")
    return normalized


_FLOATING_WIDGET_INIT_SCRIPT = r"""
(() => {
    const mountWidget = () => {
        if (document.getElementById('__adsup_cookie_widget')) return;
        const container = document.createElement('div');
        container.id = '__adsup_cookie_widget';
        container.style.cssText = 'position:fixed;top:14px;right:18px;z-index:2147483647;font-family:system-ui,-apple-system,sans-serif;';

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.innerHTML = '🍪 Dán Cookie ChatGPT';
        btn.style.cssText = 'background:linear-gradient(135deg,#10b981,#059669);color:#fff;border:none;border-radius:999px;padding:10px 18px;font-size:14px;font-weight:700;cursor:pointer;box-shadow:0 6px 20px rgba(16,185,129,0.45);display:flex;align-items:center;gap:8px;';

        const modal = document.createElement('div');
        modal.style.cssText = 'display:none;margin-top:10px;width:440px;background:#0f172a;color:#f8fafc;border:1px solid #334155;border-radius:14px;padding:16px;box-shadow:0 20px 45px rgba(0,0,0,0.65);';
        modal.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                <strong style="font-size:15px;color:#34d399;">🍪 Nạp Cookie trực tiếp vào Profile này</strong>
                <button type="button" id="__adsup_cookie_close" style="background:transparent;border:none;color:#94a3b8;font-size:18px;cursor:pointer;">✕</button>
            </div>
            <p style="font-size:12px;color:#cbd5e1;margin:0 0 10px 0;line-height:1.45;">
                Dán trực tiếp JSON xuất từ <b>Cookie-Editor</b>, <b>J2Team Cookies</b>, <b>EditThisCookie</b> hoặc chuỗi <code>name=value; ...</code> vào ô dưới đây (không cần cài extension):
            </p>
            <textarea id="__adsup_cookie_input" rows="8" placeholder='[{"domain": ".chatgpt.com", "name": "__Secure-next-auth.session-token", "value": "..."}]' style="width:100%;box-sizing:border-box;background:#1e293b;color:#e2e8f0;border:1px solid #475569;border-radius:8px;padding:10px;font-family:monospace;font-size:12px;resize:vertical;"></textarea>
            <div id="__adsup_cookie_status" style="font-size:12px;margin-top:8px;min-height:18px;"></div>
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:10px;">
                <button type="button" id="__adsup_cookie_clear" style="background:#334155;color:#e2e8f0;border:none;border-radius:8px;padding:8px 12px;font-size:12px;cursor:pointer;">Xóa trắng</button>
                <button type="button" id="__adsup_cookie_submit" style="background:#10b981;color:#fff;border:none;border-radius:8px;padding:8px 16px;font-size:13px;font-weight:700;cursor:pointer;">✅ Nạp Cookie & Tải lại trang</button>
            </div>
        `;

        container.appendChild(btn);
        container.appendChild(modal);
        (document.body || document.documentElement).appendChild(container);

        btn.addEventListener('click', () => {
            modal.style.display = modal.style.display === 'none' ? 'block' : 'none';
        });
        modal.querySelector('#__adsup_cookie_close').addEventListener('click', () => {
            modal.style.display = 'none';
        });
        modal.querySelector('#__adsup_cookie_clear').addEventListener('click', () => {
            modal.querySelector('#__adsup_cookie_input').value = '';
            modal.querySelector('#__adsup_cookie_status').textContent = '';
        });
        modal.querySelector('#__adsup_cookie_submit').addEventListener('click', async () => {
            const raw = modal.querySelector('#__adsup_cookie_input').value.trim();
            const statusEl = modal.querySelector('#__adsup_cookie_status');
            if (!raw) {
                statusEl.style.color = '#f87171';
                statusEl.textContent = '⚠️ Vui lòng dán nội dung cookie trước khi bấm nạp!';
                return;
            }
            statusEl.style.color = '#38bdf8';
            statusEl.textContent = '⏳ Đang nạp cookie vào trình duyệt...';
            try {
                const res = await window.__adsupImportCookies(raw);
                if (res && res.ok) {
                    statusEl.style.color = '#34d399';
                    statusEl.textContent = `✅ Đã nạp thành công ${res.count} cookie! Đang tải lại ChatGPT...`;
                    setTimeout(() => { window.location.href = 'https://chatgpt.com/'; }, 700);
                } else {
                    statusEl.style.color = '#f87171';
                    statusEl.textContent = '❌ Lỗi: ' + ((res && res.error) || 'Không thể nạp cookie');
                }
            } catch (err) {
                statusEl.style.color = '#f87171';
                statusEl.textContent = '❌ Lỗi: ' + err.message;
            }
        });
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', mountWidget);
    } else {
        mountWidget();
    }
    setInterval(mountWidget, 1500);
})();
"""


def attach_cookie_importer_ui(context) -> None:
    """Gắn nút nổi '🍪 Dán Cookie ChatGPT' trực tiếp vào cửa sổ Chromium đang mở."""

    def _handle_import(_source, raw_cookie_text: str) -> dict[str, Any]:
        try:
            cookies = parse_and_normalize_cookies(raw_cookie_text)
            # Xóa sạch toàn bộ cookie & storage cũ trước khi nạp cookie mới
            try:
                context.clear_cookies()
            except Exception:
                pass
            for page_item in getattr(context, "pages", []) or []:
                try:
                    page_item.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch (_) {} }")
                except Exception:
                    pass
            added = 0
            errors: list[str] = []
            # Nạp từng cookie để một cookie phụ lỗi không làm hỏng các cookie chính
            for c in cookies:
                try:
                    context.add_cookies([c])
                    added += 1
                except Exception as item_err:
                    # Fallback chuyển sang url nếu domain bị từ chối
                    try:
                        fallback_c = dict(c)
                        dom = str(fallback_c.pop("domain", "chatgpt.com")).lstrip(".") or "chatgpt.com"
                        pth = str(fallback_c.pop("path", "/"))
                        fallback_c["url"] = f"https://{dom}{pth if pth.startswith('/') else '/' + pth}"
                        context.add_cookies([fallback_c])
                        added += 1
                    except Exception:
                        errors.append(f"{c.get('name')}: {item_err}")
            if added == 0:
                return {"ok": False, "error": "; ".join(errors[:3]) or "Không nạp được cookie nào."}
            print(f"✅ Đã nạp thành công {added}/{len(cookies)} cookie trực tiếp vào profile ChatGPT!")
            return {"ok": True, "count": added}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    try:
        context.expose_binding("__adsupImportCookies", _handle_import)
    except Exception:
        pass
    try:
        context.add_init_script(_FLOATING_WIDGET_INIT_SCRIPT)
    except Exception:
        pass
    for p in context.pages:
        try:
            p.evaluate(_FLOATING_WIDGET_INIT_SCRIPT)
        except Exception:
            pass


def import_cookies_to_profile_dir(profile_dir: str, raw_cookie_text: str) -> dict[str, Any]:
    """Mở headless persistent context trong tích tắc để ghi cookie thẳng vào đĩa của profile_dir."""
    from playwright.sync_api import sync_playwright

    cookies = parse_and_normalize_cookies(raw_cookie_text)
    os.makedirs(profile_dir, exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            headless=True,
            args=["--no-sandbox", "--no-first-run", "--no-default-browser-check"],
        )
        try:
            # Xóa sạch toàn bộ cookie cũ trong profile trước khi nạp cookie mới
            try:
                context.clear_cookies()
            except Exception:
                pass
            added = 0
            errors: list[str] = []
            for c in cookies:
                try:
                    context.add_cookies([c])
                    added += 1
                except Exception as item_err:
                    try:
                        fallback_c = dict(c)
                        dom = str(fallback_c.pop("domain", "chatgpt.com")).lstrip(".") or "chatgpt.com"
                        pth = str(fallback_c.pop("path", "/"))
                        fallback_c["url"] = f"https://{dom}{pth if pth.startswith('/') else '/' + pth}"
                        context.add_cookies([fallback_c])
                        added += 1
                    except Exception:
                        errors.append(f"{c.get('name')}: {item_err}")
            if added == 0:
                raise ValueError("; ".join(errors[:3]) or "Không nạp được cookie nào.")
            return {"status": "success", "added": added, "total": len(cookies), "profile_dir": profile_dir}
        finally:
            context.close()
