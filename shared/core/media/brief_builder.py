"""Visual search brief normalization, country/location detection, and brief builder (P4 #18)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping, Sequence

from shared.core.media.constants import (
    BRIEF_REQUIRED_FIELDS,
    DEFAULT_EXCLUSIONS,
    _ACTION_KEYWORDS,
    _CONTEXT_STOPWORDS,
    _COUNTRY_TO_VI,
    _FOREIGN_COUNTRIES,
    _GRAPHIC_PREFIX_RE,
    _LOCATION_TO_EN,
    _SETTING_KEYWORDS,
    _TIME_PATTERNS,
    _VAGUE_FLUFF_RE,
    _VI_TO_EN_PHRASES,
    _VIETNAM_LOCATIONS,
)

def _strip_accents(text: str) -> str:
    raw = str(text or "").replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", raw)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _norm_lower(text: str) -> str:
    return re.sub(r"\s+", " ", _strip_accents(text).lower()).strip()


def _clean_phrase(text: str) -> str:
    cleaned = _GRAPHIC_PREFIX_RE.sub("", str(text or ""))
    cleaned = _VAGUE_FLUFF_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[|•·\[\]{}()\"'`]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.;:-–—")
    return cleaned


def _detect_country_and_location(
    text: str,
    *,
    explicit_country: str = "",
    explicit_location: str = "",
    fact_where: str = "",
) -> tuple[str, str]:
    """Detect canonical (country, location) from explicit inputs or combined text."""
    combined = " ".join(
        part for part in (explicit_location, explicit_country, fact_where, text) if str(part or "").strip()
    )
    norm = f" {_norm_lower(combined)} "

    country = str(explicit_country or "").strip()
    location = str(explicit_location or "").strip()

    if not location and fact_where:
        location = _clean_phrase(fact_where)[:48]

    # Check Vietnam cities/provinces first
    vn_location = ""
    for needle, label in _VIETNAM_LOCATIONS:
        if f" {needle} " in norm or needle in norm:
            vn_location = label
            break

    # Check foreign countries/cities
    foreign_country = ""
    foreign_loc = ""
    for needles, en_name, vi_name in _FOREIGN_COUNTRIES:
        for needle in needles:
            if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", norm):
                foreign_country = en_name
                foreign_loc = vi_name if needle == _norm_lower(vi_name) else needle.title()
                break
        if foreign_country:
            break

    if not country:
        if vn_location and not (explicit_location and foreign_country and _norm_lower(explicit_location) not in norm):
            # Prefer foreign country if explicitly named in location (e.g., "Las Vegas")
            if foreign_country and explicit_location and any(
                n in _norm_lower(explicit_location) for ns, cname, _ in _FOREIGN_COUNTRIES if cname == foreign_country for n in ns
            ):
                country = foreign_country
            else:
                country = "Vietnam"
        elif foreign_country:
            country = foreign_country
        else:
            # Vietnamese text defaults to Vietnam news context
            has_vn_diacritic = _strip_accents(combined) != combined
            country = "Vietnam" if has_vn_diacritic else "Vietnam"

    # Normalize country alias
    c_norm = _norm_lower(country)
    if c_norm in {"viet nam", "vn", "vietnam"}:
        country = "Vietnam"
    elif c_norm in {"my", "hoa ky", "us", "usa"}:
        country = "United States"

    if not location:
        if country == "Vietnam" and vn_location:
            location = vn_location
        elif foreign_loc and country == foreign_country:
            location = foreign_loc
        else:
            location = _COUNTRY_TO_VI.get(country.lower(), country)

    return country, location


def _translate_phrase_to_en(text: str) -> str:
    """Translate common Vietnamese newsroom phrases to concise English for stock APIs."""
    raw = _clean_phrase(text)
    if not raw:
        return ""
    # Already mostly ASCII English? Keep clean words
    if _strip_accents(raw) == raw and not any(
        k in _norm_lower(raw) for k, _ in _VI_TO_EN_PHRASES[:18]
    ):
        return raw

    norm = _norm_lower(raw)
    matched: list[str] = []
    used_spans: list[tuple[int, int]] = []
    for vi_key, en_val in sorted(_VI_TO_EN_PHRASES, key=lambda kv: len(kv[0]), reverse=True):
        idx = norm.find(vi_key)
        if idx >= 0:
            span = (idx, idx + len(vi_key))
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in used_spans):
                continue
            used_spans.append(span)
            if en_val not in matched:
                matched.append(en_val)
            if len(matched) >= 2:
                break

    # Preserve capitalized proper nouns (brands, people, places like "Wuling Darion", "VinFast")
    proper_tokens = re.findall(r"\b[A-Z][A-Za-z0-9\-]{2,}\b", raw)
    proper_clean = [
        tok for tok in proper_tokens
        if _norm_lower(tok) not in {"viet", "nam", "hcm", "tp", "data", "graphic", "map", "quote", "fact", "card"}
    ]
    parts: list[str] = []
    if proper_clean:
        parts.append(" ".join(proper_clean[:2]))
    parts.extend(matched)
    if parts:
        return " ".join(parts).strip()
    # Only keep genuine ASCII English text (never leak accent-stripped Vietnamese words into EN queries)
    if _strip_accents(raw) == raw:
        ascii_tokens = [
            tok for tok in re.findall(r"[A-Za-z0-9]+", raw)
            if len(tok) >= 2 and tok.lower() not in _CONTEXT_STOPWORDS
        ]
        return " ".join(ascii_tokens[:4])
    return ""


def _location_to_en(location: str, country: str) -> str:
    loc_norm = _norm_lower(location)
    for k, v in _LOCATION_TO_EN.items():
        if k in loc_norm:
            return v
    if location and _strip_accents(location) == location:
        return location
    return country or "Vietnam"


def _location_to_vi(location: str, country: str) -> str:
    if location:
        loc_norm = _norm_lower(location)
        if loc_norm in {"vietnam", "viet nam"}:
            return "Việt Nam"
        return location
    return _COUNTRY_TO_VI.get((country or "").lower(), country or "Việt Nam")


# ═══════════════════════ #18: Unified visual_search_brief ═══════════════════════


def format_visual_search_brief_text(brief: Mapping[str, Any]) -> str:
    """Format a structured visual_search_brief dict into one self-contained string."""
    exclusions = brief.get("exclusions") or list(DEFAULT_EXCLUSIONS)
    excl_str = ", ".join(str(x).strip() for x in exclusions if str(x).strip())
    return (
        f"Country: {brief.get('country', '')} | "
        f"Location: {brief.get('location', '')} | "
        f"Subject: {brief.get('subject', '')} | "
        f"Action: {brief.get('action', '')} | "
        f"Setting: {brief.get('setting', '')} | "
        f"Time: {brief.get('time_context', '')} | "
        f"Composition: {brief.get('composition', '')} | "
        f"Exclusions: {excl_str}"
    )


def build_visual_search_brief(
    beat: Mapping[str, Any],
    *,
    fact_sheet: Mapping[str, Any] | None = None,
    article_context: str = "",
    channel_id: str = "",
    story_type: str = "",
) -> dict[str, Any]:
    """Build ONE canonical visual_search_brief containing all 8 required visual fields.

    Downstream searchers, filters, and renderers only need to read
    ``beat["visual_search_brief"]`` without stitching data across multiple fields.
    """
    existing = beat.get("visual_search_brief")
    existing_dict: dict[str, Any] = dict(existing) if isinstance(existing, Mapping) else {}
    brief_str_hint = str(existing).strip() if isinstance(existing, str) else ""

    fact = fact_sheet if isinstance(fact_sheet, Mapping) else {}
    who_list = fact.get("who") if isinstance(fact.get("who"), list) else []
    fact_who = ", ".join(str(x).strip() for x in who_list if str(x).strip())
    fact_where = str(fact.get("where") or "").strip()
    fact_when = str(fact.get("when") or "").strip()
    fact_what = str(fact.get("what") or "").strip()

    visual_query = str(beat.get("visual_query") or "").strip()
    voice_over = str(beat.get("voice_over") or "").strip()
    on_screen_text = str(beat.get("on_screen_text") or "").strip()
    role = str(beat.get("role") or "development").strip().lower()
    combined_text = " ".join(
        p for p in (brief_str_hint, visual_query, voice_over, on_screen_text, article_context, fact_what) if p
    )
    norm_combined = _norm_lower(combined_text)

    # 1 & 2. Country + Location
    country, location = _detect_country_and_location(
        combined_text,
        explicit_country=str(existing_dict.get("country") or beat.get("required_country") or "").strip(),
        explicit_location=str(existing_dict.get("location") or "").strip(),
        fact_where=fact_where,
    )

    # 3. Subject (characters / main objects)
    subject = str(existing_dict.get("subject") or "").strip()
    if not subject:
        cleaned_vq = _clean_phrase(visual_query)
        if cleaned_vq:
            subject = " ".join(cleaned_vq.split()[:8])
        elif fact_who:
            subject = fact_who[:80]
        elif on_screen_text:
            subject = _clean_phrase(on_screen_text)[:80]
        elif voice_over:
            subject = " ".join(_clean_phrase(voice_over).split()[:8])
        elif article_context:
            subject = " ".join(_clean_phrase(article_context).split()[:8])
        else:
            subject = "cảnh đời sống tin tức thực tế"

    # 4. Action
    action = str(existing_dict.get("action") or "").strip()
    if not action:
        for needle, label in _ACTION_KEYWORDS:
            if needle in norm_combined:
                action = label
                break
    if not action:
        role_actions = {
            "hook": "khoảnh khắc mở đầu trực diện sự kiện",
            "context": "toàn cảnh hoạt động thực tế tại hiện trường",
            "evidence": "cận cảnh chi tiết xác thực sự việc",
            "fact": "cận cảnh chi tiết xác thực sự việc",
            "development": "diễn biến thực tế đang diễn ra",
            "payoff": "khung hình kết nối hệ quả thực tế",
            "cta": "khung hình thực tế sạch gọn kết bài",
        }
        action = role_actions.get(role, "hoạt động thực tế tại hiện trường")

    # 5. Setting / Context
    setting = str(existing_dict.get("setting") or "").strip()
    if not setting:
        for needle, label in _SETTING_KEYWORDS:
            if needle in norm_combined:
                setting = label
                break
    if not setting:
        loc_vi = _location_to_vi(location, country)
        setting = f"bối cảnh thực tế ngoài đời tại {loc_vi}"

    # 6. Time context
    time_context = str(existing_dict.get("time_context") or existing_dict.get("time") or "").strip()
    if not time_context:
        for pattern, label in _TIME_PATTERNS:
            m = pattern.search(combined_text)
            if m:
                time_context = label or f"thời điểm {m.group(0)}, ánh sáng tự nhiên"
                break
    if not time_context and fact_when:
        time_context = f"{fact_when[:48]}, ánh sáng tự nhiên"
    if not time_context:
        time_context = "hiện tại, ánh sáng ban ngày tự nhiên"

    # 7. Composition / Framing
    composition = str(existing_dict.get("composition") or "").strip()
    if not composition:
        role_comp = {
            "hook": "tight_establishing_9_16_photojournalism",
            "context": "wide_establishing_9_16_documentary",
            "evidence": "medium_closeup_9_16_sharp_focus",
            "fact": "medium_closeup_9_16_sharp_focus",
            "development": "medium_shot_9_16_documentary",
            "payoff": "clean_medium_wide_9_16_closing",
            "cta": "clean_medium_wide_9_16_closing",
        }
        composition = role_comp.get(role, "medium_shot_9_16_documentary")

    # 8. Exclusions (always enforce real-photo hygiene)
    raw_exclusions = existing_dict.get("exclusions")
    exclusions: list[str] = []
    if isinstance(raw_exclusions, list):
        for item in raw_exclusions:
            clean_item = str(item or "").strip()
            if clean_item and clean_item not in exclusions:
                exclusions.append(clean_item)
    elif isinstance(raw_exclusions, str) and raw_exclusions.strip():
        for part in re.split(r"[,;]+", raw_exclusions):
            clean_item = part.strip()
            if clean_item and clean_item not in exclusions:
                exclusions.append(clean_item)

    for baseline in DEFAULT_EXCLUSIONS:
        if baseline not in exclusions:
            exclusions.append(baseline)
    if country == "Vietnam" and "no_foreign_mismatch" not in exclusions:
        exclusions.append("no_foreign_mismatch")

    brief: dict[str, Any] = {
        "country": country,
        "location": location,
        "subject": subject,
        "action": action,
        "setting": setting,
        "time_context": time_context,
        "composition": composition,
        "exclusions": exclusions,
    }
    brief["brief_text"] = format_visual_search_brief_text(brief)
    return brief


def is_visual_search_brief_complete(brief: Mapping[str, Any] | None) -> tuple[bool, list[str]]:
    """Verify all 8 mandatory fields exist and are non-empty in visual_search_brief."""
    if not isinstance(brief, Mapping):
        return False, ["visual_search_brief_missing"]
    missing: list[str] = []
    for key in BRIEF_REQUIRED_FIELDS:
        val = brief.get(key)
        if key == "exclusions":
            if not isinstance(val, list) or not [x for x in val if str(x or "").strip()]:
                missing.append(key)
        else:
            if not str(val or "").strip():
                missing.append(key)
    return (len(missing) == 0), missing
