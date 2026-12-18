"""Playwright automation for Google Flow Custom Tool ("AI Product Video Ad Creator") & standard Flow.

Supports 3 Google Flow workflows using the dedicated `assets/google_flow` Chrome profile:
1. `fashion_tryon`  — Custom tool tab "Thời trang / Thử đồ AI":
      upload model photo + garment photo(s) via Flow Media Gallery modal →
      "Ghép Quần Áo Tạo Ảnh Mẫu" → fill motion prompt + duration (8s/16s/24s/32s) + ratio →
      "Tạo Video Thời Trang" → wait & download MP4.
2. `product_ad`     — Custom tool tab "Quảng cáo Sản phẩm" (4-step auto pipeline):
      upload 1–6 product images (+ optional background/model) → optional "AI Phân tích ảnh sản phẩm" →
      fill product fields & video settings → "Tạo Kịch bản & Phân cảnh AI" → Storyboard →
      FFmpeg Merge & Export → download MP4.
3. Generic standard Flow (`custom_project` / `frames_to_video` / `ingredients_to_video`).
"""

from __future__ import annotations

import base64
import os
import re
import time
from typing import Any, Callable

from playwright.sync_api import sync_playwright

AFFILIATE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_FLOW_URL = (
    "https://flow.google.com/project/fd01a4a9-1a97-48bf-a3ff-6ab8762fa4a5"
    "/tool/b33997af-3013-4782-870b-bc269b56f625"
)

_PROMPT_INPUT_SELECTORS = (
    'div[role="textbox"][contenteditable="true"]',
    'textarea[placeholder*="prompt" i]',
    'textarea[placeholder*="mô tả" i]',
    'textarea[placeholder*="người mẫu" i]',
    'textarea[placeholder*="describe" i]',
    "textarea",
    'div[contenteditable="true"]',
)

_ADD_MEDIA_BUTTON_SELECTORS = (
    "button:has(i:text-is('add_2'))",
    "button:has(i:text-is('add'))",
    "button:has(i:text-is('add_photo_alternate'))",
    "button:has(i:text-is('upload'))",
    'button[aria-label*="Add" i]',
    'button[aria-label*="Upload" i]',
    'button[aria-label*="Thêm" i]',
    'button[aria-label*="Tải ảnh" i]',
    'button:has-text("Upload")',
    'button:has-text("Tải lên")',
)

_SUBMIT_BUTTON_SELECTORS = (
    "button:has(i:text-is('arrow_forward'))",
    "button:has(i:text-is('send'))",
    "button:has(i:text-is('auto_awesome'))",
    'button[aria-label*="Create" i]',
    'button[aria-label*="Generate" i]',
    'button[aria-label*="Submit" i]',
    'button[aria-label*="Tạo" i]',
    'button:has-text("Generate")',
    'button:has-text("Create")',
    'button:has-text("Tạo video")',
    'button:has-text("Tạo")',
    'button[type="submit"]',
)

_DOWNLOAD_BUTTON_SELECTORS = (
    "a[download]",
    "button:has-text('Tải MP4')",
    "button:has-text('Tải video')",
    "button:has-text('Tải xuống')",
    "a:has-text('Tải MP4')",
    "a:has-text('Tải video')",
    "a:has-text('Tải xuống')",
    "button:has(i:text-is('download'))",
    "button:has(i:text-is('file_download'))",
    'button[aria-label*="Download" i]',
    'button[aria-label*="Tải xuống" i]',
    'button:has-text("Download")',
)

_CROP_CONFIRM_SELECTORS = (
    'button:has-text("Crop and Save")',
    'button:has-text("Save")',
    'button:has-text("Cắt và lưu")',
    'button:has-text("Lưu")',
    'button:has-text("Apply")',
)


def _is_custom_project_url(url: str) -> bool:
    clean = str(url or "").strip().lower()
    if not clean:
        return False
    stripped = clean.split("?")[0].rstrip("/")
    if stripped.endswith("/tools/flow") or stripped.endswith("/tools/nano-banana") or stripped == "https://flow.google.com":
        return False
    return True


def _launch_flow_context(playwright, user_data_dir: str, browser_engine: str = "firefox", zoom: float = 1.0):
    os.makedirs(user_data_dir, exist_ok=True)
    engine = "chrome" if str(browser_engine or "").strip().lower() == "chrome" else "firefox"

    if engine == "firefox":
        launch_kwargs = dict(
            user_data_dir=user_data_dir,
            headless=False,
            viewport={"width": 1440, "height": 940},
            accept_downloads=True,
            handle_sigint=False,
        )
        last_err: Exception | None = None
        for attempt in range(2):
            try:
                return playwright.firefox.launch_persistent_context(**launch_kwargs)
            except Exception as exc:
                last_err = exc
                if attempt == 0:
                    for lock_name in ("parent.lock", ".parentlock", "lock"):
                        lock_path = os.path.join(user_data_dir, lock_name)
                        if os.path.exists(lock_path) or os.path.islink(lock_path):
                            try:
                                os.unlink(lock_path)
                            except OSError:
                                pass
        raise RuntimeError(
            f"Không thể mở trình duyệt Firefox Google Flow (profile có thể đang bị khóa bởi cửa sổ Firefox khác): {last_err}"
        )

    safe_zoom = float(zoom or 1.0)
    if not (0.25 <= safe_zoom <= 3.0):
        safe_zoom = 1.0
    is_zoomed = abs(safe_zoom - 1.0) > 1e-3

    browser_args = [
        "--disable-blink-features=AutomationControlled",
        "--profile-directory=Default",
        "--password-store=basic",
        "--use-mock-keychain",
    ]
    launch_kwargs: dict[str, Any] = dict(
        user_data_dir=user_data_dir,
        headless=False,
        args=browser_args,
        accept_downloads=True,
        handle_sigint=False,
    )
    if is_zoomed:
        win_w = max(800, int(round(1440 / safe_zoom)))
        win_h = max(600, int(round(940 / safe_zoom)))
        browser_args.extend([
            f"--force-device-scale-factor={safe_zoom:g}",
            f"--window-size={win_w},{win_h}",
        ])
        launch_kwargs["no_viewport"] = True
    else:
        launch_kwargs["viewport"] = {"width": 1440, "height": 940}

    last_err = None
    for attempt in range(2):
        for channel in ("chrome", None):
            try:
                kw = dict(launch_kwargs)
                if channel:
                    kw["channel"] = channel
                return playwright.chromium.launch_persistent_context(**kw)
            except Exception as exc:
                last_err = exc
                err_low = str(exc).lower()
                if "opening in existing browser session" in err_low or "mở trong phiên trình duyệt hiện tại" in err_low:
                    raise RuntimeError(
                        "Profile Chrome Google Flow đang được mở ở một cửa sổ Chrome khác — hãy đóng cửa sổ Chrome Google Flow đó rồi chạy lại."
                    ) from exc
                if attempt == 0:
                    lock_path = os.path.join(user_data_dir, "SingletonLock")
                    if os.path.exists(lock_path):
                        try:
                            os.remove(lock_path)
                        except OSError:
                            pass
    raise RuntimeError(
        f"Không thể mở trình duyệt Chrome Google Flow (profile có thể đang bị khóa bởi cửa sổ Chrome khác): {last_err}"
    )


def _find_visible_locator(scope, selectors: tuple[str, ...], *, pick_last: bool = False):
    for sel in selectors:
        try:
            loc = scope.locator(sel)
            count = loc.count()
            if count == 0:
                continue
            indices = range(count - 1, -1, -1) if pick_last else range(count)
            for idx in indices:
                item = loc.nth(idx)
                try:
                    if item.is_visible():
                        return item
                except Exception:
                    continue
        except Exception:
            continue
    return None


def _collect_dom_video_urls(scope) -> list[str]:
    try:
        urls = scope.evaluate(
            """() => {
                const out = [];
                document.querySelectorAll('video').forEach(v => {
                    if (v.currentSrc) out.push(v.currentSrc);
                    if (v.src) out.push(v.src);
                    v.querySelectorAll('source').forEach(s => { if (s.src) out.push(s.src); });
                });
                document.querySelectorAll('a[download], a[href^="blob:"]').forEach(a => {
                    if (a.href) out.push(a.href);
                });
                return [...new Set(out.filter(u => u && (u.startsWith('http') || u.startsWith('blob:') || u.startsWith('data:video'))))];
            }"""
        )
        return list(urls or [])
    except Exception:
        return []


def _download_video_via_fetch(scope, video_url: str, save_path: str) -> bool:
    try:
        vid_b64 = scope.evaluate(
            """async (url) => {
                const r = await fetch(url);
                if (!r.ok) return null;
                const b = await r.blob();
                if (!b || b.size < 10000) return null;
                return new Promise((resolve) => {
                    const rd = new FileReader();
                    rd.onloadend = () => {
                        const res = typeof rd.result === 'string' ? rd.result : '';
                        resolve(res.includes(',') ? res.split(',')[1] : null);
                    };
                    rd.readAsDataURL(b);
                });
            }""",
            video_url,
        )
        if not vid_b64:
            return False
        raw = base64.b64decode(vid_b64)
        if len(raw) < 10000:
            return False
        with open(save_path, "wb") as f:
            f.write(raw)
        return True
    except Exception:
        return False


def _download_via_button(page, scope, save_path: str) -> bool:
    dl_btn = _find_visible_locator(scope, _DOWNLOAD_BUTTON_SELECTORS, pick_last=True)
    if dl_btn is None:
        return False
    try:
        with page.expect_download(timeout=30000) as dl_info:
            dl_btn.click(timeout=5000)
        dl_info.value.save_as(save_path)
        return os.path.exists(save_path) and os.path.getsize(save_path) > 10000
    except Exception:
        for quality_txt in ("Original size", "1080p", "720p", "MP4", "Tải MP4", "Download"):
            try:
                opt = scope.locator(
                    f"[role='menuitem']:has-text('{quality_txt}'), button:has-text('{quality_txt}')"
                ).last
                if opt.is_visible(timeout=1500):
                    with page.expect_download(timeout=30000) as dl_info:
                        opt.click(timeout=4000)
                    dl_info.value.save_as(save_path)
                    if os.path.exists(save_path) and os.path.getsize(save_path) > 10000:
                        return True
            except Exception:
                continue
    return False


# =========================================================================
# Custom Tool ("AI Product Video Ad Creator") Helpers
# =========================================================================

def _open_custom_tool_iframe(
    page,
    target_url: str,
    log_progress: Callable[[str, str], None],
    *,
    already_loaded: bool = False,
):
    """Navigate to shared/project tool URL, resolve project picker if needed, and return tool iframe."""
    if not already_loaded:
        page.goto(target_url, timeout=60000, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)

        if "accounts.google.com" in page.url.lower():
            raise RuntimeError(
                "Chưa đăng nhập Google Flow! Hãy vào tab 'Quản Lý Chrome' → mở Chrome Google Flow để đăng nhập trước."
            )

        # If user pasted /shared/tool/..., auto-click "Dùng thử trong một dự án" -> select first project -> "Mở"
        for try_txt in ("Dùng thử trong một dự án", "Try in a project", "Mở trong dự án"):
            try:
                btn_try = page.locator(f"button:has-text('{try_txt}')").first
                if btn_try.is_visible(timeout=2000):
                    log_progress("MỞ DỰ ÁN FLOW", f"Bấm '{try_txt}' và chọn dự án gần nhất...")
                    btn_try.click(timeout=5000)
                    page.wait_for_timeout(2000)

                    dialog = page.locator("[role='dialog']").last
                    proj_btns = dialog.locator("button")
                    for idx in range(proj_btns.count()):
                        txt = (proj_btns.nth(idx).inner_text() or "").strip()
                        if txt and txt not in {"close", "Huỷ", "Hủy", "Mở", "Cancel", "Open"} and "Quay lại" not in txt:
                            proj_btns.nth(idx).click(timeout=4000)
                            page.wait_for_timeout(800)
                            break

                    open_btn = dialog.locator("button:has-text('Mở'), button:has-text('Open')").last
                    open_btn.click(timeout=5000)
                    page.wait_for_timeout(5000)
                    break
            except Exception:
                continue

    # Locate the sandboxed blob iframe containing "AI Product Video Ad Creator"
    # Auto-reload the page up to 3 times if Flow renders a blank/stalled screen.
    tool_frame = None
    for reload_try in range(4):
        if reload_try > 0:
            log_progress(
                "TẢI LẠI TRANG FLOW",
                f"Chưa thấy giao diện tool (lần {reload_try + 1}/4) — đang tải lại trang (F5)...",
            )
            try:
                page.reload(timeout=25000, wait_until="domcontentloaded")
            except Exception:
                try:
                    page.goto(target_url, timeout=25000, wait_until="domcontentloaded")
                except Exception:
                    pass
            page.wait_for_timeout(3000)
        for _ in range(12):
            for frame in page.frames:
                try:
                    if (
                        frame.locator(
                            "button:has-text('Bắt đầu sản xuất Video Quảng cáo'), "
                            "button:has-text('Thời trang / Thử đồ AI'), "
                            "button:has-text('Quảng cáo Sản phẩm')"
                        ).count()
                        > 0
                    ):
                        tool_frame = frame
                        break
                except Exception:
                    continue
            if tool_frame is not None:
                break
            page.wait_for_timeout(1500)
        if tool_frame is not None:
            break

    if tool_frame is None:
        raise RuntimeError(
            "Không tìm thấy giao diện công cụ AI Product Video Ad Creator sau 4 lần tải lại trang. "
            "Hãy kiểm tra lại Link Tool và trạng thái đăng nhập Chrome Google Flow."
        )

    # Step 2: Click welcome button "Bắt đầu sản xuất Video Quảng cáo" inside tool iframe if shown
    try:
        intro_btn = tool_frame.locator("button:has-text('Bắt đầu sản xuất Video Quảng cáo')").first
        if intro_btn.is_visible(timeout=2500):
            log_progress("BƯỚC 2 — VÀO DỰ ÁN", "Bấm 'Bắt đầu sản xuất Video Quảng cáo'...")
            intro_btn.click(timeout=5000)
            page.wait_for_timeout(1500)
    except Exception:
        pass

    return tool_frame


def _snapshot_first_gallery_asset(page) -> tuple[str, str]:
    """Read (title, img_src) of the first option in Flow's virtual-scroll Media Gallery."""
    try:
        res = page.evaluate(
            """() => {
                const vp = document.querySelector('cdk-virtual-scroll-viewport[aria-label="Danh sách thành phần"], cdk-virtual-scroll-viewport.asset-list-viewport');
                if (!vp) return ['', ''];
                const firstBtn = vp.querySelector('button[role="option"].asset-item, button.asset-item');
                if (!firstBtn) return ['', ''];
                const title = (firstBtn.querySelector('.asset-title')?.textContent || firstBtn.textContent || '').trim();
                const src = firstBtn.querySelector('img.asset-thumbnail-image, img')?.getAttribute('src') || '';
                return [title, src];
            }"""
        )
        return (str(res[0] or ""), str(res[1] or ""))
    except Exception:
        return ("", "")


def _upload_via_flow_media_gallery(
    page,
    trigger_locator,
    image_path: str,
    log_progress: Callable[[str, str], None],
    label: str = "ảnh",
) -> None:
    """Exact Steps 4-6: click slot -> upload via sidebar-upload-btn -> double-click 1st asset item."""
    abs_path = os.path.abspath(image_path)
    if not os.path.isfile(abs_path):
        raise RuntimeError(f"Không tìm thấy file {label}: {image_path}")
    fname = os.path.basename(abs_path)
    stem = os.path.splitext(fname)[0]
    log_progress("TẢI ẢNH LÊN FLOW", f"Đang tải {label}: {fname}")

    trigger_locator.scroll_into_view_if_needed(timeout=4000)
    trigger_locator.click(timeout=6000)
    page.wait_for_timeout(1200)

    # Exact upload button: button.sidebar-upload-btn ("Tải nội dung nghe nhìn lên")
    upload_btn = page.locator(
        "button.sidebar-upload-btn, "
        "button:has-text('Tải nội dung nghe nhìn lên'), "
        "button:has-text('Upload media')"
    ).last
    upload_btn.wait_for(state="visible", timeout=15000)

    # Snapshot top item BEFORE uploading so we detect when the newly uploaded image lands at position #1
    before_title, before_src = _snapshot_first_gallery_asset(page)

    with page.expect_file_chooser(timeout=15000) as fc_info:
        upload_btn.click(timeout=5000)
    fc_info.value.set_files(abs_path)

    # Wait up to 45s for the newly uploaded image to appear at the top of Danh sách thành phần
    log_progress("CHỜ UPLOAD FLOW", f"Đang chờ Google Flow nhận {label} ({fname})...")
    uploaded_ready = False
    for sec in range(45):
        cur_title, cur_src = _snapshot_first_gallery_asset(page)
        if cur_src and (
            not before_src
            or cur_src != before_src
            or (cur_title and cur_title != before_title)
        ):
            uploaded_ready = True
            break
        if sec >= 8 and cur_src and (
            fname.lower() in cur_title.lower()
            or (len(stem) >= 4 and stem[:12].lower() in cur_title.lower())
        ):
            uploaded_ready = True
            break
        page.wait_for_timeout(1000)

    if not uploaded_ready:
        page.wait_for_timeout(2000)
    else:
        page.wait_for_timeout(900)

    # Exact Step 5 rule: select the FIRST item in Danh sách thành phần by clicking TWICE
    # (handles both 2 sequential clicks and native Angular dblclick)
    viewport = page.locator(
        "cdk-virtual-scroll-viewport[aria-label='Danh sách thành phần'], "
        "cdk-virtual-scroll-viewport.asset-list-viewport"
    ).last
    first_item = viewport.locator("button[role='option'].asset-item, button.asset-item").first
    first_item.wait_for(state="visible", timeout=15000)

    first_item.click(timeout=5000)
    page.wait_for_timeout(250)
    if viewport.is_visible():
        try:
            first_item.click(timeout=5000)
            page.wait_for_timeout(450)
        except Exception:
            pass

    if viewport.is_visible():
        try:
            first_item.dblclick(timeout=5000)
            page.wait_for_timeout(500)
        except Exception:
            pass

    # Fallback: if modal still stayed open, click confirm button or press Enter
    if viewport.is_visible():
        try:
            confirm_btn = page.locator(
                "button:has-text('Thêm nội dung nghe nhìn'), button:has-text('Add media')"
            ).last
            if confirm_btn.is_visible(timeout=1500):
                confirm_btn.click(timeout=5000)
                page.wait_for_timeout(800)
            else:
                first_item.press("Enter")
                page.wait_for_timeout(600)
        except Exception:
            pass

    # Wait briefly for popup to close cleanly before next upload
    for _ in range(10):
        if not viewport.is_visible():
            break
        page.wait_for_timeout(300)
    page.wait_for_timeout(600)


def _set_checkbox_by_label(scope, label_keywords: tuple[str, ...], desired: bool) -> bool:
    """Find a checkbox/switch associated with any Vietnamese/English keyword and set its checked state."""
    try:
        return bool(
            scope.evaluate(
                """({ keywords, desired }) => {
                    const norm = (s) => (s || '').toLowerCase();
                    const candidates = [...document.querySelectorAll('label, div, span')].filter(el => {
                        const txt = norm(el.innerText);
                        return txt.length > 0 && txt.length < 120 && keywords.some(k => txt.includes(k));
                    });
                    for (const el of candidates) {
                        const cb = el.querySelector('input[type="checkbox"], [role="switch"], [role="checkbox"]')
                            || el.parentElement?.querySelector('input[type="checkbox"], [role="switch"], [role="checkbox"]');
                        if (!cb) continue;
                        const current = cb.tagName === 'INPUT' ? !!cb.checked : cb.getAttribute('aria-checked') === 'true';
                        if (current !== desired) cb.click();
                        return true;
                    }
                    return false;
                }""",
                {"keywords": [k.lower() for k in label_keywords], "desired": bool(desired)},
            )
        )
    except Exception:
        return False


def _get_merged_tryon_img_info(tool_frame) -> tuple[str, bool]:
    """Return (src, is_fully_loaded) for <img alt='Ảnh ghép trang phục'> if present."""
    try:
        res = tool_frame.evaluate(
            """() => {
                const img = document.querySelector('img[alt="Ảnh ghép trang phục"]');
                if (!img) return ['', false];
                const src = (img.getAttribute('src') || img.src || '').trim();
                const loaded = Boolean(src && img.complete && img.naturalWidth > 100 && img.naturalHeight > 100);
                return [src, loaded];
            }"""
        )
        return (str(res[0] or "").strip(), bool(res[1]))
    except Exception:
        return ("", False)


def _get_merged_tryon_img_src(tool_frame) -> str:
    """Return src of the exact merged try-on image (<img alt='Ảnh ghép trang phục'>) if present."""
    src, _ = _get_merged_tryon_img_info(tool_frame)
    return src


def _capture_merged_tryon_image(page, tool_frame, save_path: str) -> bool:
    """Download the generated try-on image (<img alt='Ảnh ghép trang phục'>) cleanly without iframe CORS failure."""
    for attempt in range(3):
        try:
            img_url, img_loaded = _get_merged_tryon_img_info(tool_frame)
            if not img_url:
                img_url = str(
                    tool_frame.evaluate(
                        """() => {
                            const imgs = [...document.querySelectorAll('img')].filter(im => {
                                const r = im.getBoundingClientRect();
                                return r.width > 120 && r.height > 150 && (im.src.startsWith('http') || im.src.startsWith('blob:') || im.src.startsWith('data:image'));
                            });
                            const rightImgs = imgs.filter(im => im.getBoundingClientRect().left > window.innerWidth * 0.42);
                            const pick = rightImgs.length ? rightImgs[0] : imgs[imgs.length - 1];
                            return pick ? pick.src : '';
                        }"""
                    )
                    or ""
                ).strip()
            if not img_url:
                time.sleep(2)
                continue

            # Layer 1: inline data URI
            if img_url.startswith("data:image"):
                raw = base64.b64decode(img_url.split(",", 1)[1])
                if len(raw) > 2000:
                    with open(save_path, "wb") as f:
                        f.write(raw)
                    return True

            # Layer 2: Playwright APIRequestContext (immune to sandboxed blob-iframe CORS!)
            if img_url.startswith("http://") or img_url.startswith("https://"):
                try:
                    resp = page.context.request.get(img_url, timeout=30000)
                    if resp.ok:
                        raw = resp.body()
                        if raw and len(raw) > 2000:
                            with open(save_path, "wb") as f:
                                f.write(raw)
                            return True
                except Exception:
                    pass

            # Layer 3: Browser fetch (for blob: URLs or same-origin URLs)
            for scope in (page, tool_frame):
                try:
                    img_b64 = scope.evaluate(
                        """async (url) => {
                            const r = await fetch(url);
                            if (!r.ok) return null;
                            const b = await r.blob();
                            return new Promise(res => {
                                const rd = new FileReader();
                                rd.onloadend = () => res(typeof rd.result === 'string' && rd.result.includes(',') ? rd.result.split(',')[1] : null);
                                rd.readAsDataURL(b);
                            });
                        }""",
                        img_url,
                    )
                    if img_b64:
                        raw = base64.b64decode(img_b64)
                        if len(raw) > 2000:
                            with open(save_path, "wb") as f:
                                f.write(raw)
                            return True
                except Exception:
                    continue

            # Layer 4: Direct element screenshot once image is rendered
            try:
                img_loc = tool_frame.locator('img[alt="Ảnh ghép trang phục"]').first
                if img_loc.count() > 0 and img_loc.is_visible() and (img_loaded or attempt >= 1):
                    img_loc.screenshot(path=save_path, timeout=15000)
                    if os.path.exists(save_path) and os.path.getsize(save_path) > 2000:
                        return True
            except Exception:
                pass
        except Exception:
            pass
        time.sleep(2)
    return False


def _run_fashion_tryon_workflow(
    page,
    tool_frame,
    *,
    target_url: str,
    image_src: str,
    garment_images: list[str],
    prompt_text: str,
    age_group: str,
    duration: str,
    aspect_ratio: str,
    fashion_only_image: bool,
    save_path: str,
    active_session: "FlowBrowserSession",
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> list[str]:
    """Execute tab 'Thời trang / Thử đồ AI' end-to-end and download the final MP4."""
    log_progress("CHẾ ĐỘ THỜI TRANG", "Chuyển sang tab 'Thời trang / Thử đồ AI'...")
    tool_frame.locator("button:has-text('Thời trang / Thử đồ AI')").first.click(timeout=6000)
    page.wait_for_timeout(1200)

    # 1. Select age group (Người lớn / Trẻ em / Người già)
    clean_age = age_group if age_group in {"Người lớn", "Trẻ em", "Người già"} else "Người lớn"
    try:
        tool_frame.locator(f"button:has-text('{clean_age}')").first.click(timeout=4000)
        page.wait_for_timeout(400)
    except Exception:
        pass

    # 2. Step 4: Upload Model photo ("Chọn ảnh mẫu" dropzone, or fallback "+ Chọn ảnh" / "Đổi ảnh")
    check_abort()
    if not image_src or not os.path.isfile(image_src):
        raise RuntimeError("Chế độ Thời trang / Thử đồ AI cần ít nhất 1 Ảnh người mẫu.")
    model_trigger = tool_frame.locator(
        "div:has(> span:text-is('Chọn ảnh mẫu')), "
        "button:has-text('Đổi ảnh'), "
        "button:has-text('+ Chọn ảnh')"
    ).first
    _upload_via_flow_media_gallery(page, model_trigger, image_src, log_progress, label="Ảnh người mẫu")

    # 3. Step 6: Clear leftover garments from persisted Flow session (if any), then upload Garment photo(s)
    valid_garments = [g for g in garment_images if g and os.path.isfile(g)]
    if not valid_garments:
        raise RuntimeError(
            "Chế độ Thời trang / Thử đồ AI cần chọn ít nhất 1 Ảnh quần áo!"
        )
    try:
        garment_card = tool_frame.locator("div:has(> div > span:has-text('Ảnh quần áo'))").first
        for _ in range(8):
            rem_btn = garment_card.locator("button:has(svg.lucide-x), button:has(svg.lucide-trash-2)").first
            if rem_btn.count() > 0 and rem_btn.is_visible():
                rem_btn.click(timeout=2000)
                page.wait_for_timeout(250)
            else:
                break
    except Exception:
        pass

    for g_idx, g_path in enumerate(valid_garments, start=1):
        check_abort()
        if g_idx == 1:
            garment_trigger = tool_frame.locator(
                "div:has(> span:text-is('Chọn ảnh quần áo')), "
                "button:has-text('+ Thêm đồ'), "
                "button:has-text('Thêm đồ')"
            ).first
        else:
            garment_trigger = tool_frame.locator(
                "button:has-text('+ Thêm đồ'), button:has-text('Thêm đồ')"
            ).first
        _upload_via_flow_media_gallery(
            page,
            garment_trigger,
            g_path,
            log_progress,
            label=f"Ảnh quần áo #{g_idx}",
        )

    def _hold_seconds(seconds: int, stage: str, msg: str) -> None:
        log_progress(stage, msg)
        for _ in range(seconds):
            check_abort()
            time.sleep(1)

    # Confirm images were accepted & persisted by Flow before restarting Chrome
    check_abort()
    pre_merge_btn = tool_frame.locator("button:has-text('Ghép Quần Áo Tạo Ảnh Mẫu')").first
    pre_merge_btn.wait_for(state="visible", timeout=10000)
    for _ in range(15):
        if not pre_merge_btn.is_disabled():
            break
        page.wait_for_timeout(500)
    page.wait_for_timeout(2000)

    b_label = "Firefox" if getattr(active_session, "browser_engine", "firefox") == "firefox" else "Chrome"
    # Close browser -> hold 2s -> reopen browser into the same Flow project (Flow persists uploaded images)
    log_progress(f"TẮT {b_label.upper()} SAU UPLOAD", f"Upload ảnh thành công — đóng {b_label} và chờ 2s để mở lại...")
    active_session.close()
    _hold_seconds(2, f"CHỜ 2S — MỞ LẠI {b_label.upper()}", f"Đang chờ 2s trước khi mở lại {b_label} Google Flow...")

    page = active_session.ensure_open()
    check_abort()
    tool_frame = _open_custom_tool_iframe(page, target_url, log_progress, already_loaded=False)
    active_session.loaded_url = target_url

    log_progress("MỞ LẠI TAB THỜI TRANG", "Đã vào lại dự án — mở tab 'Thời trang / Thử đồ AI'...")
    tool_frame.locator("button:has-text('Thời trang / Thử đồ AI')").first.click(timeout=6000)
    page.wait_for_timeout(1500)
    try:
        tool_frame.locator(f"button:has-text('{clean_age}')").first.click(timeout=4000)
        page.wait_for_timeout(400)
    except Exception:
        pass

    # 4. Step 7-8: Hold 10s after reopening, then click "Ghép Quần Áo Tạo Ảnh Mẫu"
    check_abort()
    prev_merged_src = _get_merged_tryon_img_src(tool_frame)
    merge_btn = tool_frame.locator("button:has-text('Ghép Quần Áo Tạo Ảnh Mẫu')").first
    merge_btn.wait_for(state="visible", timeout=15000)
    for _ in range(30):
        if not merge_btn.is_disabled():
            break
        page.wait_for_timeout(500)
    if merge_btn.is_disabled():
        raise RuntimeError("Nút 'Ghép Quần Áo Tạo Ảnh Mẫu' vẫn bị khóa sau khi mở lại Chrome (ảnh chưa được Flow lưu).")

    _hold_seconds(10, "CHỜ 10S — TRƯỚC GHÉP ẢNH", "Đã mở lại dự án với ảnh đã lưu — chờ 10s trước khi bấm Ghép Quần Áo Tạo Ảnh Mẫu...")
    log_progress("BƯỚC 7 — GHÉP ẢNH", "Đang chạy 'Ghép Quần Áo Tạo Ảnh Mẫu' trên Google Flow...")
    merge_btn.click(timeout=6000)

    create_vid_btn = tool_frame.locator("button:has-text('Tạo Video Thời Trang')").first
    start_merge = time.time()
    last_merge_log = start_merge
    merge_ready = False
    saw_merging = False

    def _is_merge_busy() -> bool:
        try:
            if tool_frame.locator("svg.animate-spin").count() > 0:
                return True
            if tool_frame.locator("text=/Đang ghép|Đang tạo ảnh|Đang xử lý/i").count() > 0:
                return True
            if merge_btn.count() > 0 and merge_btn.is_disabled(timeout=1000):
                return True
        except Exception:
            pass
        return False

    # Wait briefly for merging spinner to kick in so we never mistake the previous image for the new one
    for _ in range(10):
        check_abort()
        cur_src_init, _ = _get_merged_tryon_img_info(tool_frame)
        if _is_merge_busy() or (cur_src_init and cur_src_init != prev_merged_src):
            saw_merging = True
            break
        page.wait_for_timeout(1000)

    # Wait up to 240s (4m; minimum 120s / 2 phút before ever allowing same-src fallback)
    while (time.time() - start_merge) < 240:
        check_abort()
        elapsed = int(time.time() - start_merge)
        cur_merged_src, img_loaded = _get_merged_tryon_img_info(tool_frame)
        is_merging = _is_merge_busy()
        if is_merging:
            saw_merging = True

        vid_btn_ready = False
        try:
            vid_btn_ready = (
                create_vid_btn.count() > 0
                and create_vid_btn.is_visible()
                and not create_vid_btn.is_disabled(timeout=1000)
            )
        except Exception:
            vid_btn_ready = False

        # Confirmed ONLY when <img alt="Ảnh ghép trang phục"> has a NEW src AND pixels finished loading AND merge finished!
        if cur_merged_src and cur_merged_src != prev_merged_src and img_loaded and not is_merging and vid_btn_ready:
            page.wait_for_timeout(2500)
            merge_ready = True
            break
        # Fallback if Flow somehow reused identical URL string: wait at least full 120s (2 phút) first!
        if elapsed >= 120 and cur_merged_src and img_loaded and not is_merging and vid_btn_ready:
            page.wait_for_timeout(2500)
            merge_ready = True
            break

        if (time.time() - last_merge_log) >= 12:
            last_merge_log = time.time()
            mins, secs = divmod(elapsed, 60)
            log_progress(
                "BƯỚC 8 — CHỜ ẢNH GHÉP",
                f"Đang chờ ảnh ghép trang phục xuất xong ({mins}p{secs:02d}s / tối đa 2–4 phút)...",
            )
        time.sleep(3)

    if not merge_ready:
        raise RuntimeError("Quá thời gian chờ 'Ghép Quần Áo Tạo Ảnh Mẫu' (240s).")

    if fashion_only_image:
        # Save the merged try-on image locally (via Playwright APIRequestContext — no CORS error!)
        merged_img_path = re.sub(r"\.mp4$", "_AnhGhep.png", save_path, flags=re.IGNORECASE)
        if merged_img_path == save_path:
            merged_img_path = save_path + "_AnhGhep.png"
        img_saved = _capture_merged_tryon_image(page, tool_frame, merged_img_path)
        if not img_saved:
            raise RuntimeError("Ghép ảnh xong nhưng không lưu được file Ảnh ghép.")
        log_progress("HOÀN TẤT ẢNH GHÉP", f"Đã lưu ảnh ghép: {os.path.basename(merged_img_path)}")
        return [merged_img_path]

    log_progress("BƯỚC 8 — ẢNH GHÉP XONG", "Đã có ảnh ghép! Đang nhập Prompt chuyển động & chọn thời lượng/tỷ lệ...")

    # 5. Fill Motion Prompt textarea (exact placeholder: "VD: Người mẫu bước đi catwalk...")
    check_abort()
    prompt_box = tool_frame.locator(
        "textarea[placeholder*='catwalk'], textarea[placeholder*='Người mẫu'], textarea"
    ).first
    prompt_box.wait_for(state="visible", timeout=10000)
    prompt_box.click(timeout=3000)
    prompt_box.fill(prompt_text)
    page.wait_for_timeout(500)

    # 6. Select Duration (8s / 16s / 24s / 32s) & Aspect Ratio (9:16 / 16:9)
    clean_dur = duration if duration in {"8s", "16s", "24s", "32s"} else "8s"
    clean_ratio = aspect_ratio if aspect_ratio in {"9:16", "16:9"} else "9:16"
    dur_btn = tool_frame.locator(f"button:text-is('{clean_dur}')").first
    dur_btn.wait_for(state="visible", timeout=5000)
    dur_btn.click(timeout=4000)
    page.wait_for_timeout(350)

    ratio_btn = tool_frame.locator(f"button:text-is('{clean_ratio}')").first
    ratio_btn.wait_for(state="visible", timeout=5000)
    ratio_btn.click(timeout=4000)
    page.wait_for_timeout(350)

    # 7. Step 9: Verify merged image is ready + all video options selected, hold 10s, then click "Tạo Video Thời Trang"
    if not _get_merged_tryon_img_src(tool_frame):
        raise RuntimeError("Chưa thấy ảnh ghép trang phục hiển thị — dừng trước khi bấm Tạo Video.")

    create_vid_btn = tool_frame.locator("button:has-text('Tạo Video Thời Trang')").first
    create_vid_btn.scroll_into_view_if_needed(timeout=4000)
    for _ in range(15):
        if not create_vid_btn.is_disabled():
            break
        page.wait_for_timeout(400)
    if create_vid_btn.is_disabled():
        raise RuntimeError("Nút 'Tạo Video Thời Trang' vẫn bị khóa trước khi bấm.")

    _hold_seconds(
        10,
        "CHỜ 10S — TRƯỚC TẠO VIDEO",
        f"Ảnh ghép đã xong & đã chọn đủ thông số ({clean_dur}, {clean_ratio}) — chờ 10s trước khi bấm Tạo Video...",
    )

    urls_before = (
        set(active_session.captured_video_urls)
        | set(_collect_dom_video_urls(tool_frame))
        | set(_collect_dom_video_urls(page))
    )
    had_dl_before = tool_frame.locator("button:has-text('Tải MP4')").count() > 0
    active_session.is_prompt_sent = True

    create_vid_btn.click(timeout=6000)
    log_progress(
        "BƯỚC 9-10 — ĐANG TẠO VIDEO",
        f"Đã bấm Tạo Video Thời Trang ({clean_dur}, {clean_ratio}) — có thể mất ~3–6 phút...",
    )

    # Wait briefly for loading indicator ("Đang tải video kết quả...") to start so we never grab stale video
    def _is_render_busy() -> bool:
        try:
            if tool_frame.locator("text=Đang tải video kết quả").count() > 0:
                return True
            if tool_frame.locator("svg.animate-spin").count() > 0:
                return True
            if tool_frame.locator("text=/Đang tạo|Đang ghép|Đang mở rộng|Đang xử lý/i").count() > 0:
                return True
            if create_vid_btn.count() > 0 and create_vid_btn.is_disabled(timeout=1000):
                return True
        except Exception:
            pass
        return False

    saw_loading = False
    for _ in range(12):
        if _is_render_busy():
            saw_loading = True
            break
        page.wait_for_timeout(1000)

    # 8. Step 10: Wait for video completion (up to 10m for 8s/16s, 15m for 24s/32s)
    start_vid = time.time()
    last_log_ts = start_vid
    max_wait = 900 if clean_dur in {"24s", "32s"} else 600
    found_url: str | None = None
    found_mp4_btn = False

    while (time.time() - start_vid) < max_wait:
        check_abort()
        elapsed = int(time.time() - start_vid)

        is_still_loading = _is_render_busy()
        if is_still_loading:
            saw_loading = True

        new_iframe_urls = [u for u in _collect_dom_video_urls(tool_frame) if u not in urls_before]
        mp4_btn_loc = tool_frame.locator("button:has-text('Tải MP4')").last
        mp4_btn_vis = False
        try:
            mp4_btn_vis = mp4_btn_loc.count() > 0 and mp4_btn_loc.is_visible()
        except Exception:
            mp4_btn_vis = False

        # Ready when NOT loading AND (new video URL appeared OR fresh 'Tải MP4' button appeared after loading)
        if not is_still_loading:
            if new_iframe_urls and mp4_btn_vis:
                found_url = new_iframe_urls[-1]
                found_mp4_btn = True
                page.wait_for_timeout(1500)
                break
            if mp4_btn_vis and (saw_loading or not had_dl_before or elapsed >= 20):
                found_mp4_btn = True
                if new_iframe_urls:
                    found_url = new_iframe_urls[-1]
                page.wait_for_timeout(1500)
                break
            if new_iframe_urls and elapsed >= 15:
                found_url = new_iframe_urls[-1]
                page.wait_for_timeout(2000)
                break

        if (time.time() - last_log_ts) >= 15:
            last_log_ts = time.time()
            mins, secs = divmod(elapsed, 60)
            status_hint = ""
            try:
                status_hint = str(
                    tool_frame.evaluate(
                        """() => {
                            const hits = [...document.querySelectorAll('span, div, p')]
                                .map(el => (el.innerText || '').trim())
                                .filter(t => t.length > 0 && t.length < 90 && /(Đang |%|cảnh)/i.test(t));
                            return hits.length ? hits[hits.length - 1] : '';
                        }"""
                    )
                    or ""
                ).strip()
            except Exception:
                status_hint = ""
            hint_suffix = f" — {status_hint}" if status_hint else ""
            log_progress(
                "BƯỚC 10 — CHỜ RENDER",
                f"Google Flow đang tạo video ({mins}p{secs:02d}s){hint_suffix}...",
            )
        time.sleep(3)

    check_abort()
    log_progress("BƯỚC 11 — TẢI MP4", f"Đã có video! Đang bấm 'Tải MP4' lưu về {os.path.basename(save_path)}...")

    saved = False
    if found_mp4_btn:
        try:
            mp4_btn = tool_frame.locator("button:has-text('Tải MP4')").last
            mp4_btn.scroll_into_view_if_needed(timeout=4000)
            with page.expect_download(timeout=45000) as dl_info:
                mp4_btn.click(timeout=6000)
            dl_info.value.save_as(save_path)
            saved = os.path.exists(save_path) and os.path.getsize(save_path) > 10000
        except Exception as dl_err:
            log_progress("TẢI MP4 DỰ PHÒNG", f"Nút Tải MP4 không trả download event ({dl_err}) → tải trực tiếp từ <video>...")

    if not saved:
        latest_urls = [u for u in _collect_dom_video_urls(tool_frame) if u not in urls_before]
        cand_url = found_url or (latest_urls[-1] if latest_urls else None)
        if cand_url:
            saved = _download_video_via_fetch(tool_frame, cand_url, save_path) or _download_video_via_fetch(
                page, cand_url, save_path
            )
    if not saved:
        saved = _download_via_button(page, tool_frame, save_path)

    if not saved:
        raise RuntimeError("Đã hết thời gian chờ hoặc không tải được file MP4 từ nút 'Tải MP4' trên Google Flow.")

    log_progress("HOÀN TẤT", f"Đã tải xong video: {os.path.basename(save_path)}")
    return [save_path]


def _run_product_ad_workflow(
    page,
    tool_frame,
    *,
    product_images: list[str],
    background_image: str,
    model_image: str,
    product_ad_config: dict[str, Any],
    aspect_ratio: str,
    save_path: str,
    active_session: "FlowBrowserSession",
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> list[str]:
    """Execute tab 'Quảng cáo Sản phẩm' (4-step studio pipeline) and download final MP4."""
    log_progress("QUẢNG CÁO SẢN PHẨM", "Chuyển sang tab 'Quảng cáo Sản phẩm' (Bước 1/4)...")
    tool_frame.locator("button:has-text('Quảng cáo Sản phẩm')").first.click(timeout=6000)
    page.wait_for_timeout(800)
    try:
        tool_frame.locator("button:has-text('1. Sản phẩm & Cấu hình')").first.click(timeout=4000)
        page.wait_for_timeout(800)
    except Exception:
        pass

    valid_products = [p for p in product_images if p and os.path.isfile(p)]
    if not valid_products:
        raise RuntimeError("Chế độ Quảng cáo Sản phẩm cần ít nhất 1 Ảnh sản phẩm.")

    # 1. Upload 1–6 product images via dropzone
    for idx, p_path in enumerate(valid_products[:6], start=1):
        check_abort()
        dropzone = tool_frame.locator(
            "text=Kéo thả hoặc bấm để chọn hình ảnh sản phẩm, button:has-text('Thêm ảnh sản phẩm')"
        ).first
        _upload_via_flow_media_gallery(page, dropzone, p_path, log_progress, label=f"Ảnh sản phẩm #{idx}")

    # Optional Background & Model images (two '+ Chọn ảnh' buttons in Step 1)
    choose_btns = tool_frame.locator("button:has-text('+ Chọn ảnh'), button:has-text('Đổi ảnh')")
    if background_image and os.path.isfile(background_image) and choose_btns.count() >= 1:
        check_abort()
        _upload_via_flow_media_gallery(page, choose_btns.nth(0), background_image, log_progress, label="Ảnh bối cảnh")
    if model_image and os.path.isfile(model_image) and choose_btns.count() >= 2:
        check_abort()
        _upload_via_flow_media_gallery(page, choose_btns.nth(1), model_image, log_progress, label="Ảnh người mẫu")

    # Optional AI Product Image Analysis
    if product_ad_config.get("auto_analyze_product", True):
        try:
            ai_btn = tool_frame.locator("button:has-text('AI Phân tích ảnh sản phẩm')").first
            if ai_btn.is_visible(timeout=2000) and not ai_btn.is_disabled():
                log_progress("PHÂN TÍCH SẢN PHẨM", "Đang chạy AI Phân tích ảnh sản phẩm...")
                ai_btn.click(timeout=5000)
                for _ in range(30):
                    check_abort()
                    time.sleep(2)
                    txt = (ai_btn.inner_text() or "").lower()
                    if not ai_btn.is_disabled() and "đang" not in txt:
                        break
        except Exception:
            pass

    # Fill Step 1 text inputs
    def _fill_by_placeholder(ph: str, val: str) -> None:
        clean = str(val or "").strip()
        if not clean:
            return
        try:
            el = tool_frame.locator(f"input[placeholder*='{ph}'], textarea[placeholder*='{ph}']").first
            if el.is_visible(timeout=1500):
                el.fill(clean)
        except Exception:
            pass

    _fill_by_placeholder("Đồng hồ Chronograph", product_ad_config.get("product_name") or "Sản phẩm nổi bật")
    _fill_by_placeholder("Aurelia Watch", product_ad_config.get("brand") or "")
    _fill_by_placeholder("12.900.000", product_ad_config.get("price") or "")
    _fill_by_placeholder("Doanh nhân trẻ", product_ad_config.get("target_audience") or "")
    _fill_by_placeholder("Mô tả ngắn gọn", product_ad_config.get("description") or "")
    _fill_by_placeholder("Kính sapphire", product_ad_config.get("highlights") or "")
    _fill_by_placeholder("Khẳng định bản lĩnh", product_ad_config.get("ad_message") or "")

    # Step 1 Video Configuration
    ratio = str(product_ad_config.get("aspect_ratio") or aspect_ratio or "9:16")
    dur = str(product_ad_config.get("duration") or "15s")
    style = str(product_ad_config.get("ad_style") or "Product Showcase")
    camera = str(product_ad_config.get("camera_motion") or "Orbit shot")
    res = str(product_ad_config.get("resolution") or "720p HD")

    for btn_text in (ratio, dur, style, res):
        try:
            tool_frame.locator(f"button:has-text('{btn_text}')").first.click(timeout=2500)
            page.wait_for_timeout(250)
        except Exception:
            pass
    try:
        sel = tool_frame.locator("select").first
        if sel.is_visible(timeout=1500):
            sel.select_option(label=camera)
    except Exception:
        pass

    # Click "Tạo Kịch bản & Phân cảnh AI" -> Step 2
    check_abort()
    log_progress("BƯỚC 2/4 — KỊCH BẢN", "Đang gọi AI tạo Kịch bản & Phân cảnh...")
    tool_frame.locator("button:has-text('Tạo Kịch bản & Phân cảnh AI')").first.click(timeout=6000)

    # Wait until Step 2 finishes and Step 3 button / proceed button is ready
    start_s2 = time.time()
    while (time.time() - start_s2) < 180:
        check_abort()
        proceed_s3 = tool_frame.locator(
            "button:has-text('Tiếp tục'), button:has-text('Sản xuất Video'), button:has-text('Chuyển sang bước 3')"
        ).last
        try:
            if proceed_s3.is_visible() and not proceed_s3.is_disabled():
                # Check we are actually on Step 2 (there are scene cards / textarea visible)
                if tool_frame.locator("button:has-text('Tạo Kịch bản & Phân cảnh AI')").count() == 0:
                    break
        except Exception:
            pass
        time.sleep(3)

    # Advance to Step 3: Sản xuất Video (Storyboard)
    check_abort()
    log_progress("BƯỚC 3/4 — STORYBOARD", "Đang chuyển sang bước Sản xuất Video & sinh toàn bộ phân cảnh...")
    try:
        tool_frame.locator("button:has-text('3. Sản xuất Video')").first.click(timeout=5000)
        page.wait_for_timeout(1500)
    except Exception:
        pass

    # Trigger batch generation buttons inside Step 3 (Keyframes + Videos)
    active_session.is_prompt_sent = True
    for batch_label in (
        "Tạo tất cả ảnh",
        "Tạo toàn bộ ảnh",
        "Tạo tất cả keyframe",
        "Tạo tất cả video",
        "Tạo toàn bộ video",
        "Sản xuất tất cả",
        "Tạo tất cả",
    ):
        try:
            b = tool_frame.locator(f"button:has-text('{batch_label}')").first
            if b.is_visible(timeout=1500) and not b.is_disabled():
                log_progress("BƯỚC 3/4 — RENDER", f"Bấm '{batch_label}'...")
                b.click(timeout=5000)
                page.wait_for_timeout(3000)
        except Exception:
            continue

    # Wait for Step 3 generation to finish (watch for Step 4 button enabled or videos ready)
    start_s3 = time.time()
    while (time.time() - start_s3) < 600:
        check_abort()
        # If there's a second-stage "Tạo tất cả video" that becomes enabled after keyframes finish, click it!
        try:
            vid_all = tool_frame.locator("button:has-text('Tạo tất cả video'), button:has-text('Tạo toàn bộ video')").first
            if vid_all.is_visible() and not vid_all.is_disabled():
                txt = (vid_all.inner_text() or "").lower()
                if "đang" not in txt:
                    log_progress("BƯỚC 3/4 — VIDEO", "Ảnh keyframe xong → bấm tạo toàn bộ video phân cảnh...")
                    vid_all.click(timeout=5000)
                    page.wait_for_timeout(5000)
        except Exception:
            pass

        # Check if "Biên tập & Xuất" / "Tiếp tục biên tập" is ready and no "Đang tạo" indicator remains
        try:
            loading = tool_frame.locator("text=/Đang tạo|Đang xử lý|Generating/i").count()
            vids_count = tool_frame.locator("video").count()
            if vids_count > 0 and loading == 0:
                page.wait_for_timeout(3000)
                break
        except Exception:
            pass
        elapsed = int(time.time() - start_s3)
        if elapsed > 0 and elapsed % 20 == 0:
            log_progress("BƯỚC 3/4 — RENDER", f"Đang sản xuất các phân cảnh Storyboard ({elapsed}s)...")
        time.sleep(4)

    # Step 4: Biên tập & Xuất Video (FFmpeg merge in browser + exact user export toggles + download MP4)
    check_abort()
    log_progress("BƯỚC 4/4 — XUẤT VIDEO", "Chuyển sang '4. Biên tập & Xuất' và áp dụng tùy chọn xuất...")
    tool_frame.locator("button:has-text('4. Biên tập & Xuất')").first.click(timeout=5000)
    page.wait_for_timeout(2000)

    keep_audio = bool(product_ad_config.get("keep_audio", True))
    download_subtitles = bool(product_ad_config.get("download_subtitles", False))
    save_to_gallery = bool(product_ad_config.get("save_to_gallery", False))
    _set_checkbox_by_label(tool_frame, ("giữ âm thanh", "âm thanh", "keep audio", "audio"), keep_audio)
    _set_checkbox_by_label(tool_frame, ("phụ đề", "subtitle", "srt"), download_subtitles)

    urls_before = set(_collect_dom_video_urls(tool_frame))
    for merge_label in ("Ghép & Xuất", "Ghép video", "Xuất video", "Tạo video hoàn chỉnh", "Bắt đầu ghép"):
        try:
            mb = tool_frame.locator(f"button:has-text('{merge_label}')").first
            if mb.is_visible(timeout=2000) and not mb.is_disabled():
                mb.click(timeout=5000)
                break
        except Exception:
            continue

    start_s4 = time.time()
    saved = False
    while (time.time() - start_s4) < 300:
        check_abort()
        if _find_visible_locator(tool_frame, _DOWNLOAD_BUTTON_SELECTORS) is not None:
            saved = _download_via_button(page, tool_frame, save_path)
            if saved:
                break
        new_urls = [u for u in _collect_dom_video_urls(tool_frame) if u not in urls_before]
        if new_urls:
            saved = _download_video_via_fetch(tool_frame, new_urls[-1], save_path)
            if saved:
                break
        time.sleep(3)

    if download_subtitles:
        try:
            srt_btn = tool_frame.locator("button:has-text('phụ đề'), a:has-text('phụ đề'), a[download$='.srt']").first
            if srt_btn.is_visible(timeout=1500):
                srt_path = re.sub(r"\.mp4$", ".srt", save_path, flags=re.IGNORECASE)
                with page.expect_download(timeout=10000) as srt_dl:
                    srt_btn.click(timeout=3000)
                srt_dl.value.save_as(srt_path)
        except Exception:
            pass

    if save_to_gallery:
        try:
            gal_btn = tool_frame.locator("button:has-text('Lưu vào Media Gallery'), button:has-text('Media Gallery')").first
            if gal_btn.is_visible(timeout=1500) and not gal_btn.is_disabled():
                gal_btn.click(timeout=4000)
                page.wait_for_timeout(1500)
        except Exception:
            pass

    if not saved:
        raise RuntimeError("Không tải được video MP4 cuối ở Bước 4 (Biên tập & Xuất).")

    log_progress("HOÀN TẤT", f"Đã xuất xong Video Quảng Cáo: {os.path.basename(save_path)}")
    return [save_path]


# =========================================================================
# Session & Unified Entrypoint
# =========================================================================

class FlowBrowserSession:
    """Reusable Playwright browser session (Firefox or Chrome) for running Google Flow jobs."""

    def __init__(self, user_data_dir: str, browser_engine: str = "firefox", zoom: float = 1.0) -> None:
        self.user_data_dir = user_data_dir
        self.browser_engine = "chrome" if str(browser_engine or "").strip().lower() == "chrome" else "firefox"
        self.zoom = float(zoom or 1.0)
        self._pw = None
        self.browser_context = None
        self.page = None
        self.captured_video_urls: list[str] = []
        self.is_prompt_sent: bool = False
        self.loaded_url: str = ""

    def ensure_open(self):
        if self.page is not None and not self.page.is_closed():
            return self.page
        self.close()
        os.makedirs(self.user_data_dir, exist_ok=True)
        self._pw = sync_playwright().start()
        self.browser_context = _launch_flow_context(
            self._pw, self.user_data_dir, self.browser_engine, zoom=self.zoom
        )
        self.page = (
            self.browser_context.pages[0]
            if self.browser_context.pages
            else self.browser_context.new_page()
        )
        self.captured_video_urls = []
        self.is_prompt_sent = False
        self.loaded_url = ""

        def handle_response(response) -> None:
            if not self.is_prompt_sent:
                return
            try:
                if response.status not in (200, 206):
                    return
                url = response.url
                ctype = (response.headers.get("content-type") or "").lower()
                is_video = (
                    "video/" in ctype
                    or (".mp4" in url.lower() and "storage.googleapis.com" in url.lower())
                )
                if is_video and url not in self.captured_video_urls:
                    self.captured_video_urls.append(url)
                    print(f"🎯 [FLOW VIDEO CAPTURED]: {url[:90]}...")
            except Exception:
                pass

        self.page.on("response", handle_response)
        return self.page

    def close(self) -> None:
        try:
            if self.browser_context is not None:
                self.browser_context.close()
        except Exception:
            pass
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        self.browser_context = None
        self.page = None
        self._pw = None
        self.loaded_url = ""
        self.is_prompt_sent = False


def generate_flow_video_batch(
    image_src: str,
    prompts: list[str],
    base_output_name: str,
    *,
    flow_url: str = DEFAULT_FLOW_URL,
    flow_mode: str = "fashion_tryon",
    flow_browser: str = "firefox",
    aspect_ratio: str = "9:16",
    output_count: int = 1,
    garment_images: list[str] | None = None,
    age_group: str = "Người lớn",
    duration: str = "8s",
    fashion_only_image: bool = False,
    background_image: str = "",
    product_ad_config: dict[str, Any] | None = None,
    progress_callback: Callable[[str, str], None] | None = None,
    check_cancel_callback: Callable[[], bool] | None = None,
    session: FlowBrowserSession | None = None,
) -> dict:
    """Generate Affiliate video(s) using Google Flow (Custom Tool or Standard Flow)."""

    def log_progress(status: str, note: str, current_file: str = "") -> None:
        prefix = f"[{current_file}] " if current_file else "[GOOGLE FLOW] "
        print(f"\n{prefix}[{status}] {note}")
        if progress_callback:
            progress_callback(status, note)

    def check_abort() -> None:
        if check_cancel_callback and check_cancel_callback():
            raise RuntimeError("USER_CANCEL")

    browser_engine = "chrome" if str(flow_browser or "").strip().lower() == "chrome" else "firefox"
    b_label = "Firefox" if browser_engine == "firefox" else "Chrome"
    profile_folder = "google_flow_firefox" if browser_engine == "firefox" else "google_flow"
    user_data_dir = os.path.join(AFFILIATE_ROOT, "assets", profile_folder)
    download_dir = os.path.join(AFFILIATE_ROOT, "assets", "downloads")
    os.makedirs(user_data_dir, exist_ok=True)
    os.makedirs(download_dir, exist_ok=True)

    target_url = str(flow_url or DEFAULT_FLOW_URL).strip() or DEFAULT_FLOW_URL
    clean_prompts = [re.sub(r"[^\u0000-\uFFFF]", "", str(p or "")).strip() for p in (prompts or []) if str(p or "").strip()]

    owns_session = session is None
    active_session = session or FlowBrowserSession(user_data_dir, browser_engine=browser_engine)
    reusing_page = (
        not owns_session
        and active_session.page is not None
        and not active_session.page.is_closed()
        and active_session.loaded_url == target_url
        and getattr(active_session, "browser_engine", browser_engine) == browser_engine
    )

    if reusing_page:
        log_progress("TÁI SỬ DỤNG PHIÊN FLOW", f"Đang dùng tiếp cửa sổ {b_label} Google Flow ({target_url})")
    else:
        log_progress("MỞ GOOGLE FLOW", f"Khởi động {b_label} Google Flow → {target_url}")

    try:
        page = active_session.ensure_open()
        check_abort()
        save_path = os.path.join(download_dir, base_output_name)

        # ---- Branch 1: Custom Tool "Thời trang / Thử đồ AI" ----
        if flow_mode == "fashion_tryon":
            tool_frame = _open_custom_tool_iframe(
                page, target_url, log_progress, already_loaded=reusing_page
            )
            active_session.loaded_url = target_url
            motion_prompt = (
                clean_prompts[0]
                if clean_prompts
                else "Người mẫu bước đi tự tin, xoay nhẹ người khoe trọn form dáng trang phục, ánh sáng studio chuyên nghiệp."
            )
            files = _run_fashion_tryon_workflow(
                page,
                tool_frame,
                target_url=target_url,
                image_src=image_src,
                garment_images=list(garment_images or []),
                prompt_text=motion_prompt,
                age_group=age_group,
                duration=duration,
                aspect_ratio=aspect_ratio,
                fashion_only_image=bool(fashion_only_image),
                save_path=save_path,
                active_session=active_session,
                log_progress=log_progress,
                check_abort=check_abort,
            )
            return {"status": "success", "files": files}

        # ---- Branch 2: Custom Tool "Quảng cáo Sản phẩm (4 bước)" ----
        if flow_mode == "product_ad":
            tool_frame = _open_custom_tool_iframe(
                page, target_url, log_progress, already_loaded=reusing_page
            )
            active_session.loaded_url = target_url
            prod_imgs = list(garment_images or [])
            if not prod_imgs and image_src:
                prod_imgs = [image_src]
            files = _run_product_ad_workflow(
                page,
                tool_frame,
                product_images=prod_imgs,
                background_image=background_image,
                model_image=image_src if garment_images else "",
                product_ad_config=dict(product_ad_config or {}),
                aspect_ratio=aspect_ratio,
                save_path=save_path,
                active_session=active_session,
                log_progress=log_progress,
                check_abort=check_abort,
            )
            return {"status": "success", "files": files}

        # ---- Branch 3: Standard Google Flow fallback ----
        if not clean_prompts:
            return {"status": "error", "message": "Danh sách prompt rỗng, không thể gửi lên Google Flow."}

        if not reusing_page:
            page.goto(target_url, timeout=60000, wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            if "accounts.google.com" in page.url.lower():
                raise RuntimeError("Chưa đăng nhập Google Flow!")
            active_session.loaded_url = target_url

        successful_files: list[str] = []
        for idx, prompt_text in enumerate(clean_prompts):
            check_abort()
            scene_name = (
                base_output_name.replace(".mp4", f"_Canh_{idx + 1}.mp4")
                if len(clean_prompts) > 1
                else base_output_name
            )
            scene_save = os.path.join(download_dir, scene_name)
            prompt_box = _find_visible_locator(page, _PROMPT_INPUT_SELECTORS)
            if prompt_box is None:
                raise RuntimeError("Không tìm thấy ô nhập Prompt trên Google Flow.")
            prompt_box.click(timeout=5000)
            prompt_box.fill(prompt_text)

            urls_before = set(active_session.captured_video_urls) | set(_collect_dom_video_urls(page))
            active_session.is_prompt_sent = True
            submit_btn = _find_visible_locator(page, _SUBMIT_BUTTON_SELECTORS, pick_last=True)
            if submit_btn is not None:
                submit_btn.click(timeout=5000)
            else:
                prompt_box.press("Enter")

            start_wait = time.time()
            found_video_url = None
            while (time.time() - start_wait) < 360:
                check_abort()
                curr = [u for u in (active_session.captured_video_urls + _collect_dom_video_urls(page)) if u not in urls_before]
                if curr:
                    found_video_url = curr[-1]
                    page.wait_for_timeout(2500)
                    break
                time.sleep(3)

            ok = bool(found_video_url and _download_video_via_fetch(page, found_video_url, scene_save))
            if not ok:
                ok = _download_via_button(page, page, scene_save)
            if not ok:
                raise RuntimeError(f"Không tải được video cảnh {idx + 1} từ Google Flow.")
            successful_files.append(scene_save)
            active_session.is_prompt_sent = False

        return {"status": "success", "files": successful_files}
    except Exception as exc:
        err_msg = str(exc)
        if err_msg == "USER_CANCEL":
            log_progress("ĐÃ HỦY", "Đã dừng tiến trình Google Flow theo yêu cầu.")
        else:
            log_progress("LỖI FLOW", err_msg)
        return {"status": "error", "message": err_msg}
    finally:
        active_session.is_prompt_sent = False
        if owns_session:
            active_session.close()
