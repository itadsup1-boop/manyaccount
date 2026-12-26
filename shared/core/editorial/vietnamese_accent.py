"""Kiểm tra và đánh giá chất lượng tiếng Việt có dấu trong kịch bản và văn bản lồng tiếng."""

from __future__ import annotations

import re
from typing import Tuple

# Bộ ký tự có dấu và ký tự đặc trưng của tiếng Việt (bao gồm cả chữ thường và hoa)
VIETNAMESE_ACCENTED_CHARS = frozenset(
    "àáảãạăằắẳẵặâầấẩẫậ"
    "èéẻẽẹêềếểễệ"
    "ìíỉĩị"
    "òóỏõọôồốổỗộơờớởỡợ"
    "ùúủũụưừứửữự"
    "ỳýỷỹỵ"
    "đ"
    "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬ"
    "ÈÉẺẼẸÊỀẾỂỄỆ"
    "ÌÍỈĨỊ"
    "ÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ"
    "ÙÚỦŨỤƯỪỨỬỮỰ"
    "ỲÝỶỸỴ"
    "Đ"
)

# Regex tách từ tiếng Việt / Latinh (bỏ qua số, dấu chấm, dấu phẩy, ký tự đặc biệt)
_WORD_REGEX = re.compile(r"\b[a-zA-Z\u00C0-\u1EF9]+\b")

# Cấu trúc âm tiết tiếng Việt thuần (không dấu): phụ âm đầu + 1-3 nguyên âm + phụ âm cuối hợp lệ
_VN_ASCII_SYLLABLE_RE = re.compile(
    r"^(?:b|c|ch|d|g|gh|gi|h|k|kh|l|m|n|ng|ngh|nh|p|ph|qu|r|s|t|th|tr|v|x)?"
    r"[aeiouy]{1,3}(?:c|ch|m|n|ng|nh|p|t)?$"
)
# Tổ hợp nguyên âm không tồn tại trong tiếng Việt thuần không dấu
_NON_VN_VOWEL_RE = re.compile(r"(?:ee|oo|aa|ii|uu|ou|ea|oy|ey|ae|oe)")
# Các vần tiếng Việt BẮT BUỘC phải mang dấu thanh hoặc dấu mũ/móc trong tiếng Việt chuẩn:
# - Vần tắc kết thúc bằng c/ch/p/t: chỉ có thanh sắc/nặng, không tồn tại thanh ngang không dấu.
# - Nguyên âm đôi đi kèm âm cuối: iê (ie+coda), yê (ye+n/u, uye+n/t), uô/ươ (uo+coda).
_IMPOSSIBLE_UNACCENTED_VN_RE = re.compile(
    r"(?:"
    r"(?:c|ch|p|t)$"
    r"|(?:ie(?:c|m|n|ng|p|t|u))$"
    r"|(?:ye(?:n|u))$"
    r"|(?:uye(?:n|t))$"
    r"|(?:uo(?:c|i|m|n|ng|p|t|u))$"
    r")"
)
_SHORT_TEXT_WORD_THRESHOLD = 35
_SHORT_TEXT_STRICT_RATIO = 0.50
_MIN_CONSECUTIVE_UNACCENTED_RUN = 5
# Từ mượn / tiếng Anh ngắn phổ biến trong tin showbiz, công nghệ, ô tô (không phải từ tiếng Việt phổ thông)
_FOREIGN_LOANWORDS_SHORT = frozenset({
    "hit", "pop", "hot", "top", "fan", "boy", "rap", "cup", "pro", "max",
    "app", "web", "car", "bar", "bus", "mix", "box", "bts", "exo", "nct",
    "sub", "all", "for", "and", "you", "new", "one", "two", "sky", "fit",
    "kit", "vip", "gym", "spa", "gel", "led", "sim", "usb", "gps", "suv",
    "mpv", "ceo", "cfo", "cto", "roi", "kpi", "api", "llm", "gpu", "cpu",
    "ram", "ssd", "hdd", "abs", "awd", "fwd", "rwd", "cvt", "phev", "bev",
    "ice", "art", "job", "pet", "red", "sea", "tax", "tip", "war", "win",
    "yes", "out", "off", "big", "cat", "dog", "get", "let", "put", "set",
    "net", "bit", "cut", "end", "fun", "guy", "key", "map", "oil", "pay",
})


def _is_obviously_foreign_token(word: str) -> bool:
    """Trả về True nếu token chắc chắn là tên riêng/từ tiếng Anh/viết tắt, không phải tiếng Việt bị mất dấu."""
    if not word or any(char in VIETNAMESE_ACCENTED_CHARS for char in word):
        return False
    # Từ viết tắt in hoa thuần ASCII (FIFA, MV, XP, BTS, CEO, SUV, AI...)
    if word.isupper() and len(word) >= 2:
        return True
    # Ký tự đơn lẻ ngoài nguyên âm tiếng Việt (VD: O' trong Charles O'Rear)
    if len(word) == 1 and word.lower() not in {"a", "o", "u", "y", "e", "i"}:
        return True
    low = word.lower()
    # Chữ cái không tồn tại trong bảng chữ cái tiếng Việt thuần
    if any(ch in low for ch in ("f", "j", "w", "z")):
        return True
    # Không khớp cấu trúc âm tiết tiếng Việt (đa âm tiết như Shakira/Billboard/Pakistan/Windows,
    # hoặc kết thúc bằng r/l/s/k/d/ck/rm/ss như Rear/Miss/Charm/Rock/World)
    if not _VN_ASCII_SYLLABLE_RE.match(low):
        return True
    if _NON_VN_VOWEL_RE.search(low):
        return True
    if low in _FOREIGN_LOANWORDS_SHORT:
        return True
    return False


def extract_vietnamese_words(text: str) -> list[str]:
    """Tách danh sách các từ trong văn bản."""
    return _WORD_REGEX.findall(str(text or ""))


def _extract_vn_evaluation_words(text: str) -> list[str]:
    """Lọc ra danh sách từ tiếng Việt cần đánh giá dấu (bỏ tên riêng/từ mượn ngoại ngữ và viết tắt)."""
    raw_words = extract_vietnamese_words(text)
    if not raw_words:
        return []

    foreign_flags = [_is_obviously_foreign_token(w) for w in raw_words]
    # Bỏ thêm các từ viết hoa ngắn nằm sát tên riêng tiếng Anh (VD: "Run" trong "Carlympic Family Run",
    # "Dai" trong "Dai Dai của Shakira") nhưng không bao giờ bỏ từ thường tiếng Việt.
    vn_words: list[str] = []
    for idx, word in enumerate(raw_words):
        if foreign_flags[idx]:
            continue
        if (
            idx > 0
            and word[0].isupper()
            and not any(char in VIETNAMESE_ACCENTED_CHARS for char in word)
            and (
                (idx > 0 and foreign_flags[idx - 1])
                or (idx + 1 < len(raw_words) and foreign_flags[idx + 1])
            )
        ):
            continue
        vn_words.append(word)
    return vn_words


def _has_unaccented_vn_evidence(vn_words: list[str]) -> bool:
    """Trả về True nếu có bằng chứng rõ ràng về tiếng Việt bị mất dấu thay vì từ thanh ngang tự nhiên."""
    consecutive_unaccented = 0
    for word in vn_words:
        if any(char in VIETNAMESE_ACCENTED_CHARS for char in word):
            consecutive_unaccented = 0
            continue
        if _IMPOSSIBLE_UNACCENTED_VN_RE.search(word.lower()):
            return True
        consecutive_unaccented += 1
        if consecutive_unaccented >= _MIN_CONSECUTIVE_UNACCENTED_RUN:
            return True
    return False


def get_vietnamese_accent_stats(text: str) -> Tuple[float, int, int]:
    """
    Phân tích tỷ lệ từ không dấu trong văn bản tiếng Việt (bỏ qua tên riêng/từ mượn tiếng Anh
    và từ viết tắt in hoa để tránh báo oan trên tin showbiz, công nghệ, ô tô, quốc tế).
    Trả về: (unaccented_ratio, unaccented_count, total_words)
    - unaccented_ratio: tỷ lệ từ không có bất kỳ dấu tiếng Việt nào trên tập từ tiếng Việt (0.0 đến 1.0)
    - unaccented_count: số từ tiếng Việt không dấu
    - total_words: tổng số từ tiếng Việt được đánh giá
    """
    vn_words = _extract_vn_evaluation_words(text)
    total_words = len(vn_words)
    if total_words == 0:
        return 0.0, 0, 0

    unaccented_count = sum(
        1 for word in vn_words if not any(char in VIETNAMESE_ACCENTED_CHARS for char in word)
    )
    ratio = unaccented_count / total_words
    return ratio, unaccented_count, total_words


def is_vietnamese_accented_valid(
    text: str,
    max_unaccented_ratio: float = 0.30,
    min_words_to_check: int = 15,
) -> Tuple[bool, float, str]:
    """
    Kiểm tra văn bản có đạt chuẩn tiếng Việt có dấu hay không.

    Quy tắc:
    - Nếu tổng số từ >= min_words_to_check (mặc định 15 từ) và tỷ lệ từ không dấu >= max_unaccented_ratio (mặc định 30%),
      bài viết sẽ bị đánh giá là KHÔNG HỢP LỆ (bỏ bài).
    - Với câu ngắn (< 35 từ, VD: hook đơn lẻ trong chế độ Hook + Video gốc) có tỷ lệ trong vùng 30%-49%,
      chỉ từ chối khi có bằng chứng mất dấu thực sự (vần bắt buộc có dấu như -c/-ch/-p/-t, iê/yê/uô/ươ
      bị mất dấu hoặc chuỗi >= 5 từ không dấu liên tiếp) để tránh báo oan các từ thanh ngang tự nhiên
      và tên riêng tiếng Việt không dấu.
    - Với văn bản ngắn hơn min_words_to_check: coi như hợp lệ (tránh bắt lỗi các chuỗi giả lập ngắn trong unit test).

    Trả về: (is_valid, unaccented_ratio, reason)
    """
    vn_words = _extract_vn_evaluation_words(text)
    total_words = len(vn_words)
    if total_words == 0:
        return True, 0.0, "Văn bản trống"

    unaccented_count = sum(
        1 for word in vn_words if not any(char in VIETNAMESE_ACCENTED_CHARS for char in word)
    )
    ratio = unaccented_count / total_words

    if total_words >= min_words_to_check:
        if ratio >= max_unaccented_ratio:
            if (
                total_words < _SHORT_TEXT_WORD_THRESHOLD
                and ratio < _SHORT_TEXT_STRICT_RATIO
                and not _has_unaccented_vn_evidence(vn_words)
            ):
                return True, ratio, "OK"
            return (
                False,
                ratio,
                f"Văn bản chứa {ratio:.1%} từ không dấu ({unaccented_count}/{total_words} từ, vượt ngưỡng cho phép {max_unaccented_ratio:.0%})",
            )

    return True, ratio, "OK"
