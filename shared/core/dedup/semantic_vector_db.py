"""Local SQLite Semantic Vector Database powered by Gemini Embeddings.

Provides cross-pipeline semantic duplicate detection across:
- Tool TikTok (`shared/core/worker.py`)
- Tool Facebook (`apps/creator_facebook/fb_pipeline.py`)
- Tool Bài Báo (`apps/creator_article/article_pipeline_core.py`)
- Video Của Nhà Báo (`apps/creator_vnego/vnego_pipeline.py` — VNE-GO & Dân Trí DT360)

Storage:
- SQLite database in WAL mode (`data/semantic_vectors.db`) safe for multi-process
  workers reading/writing concurrently.
- Stores L2-normalized float32 embeddings (default 768 dims via `gemini-embedding-001`)
  together with normalized entities, canonical numbers, and core tokens for hybrid
  conflict guarding (prevents false positives on different people in similar news,
  e.g. Shark Thủy vs Trương Mỹ Lan).
- Gracefully degrades to no-op when `GEMINI_API_KEY` is missing or network is offline.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Sequence

import numpy as np
import requests

try:
    from dotenv import load_dotenv

    _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    load_dotenv(os.path.join(_ROOT, ".env"), override=False)
except Exception:
    _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

PROJECT_ROOT = _ROOT
DEFAULT_VECTOR_DB_PATH = os.path.join(PROJECT_ROOT, "data", "semantic_vectors.db")
DEFAULT_EMBEDDING_MODEL = os.environ.get("SEMANTIC_EMBEDDING_MODEL", "gemini-embedding-001")
DEFAULT_EMBEDDING_DIM = int(os.environ.get("SEMANTIC_EMBEDDING_DIM", "768") or "768")
DEFAULT_RETENTION_DAYS = int(os.environ.get("SEMANTIC_VECTOR_RETENTION_DAYS", "21") or "21")
MAX_VECTOR_ROWS = 5000

_DB_LOCK = threading.RLock()
_EMBED_CACHE_LOCK = threading.Lock()
_EMBED_CACHE: OrderedDict[str, np.ndarray] = OrderedDict()
_EMBED_CACHE_MAX = 256


@dataclass(frozen=True)
class SemanticMatchResult:
    is_duplicate: bool
    similarity: float
    matched_title: str = ""
    matched_url: str = ""
    matched_channel: str = ""
    matched_source: str = ""
    reason: str = ""


def _semantic_enabled() -> bool:
    flag = str(os.environ.get("SEMANTIC_VECTOR_DEDUP", "on")).strip().lower()
    return flag not in {"0", "false", "off", "no"}


def _prepare_embedding_text(title: str, body: str = "") -> str:
    clean_title = " ".join(str(title or "").split()).strip()
    clean_body = " ".join(str(body or "").split()).strip()
    if clean_title and clean_body:
        if clean_title.lower() in clean_body[: len(clean_title) + 40].lower():
            text = clean_body
        else:
            text = f"{clean_title}. {clean_body}"
    else:
        text = clean_title or clean_body
    return text[:1600].strip()


def _record_key(url: str, title: str, body: str = "") -> str:
    clean_url = str(url or "").strip()
    if clean_url:
        return clean_url
    seed = f"{str(title or '').strip().lower()}|{str(body or '')[:200].strip().lower()}"
    return "hash:" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def _connect(db_path: str = DEFAULT_VECTOR_DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS story_vectors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_key TEXT UNIQUE NOT NULL,
            url TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            body_excerpt TEXT NOT NULL DEFAULT '',
            channel_id TEXT NOT NULL DEFAULT '',
            source_type TEXT NOT NULL DEFAULT '',
            entities_json TEXT NOT NULL DEFAULT '[]',
            numbers_json TEXT NOT NULL DEFAULT '[]',
            tokens_json TEXT NOT NULL DEFAULT '[]',
            embedding BLOB NOT NULL,
            dim INTEGER NOT NULL DEFAULT 768,
            model TEXT NOT NULL DEFAULT 'gemini-embedding-001',
            created_at REAL NOT NULL
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_story_vectors_created ON story_vectors(created_at);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_story_vectors_channel ON story_vectors(channel_id);")
    return conn


def compute_gemini_embedding(
    text: str,
    *,
    model: str = DEFAULT_EMBEDDING_MODEL,
    dim: int = DEFAULT_EMBEDDING_DIM,
    timeout: int = 12,
) -> np.ndarray | None:
    """Compute a L2-normalized float32 semantic embedding via Gemini API (with multi-key failover)."""
    vec, _err = compute_gemini_embedding_with_retry(
        text,
        model=model,
        dim=dim,
        timeout=timeout,
        max_retries=1,
    )
    return vec


def compute_gemini_embedding_with_retry(
    text: str,
    *,
    model: str = DEFAULT_EMBEDDING_MODEL,
    dim: int = DEFAULT_EMBEDDING_DIM,
    timeout: int = 12,
    max_retries: int = 3,
    backoff_base: float = 0.6,
) -> tuple[np.ndarray | None, str]:
    """Compute a L2-normalized Gemini embedding with automatic multi-key quota failover + backoff retry."""
    from shared.core.gemini_keys import (
        GeminiKeyRotatableError,
        execute_with_gemini_keys,
        has_any_gemini_api_key,
        is_gemini_key_rotatable_error,
    )

    clean = " ".join(str(text or "").split()).strip()[:1600]
    if not clean:
        return None, "empty_text"
    if not has_any_gemini_api_key():
        return None, "missing_api_key"

    cache_key = f"{model}:{dim}:{hashlib.sha1(clean.encode('utf-8')).hexdigest()}"
    with _EMBED_CACHE_LOCK:
        cached = _EMBED_CACHE.get(cache_key)
        if cached is not None:
            _EMBED_CACHE.move_to_end(cache_key)
            return cached, ""

    payload = {
        "model": f"models/{model}",
        "content": {"parts": [{"text": clean}]},
        "taskType": "SEMANTIC_SIMILARITY",
        "outputDimensionality": int(dim),
    }
    attempts = max(1, int(max_retries))

    def _embed_with_key(api_key: str) -> tuple[np.ndarray | None, str]:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent?key={api_key}"
        last_err = ""
        for attempt in range(attempts):
            try:
                resp = requests.post(endpoint, json=payload, timeout=timeout)
                if resp.status_code == 200:
                    data = resp.json()
                    values = (data.get("embedding") or {}).get("values")
                    if not isinstance(values, list) or len(values) < 16:
                        last_err = "invalid_embedding_payload"
                    else:
                        vec = np.asarray(values, dtype=np.float32)
                        norm = float(np.linalg.norm(vec))
                        if norm <= 1e-12:
                            last_err = "zero_norm_vector"
                        else:
                            vec = vec / norm
                            with _EMBED_CACHE_LOCK:
                                _EMBED_CACHE[cache_key] = vec
                                if len(_EMBED_CACHE) > _EMBED_CACHE_MAX:
                                    _EMBED_CACHE.popitem(last=False)
                            return vec, ""
                else:
                    last_err = f"http_{resp.status_code}:{resp.text[:160]}"
                    should_rot, reason, cd_sec = is_gemini_key_rotatable_error(
                        resp.status_code, resp.text[:240]
                    )
                    if should_rot:
                        raise GeminiKeyRotatableError(
                            last_err,
                            status_code=resp.status_code,
                            reason=reason,
                            cooldown_seconds=cd_sec,
                        )
                    if resp.status_code not in {500, 502, 503, 504}:
                        return None, last_err
            except GeminiKeyRotatableError:
                raise
            except Exception as exc:
                last_err = str(exc)[:200]
            if attempt + 1 < attempts:
                time.sleep(backoff_base * (2**attempt))
        return None, last_err or "embedding_failed"

    try:
        return execute_with_gemini_keys(_embed_with_key, purpose="Gemini Embedding")
    except Exception as exc:
        return None, str(exc)[:200]


def compute_gemini_embeddings_batch(
    texts: Sequence[str],
    *,
    model: str = DEFAULT_EMBEDDING_MODEL,
    dim: int = DEFAULT_EMBEDDING_DIM,
    timeout: int = 25,
    batch_size: int = 32,
    max_retries: int = 3,
    backoff_base: float = 0.8,
) -> list[tuple[np.ndarray | None, str]]:
    """Batch-compute L2-normalized Gemini embeddings via `batchEmbedContents` with multi-key failover."""
    from shared.core.gemini_keys import (
        GeminiKeyRotatableError,
        execute_with_gemini_keys,
        has_any_gemini_api_key,
        is_gemini_key_rotatable_error,
    )

    if not has_any_gemini_api_key():
        return [(None, "missing_api_key") for _ in texts]

    results: list[tuple[np.ndarray | None, str]] = [(None, "pending") for _ in texts]
    pending_indices: list[tuple[int, str, str]] = []
    for idx, raw in enumerate(texts):
        clean = " ".join(str(raw or "").split()).strip()[:1600]
        if not clean:
            results[idx] = (None, "empty_text")
            continue
        ck = f"{model}:{dim}:{hashlib.sha1(clean.encode('utf-8')).hexdigest()}"
        with _EMBED_CACHE_LOCK:
            cached = _EMBED_CACHE.get(ck)
            if cached is not None:
                _EMBED_CACHE.move_to_end(ck)
                results[idx] = (cached, "")
                continue
        pending_indices.append((idx, clean, ck))

    if not pending_indices:
        return results

    step = max(1, min(64, int(batch_size or 32)))
    attempts = max(1, int(max_retries))

    for start in range(0, len(pending_indices), step):
        chunk = pending_indices[start : start + step]
        req_items = [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": clean}]},
                "taskType": "SEMANTIC_SIMILARITY",
                "outputDimensionality": int(dim),
            }
            for _, clean, _ in chunk
        ]
        batch_ok = False
        last_err = ""

        def _batch_with_key(api_key: str) -> tuple[bool, str]:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents?key={api_key}"
            err_msg = ""
            for attempt in range(attempts):
                try:
                    resp = requests.post(endpoint, json={"requests": req_items}, timeout=timeout)
                    if resp.status_code == 200:
                        embs = resp.json().get("embeddings") or []
                        if len(embs) == len(chunk):
                            for (orig_idx, _clean, ck), emb_obj in zip(chunk, embs):
                                values = (emb_obj or {}).get("values")
                                if isinstance(values, list) and len(values) >= 16:
                                    vec = np.asarray(values, dtype=np.float32)
                                    norm = float(np.linalg.norm(vec))
                                    if norm > 1e-12:
                                        vec = vec / norm
                                        with _EMBED_CACHE_LOCK:
                                            _EMBED_CACHE[ck] = vec
                                            if len(_EMBED_CACHE) > _EMBED_CACHE_MAX:
                                                _EMBED_CACHE.popitem(last=False)
                                        results[orig_idx] = (vec, "")
                                        continue
                                results[orig_idx] = (None, "invalid_batch_item")
                            return True, ""
                        err_msg = f"batch_len_mismatch:{len(embs)}!={len(chunk)}"
                    else:
                        err_msg = f"http_{resp.status_code}:{resp.text[:160]}"
                        should_rot, reason, cd_sec = is_gemini_key_rotatable_error(
                            resp.status_code, resp.text[:240]
                        )
                        if should_rot:
                            raise GeminiKeyRotatableError(
                                err_msg,
                                status_code=resp.status_code,
                                reason=reason,
                                cooldown_seconds=cd_sec,
                            )
                        if resp.status_code not in {500, 502, 503, 504}:
                            break
                except GeminiKeyRotatableError:
                    raise
                except Exception as exc:
                    err_msg = str(exc)[:200]
                if attempt + 1 < attempts:
                    time.sleep(backoff_base * (2**attempt))
            return False, err_msg

        try:
            batch_ok, last_err = execute_with_gemini_keys(_batch_with_key, purpose="Gemini Batch Embedding")
        except Exception as exc:
            batch_ok, last_err = False, str(exc)[:200]

        if not batch_ok:
            for orig_idx, clean, _ck in chunk:
                vec, err = compute_gemini_embedding_with_retry(
                    clean,
                    model=model,
                    dim=dim,
                    timeout=12,
                    max_retries=2,
                )
                results[orig_idx] = (vec, err or last_err)

    return results


_GENERIC_SEMANTIC_ENTITIES = {
    "viet nam", "vietnam", "viet", "nam", "ha noi", "ha_noi", "tphcm", "tp hcm", "hcm",
    "ho chi minh", "sai gon", "da nang", "hai phong", "can tho",
    "mien bac", "mien nam", "mien trung", "bac bo", "nam bo", "trung bo",
    "dong nam a", "chau au", "chau a", "trung dong",
    "trung quoc", "hoa ky", "my", "nhat ban", "han quoc", "thai lan", "an do",
    "philippines", "indonesia", "malaysia", "singapore", "campuchia", "lao",
    "anh", "duc", "phap", "nga", "uc", "peru", "canada", "brazil",
    "tp", "the gioi", "quoc te", "trong nuoc", "thu do", "nguoi viet",
    "nguoi", "quoc gia", "chinh phu", "nha nuoc", "bo", "tinh",
    "thanh pho", "huyen", "quan", "phuong", "xa", "duong", "pho",
    # Cơ quan, tiền tệ, loại sản phẩm/từ phổ thông hay xuất hiện ở nhiều bài khác vụ việc
    "usd", "vnd", "suv", "mpv", "top", "camera", "video", "clip", "news", "media",
    "bo cong", "bo cong an", "cuc canh", "cuc canh sat", "bo y", "bo y te",
    "so tai", "so giao thong", "ubnd", "tand", "vksnd", "csgt", "pccc", "bhxh",
    "doanh", "nhi", "gia", "thay", "trang", "chi", "truong", "ban", "phong",
    "quy", "thu", "thao", "khu", "kinh", "khanh", "mai", "lan", "loan", "thy", "tam",
    # Họ/chữ lót Việt Nam & âm tiết hay bị tách lẻ
    "nguyen", "tran", "pham", "hoang", "huynh", "phan", "dang", "bui",
    "duong", "thanh", "minh", "quoc", "trung", "dong", "tay", "bac",
    "hung", "long", "quang", "thinh", "phuc", "tien", "tuan", "linh",
    "sang", "chieu", "toi", "dem", "ngay", "thang", "mua", "the", "may",
    "giang", "ninh", "binh", "hoa", "son", "hai", "van", "duc",
    # Tên nguồn/kênh/nền tảng/hashtag tuyệt đối không phải thực thể sự kiện
    "mxh", "mxh o", "tiktok", "tiktoker", "facebook", "youtube", "youtuber",
    "vnexpress", "bao vnexpress", "dantri", "dan tri", "bao dan tri", "bao dantri", "dt360",
    "tuoi tre", "bao tuoi tre", "thanh nien", "bao thanh nien", "bao lao dong",
    "vtv", "vov", "vtv24", "vtc", "vtcnews", "cafef", "cafebiz", "kenh14", "beatvn", "yannews",
    "tinnhanh", "theanh28", "theanh28news", "thethao247", "sportsontiktok",
    "auto5", "j4f", "kienthuckinhte28", "thongtinkinhte", "znews", "soha",
    "vietnamnet", "laodong", "tienphong", "short", "shorts", "reels", "viral", "trending",
    # Chủ đề chung & mảnh tách từ địa danh lớn
    "chi minh", "ho chi", "showbiz", "pov", "the thao", "noel", "giang sinh",
    "ceo", "bo dao", "dao nha", "bao", "mang", "nhan",
}
_SOURCE_NOISE_RE = re.compile(
    r"^(?:theanh\d*|thethao\d+|auto\d+|j4f|vtv\d*|vtc\d*|k\d+|dt\d+|24h|tinnhanh\w*|yannews\w*|"
    r"kienthuc\w*|thongtin\w*|sportsontiktok|beatvn|kenh14|cafef|cafebiz|vnexpress|dantri|"
    r"tuoitre|thanhnien|vietnamnet|laodong|tienphong|znews|soha|tiktok\w*|shorts?|reels?|fyp)$",
    re.IGNORECASE,
)
_TRIVIAL_CALENDAR_NUMBERS = {str(n) for n in range(1, 32)} | {"2024", "2025", "2026", "2027"}


def _specific_entities(entities: set[str]) -> set[str]:
    out: set[str] = set()
    for raw in entities:
        norm = str(raw or "").strip().lower().replace("_", " ")
        if not norm or norm in _GENERIC_SEMANTIC_ENTITIES or _SOURCE_NOISE_RE.match(norm):
            continue
        if len(norm) < 3:
            continue
        out.add(norm)
    return out


def _specific_numbers(numbers: set[str]) -> set[str]:
    out: set[str] = set()
    for raw in numbers:
        norm = str(raw or "").strip()
        if not norm or norm in _TRIVIAL_CALENDAR_NUMBERS:
            continue
        out.add(norm)
    return out


def _overlap_score(a: set[str], b: set[str]) -> float:
    """Jaccard similarity thuần — không bị phồng giả khi so tiêu đề ngắn với script dài."""
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / len(a | b)


def _evaluate_semantic_pair(
    cosine_sim: float,
    *,
    cand_entities: set[str],
    exist_entities: set[str],
    cand_numbers: set[str],
    exist_numbers: set[str],
    cand_tokens: set[str],
    exist_tokens: set[str],
    strict_threshold: float = 0.93,
    corroborated_threshold: float = 0.87,
    anchored_threshold: float = 0.85,
) -> tuple[bool, str]:
    """Hybrid semantic + entity/number guard calibrated on `gemini-embedding-001` (768d) Vietnamese news.

    Empirical distribution on Vietnamese news (gemini-embedding-001):
    - Unrelated news median ~0.72, p90 ~0.76
    - Same-beat unrelated events (e.g. Hanoi 32°C vs Hanoi smog, Ben Thanh fire vs Bac Ninh fire): 0.78..0.87
    - True rewritten duplicates of the SAME event: >=0.85 with shared specific entities/numbers, or >=0.93 paraphrase.
    """
    spec_cand_ent = _specific_entities(cand_entities)
    spec_exist_ent = _specific_entities(exist_entities)
    shared_entities = spec_cand_ent & spec_exist_ent

    spec_cand_num = _specific_numbers(cand_numbers)
    spec_exist_num = _specific_numbers(exist_numbers)
    shared_numbers = spec_cand_num & spec_exist_num

    tok_overlap = _overlap_score(cand_tokens, exist_tokens)

    # Nếu cả 2 bài đều nêu rõ thực thể đặc thù (tên người, địa điểm cụ thể, thương hiệu, vụ án)
    # mà KHÔNG chung bất kỳ thực thể đặc thù nào -> khác vụ việc dù cùng chủ đề (VD: cháy chợ Bến Thành vs cháy Bắc Ninh)!
    has_conflicting_entities = (
        bool(spec_cand_ent)
        and bool(spec_exist_ent)
        and not shared_entities
    )
    if has_conflicting_entities and (cosine_sim < 0.96 or tok_overlap < 0.40):
        return False, ""

    # Tier A: Near-identical semantic paraphrase (không mâu thuẫn thực thể)
    if cosine_sim >= strict_threshold:
        return True, f"ngữ nghĩa={int(cosine_sim * 100)}%"

    # Tier B: Độ gần ngữ nghĩa cao (>= 0.87) + (trùng thực thể đặc thù KÈM ngữ cảnh/số liệu hoặc cos>=0.90) / >=2 số liệu đặc thù / Jaccard từ vựng cao (>= 0.35)
    entity_confirmed = bool(shared_entities) and (
        cosine_sim >= 0.90 or len(shared_numbers) >= 1 or tok_overlap >= 0.14
    )
    if cosine_sim >= corroborated_threshold and (
        entity_confirmed
        or len(shared_numbers) >= 2
        or tok_overlap >= 0.35
    ):
        parts = [f"ngữ nghĩa={int(cosine_sim * 100)}%"]
        if shared_entities:
            parts.append(f"thực thể={sorted(shared_entities)[:4]}")
        if shared_numbers:
            parts.append(f"số liệu={sorted(shared_numbers)[:3]}")
        return True, ", ".join(parts)

    # Tier C: Độ gần ngữ nghĩa khá cao (>= 0.85) neo bởi thực thể đặc thù + số liệu đặc thù hoặc ngữ cảnh chung rõ ràng
    if cosine_sim >= anchored_threshold and shared_entities and (
        len(shared_numbers) >= 1 or tok_overlap >= 0.25
    ):
        parts = [
            f"ngữ nghĩa={int(cosine_sim * 100)}%",
            f"thực thể={sorted(shared_entities)[:4]}",
        ]
        if shared_numbers:
            parts.append(f"số liệu={sorted(shared_numbers)[:3]}")
        return True, ", ".join(parts)

    return False, ""


def _prune_old_rows(conn: sqlite3.Connection, retention_days: int = DEFAULT_RETENTION_DAYS) -> None:
    cutoff = time.time() - (max(1, retention_days) * 86400)
    conn.execute("DELETE FROM story_vectors WHERE created_at < ?", (cutoff,))
    conn.execute(
        """
        DELETE FROM story_vectors
        WHERE id NOT IN (
            SELECT id FROM story_vectors ORDER BY created_at DESC LIMIT ?
        )
        """,
        (MAX_VECTOR_ROWS,),
    )


def upsert_story_vector(
    *,
    title: str,
    body: str = "",
    url: str = "",
    channel_id: str = "",
    source_type: str = "",
    entities: Sequence[str] = (),
    numbers: Sequence[str] = (),
    tokens: Sequence[str] = (),
    db_path: str = DEFAULT_VECTOR_DB_PATH,
    embed_fn: Callable[[str], np.ndarray | None] | None = None,
    created_at: float | None = None,
) -> bool:
    """Embed and upsert a processed story into the SQLite semantic vector DB."""
    if not _semantic_enabled() and embed_fn is None:
        return False
    text = _prepare_embedding_text(title, body)
    if not text:
        return False

    compute_fn = embed_fn or compute_gemini_embedding
    vec = compute_fn(text)
    if vec is None:
        return False

    vec = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-12:
        return False
    vec = vec / norm

    rec_key = _record_key(url, title, body)
    ts = float(created_at if created_at is not None else time.time())
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.execute(
                """
                INSERT INTO story_vectors (
                    record_key, url, title, body_excerpt, channel_id, source_type,
                    entities_json, numbers_json, tokens_json, embedding, dim, model, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(record_key) DO UPDATE SET
                    url=excluded.url,
                    title=excluded.title,
                    body_excerpt=excluded.body_excerpt,
                    channel_id=excluded.channel_id,
                    source_type=excluded.source_type,
                    entities_json=excluded.entities_json,
                    numbers_json=excluded.numbers_json,
                    tokens_json=excluded.tokens_json,
                    embedding=excluded.embedding,
                    dim=excluded.dim,
                    model=excluded.model,
                    created_at=excluded.created_at
                """,
                (
                    rec_key,
                    str(url or "").strip(),
                    str(title or "").strip()[:300],
                    str(body or "").strip()[:900],
                    str(channel_id or "").strip(),
                    str(source_type or "").strip(),
                    json.dumps(sorted(set(str(x) for x in entities if x)), ensure_ascii=False),
                    json.dumps(sorted(set(str(x) for x in numbers if x)), ensure_ascii=False),
                    json.dumps(sorted(set(str(x) for x in tokens if x))[:120], ensure_ascii=False),
                    vec.tobytes(),
                    int(vec.shape[0]),
                    DEFAULT_EMBEDDING_MODEL,
                    ts,
                ),
            )
            _prune_old_rows(conn)
            conn.commit()
            return True
        except Exception:
            return False
        finally:
            conn.close()


def search_semantic_duplicate(
    *,
    title: str,
    body: str = "",
    url: str = "",
    channel_id: str = "",
    scope: str = "global",
    entities: Sequence[str] = (),
    numbers: Sequence[str] = (),
    tokens: Sequence[str] = (),
    db_path: str = DEFAULT_VECTOR_DB_PATH,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    retention_hours: float | None = None,
    embed_fn: Callable[[str], np.ndarray | None] | None = None,
) -> SemanticMatchResult:
    """Search the SQLite vector DB for a semantically duplicate story."""
    if not _semantic_enabled() and embed_fn is None:
        return SemanticMatchResult(False, 0.0)
    if not os.path.isfile(db_path):
        return SemanticMatchResult(False, 0.0)

    text = _prepare_embedding_text(title, body)
    if not text:
        return SemanticMatchResult(False, 0.0)

    clean_url = str(url or "").strip()
    if retention_hours is not None and retention_hours > 0:
        cutoff = time.time() - (float(retention_hours) * 3600.0)
    else:
        cutoff = time.time() - (max(1, retention_days) * 86400)
    clean_channel = str(channel_id or "").strip().lower()

    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            if clean_url:
                row = conn.execute(
                    "SELECT title, url, channel_id, source_type FROM story_vectors WHERE url = ? AND created_at >= ? LIMIT 1",
                    (clean_url, cutoff),
                ).fetchone()
                if row:
                    return SemanticMatchResult(
                        is_duplicate=True,
                        similarity=1.0,
                        matched_title=str(row[0] or ""),
                        matched_url=str(row[1] or ""),
                        matched_channel=str(row[2] or ""),
                        matched_source=str(row[3] or ""),
                        reason="Trùng URL trong Vector DB ngữ nghĩa",
                    )

            rows = conn.execute(
                """
                SELECT title, url, channel_id, source_type, entities_json, numbers_json, tokens_json, embedding, dim
                FROM story_vectors
                WHERE created_at >= ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (cutoff, MAX_VECTOR_ROWS),
            ).fetchall()
        except Exception:
            rows = []
        finally:
            conn.close()

    if not rows:
        return SemanticMatchResult(False, 0.0)

    compute_fn = embed_fn or compute_gemini_embedding
    query_vec = compute_fn(text)
    if query_vec is None:
        return SemanticMatchResult(False, 0.0)

    query_vec = np.asarray(query_vec, dtype=np.float32).reshape(-1)
    q_norm = float(np.linalg.norm(query_vec))
    if q_norm <= 1e-12:
        return SemanticMatchResult(False, 0.0)
    query_vec = query_vec / q_norm
    q_dim = int(query_vec.shape[0])

    filtered_meta: list[tuple[Any, ...]] = []
    vectors: list[np.ndarray] = []
    for row in rows:
        if scope == "channel" and clean_channel:
            row_ch = str(row[2] or "").strip().lower()
            if row_ch and row_ch != clean_channel:
                continue
        row_dim = int(row[8] or 0)
        blob = row[7]
        if row_dim != q_dim or not blob or len(blob) != q_dim * 4:
            continue
        vectors.append(np.frombuffer(blob, dtype=np.float32))
        filtered_meta.append(row)

    if not vectors:
        return SemanticMatchResult(False, 0.0)

    mat = np.vstack(vectors)
    sims = mat @ query_vec
    top_indices = np.argsort(-sims)[:12]

    cand_entities = set(str(x) for x in entities if x)
    cand_numbers = set(str(x) for x in numbers if x)
    cand_tokens = set(str(x) for x in tokens if x)

    best = SemanticMatchResult(False, 0.0)
    for idx in top_indices:
        cos = float(sims[int(idx)])
        if cos < 0.72:
            break
        row = filtered_meta[int(idx)]
        try:
            exist_entities = set(json.loads(row[4] or "[]"))
        except Exception:
            exist_entities = set()
        try:
            exist_numbers = set(json.loads(row[5] or "[]"))
        except Exception:
            exist_numbers = set()
        try:
            exist_tokens = set(json.loads(row[6] or "[]"))
        except Exception:
            exist_tokens = set()

        is_dup, detail = _evaluate_semantic_pair(
            cos,
            cand_entities=cand_entities,
            exist_entities=exist_entities,
            cand_numbers=cand_numbers,
            exist_numbers=exist_numbers,
            cand_tokens=cand_tokens,
            exist_tokens=exist_tokens,
        )
        if is_dup:
            return SemanticMatchResult(
                is_duplicate=True,
                similarity=round(min(1.0, cos), 3),
                matched_title=str(row[0] or ""),
                matched_url=str(row[1] or ""),
                matched_channel=str(row[2] or ""),
                matched_source=str(row[3] or ""),
                reason=f"Vector DB ngữ nghĩa ({detail})",
            )
        if cos > best.similarity:
            best = SemanticMatchResult(
                is_duplicate=False,
                similarity=round(min(1.0, cos), 3),
                matched_title=str(row[0] or ""),
                matched_url=str(row[1] or ""),
                matched_channel=str(row[2] or ""),
                matched_source=str(row[3] or ""),
            )

    return best


def get_vector_db_stats(db_path: str = DEFAULT_VECTOR_DB_PATH) -> dict[str, Any]:
    if not os.path.isfile(db_path):
        return {"exists": False, "count": 0, "db_path": db_path, "model": DEFAULT_EMBEDDING_MODEL}
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            count = int(conn.execute("SELECT COUNT(*) FROM story_vectors").fetchone()[0])
        finally:
            conn.close()
    return {
        "exists": True,
        "count": count,
        "db_path": db_path,
        "size_kb": round(os.path.getsize(db_path) / 1024.0, 1),
        "model": DEFAULT_EMBEDDING_MODEL,
        "dim": DEFAULT_EMBEDDING_DIM,
    }


def backfill_from_story_fingerprints(
    *,
    fingerprints_path: str | None = None,
    db_path: str = DEFAULT_VECTOR_DB_PATH,
    limit: int = 80,
) -> int:
    """Index the most recent entries from `data/story_fingerprints.json` into SQLite Vector DB."""
    fp_path = fingerprints_path or os.path.join(PROJECT_ROOT, "data", "story_fingerprints.json")
    if not os.path.isfile(fp_path):
        return 0
    try:
        with open(fp_path, "r", encoding="utf-8") as fh:
            items = json.load(fh)
    except Exception:
        return 0
    if not isinstance(items, list):
        return 0

    existing_keys: set[str] = set()
    if os.path.isfile(db_path):
        with _DB_LOCK:
            conn = _connect(db_path)
            try:
                existing_keys = {str(r[0]) for r in conn.execute("SELECT record_key FROM story_vectors").fetchall()}
            finally:
                conn.close()

    added = 0
    recent = [x for x in items if isinstance(x, dict)][-limit:]
    for it in recent:
        title = str(it.get("title") or "").strip()
        url = str(it.get("url") or "").strip()
        if not title and not url:
            continue
        key = _record_key(url, title, "")
        if key in existing_keys:
            continue
        ok = upsert_story_vector(
            title=title,
            body=" ".join(it.get("tokens") or [])[:500],
            url=url,
            channel_id=str(it.get("channel_id") or ""),
            source_type=str(it.get("source_type") or "history"),
            entities=it.get("entities") or (),
            numbers=it.get("numbers") or (),
            tokens=it.get("tokens") or (),
            db_path=db_path,
            created_at=float(it.get("created_at") or time.time()),
        )
        if ok:
            existing_keys.add(key)
            added += 1
    return added
