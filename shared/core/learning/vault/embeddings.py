"""Text normalization, topic domain detection, semantic embeddings, and trust component scoring."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import unicodedata
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from shared.core.learning.vault.constants import *  # noqa: F401, F403

def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _clean_channel_id(value: Any) -> str:
    raw = str(value or "").strip()
    if raw.lower() in {"_global", "global", "all", "*"}:
        return GLOBAL_CHANNEL_ID
    return raw.lstrip("@").strip() or GLOBAL_CHANNEL_ID


def _norm_text(text: str) -> str:
    s = unicodedata.normalize("NFC", str(text or "")).lower()
    return re.sub(r"\s+", " ", s).strip()


def _strip_accents(text: str) -> str:
    nfd = unicodedata.normalize("NFD", str(text or ""))
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _tokenize_vi(text: str) -> list[str]:
    norm = _norm_text(text)
    tokens = re.findall(r"[0-9a-zA-ZÀ-ỹ]+", norm)
    return [t for t in tokens if len(t) >= 2 and t not in _VI_STOPWORDS]


def _token_and_bigram_set(text: str) -> set[str]:
    toks = _tokenize_vi(text)
    ascii_toks = [_strip_accents(t) for t in toks]
    bag = set(toks) | set(ascii_toks)
    for i in range(len(toks) - 1):
        bag.add(f"{toks[i]} {toks[i + 1]}")
        bag.add(f"{ascii_toks[i]} {ascii_toks[i + 1]}")
    return bag


_EDITORIAL_GENERIC_STOPWORDS = {
    "hook", "mo dau", "dau tien", "3 giay", "2 giay", "giay dau", "giay", "kich ban",
    "khan gia", "nguoi xem", "nguoi nghe", "giu chan", "tuong tac", "binh luan",
    "comment", "share", "view", "trieu view", "viral", "flop", "quy tac", "bai hoc",
    "cong thuc", "ky thuat", "thu phap", "ke chuyen", "tranh", "luon", "uu tien",
    "cau chuyen", "thong tin", "chu de", "noi dung", "chi tiet", "hieu qua",
    "truc dien", "tu nhien", "cu the", "nghich ly", "to mo", "bat ngo", "con so",
    "thong bao", "hanh chinh", "kho khan", "bao chi",
}

# P1 #6: Vietnamese semantic topic domains for strict cross-topic compatibility filtering
TOPIC_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "weather": (
        "thoi tiet", "con bao", "bao lon", "bao so", "sieu bao", "mua bao", "tam bao",
        "ap thap", "mua lon", "mua to", "mua giong", "giong loc", "lu lut", "ngap lut",
        "lu quet", "sat lo", "nang nong", "khong khi lanh", "ret dam", "ret hai",
        "nhiet do", "suong mu", "trieu cuong", "du bao thoi tiet", "thien tai",
        "han han", "mua da", "gio giat", "chim trong nuoc",
    ),
    "real_estate": (
        "bat dong san", "chung cu", "can ho", "nha dat", "dat nen", "so do", "so hong",
        "gia nha", "gia dat", "mua nha", "thue nha", "nha o xa hoi", "du an nha",
        "quy hoach", "moi gioi", "tien thue nha", "nha pho", "biet thu", "dat tho cu",
        "chuyen nhuong dat", "dau gia dat",
    ),
    "finance": (
        "gia vang", "vang sjc", "vang mieng", "vang nhan", "nhan 9999", "chung khoan",
        "vn-index", "co phieu", "lai suat", "ngan hang", "ty gia", "lam phat",
        "trai phieu", "dau tu", "tai chinh", "thue thu nhap", "bhxh", "bao hiem xa hoi",
        "tien gui", "tiet kiem", "khoi ngoai", "doanh nghiep", "ty phu", "bitcoin",
        "tien dien tu", "chuyen khoan", "gia xang", "tien dien",
    ),
    "sports": (
        "bong da", "the thao", "cau thu", "hlv", "huan luyen vien", "ban thang", "ty so",
        "vo dich", "ngoai hang anh", "world cup", "champions league", "u23", "doi tuyen",
        "tran dau", "san co", "phut bu gio", "the do", "phat den", "pickleball",
        "cau long", "bong ro", "tennis", "quan vot", "sea games", "olympic",
        "messi", "ronaldo", "mbappe", "neymar", "yamal", "real madrid", "manchester united",
    ),
    "automotive": (
        "o to", "oto", "xe dien", "xe may", "xe hoi", "vinfast", "gia lan banh",
        "pin xe", "thue pin", "sac dien", "xe xang", "dong co", "showroom",
        "sieu xe", "xe the thao", "ban tai", "suv", "sedan", "land cruiser", "mau xe",
    ),
    "showbiz": (
        "showbiz", "ca si", "dien vien", "nghe si", "hoa hau", "nguoi mau", "idol",
        "am nhac", "bo phim", "dien anh", "hau truong", "tham do", "concert",
        "scandal", "giai tri", "sao viet", "sao han", "mv ca nhac", "rapper",
        "dao dien", "phim chieu rap",
    ),
    "gaming": (
        "game", "esports", "game thu", "streamer", "lien quan", "lien minh", "pubg",
        "valorant", "free fire", "tft", "dau truong chan ly", "rank", "thach dau",
        "vi tuong", "tuong moi", "cam chon tuong", "chieu cuoi", "skin", "nap game",
        "ban game", "fps", "may chu game", "lat keo tran", "cua hang game",
    ),
    "cooking": (
        "nau an", "mon an", "cong thuc nau", "am thuc", "dau bep", "luoc ga", "luoc trung",
        "chien gion", "xao", "kho to", "nuong thit", "gia vi", "nuoc mam", "nguyen lieu",
        "canh chua", "lam banh", "pha tra", "pha ca phe", "bep an", "thit kho",
        "nau pho", "bun bo", "uop thit",
    ),
    "beauty_health": (
        "tham my", "phau thuat tham my", "filler", "botox", "nang mui", "cat mi",
        "hut mo", "da lieu", "cham soc da", "skincare", "nha khoa", "nieng rang",
        "spa", "lam dep", "tai bien tham my", "hoai tu", "tac mach", "ung thu",
        "benh vien", "bac si", "suc khoe", "so cuu", "ran can", "kich ung da", "benh ly",
    ),
    "traffic_law": (
        "giao thong", "vuot den do", "vuot den vang", "nong do con", "csgt", "phat nguoi",
        "nghi dinh", "bang lai", "tai nan giao thong", "un tac", "cao toc", "xe khach",
        "tai xe", "cong an", "phap luat", "khoi to", "bat khan cap", "lua dao", "toa an",
        "chay kho", "chay nha", "cuu hoa",
    ),
    "tech_ai": (
        "tri tue nhan tao", "chatgpt", "gemini", "openai", "nvidia", "iphone", "samsung",
        "dien thoai", "laptop", "chip ban dan", "phan mem", "cong nghe", "bao mat",
        "hacker", "du lieu ca nhan", "mang xa hoi", "thuat toan", "robot",
    ),
}

COMPATIBLE_DOMAIN_PAIRS: set[frozenset[str]] = {
    frozenset({"real_estate", "finance"}),
}

_TOPIC_DOMAIN_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    dom: tuple(
        re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])")
        for kw in keywords
    )
    for dom, keywords in TOPIC_DOMAIN_KEYWORDS.items()
}


def detect_topic_domains(text: str) -> set[str]:
    """Classify Vietnamese text into semantic topic domains using whole-phrase matching."""
    ascii_norm = _strip_accents(_norm_text(text))
    if not ascii_norm:
        return set()
    matched: set[str] = set()
    for dom, patterns in _TOPIC_DOMAIN_PATTERNS.items():
        for pat in patterns:
            if pat.search(ascii_norm):
                matched.add(dom)
                break
    return matched


def _domains_conflict(q_domains: set[str], e_domains: set[str]) -> bool:
    """Return True if query and entry belong to mutually incompatible topic domains."""
    if not q_domains or not e_domains:
        return False
    if q_domains & e_domains:
        return False
    for qd in q_domains:
        for ed in e_domains:
            if frozenset({qd, ed}) in COMPATIBLE_DOMAIN_PAIRS:
                return False
    return True


def _topical_token_and_bigram_set(text: str) -> set[str]:
    """Token/bigram bag stripped of generic editorial buzzwords so unrelated topics don't collide."""
    toks = _tokenize_vi(text)
    ascii_toks = [_strip_accents(t) for t in toks]
    filtered_pairs = [
        (t, at)
        for t, at in zip(toks, ascii_toks)
        if at not in _EDITORIAL_GENERIC_STOPWORDS
    ]
    bag: set[str] = set()
    for t, at in filtered_pairs:
        bag.add(t)
        bag.add(at)
    for i in range(len(filtered_pairs) - 1):
        bg = f"{filtered_pairs[i][0]} {filtered_pairs[i + 1][0]}"
        abg = f"{filtered_pairs[i][1]} {filtered_pairs[i + 1][1]}"
        if abg not in _EDITORIAL_GENERIC_STOPWORDS:
            bag.add(bg)
            bag.add(abg)
    return bag


def _topical_lexical_similarity(query: str, doc: str) -> float:
    q_set = _topical_token_and_bigram_set(query)
    d_set = _topical_token_and_bigram_set(doc)
    if not q_set or not d_set:
        return 0.0
    inter = q_set & d_set
    if not inter:
        return 0.0
    coverage = len(inter) / max(1, min(len(q_set), 14))
    jaccard = len(inter) / max(1, len(q_set | d_set))
    return min(1.0, round(0.65 * min(1.0, coverage) + 0.35 * jaccard, 4))


def _lexical_similarity(query: str, doc: str) -> float:
    q_set = _token_and_bigram_set(query)
    d_set = _token_and_bigram_set(doc)
    if not q_set or not d_set:
        return 0.0
    inter = q_set & d_set
    if not inter:
        return 0.0
    # Emphasize query coverage + Jaccard blend so short specific rules rank well
    coverage = len(inter) / max(1, min(len(q_set), 18))
    jaccard = len(inter) / max(1, len(q_set | d_set))
    return min(1.0, round(0.65 * min(1.0, coverage) + 0.35 * jaccard, 4))


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _calibrate_vector_similarity(raw_cos: float, model_name: str) -> float:
    """Calibrate raw cosine similarity per embedding model so unrelated texts map near 0.0."""
    m = str(model_name or "").strip().lower()
    if m.startswith(("gemini", "text-embedding")):
        # Measured empirically on gemini-embedding-001 (768d) for Vietnamese:
        # unrelated pairs ~0.71-0.76, semantic paraphrases ~0.85-0.91.
        return max(0.0, min(1.0, round((raw_cos - 0.76) / 0.15, 4)))
    if m.startswith("local-vi-semantic"):
        return max(0.0, min(1.0, round((raw_cos - 0.16) / 0.64, 4)))
    return max(0.0, min(1.0, round((raw_cos - 0.20) / 0.70, 4)))


LOCAL_EMBEDDING_MODEL = "local-vi-semantic-v1"
LOCAL_EMBEDDING_DIM = 384

# Explicit Vietnamese semantic concept clusters (maps synonyms & paraphrases to shared axes)
_VI_SEMANTIC_CONCEPTS: tuple[tuple[str, ...], ...] = (
    # Weather / storm / flood / temperature
    ("thoi tiet", "du bao thoi tiet", "khi hau", "thien tai", "mua bao"),
    ("con bao", "bao lon", "bao so", "sieu bao", "ap thap", "ap thap nhiet doi", "gio giat", "giong loc", "do bo"),
    ("mua to", "mua lon", "mua giong", "ngap lut", "ngap sau", "lu lut", "lu quet", "chim trong nuoc", "trieu cuong", "sat lo"),
    ("nang nong", "ret dam", "ret hai", "khong khi lanh", "nhiet do", "suong mu", "mua da"),
    # Real estate / housing / land / pricing
    ("bat dong san", "nha dat", "thi truong nha dat", "moi gioi", "quy hoach", "du an nha"),
    ("chung cu", "can ho", "nha o", "nha pho", "nha o xa hoi", "noi do", "mua nha", "thue nha"),
    ("dat nen", "so do", "so hong", "gia dat", "dat tho cu", "dau gia dat"),
    # Price surge / drop / affordability
    ("tang gia", "tang vot", "leo thang", "dat do", "mat bang gia moi", "tang soc", "vuot dinh", "lap dinh", "ky luc", "kho tiep can"),
    ("giam gia", "giam manh", "giam soc", "ha nhiet", "re hon", "cat lo"),
    # Finance / gold / stocks / banks / consumer wallet
    ("vang", "gia vang", "vang sjc", "vang mieng", "vang nhan", "nhan 9999", "chenh lech mua ban"),
    ("chung khoan", "vn-index", "co phieu", "khoi ngoai", "trai phieu", "dau tu", "thi truong"),
    ("ngan hang", "lai suat", "tiet kiem", "gui tien", "chuyen khoan", "ty gia", "lam phat", "thue", "bhxh"),
    ("tui tien", "thiet hai", "mat trang", "hoa don", "tien dien", "gia xang", "chi phi"),
    # Sports
    ("bong da", "san co", "tran dau", "doi tuyen", "u23", "world cup", "ngoai hang anh", "giai dau"),
    ("cau thu", "hlv", "huan luyen vien", "ban thang", "ty so", "phut bu gio", "vo dich", "phat den"),
    ("pickleball", "cau long", "bong ro", "tennis", "quan vot", "the thao"),
    # Automotive
    ("o to", "oto", "xe hoi", "xe dien", "xe xang", "xe may", "vinfast", "mau xe", "sieu xe"),
    ("gia lan banh", "pin xe", "thue pin", "sac dien", "nuoi xe", "khau hao", "dong co"),
    # Showbiz
    ("showbiz", "ca si", "dien vien", "nghe si", "hoa hau", "idol", "nguoi noi tieng", "sao viet", "sao han"),
    ("am nhac", "bo phim", "hau truong", "tham do", "concert", "scandal", "giai tri", "mv"),
    # Gaming
    ("game", "esports", "game thu", "streamer", "lien quan", "lien minh", "pubg", "valorant", "free fire"),
    ("rank", "thach dau", "tuong", "chieu cuoi", "skin", "lat keo", "nap game"),
    # Cooking / food
    ("nau an", "mon an", "am thuc", "dau bep", "cong thuc nau", "bep an", "thuc don"),
    ("luoc", "chien", "xao", "nuong", "kho", "uop", "gia vi", "nuoc mam", "nguyen lieu", "thit ga", "luoc ga", "da gion", "thom ngon"),
    # Beauty & health
    ("tham my", "phau thuat", "filler", "botox", "nang mui", "spa", "lam dep", "da lieu", "cham soc da", "nha khoa"),
    ("tai bien", "hoai tu", "tac mach", "bien chung", "ung thu", "benh vien", "bac si", "suc khoe", "so cuu", "kich ung"),
    # Traffic / law / safety
    ("giao thong", "un tac", "gio cao diem", "tuyen duong", "cao toc", "tai nan", "tai xe"),
    ("vuot den do", "vuot den vang", "nong do con", "csgt", "phat nguoi", "muc phat", "nghi dinh", "bang lai"),
    ("cong an", "phap luat", "khoi to", "bat khan cap", "lua dao", "toa an", "chay kho", "cuu hoa"),
    # Tech & AI
    ("tri tue nhan tao", "chatgpt", "gemini", "openai", "nvidia", "chip", "robot", "cong nghe"),
    ("iphone", "samsung", "dien thoai", "laptop", "phan mem", "bao mat", "hacker", "du lieu"),
    # Storytelling / editorial craft concepts (kept separate from niche topics)
    ("nghich ly", "be nguoc ky vong", "phan truc giac", "tuong nhung"),
    ("open loop", "nut that", "cau hoi mo", "diem mu thong tin", "treo cau hoi"),
    ("xung dot", "tranh luan", "gay tranh cai", "hai phe"),
    ("canh bao", "rui ro", "sai lam", "ngo nhan", "vach tran"),
    ("van pr", "thong cao", "nien bieu", "ta canh", "tuong thuat"),
)

_CONCEPT_PATTERNS: tuple[tuple[re.Pattern[str], ...], ...] = tuple(
    tuple(re.compile(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])") for phrase in cluster)
    for cluster in _VI_SEMANTIC_CONCEPTS
)


def compute_local_semantic_embedding(text: str, *, dim: int = LOCAL_EMBEDDING_DIM) -> list[float]:
    """Deterministic offline 384-d L2-normalized semantic vector for Vietnamese text.

    Balances explicit Vietnamese synonym/concept axes (first 36 dims, 61% energy when present)
    with signed feature hashing of topical tokens & bigrams across 348 dims so paraphrases
    with different surface words share high cosine similarity while unrelated texts stay near 0.
    """
    clean = _strip_accents(_norm_text(text))
    if not clean:
        return []
    concept_slots = min(len(_CONCEPT_PATTERNS), dim // 2)
    c_vec = [0.0] * concept_slots
    for idx in range(concept_slots):
        hits = 0
        for pat in _CONCEPT_PATTERNS[idx]:
            if pat.search(clean):
                hits += 1
        if hits:
            c_vec[idx] = math.log1p(hits)

    hash_span = max(1, int(dim) - concept_slots)
    h_vec = [0.0] * hash_span
    topical = _topical_token_and_bigram_set(text)
    for tok in topical:
        at = _strip_accents(tok)
        if at != tok:
            continue
        weight = 1.4 if " " in at else 1.0
        digest = hashlib.blake2b(f"t:{at}".encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "little") % hash_span
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        h_vec[bucket] += sign * weight

    c_norm = math.sqrt(sum(v * v for v in c_vec))
    h_norm = math.sqrt(sum(v * v for v in h_vec))
    if c_norm <= 1e-12 and h_norm <= 1e-12:
        return []

    vec = [0.0] * int(dim)
    if c_norm > 1e-12 and h_norm > 1e-12:
        c_scale = 0.78 / c_norm
        h_scale = 0.62578 / h_norm  # 0.78^2 + 0.62578^2 == 1.0
        for i, v in enumerate(c_vec):
            vec[i] = round(v * c_scale, 6)
        for i, v in enumerate(h_vec):
            vec[concept_slots + i] = round(v * h_scale, 6)
    elif c_norm > 1e-12:
        for i, v in enumerate(c_vec):
            vec[i] = round(v / c_norm, 6)
    else:
        for i, v in enumerate(h_vec):
            vec[concept_slots + i] = round(v / h_norm, 6)
    return vec


def _fingerprint(channel_id: str, kind: str, content: str) -> str:
    base = f"{channel_id.lower()}|{kind.lower()}|{_strip_accents(_norm_text(content))}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def _embeddings_enabled_in_env() -> bool:
    flag = str(os.environ.get("KNOWLEDGE_VAULT_EMBEDDINGS", "on")).strip().lower()
    return flag not in {"0", "false", "off", "no"}


def _get_gemini_api_key() -> str:
    key = str(os.environ.get("GEMINI_API_KEY") or "").strip()
    if key:
        return key
    env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                s = line.strip()
                if s.startswith("GEMINI_API_KEY="):
                    val = s.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except Exception:
            pass
    return ""


def compute_entry_embedding(
    text: str,
    *,
    allow_network: bool = True,
    allow_local_fallback: bool = True,
    max_retries: int = 3,
    embed_fn: Callable[[str], list[float] | None] | None = None,
) -> tuple[list[float] | None, str, str]:
    """Compute a normalized semantic embedding with retry & deterministic fallback.

    Returns `(vector_or_none, model_name, error_message)`.
    """
    clean = re.sub(r"\s+", " ", str(text or "")).strip()[:1600]
    if not clean:
        return None, "", "empty_text"

    # 1. Injectable embedder (used by tests or custom backends) with retry
    if embed_fn is not None:
        last_err = ""
        for attempt in range(max(1, int(max_retries))):
            try:
                raw = embed_fn(clean)
                if raw is not None:
                    vals = raw.tolist() if hasattr(raw, "tolist") else list(raw)
                    if len(vals) >= 4:
                        norm = math.sqrt(sum(float(x) * float(x) for x in vals))
                        if norm > 1e-12:
                            return [round(float(x) / norm, 6) for x in vals], "custom-embedding", ""
                last_err = "empty_embedding"
            except Exception as exc:
                last_err = str(exc)[:200]
            if attempt + 1 < max(1, int(max_retries)):
                continue
        return None, "", last_err or "custom_embedding_failed"

    # 2. Primary production embedder: Gemini `gemini-embedding-001` (768d) with backoff retry
    gemini_err = ""
    if allow_network and _embeddings_enabled_in_env() and _get_gemini_api_key():
        try:
            from shared.core.dedup.semantic_vector_db import (
                DEFAULT_EMBEDDING_MODEL,
                compute_gemini_embedding_with_retry,
            )

            vec_arr, err = compute_gemini_embedding_with_retry(clean, max_retries=max_retries)
            if vec_arr is not None:
                return [round(float(x), 6) for x in vec_arr.tolist()], DEFAULT_EMBEDDING_MODEL, ""
            gemini_err = err or "gemini_embedding_failed"
        except Exception as exc:
            gemini_err = str(exc)[:200]

    # 3. Deterministic local semantic embedding fallback (works 100% offline / CI)
    if allow_local_fallback:
        local_vec = compute_local_semantic_embedding(clean)
        if local_vec:
            return local_vec, LOCAL_EMBEDDING_MODEL, ""

    return None, "", gemini_err or "embedding_unavailable"


def _try_compute_embedding(text: str, *, allow_network: bool = False) -> list[float] | None:
    """Backward-compatible wrapper returning an embedding vector or None."""
    vec, _model, _err = compute_entry_embedding(
        text,
        allow_network=allow_network,
        allow_local_fallback=True,
        max_retries=2,
    )
    return vec


# ------------------------------------------------------------------
# P1 #8 & #9: Provenance Helpers & Multi-Component Trust Scoring
# ------------------------------------------------------------------
_REPUTABLE_PUBLISHERS = (
    "vnexpress", "tuoitre", "dantri", "cafef", "thanhnien", "vietnamnet",
    "vtv", "vov", "baochinhphu", "nhandan", "nld", "tienphong", "sggp",
)


def _infer_publisher_name(
    *,
    publisher_name: str = "",
    source_url: str = "",
    source: str = "operator_note",
    channel_id: str = "",
) -> str:
    clean_pub = re.sub(r"\s+", " ", str(publisher_name or "")).strip()[:120]
    if clean_pub:
        return clean_pub
    clean_url = str(source_url or "").strip()
    if clean_url.startswith(("http://", "https://")):
        parsed = urllib.parse.urlsplit(clean_url)
        host = parsed.netloc.lower().removeprefix("www.")
        if "tiktok.com" in host:
            m = re.search(r"/@([A-Za-z0-9._-]+)", parsed.path)
            return f"TikTok @{m.group(1)}" if m else "TikTok"
        if "youtube.com" in host or "youtu.be" in host:
            return "YouTube"
        if "trends.google.com" in host:
            return "Google Trends VN"
        if host:
            return host
    src = normalize_source(source)
    if src == "operator_note":
        return "Biên tập viên Adsup"
    if src == "critic_generated":
        return f"Hermes Critic ({channel_id})" if channel_id else "Hermes Critic"
    if src == "experiment_result":
        return f"Thử nghiệm A/B ({channel_id})" if channel_id else "Thử nghiệm A/B"
    if src == "trend_signal":
        return "Google Trends VN"
    if src == "competitor_video":
        return "Kênh đối thủ"
    return "Nguồn bài báo"


def _default_verification_method(
    *,
    verification_method: str = "",
    status: str = "proposed",
    source: str = "operator_note",
    ab_test_passed: bool = False,
) -> str:
    clean = re.sub(r"\s+", " ", str(verification_method or "")).strip()
    if clean:
        return clean[:80]
    if ab_test_passed or source == "experiment_result" or status == "validated":
        return "ab_hypothesis_test"
    if status == "approved":
        return "operator_review" if source != "operator_note" else "operator_authored"
    if source == "critic_generated":
        return "unverified_critic_proposal"
    return "unverified_observation"


def compute_source_quality(
    source: str,
    *,
    publisher_name: str = "",
    source_url: str = "",
) -> float:
    """Intrinsic credibility of the source provenance (independent of empirical proof!)."""
    src = normalize_source(source)
    base_map = {
        "experiment_result": 0.92,
        "operator_note": 0.85,
        "publisher_article": 0.72,
        "critic_generated": 0.66,
        "trend_signal": 0.60,
        "competitor_video": 0.56,
    }
    score = base_map.get(src, 0.60)
    hay = _strip_accents(f"{publisher_name} {source_url}").lower()
    if src == "publisher_article" and any(pub in hay for pub in _REPUTABLE_PUBLISHERS):
        score = min(0.84, score + 0.06)
    return round(max(0.10, min(0.98, score)), 3)


def compute_empirical_support(
    *,
    wins_count: int = 0,
    losses_count: int = 0,
    empirical_count: int = 0,
    status: str = "",
    source: str = "",
    ab_test_passed: bool = False,
) -> float:
    """Normalized [0.0, 1.0] empirical proof score from real tests/experiments ONLY.

    P1 #9 invariant: Untested entries MUST have empirical_support == 0.0 even when
    source_quality is very high (e.g., trusted operator_note or reputable newspaper).
    """
    eff_tests = max(
        int(empirical_count or 0),
        int(wins_count or 0),
        1 if (ab_test_passed or source == "experiment_result" or status == "validated") else 0,
    )
    if eff_tests <= 0:
        return 0.0
    # Concave saturation curve: 1->0.45, 2->0.68, 3->0.81, 4->0.89, 5+->0.94..0.98
    pos = 1.0 - math.exp(-0.60 * eff_tests)
    penalty = max(0, int(losses_count or 0)) * 0.14
    return round(max(0.0, min(0.98, pos - penalty)), 3)


def compute_freshness(
    timestamp_iso: str,
    *,
    source: str = "operator_note",
    tags: list[str] | tuple[str, ...] = (),
    now_dt: datetime | None = None,
) -> float:
    """Exponential time-decay freshness score in [0.15, 1.0]."""
    raw = str(timestamp_iso or "").strip()
    if not raw:
        return 0.70
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except Exception:
        return 0.70
    ref = now_dt or datetime.now(timezone.utc)
    age_days = max(0.0, (ref - dt).total_seconds() / 86400.0)
    src = normalize_source(source)
    tag_set = {str(t).strip().lower() for t in tags}
    if "craft_curriculum" in tag_set:
        half_life = 240.0
    elif src == "trend_signal":
        half_life = 14.0
    elif src == "experiment_result":
        half_life = 90.0
    elif src == "operator_note":
        half_life = 180.0
    else:
        half_life = 45.0
    score = math.exp(-math.log(2.0) * (age_days / half_life))
    return round(max(0.15, min(1.0, score)), 3)


def compute_final_priority(
    *,
    source_quality: float,
    empirical_support: float,
    context_relevance: float,
    freshness: float,
    scope_weight: float = 1.0,
    has_query: bool = True,
) -> float:
    """Decomposed priority score separating source quality, empirical proof, relevance, and freshness."""
    sq = max(0.0, min(1.0, float(source_quality)))
    es = max(0.0, min(1.0, float(empirical_support)))
    cr = max(0.0, min(1.0, float(context_relevance)))
    fr = max(0.0, min(1.0, float(freshness)))
    if has_query:
        raw = (0.48 * cr) + (0.24 * es) + (0.16 * sq) + (0.12 * fr)
    else:
        raw = (0.45 * es) + (0.35 * sq) + (0.20 * fr)
    return round(max(0.0, min(1.0, raw * float(scope_weight))), 4)

__all__ = ['COMPATIBLE_DOMAIN_PAIRS', 'LOCAL_EMBEDDING_DIM', 'LOCAL_EMBEDDING_MODEL', 'TOPIC_DOMAIN_KEYWORDS', '_CONCEPT_PATTERNS', '_EDITORIAL_GENERIC_STOPWORDS', '_REPUTABLE_PUBLISHERS', '_TOPIC_DOMAIN_PATTERNS', '_VI_SEMANTIC_CONCEPTS', '_calibrate_vector_similarity', '_clean_channel_id', '_cosine_similarity', '_default_verification_method', '_domains_conflict', '_embeddings_enabled_in_env', '_fingerprint', '_get_gemini_api_key', '_infer_publisher_name', '_lexical_similarity', '_norm_text', '_strip_accents', '_token_and_bigram_set', '_tokenize_vi', '_topical_lexical_similarity', '_topical_token_and_bigram_set', '_try_compute_embedding', '_utc_now', 'compute_empirical_support', 'compute_entry_embedding', 'compute_final_priority', 'compute_freshness', 'compute_local_semantic_embedding', 'compute_source_quality', 'detect_topic_domains']
