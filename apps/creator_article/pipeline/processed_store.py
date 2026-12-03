"""Processed article URL deduplication store (in-memory lock + Supabase + local JSON fallback)."""

from __future__ import annotations

import json
import os
import random
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from apps.creator_article.pipeline.config import PROJECT_ROOT, supabase_client

ARTICLE_PROCESSED_LINKS_FALLBACK_PATH = os.path.join(
    PROJECT_ROOT, "data", "article_processed_links.json"
)
ARTICLE_PROCESSED_LINKS_CONFIG_KEY = "article_processed_links"
ARTICLE_LINK_LOCK = threading.Lock()
ARTICLE_LINKS_IN_PROGRESS: set[str] = set()
ARTICLE_PROCESSED_STORE_LOCK = threading.RLock()


def normalize_article_url(url: str) -> str:
    clean_url = str(url or "").strip()
    if not clean_url:
        return ""
    if not clean_url.startswith(("http://", "https://")):
        return clean_url
    try:
        parts = urlsplit(clean_url)
        scheme = parts.scheme.lower()
        netloc = parts.netloc.lower()
        path = parts.path.rstrip("/") if parts.path != "/" else parts.path
        return urlunsplit((scheme, netloc, path, "", ""))
    except Exception:
        return clean_url.split("#", 1)[0].split("?", 1)[0].rstrip("/")


def reserve_article_link(url: str) -> str:
    normalized_url = normalize_article_url(url)
    if not normalized_url:
        return ""
    with ARTICLE_LINK_LOCK:
        if normalized_url in ARTICLE_LINKS_IN_PROGRESS:
            return ""
        ARTICLE_LINKS_IN_PROGRESS.add(normalized_url)
    return normalized_url


def release_article_link(url: str) -> None:
    normalized_url = normalize_article_url(url)
    if not normalized_url:
        return
    with ARTICLE_LINK_LOCK:
        ARTICLE_LINKS_IN_PROGRESS.discard(normalized_url)


def load_db_processed_links() -> list[str]:
    for attempt in range(3):
        try:
            res = (
                supabase_client.table("system_configs")
                .select("config_value")
                .eq("config_name", ARTICLE_PROCESSED_LINKS_CONFIG_KEY)
                .execute()
            )
            if not res.data:
                return []
            value = res.data[0].get("config_value") or []
            if isinstance(value, list):
                return [normalize_article_url(item) for item in value if normalize_article_url(item)]
            break
        except Exception as exc:
            if attempt == 2:
                print(f"⚠️ Lỗi đọc article_processed_links trong database: {exc}")
            else:
                time.sleep(random.uniform(0.5, 1.5))
    return []


def save_db_processed_links(links: list[str]) -> bool:
    clean_links = []
    seen = set()
    for link in links:
        clean_link = normalize_article_url(link)
        if clean_link and clean_link not in seen:
            seen.add(clean_link)
            clean_links.append(clean_link)
    for attempt in range(3):
        try:
            existing = (
                supabase_client.table("system_configs")
                .select("config_name")
                .eq("config_name", ARTICLE_PROCESSED_LINKS_CONFIG_KEY)
                .execute()
            )
            payload = {"config_value": clean_links}
            if existing.data:
                supabase_client.table("system_configs").update(payload).eq(
                    "config_name", ARTICLE_PROCESSED_LINKS_CONFIG_KEY
                ).execute()
            else:
                supabase_client.table("system_configs").insert(
                    {"config_name": ARTICLE_PROCESSED_LINKS_CONFIG_KEY, **payload}
                ).execute()
            return True
        except Exception as exc:
            if attempt == 2:
                print(f"⚠️ Lỗi lưu article_processed_links trong database: {exc}")
                return False
            time.sleep(random.uniform(0.5, 1.5))
    return False


def mark_link_db_processed(url: str) -> None:
    clean_url = normalize_article_url(url)
    if not clean_url:
        return
    links = load_db_processed_links()
    if clean_url not in links:
        links.append(clean_url)
        save_db_processed_links(links)


def load_local_processed_links() -> list:
    try:
        if not os.path.exists(ARTICLE_PROCESSED_LINKS_FALLBACK_PATH):
            return []
        with open(ARTICLE_PROCESSED_LINKS_FALLBACK_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def is_link_in_local_processed(url: str) -> bool:
    clean_url = normalize_article_url(url)
    if not clean_url:
        return False
    for item in load_local_processed_links():
        if isinstance(item, str) and normalize_article_url(item) == clean_url:
            return True
        if isinstance(item, dict) and normalize_article_url(item.get("url")) == clean_url:
            return True
    return False


def mark_link_local_processed(url: str, source: str = "pipeline") -> None:
    clean_url = normalize_article_url(url)
    if not clean_url:
        return
    try:
        os.makedirs(os.path.dirname(ARTICLE_PROCESSED_LINKS_FALLBACK_PATH), exist_ok=True)
        links = []
        seen = set()
        for item in load_local_processed_links():
            item_url = item if isinstance(item, str) else item.get("url") if isinstance(item, dict) else ""
            item_url = normalize_article_url(item_url)
            if item_url and item_url not in seen:
                seen.add(item_url)
                links.append(item_url)
        if clean_url not in seen:
            links.append(clean_url)
        temp_path = ARTICLE_PROCESSED_LINKS_FALLBACK_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as fh:
            json.dump(links, fh, ensure_ascii=False, indent=2)
        os.replace(temp_path, ARTICLE_PROCESSED_LINKS_FALLBACK_PATH)
    except Exception as exc:
        print(f"⚠️ Lỗi lưu local processed links: {exc}")


def is_article_processed(url: str) -> bool:
    normalized_url = normalize_article_url(url)
    if not normalized_url:
        return False
    for attempt in range(3):
        try:
            res = (
                supabase_client.table("processed_links")
                .select("url")
                .eq("url", normalized_url)
                .execute()
            )
            if len(res.data) > 0:
                return True
            break
        except Exception as exc:
            if attempt == 2:
                print(f"⚠️ Lỗi check processed_links trên Supabase: {exc}")
            else:
                time.sleep(random.uniform(0.5, 1.5))
    if is_link_in_local_processed(normalized_url):
        return True
    return normalized_url in set(load_db_processed_links())


def mark_article_processed(url: str) -> None:
    normalized_url = normalize_article_url(url)
    if not normalized_url:
        return
    with ARTICLE_PROCESSED_STORE_LOCK:
        mark_link_local_processed(normalized_url)
        mark_link_db_processed(normalized_url)
        for attempt in range(3):
            try:
                existing = (
                    supabase_client.table("processed_links")
                    .select("url")
                    .eq("url", normalized_url)
                    .execute()
                )
                if not existing.data:
                    supabase_client.table("processed_links").insert({"url": normalized_url}).execute()
                break
            except Exception as exc:
                if attempt == 2:
                    print(
                        f"⚠️ Supabase chặn lưu processed_links, đã lưu database system_configs/local fallback: {exc}"
                    )
                else:
                    time.sleep(random.uniform(0.5, 1.5))
