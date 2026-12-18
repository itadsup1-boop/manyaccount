"""Nhận diện và chống trùng lặp bản tin/sự kiện giữa nhiều nguồn báo khác nhau.

Khi mở rộng nhiều nguồn báo (VnExpress, Dân Trí, 24h, Tuổi Trẻ, Thanh Niên...),
cùng một sự kiện nổi bật sẽ được nhiều tòa soạn đăng tải với cách đặt tít và
hành văn khác nhau. Module này trích xuất "Dấu vân tay sự kiện" (Event DNA) dựa
trên nguyên tắc hình tháp ngược của báo chí (Tiêu đề + Mở bài 800 ký tự đầu):

1. Thực thể định danh (Named Entities): Tên riêng viết hoa, nhân vật, thương hiệu,
   mẫu sản phẩm, địa danh (VD: "Toyota Highlander", "Hải Phòng", "Chú Khôi Nhân Sự").
2. Con số đặc trưng đã chuẩn hóa (Canonical Numbers): Chuyển chữ số tiếng Việt
   ("bốn" -> "4", "một thập kỷ" -> "10", "1,6" -> "1.6") và số liệu (tiền, tuổi,
   năm, số lượng, phần trăm).
3. Từ khóa & Từ ghép cốt lõi (Core Unigrams & Bigrams): Đã chuẩn hóa từ đồng nghĩa
   báo chí ("tồn kho" / "bỏ quên" / "phủ bụi", "ô tô" / "ôtô" / "xế hộp"...).

Hoạt động ở 2 chốt chặn TRƯỚC khi gọi ChatGPT:
- Chốt 1 (Pre-Crawl): Lọc nhanh theo Tiêu đề + Sapo ngay lúc quét danh mục.
- Chốt 2 (Post-Crawl): Đối chiếu sâu Tiêu đề + 800 ký tự đầu của bài báo ngay
  sau khi cào text (mất < 5ms), chặn tuyệt đối trước khi mở Chrome ChatGPT.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_STORY_STORE_PATH = os.path.join(PROJECT_ROOT, "data", "story_fingerprints.json")
JOBS_DIR = os.path.join(PROJECT_ROOT, "data", "production_jobs")

_STORE_LOCK = threading.RLock()
VECTOR_DIM = 2048

# Thời gian lưu dấu vân tay sự kiện để chống trùng (mặc định 14 ngày)
STORY_RETENTION_DAYS = 14
MAX_STORED_STORIES = 600

# Quy đổi chữ số tiếng Việt thường gặp trên tiêu đề báo sang số chuẩn
# LƯU Ý: KHÔNG quy đổi "năm" -> "5" vì "năm" trong tiếng Việt hầu hết là đơn vị thời gian
# ("40 năm", "56 năm", "năm 2026", "cuối năm") khiến mọi bài đều bị nhồi thêm số '5'!
_VIET_NUMBER_WORDS = {
    "một": "1",
    "hai": "2",
    "ba": "3",
    "bốn": "4",
    "tư": "4",
    "sáu": "6",
    "bảy": "7",
    "tám": "8",
    "chín": "9",
    "mười": "10",
    "chục": "10",
    "thập kỷ": "10 năm",
    "thập niên": "10 năm",
}

_TRIVIAL_CALENDAR_NUMBERS = {str(n) for n in range(1, 32)} | {"2024", "2025", "2026", "2027"}

_RECURRING_DAILY_PATTERNS = (
    "thoi tiet dem",
    "thoi tiet ngay",
    "du bao thoi tiet",
    "khong khi lanh",
    "gia vang",
    "vang sjc",
    "ty gia",
    "gia xang",
    "gia dau",
    "gia ca phe",
    "gia ho tieu",
    "gia heo hoi",
    "gia lon hoi",
    "chung khoan hom nay",
    "vn-index",
    "vnindex",
)
RECURRING_DAILY_RETENTION_SECONDS = 30 * 3600  # 30 giờ (cùng ngày vẫn chặn, qua ngày mới cho lấy!)


def is_recurring_daily_news(title: str, body: str = "") -> bool:
    """Nhận diện tin cập nhật định kỳ theo ngày (thời tiết, giá vàng, tỷ giá, giá nông sản...)."""
    sample = _strip_accents(f"{title or ''} {(body or '')[:180]}")
    return any(pat in sample for pat in _RECURRING_DAILY_PATTERNS)

# Quy đổi các cụm từ đồng nghĩa báo chí phổ biến về dạng chuẩn
_SYNONYM_REPLACEMENTS = (
    (r"\bô\s+tô\b", "oto"),
    (r"\bôtô\b", "oto"),
    (r"\bxế\s+hộp\b", "oto"),
    (r"\btp\.?\s*hcm\b", "tphcm"),
    (r"\bthành\s+phố\s+hồ\s+chí\s+minh\b", "tphcm"),
    (r"\bsài\s+gòn\b", "tphcm"),
    (r"\bđô\s+la\s+mỹ\b", "usd"),
    (r"\bđô\s+la\b", "usd"),
    (r"\btỉ\b", "tỷ"),
    (r"\bbỏ\s+quên\b", "ton_kho"),
    (r"\btồn\s+kho\b", "ton_kho"),
    (r"\bphủ\s+bụi\b", "ton_kho"),
    (r"\bđắp\s+chiếu\b", "ton_kho"),
    (r"\brao\s+bán\b", "chao_ban"),
    (r"\bchào\s+bán\b", "chao_ban"),
    (r"\bphát\s+giá\b", "chao_ban"),
    (r"\btìm\s+chủ\s+mới\b", "chao_ban"),
)

_STOPWORDS = {
    "và", "của", "các", "những", "cho", "trong", "với", "được", "trên", "tại",
    "từ", "về", "khi", "đến", "theo", "sau", "trước", "này", "đó", "đã", "đang",
    "sẽ", "có", "không", "là", "một", "nhiều", "người", "việc", "như", "nhưng",
    "hoặc", "vì", "do", "để", "cũng", "vẫn", "còn", "mới", "cũ", "rất", "quá",
    "hơn", "nhất", "năm", "tháng", "ngày", "giờ", "phút", "chiếc", "cái", "con",
    "bài", "tin", "báo", "khiến", "bất", "ngờ", "xôn", "xao", "hé", "lộ", "chính",
    "thức", "vừa", "liên", "tục", "cách", "làm", "sao", "nào", "gì", "ai", "đâu",
    "biết", "thêm", "xem", "ngay", "đây", "qua", "lại", "ra", "vào", "lên", "xuống",
}

# Các từ đầu câu viết hoa phổ biến không phải tên riêng
_COMMON_SENTENCE_STARTERS = {
    "nhưng", "tuy", "ngoài", "theo", "trong", "trên", "dưới", "trước", "sau",
    "hiện", "nhiều", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám",
    "chín", "mười", "các", "những", "người", "chiếc", "công", "việc", "hình",
    "ảnh", "video", "thông", "tin", "bất", "ngờ", "xôn", "xao", "mới", "đây",
    "vừa", "qua", "khi", "nếu", "với", "cho", "được", "đang", "sẽ", "đã",
    "tại", "từ", "đến", "về", "cách", "lô", "dàn", "loạt", "nhóm", "đội",
    "thầy", "cô", "chị", "anh", "ông", "bà", "bé", "em", "bạn", "chàng",
    "trường", "phòng", "nhà", "khu", "làng", "quê", "thời", "cảnh", "cháy",
    "lũ", "mưa", "bão", "nổ", "vụ", "vì", "sao", "làm", "xem", "ngắm",
    "cận", "toàn", "diễn", "biến", "nhìn", "để", "từ", "lập", "bắt", "khởi",
    "doanh", "giá", "bảng", "tổng", "chọn", "mua", "bán", "tăng", "giảm",
    "kinh", "phản", "trào", "cộng", "học", "sinh", "viên", "nữ", "nam",
}

_SOURCE_CHANNEL_NOISE_RE = re.compile(
    r"^(?:theanh\d*|thethao\d+|auto\d+|j4f|vtv\d*|vtc\d*|k\d+|dt\d+|24h|tinnhanh\w*|yannews\w*|"
    r"kienthuc\w*|thongtin\w*|sportsontiktok|beatvn|kenh14|cafef|cafebiz|vnexpress|dantri|"
    r"tuoitre|thanhnien|vietnamnet|laodong|tienphong|znews|soha|tiktok\w*|shorts?|reels?|fyp)$",
    re.IGNORECASE,
)


def _strip_accents(text: str) -> str:
    raw = str(text or "").lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", raw)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _normalize_text_for_matching(text: str) -> str:
    cleaned = str(text or "").strip().lower()
    # Chuẩn hóa số thập phân kiểu Việt Nam: 1,6 -> 1.6
    cleaned = re.sub(r"(\d),(\d)", r"\1.\2", cleaned)
    for pattern, repl in _SYNONYM_REPLACEMENTS:
        cleaned = re.sub(pattern, repl, cleaned, flags=re.IGNORECASE)
    for word, digit in _VIET_NUMBER_WORDS.items():
        cleaned = re.sub(rf"\b{re.escape(word)}\b", digit, cleaned, flags=re.IGNORECASE)
    return cleaned


def extract_named_entities(title: str, body: str = "") -> set[str]:
    """Trích xuất tên riêng / thương hiệu / mã hiệu (VD: 'toyota highlander', 'ninh binh', 'xl7').

    Tự động bỏ qua hashtag/handle kênh nguồn (#theanh28, #thethao247...), từ viết hoa đầu câu
    và không xé lẻ cụm danh từ Việt thành các âm tiết đơn gây nhiễu ('ninh', 'lan', 'mai', 'gia').
    """
    combined_raw = f"{title or ''}. {(body or '')[:800]}"
    # Loại bỏ hashtag (#theanh28, #shorts) & handle (@tenkenh) trước khi trích thực thể
    combined = re.sub(r"[#@][A-Za-z0-9_.\-]+", " ", combined_raw)
    entities: set[str] = set()

    # 1. Bắt chuỗi 2-4 từ viết hoa liên tiếp (Tên người, Địa danh, Tổ chức, Thương hiệu)
    cap_phrases = re.findall(
        r"\b([A-ZÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴÈÉẸẺẼÊỀẾỆỂỄÌÍỊỈĨÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐ]"
        r"[a-zA-Z0-9àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ\-]*"
        r"(?:\s+[A-ZÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴÈÉẸẺẼÊỀẾỆỂỄÌÍỊỈĨÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐ]"
        r"[a-zA-Z0-9àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ\-]*)+)",
        combined,
    )
    phrase_words_seen: set[str] = set()
    for phrase in cap_phrases:
        words = phrase.strip().split()
        # Bỏ từ đầu câu thông thường nếu đứng đầu cụm
        while words and words[0].lower() in _COMMON_SENTENCE_STARTERS:
            words = words[1:]
        if not words:
            continue
        norm = _strip_accents(" ".join(words)).strip()
        if len(norm) >= 4 and norm not in _GENERIC_ENTITIES and not _SOURCE_CHANNEL_NOISE_RE.match(norm):
            entities.add(norm)
            norm_parts = norm.split()
            for w in norm_parts:
                phrase_words_seen.add(w)
            # Giữ cụm 2 từ kề nhau cho chuỗi tên dài (VD: 'Thuận An Bình Dương' -> 'thuan an', 'binh duong'),
            # tuyệt đối KHÔNG tách thành 1 âm tiết đơn ('ninh', 'lan', 'mai', 'gia').
            if len(norm_parts) >= 3:
                for i in range(len(norm_parts) - 1):
                    bigram_ent = f"{norm_parts[i]} {norm_parts[i + 1]}"
                    if (
                        len(bigram_ent) >= 5
                        and bigram_ent not in _GENERIC_ENTITIES
                        and not _SOURCE_CHANNEL_NOISE_RE.match(bigram_ent)
                    ):
                        entities.add(bigram_ent)

    # 2. Bắt từ viết tắt in hoa (BMW, FIFA, UAV, SJC...), mã sản phẩm/model (XL7, SU7, CX-5, XTC-03)
    #    và tên riêng nước ngoài / thương hiệu đứng GIỮA câu (không lấy từ viết hoa đầu câu tiếng Việt!)
    for m in re.finditer(
        r"\b([A-Z]{2,}[A-Za-z0-9\-]*|[A-Za-z]{1,6}[\-]?\d+[A-Za-z0-9\-]*|[A-Z][a-z]{3,}(?:-[A-Za-z]+)?)\b",
        combined,
    ):
        token = m.group(1)
        low = token.lower()
        if low in _COMMON_SENTENCE_STARTERS or low in _STOPWORDS:
            continue
        if token.isdigit():
            continue
        norm_tok = _strip_accents(low).replace("-", "")
        if len(norm_tok) < 3 or norm_tok in _GENERIC_ENTITIES or _SOURCE_CHANNEL_NOISE_RE.match(norm_tok):
            continue
        # Bỏ qua từ đơn đã thuộc cụm 2+ từ (tránh tách 'Ninh Bình' -> 'ninh', 'Thái Lan' -> 'lan')
        is_acronym_or_code = token.isupper() or bool(re.search(r"\d", token))
        if not is_acronym_or_code:
            # Bỏ qua từ viết hoa ngay đầu chuỗi / sau dấu chấm, dấu gạch đứng, ngoặc kép, hai chấm
            prefix_ctx = combined[max(0, m.start() - 3) : m.start()]
            if m.start() == 0 or re.search(r"[.!?\n|:\"“'‘]\s*$", prefix_ctx):
                continue
            if norm_tok in phrase_words_seen:
                continue
        entities.add(norm_tok)

    return entities


def extract_key_numbers(title: str, body: str = "") -> set[str]:
    """Trích xuất các con số đặc trưng của sự kiện (loại bỏ năm hiện tại 2025/2026 và số 1-2 quá phổ biến ở thân bài)."""
    title_norm = _normalize_text_for_matching(title or "")
    body_norm = _normalize_text_for_matching((body or "")[:600])

    nums: set[str] = set()
    # Mọi con số xuất hiện ngay trên Tiêu đề đều rất quan trọng (VD: "4 chiếc", "2000m2", "1.6 tỷ")
    # Hỗ trợ cả số dính đơn vị đo (2000m2, 500kg, 150km) nhưng không ăn mã chữ-số (XL7, SU7, U17)
    num_pat = r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?(?=$|[^0-9.,]|[.,](?:\s|$))"
    for match in re.findall(num_pat, title_norm):
        if match not in {"2025", "2026"}:
            nums.add(match)

    # Trong phần mở bài, lấy các số >= 2 chữ số hoặc số thập phân (tránh nhiễu số 1, 2)
    for match in re.findall(num_pat, body_norm):
        if match in {"2025", "2026"}:
            continue
        if "." in match or len(match) >= 2:
            nums.add(match)

    return nums


def extract_content_tokens(title: str, body: str = "") -> tuple[set[str], set[str]]:
    """Trả về (unigrams, bigrams) đã bỏ dấu và loại hư từ."""
    # Tiêu đề được nhân đôi trọng số ngữ cảnh kết hợp với 600 ký tự mở bài
    raw = _normalize_text_for_matching(f"{title or ''} {(body or '')[:600]}")
    tokens = [
        _strip_accents(tok)
        for tok in re.findall(r"[\w]+", raw, flags=re.UNICODE)
        if len(tok) >= 2 and tok not in _STOPWORDS and not tok.isdigit()
    ]
    unigrams = {t for t in tokens if len(t) >= 3}
    bigrams = {f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)}
    return unigrams, bigrams


def build_content_vector(
    title: str,
    body: str = "",
    *,
    entities: list[str] | set[str] | None = None,
    numbers: list[str] | set[str] | None = None,
    dim: int = VECTOR_DIM,
) -> np.ndarray:
    """Chuyển nội dung bài báo (Tiêu đề + Mở bài + Thực thể + Số liệu) thành Vector L2-normalized.

    Sử dụng Feature Hashing có dấu (Signed Random Projection / Weinberger Trick) trên
    không gian ``dim=2048`` chiều kết hợp:
    - Từ đơn (unigrams) & cụm 2 từ (bigrams) đã chuẩn hóa từ đồng nghĩa
    - Cụm 3 từ liên tiếp (trigrams) bắt cấu trúc sự kiện
    - Thực thể định danh (nhân hệ số trọng số x3.0)
    - Con số định danh (nhân hệ số trọng số x2.5)
    - Sublinear TF scaling ``1 + log(tf)`` giúp bài dài và bài ngắn có vector tương đương.
    """
    vec = np.zeros(dim, dtype=np.float32)
    norm_title = _normalize_text_for_matching(title or "")
    norm_body = _normalize_text_for_matching((body or "")[:1200])

    # Tiêu đề mang thông tin cốt lõi nên nhân hệ số 2 lần so với thân bài
    raw_text = f"{norm_title} {norm_title} {norm_body}"
    tokens = [
        _strip_accents(tok)
        for tok in re.findall(r"[\w]+", raw_text, flags=re.UNICODE)
        if len(tok) >= 2 and tok not in _STOPWORDS
    ]
    if not tokens:
        return vec

    feature_weights: Counter[str] = Counter()
    for tok in tokens:
        feature_weights[f"u:{tok}"] += 1.0
    for i in range(len(tokens) - 1):
        feature_weights[f"b:{tokens[i]}_{tokens[i + 1]}"] += 1.4
    for i in range(len(tokens) - 2):
        feature_weights[f"t:{tokens[i]}_{tokens[i + 1]}_{tokens[i + 2]}"] += 1.2

    for ent in (entities or extract_named_entities(title, body)):
        feature_weights[f"ent:{ent}"] += 3.2
    for num in (numbers or extract_key_numbers(title, body)):
        feature_weights[f"num:{num}"] += 2.6

    for feat, count in feature_weights.items():
        # Sublinear TF scaling: 1 + ln(count)
        weight = 1.0 + math.log(count) if count > 1.0 else count
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h_val = int.from_bytes(digest, "little")
        idx = h_val % dim
        sign = 1.0 if ((h_val >> 32) & 1) == 0 else -1.0
        vec[idx] += sign * float(weight)

    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return vec


def vector_cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Tính độ tương đồng Cosine (0.0 .. 1.0) giữa 2 vector nội dung L2-normalized."""
    if vec_a.size == 0 or vec_b.size == 0 or vec_a.shape != vec_b.shape:
        return 0.0
    dot = float(np.dot(vec_a, vec_b))
    return max(0.0, min(1.0, dot))


def _vector_to_sparse(vec: np.ndarray) -> dict[int, float]:
    nz_indices = np.flatnonzero(np.abs(vec) > 1e-4)
    return {int(i): round(float(vec[i]), 4) for i in nz_indices}


def build_title_vector(
    title: str,
    *,
    entities: list[str] | set[str] | None = None,
    numbers: list[str] | set[str] | None = None,
    dim: int = VECTOR_DIM,
) -> np.ndarray:
    """Chuyển riêng phần TITLE bài báo thành một Vector 2048 chiều L2-normalized."""
    return build_content_vector(
        title=title,
        body="",
        entities=entities if entities is not None else extract_named_entities(title, ""),
        numbers=numbers if numbers is not None else extract_key_numbers(title, ""),
        dim=dim,
    )


def build_story_fingerprint(
    *,
    title: str,
    body: str = "",
    url: str = "",
    channel_id: str = "",
) -> dict[str, Any]:
    """Tạo hồ sơ dấu vân tay gồm 2 Vector riêng biệt: Title Vector + Content Vector."""
    entities = sorted(extract_named_entities(title, body))
    numbers = sorted(extract_key_numbers(title, body))
    title_entities = sorted(extract_named_entities(title, ""))
    title_numbers = sorted(extract_key_numbers(title, ""))
    unigrams, bigrams = extract_content_tokens(title, body)
    title_unigrams, title_bigrams = extract_content_tokens(title, "")

    title_vec = build_title_vector(title, entities=title_entities, numbers=title_numbers)
    content_vec = build_content_vector(title, body, entities=entities, numbers=numbers)

    return {
        "url": str(url or "").strip(),
        "channel_id": str(channel_id or "").strip(),
        "title": str(title or "").strip(),
        "created_at": time.time(),
        "entities": entities,
        "numbers": numbers,
        "title_tokens": sorted(title_unigrams),
        "title_bigrams": sorted(title_bigrams),
        "tokens": sorted(unigrams)[:80],
        "bigrams": sorted(bigrams)[:60],
        "title_vector_sparse": _vector_to_sparse(title_vec),
        "vector_sparse": _vector_to_sparse(content_vec),
    }


def _reconstruct_title_vector(fp: Mapping[str, Any], dim: int = VECTOR_DIM) -> np.ndarray:
    sparse = fp.get("title_vector_sparse")
    if isinstance(sparse, Mapping) and sparse:
        vec = np.zeros(dim, dtype=np.float32)
        for k, v in sparse.items():
            try:
                idx = int(k)
                if 0 <= idx < dim:
                    vec[idx] = float(v)
            except (TypeError, ValueError):
                continue
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec /= norm
        return vec
    return build_title_vector(str(fp.get("title") or ""), dim=dim)


def _reconstruct_vector(fp: Mapping[str, Any], dim: int = VECTOR_DIM) -> np.ndarray:
    sparse = fp.get("vector_sparse")
    if isinstance(sparse, Mapping) and sparse:
        vec = np.zeros(dim, dtype=np.float32)
        for k, v in sparse.items():
            try:
                idx = int(k)
                if 0 <= idx < dim:
                    vec[idx] = float(v)
            except (TypeError, ValueError):
                continue
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec /= norm
        return vec
    return build_content_vector(
        str(fp.get("title") or ""),
        " ".join(fp.get("tokens") or []),
        entities=fp.get("entities") or [],
        numbers=fp.get("numbers") or [],
        dim=dim,
    )


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    union = len(a | b)
    pure_jaccard = inter / union
    # Chỉ pha thêm tỷ lệ overlap nhẹ khi có ít nhất 3 từ trùng để không phồng giả tiêu đề ngắn
    if inter < 3:
        return pure_jaccard
    denom = min(len(a), len(b))
    return 0.25 * (inter / denom) + 0.75 * pure_jaccard


@dataclass(frozen=True)
class StoryMatchResult:
    is_duplicate: bool
    similarity: float
    matched_title: str = ""
    matched_url: str = ""
    reason: str = ""


_GENERIC_ENTITIES = {
    # Địa danh/quốc gia quá rộng (hàng chục tin khác nhau mỗi ngày)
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
    # Họ/chữ lót Việt Nam & từ đơn hay bị tách ra từ cụm viết hoa
    "nguyen", "tran", "pham", "hoang", "huynh", "phan", "dang", "bui",
    "duong", "thanh", "minh", "quoc", "trung", "dong", "tay", "bac",
    "hung", "long", "quang", "thinh", "phuc", "tien", "tuan", "linh",
    "sang", "chieu", "toi", "dem", "ngay", "thang", "mua", "the", "may",
    "giang", "ninh", "binh", "hoa", "son", "hai", "van", "duc",
    # Tên nguồn/kênh/nền tảng/hashtag tuyệt đối không phải tên sự kiện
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


def compare_story_fingerprints(
    candidate_fp: Mapping[str, Any],
    existing_fp: Mapping[str, Any],
    *,
    threshold: float = 0.56,
) -> StoryMatchResult:
    """So sánh 2 hồ sơ sự kiện để xác định có phải cùng 1 vụ việc/bản tin hay không."""
    cand_url = str(candidate_fp.get("url") or "").strip()
    exist_url = str(existing_fp.get("url") or "").strip()
    if cand_url and exist_url and cand_url == exist_url:
        return StoryMatchResult(
            is_duplicate=True,
            similarity=1.0,
            matched_title=str(existing_fp.get("title") or ""),
            matched_url=exist_url,
            reason="Trùng URL bài báo",
        )

    c_ent = set(candidate_fp.get("entities") or [])
    e_ent = set(existing_fp.get("entities") or [])
    c_num = set(candidate_fp.get("numbers") or [])
    e_num = set(existing_fp.get("numbers") or [])
    c_tok = set(candidate_fp.get("tokens") or [])
    e_tok = set(existing_fp.get("tokens") or [])
    c_big = set(candidate_fp.get("bigrams") or [])
    e_big = set(existing_fp.get("bigrams") or [])
    c_ttok = set(candidate_fp.get("title_tokens") or [])
    e_ttok = set(existing_fp.get("title_tokens") or [])

    shared_entities = c_ent & e_ent
    specific_shared_entities = {
        e for e in shared_entities
        if e not in _GENERIC_ENTITIES and not _SOURCE_CHANNEL_NOISE_RE.match(e)
    }
    shared_numbers = c_num & e_num
    specific_shared_numbers = {
        n for n in shared_numbers if str(n).strip() not in _TRIVIAL_CALENDAR_NUMBERS
    }
    shared_title_tokens = c_ttok & e_ttok

    ent_sim = _jaccard(c_ent, e_ent)
    num_sim = _jaccard(c_num, e_num)
    tok_sim = _jaccard(c_tok, e_tok)
    big_sim = _jaccard(c_big, e_big)
    title_sim = _jaccard(c_ttok, e_ttok)

    # 1) Độ gần Title Vector (2048 chiều)
    tvec_c = _reconstruct_title_vector(candidate_fp)
    tvec_e = _reconstruct_title_vector(existing_fp)
    title_vec_sim = vector_cosine_similarity(tvec_c, tvec_e)

    # 2) Độ gần Content Vector (2048 chiều — bao gồm cả nội dung bài báo)
    vec_c = _reconstruct_vector(candidate_fp)
    vec_e = _reconstruct_vector(existing_fp)
    content_vec_sim = vector_cosine_similarity(vec_c, vec_e)

    # Nếu cả hai bài đều có thực thể đặc thù rõ ràng nhưng KHÔNG chung thực thể đặc thù nào
    # hay độ tương đồng tiêu đề thấp -> khác vụ việc (VD: cháy Ninh Bình vs cháy Bắc Ninh)
    c_spec_ent = {e for e in c_ent if e not in _GENERIC_ENTITIES and not _SOURCE_CHANNEL_NOISE_RE.match(e)}
    e_spec_ent = {e for e in e_ent if e not in _GENERIC_ENTITIES and not _SOURCE_CHANNEL_NOISE_RE.match(e)}
    if c_spec_ent and e_spec_ent and not specific_shared_entities and title_sim < 0.40 and title_vec_sim < 0.45:
        return StoryMatchResult(False, round(min(content_vec_sim, tok_sim) * 0.3, 3))

    # Công thức điểm sự kiện tổng hợp kết hợp cả Title Vector lẫn Content Vector:
    score = (
        0.28 * content_vec_sim
        + 0.25 * title_vec_sim
        + 0.20 * ent_sim
        + 0.14 * title_sim
        + 0.08 * tok_sim
        + 0.05 * num_sim
    )

    # Chốt A: Riêng Title Vector rất gần nhau (>= 0.60) + chung chủ thể/số liệu đặc thù
    if title_vec_sim >= 0.60 and (specific_shared_entities or specific_shared_numbers or len(shared_title_tokens) >= 4):
        score = max(score, title_vec_sim, 0.75)
    # Chốt B: Title giật tít khác nhau nhưng Content Vector rất gần nhau (>= 0.56) + chung chủ thể/số liệu đặc thù
    if content_vec_sim >= 0.56 and (specific_shared_entities or len(specific_shared_numbers) >= 2):
        score = max(score, content_vec_sim, 0.76)
    # Chốt C: Trùng >= 2 thực thể đặc thù + >= 1 số liệu đặc thù (KHÔNG tính ngày 1..31) + vector thực sự gần (>= 0.28)
    if (
        len(specific_shared_entities) >= 2
        and len(specific_shared_numbers) >= 1
        and (content_vec_sim >= 0.28 or title_vec_sim >= 0.28)
    ):
        score = max(score, 0.80, content_vec_sim, title_vec_sim)
    # Chốt D: Trùng >= 1 thực thể đặc thù + >= 2 số liệu đặc thù (KHÔNG tính ngày 1..31) + vector thực sự gần (>= 0.28)
    elif (
        len(specific_shared_entities) >= 1
        and len(specific_shared_numbers) >= 2
        and (content_vec_sim >= 0.28 or title_vec_sim >= 0.28)
    ):
        score = max(score, 0.76, content_vec_sim, title_vec_sim)
    # Chốt E: Tiêu đề trùng khớp từ vựng cao (>= 62%) VÀ vector cũng gần (>= 0.42)
    elif (
        title_sim >= 0.62
        and (title_vec_sim >= 0.42 or content_vec_sim >= 0.42)
        and (specific_shared_entities or specific_shared_numbers or len(shared_title_tokens) >= 4)
    ):
        score = max(score, 0.72)

    score = round(min(1.0, score), 3)
    if score >= threshold:
        details = [
            f"title_vec={int(title_vec_sim * 100)}%",
            f"content_vec={int(content_vec_sim * 100)}%",
        ]
        if specific_shared_entities:
            details.append(f"thực thể={sorted(specific_shared_entities)[:4]}")
        if specific_shared_numbers:
            details.append(f"số liệu={sorted(specific_shared_numbers)[:4]}")
        reason_str = f"Độ trùng sự kiện {int(score * 100)}% ({', '.join(details)})"
        return StoryMatchResult(
            is_duplicate=True,
            similarity=score,
            matched_title=str(existing_fp.get("title") or ""),
            matched_url=exist_url,
            reason=reason_str,
        )
    return StoryMatchResult(False, score)


def _load_story_store(store_path: str = DEFAULT_STORY_STORE_PATH) -> list[dict[str, Any]]:
    with _STORE_LOCK:
        items: list[dict[str, Any]] = []
        if os.path.isfile(store_path):
            try:
                with open(store_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, list):
                    items = [x for x in loaded if isinstance(x, dict)]
            except Exception:
                items = []

        if (
            not items
            and os.path.abspath(store_path) == os.path.abspath(DEFAULT_STORY_STORE_PATH)
            and os.path.isdir(JOBS_DIR)
        ):
            items = _bootstrap_from_production_jobs()
            if items:
                _save_story_store(items, store_path=store_path)

        cutoff = time.time() - (STORY_RETENTION_DAYS * 86400)
        return [x for x in items if float(x.get("created_at") or 0) >= cutoff]


def _save_story_store(items: list[dict[str, Any]], store_path: str = DEFAULT_STORY_STORE_PATH) -> None:
    with _STORE_LOCK:
        try:
            os.makedirs(os.path.dirname(store_path), exist_ok=True)
            cutoff = time.time() - (STORY_RETENTION_DAYS * 86400)
            valid = [x for x in items if isinstance(x, dict) and float(x.get("created_at") or 0) >= cutoff]
            valid = valid[-MAX_STORED_STORIES:]
            tmp = store_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(valid, f, ensure_ascii=False, indent=2)
            os.replace(tmp, store_path)
        except Exception:
            pass


def _bootstrap_from_production_jobs(limit: int = 80) -> list[dict[str, Any]]:
    """Tự động nạp dấu vân tay của các bài báo đã dựng gần đây trong data/production_jobs."""
    import glob

    if not os.path.isdir(JOBS_DIR):
        return []
    job_dirs = sorted(glob.glob(os.path.join(JOBS_DIR, "prod_*")), key=os.path.getmtime, reverse=True)[:limit]
    bootstrapped: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for jdir in reversed(job_dirs):
        sb_path = os.path.join(jdir, "storyboard.json")
        job_path = os.path.join(jdir, "job.json")
        if not os.path.isfile(sb_path):
            continue
        try:
            with open(sb_path, "r", encoding="utf-8") as f:
                sb = json.load(f)
            job_meta = {}
            if os.path.isfile(job_path):
                with open(job_path, "r", encoding="utf-8") as jf:
                    job_meta = json.load(jf)
            url = str(sb.get("source_url") or job_meta.get("source_url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            title = str(sb.get("title_tiktok") or sb.get("hook") or "").strip()
            body = str(sb.get("script_voice") or "").strip()
            channel_id = str(job_meta.get("channel_id") or "").strip()
            fp = build_story_fingerprint(title=title, body=body, url=url, channel_id=channel_id)
            fp["created_at"] = os.path.getmtime(sb_path)
            bootstrapped.append(fp)
        except Exception:
            continue
    return bootstrapped


def check_duplicate_story(
    *,
    title: str,
    body: str = "",
    url: str = "",
    channel_id: str = "",
    scope: str = "global",
    threshold: float = 0.56,
    store_path: str = DEFAULT_STORY_STORE_PATH,
    extra_fingerprints: list[Mapping[str, Any]] | None = None,
    use_semantic: bool = True,
    semantic_db_path: str | None = None,
) -> StoryMatchResult:
    """Kiểm tra xem bài báo/video (title + body) có trùng sự kiện với bài đã làm chưa.

    Kết hợp 2 lớp:
    1. Event DNA nội bộ (Vector 2048 chiều + tên riêng + số liệu, <5ms, không tốn API).
    2. Semantic Vector DB (`data/semantic_vectors.db`, Gemini Embedding 768 chiều + SQLite WAL)
       để bắt luôn các bài viết lại khác hẳn câu chữ/tít.
    """
    if not str(title or "").strip() and not str(body or "").strip():
        return StoryMatchResult(False, 0.0)

    cand_fp = build_story_fingerprint(title=title, body=body, url=url, channel_id=channel_id)
    stored = _load_story_store(store_path=store_path)
    pool: list[Mapping[str, Any]] = list(stored)
    if extra_fingerprints:
        pool.extend(extra_fingerprints)

    best_match = StoryMatchResult(False, 0.0)
    clean_channel = str(channel_id or "").strip().lower()
    recurring_daily = is_recurring_daily_news(title, body)
    recurring_cutoff = time.time() - RECURRING_DAILY_RETENTION_SECONDS

    for existing in reversed(pool):
        if scope == "channel" and clean_channel:
            ex_ch = str(existing.get("channel_id") or "").strip().lower()
            if ex_ch and ex_ch != clean_channel:
                continue
        if recurring_daily:
            ex_ts = float(existing.get("created_at") or 0.0)
            if ex_ts > 0 and ex_ts < recurring_cutoff:
                continue
        res = compare_story_fingerprints(cand_fp, existing, threshold=threshold)
        if res.is_duplicate:
            return res
        if res.similarity > best_match.similarity:
            best_match = res

    # Lớp 2: Semantic Vector DB (SQLite + Gemini Embedding 768d)
    is_default_store = os.path.abspath(store_path) == os.path.abspath(DEFAULT_STORY_STORE_PATH)
    if use_semantic and (semantic_db_path or is_default_store):
        try:
            from shared.core.semantic_vector_db import (
                DEFAULT_VECTOR_DB_PATH,
                search_semantic_duplicate,
            )

            sem = search_semantic_duplicate(
                title=title,
                body=body,
                url=url,
                channel_id=channel_id,
                scope=scope,
                entities=cand_fp.get("entities") or (),
                numbers=cand_fp.get("numbers") or (),
                tokens=cand_fp.get("tokens") or (),
                db_path=semantic_db_path or DEFAULT_VECTOR_DB_PATH,
                retention_hours=30 if recurring_daily else None,
            )
            if sem.is_duplicate:
                return StoryMatchResult(
                    is_duplicate=True,
                    similarity=sem.similarity,
                    matched_title=sem.matched_title,
                    matched_url=sem.matched_url,
                    reason=sem.reason,
                )
        except Exception:
            pass

    return best_match


def record_processed_story(
    *,
    title: str,
    body: str = "",
    url: str = "",
    channel_id: str = "",
    source_type: str = "",
    store_path: str = DEFAULT_STORY_STORE_PATH,
    use_semantic: bool = True,
    semantic_db_path: str | None = None,
) -> dict[str, Any]:
    """Lưu dấu vân tay + embedding ngữ nghĩa của bài đã xử lý vào cả 2 kho chống trùng."""
    fp = build_story_fingerprint(title=title, body=body, url=url, channel_id=channel_id)
    if source_type:
        fp["source_type"] = str(source_type).strip()
    with _STORE_LOCK:
        items = _load_story_store(store_path=store_path)
        clean_url = str(url or "").strip()
        if clean_url:
            items = [x for x in items if str(x.get("url") or "").strip() != clean_url]
        items.append(fp)
        _save_story_store(items, store_path=store_path)

    is_default_store = os.path.abspath(store_path) == os.path.abspath(DEFAULT_STORY_STORE_PATH)
    if use_semantic and (semantic_db_path or is_default_store):
        try:
            from shared.core.semantic_vector_db import (
                DEFAULT_VECTOR_DB_PATH,
                upsert_story_vector,
            )

            upsert_story_vector(
                title=title,
                body=body,
                url=url,
                channel_id=channel_id,
                source_type=source_type,
                entities=fp.get("entities") or (),
                numbers=fp.get("numbers") or (),
                tokens=fp.get("tokens") or (),
                db_path=semantic_db_path or DEFAULT_VECTOR_DB_PATH,
                created_at=float(fp.get("created_at") or time.time()),
            )
        except Exception:
            pass
    return fp
