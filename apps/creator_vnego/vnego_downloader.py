"""Download HD MP4 videos from VnExpress VNE-GO encrypted HLS (.m3u8 + v.key) streams."""

from __future__ import annotations

import hashlib
import os
import subprocess
import uuid
from typing import Any

import requests

from apps.creator_vnego.vnego_crawler import _to_hd_m3u8
from shared.core.ffmpeg_utils import ffmpeg_command, ffprobe_command

VNE_HEADERS = (
    "Referer: https://vnexpress.net/\r\n"
    "Origin: https://vnexpress.net\r\n"
    "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36\r\n"
)


def _sniff_m3u8_from_article_url(article_url: str) -> tuple[str, str]:
    """Fallback: open VnExpress article URL in headless Playwright to sniff its `.m3u8` URL."""
    if not article_url or "vnexpress.net" not in article_url:
        return "", ""
    from playwright.sync_api import sync_playwright

    found: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        page.on("request", lambda r: found.append(r.url) if ".m3u8" in r.url and "vnecdn.net" in r.url else None)
        try:
            page.goto(article_url, wait_until="domcontentloaded", timeout=35000)
            page.wait_for_timeout(4500)
        except Exception:
            pass
        finally:
            context.close()
            browser.close()

    hd_url = ""
    master_url = ""
    for u in found:
        if "/mp4//" in u and "index-v1-a1.m3u8" in u:
            hd_url = u
        elif "/vne/master.m3u8" in u:
            master_url = u
            if not hd_url:
                hd_url = _to_hd_m3u8(u)
    if not hd_url and found:
        hd_url = found[-1]
    return hd_url, master_url


def _probe_video_meta(mp4_path: str) -> dict[str, Any] | None:
    if not os.path.isfile(mp4_path) or os.path.getsize(mp4_path) < 100_000:
        return None
    try:
        res = subprocess.run(
            ffprobe_command(
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height,duration",
                "-of", "default=noprint_wrappers=1",
                mp4_path,
            ),
            capture_output=True,
            text=True,
            timeout=20,
        )
        if res.returncode != 0:
            return None
        meta: dict[str, str] = {}
        for line in res.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                meta[k.strip()] = v.strip()
        width = int(float(meta.get("width", 0) or 0))
        height = int(float(meta.get("height", 0) or 0))
        duration = float(meta.get("duration", 0) or 0)
        if width <= 0 or height <= 0:
            return None
        if duration <= 0:
            fmt_res = subprocess.run(
                ffprobe_command(
                    "-v", "error",
                    "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1",
                    mp4_path,
                ),
                capture_output=True,
                text=True,
                timeout=15,
            )
            try:
                duration = float(fmt_res.stdout.strip() or 0)
            except ValueError:
                duration = 0.0
        # C01: Reject corrupted/empty files with non-positive duration
        if duration <= 0.1:
            return None
        return {"width": width, "height": height, "duration": round(duration, 2)}
    except Exception:
        return None


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _build_hls_headers(item: dict[str, Any]) -> str:
    ref = str(item.get("referer") or "").strip()
    if not ref:
        portal = str(item.get("source_portal") or "").lower()
        url_s = str(item.get("url") or "").lower()
        if "tuoitre" in portal or "tuoitre.vn" in url_s:
            ref = "https://tuoitre.vn/"
        elif "dantri" in portal or "dantri.com.vn" in url_s:
            ref = "https://dantri.com.vn/"
        else:
            ref = "https://vnexpress.net/"
    origin = ref.rstrip("/")
    return (
        f"Referer: {ref}\r\n"
        f"Origin: {origin}\r\n"
        "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36\r\n"
    )


def _download_direct_mp4(mp4_url: str, out_path: str, referer: str) -> bool:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Referer": referer or "https://tuoitre.vn/",
    }
    try:
        with requests.get(mp4_url, headers=headers, stream=True, timeout=(20, 180)) as resp:
            if resp.status_code != 200:
                print(f"      ⚠️ Tải MP4 trực tiếp HTTP {resp.status_code}: {mp4_url[:80]}")
                return False
            with open(out_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=1024 * 512):
                    if chunk:
                        fh.write(chunk)
        return os.path.isfile(out_path) and os.path.getsize(out_path) >= 100_000
    except Exception as dl_err:
        print(f"      ⚠️ Lỗi tải MP4 trực tiếp ({mp4_url[:80]}): {dl_err}")
        return False


def download_vnego_video(item: dict[str, Any], output_dir: str) -> dict[str, Any] | None:
    """Download a newspaper short video (VnExpress VNE-GO, Dân Trí DT360, or Tuổi Trẻ Video)."""
    os.makedirs(output_dir, exist_ok=True)
    portal = str(item.get("source_portal") or "vnego")
    vid = str(item.get("vid") or item.get("aid") or uuid.uuid4().hex[:8])
    out_path = os.path.join(output_dir, f"{portal}_{vid}_{uuid.uuid4().hex[:6]}.mp4")
    hls_headers = _build_hls_headers(item)

    # 1. Direct MP4 download (Tuổi Trẻ Video, v.v.)
    direct_mp4 = str(item.get("mp4_url") or "").strip()
    if direct_mp4:
        referer = str(item.get("referer") or "https://tuoitre.vn/")
        if _download_direct_mp4(direct_mp4, out_path, referer):
            meta = _probe_video_meta(out_path)
            if meta:
                size_mb = os.path.getsize(out_path) / (1024 * 1024)
                label = item.get("source_label") or portal
                print(
                    f"      ✅ Đã tải [{label}] MP4 trực tiếp: {meta['width']}x{meta['height']}, "
                    f"{meta['duration']}s, {size_mb:.2f}MB"
                )
                return {
                    "path": out_path,
                    "hash": _file_sha256(out_path),
                    "title": item.get("title", ""),
                    **meta,
                }
        if os.path.exists(out_path):
            try:
                os.remove(out_path)
            except OSError:
                pass

    # 2. HLS (.m3u8) download (VnExpress VNE-GO, Dân Trí DT360)
    candidates: list[str] = []
    for u in (item.get("hd_m3u8"), item.get("master_m3u8")):
        if u and str(u).strip() not in candidates:
            candidates.append(str(u).strip())

    if not candidates and item.get("url") and "vnexpress.net" in str(item.get("url")):
        print(f"      🔎 Chưa có link .m3u8 từ feed → mở bài gốc để bắt luồng video...")
        hd, master = _sniff_m3u8_from_article_url(str(item["url"]))
        for u in (hd, master):
            if u and u not in candidates:
                candidates.append(u)

    if not candidates:
        print(f"      ❌ Không tìm được link video (.mp4/.m3u8) cho video [{portal}] này.")
        return None

    for hls_url in candidates:
        cmd = ffmpeg_command(
            "-y",
            "-headers", hls_headers,
            "-i", hls_url,
            "-c", "copy",
            "-bsf:a", "aac_adtstoasc",
            "-movflags", "+faststart",
            out_path,
        )
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if res.returncode == 0:
                meta = _probe_video_meta(out_path)
                if meta:
                    size_mb = os.path.getsize(out_path) / (1024 * 1024)
                    label = item.get("source_label") or portal
                    print(
                        f"      ✅ Đã tải [{label}] MP4: {meta['width']}x{meta['height']}, "
                        f"{meta['duration']}s, {size_mb:.2f}MB"
                    )
                    return {
                        "path": out_path,
                        "hash": _file_sha256(out_path),
                        "title": item.get("title", ""),
                        **meta,
                    }
        except Exception as dl_err:
            print(f"      ⚠️ FFmpeg HLS lỗi với {hls_url[:80]}: {dl_err}")
        if os.path.exists(out_path):
            try:
                os.remove(out_path)
            except OSError:
                pass

    return None
