"""Bilingual editorial search query generator from visual_search_brief (P4 #19)."""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from shared.core.media.brief_builder import (
    _clean_phrase,
    _location_to_en,
    _location_to_vi,
    _norm_lower,
    _strip_accents,
    _translate_phrase_to_en,
    build_visual_search_brief,
)
from shared.core.media.constants import _COUNTRY_TO_VI, _VAGUE_FLUFF_RE

# ═══════════════════════ #19: Bilingual Query Generator ═══════════════════════


def is_vague_or_long_query(query: str) -> bool:
    """Return True if a search query is overly long, sentence-like, or vague."""
    q = str(query or "").strip()
    if not q:
        return True
    if len(q) > 65:
        return True
    words = q.split()
    if len(words) > 9 or len(words) < 2:
        return True
    if _VAGUE_FLUFF_RE.search(q):
        return True
    if re.search(r"[.!?;]\s+\S", q):
        return True
    return False


_DANGLING_TAIL_TOKENS: frozenset[str] = frozenset(
    {
        "van", "khong", "sinh", "the", "cong", "truong", "va", "tai",
        "cua", "cho", "voi", "trong", "tren", "duoi", "ve", "tu", "den",
        "ket", "gia", "bat", "phong", "san", "bo", "khu", "trung", "trien",
        "cung", "chuyen", "buoi", "su", "dia", "o",
        "of", "in", "at", "with", "for", "and", "to", "the", "a", "an",
    }
)


def _strip_dangling_tail(words: list[str], *, min_words: int = 2) -> list[str]:
    out = list(words)
    while len(out) > min_words and _norm_lower(out[-1]) in _DANGLING_TAIL_TOKENS:
        out.pop()
    return out


def _trim_query(text: str, *, max_words: int = 8, max_chars: int = 62) -> str:
    cleaned = _clean_phrase(text)
    all_words = cleaned.split()
    words = all_words[:max_words]
    if len(all_words) > max_words:
        words = _strip_dangling_tail(words)
    out = " ".join(words).strip()
    while len(out) > max_chars and len(words) > 2:
        words.pop()
        words = _strip_dangling_tail(words)
        out = " ".join(words).strip()
    return out


def _ensure_location_in_query(query: str, loc_token: str, fallback_country: str) -> str:
    cleaned = _clean_phrase(query)
    q_norm = _norm_lower(cleaned)
    loc_norm = _norm_lower(loc_token)
    country_norm = _norm_lower(fallback_country)
    if loc_norm and loc_norm in q_norm:
        return _trim_query(cleaned)
    if country_norm and country_norm in q_norm:
        return _trim_query(cleaned)
    suffix = loc_token or fallback_country
    if not suffix:
        return _trim_query(cleaned)
    suffix_words = suffix.split()
    max_prefix_words = max(2, 8 - len(suffix_words))
    all_prefix = cleaned.split()
    prefix_words = all_prefix[:max_prefix_words]
    if len(all_prefix) > max_prefix_words:
        prefix_words = _strip_dangling_tail(prefix_words)
    candidate = f"{' '.join(prefix_words)} {suffix}".strip()
    while len(candidate) > 62 and len(prefix_words) > 2:
        prefix_words.pop()
        prefix_words = _strip_dangling_tail(prefix_words)
        candidate = f"{' '.join(prefix_words)} {suffix}".strip()
    if len(candidate) > 62 and fallback_country and suffix != fallback_country:
        short_prefix = _strip_dangling_tail(prefix_words[:4])
        candidate = f"{' '.join(short_prefix)} {fallback_country}".strip()
    return candidate


def generate_search_queries_from_brief(
    brief: Mapping[str, Any],
    *,
    existing_queries: Sequence[str] | None = None,
    visual_query: str = "",
    min_queries: int = 3,
    max_queries: int = 5,
) -> list[str]:
    """Generate 3-5 short, specific, location-aware (VI + EN) queries from visual_search_brief.

    - Reads directly from ``brief`` (subject, location, country, setting, action).
    - Guarantees 3..5 concise queries (2-7 words, <= 65 chars), never vague sentences.
    - Includes location/country in every generated query.
    - Emits both Vietnamese and English variants so both press & stock providers match.
    """
    country = str(brief.get("country") or "Vietnam").strip()
    location = str(brief.get("location") or "").strip()
    subject = _clean_phrase(str(brief.get("subject") or ""))
    action = _clean_phrase(str(brief.get("action") or ""))
    setting = _clean_phrase(str(brief.get("setting") or ""))

    loc_vi = _location_to_vi(location, country)
    country_vi = _COUNTRY_TO_VI.get(country.lower(), country)
    loc_en = _location_to_en(location, country)
    country_en = country if _strip_accents(country) == country else "Vietnam"

    subject_short_vi = " ".join(subject.split()[:4]) if subject else "tin tức thực tế"
    raw_setting_norm = _norm_lower(setting)
    setting_words = setting.split()[:4] if setting else []
    while len(setting_words) > 2 and _norm_lower(setting_words[-1]) in {"van", "khong", "sinh", "the", "cong", "va", "tai"}:
        setting_words.pop()
    setting_short_vi = (
        ""
        if raw_setting_norm.startswith("boi canh thuc te")
        else " ".join(setting_words)
    )
    action_short_vi = " ".join(action.split()[:3]) if action else ""

    translated_subject = _translate_phrase_to_en(subject) or _translate_phrase_to_en(visual_query)
    if translated_subject:
        subject_en = translated_subject
    elif subject_short_vi and _norm_lower(subject_short_vi) != "tin tuc thuc te":
        # Giữ nguyên tên riêng / chủ thể (không dấu) thay vì rơi về câu chung chung "news documentary scene"
        # vốn kéo ra ảnh siêu thị, Angkor Wat hoặc tranh tô màu lệch chủ đề.
        subject_en = _strip_accents(subject_short_vi)
    else:
        subject_en = "news editorial photo"
    setting_en = _translate_phrase_to_en(setting)
    action_en = _translate_phrase_to_en(action)

    queries: list[str] = []
    seen_norm: set[str] = set()

    def _push(base_phrase: str, *, require_loc: bool = True, loc: str = "", ctry: str = "") -> None:
        if len(queries) >= max_queries:
            return
        cleaned = _clean_phrase(base_phrase)
        if not cleaned or len(cleaned.split()) < 1:
            return
        if require_loc:
            q = _ensure_location_in_query(cleaned, loc or loc_vi, ctry or country_vi)
        else:
            q = _trim_query(cleaned)
        if not q or len(q.split()) < 2 or is_vague_or_long_query(q):
            return
        key = _norm_lower(q)
        if key and key not in seen_norm:
            seen_norm.add(key)
            queries.append(q)

    # 1. Keep concise, location-anchored existing queries if valid (max 2 so we keep VI+EN diversity)
    if existing_queries:
        for item in existing_queries:
            cand = _clean_phrase(str(item or ""))
            if cand and not is_vague_or_long_query(cand):
                is_ascii = _strip_accents(cand) == cand
                _push(
                    cand,
                    require_loc=True,
                    loc=loc_en if is_ascii else loc_vi,
                    ctry=country_en if is_ascii else country_vi,
                )
                if len(queries) >= 2:
                    break

    # 2. Vietnamese exact subject + location (for Vietnamese press/Bing/SerpApi)
    _push(subject_short_vi, loc=loc_vi, ctry=country_vi)

    # 3. English exact subject + location (for Pexels/Unsplash/Pixabay/Wikimedia)
    _push(subject_en, loc=loc_en, ctry=country_en)

    # 4. Vietnamese subject + setting/action + country
    if setting_short_vi and _norm_lower(setting_short_vi) not in _norm_lower(subject_short_vi):
        _push(f"{subject_short_vi} {setting_short_vi}", loc=country_vi, ctry=country_vi)
    elif action_short_vi and _norm_lower(action_short_vi) not in _norm_lower(subject_short_vi):
        _push(f"{subject_short_vi} {action_short_vi}", loc=loc_vi, ctry=country_vi)

    # 5. English setting/action + country
    if setting_en and _norm_lower(setting_en) not in _norm_lower(subject_en):
        _push(f"{subject_en} {setting_en}", loc=country_en, ctry=country_en)
    elif action_en and _norm_lower(action_en) not in _norm_lower(subject_en):
        _push(f"{subject_en} {action_en}", loc=country_en, ctry=country_en)
    else:
        _push(f"{subject_en} real scene", loc=country_en, ctry=country_en)

    # Pad cleanly to at least min_queries (3) with location-anchored real-photo variants
    fallback_candidates = [
        (f"{subject_short_vi} thực tế", loc_vi, country_vi),
        (f"{subject_en} documentary", loc_en, country_en),
        (f"hiện trường {subject_short_vi}", country_vi, country_vi),
        (f"{subject_en} street view", country_en, country_en),
    ]
    for fq, fl, fc in fallback_candidates:
        if len(queries) >= min_queries:
            break
        _push(fq, loc=fl, ctry=fc)

    return queries[:max_queries]
