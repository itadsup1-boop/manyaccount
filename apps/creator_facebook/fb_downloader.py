#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════
  Facebook News Auto Remix — Video Downloader
  Tải video Facebook: yt-dlp (thử trước) → Playwright (fallback)
═══════════════════════════════════════════════════════
"""

import json
import os
import shutil
import sys
import uuid
import hashlib
import subprocess
from pathlib import Path

import requests

from shared.core.ffmpeg_utils import ffmpeg_command, ffprobe_command
from apps.creator_facebook.facebook_pipeline.auth import (
    NETSCAPE_COOKIE_PATH,
    STORAGE_STATE_PATH,
    chromium_launch_options,
    get_netscape_cookie_path,
    get_storage_state_path,
)
from apps.creator_facebook.facebook_pipeline.dash_download import download_dash_video

DOWNLOAD_DIR = os.path.join(os.path.dirname(__file__), "temp", "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

MIN_SOURCE_DIMENSION = 360  # reject corrupt/HTML-error/extremely low-res downloads.


def _is_tiktok_url(url: str) -> bool:
    """Nhận diện cả link TikTok đầy đủ và link rút gọn vt.tiktok.com."""
    value = str(url or "").lower()
    return "tiktok.com" in value


def _resolve_ytdlp_bin() -> str:
    """Ưu tiên yt-dlp trong cùng venv Python hiện tại, fallback sang PATH."""
    venv_bin = Path(sys.executable).resolve().parent / "yt-dlp"
    if venv_bin.exists():
        return str(venv_bin)
    return shutil.which("yt-dlp") or "yt-dlp"


def _probe_video_info(path: str) -> tuple[bool, str]:
    """Kiểm tra file video hợp lệ bằng ffprobe và trả về (ok, detail_reason)."""
    if not path or not os.path.exists(path):
        return False, "file không tồn tại"
    size = os.path.getsize(path)
    if size < 1024:
        return False, f"file quá nhỏ ({size} bytes)"
    try:
        probe = subprocess.run(
            ffprobe_command(
                "-v", "error", "-show_entries",
                "format=duration:stream=codec_type,width,height",
                "-of", "json", path,
            ),
            capture_output=True, text=True, timeout=30,
        )
        if probe.returncode != 0:
            return False, f"ffprobe lỗi ({(probe.stderr or '').strip()[:120]})"
        data = json.loads(probe.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        return False, f"ffprobe exception ({exc})"

    streams = data.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        return False, "không có video stream"
    try:
        width = int(video_stream.get("width") or 0)
        height = int(video_stream.get("height") or 0)
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        return False, "metadata width/height/duration không hợp lệ"
    if min(width, height) < MIN_SOURCE_DIMENSION:
        return False, f"độ phân giải quá thấp ({width}x{height} < {MIN_SOURCE_DIMENSION}p)"
    if duration <= 0:
        return False, f"thời lượng bằng 0 ({duration}s)"
    return True, f"{width}x{height}, {duration:.1f}s"


def _verify_downloaded_video(path: str) -> bool:
    """Reject files that aren't actually decodable video before they enter the
    pipeline (HTML error pages saved as .mp4, truncated downloads, near-zero
    resolution sources). This is a cheap ffprobe check, not a full decode."""
    ok, _ = _probe_video_info(path)
    return ok


def _ensure_h264_mp4(result: dict | None) -> dict | None:
    """Chuyển video nguồn AV1/VP9/HEVC sang H.264 (yuv420p) để OpenCV, LogoDetector và ChatGPT Vision đọc được 100%."""
    if not result or not result.get("path") or not os.path.exists(result["path"]):
        return result
    path = result["path"]
    try:
        probe = subprocess.run(
            ffprobe_command(
                "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=codec_name",
                "-of", "default=noprint_wrappers=1:nokey=1", path,
            ),
            capture_output=True, text=True, timeout=15,
        )
        codec = (probe.stdout or "").strip().lower()
    except Exception:
        return result

    if not codec or codec == "h264":
        return result

    tmp_path = f"{path}.h264.mp4"
    print(f"   🔄 Nguồn dùng codec '{codec}' (OpenCV/ChatGPT dễ lỗi giải mã) → chuyển sang H.264...")
    try:
        conv = subprocess.run(
            ffmpeg_command(
                "-y", "-i", path,
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+faststart",
                tmp_path,
            ),
            capture_output=True, text=True, timeout=180,
        )
        if conv.returncode == 0 and _verify_downloaded_video(tmp_path):
            os.replace(tmp_path, path)
            new_size = os.path.getsize(path)
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            result["hash"] = h.hexdigest()
            result["size"] = new_size
            print(f"   ✅ Đã chuyển sang H.264 ({new_size / (1024 * 1024):.1f}MB)")
            return result
    except Exception as exc:
        print(f"   ⚠️ Chuyển đổi H.264 lỗi ({exc}), giữ nguyên file gốc.")
    if os.path.exists(tmp_path):
        try:
            os.remove(tmp_path)
        except OSError:
            pass
    return result


def download_video(
    video_url: str,
    video_id: str,
    *,
    source_type: str = "page",
    channel_id: str | None = None,
) -> dict | None:
    """
    Tải video Facebook hoặc TikTok gửi từ Telegram.
    Trả về {"path": "/path/to/file.mp4", "hash": "sha256...", "size": bytes} hoặc None.
    """
    # Telegram cho phép gửi link TikTok trực tiếp. Không đưa link này qua
    # Playwright/Facebook: trang TikTok không có data-video-id của Facebook và
    # sẽ luôn kết thúc bằng "Download thất bại" dù mạng vẫn hoạt động.
    channel_kwargs = {"channel_id": channel_id} if channel_id else {}
    if _is_tiktok_url(video_url):
        print("   ↳ Nhận diện nguồn TikTok: dùng TikWM, dự phòng yt-dlp...")
        result = _download_tiktok_via_tikwm(video_url, video_id)
        if result:
            return _ensure_h264_mp4(result)
        result = _download_ytdlp(video_url, video_id, **channel_kwargs)
        if result:
            return _ensure_h264_mp4(result)
        print("   ❌ Không tải được TikTok qua TikWM hoặc yt-dlp.")
        return None

    # URL bài trong Group chứa nhiều player/gợi ý. yt-dlp có thể báo thành công
    # nhưng lấy nhầm video khác trên trang, nên Group phải bám đúng data-video-id.
    if source_type == "group":
        print("   ↳ Group: dùng Playwright theo đúng video_id...")
        return _ensure_h264_mp4(
            _download_playwright(video_url, video_id, require_target=True, **channel_kwargs)
        )

    # Page: ưu tiên yt-dlp DASH HD (có cookie → tự retry không cookie nếu cookie lỗi)
    result = _download_ytdlp(video_url, video_id, **channel_kwargs)
    if result:
        return _ensure_h264_mp4(result)

    # Fallback 1: Playwright trực tiếp bằng phiên Facebook đã đăng nhập (nhanh & ổn định hơn web bên thứ 3)
    print("   ↳ yt-dlp thất bại, thử Playwright trực tiếp bằng phiên Facebook...")
    result = _download_playwright(video_url, video_id, **channel_kwargs)
    if result:
        return _ensure_h264_mp4(result)

    # Fallback 2 (cuối cùng): Tecniincas với timeout ngắn để tránh treo luồng
    print("   ↳ Playwright thất bại, thử dự phòng cuối qua Tecniincas...")
    return _ensure_h264_mp4(_download_via_tecniincas(video_url, video_id))


def _download_tiktok_via_tikwm(video_url: str, video_id: str) -> dict | None:
    """Tải TikTok qua TikWM rồi kiểm tra file bằng ffprobe.

    TikTok thường thay đổi response HTML khiến yt-dlp không trích xuất được
    link. TikWM trả về URL CDN MP4 trực tiếp và xử lý được cả vt.tiktok.com.
    """
    uid = uuid.uuid4().hex[:8]
    output_path = os.path.join(DOWNLOAD_DIR, f"tt_{video_id}_{uid}.mp4")
    timeout = float(os.environ.get("TIKWM_TIMEOUT_SECONDS", "30"))
    headers = {"User-Agent": "Mozilla/5.0"}

    try:
        response = requests.post(
            os.environ.get("TIKWM_API_URL", "https://www.tikwm.com/api/"),
            data={"url": video_url, "hd": 1},
            headers=headers,
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict) or payload.get("code") != 0:
            print(f"   ❌ TikWM không trả dữ liệu video: {str(payload)[:180]}")
            return None

        media_urls = [data.get("hdplay"), data.get("play")]
        media_urls = [str(url).strip() for url in media_urls if str(url or "").startswith("http")]
        if not media_urls:
            print("   ❌ TikWM không trả URL CDN MP4.")
            return None

        for media_url in media_urls:
            try:
                with requests.get(
                    media_url,
                    stream=True,
                    headers={**headers, "Referer": "https://www.tiktok.com/"},
                    timeout=max(timeout, 60),
                ) as media_response:
                    media_response.raise_for_status()
                    with open(output_path, "wb") as output:
                        for chunk in media_response.iter_content(chunk_size=1024 * 1024):
                            if chunk:
                                output.write(chunk)
                if _verify_downloaded_video(output_path):
                    size = os.path.getsize(output_path)
                    print(f"   ✅ TikWM downloaded: {size / 1024 / 1024:.1f}MB")
                    return {
                        "path": output_path,
                        "hash": _compute_hash(output_path),
                        "size": size,
                        "title": str(data.get("title") or "").strip(),
                    }
            except (OSError, requests.RequestException) as error:
                print(f"   ⚠️ TikWM CDN lỗi: {str(error)[:160]}")
            if os.path.exists(output_path):
                os.remove(output_path)

    except (OSError, ValueError, requests.RequestException) as error:
        print(f"   ❌ TikWM lỗi: {type(error).__name__}: {str(error)[:180]}")
    finally:
        if os.path.exists(output_path) and not _verify_downloaded_video(output_path):
            os.remove(output_path)
    return None


def _download_ytdlp(
    video_url: str,
    video_id: str,
    *,
    channel_id: str | None = None,
) -> dict | None:
    ytdlp_bin = _resolve_ytdlp_bin()
    cookie_file = str(get_netscape_cookie_path(channel_id, fallback_to_shared=True))
    has_cookie = os.path.exists(cookie_file)

    # Thử tối đa 2 lượt:
    # 1) Dùng DASH HD (video+audio tách luồng của Facebook) kèm cookie nếu có
    # 2) Nếu thất bại do cookie hết hạn/checkpoint → tự thử lại KHÔNG cookie (video public tải rất mượt)
    attempts: list[tuple[str, list[str]]] = []
    if has_cookie:
        attempts.append(("có cookie", ["--cookies", cookie_file]))
    attempts.append(("không cookie", []))

    # Ưu tiên DASH HD (tránh lỗi progressive sd/hd bị hỏng hoặc <360p của Facebook)
    format_selector = (
        "bestvideo[vcodec^=avc1][height>=360]+bestaudio[ext=m4a]/"
        "bestvideo[height>=360]+bestaudio/"
        "best[height>=360][ext=mp4]/"
        "bestvideo+bestaudio/"
        "best[ext=mp4]/best"
    )

    for label, cookie_arg in attempts:
        uid = uuid.uuid4().hex[:8]
        output_path = os.path.join(DOWNLOAD_DIR, f"fb_{video_id}_{uid}.mp4")
        try:
            print(f"   📥 [yt-dlp | {label}] {video_url}")
            cmd = [
                ytdlp_bin,
                "--no-warnings",
                "--no-check-certificates",
                "--no-simulate",
                "--retries", "2",
                "--fragment-retries", "3",
                *cookie_arg,
                "--print", "%(title)s ||| %(description)s",
                "-f", format_selector,
                "--merge-output-format", "mp4",
                "--socket-timeout", "30",
                "--max-filesize", "200M",
                "-o", output_path,
                video_url,
            ]

            res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

            title_extracted = ""
            if res.stdout:
                raw_meta = " ".join(
                    l.strip() for l in res.stdout.strip().split("\n") if l.strip()
                ).strip()
                if " ||| " in raw_meta:
                    t_part, d_part = raw_meta.split(" ||| ", 1)
                    t_part = t_part.strip()
                    d_part = "" if d_part.strip() in {"NA", "None"} else d_part.strip()
                    # Trên Facebook Reels, title thường chỉ là "244K views | ..." trong khi description có full caption
                    if d_part and len(d_part) > len(t_part):
                        title_extracted = d_part[:1000]
                    elif t_part and t_part not in {"NA", "None"}:
                        title_extracted = t_part[:1000]
                elif raw_meta and raw_meta not in {"NA", "None"}:
                    title_extracted = raw_meta[:1000]

            ok, detail = _probe_video_info(output_path)
            if not ok:
                err_tail = (res.stderr or "").strip().splitlines()[-1] if (res.stderr or "").strip() else ""
                print(
                    f"   ❌ yt-dlp ({label}) không hợp lệ: {detail}"
                    + (f" | stderr: {err_tail[:160]}" if err_tail else "")
                )
                if os.path.exists(output_path):
                    os.remove(output_path)
                continue

            size = os.path.getsize(output_path)
            file_hash = _compute_hash(output_path)
            print(f"   ✅ Downloaded ({label}, {detail}): {size / 1024 / 1024:.1f}MB")
            return {"path": output_path, "hash": file_hash, "size": size, "title": title_extracted}

        except Exception as e:
            print(f"   ⚠️ yt-dlp ({label}) lỗi: {str(e)[:200]}")
            if os.path.exists(output_path):
                os.remove(output_path)

    return None


def _download_playwright(
    video_url: str,
    video_id: str,
    *,
    require_target: bool = False,
    channel_id: str | None = None,
) -> dict | None:
    uid = uuid.uuid4().hex[:8]
    output_path = os.path.join(DOWNLOAD_DIR, f"fb_{video_id}_{uid}.mp4")

    try:
        from playwright.sync_api import sync_playwright
        import requests

        print(f"   📥 [Playwright] {video_url}")

        with sync_playwright() as p:
            browser = p.chromium.launch(**chromium_launch_options(headless=True))

            cookie_path = str(get_storage_state_path(channel_id, fallback_to_shared=True))
            ctx_opts = {"user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36"}
            if os.path.exists(cookie_path):
                ctx_opts["storage_state"] = cookie_path

            context = browser.new_context(**ctx_opts)
            page = context.new_page()

            # Facebook thường trả video/audio DASH thành nhiều byte-range.
            media_urls = []

            def handle_response(response):
                url = response.url
                ct = response.headers.get("content-type", "")
                if ("video/" in ct or ".mp4" in url) and "thumbnail" not in url and "preview" not in url and "tiktok_web_login_static" not in url:
                    media_urls.append(url)

            page.on("response", handle_response)

            page.goto(video_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(5000)

            # Ưu tiên phát đúng player của video đang xử lý (loại trừ video trong bình luận hoặc bài chỉ có ảnh).
            target_metrics = {}
            try:
                target_metrics = page.evaluate(
                    """
                    async ({ videoId }) => {
                      const isCommentOrSidebar = el => Boolean(
                        el.closest('[aria-label*="Bình luận" i], [aria-label*="Comment" i], [aria-label*="Phản hồi" i], [aria-label*="Reply" i], [role="complementary"], aside')
                      );
                      const isRealVideo = v => {
                        if (!v || isCommentOrSidebar(v)) return false;
                        const rect = typeof v.getBoundingClientRect === 'function'
                          ? v.getBoundingClientRect()
                          : { width: 0, height: 0 };
                        if (rect.width > 0 && rect.height > 0 && (rect.width < 120 || rect.height < 120)) {
                          return false;
                        }
                        return true;
                      };

                      const marker = document.querySelector(`[data-video-id="${videoId}"]`);
                      let video = marker && (
                        marker.matches('video')
                          ? marker
                          : marker.querySelector('video') ||
                            marker.closest('[aria-posinset], [role="article"]')?.querySelector('video')
                      );
                      if (video && !isRealVideo(video)) {
                        video = null;
                      }
                      if (!video) {
                        const mainVideos = Array.from(document.querySelectorAll('video')).filter(isRealVideo);
                        if (mainVideos.length === 1) {
                          video = mainVideos[0];
                        }
                      }
                      if (!video) return { found: false, photo_only: true };
                      video.muted = true;
                      try { await video.play(); } catch (_) {}
                      return {
                        found: true,
                        duration: Number(video.duration || 0),
                        width: Number(video.videoWidth || 0),
                        height: Number(video.videoHeight || 0),
                      };
                    }
                    """,
                    {"videoId": str(video_id)},
                ) or {}
                page.wait_for_timeout(5000)
            except Exception:
                pass

            if require_target and not target_metrics.get("found"):
                browser.close()
                print(f"   ❌ Bỏ qua bài viết (chỉ có ảnh hoặc không có video hợp lệ trong thân bài, video_id={video_id})")
                return None
            if target_metrics.get("found"):
                print(
                    "   🎯 Player đích: "
                    f"{int(target_metrics.get('width') or 0)}x"
                    f"{int(target_metrics.get('height') or 0)}, "
                    f"{float(target_metrics.get('duration') or 0):.1f}s"
                )

            # Fallback cho video progressive có src HTTP trực tiếp.
            if not media_urls:
                direct_url = page.evaluate("""
                    () => {
                        const videos = document.querySelectorAll('video');
                        for (const v of videos) {
                            if (v.src && v.src.startsWith('http') && !v.src.includes('blob:'))
                                return v.src;
                            const source = v.querySelector('source');
                            if (source && source.src && source.src.startsWith('http'))
                                return source.src;
                        }
                        return '';
                    }
                """) or ""
                if direct_url:
                    media_urls.append(direct_url)

            # Lưu cookie để dùng cho requests
            playwright_cookies = context.cookies()
            cookie_dict = {c["name"]: c["value"] for c in playwright_cookies}
            
            browser.close()

            if not media_urls:
                print("   ❌ Không tìm thấy URL video")
                return None

            print(f"   🔗 Found: {len(media_urls)} luồng media Facebook")
            headers = {
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36",
                "Referer": "https://www.facebook.com/",
                "Accept": "*/*"
            }
            downloaded = download_dash_video(
                media_urls,
                output_path,
                headers=headers,
                cookies=cookie_dict,
                target_metrics=target_metrics,
            )

            if not downloaded or not _verify_downloaded_video(output_path):
                print("   ❌ File tải về không phải video hợp lệ (hỏng/độ phân giải quá thấp).")
                if os.path.exists(output_path):
                    os.remove(output_path)
                return None

            size = os.path.getsize(output_path)
            file_hash = _compute_hash(output_path)

            print(f"   ✅ Downloaded: {size / 1024 / 1024:.1f}MB")
            return {"path": output_path, "hash": file_hash, "size": size}

    except Exception as e:
        print(f"   ❌ Playwright download lỗi: {str(e)[:200]}")
        if os.path.exists(output_path):
            os.remove(output_path)
        return None


def _compute_hash(filepath: str) -> str:
    sha = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            sha.update(chunk)
    return sha.hexdigest()

def _download_via_tecniincas(video_url: str, video_id: str) -> dict | None:
    uid = uuid.uuid4().hex[:8]
    output_path = os.path.join(DOWNLOAD_DIR, f"fb_{video_id}_{uid}.mp4")

    try:
        from playwright.sync_api import sync_playwright

        print(f"   📥 [Tecniincas] {video_url}")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            context = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
            page = context.new_page()

            page.goto("https://tecniincas.com.co/vi-vn/", wait_until="domcontentloaded", timeout=30000)
            page.fill('input#url', video_url)
            page.click('button.btn.btn-primary:has-text("TẢI XUỐNG")')

            # Wait for processing...
            try:
                page.wait_for_selector('button.download-btn-result.mp4', timeout=25000)
            except Exception:
                print("   ❌ Tecniincas timeout (quá thời gian xử lý)")
                browser.close()
                return None

            # Get video title
            title_text = ""
            title_el = page.locator('p.video-title')
            if title_el.count() > 0:
                title_text = title_el.first.inner_text().strip()

            print("   ⏳ Đang tải video từ Tecniincas...")
            with page.expect_download(timeout=60000) as download_info:
                page.click('button.download-btn-result.mp4')
            
            download = download_info.value
            download.save_as(output_path)
            
            browser.close()

            if not _verify_downloaded_video(output_path):
                print("   ❌ File tải về không phải video hợp lệ (hỏng/độ phân giải quá thấp).")
                if os.path.exists(output_path):
                    os.remove(output_path)
                return None

            size = os.path.getsize(output_path)
            file_hash = _compute_hash(output_path)

            print(f"   ✅ Downloaded via Tecniincas: {size / 1024 / 1024:.1f}MB")
            return {"path": output_path, "hash": file_hash, "size": size, "title": title_text}

    except Exception as e:
        print(f"   ❌ Tecniincas lỗi: {str(e)[:200]}")
        if os.path.exists(output_path):
            os.remove(output_path)
        return None
