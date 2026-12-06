"""SQLite persistence and source/history CRUD mixin for KnowledgeHarvester."""

from __future__ import annotations

import json
import sqlite3
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from shared.core.learning import knowledge_vault as _kv
from shared.core.learning.harvester.constants import *  # noqa: F401, F403
from shared.core.learning.harvester.extractors import (
    _http_fetch_text,
    extract_tiktok_video_knowledge_text,
    extract_youtube_knowledge_text,
)
from shared.core.learning.harvester.scout import (
    _canonicalize_url,
    _extract_tiktok_handle,
    _parse_str_list,
    _url_hash,
    fetch_tiktok_channel_top_videos,
    is_tiktok_channel_url,
    is_tiktok_video_url,
    is_youtube_url,
)
from shared.core.learning.knowledge_vault import (
    DEFAULT_KNOWLEDGE_DB_PATH,
    GLOBAL_CHANNEL_ID,
    KnowledgeVault,
    _clean_channel_id,
    _utc_now,
)


class KnowledgeHarvesterStoreMixin:
    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        vault: KnowledgeVault | None = None,
        fetch_fn: Callable[[str], str] | None = None,
        youtube_extract_fn: Callable[[str], dict[str, Any]] | None = None,
        tiktok_posts_fn: Callable[[str, int], list[dict[str, Any]]] | None = None,
        tiktok_extract_fn: Callable[[str, Mapping[str, Any] | None], dict[str, Any]] | None = None,
        gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
    ):
        resolved_db = _kv.DEFAULT_KNOWLEDGE_DB_PATH if db_path is None else db_path
        self.db_path = Path(resolved_db)
        self.vault = vault or _kv.KnowledgeVault(db_path=self.db_path)
        self._fetch_fn = fetch_fn or _http_fetch_text
        self._youtube_extract_fn = youtube_extract_fn or (
            lambda u: extract_youtube_knowledge_text(u, fetch_fn=self._fetch_fn)
        )
        self._tiktok_posts_fn = tiktok_posts_fn or (
            lambda u, lim: fetch_tiktok_channel_top_videos(u, scan_limit=lim)
        )
        self._tiktok_extract_fn = tiktok_extract_fn or (
            lambda u, meta=None: extract_tiktok_video_knowledge_text(u, candidate_meta=meta)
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
                    country TEXT NOT NULL DEFAULT 'VN',
                    language TEXT NOT NULL DEFAULT 'vi',
                    topic TEXT NOT NULL DEFAULT '',
                    channel_type TEXT NOT NULL DEFAULT 'news_media',
                    priority INTEGER NOT NULL DEFAULT 3,
                    allowlist_json TEXT NOT NULL DEFAULT '[]',
                    blocklist_json TEXT NOT NULL DEFAULT '[]',
                    list_status TEXT NOT NULL DEFAULT 'allowed',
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
            # Safe schema migration for P3 #16 competitor/market columns
            ks_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(knowledge_sources)").fetchall()
            }
            ks_migrations: list[tuple[str, str]] = [
                ("country", "TEXT NOT NULL DEFAULT 'VN'"),
                ("language", "TEXT NOT NULL DEFAULT 'vi'"),
                ("topic", "TEXT NOT NULL DEFAULT ''"),
                ("channel_type", "TEXT NOT NULL DEFAULT 'news_media'"),
                ("priority", "INTEGER NOT NULL DEFAULT 3"),
                ("allowlist_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("blocklist_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("list_status", "TEXT NOT NULL DEFAULT 'allowed'"),
            ]
            for col_name, col_def in ks_migrations:
                if col_name not in ks_cols:
                    conn.execute(f"ALTER TABLE knowledge_sources ADD COLUMN {col_name} {col_def}")
            # Backfill default topic on legacy rows with empty topic
            for ch_id, cfg in CHANNEL_TOPIC_CONFIG.items():
                conn.execute(
                    "UPDATE knowledge_sources SET topic = ? WHERE channel_id = ? AND topic = ''",
                    (cfg["default_topic"], ch_id),
                )

    @staticmethod
    def _row_to_source(row: sqlite3.Row) -> dict[str, Any]:
        row_keys = set(row.keys())
        cid = str(row["channel_id"])
        default_topic = (CHANNEL_TOPIC_CONFIG.get(cid) or CHANNEL_TOPIC_CONFIG["_global"])["default_topic"]
        stype = str(row["source_type"])
        default_ch_type = (
            "publisher_rss"
            if stype == "rss"
            else "trend_feed"
            if stype == "google_trends"
            else "competitor_news"
            if stype in {"tiktok_channel", "tiktok_video", "youtube"}
            else "news_media"
        )
        return {
            "id": int(row["id"]),
            "channel_id": cid,
            "source_type": stype,
            "label": str(row["label"]),
            "url": str(row["url"]),
            "enabled": bool(row["enabled"]),
            "max_items_per_run": int(row["max_items_per_run"] or 2),
            # P3 #16 competitor & market metadata
            "country": str(row["country"] or "VN").upper() if "country" in row_keys else "VN",
            "language": str(row["language"] or "vi").lower() if "language" in row_keys else "vi",
            "topic": str(row["topic"] or default_topic) if "topic" in row_keys else default_topic,
            "channel_type": (
                str(row["channel_type"] or default_ch_type)
                if "channel_type" in row_keys
                else default_ch_type
            ),
            "priority": max(1, min(5, int(row["priority"] or 3))) if "priority" in row_keys else 3,
            "allowlist": _parse_str_list(row["allowlist_json"]) if "allowlist_json" in row_keys else [],
            "blocklist": _parse_str_list(row["blocklist_json"]) if "blocklist_json" in row_keys else [],
            "list_status": (
                str(row["list_status"] or "allowed").lower()
                if "list_status" in row_keys
                else "allowed"
            ),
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
                        max_items_per_run, country, language, topic,
                        channel_type, priority, allowlist_json, blocklist_json,
                        list_status, created_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, '[]', '[]', 'allowed', ?)
                    """,
                    (
                        cid,
                        item["source_type"],
                        item["label"],
                        url,
                        int(item.get("max_items_per_run") or 2),
                        str(item.get("country") or "VN").upper(),
                        str(item.get("language") or "vi").lower(),
                        str(item.get("topic") or (CHANNEL_TOPIC_CONFIG.get(cid) or CHANNEL_TOPIC_CONFIG["_global"])["default_topic"]),
                        str(item.get("channel_type") or "publisher_rss"),
                        max(1, min(5, int(item.get("priority") or 4))),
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
        sql = f"SELECT * FROM knowledge_sources {where} ORDER BY channel_id ASC, priority DESC, enabled DESC, id ASC"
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
        country: str = "VN",
        language: str = "vi",
        topic: str = "",
        channel_type: str = "",
        priority: int = 3,
        allowlist: list[str] | str | None = None,
        blocklist: list[str] | str | None = None,
        list_status: str = "allowed",
    ) -> tuple[dict[str, Any], bool]:
        cid = _clean_channel_id(channel_id)
        clean_url = _canonicalize_url(url)
        if not clean_url or not clean_url.startswith(("http://", "https://")):
            raise ValueError("URL nguồn học không hợp lệ (cần bắt đầu bằng http:// hoặc https://).")

        stype = str(source_type or "").strip().lower()
        if not stype:
            if "trends.google.com" in clean_url:
                stype = "google_trends"
            elif is_tiktok_video_url(clean_url):
                stype = "tiktok_video"
            elif is_tiktok_channel_url(clean_url):
                stype = "tiktok_channel"
            elif is_youtube_url(clean_url):
                stype = "youtube"
            elif clean_url.endswith((".rss", ".xml")) or "/rss" in clean_url or "feed" in clean_url:
                stype = "rss"
            else:
                stype = "url"
        if stype not in VALID_SOURCE_TYPES:
            stype = "rss"

        host = urllib.parse.urlsplit(clean_url).netloc
        tk_handle = _extract_tiktok_handle(clean_url)
        default_label = (
            f"TikTok Đối Thủ @{tk_handle}"
            if stype == "tiktok_channel" and tk_handle
            else f"Video TikTok @{tk_handle}"
            if stype == "tiktok_video" and tk_handle
            else f"{host} ({stype})"
        )
        clean_label = str(label or "").strip()[:120] or default_label
        max_items = max(1, min(6, int(max_items_per_run or 2)))
        clean_country = str(country or "VN").strip().upper()[:8] or "VN"
        clean_language = str(language or "vi").strip().lower()[:8] or "vi"
        default_topic = (CHANNEL_TOPIC_CONFIG.get(cid) or CHANNEL_TOPIC_CONFIG["_global"])["default_topic"]
        clean_topic = str(topic or default_topic).strip().lower()[:80] or default_topic
        default_ch_type = (
            "publisher_rss"
            if stype == "rss"
            else "trend_feed"
            if stype == "google_trends"
            else "competitor_news"
            if stype in {"tiktok_channel", "tiktok_video", "youtube"}
            else "news_media"
        )
        clean_ch_type = str(channel_type or default_ch_type).strip().lower()[:60] or default_ch_type
        if clean_ch_type not in VALID_CHANNEL_TYPES:
            clean_ch_type = default_ch_type
        clean_priority = max(1, min(5, int(priority or 3)))
        clean_allow = _parse_str_list(allowlist)
        clean_block = _parse_str_list(blocklist)
        clean_list_status = str(list_status or "allowed").strip().lower()
        if clean_list_status not in VALID_LIST_STATUSES:
            clean_list_status = "allowed"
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
                    max_items_per_run, country, language, topic,
                    channel_type, priority, allowlist_json, blocklist_json,
                    list_status, created_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    stype,
                    clean_label,
                    clean_url,
                    max_items,
                    clean_country,
                    clean_language,
                    clean_topic,
                    clean_ch_type,
                    clean_priority,
                    json.dumps(clean_allow, ensure_ascii=False),
                    json.dumps(clean_block, ensure_ascii=False),
                    clean_list_status,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._row_to_source(row), True

    def update_source(
        self,
        source_id: int,
        *,
        label: str | None = None,
        country: str | None = None,
        language: str | None = None,
        topic: str | None = None,
        channel_type: str | None = None,
        priority: int | None = None,
        allowlist: list[str] | str | None = None,
        blocklist: list[str] | str | None = None,
        list_status: str | None = None,
        max_items_per_run: int | None = None,
        enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Update competitor profile, market metadata, priority or allowlist/blocklist (P3 #16)."""
        with _HARVEST_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy nguồn học #{source_id}.")
            cur = self._row_to_source(row)

            new_label = str(label).strip()[:120] if label is not None and str(label).strip() else cur["label"]
            new_country = str(country).strip().upper()[:8] if country is not None and str(country).strip() else cur["country"]
            new_lang = str(language).strip().lower()[:8] if language is not None and str(language).strip() else cur["language"]
            new_topic = str(topic).strip().lower()[:80] if topic is not None and str(topic).strip() else cur["topic"]
            new_ch_type = cur["channel_type"]
            if channel_type is not None and str(channel_type).strip().lower() in VALID_CHANNEL_TYPES:
                new_ch_type = str(channel_type).strip().lower()
            new_priority = max(1, min(5, int(priority))) if priority is not None else cur["priority"]
            new_allow = _parse_str_list(allowlist) if allowlist is not None else cur["allowlist"]
            new_block = _parse_str_list(blocklist) if blocklist is not None else cur["blocklist"]
            new_list_status = cur["list_status"]
            if list_status is not None and str(list_status).strip().lower() in VALID_LIST_STATUSES:
                new_list_status = str(list_status).strip().lower()
            new_max = max(1, min(6, int(max_items_per_run))) if max_items_per_run is not None else cur["max_items_per_run"]
            new_enabled = (1 if enabled else 0) if enabled is not None else (1 if cur["enabled"] else 0)

            conn.execute(
                """
                UPDATE knowledge_sources
                SET label = ?, country = ?, language = ?, topic = ?, channel_type = ?,
                    priority = ?, allowlist_json = ?, blocklist_json = ?,
                    list_status = ?, max_items_per_run = ?, enabled = ?
                WHERE id = ?
                """,
                (
                    new_label,
                    new_country,
                    new_lang,
                    new_topic,
                    new_ch_type,
                    new_priority,
                    json.dumps(new_allow, ensure_ascii=False),
                    json.dumps(new_block, ensure_ascii=False),
                    new_list_status,
                    new_max,
                    new_enabled,
                    int(source_id),
                ),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (int(source_id),)
            ).fetchone()
            return self._row_to_source(updated)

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
