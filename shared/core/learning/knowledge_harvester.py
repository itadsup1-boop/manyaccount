"""Auto-Knowledge Harvester — URL, Specialized RSS, YouTube Subtitles & Google Trends VN.

Tự động thu thập tri thức chuyên ngành và bối cảnh xu hướng cho từng kênh:
1. Học tức thì từ 1 URL bất kỳ (bài phân tích chuyên sâu, văn bản pháp luật, link YouTube/Shorts lấy phụ đề).
2. Quản lý nguồn RSS chuyên ngành + Google Trends Việt Nam cho từng kênh (có bộ nguồn uy tín mặc định cho cả 6 kênh).
3. Chống học trùng URL (`harvested_urls`), lọc lệch chủ đề kênh, giới hạn sản lượng thẻ/ngày chống loãng kho.
4. Tự động chưng cất text sạch sang `KnowledgeVault` (Gemini + fallback offline).
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sqlite3
import threading
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from bs4 import BeautifulSoup

from shared.core.learning.knowledge_vault import (
    DEFAULT_KNOWLEDGE_DB_PATH,
    GLOBAL_CHANNEL_ID,
    KnowledgeVault,
    _clean_channel_id,
    _utc_now,
)


VALID_SOURCE_TYPES = ("rss", "google_trends", "url", "youtube")
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL = 15
_HARVEST_LOCK = threading.RLock()


DEFAULT_KNOWLEDGE_SOURCES: tuple[dict[str, Any], ...] = (
    # Adsupnews — Thời sự, đời sống, pháp luật + Google Trends VN
    {
        "channel_id": "Adsupnews",
        "source_type": "google_trends",
        "label": "Google Trends Việt Nam (Xu hướng 24h)",
        "url": "https://trends.google.com/trending/rss?geo=VN",
        "max_items_per_run": 1,
    },
    {
        "channel_id": "Adsupnews",
        "source_type": "rss",
        "label": "VnExpress — Thời sự",
        "url": "https://vnexpress.net/rss/thoi-su.rss",
        "max_items_per_run": 2,
    },
    {
        "channel_id": "Adsupnews",
        "source_type": "rss",
        "label": "Tuổi Trẻ — Pháp luật",
        "url": "https://tuoitre.vn/rss/phap-luat.rss",
        "max_items_per_run": 2,
    },
    # taichinh24444h — Tài chính, vàng, chứng khoán, ngân hàng
    {
        "channel_id": "taichinh24444h",
        "source_type": "rss",
        "label": "VnExpress — Kinh doanh",
        "url": "https://vnexpress.net/rss/kinh-doanh.rss",
        "max_items_per_run": 2,
    },
    {
        "channel_id": "taichinh24444h",
        "source_type": "rss",
        "label": "CafeF — Tài chính Ngân hàng",
        "url": "https://cafef.vn/tai-chinh-ngan-hang.rss",
        "max_items_per_run": 2,
    },
    {
        "channel_id": "taichinh24444h",
        "source_type": "rss",
        "label": "CafeF — Thị trường chứng khoán",
        "url": "https://cafef.vn/thi-truong-chung-khoan.rss",
        "max_items_per_run": 2,
    },
    # tintucthammy24h — Thẩm mỹ, da liễu, sức khỏe
    {
        "channel_id": "tintucthammy24h",
        "source_type": "rss",
        "label": "VnExpress — Sức khỏe",
        "url": "https://vnexpress.net/rss/suc-khoe.rss",
        "max_items_per_run": 2,
    },
    {
        "channel_id": "tintucthammy24h",
        "source_type": "rss",
        "label": "Dân Trí — Sức khỏe",
        "url": "https://dantri.com.vn/rss/suc-khoe.rss",
        "max_items_per_run": 2,
    },
    # gbn.car.24h — Ô tô, xe điện, xe máy
    {
        "channel_id": "gbn.car.24h",
        "source_type": "rss",
        "label": "VnExpress — Ô tô Xe máy",
        "url": "https://vnexpress.net/rss/oto-xe-may.rss",
        "max_items_per_run": 2,
    },
    {
        "channel_id": "gbn.car.24h",
        "source_type": "rss",
        "label": "Dân Trí — Ô tô Xe máy",
        "url": "https://dantri.com.vn/rss/o-to-xe-may.rss",
        "max_items_per_run": 2,
    },
    # adsup_sport — Thể thao, bóng đá
    {
        "channel_id": "adsup_sport",
        "source_type": "rss",
        "label": "VnExpress — Thể thao",
        "url": "https://vnexpress.net/rss/the-thao.rss",
        "max_items_per_run": 2,
    },
    {
        "channel_id": "adsup_sport",
        "source_type": "rss",
        "label": "Dân Trí — Thể thao",
        "url": "https://dantri.com.vn/rss/the-thao.rss",
        "max_items_per_run": 2,
    },
    # showbiz124h — Giải trí, nghệ sĩ
    {
        "channel_id": "showbiz124h",
        "source_type": "rss",
        "label": "VnExpress — Giải trí",
        "url": "https://vnexpress.net/rss/giai-tri.rss",
        "max_items_per_run": 2,
    },
    {
        "channel_id": "showbiz124h",
        "source_type": "rss",
        "label": "Dân Trí — Giải trí",
        "url": "https://dantri.com.vn/rss/giai-tri.rss",
        "max_items_per_run": 2,
    },
)


def _canonicalize_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlsplit(raw)
    if not parsed.scheme:
        raw = f"https://{raw}"
        parsed = urllib.parse.urlsplit(raw)
    # Strip tracking query params like utm_*, fbclid
    q_pairs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "ref"}
    ]
    clean_query = urllib.parse.urlencode(q_pairs)
    clean_path = parsed.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit(
        (parsed.scheme.lower(), parsed.netloc.lower(), clean_path, clean_query, "")
    )


def _url_hash(channel_id: str, url: str) -> str:
    key = f"{_clean_channel_id(channel_id).lower()}|{_canonicalize_url(url)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def is_youtube_url(url: str) -> bool:
    low = str(url or "").strip().lower()
    return any(
        host in low
        for host in (
            "youtube.com/watch",
            "youtube.com/shorts/",
            "youtu.be/",
            "m.youtube.com/watch",
            "youtube.com/live/",
        )
    )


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
        from apps.creator_vnego.channel_router import route_vnego_video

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


class KnowledgeHarvester:
    """Automated knowledge harvester backed by `knowledge_vault.db`."""

    def __init__(
        self,
        db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH,
        *,
        vault: KnowledgeVault | None = None,
        fetch_fn: Callable[[str], str] | None = None,
        youtube_extract_fn: Callable[[str], dict[str, Any]] | None = None,
        gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
    ):
        self.db_path = Path(db_path)
        self.vault = vault or KnowledgeVault(db_path=self.db_path)
        self._fetch_fn = fetch_fn or _http_fetch_text
        self._youtube_extract_fn = youtube_extract_fn or (
            lambda u: extract_youtube_knowledge_text(u, fetch_fn=self._fetch_fn)
        )
        self._gemini_fn = gemini_fn
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _ensure_schema(self) -> None:
        with _HARVEST_LOCK, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    url TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    max_items_per_run INTEGER NOT NULL DEFAULT 2,
                    last_harvested_at TEXT NOT NULL DEFAULT '',
                    last_status TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    total_entries_created INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(channel_id, url)
                );

                CREATE INDEX IF NOT EXISTS idx_ks_channel
                    ON knowledge_sources(channel_id, enabled);

                CREATE TABLE IF NOT EXISTS harvested_urls (
                    url_hash TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    source_id INTEGER,
                    entries_created INTEGER NOT NULL DEFAULT 0,
                    harvested_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_hu_channel_time
                    ON harvested_urls(channel_id, harvested_at DESC);
                """
            )

    @staticmethod
    def _row_to_source(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "channel_id": str(row["channel_id"]),
            "source_type": str(row["source_type"]),
            "label": str(row["label"]),
            "url": str(row["url"]),
            "enabled": bool(row["enabled"]),
            "max_items_per_run": int(row["max_items_per_run"] or 2),
            "last_harvested_at": str(row["last_harvested_at"] or ""),
            "last_status": str(row["last_status"] or ""),
            "last_error": str(row["last_error"] or ""),
            "total_entries_created": int(row["total_entries_created"] or 0),
            "created_at": str(row["created_at"] or ""),
        }

    @staticmethod
    def _row_to_history(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "url_hash": str(row["url_hash"]),
            "channel_id": str(row["channel_id"]),
            "url": str(row["url"]),
            "title": str(row["title"] or ""),
            "source_id": int(row["source_id"]) if row["source_id"] is not None else None,
            "entries_created": int(row["entries_created"] or 0),
            "harvested_at": str(row["harvested_at"] or ""),
        }

    # ------------------------------------------------------------------
    # Source Registry CRUD
    # ------------------------------------------------------------------
    def seed_default_sources(self) -> dict[str, int]:
        """Insert curated default Vietnamese RSS & Google Trends VN sources (idempotent)."""
        created = 0
        existing = 0
        now = _utc_now()
        with _HARVEST_LOCK, self._connect() as conn:
            for item in DEFAULT_KNOWLEDGE_SOURCES:
                cid = _clean_channel_id(item["channel_id"])
                url = _canonicalize_url(item["url"])
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO knowledge_sources (
                        channel_id, source_type, label, url, enabled,
                        max_items_per_run, created_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        cid,
                        item["source_type"],
                        item["label"],
                        url,
                        int(item.get("max_items_per_run") or 2),
                        now,
                    ),
                )
                if cur.rowcount > 0:
                    created += 1
                else:
                    existing += 1
        return {"created": created, "existing": existing, "total": len(DEFAULT_KNOWLEDGE_SOURCES)}

    def ensure_default_sources(self) -> None:
        with _HARVEST_LOCK, self._connect() as conn:
            cnt = int(conn.execute("SELECT COUNT(*) FROM knowledge_sources").fetchone()[0])
        if cnt == 0:
            self.seed_default_sources()

    def list_sources(
        self,
        *,
        channel_id: str | None = None,
        include_global: bool = True,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            cid = _clean_channel_id(channel_id)
            if include_global and cid != GLOBAL_CHANNEL_ID:
                clauses.append("(channel_id = ? OR channel_id = ?)")
                params.extend([cid, GLOBAL_CHANNEL_ID])
            else:
                clauses.append("channel_id = ?")
                params.append(cid)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM knowledge_sources {where} ORDER BY channel_id ASC, enabled DESC, id ASC"
        with _HARVEST_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_source(r) for r in rows]

    def add_source(
        self,
        *,
        channel_id: str,
        url: str,
        source_type: str = "",
        label: str = "",
        max_items_per_run: int = 2,
    ) -> tuple[dict[str, Any], bool]:
        cid = _clean_channel_id(channel_id)
        clean_url = _canonicalize_url(url)
        if not clean_url or not clean_url.startswith(("http://", "https://")):
            raise ValueError("URL nguồn học không hợp lệ (cần bắt đầu bằng http:// hoặc https://).")

        stype = str(source_type or "").strip().lower()
        if not stype:
            if "trends.google.com" in clean_url:
                stype = "google_trends"
            elif is_youtube_url(clean_url):
                stype = "youtube"
            elif clean_url.endswith((".rss", ".xml")) or "/rss" in clean_url or "feed" in clean_url:
                stype = "rss"
            else:
                stype = "url"
        if stype not in VALID_SOURCE_TYPES:
            stype = "rss"

        host = urllib.parse.urlsplit(clean_url).netloc
        clean_label = str(label or "").strip()[:120] or f"{host} ({stype})"
        max_items = max(1, min(6, int(max_items_per_run or 2)))
        now = _utc_now()

        with _HARVEST_LOCK, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM knowledge_sources WHERE channel_id = ? AND url = ?",
                (cid, clean_url),
            ).fetchone()
            if existing is not None:
                return self._row_to_source(existing), False

            cur = conn.execute(
                """
                INSERT INTO knowledge_sources (
                    channel_id, source_type, label, url, enabled,
                    max_items_per_run, created_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?)
                """,
                (cid, stype, clean_label, clean_url, max_items, now),
            )
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._row_to_source(row), True

    def toggle_source(self, source_id: int, enabled: bool) -> dict[str, Any]:
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy nguồn học #{source_id}.")
            conn.execute(
                "UPDATE knowledge_sources SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, int(source_id)),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            return self._row_to_source(updated)

    def delete_source(self, source_id: int) -> bool:
        with _HARVEST_LOCK, self._connect() as conn:
            cur = conn.execute("DELETE FROM knowledge_sources WHERE id = ?", (int(source_id),))
            return cur.rowcount > 0

    def list_harvest_history(
        self,
        *,
        channel_id: str | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            clauses.append("channel_id = ?")
            params.append(_clean_channel_id(channel_id))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM harvested_urls {where} ORDER BY harvested_at DESC LIMIT ?"
        params.append(max(1, min(int(limit), 200)))
        with _HARVEST_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_history(r) for r in rows]

    def _is_already_harvested(self, channel_id: str, url: str) -> bool:
        h = _url_hash(channel_id, url)
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM harvested_urls WHERE url_hash = ?", (h,)).fetchone()
            return row is not None

    def _record_harvested(
        self,
        *,
        channel_id: str,
        url: str,
        title: str,
        entries_created: int,
        source_id: int | None = None,
    ) -> None:
        h = _url_hash(channel_id, url)
        with _HARVEST_LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO harvested_urls (
                    url_hash, channel_id, url, title, source_id, entries_created, harvested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    h,
                    _clean_channel_id(channel_id),
                    _canonicalize_url(url),
                    str(title or "")[:220],
                    source_id,
                    int(entries_created),
                    _utc_now(),
                ),
            )

    def _today_created_for_channel(self, channel_id: str) -> int:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(entries_created), 0)
                FROM harvested_urls
                WHERE channel_id = ? AND harvested_at LIKE ?
                """,
                (_clean_channel_id(channel_id), f"{today_prefix}%"),
            ).fetchone()
            return int(row[0] or 0)

    # ------------------------------------------------------------------
    # Harvest Execution
    # ------------------------------------------------------------------
    def harvest_single_url(
        self,
        *,
        channel_id: str,
        url: str,
        source_label: str = "",
        source_id: int | None = None,
        force: bool = False,
        check_topic: bool = False,
    ) -> dict[str, Any]:
        """Fetch a single webpage or YouTube video, extract clean text/subtitles, and distill into KnowledgeVault."""
        cid = _clean_channel_id(channel_id)
        clean_url = _canonicalize_url(url)
        if not clean_url or not clean_url.startswith(("http://", "https://")):
            raise ValueError("URL không hợp lệ (cần bắt đầu bằng http:// hoặc https://).")

        if not force and self._is_already_harvested(cid, clean_url):
            return {
                "status": "skipped_duplicate",
                "channel_id": cid,
                "url": clean_url,
                "created": 0,
                "reinforced": 0,
                "entries": [],
            }

        is_yt = is_youtube_url(clean_url)
        if is_yt:
            extracted = self._youtube_extract_fn(clean_url)
            kind_hint = "competitor"
        else:
            raw_html = self._fetch_fn(clean_url)
            extracted = extract_article_text_from_html(raw_html, url=clean_url)
            kind_hint = "document"

        title = str(extracted.get("title") or "").strip()
        text = str(extracted.get("text") or "").strip()
        if len(text) < 60:
            raise ValueError(f"Không trích xuất đủ nội dung sạch từ {clean_url} (quá ngắn hoặc bị chặn).")

        if check_topic and not _is_on_topic_for_channel(cid, title, text[:700]):
            self._record_harvested(
                channel_id=cid,
                url=clean_url,
                title=f"[Lệch chủ đề] {title}",
                entries_created=0,
                source_id=source_id,
            )
            return {
                "status": "skipped_off_topic",
                "channel_id": cid,
                "url": clean_url,
                "title": title,
                "created": 0,
                "reinforced": 0,
                "entries": [],
            }

        label = source_label or title or urllib.parse.urlsplit(clean_url).netloc
        distilled = self.vault.distill_raw_knowledge(
            channel_id=cid,
            raw_text=text,
            source_type=kind_hint,
            source_label=f"{'YouTube' if is_yt else 'URL'}: {label}",
            gemini_fn=self._gemini_fn,
            allow_heuristic_fallback=False,
        )
        self._record_harvested(
            channel_id=cid,
            url=clean_url,
            title=title or label,
            entries_created=int(distilled.get("created") or 0),
            source_id=source_id,
        )
        return {
            "status": "ok",
            "source_kind": "youtube" if is_yt else "url",
            "title": title,
            "url": clean_url,
            "word_count": int(extracted.get("word_count") or 0),
            **distilled,
        }

    def harvest_source(
        self,
        source_id: int,
        *,
        max_items: int | None = None,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
    ) -> dict[str, Any]:
        """Run harvesting for 1 registered source (RSS / Google Trends / URL / YouTube)."""
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
        if row is None:
            raise ValueError(f"Không tìm thấy nguồn học #{source_id}.")

        src = self._row_to_source(row)
        cid = src["channel_id"]
        stype = src["source_type"]
        limit = max(1, int(max_items or src["max_items_per_run"] or 2))

        today_cnt = self._today_created_for_channel(cid)
        if today_cnt >= daily_cap:
            return {
                "source_id": src["id"],
                "channel_id": cid,
                "label": src["label"],
                "source_type": stype,
                "status": "skipped_daily_cap",
                "processed_items": 0,
                "created": 0,
                "reinforced": 0,
                "skipped_duplicate": 0,
                "skipped_off_topic": 0,
                "daily_cap": daily_cap,
                "errors": [],
            }

        total_created = 0
        total_reinforced = 0
        processed = 0
        skipped_dup = 0
        skipped_off_topic = 0
        errors: list[str] = []

        try:
            if stype in {"url", "youtube"}:
                out = self.harvest_single_url(
                    channel_id=cid,
                    url=src["url"],
                    source_label=src["label"],
                    source_id=src["id"],
                    force=False,
                    check_topic=False,
                )
                total_created += int(out.get("created") or 0)
                total_reinforced += int(out.get("reinforced") or 0)
                processed = 1 if out.get("status") == "ok" else 0
                if out.get("status") == "skipped_duplicate":
                    skipped_dup += 1

            elif stype == "google_trends":
                xml_text = self._fetch_fn(src["url"])
                trends = parse_rss_feed(xml_text, is_google_trends=True)[:10]
                if not trends:
                    raise ValueError("Google Trends RSS không trả về xu hướng nào.")
                today_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                sep = "&" if "?" in src["url"] else "?"
                pseudo_url = f"{src['url']}{sep}_harvest_day={today_key}"
                if self._is_already_harvested(cid, pseudo_url):
                    skipped_dup = 1
                else:
                    lines = [f"Tổng hợp Google Trends Việt Nam ngày {today_key}:"]
                    for idx, tr in enumerate(trends, 1):
                        traffic_str = f" ({tr['traffic']})" if tr.get("traffic") else ""
                        news_str = f" — {tr['summary']}" if tr.get("summary") else ""
                        lines.append(f"{idx}. {tr['title']}{traffic_str}{news_str}")
                    briefing = "\n".join(lines)
                    distilled = self.vault.distill_raw_knowledge(
                        channel_id=cid,
                        raw_text=briefing,
                        source_type="document",
                        source_label=f"Google Trends VN ({today_key})",
                        gemini_fn=self._gemini_fn,
                        allow_heuristic_fallback=False,
                    )
                    total_created += int(distilled.get("created") or 0)
                    total_reinforced += int(distilled.get("reinforced") or 0)
                    processed = 1
                    self._record_harvested(
                        channel_id=cid,
                        url=pseudo_url,
                        title=f"Google Trends VN {today_key} ({len(trends)} chủ đề nóng)",
                        entries_created=total_created,
                        source_id=src["id"],
                    )

            else:  # rss
                xml_text = self._fetch_fn(src["url"])
                feed_items = parse_rss_feed(xml_text, is_google_trends=False)
                for item in feed_items:
                    if processed >= limit:
                        break
                    if today_cnt + total_created >= daily_cap:
                        break
                    item_url = str(item.get("url") or "").strip()
                    if not item_url:
                        continue
                    if self._is_already_harvested(cid, item_url):
                        skipped_dup += 1
                        continue
                    try:
                        out = self.harvest_single_url(
                            channel_id=cid,
                            url=item_url,
                            source_label=f"{src['label']} — {item.get('title', '')}",
                            source_id=src["id"],
                            force=False,
                            check_topic=True,
                        )
                        if out.get("status") == "skipped_off_topic":
                            skipped_off_topic += 1
                            continue
                        if out.get("status") == "ok":
                            processed += 1
                            total_created += int(out.get("created") or 0)
                            total_reinforced += int(out.get("reinforced") or 0)
                    except Exception as item_err:
                        errors.append(f"{item_url}: {item_err}")

            status_str = "ok" if not errors else ("partial" if processed > 0 else "error")
            last_err = "; ".join(errors[:2])[:260]
        except Exception as exc:
            status_str = "error"
            last_err = str(exc)[:260]
            errors.append(last_err)

        with _HARVEST_LOCK, self._connect() as conn:
            conn.execute(
                """
                UPDATE knowledge_sources
                SET last_harvested_at = ?, last_status = ?, last_error = ?,
                    total_entries_created = total_entries_created + ?
                WHERE id = ?
                """,
                (_utc_now(), status_str, last_err, int(total_created), int(src["id"])),
            )

        return {
            "source_id": src["id"],
            "channel_id": cid,
            "label": src["label"],
            "source_type": stype,
            "status": status_str,
            "processed_items": processed,
            "created": total_created,
            "reinforced": total_reinforced,
            "skipped_duplicate": skipped_dup,
            "skipped_off_topic": skipped_off_topic,
            "errors": errors,
        }

    def harvest_channel(
        self,
        channel_id: str | None = None,
        *,
        daily_cap: int = DEFAULT_MAX_DAILY_ENTRIES_PER_CHANNEL,
    ) -> dict[str, Any]:
        """Run all enabled sources for one channel (or all channels when channel_id is omitted)."""
        self.ensure_default_sources()
        sources = self.list_sources(channel_id=channel_id, include_global=bool(channel_id))
        enabled_sources = [s for s in sources if s["enabled"]]

        results: list[dict[str, Any]] = []
        total_created = 0
        total_reinforced = 0
        for src in enabled_sources:
            res = self.harvest_source(src["id"], daily_cap=daily_cap)
            results.append(res)
            total_created += int(res.get("created") or 0)
            total_reinforced += int(res.get("reinforced") or 0)

        return {
            "ran_at": _utc_now(),
            "channel_id": _clean_channel_id(channel_id) if channel_id else "ALL",
            "sources_ran": len(results),
            "created": total_created,
            "reinforced": total_reinforced,
            "results": results,
        }


def run_daily_knowledge_harvest(
    *,
    db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH,
    channel_id: str | None = None,
) -> dict[str, Any]:
    """Entrypoint for daily automatic knowledge harvesting across enabled RSS/Trends sources."""
    harvester = KnowledgeHarvester(db_path=db_path)
    return harvester.harvest_channel(channel_id=channel_id)
