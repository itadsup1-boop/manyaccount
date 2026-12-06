"""Content extractors for TikTok, HTML articles, YouTube subtitles, and RSS feeds."""

from __future__ import annotations

import html
import json
import os
import re
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Mapping

from bs4 import BeautifulSoup

from shared.core.learning.harvester.constants import *  # noqa: F401, F403
from shared.core.learning.harvester.scout import (
    _canonicalize_url,
    _extract_tiktok_handle,
    is_youtube_url,
)
from shared.core.learning.knowledge_vault import GLOBAL_CHANNEL_ID, _clean_channel_id

def _download_binary_limited(url: str, dest_path: Path, *, max_bytes: int = 35 * 1024 * 1024, timeout: float = 25.0) -> None:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Referer": "https://www.tiktok.com/",
        },
    )
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("Video đối thủ quá lớn (>35MB), bỏ qua để tối ưu tốc độ.")
            out.write(chunk)


def extract_tiktok_video_knowledge_text(
    video_url: str,
    *,
    candidate_meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Tải ngắn video TikTok đối thủ (qua RapidAPI / yt-dlp) → tách lời thoại Whisper → dựng bản phân tích cho Gemini."""
    from shared.modules.whisper_transcriber import extract_transcript_from_media
    from shared.services.tiktok_rapidapi import get_video_info

    clean_url = _canonicalize_url(video_url)
    meta: dict[str, Any] = dict(candidate_meta) if isinstance(candidate_meta, Mapping) else {}
    play_url = str(meta.get("rapid_play_url") or meta.get("play") or "").strip()

    if not play_url or not meta.get("title"):
        info = get_video_info(clean_url) or {}
        if isinstance(info, Mapping):
            play_url = play_url or str(info.get("play") or info.get("hdplay") or "").strip()
            meta.setdefault("title", info.get("title") or info.get("desc") or "")
            meta.setdefault("view_count", info.get("play_count") or 0)
            meta.setdefault("like_count", info.get("digg_count") or 0)
            meta.setdefault("comment_count", info.get("comment_count") or 0)
            meta.setdefault("share_count", info.get("share_count") or 0)
            meta.setdefault("duration", info.get("duration") or 0)
            author = info.get("author") if isinstance(info.get("author"), Mapping) else {}
            if author.get("unique_id"):
                meta.setdefault("username", str(author["unique_id"]).lstrip("@"))

    # Fallback sang yt-dlp nếu RapidAPI không trả được link tải trực tiếp (VD: link rút gọn vt.tiktok.com)
    if not play_url:
        try:
            import yt_dlp

            opts = {"skip_download": True, "quiet": True, "no_warnings": True, "socket_timeout": 15}
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl_info = ydl.extract_info(clean_url, download=False) or {}
            play_url = str(ydl_info.get("url") or "").strip()
            meta.setdefault("title", ydl_info.get("description") or ydl_info.get("title") or "")
            meta.setdefault("view_count", ydl_info.get("view_count") or 0)
            meta.setdefault("like_count", ydl_info.get("like_count") or 0)
            meta.setdefault("comment_count", ydl_info.get("comment_count") or 0)
            meta.setdefault("duration", ydl_info.get("duration") or 0)
            if ydl_info.get("uploader"):
                meta.setdefault("username", str(ydl_info["uploader"]).lstrip("@"))
        except Exception:
            pass

    handle = str(meta.get("username") or _extract_tiktok_handle(clean_url) or "tiktok_competitor")
    caption = re.sub(r"\s+", " ", str(meta.get("title") or meta.get("caption") or "")).strip()
    views = int(meta.get("view_count") or 0)
    likes = int(meta.get("like_count") or 0)
    comments = int(meta.get("comment_count") or 0)
    duration = int(meta.get("duration") or 0)

    transcript = ""
    if play_url:
        with tempfile.TemporaryDirectory(prefix="tk_learn_") as tmp_dir:
            tmp_mp4 = Path(tmp_dir) / "source.mp4"
            try:
                _download_binary_limited(play_url, tmp_mp4)
                transcript = extract_transcript_from_media(
                    str(tmp_mp4),
                    model_name="base",
                    language="vi",
                )
            except Exception as exc:
                print(f"   ⚠️ Không tách được lời thoại video TikTok đối thủ ({clean_url}): {exc}")

    parts = [
        f"VIDEO TIKTOK VIRAL CỦA ĐỐI THỦ (@{handle}):",
        f"- Đường dẫn: {clean_url}",
        f"- Chỉ số tương tác: {views:,} views | {likes:,} likes | {comments:,} comments | thời lượng {duration}s",
    ]
    if caption:
        parts.append(f"- Caption / Hook hiển thị: {caption[:600]}")
    if transcript:
        parts.append(f"- Lời thoại đầy đủ (Transcript Whisper):\n{transcript[:6000]}")
    elif len(caption) < 40:
        raise ValueError(
            f"Không lấy được lời thoại hay nội dung đủ dài từ video TikTok {clean_url} "
            "(hãy kiểm tra lại RapidAPI key trong config/rapid_api.json)."
        )

    full_text = "\n".join(parts)[:8000]
    words = len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", full_text))
    return {
        "url": clean_url,
        "title": (caption[:120] or f"Video viral @{handle}"),
        "username": handle,
        "views": views,
        "likes": likes,
        "comments": comments,
        "has_transcript": bool(transcript),
        "text": full_text,
        "word_count": words,
    }


def _http_fetch_text(url: str, *, timeout: float = 15.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read()
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")


def extract_article_text_from_html(html_text: str, *, url: str = "") -> dict[str, Any]:
    """Extract clean article title + body text from raw HTML."""
    soup = BeautifulSoup(str(html_text or ""), "lxml")

    title = ""
    og_title = soup.find("meta", attrs={"property": "og:title"})
    if og_title and og_title.get("content"):
        title = str(og_title["content"]).strip()
    if not title:
        h1 = soup.find("h1")
        if h1:
            title = h1.get_text(" ", strip=True)
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)

    description = ""
    meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find(
        "meta", attrs={"property": "og:description"}
    )
    if meta_desc and meta_desc.get("content"):
        description = str(meta_desc["content"]).strip()

    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg"]):
        tag.decompose()

    # Prefer well-known Vietnamese newsroom containers first
    container = None
    for selector in (
        "article.fck_detail",
        "div.singular-content",
        "div.detail-content",
        "div.detail__content",
        "div.article-body",
        "article",
        "main",
    ):
        found = soup.select_one(selector)
        if found and len(found.get_text(" ", strip=True)) >= 200:
            container = found
            break
    root = container or soup.body or soup

    paragraphs: list[str] = []
    seen: set[str] = set()
    for p in root.find_all(["p", "h2", "h3", "li"]):
        txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
        if len(txt) < 25:
            continue
        low = txt.lower()
        if any(
            junk in low
            for junk in (
                "đăng nhập để bình luận",
                "xem thêm:",
                "theo dõi chúng tôi",
                "bản quyền thuộc về",
                "tòa soạn:",
            )
        ):
            continue
        if txt not in seen:
            seen.add(txt)
            paragraphs.append(txt)

    body = "\n".join(paragraphs[:40])
    if len(body) < 120:
        body = re.sub(r"\s+", " ", root.get_text(" ", strip=True)).strip()[:5000]

    combined_parts = [p for p in (title, description, body) if p]
    full_text = "\n\n".join(combined_parts)[:8000]
    words = len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", full_text))
    return {
        "url": url,
        "title": title[:200],
        "description": description[:400],
        "text": full_text,
        "word_count": words,
    }


def _strip_vtt_and_json3_subtitles(raw_sub: str) -> str:
    """Clean WebVTT / SRT / YouTube JSON3 subtitle payload into readable prose."""
    text = str(raw_sub or "").strip()
    if not text:
        return ""
    if text.startswith("{"):
        try:
            data = json.loads(text)
            segs: list[str] = []
            for ev in data.get("events") or []:
                for seg in ev.get("segs") or []:
                    utf8 = str(seg.get("utf8") or "").strip()
                    if utf8 and utf8 != "\n":
                        segs.append(utf8)
            return re.sub(r"\s+", " ", " ".join(segs)).strip()
        except Exception:
            pass

    lines: list[str] = []
    prev = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if re.match(r"^\d+$", line):
            continue
        if "-->" in line:
            continue
        cleaned = re.sub(r"<[^>]+>", "", line)
        cleaned = html.unescape(cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned or cleaned == prev:
            continue
        lines.append(cleaned)
        prev = cleaned
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def extract_youtube_knowledge_text(
    url: str,
    *,
    fetch_fn: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Extract title + Vietnamese/English subtitles (or description fallback) from a YouTube URL."""
    import yt_dlp

    fetcher = fetch_fn or _http_fetch_text
    opts = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["vi", "en"],
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 15,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}

    title = str(info.get("title") or "").strip()
    uploader = str(info.get("uploader") or info.get("channel") or "").strip()
    description = str(info.get("description") or "").strip()[:1200]

    sub_text = ""
    for bucket in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        if not isinstance(bucket, Mapping):
            continue
        for lang in ("vi", "vi-VN", "en", "en-US"):
            tracks = bucket.get(lang)
            if not isinstance(tracks, list) or not tracks:
                continue
            # Prefer vtt or json3
            chosen = next(
                (t for t in tracks if isinstance(t, Mapping) and t.get("ext") in {"vtt", "json3"} and t.get("url")),
                next((t for t in tracks if isinstance(t, Mapping) and t.get("url")), None),
            )
            if chosen:
                try:
                    raw_sub = fetcher(str(chosen["url"]))
                    cleaned = _strip_vtt_and_json3_subtitles(raw_sub)
                    if len(cleaned) >= 40:
                        sub_text = cleaned
                        break
                except Exception:
                    continue
        if sub_text:
            break

    parts = [f"Video YouTube: {title}" if title else ""]
    if uploader:
        parts.append(f"Kênh: {uploader}")
    if sub_text:
        parts.append(f"Nội dung lời thoại:\n{sub_text[:6500]}")
    elif description:
        parts.append(f"Mô tả video:\n{description}")

    full_text = "\n\n".join(p for p in parts if p).strip()[:8000]
    words = len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", full_text))
    return {
        "url": url,
        "title": title[:200],
        "uploader": uploader,
        "has_subtitles": bool(sub_text),
        "text": full_text,
        "word_count": words,
    }


def _strip_html_tags(text: str) -> str:
    if not text:
        return ""
    unescaped = html.unescape(str(text))
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", cleaned).strip()


def parse_rss_feed(xml_text: str, *, is_google_trends: bool = False) -> list[dict[str, Any]]:
    """Parse RSS 2.0, Atom, and Google Trends VN RSS XML into normalized entries."""
    raw = str(xml_text or "").strip()
    if not raw:
        return []
    # Strip BOM or leading garbage before XML tag
    start = raw.find("<")
    if start > 0:
        raw = raw[start:]
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"RSS/XML không hợp lệ: {exc}") from exc

    def _local_name(tag: str) -> str:
        return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()

    items: list[dict[str, Any]] = []

    # RSS 2.0 (<rss><channel><item>...)
    rss_items = [el for el in root.iter() if _local_name(el.tag) == "item"]
    if rss_items:
        for item in rss_items:
            title = ""
            link = ""
            summary = ""
            pub_date = ""
            traffic = ""
            news_headlines: list[str] = []
            news_urls: list[str] = []
            for child in item:
                lname = _local_name(child.tag)
                ctext = (child.text or "").strip()
                if lname == "title" and not title:
                    title = _strip_html_tags(ctext)
                elif lname == "link" and not link:
                    link = ctext
                elif lname in {"description", "summary"} and not summary:
                    summary = _strip_html_tags(ctext)
                elif lname in {"pubdate", "published", "updated"} and not pub_date:
                    pub_date = ctext
                elif lname == "approx_traffic":
                    traffic = ctext
                elif lname == "news_item":
                    for sub in child:
                        slname = _local_name(sub.tag)
                        stext = (sub.text or "").strip()
                        if slname == "news_item_title" and stext:
                            news_headlines.append(_strip_html_tags(stext))
                        elif slname == "news_item_url" and stext:
                            news_urls.append(stext)

            if is_google_trends and not summary and news_headlines:
                summary = " | ".join(news_headlines[:3])
            resolved_url = news_urls[0] if (is_google_trends and news_urls and not link) else link
            if title or resolved_url:
                items.append(
                    {
                        "title": title[:220],
                        "url": resolved_url,
                        "summary": summary[:500],
                        "pub_date": pub_date,
                        "traffic": traffic,
                        "news_headlines": news_headlines[:3],
                    }
                )
        return items

    # Atom (<feed><entry>...)
    atom_entries = [el for el in root.iter() if _local_name(el.tag) == "entry"]
    for entry in atom_entries:
        title = ""
        link = ""
        summary = ""
        pub_date = ""
        for child in entry:
            lname = _local_name(child.tag)
            ctext = (child.text or "").strip()
            if lname == "title" and not title:
                title = _strip_html_tags(ctext)
            elif lname == "link" and not link:
                href = child.attrib.get("href", "").strip()
                if href:
                    link = href
            elif lname in {"summary", "content"} and not summary:
                summary = _strip_html_tags(ctext)
            elif lname in {"updated", "published"} and not pub_date:
                pub_date = ctext
        if title or link:
            items.append(
                {
                    "title": title[:220],
                    "url": link,
                    "summary": summary[:500],
                    "pub_date": pub_date,
                    "traffic": "",
                    "news_headlines": [],
                }
            )
    return items


def _is_on_topic_for_channel(channel_id: str, title: str, text_preview: str = "") -> bool:
    """Chặn bài báo RSS lệch ngành lọt vào Kho Tri Thức của kênh chuyên biệt."""
    cid = _clean_channel_id(channel_id)
    if not cid or cid == GLOBAL_CHANNEL_ID or cid.lower() == "adsupnews":
        return True
    try:
        from shared.core.channels.router import route_vnego_video

        dec = route_vnego_video(
            title=str(title or "")[:240],
            transcript=str(text_preview or "")[:700],
            use_ai=False,
        )
        if dec.get("should_skip"):
            return False
        routed = _clean_channel_id(dec.get("channel_id")).lower()
        conf = float(dec.get("confidence", 0.0) or 0.0)
        if routed and routed != cid.lower() and conf >= 0.78:
            return False
    except Exception:
        return True
    return True
