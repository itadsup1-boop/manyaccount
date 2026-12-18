"""Selenium automation for Google Flow using official Mozilla Firefox (geckodriver).

Uses standard, documented Selenium WebDriver (`selenium.webdriver.Firefox`) with the
official Mozilla Firefox installed on the host (`/snap/bin/firefox` or `firefox`) and a
dedicated persistent profile directory under `~/snap/firefox/common/affiliate_google_flow`
for Ubuntu Snap AppArmor compatibility.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import time
import urllib.request
from typing import Any, Callable

from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException, TimeoutException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service

AFFILIATE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_FLOW_URL = (
    "https://flow.google.com/project/fd01a4a9-1a97-48bf-a3ff-6ab8762fa4a5"
    "/tool/b33997af-3013-4782-870b-bc269b56f625"
)
DEFAULT_FIREFOX_PROFILE_DIR = os.path.expanduser("~/snap/firefox/common/affiliate_google_flow")
SNAP_FIREFOX_COMMON_DIR = os.path.expanduser("~/snap/firefox/common")


def resolve_mozilla_firefox_binary() -> str:
    for cand in ("/snap/bin/firefox", "/usr/bin/firefox", "/usr/bin/firefox-esr"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    for name in ("firefox", "firefox-esr"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("Không tìm thấy Mozilla Firefox chính thức trên máy.")


def resolve_geckodriver_binary() -> str | None:
    for cand in (
        "/snap/firefox/current/usr/lib/firefox/geckodriver",
        "/usr/local/bin/geckodriver",
        "/usr/bin/geckodriver",
    ):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return shutil.which("geckodriver")


def _cleanup_firefox_locks(profile_dir: str) -> None:
    os.makedirs(profile_dir, exist_ok=True)
    for lock_name in ("parent.lock", ".parentlock", "lock"):
        lp = os.path.join(profile_dir, lock_name)
        if os.path.exists(lp) or os.path.islink(lp):
            try:
                os.unlink(lp)
            except OSError:
                pass


def _clear_firefox_zoom_pref(profile_dir: str) -> None:
    if not profile_dir or not os.path.isdir(profile_dir):
        return
    for fname in ("user.js", "prefs.js"):
        fpath = os.path.join(profile_dir, fname)
        if not os.path.isfile(fpath):
            continue
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            kept = [ln for ln in lines if 'user_pref("layout.css.devPixelsPerPx"' not in ln]
            if len(kept) != len(lines):
                tmp = f"{fpath}.tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.writelines(kept)
                os.replace(tmp, fpath)
        except OSError:
            pass


def _launch_mozilla_firefox(profile_dir: str, download_dir: str, zoom: float = 1.0) -> webdriver.Firefox:
    os.makedirs(profile_dir, exist_ok=True)
    os.makedirs(download_dir, exist_ok=True)

    safe_zoom = float(zoom or 1.0)
    if not (0.25 <= safe_zoom <= 3.0):
        safe_zoom = 1.0
    is_zoomed = abs(safe_zoom - 1.0) > 1e-3
    win_w = max(800, int(round(1440 / safe_zoom))) if is_zoomed else 1440
    win_h = max(600, int(round(940 / safe_zoom))) if is_zoomed else 940

    firefox_bin = resolve_mozilla_firefox_binary()
    gecko_bin = resolve_geckodriver_binary()
    is_snap = "/snap/" in firefox_bin or (
        os.path.isfile("/snap/bin/firefox") and firefox_bin == "/usr/bin/firefox"
    )

    last_err: Exception | None = None
    for attempt in range(2):
        try:
            opts = Options()
            opts.page_load_strategy = "eager"
            opts.binary_location = firefox_bin
            opts.add_argument("-profile")
            opts.add_argument(profile_dir)
            opts.add_argument(f"--width={win_w}")
            opts.add_argument(f"--height={win_h}")
            opts.set_preference("layout.css.devPixelsPerPx", f"{safe_zoom:g}" if is_zoomed else "-1.0")
            opts.set_preference("browser.download.folderList", 2)
            opts.set_preference("browser.download.dir", os.path.abspath(download_dir))
            opts.set_preference("browser.download.useDownloadDir", True)
            opts.set_preference("browser.download.manager.showWhenStarting", False)
            opts.set_preference(
                "browser.helperApps.neverAsk.saveToDisk",
                "video/mp4,video/webm,video/quicktime,image/png,image/jpeg,image/webp,application/octet-stream",
            )

            env = dict(os.environ)
            service_args: list[str] = []
            if is_snap:
                os.makedirs(SNAP_FIREFOX_COMMON_DIR, exist_ok=True)
                env["TMPDIR"] = SNAP_FIREFOX_COMMON_DIR
                service_args = ["--profile-root", SNAP_FIREFOX_COMMON_DIR]

            svc_kwargs: dict[str, Any] = {"env": env}
            if gecko_bin:
                svc_kwargs["executable_path"] = gecko_bin
            if service_args:
                svc_kwargs["service_args"] = service_args
            service = Service(**svc_kwargs)

            driver = webdriver.Firefox(service=service, options=opts)
            driver.set_page_load_timeout(25)
            try:
                driver.set_window_size(win_w, win_h)
            except Exception:
                pass
            return driver
        except Exception as exc:
            last_err = exc
            if attempt == 0:
                _cleanup_firefox_locks(profile_dir)
                time.sleep(1.5)
    raise RuntimeError(
        f"Không thể mở Mozilla Firefox qua Selenium (hãy đóng cửa sổ Firefox đang mở profile này trước): {last_err}"
    )


class SeleniumFirefoxFlowSession:
    """Reusable standard Selenium Mozilla Firefox session for Google Flow jobs."""

    def __init__(
        self,
        user_data_dir: str = DEFAULT_FIREFOX_PROFILE_DIR,
        download_dir: str | None = None,
        zoom: float = 1.0,
    ) -> None:
        self.user_data_dir = user_data_dir
        self.download_dir = download_dir or os.path.join(AFFILIATE_ROOT, "assets", "downloads")
        self.browser_engine = "firefox"
        self.zoom = float(zoom or 1.0)
        self.driver: webdriver.Firefox | None = None
        self.loaded_url: str = ""

    def is_alive(self) -> bool:
        if self.driver is None:
            return False
        try:
            _ = self.driver.window_handles
            return True
        except Exception:
            return False

    def ensure_open(self) -> webdriver.Firefox:
        if self.is_alive() and self.driver is not None:
            return self.driver
        self.close()
        self.driver = _launch_mozilla_firefox(self.user_data_dir, self.download_dir, zoom=self.zoom)
        self.loaded_url = ""
        return self.driver

    def close(self) -> None:
        if self.driver is not None:
            try:
                self.driver.quit()
            except Exception:
                pass
            time.sleep(0.6)
        self.driver = None
        self.loaded_url = ""
        _clear_firefox_zoom_pref(self.user_data_dir)


# =========================================================================
# DOM Helpers
# =========================================================================

def _find_visible_by_text(
    driver: webdriver.Firefox,
    tags: str,
    text: str,
    *,
    exact: bool = False,
    pick_last: bool = False,
):
    """Find a visible element matching normalized innerText (exact or substring)."""
    try:
        return driver.execute_script(
            """
            const tags = arguments[0];
            const needle = (arguments[1] || '').trim().toLowerCase();
            const exact = Boolean(arguments[2]);
            const pickLast = Boolean(arguments[3]);
            const nodes = [...document.querySelectorAll(tags)].filter(el => {
                const st = window.getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
                const r = el.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) return false;
                const txt = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                if (!txt) return false;
                return exact ? txt === needle : txt.includes(needle);
            });
            if (!nodes.length) return null;
            return pickLast ? nodes[nodes.length - 1] : nodes[0];
            """,
            tags,
            text,
            exact,
            pick_last,
        )
    except Exception:
        return None


def _click_element(driver: webdriver.Firefox, el) -> None:
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", el)
    time.sleep(0.15)
    try:
        el.click()
    except StaleElementReferenceException:
        raise
    except Exception:
        driver.execute_script("arguments[0].click();", el)


def _click_fresh(driver: webdriver.Firefox, finder: Callable[[], Any], *, retries: int = 5, err_msg: str = "Không tìm thấy nút để bấm.") -> None:
    last_err: Exception | None = None
    for _ in range(retries):
        try:
            el = finder()
            if el is None:
                time.sleep(0.4)
                continue
            _click_element(driver, el)
            return
        except StaleElementReferenceException as exc:
            last_err = exc
            time.sleep(0.35)
        except Exception as exc:
            last_err = exc
            time.sleep(0.35)
    raise RuntimeError(f"{err_msg} ({last_err})" if last_err else err_msg)


def _is_button_disabled(driver: webdriver.Firefox, el) -> bool:
    if el is None:
        return True
    try:
        return bool(
            driver.execute_script(
                "return Boolean(arguments[0].disabled || arguments[0].getAttribute('aria-disabled') === 'true');",
                el,
            )
        )
    except Exception:
        return True


def _switch_to_tool_iframe(
    driver: webdriver.Firefox,
    timeout_sec: int = 35,
    check_abort: Callable[[], None] | None = None,
) -> bool:
    """Switch driver context into the sandboxed iframe hosting AI Product Video Ad Creator."""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if check_abort:
            check_abort()
        try:
            driver.switch_to.default_content()
            # Check if tool rendered directly without iframe
            if (
                _find_visible_by_text(driver, "button", "Bắt đầu sản xuất Video Quảng cáo")
                or _find_visible_by_text(driver, "button", "Thời trang / Thử đồ AI")
                or _find_visible_by_text(driver, "button", "Quảng cáo Sản phẩm")
            ):
                return True
            iframes = driver.find_elements(By.TAG_NAME, "iframe")
            for frame in iframes:
                try:
                    driver.switch_to.default_content()
                    driver.switch_to.frame(frame)
                    found = driver.execute_script(
                        """
                        const btns = [...document.querySelectorAll('button')].map(b => (b.innerText || '').trim());
                        return btns.some(t =>
                            t.includes('Bắt đầu sản xuất Video Quảng cáo') ||
                            t.includes('Thời trang / Thử đồ AI') ||
                            t.includes('Quảng cáo Sản phẩm')
                        );
                        """
                    )
                    if found:
                        return True
                except Exception:
                    continue
        except Exception:
            pass
        time.sleep(1.2)
    driver.switch_to.default_content()
    return False


def _open_custom_tool(
    driver: webdriver.Firefox,
    target_url: str,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    *,
    already_loaded: bool = False,
) -> None:
    max_load_attempts = 4
    tool_found = False
    for load_attempt in range(1, max_load_attempts + 1):
        check_abort()
        if not already_loaded or load_attempt > 1:
            driver.switch_to.default_content()
            if load_attempt > 1:
                log_progress(
                    "TẢI LẠI TRANG FLOW",
                    f"Chưa thấy giao diện tool (lần {load_attempt}/{max_load_attempts}) — đang tải lại trang (F5) để tránh treo...",
                )
            try:
                cur_u = (driver.current_url or "").strip()
                if load_attempt > 1 and target_url.split("?")[0] in cur_u:
                    driver.refresh()
                else:
                    driver.get(target_url)
            except TimeoutException:
                log_progress("CẢNH BÁO TẢI TRANG", f"Tải trang lần {load_attempt} quá 25s — dừng tài nguyên nền và kiểm tra giao diện...")
                try:
                    driver.execute_script("window.stop();")
                except Exception:
                    pass
            except Exception:
                try:
                    driver.get(target_url)
                except Exception:
                    pass
            time.sleep(3.0)

            if "accounts.google.com" in (driver.current_url or "").lower():
                raise RuntimeError(
                    "Chưa đăng nhập Google Flow trên Mozilla Firefox! Hãy bấm nút 'Mở Firefox Google Flow' để đăng nhập trước."
                )

            # Resolve /shared/tool/... project picker if present
            for try_txt in ("Dùng thử trong một dự án", "Try in a project", "Mở trong dự án"):
                btn_try = _find_visible_by_text(driver, "button", try_txt)
                if btn_try is not None:
                    log_progress("MỞ DỰ ÁN FLOW", f"Bấm '{try_txt}' và chọn dự án gần nhất...")
                    _click_element(driver, btn_try)
                    time.sleep(2.0)
                    open_btn = _find_visible_by_text(driver, "[role='dialog'] button", "Mở", exact=True) or _find_visible_by_text(
                        driver, "[role='dialog'] button", "Open", exact=True
                    )
                    proj_btn = driver.execute_script(
                        """
                        const dlg = document.querySelector("[role='dialog']");
                        if (!dlg) return null;
                        const skip = new Set(['close', 'huỷ', 'hủy', 'mở', 'cancel', 'open']);
                        return [...dlg.querySelectorAll('button')].find(b => {
                            const t = (b.innerText || '').trim();
                            return t && !skip.has(t.toLowerCase()) && !t.includes('Quay lại');
                        }) || null;
                        """
                    )
                    if proj_btn is not None:
                        _click_element(driver, proj_btn)
                        time.sleep(0.8)
                    if open_btn is not None:
                        _click_element(driver, open_btn)
                        time.sleep(5.0)
                    break

        if _switch_to_tool_iframe(driver, timeout_sec=18, check_abort=check_abort):
            tool_found = True
            break

        # If page showed a blank black screen or stalled SPA, force stop before refreshing
        try:
            driver.switch_to.default_content()
            driver.execute_script("window.stop();")
        except Exception:
            pass
        time.sleep(1.0)

    if not tool_found:
        raise RuntimeError(
            f"Không tìm thấy giao diện công cụ AI Product Video Ad Creator sau {max_load_attempts} lần tải lại trang. "
            "Hãy kiểm tra lại Link Tool và trạng thái đăng nhập Mozilla Firefox."
        )

    # Step 2: Click welcome button if displayed
    if _find_visible_by_text(driver, "button", "Bắt đầu sản xuất Video Quảng cáo") is not None:
        log_progress("BƯỚC 2 — VÀO DỰ ÁN", "Bấm 'Bắt đầu sản xuất Video Quảng cáo'...")
        try:
            _click_fresh(
                driver,
                lambda: _find_visible_by_text(driver, "button", "Bắt đầu sản xuất Video Quảng cáo"),
                retries=4,
            )
            time.sleep(1.8)
        except Exception:
            pass


def _snapshot_first_gallery_asset(driver: webdriver.Firefox) -> tuple[str, str]:
    try:
        res = driver.execute_script(
            """
            const vp = document.querySelector(
                'cdk-virtual-scroll-viewport[aria-label="Danh sách thành phần"], cdk-virtual-scroll-viewport.asset-list-viewport'
            );
            if (!vp) return ['', ''];
            const firstBtn = vp.querySelector('button[role="option"].asset-item, button.asset-item');
            if (!firstBtn) return ['', ''];
            const title = (firstBtn.querySelector('.asset-title')?.textContent || firstBtn.textContent || '').trim();
            const src = firstBtn.querySelector('img.asset-thumbnail-image, img')?.getAttribute('src') || '';
            return [title, src];
            """
        )
        return (str(res[0] or ""), str(res[1] or ""))
    except Exception:
        return ("", "")


def _is_gallery_viewport_visible(driver: webdriver.Firefox) -> bool:
    try:
        return bool(
            driver.execute_script(
                """
                const vp = document.querySelector(
                    'cdk-virtual-scroll-viewport[aria-label="Danh sách thành phần"], cdk-virtual-scroll-viewport.asset-list-viewport'
                );
                if (!vp) return false;
                const r = vp.getBoundingClientRect();
                return r.width > 20 && r.height > 20;
                """
            )
        )
    except Exception:
        return False


def _upload_via_flow_media_gallery(
    driver: webdriver.Firefox,
    trigger_el,
    image_path: str,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    label: str = "ảnh",
) -> None:
    """Click slot inside iframe -> upload via Flow Media Gallery -> double-click 1st asset item."""
    abs_path = os.path.abspath(image_path)
    if not os.path.isfile(abs_path):
        raise RuntimeError(f"Không tìm thấy file {label}: {image_path}")
    fname = os.path.basename(abs_path)
    stem = os.path.splitext(fname)[0]
    log_progress("TẢI ẢNH LÊN FLOW", f"Đang tải {label}: {fname}")

    _click_fresh(
        driver,
        trigger_el if callable(trigger_el) else (lambda: trigger_el),
        retries=5,
        err_msg=f"Không bấm được ô tải {label}",
    )
    time.sleep(1.5)

    # Media Gallery opens in parent frame (flow.google.com)
    driver.switch_to.default_content()

    def _find_visible_upload_btn():
        return (
            driver.execute_script(
                """
                const btns = [...document.querySelectorAll('button.sidebar-upload-btn')].filter(b => {
                    const r = b.getBoundingClientRect();
                    return r.width > 0 && r.height > 0 && !b.disabled;
                });
                return btns.length ? btns[btns.length - 1] : null;
                """
            )
            or _find_visible_by_text(driver, "button", "Tải nội dung nghe nhìn lên", pick_last=True)
            or _find_visible_by_text(driver, "button", "Upload media", pick_last=True)
        )

    btn_ready = False
    for _ in range(25):
        check_abort()
        if _find_visible_upload_btn() is not None:
            btn_ready = True
            break
        time.sleep(0.6)
    if not btn_ready:
        raise RuntimeError(f"Không thấy nút 'Tải nội dung nghe nhìn lên' khi tải {label}.")
    time.sleep(0.5)

    before_title, before_src = _snapshot_first_gallery_asset(driver)

    # Capture the file input element without blocking on a native OS file dialog (retry if Angular re-renders)
    sent_ok = False
    last_upload_err: Exception | None = None
    for _attempt in range(3):
        check_abort()
        driver.execute_script(
            """
            window.__agLastFileInput = null;
            if (!window.__agOrigInputClick) {
                window.__agOrigInputClick = HTMLInputElement.prototype.click;
            }
            HTMLInputElement.prototype.click = function() {
                if (this.type === 'file') {
                    window.__agLastFileInput = this;
                    return;
                }
                return window.__agOrigInputClick.apply(this, arguments);
            };
            """
        )
        file_input = None
        try:
            clicked = bool(
                driver.execute_script(
                    """
                    const btns = [...document.querySelectorAll('button.sidebar-upload-btn')].filter(b => {
                        const r = b.getBoundingClientRect();
                        return r.width > 0 && r.height > 0 && !b.disabled;
                    });
                    const pick = btns.length
                        ? btns[btns.length - 1]
                        : [...document.querySelectorAll('button')].reverse().find(b => {
                              const t = (b.innerText || '').toLowerCase();
                              const r = b.getBoundingClientRect();
                              return r.width > 0 && r.height > 0 && (t.includes('tải nội dung nghe nhìn lên') || t.includes('upload media'));
                          });
                    if (!pick) return false;
                    pick.scrollIntoView({block: 'center'});
                    pick.click();
                    return true;
                    """
                )
            )
            if not clicked:
                time.sleep(0.6)
                continue
            time.sleep(0.7)
            file_input = driver.execute_script(
                """
                const captured = window.__agLastFileInput;
                if (captured) {
                    if (!document.body.contains(captured)) {
                        captured.style.position = 'fixed';
                        captured.style.top = '-9999px';
                        captured.style.opacity = '0.01';
                        captured.dataset.agTempAttached = '1';
                        document.body.appendChild(captured);
                    }
                    return captured;
                }
                const inputs = [...document.querySelectorAll('input[type="file"]')];
                return inputs.length ? inputs[inputs.length - 1] : null;
                """
            )
        finally:
            try:
                driver.execute_script(
                    """
                    if (window.__agOrigInputClick) {
                        HTMLInputElement.prototype.click = window.__agOrigInputClick;
                    }
                    """
                )
            except Exception:
                pass

        if file_input is None:
            time.sleep(0.6)
            continue
        try:
            file_input.send_keys(abs_path)
            sent_ok = True
            try:
                driver.execute_script(
                    "document.querySelectorAll('input[type=\"file\"][data-ag-temp-attached=\"1\"]').forEach(el => { el.style.display = 'none'; });"
                )
            except Exception:
                pass
            break
        except StaleElementReferenceException as exc:
            last_upload_err = exc
            time.sleep(0.5)
        except Exception as exc:
            last_upload_err = exc
            time.sleep(0.5)

    if not sent_ok:
        raise RuntimeError(f"Không thể đẩy file {label} vào ô upload Google Flow ({last_upload_err}).")

    log_progress("CHỜ UPLOAD FLOW", f"Đang chờ Google Flow nhận {label} ({fname})...")
    uploaded_ready = False
    for sec in range(45):
        check_abort()
        cur_title, cur_src = _snapshot_first_gallery_asset(driver)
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
        time.sleep(1.0)

    time.sleep(1.0 if uploaded_ready else 2.0)

    # Exact Step 5: select the FIRST item in Danh sách thành phần by clicking TWICE (re-query fresh each time)
    def _get_first_item():
        return driver.execute_script(
            """
            const vps = [...document.querySelectorAll(
                'cdk-virtual-scroll-viewport[aria-label="Danh sách thành phần"], cdk-virtual-scroll-viewport.asset-list-viewport'
            )];
            const vp = vps.length ? vps[vps.length - 1] : null;
            return vp ? vp.querySelector('button[role="option"].asset-item, button.asset-item') : null;
            """
        )

    found_first = False
    for _ in range(25):
        if _get_first_item() is not None:
            found_first = True
            break
        time.sleep(0.5)
    if not found_first:
        raise RuntimeError(f"Không thấy mục ảnh đầu tiên trong 'Danh sách thành phần' sau khi tải {label}.")

    _click_fresh(driver, _get_first_item, retries=4, err_msg=f"Không click được ảnh đầu tiên ({label})")
    time.sleep(0.25)
    if _is_gallery_viewport_visible(driver):
        try:
            _click_fresh(driver, _get_first_item, retries=3)
            time.sleep(0.45)
        except Exception:
            pass
    if _is_gallery_viewport_visible(driver):
        try:
            fi = _get_first_item()
            if fi is not None:
                ActionChains(driver).double_click(fi).perform()
                time.sleep(0.5)
        except Exception:
            pass
    if _is_gallery_viewport_visible(driver):
        confirm_btn = _find_visible_by_text(driver, "button", "Thêm nội dung nghe nhìn", pick_last=True) or _find_visible_by_text(
            driver, "button", "Add media", pick_last=True
        )
        if confirm_btn is not None:
            try:
                _click_element(driver, confirm_btn)
                time.sleep(0.8)
            except Exception:
                pass
        else:
            try:
                fi = _get_first_item()
                if fi is not None:
                    fi.send_keys(Keys.ENTER)
                    time.sleep(0.6)
            except Exception:
                pass

    for _ in range(10):
        if not _is_gallery_viewport_visible(driver):
            break
        time.sleep(0.3)
    time.sleep(0.6)

    # Switch back into tool iframe
    if not _switch_to_tool_iframe(driver, timeout_sec=15, check_abort=check_abort):
        raise RuntimeError("Không quay lại được giao diện tool Google Flow sau khi chọn ảnh.")


def _get_merged_tryon_img_info(driver: webdriver.Firefox) -> tuple[str, bool]:
    try:
        res = driver.execute_script(
            """
            const img = document.querySelector('img[alt="Ảnh ghép trang phục"]');
            if (!img) return ['', false];
            const src = (img.getAttribute('src') || img.src || '').trim();
            const loaded = Boolean(src && img.complete && img.naturalWidth > 100 && img.naturalHeight > 100);
            return [src, loaded];
            """
        )
        return (str(res[0] or "").strip(), bool(res[1]))
    except Exception:
        return ("", False)


def _download_url_with_driver_cookies(driver: webdriver.Firefox, url: str, save_path: str) -> bool:
    try:
        cookie_header = ""
        try:
            cookies = driver.get_cookies()
            cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies if c.get("name"))
        except Exception:
            cookie_header = ""
        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/161.0",
            "Referer": "https://flow.google.com/",
        }
        if cookie_header:
            headers["Cookie"] = cookie_header
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read()
        if raw and len(raw) > 2000:
            with open(save_path, "wb") as f:
                f.write(raw)
            return True
    except Exception:
        pass
    return False


def _download_blob_via_async_js(driver: webdriver.Firefox, url: str, save_path: str) -> bool:
    try:
        driver.set_script_timeout(60)
        b64 = driver.execute_async_script(
            """
            const url = arguments[0];
            const done = arguments[arguments.length - 1];
            fetch(url)
                .then(r => r.ok ? r.blob() : null)
                .then(b => {
                    if (!b || b.size < 2000) return done(null);
                    const rd = new FileReader();
                    rd.onloadend = () => {
                        const res = typeof rd.result === 'string' ? rd.result : '';
                        done(res.includes(',') ? res.split(',')[1] : null);
                    };
                    rd.onerror = () => done(null);
                    rd.readAsDataURL(b);
                })
                .catch(() => done(null));
            """,
            url,
        )
        if not b64:
            return False
        raw = base64.b64decode(b64)
        if len(raw) < 2000:
            return False
        with open(save_path, "wb") as f:
            f.write(raw)
        return True
    except Exception:
        return False


def _capture_merged_tryon_image(driver: webdriver.Firefox, save_path: str) -> bool:
    for attempt in range(3):
        try:
            img_url, img_loaded = _get_merged_tryon_img_info(driver)
            if not img_url:
                time.sleep(2)
                continue
            if img_url.startswith("data:image"):
                raw = base64.b64decode(img_url.split(",", 1)[1])
                if len(raw) > 2000:
                    with open(save_path, "wb") as f:
                        f.write(raw)
                    return True
            if img_url.startswith("blob:"):
                if _download_blob_via_async_js(driver, img_url, save_path):
                    return True
            if img_url.startswith(("http://", "https://")):
                if _download_url_with_driver_cookies(driver, img_url, save_path):
                    return True
                # Retry once using parent frame cookies if CDN requires Google session cookies
                try:
                    driver.switch_to.default_content()
                    ok = _download_url_with_driver_cookies(driver, img_url, save_path)
                    _switch_to_tool_iframe(driver, timeout_sec=10)
                    if ok:
                        return True
                except Exception:
                    _switch_to_tool_iframe(driver, timeout_sec=10)
            img_el = driver.execute_script('return document.querySelector(\'img[alt="Ảnh ghép trang phục"]\');')
            if img_el is not None and (img_loaded or attempt >= 1):
                if img_el.screenshot(save_path) and os.path.exists(save_path) and os.path.getsize(save_path) > 2000:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def _collect_dom_video_urls(driver: webdriver.Firefox) -> list[str]:
    try:
        urls = driver.execute_script(
            """
            const out = [];
            document.querySelectorAll('video').forEach(v => {
                if (v.currentSrc) out.push(v.currentSrc);
                if (v.src) out.push(v.src);
                v.querySelectorAll('source').forEach(s => { if (s.src) out.push(s.src); });
            });
            return [...new Set(out.filter(u => u && (u.startsWith('http') || u.startsWith('blob:') || u.startsWith('data:video'))))];
            """
        )
        return list(urls or [])
    except Exception:
        return []


def _wait_for_new_download(download_dir: str, before_files: set[str], timeout_sec: int = 60) -> str | None:
    deadline = time.time() + timeout_sec
    last_sizes: dict[str, tuple[int, float]] = {}
    while time.time() < deadline:
        try:
            entries = os.listdir(download_dir)
        except OSError:
            time.sleep(1.0)
            continue
        for name in entries:
            if name in before_files or name.startswith(".") or name.endswith(".part"):
                continue
            if not name.lower().endswith((".mp4", ".webm", ".mov")):
                continue
            fpath = os.path.join(download_dir, name)
            if not os.path.isfile(fpath) or os.path.exists(fpath + ".part"):
                continue
            try:
                sz = os.path.getsize(fpath)
            except OSError:
                continue
            if sz < 10000:
                continue
            prev = last_sizes.get(name)
            now = time.time()
            if prev is None or prev[0] != sz:
                last_sizes[name] = (sz, now)
                continue
            if (now - prev[1]) >= 1.5:
                return fpath
        time.sleep(1.0)
    return None


def _run_fashion_tryon_selenium(
    driver: webdriver.Firefox,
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
    download_dir: str,
    active_session: SeleniumFirefoxFlowSession,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> list[str]:
    def _hold_seconds(seconds: int, stage: str, msg: str) -> None:
        log_progress(stage, msg)
        for _ in range(seconds):
            check_abort()
            time.sleep(1)

    log_progress("CHẾ ĐỘ THỜI TRANG", "Chuyển sang tab 'Thời trang / Thử đồ AI'...")
    _click_fresh(
        driver,
        lambda: _find_visible_by_text(driver, "button", "Thời trang / Thử đồ AI"),
        retries=5,
        err_msg="Không thấy nút tab 'Thời trang / Thử đồ AI'.",
    )
    time.sleep(1.2)

    clean_age = age_group if age_group in {"Người lớn", "Trẻ em", "Người già"} else "Người lớn"
    if _find_visible_by_text(driver, "button", clean_age, exact=True) is not None:
        try:
            _click_fresh(driver, lambda: _find_visible_by_text(driver, "button", clean_age, exact=True), retries=3)
            time.sleep(0.4)
        except Exception:
            pass

    # Step 4: Upload Model photo
    check_abort()
    if not image_src or not os.path.isfile(image_src):
        raise RuntimeError("Chế độ Thời trang / Thử đồ AI cần ít nhất 1 Ảnh người mẫu.")
    def _find_model_trigger():
        return (
            driver.execute_script(
                """
                const sp = [...document.querySelectorAll('div > span')].find(s => (s.innerText || '').trim() === 'Chọn ảnh mẫu');
                if (sp) return sp.parentElement;
                return null;
                """
            )
            or _find_visible_by_text(driver, "button", "Đổi ảnh")
            or _find_visible_by_text(driver, "button", "+ Chọn ảnh")
        )

    _upload_via_flow_media_gallery(driver, _find_model_trigger, image_src, log_progress, check_abort, label="Ảnh người mẫu")

    # Step 6: Clear leftover garments from persisted session, then upload Garment photo(s)
    valid_garments = [g for g in garment_images if g and os.path.isfile(g)]
    if not valid_garments:
        raise RuntimeError("Chế độ Thời trang / Thử đồ AI cần chọn ít nhất 1 Ảnh quần áo!")

    for _ in range(8):
        try:
            removed = bool(
                driver.execute_script(
                    """
                    const cards = [...document.querySelectorAll('div')].filter(d =>
                        d.querySelector(':scope > div > span')?.innerText?.includes('Ảnh quần áo')
                    );
                    const card = cards[0];
                    if (!card) return false;
                    const btn = card.querySelector('button svg.lucide-x, button svg.lucide-trash-2')?.closest('button');
                    if (!btn) return false;
                    btn.click();
                    return true;
                    """
                )
            )
            if not removed:
                break
            time.sleep(0.25)
        except Exception:
            break

    for g_idx, g_path in enumerate(valid_garments, start=1):
        check_abort()

        def _find_garment_trigger(is_first=(g_idx == 1)):
            if is_first:
                el = driver.execute_script(
                    """
                    const sp = [...document.querySelectorAll('div > span')].find(s => (s.innerText || '').trim() === 'Chọn ảnh quần áo');
                    return sp ? sp.parentElement : null;
                    """
                )
                if el is not None:
                    return el
            return _find_visible_by_text(driver, "button", "Thêm đồ")

        _upload_via_flow_media_gallery(
            driver, _find_garment_trigger, g_path, log_progress, check_abort, label=f"Ảnh quần áo #{g_idx}"
        )

    # Confirm images accepted, then close Firefox -> hold 2s -> reopen Firefox
    for _ in range(15):
        mb = _find_visible_by_text(driver, "button", "Ghép Quần Áo Tạo Ảnh Mẫu")
        if mb is not None and not _is_button_disabled(driver, mb):
            break
        time.sleep(0.5)
    time.sleep(2.0)

    log_progress("TẮT FIREFOX SAU UPLOAD", "Upload ảnh thành công — đóng Mozilla Firefox và chờ 2s để mở lại...")
    active_session.close()
    _hold_seconds(2, "CHỜ 2S — MỞ LẠI FIREFOX", "Đang chờ 2s trước khi mở lại Mozilla Firefox Google Flow...")

    driver = active_session.ensure_open()
    check_abort()
    _open_custom_tool(driver, target_url, log_progress, check_abort, already_loaded=False)
    active_session.loaded_url = target_url

    try:
        _click_fresh(
            driver,
            lambda: _find_visible_by_text(driver, "button", "Thời trang / Thử đồ AI"),
            retries=5,
            err_msg="Không thấy tab 'Thời trang / Thử đồ AI' sau khi mở lại Firefox.",
        )
        time.sleep(1.5)
    except Exception:
        pass
    if _find_visible_by_text(driver, "button", clean_age, exact=True) is not None:
        try:
            _click_fresh(driver, lambda: _find_visible_by_text(driver, "button", clean_age, exact=True), retries=3)
            time.sleep(0.4)
        except Exception:
            pass

    # Step 7: Wait for merge button enabled -> hold 10s -> click
    prev_merged_src, _ = _get_merged_tryon_img_info(driver)
    merge_btn = None
    for _ in range(30):
        check_abort()
        merge_btn = _find_visible_by_text(driver, "button", "Ghép Quần Áo Tạo Ảnh Mẫu")
        if merge_btn is not None and not _is_button_disabled(driver, merge_btn):
            break
        time.sleep(0.5)
    if merge_btn is None or _is_button_disabled(driver, merge_btn):
        raise RuntimeError("Nút 'Ghép Quần Áo Tạo Ảnh Mẫu' vẫn bị khóa sau khi mở lại Mozilla Firefox.")

    _hold_seconds(10, "CHỜ 10S — TRƯỚC GHÉP ẢNH", "Đã mở lại dự án với ảnh đã lưu — chờ 10s trước khi bấm Ghép Quần Áo Tạo Ảnh Mẫu...")
    log_progress("BƯỚC 7 — GHÉP ẢNH", "Đang chạy 'Ghép Quần Áo Tạo Ảnh Mẫu' trên Google Flow...")
    _click_fresh(
        driver,
        lambda: _find_visible_by_text(driver, "button", "Ghép Quần Áo Tạo Ảnh Mẫu"),
        retries=5,
        err_msg="Không bấm được nút 'Ghép Quần Áo Tạo Ảnh Mẫu'",
    )

    # Step 8: Wait up to 240s (minimum 120s before same-src fallback)
    def _is_merge_busy() -> bool:
        try:
            busy = bool(
                driver.execute_script(
                    """
                    if (document.querySelector('svg.animate-spin')) return true;
                    const txt = document.body.innerText || '';
                    if (/Đang ghép|Đang tạo ảnh|Đang xử lý/i.test(txt)) return true;
                    const mb = [...document.querySelectorAll('button')].find(b => (b.innerText || '').includes('Ghép Quần Áo Tạo Ảnh Mẫu'));
                    if (mb && (mb.disabled || mb.getAttribute('aria-disabled') === 'true')) return true;
                    return false;
                    """
                )
            )
            return busy
        except Exception:
            return False

    for _ in range(10):
        check_abort()
        cs, _ = _get_merged_tryon_img_info(driver)
        if _is_merge_busy() or (cs and cs != prev_merged_src):
            break
        time.sleep(1.0)

    start_merge = time.time()
    last_log = start_merge
    merge_ready = False
    while (time.time() - start_merge) < 240:
        check_abort()
        elapsed = int(time.time() - start_merge)
        cur_src, img_loaded = _get_merged_tryon_img_info(driver)
        is_merging = _is_merge_busy()
        cv_btn = _find_visible_by_text(driver, "button", "Tạo Video Thời Trang")
        vid_ready = cv_btn is not None and not _is_button_disabled(driver, cv_btn)

        if cur_src and cur_src != prev_merged_src and img_loaded and not is_merging and vid_ready:
            time.sleep(2.5)
            merge_ready = True
            break
        if elapsed >= 120 and cur_src and img_loaded and not is_merging and vid_ready:
            time.sleep(2.5)
            merge_ready = True
            break

        if (time.time() - last_log) >= 12:
            last_log = time.time()
            mins, secs = divmod(elapsed, 60)
            log_progress("BƯỚC 8 — CHỜ ẢNH GHÉP", f"Đang chờ ảnh ghép trang phục xuất xong ({mins}p{secs:02d}s / tối đa 2–4 phút)...")
        time.sleep(3.0)

    if not merge_ready:
        raise RuntimeError("Quá thời gian chờ 'Ghép Quần Áo Tạo Ảnh Mẫu' (240s).")

    if fashion_only_image:
        merged_img_path = re.sub(r"\.mp4$", "_AnhGhep.png", save_path, flags=re.IGNORECASE)
        if merged_img_path == save_path:
            merged_img_path = save_path + "_AnhGhep.png"
        img_saved = _capture_merged_tryon_image(driver, merged_img_path)
        if not img_saved:
            raise RuntimeError("Ghép ảnh xong nhưng không lưu được file Ảnh ghép.")
        log_progress("HOÀN TẤT ẢNH GHÉP", f"Đã lưu ảnh ghép: {os.path.basename(merged_img_path)}")
        return [merged_img_path]

    log_progress("BƯỚC 8 — ẢNH GHÉP XONG", "Đã có ảnh ghép! Đang nhập Prompt chuyển động & chọn thời lượng/tỷ lệ...")

    # Set React-controlled textarea via native setter so Vietnamese diacritics are preserved 100%
    set_ok = False
    for _ in range(4):
        try:
            val_after = driver.execute_script(
                """
                const ta = document.querySelector("textarea[placeholder*='catwalk'], textarea[placeholder*='Người mẫu'], textarea");
                if (!ta) return null;
                ta.scrollIntoView({block: 'center'});
                ta.focus();
                const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
                if (setter) setter.call(ta, arguments[0]);
                else ta.value = arguments[0];
                ta.dispatchEvent(new Event('input', { bubbles: true }));
                ta.dispatchEvent(new Event('change', { bubbles: true }));
                return ta.value;
                """,
                prompt_text,
            )
            if val_after is not None and val_after.strip() == prompt_text.strip():
                set_ok = True
                break
        except Exception:
            pass
        time.sleep(0.4)
    if not set_ok:
        prompt_box = driver.execute_script(
            "return document.querySelector(\"textarea[placeholder*='catwalk'], textarea[placeholder*='Người mẫu'], textarea\");"
        )
        if prompt_box is None:
            raise RuntimeError("Không tìm thấy ô nhập Prompt chuyển động.")
        _click_element(driver, prompt_box)
        prompt_box.send_keys(Keys.CONTROL, "a")
        prompt_box.send_keys(Keys.BACKSPACE)
        prompt_box.send_keys(prompt_text)
    time.sleep(0.5)

    clean_dur = duration if duration in {"8s", "16s", "24s", "32s"} else "8s"
    clean_ratio = aspect_ratio if aspect_ratio in {"9:16", "16:9"} else "9:16"
    try:
        _click_fresh(driver, lambda: _find_visible_by_text(driver, "button", clean_dur, exact=True), retries=4)
        time.sleep(0.35)
    except Exception:
        pass
    try:
        _click_fresh(driver, lambda: _find_visible_by_text(driver, "button", clean_ratio, exact=True), retries=4)
        time.sleep(0.35)
    except Exception:
        pass

    # Step 9: Verify merged image & options ready -> hold 10s -> click Tạo Video
    cur_src_check, _ = _get_merged_tryon_img_info(driver)
    if not cur_src_check:
        raise RuntimeError("Chưa thấy ảnh ghép trang phục hiển thị — dừng trước khi bấm Tạo Video.")
    create_vid_btn = _find_visible_by_text(driver, "button", "Tạo Video Thời Trang")
    if create_vid_btn is None or _is_button_disabled(driver, create_vid_btn):
        raise RuntimeError("Nút 'Tạo Video Thời Trang' vẫn bị khóa trước khi bấm.")

    _hold_seconds(
        10,
        "CHỜ 10S — TRƯỚC TẠO VIDEO",
        f"Ảnh ghép đã xong & đã chọn đủ thông số ({clean_dur}, {clean_ratio}) — chờ 10s trước khi bấm Tạo Video...",
    )

    urls_before = set(_collect_dom_video_urls(driver))
    had_dl_before = _find_visible_by_text(driver, "button", "Tải MP4") is not None
    files_before = set(os.listdir(download_dir)) if os.path.isdir(download_dir) else set()

    _click_fresh(
        driver,
        lambda: _find_visible_by_text(driver, "button", "Tạo Video Thời Trang"),
        retries=5,
        err_msg="Không bấm được nút 'Tạo Video Thời Trang'",
    )
    log_progress("BƯỚC 9-10 — ĐANG TẠO VIDEO", f"Đã bấm Tạo Video Thời Trang ({clean_dur}, {clean_ratio}) — có thể mất ~3–6 phút...")

    def _is_render_busy() -> bool:
        try:
            return bool(
                driver.execute_script(
                    """
                    if (document.querySelector('svg.animate-spin')) return true;
                    const txt = document.body.innerText || '';
                    if (/Đang tải video kết quả|Đang tạo|Đang ghép|Đang mở rộng|Đang xử lý/i.test(txt)) return true;
                    const cb = [...document.querySelectorAll('button')].find(b => (b.innerText || '').includes('Tạo Video Thời Trang'));
                    if (cb && (cb.disabled || cb.getAttribute('aria-disabled') === 'true')) return true;
                    return false;
                    """
                )
            )
        except Exception:
            return False

    saw_loading = False
    for _ in range(12):
        if _is_render_busy():
            saw_loading = True
            break
        time.sleep(1.0)

    # Step 10: Wait for render (10m for 8s/16s, 15m for 24s/32s)
    start_vid = time.time()
    last_vid_log = start_vid
    max_wait = 900 if clean_dur in {"24s", "32s"} else 600
    found_url: str | None = None
    found_dl = False
    while (time.time() - start_vid) < max_wait:
        check_abort()
        elapsed = int(time.time() - start_vid)
        busy = _is_render_busy()
        if busy:
            saw_loading = True
        new_urls = [u for u in _collect_dom_video_urls(driver) if u not in urls_before]
        dl_btn = _find_visible_by_text(driver, "button", "Tải MP4", pick_last=True)

        if not busy:
            if new_urls and dl_btn is not None:
                found_url = new_urls[-1]
                found_dl = True
                time.sleep(1.5)
                break
            if dl_btn is not None and (saw_loading or not had_dl_before or elapsed >= 20):
                found_dl = True
                if new_urls:
                    found_url = new_urls[-1]
                time.sleep(1.5)
                break
            if new_urls and elapsed >= 15:
                found_url = new_urls[-1]
                time.sleep(2.0)
                break

        if (time.time() - last_vid_log) >= 15:
            last_vid_log = time.time()
            mins, secs = divmod(elapsed, 60)
            log_progress("BƯỚC 10 — CHỜ RENDER", f"Google Flow đang tạo video ({mins}p{secs:02d}s)...")
        time.sleep(3.0)

    # Step 11: Download MP4 (watch download_dir, plus ~/Downloads fallback + blob/http fallback)
    check_abort()
    log_progress("BƯỚC 11 — TẢI MP4", f"Đã có video! Đang bấm 'Tải MP4' lưu về {os.path.basename(save_path)}...")
    home_dl_dir = os.path.expanduser("~/Downloads")
    home_before = set(os.listdir(home_dl_dir)) if os.path.isdir(home_dl_dir) else set()
    saved = False
    if found_dl:
        try:
            _click_fresh(driver, lambda: _find_visible_by_text(driver, "button", "Tải MP4", pick_last=True), retries=4)
            new_file = _wait_for_new_download(download_dir, files_before, timeout_sec=60)
            if not new_file and os.path.isdir(home_dl_dir):
                new_file = _wait_for_new_download(home_dl_dir, home_before, timeout_sec=8)
            if new_file:
                shutil.move(new_file, save_path)
                saved = os.path.exists(save_path) and os.path.getsize(save_path) > 10000
        except Exception:
            pass

    if not saved:
        latest = [u for u in _collect_dom_video_urls(driver) if u not in urls_before]
        cand = found_url or (latest[-1] if latest else None)
        if cand:
            if cand.startswith("blob:"):
                saved = _download_blob_via_async_js(driver, cand, save_path)
            elif cand.startswith(("http://", "https://")):
                saved = _download_url_with_driver_cookies(driver, cand, save_path)

    if not saved:
        raise RuntimeError("Không tải được file MP4 từ nút 'Tải MP4' trên Mozilla Firefox.")

    log_progress("HOÀN TẤT", f"Đã tải xong video: {os.path.basename(save_path)}")
    return [save_path]


def generate_flow_video_batch_selenium(
    image_src: str,
    prompts: list[str],
    base_output_name: str,
    *,
    flow_url: str = DEFAULT_FLOW_URL,
    flow_mode: str = "fashion_tryon",
    aspect_ratio: str = "9:16",
    garment_images: list[str] | None = None,
    age_group: str = "Người lớn",
    duration: str = "8s",
    fashion_only_image: bool = False,
    progress_callback: Callable[[str, str], None] | None = None,
    check_cancel_callback: Callable[[], bool] | None = None,
    session: SeleniumFirefoxFlowSession | None = None,
) -> dict[str, Any]:
    """Generate Affiliate video/image on Google Flow via Selenium + official Mozilla Firefox."""
    def log_progress(status: str, note: str, current_file: str = "") -> None:
        prefix = f"[{current_file}] " if current_file else "[GOOGLE FLOW] "
        print(f"\n{prefix}[{status}] {note}")
        if progress_callback:
            progress_callback(status, note)

    def check_abort() -> None:
        if check_cancel_callback and check_cancel_callback():
            raise RuntimeError("USER_CANCEL")

    download_dir = os.path.join(AFFILIATE_ROOT, "assets", "downloads")
    os.makedirs(download_dir, exist_ok=True)
    target_url = str(flow_url or DEFAULT_FLOW_URL).strip() or DEFAULT_FLOW_URL
    clean_prompts = [re.sub(r"[^\u0000-\uFFFF]", "", str(p or "")).strip() for p in (prompts or []) if str(p or "").strip()]

    owns_session = session is None
    active_session = session or SeleniumFirefoxFlowSession(DEFAULT_FIREFOX_PROFILE_DIR, download_dir)
    reusing = not owns_session and active_session.is_alive() and active_session.loaded_url == target_url

    log_progress(
        "MỞ GOOGLE FLOW",
        f"{'Tái sử dụng' if reusing else 'Khởi động'} Mozilla Firefox (Selenium) → {target_url}",
    )

    try:
        driver = active_session.ensure_open()
        check_abort()
        save_path = os.path.join(download_dir, base_output_name)
        _open_custom_tool(driver, target_url, log_progress, check_abort, already_loaded=reusing)
        active_session.loaded_url = target_url

        if flow_mode != "fashion_tryon":
            raise RuntimeError(
                "Selenium + Mozilla Firefox hiện đang hỗ trợ chế độ 'Thời trang / Thử đồ AI'. "
                "Hãy chọn tab 'Thời trang / Thử đồ AI' (hoặc chuyển nút gạt sang 'Chrome cũ' cho Quảng cáo Sản phẩm 4 bước)."
            )

        motion_prompt = (
            clean_prompts[0]
            if clean_prompts
            else "Người mẫu bước đi tự tin, xoay nhẹ người khoe trọn form dáng trang phục, ánh sáng studio chuyên nghiệp."
        )
        files = _run_fashion_tryon_selenium(
            driver,
            target_url=target_url,
            image_src=image_src,
            garment_images=list(garment_images or []),
            prompt_text=motion_prompt,
            age_group=age_group,
            duration=duration,
            aspect_ratio=aspect_ratio,
            fashion_only_image=bool(fashion_only_image),
            save_path=save_path,
            download_dir=download_dir,
            active_session=active_session,
            log_progress=log_progress,
            check_abort=check_abort,
        )
        return {"status": "success", "files": files}
    except Exception as exc:
        msg = str(exc)
        if msg == "USER_CANCEL":
            log_progress("ĐÃ HỦY", "Đã dừng tiến trình Mozilla Firefox theo yêu cầu.")
        else:
            log_progress("LỖI FLOW", msg)
        return {"status": "error", "message": msg}
    finally:
        if owns_session:
            active_session.close()
