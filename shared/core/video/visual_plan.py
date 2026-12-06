"""Unified visual search briefs, bilingual query builder, 6-gate real-photo filter,
media-required readiness gate, and full per-beat visual plan schema (P4 #18-#22).

Provides a single canonical pipeline contract from editorial JSON -> storyboard ->
media planning -> real-photo filtering -> pre-render schema validation -> video render.
"""

from __future__ import annotations

import math
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlparse

from shared.core.quality.rights_guard import guard_media_assets

# ═══════════════════════ Canonical Enumerations & Defaults ═══════════════════════

VISUAL_PLAN_SCHEMA_VERSION = 2

BRIEF_REQUIRED_FIELDS: tuple[str, ...] = (
    "country",
    "location",
    "subject",
    "action",
    "setting",
    "time_context",
    "composition",
    "exclusions",
)

DEFAULT_EXCLUSIONS: tuple[str, ...] = (
    "no_ai_generated",
    "no_3d_render",
    "no_watermark_logo",
    "no_cartoon_vector",
    "no_blurry_low_res",
)

VALID_ASSET_STATUSES: tuple[str, ...] = (
    "ready",
    "missing",
    "media_required",
    "text_only_intentional",
    "rejected",
)

BLOCKING_ASSET_STATUSES: frozenset[str] = frozenset({"missing", "media_required", "rejected"})

INTENTIONAL_GRAPHIC_KINDS: frozenset[str] = frozenset({
    "data_graphic",
    "map_graphic",
    "quote_card",
    "fact_card",
})

VALID_VISUAL_ROLES: tuple[str, ...] = (
    "establishing",
    "evidence_photo",
    "subject_closeup",
    "action_broll",
    "context_broll",
    "closing_shot",
    "data_graphic",
    "map_graphic",
    "quote_card",
    "fact_card",
)

VALID_CROP_MODES: tuple[str, ...] = (
    "cover_9_16_center",
    "cover_9_16_top_bias",
    "face_safe_crop",
    "fit_blur_bg",
    "full_canvas_card",
)

VALID_CAMERA_MOTIONS: tuple[str, ...] = (
    "static",
    "slow_push_in",
    "slow_pull_out",
    "pan_left",
    "pan_right",
)

VALID_CAPTION_REGIONS: tuple[str, ...] = (
    "lower_third_safe",
    "upper_safe",
    "center_card",
    "none",
)

VALID_FALLBACK_PLANS: tuple[str, ...] = (
    "retry_search_then_media_required",
    "operator_select_media",
    "intentional_data_graphic",
    "intentional_map_graphic",
    "intentional_quote_card",
    "intentional_fact_card",
)

VALID_RIGHTS_STATUSES: tuple[str, ...] = (
    "owned",
    "licensed",
    "permission",
    "public_domain",
    "remix_allowed",
    "editorial_photo",
    "intentional_graphic",
    "pending_selection",
    "unknown",
    "blocked",
    "denied",
    "unlicensed",
)

APPROVED_MEDIA_RIGHTS: frozenset[str] = frozenset({
    "owned",
    "licensed",
    "permission",
    "public_domain",
    "remix_allowed",
    "editorial_photo",
})

BLOCKED_MEDIA_RIGHTS: frozenset[str] = frozenset({
    "blocked",
    "denied",
    "do_not_use",
    "expired",
    "unlicensed",
    "unknown",
})

DEFAULT_SAFE_BOX: dict[str, int] = {
    "left": 80,
    "top": 260,
    "right": 920,
    "bottom": 1520,
}

# ═══════════════════════ Localization & Newsroom Gazetteer ═══════════════════════

_VIETNAM_LOCATIONS: tuple[tuple[str, str], ...] = (
    ("tp.hcm", "TP.HCM"),
    ("tp hcm", "TP.HCM"),
    ("tp. hcm", "TP.HCM"),
    ("ho chi minh", "TP.HCM"),
    ("sai gon", "TP.HCM"),
    ("ha noi", "Hà Nội"),
    ("da nang", "Đà Nẵng"),
    ("hai phong", "Hải Phòng"),
    ("can tho", "Cần Thơ"),
    ("binh duong", "Bình Dương"),
    ("dong nai", "Đồng Nai"),
    ("thu duc", "Thủ Đức"),
    ("nghe an", "Nghệ An"),
    ("thanh hoa", "Thanh Hóa"),
    ("hue", "Huế"),
    ("nha trang", "Nha Trang"),
    ("khanh hoa", "Khánh Hòa"),
    ("vung tau", "Vũng Tàu"),
    ("ba ria", "Bà Rịa - Vũng Tàu"),
    ("quang ninh", "Quảng Ninh"),
    ("ha long", "Hạ Long"),
    ("da lat", "Đà Lạt"),
    ("lam dong", "Lâm Đồng"),
    ("phu quoc", "Phú Quốc"),
    ("bac ninh", "Bắc Ninh"),
    ("quang nam", "Quảng Nam"),
    ("hoi an", "Hội An"),
    ("thai nguyen", "Thái Nguyên"),
    ("lao cai", "Lào Cai"),
    ("sa pa", "Sa Pa"),
    ("binh thuan", "Bình Thuận"),
    ("long an", "Long An"),
    ("tay ninh", "Tây Ninh"),
    ("ca mau", "Cà Mau"),
    ("dak lak", "Đắk Lắk"),
    ("viet nam", "Việt Nam"),
    ("vietnam", "Việt Nam"),
)

_FOREIGN_COUNTRIES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("las vegas", "new york", "washington", "california", "texas", "hollywood", "united states", "hoa ky", "usa", "my"), "United States", "Mỹ"),
    (("tokyo", "osaka", "kyoto", "nhat ban", "japan"), "Japan", "Nhật Bản"),
    (("bac kinh", "beijing", "thuong hai", "shanghai", "tham quyen", "shenzhen", "trung quoc", "china"), "China", "Trung Quốc"),
    (("seoul", "busan", "han quoc", "south korea", "korea"), "South Korea", "Hàn Quốc"),
    (("london", "manchester", "united kingdom", "anh", "uk"), "United Kingdom", "Anh"),
    (("paris", "phap", "france"), "France", "Pháp"),
    (("berlin", "munich", "duc", "germany"), "Germany", "Đức"),
    (("moscow", "matxcova", "nga", "russia"), "Russia", "Nga"),
    (("bangkok", "thai lan", "thailand"), "Thailand", "Thái Lan"),
    (("singapore",), "Singapore", "Singapore"),
    (("sydney", "melbourne", "australia", "uc"), "Australia", "Úc"),
    (("new delhi", "mumbai", "an do", "india"), "India", "Ấn Độ"),
    (("taipei", "dai loan", "taiwan"), "Taiwan", "Đài Loan"),
)

_LOCATION_TO_EN: dict[str, str] = {
    "tp.hcm": "Ho Chi Minh City",
    "tp hcm": "Ho Chi Minh City",
    "sai gon": "Ho Chi Minh City",
    "ha noi": "Hanoi",
    "da nang": "Da Nang",
    "hai phong": "Hai Phong",
    "can tho": "Can Tho",
    "binh duong": "Binh Duong",
    "dong nai": "Dong Nai",
    "thu duc": "Thu Duc Ho Chi Minh City",
    "nghe an": "Nghe An",
    "thanh hoa": "Thanh Hoa",
    "hue": "Hue",
    "nha trang": "Nha Trang",
    "vung tau": "Vung Tau",
    "quang ninh": "Quang Ninh",
    "ha long": "Ha Long",
    "da lat": "Da Lat",
    "phu quoc": "Phu Quoc",
    "viet nam": "Vietnam",
    "vietnam": "Vietnam",
    "my": "USA",
    "hoa ky": "USA",
    "united states": "USA",
    "nhat ban": "Japan",
    "trung quoc": "China",
    "han quoc": "South Korea",
    "thai lan": "Thailand",
    "phap": "France",
    "duc": "Germany",
    "nga": "Russia",
    "anh": "UK",
    "uc": "Australia",
}

_COUNTRY_TO_VI: dict[str, str] = {
    "vietnam": "Việt Nam",
    "united states": "Mỹ",
    "usa": "Mỹ",
    "japan": "Nhật Bản",
    "china": "Trung Quốc",
    "south korea": "Hàn Quốc",
    "united kingdom": "Anh",
    "france": "Pháp",
    "germany": "Đức",
    "russia": "Nga",
    "thailand": "Thái Lan",
    "singapore": "Singapore",
    "australia": "Úc",
    "india": "Ấn Độ",
    "taiwan": "Đài Loan",
}

# Curated bilingual newsroom phrases (Vietnamese normalized -> concise English)
_VI_TO_EN_PHRASES: tuple[tuple[str, str], ...] = (
    ("chung cu cao tang", "high rise apartment building"),
    ("chung cu", "apartment building"),
    ("bat dong san", "real estate housing"),
    ("khu do thi", "urban residential area"),
    ("khu dan cu", "residential neighborhood"),
    ("gia vang", "gold bar jewelry store"),
    ("tiem vang", "gold jewelry shop"),
    ("vang mieng", "gold bullion bar"),
    ("gia xang", "gas station fuel pump"),
    ("tram xang", "gas station fuel"),
    ("cay xang", "gas station"),
    ("ket xe", "heavy city traffic jam"),
    ("un tac giao thong", "traffic jam street"),
    ("giao thong", "city street traffic"),
    ("canh sat giao thong", "traffic police officer"),
    ("canh sat", "police officer"),
    ("xe cuu hoa", "fire truck firefighter"),
    ("chua chay", "firefighter fire rescue"),
    ("dam chay", "building fire smoke"),
    ("bao lu", "typhoon storm flood"),
    ("ngap lut", "flooded street rain"),
    ("mua lon", "heavy rain street"),
    ("thoi tiet", "weather sky clouds"),
    ("benh vien", "hospital medical center"),
    ("bac si", "doctor examining patient"),
    ("benh nhan", "hospital patient care"),
    ("y te", "medical clinic healthcare"),
    ("san bay", "airport terminal passengers"),
    ("may bay", "commercial airplane airport"),
    ("chung khoan", "stock exchange trading board"),
    ("ngan hang", "bank office finance"),
    ("cong truong", "construction site workers"),
    ("xay dung", "building construction site"),
    ("xe dien", "electric vehicle car"),
    ("o to dien", "electric car street"),
    ("o to", "car driving road"),
    ("xe may", "motorbike commuters street"),
    ("truong hoc", "school students classroom"),
    ("hoc sinh", "students classroom school"),
    ("sinh vien", "university students campus"),
    ("bong da", "football match stadium"),
    ("san van dong", "sports stadium crowd"),
    ("san khau", "concert stage live performance"),
    ("bieu dien", "live stage performance"),
    ("ca si", "singer concert stage"),
    ("nha may", "industrial factory manufacturing"),
    ("khu cong nghiep", "industrial park factory"),
    ("cho truyen thong", "local market vendors"),
    ("sieu thi", "supermarket grocery shoppers"),
    ("nong san", "agricultural produce market"),
    ("tau dien", "metro urban train station"),
    ("metro", "metro train station"),
    ("cao toc", "highway expressway traffic"),
    ("cau vuot", "urban overpass bridge"),
    ("cang bien", "shipping container port"),
    ("hop bao", "press conference briefing"),
    ("phong hop", "official meeting room"),
    ("van phong", "modern office workers"),
    ("dien thoai", "smartphone user hands"),
    ("tri tue nhan tao", "technology data server"),
    ("cong nghe", "modern technology office"),
    ("duong pho", "city street pedestrians"),
    ("nguoi dan", "local residents street"),
    ("xep hang", "people waiting queue"),
    ("kiem tra", "official inspection scene"),
    ("thi cong", "construction workers site"),
    ("mua ban", "customers shopping transaction"),
    ("chay thu", "vehicle road test drive"),
    ("phi quan ly", "apartment building management"),
    ("ban dem", "night city lights"),
    ("ban ngay", "daytime natural light"),
)

_SETTING_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("benh vien", "bệnh viện và khu khám chữa bệnh"),
    ("san bay", "nhà ga sân bay"),
    ("chung cu", "khu chung cư cao tầng đô thị"),
    ("duong pho", "đường phố đô thị đông người"),
    ("giao thong", "tuyến đường giao thông đô thị"),
    ("tram xang", "cửa hàng xăng dầu thực tế"),
    ("cay xang", "cửa hàng xăng dầu thực tế"),
    ("tiem vang", "cửa hàng kinh doanh vàng bạc"),
    ("gia vang", "cửa hàng kinh doanh vàng bạc"),
    ("truong hoc", "khuôn viên trường học"),
    ("nha may", "nhà máy khu công nghiệp"),
    ("cong truong", "công trường xây dựng thực tế"),
    ("san khau", "sân khấu biểu diễn trực tiếp"),
    ("concert", "sân khấu concert trực tiếp"),
    ("ngan hang", "phòng giao dịch ngân hàng"),
    ("chung khoan", "sàn giao dịch chứng khoán"),
    ("cho ", "khu chợ dân sinh"),
    ("sieu thi", "siêu thị bán lẻ"),
    ("san van dong", "sân vận động thi đấu"),
    ("cang bien", "cảng biển bốc xếp hàng hóa"),
    ("bao ", "khu vực chịu ảnh hưởng mưa bão"),
    ("ngap", "tuyến phố ngập nước mưa lớn"),
    ("van phong", "văn phòng làm việc hiện đại"),
    ("phong hop", "phòng họp báo chính thức"),
    ("cao toc", "tuyến đường cao tốc"),
    ("metro", "nhà ga tuyến tàu điện metro"),
)

_ACTION_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("kiem tra", "kiểm tra hiện trường trực tiếp"),
    ("xep hang", "người dân xếp hàng chờ giao dịch"),
    ("di chuyen", "di chuyển trên tuyến phố"),
    ("chay thu", "chạy thử nghiệm thực tế trên đường"),
    ("bieu dien", "biểu diễn trực tiếp trên sân khấu"),
    ("phun nuoc", "phun nước dập lửa cứu hộ"),
    ("phan luong", "điều tiết phân luồng giao thông"),
    ("thi cong", "công nhân đang thi công công trình"),
    ("hop bao", "phát biểu tại buổi họp báo"),
    ("giao dich", "giao dịch thực tế tại quầy"),
    ("mua ban", "người dân mua bán trao đổi"),
    ("walking", "people walking outdoors"),
    ("driving", "vehicles driving along roadway"),
    ("working", "staff working on site"),
    ("inspecting", "inspector reviewing on site"),
)

_TIME_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(ban\s*đêm|buổi\s*tối|về\s*đêm|đêm\s*khuya|night|evening)\b", re.I), "ban đêm, ánh sáng đường phố"),
    (re.compile(r"\b(sáng\s*sớm|buổi\s*sáng|bình\s*minh|morning|dawn)\b", re.I), "buổi sáng, ánh sáng tự nhiên"),
    (re.compile(r"\b(hoàng\s*hôn|buổi\s*chiều|chiều\s*tối|sunset|afternoon)\b", re.I), "buổi chiều, ánh sáng tự nhiên"),
    (re.compile(r"\b(mưa\s*bão|mưa\s*lớn|trời\s*mưa|storm|rainy)\b", re.I), "thời tiết mưa bão thực tế"),
    (re.compile(r"\b(202[4-9]|năm\s*202[4-9])\b", re.I), ""),
)

_VAGUE_FLUFF_RE = re.compile(
    r"\b("
    r"hình ảnh chân thực|ảnh chụp thực tế sắc nét|mô tả cảnh|bối cảnh ấn tượng|"
    r"cảnh quay đẹp mắt|góc máy điện ảnh|siêu thực|chất lượng cao|độ phân giải cao|"
    r"không dùng từ trừu tượng|ảnh báo chí chụp thực tế|minh họa cho bài báo|"
    r"realistic photo of|high quality 4k|cinematic shot of|beautiful dramatic|"
    r"authentic editorial photo of|ultra realistic|photorealistic|hyperrealistic|"
    r"8k resolution|hd wallpaper|stock photo of"
    r")\b",
    re.I,
)

_GRAPHIC_PREFIX_RE = re.compile(
    r"^\s*(DATA\s*GRAPHIC|MAP\s*GRAPHIC|QUOTE\s*CARD|FACT\s*CARD)\s*[:\-–—]?\s*",
    re.I,
)

# ═══════════════════════ Real-Photo Filter Signals (#20) ═══════════════════════

WATERMARK_DOMAINS: tuple[str, ...] = (
    "shutterstock.com",
    "gettyimages.com",
    "gettyimages.co.uk",
    "istockphoto.com",
    "alamy.com",
    "dreamstime.com",
    "123rf.com",
    "depositphotos.com",
    "vecteezy.com",
    "bigstockphoto.com",
    "canstockphoto.com",
    "stock.adobe.com",
    "pond5.com",
    "storyblocks.com",
    "envato.com",
)

WATERMARK_TEXT_SIGNALS: tuple[str, ...] = (
    "watermark",
    "shutterstock",
    "getty images",
    "gettyimages",
    "istockphoto",
    "alamy stock",
    "dreamstime",
    "123rf",
    "depositphotos",
    "vecteezy",
    "stock preview",
    "sample preview",
)

AI_3D_SIGNALS: tuple[str, ...] = (
    "midjourney",
    "dall-e",
    "dalle",
    "stable diffusion",
    "stablediffusion",
    "comfyui",
    "sdxl",
    "flux.1",
    "flux ai",
    "leonardo.ai",
    "ideogram",
    "adobe firefly",
    "firefly",
    "bing image creator",
    "ai-generated",
    "ai generated",
    "generated by ai",
    "ai art",
    "ai illustration",
    "synthetic image",
    "anh ai",
    "tao boi ai",
    "minh hoa ai",
    "3d render",
    "3d-render",
    "3d rendering",
    "3d illustration",
    "3d model",
    "3d graphics",
    "phoi canh 3d",
    "do hoa 3d",
    "mo phong 3d",
    "hinh 3d",
    "anh 3d",
    "mockup 3d",
    "cgi render",
    "blender render",
    "octane render",
    "unreal engine",
    "cinema 4d",
    "v-ray render",
    "isometric",
    "low poly",
    "vector art",
    "flat illustration",
    "digital painting",
    "concept art",
    "cartoon",
    "anime",
    "clipart",
    "comic strip",
    "truyen tranh",
    "minecraft",
)

_CONTEXT_STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "for", "with", "from", "this", "that", "into", "over", "near",
    "cua", "cho", "voi", "tai", "trong", "mot", "nhung", "cac", "nguoi", "dang",
    "hinh", "anh", "canh", "thuc", "te", "moi", "nhat", "hom", "nay", "viet",
    "photo", "image", "video", "scene", "shot", "real", "view", "street",
})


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


def _trim_query(text: str, *, max_words: int = 8, max_chars: int = 62) -> str:
    cleaned = _clean_phrase(text)
    words = cleaned.split()[:max_words]
    out = " ".join(words).strip()
    while len(out) > max_chars and len(words) > 2:
        words.pop()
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
    prefix_words = cleaned.split()[:max_prefix_words]
    candidate = f"{' '.join(prefix_words)} {suffix}".strip()
    while len(candidate) > 62 and len(prefix_words) > 2:
        prefix_words.pop()
        candidate = f"{' '.join(prefix_words)} {suffix}".strip()
    if len(candidate) > 62 and fallback_country and suffix != fallback_country:
        candidate = f"{' '.join(prefix_words[:4])} {fallback_country}".strip()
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
    setting_short_vi = (
        ""
        if raw_setting_norm.startswith("boi canh thuc te")
        else (" ".join(setting.split()[:3]) if setting else "")
    )
    action_short_vi = " ".join(action.split()[:3]) if action else ""

    subject_en = _translate_phrase_to_en(subject) or _translate_phrase_to_en(visual_query) or "news documentary scene"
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


# ═══════════════════════ #20: 6-Gate Real Photo Filter ═══════════════════════


@dataclass
class RealPhotoFilterReport:
    passed: bool
    rejected_reasons: list[str] = field(default_factory=list)
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def measure_image_sharpness(local_path: str) -> dict[str, Any]:
    """Compute real resolution, luminance stddev, and Laplacian sharpness via Pillow."""
    if not local_path or not os.path.isfile(local_path):
        return {"readable": False, "error": "file_missing"}
    try:
        from PIL import Image, ImageFilter, ImageStat

        with Image.open(local_path) as img:
            img.load()
            width, height = img.size
            info_meta = {str(k): str(v)[:300] for k, v in (img.info or {}).items() if v is not None}
            try:
                exif_obj = img.getexif()
                if exif_obj:
                    for tag_id, val in exif_obj.items():
                        info_meta[f"exif_{tag_id}"] = str(val)[:300]
            except Exception:
                pass

            gray = img.convert("L")
            # Normalize large images so Laplacian variance is comparable across resolutions
            max_side = max(width, height)
            if max_side > 900:
                scale = 900.0 / float(max_side)
                gray = gray.resize(
                    (max(64, int(width * scale)), max(64, int(height * scale))),
                    Image.Resampling.BILINEAR,
                )

            stddev = float(ImageStat.Stat(gray).stddev[0])
            lap_kernel = ImageFilter.Kernel(
                size=(3, 3),
                kernel=(0, -1, 0, -1, 4, -1, 0, -1, 0),
                scale=1,
                offset=128,
            )
            lap = gray.filter(lap_kernel)
            lap_var = float(ImageStat.Stat(lap).var[0])

            return {
                "readable": True,
                "width": width,
                "height": height,
                "stddev": round(stddev, 2),
                "laplacian_variance": round(lap_var, 2),
                "metadata_text": " ".join(f"{k}:{v}" for k, v in info_meta.items()),
            }
    except Exception as exc:
        return {"readable": False, "error": str(exc)[:180]}


def detect_ai_or_3d_signals(
    candidate: Mapping[str, Any],
    *,
    image_metadata_text: str = "",
) -> tuple[bool, list[str]]:
    """Detect AI-generated, 3D render, CGI, cartoon, or vector illustration assets."""
    hits: list[str] = []
    if bool(candidate.get("is_ai_generated")):
        hits.append("flag:is_ai_generated")
    if bool(candidate.get("is_3d_render")):
        hits.append("flag:is_3d_render")
    if bool(candidate.get("is_illustration")):
        hits.append("flag:is_illustration")

    tags = candidate.get("tags")
    tags_str = " ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags or "")
    corpus = " ".join(
        str(x or "")
        for x in (
            candidate.get("description"),
            candidate.get("title"),
            candidate.get("alt"),
            tags_str,
            candidate.get("asset_url"),
            candidate.get("page_url"),
            candidate.get("source_url"),
            candidate.get("source_name"),
            candidate.get("author"),
            candidate.get("category"),
            image_metadata_text,
        )
    )
    norm_corpus = _norm_lower(corpus)
    for sig in AI_3D_SIGNALS:
        if sig in norm_corpus:
            hits.append(f"signal:{sig}")
            if len(hits) >= 4:
                break
    return (len(hits) > 0), hits


def check_watermark_signals(
    candidate: Mapping[str, Any],
    *,
    local_path: str = "",
    media_type: str = "photo",
    watermark_scanner: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    """Check URL/domain/metadata watermark signals plus pixel scanner when available."""
    reasons: list[str] = []
    for url_key in ("asset_url", "page_url", "source_url", "thumbnail_url"):
        raw_url = str(candidate.get(url_key) or "").strip()
        if not raw_url:
            continue
        host = (urlparse(raw_url).hostname or "").lower()
        for bad_dom in WATERMARK_DOMAINS:
            if host == bad_dom or host.endswith(f".{bad_dom}"):
                reasons.append(f"watermark_domain:{bad_dom}")
                break

    text_blob = _norm_lower(
        " ".join(
            str(candidate.get(k) or "")
            for k in ("description", "title", "source_name", "asset_url", "page_url", "license_source")
        )
    )
    for sig in WATERMARK_TEXT_SIGNALS:
        if sig in text_blob:
            reasons.append(f"watermark_text:{sig}")
            break

    # Respect pre-computed scan results attached on record
    if str(candidate.get("logo_scan") or "").lower() in {"detected", "error"}:
        reasons.append(f"logo_scan:{candidate.get('logo_scan')}")
    ws = candidate.get("watermark_scan")
    if isinstance(ws, Mapping) and bool(ws.get("detected")):
        reasons.append("pixel_watermark_detected")

    pixel_scan: dict[str, Any] | None = None
    if not reasons and watermark_scanner is not None and local_path and os.path.isfile(local_path):
        try:
            res = watermark_scanner(local_path, media_type)
            pixel_scan = res.to_dict() if hasattr(res, "to_dict") else dict(res)
            if bool(pixel_scan.get("detected")):
                reasons.append(f"pixel_watermark:{pixel_scan.get('region', 'frame')}")
        except Exception as exc:
            reasons.append(f"watermark_scan_error:{str(exc)[:80]}")

    return {
        "passed": len(reasons) == 0,
        "reasons": reasons,
        "pixel_scan": pixel_scan,
    }


def check_context_match(
    candidate: Mapping[str, Any],
    brief: Mapping[str, Any] | None,
    *,
    country_strict: bool = False,
    vision_check: Mapping[str, Any] | None = None,
    matched_query: str = "",
) -> dict[str, Any]:
    """Verify country, location, setting, and subject alignment against visual_search_brief."""
    if not brief:
        return {"passed": True, "score": 1.0, "reasons": []}

    reasons: list[str] = []

    # 1. Optional Vision AI verdict overrides when explicitly failed
    if isinstance(vision_check, Mapping) and vision_check.get("passed") is False:
        reasons.append(f"vision_mismatch:{vision_check.get('reason', '')}")
        return {"passed": False, "score": float(vision_check.get("score") or 0) / 100.0, "reasons": reasons}

    tags = candidate.get("tags")
    tags_str = " ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags or "")
    cand_text_raw = " ".join(
        str(candidate.get(k) or "")
        for k in ("description", "title", "alt", "country", "city", "location", "page_url", "source_name")
    ) + " " + tags_str
    cand_norm = _norm_lower(cand_text_raw)

    req_country = str(brief.get("country") or "").strip()
    req_location = str(brief.get("location") or "").strip()
    req_country_norm = _norm_lower(req_country)
    req_location_norm = _norm_lower(req_location)

    # 2. Country conflict & strict verification
    cand_country = _norm_lower(str(candidate.get("country") or ""))
    if req_country_norm and req_country_norm not in {"global", "any"}:
        vn_markers = ("vietnam", "viet nam", "ha noi", "hanoi", "ho chi minh", "sai gon", "da nang", "tp.hcm", "vnexpress", "tuoitre", "thanhnien", "dantri", "vietnamnet")
        req_is_vn = req_country_norm in {"vietnam", "viet nam"}

        if cand_country and cand_country != req_country_norm:
            if not (req_is_vn and cand_country in {"vietnam", "viet nam", "vn"}):
                reasons.append(f"country_mismatch:expected_{req_country}_got_{candidate.get('country')}")

        if not reasons and cand_norm:
            if req_is_vn:
                mentions_vn = any(m in cand_norm for m in vn_markers)
                if not mentions_vn:
                    for needles, cname, _ in _FOREIGN_COUNTRIES:
                        if any(re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", cand_norm) for n in needles if len(n) >= 3):
                            reasons.append(f"country_conflict:mentions_{cname}")
                            break
                    if country_strict and not reasons:
                        reasons.append("country_unverified")
            else:
                # Non-VN required country (e.g. United States, Japan)
                req_aliases = {req_country_norm, req_location_norm}
                for needles, cname, vi_name in _FOREIGN_COUNTRIES:
                    if cname.lower() == req_country_norm:
                        req_aliases.update(needles)
                        req_aliases.add(_norm_lower(vi_name))
                mentions_req = any(a and a in cand_norm for a in req_aliases)
                if country_strict and not mentions_req:
                    reasons.append("country_unverified")

    # 3. Subject / setting semantic overlap (bilingual VI + EN)
    if bool(candidate.get("operator_verified")):
        return {"passed": len(reasons) == 0, "score": 1.0 if not reasons else 0.0, "reasons": reasons}

    subject_raw = str(brief.get("subject") or "")
    setting_raw = str(brief.get("setting") or "")
    subject_en = _translate_phrase_to_en(subject_raw)
    setting_en = _translate_phrase_to_en(setting_raw)
    matched_q_en = _translate_phrase_to_en(matched_query) if matched_query else ""
    brief_corpus = f"{subject_raw} {setting_raw} {req_location} {subject_en} {setting_en} {matched_query} {matched_q_en}"
    brief_tokens = {
        tok for tok in re.findall(r"[a-z0-9]{3,}", _norm_lower(brief_corpus))
        if tok not in _CONTEXT_STOPWORDS
    }
    # Match subject/setting against actual descriptive metadata when available (not stale URL slugs)
    desc_only = " ".join(
        str(candidate.get(k) or "") for k in ("description", "title", "alt")
    ) + " " + tags_str
    subject_corpus = _norm_lower(desc_only) if desc_only.strip() else cand_norm
    cand_tokens = {
        tok for tok in re.findall(r"[a-z0-9]{3,}", subject_corpus)
        if tok not in _CONTEXT_STOPWORDS
    }

    overlap_score = 1.0
    if brief_tokens and cand_tokens:
        overlap = brief_tokens.intersection(cand_tokens)
        overlap_score = round(len(overlap) / max(1, min(len(brief_tokens), 4)), 4)
        if not overlap:
            reasons.append("subject_setting_mismatch")

    return {
        "passed": len(reasons) == 0,
        "score": overlap_score,
        "reasons": reasons,
    }


def _normalize_candidate_rights_status(candidate: Mapping[str, Any]) -> str:
    explicit = str(candidate.get("rights_status") or candidate.get("license_status") or "").strip().lower()
    if explicit in APPROVED_MEDIA_RIGHTS or explicit in BLOCKED_MEDIA_RIGHTS:
        return explicit
    source = str(candidate.get("license_source") or "").strip().lower()
    provider = str(candidate.get("provider") or "").strip().lower()
    if any(k in source for k in ("pexels", "pixabay", "unsplash", "cc-by", "cc0", "wikimedia")):
        return "licensed" if "cc0" not in source and "public" not in source else "public_domain"
    if provider in {"pexels", "pixabay", "unsplash", "wikimedia"}:
        return "licensed"
    if explicit:
        return explicit
    return "unknown"


def filter_real_photo_asset(
    candidate: Mapping[str, Any],
    *,
    brief: Mapping[str, Any] | None = None,
    local_path: str = "",
    watermark_scanner: Callable[[str, str], Any] | None = None,
    vision_check: Mapping[str, Any] | None = None,
    matched_query: str = "",
    min_width: int = 700,
    min_height: int = 450,
    min_laplacian_variance: float = 45.0,
    min_stddev: float = 10.0,
    country_strict: bool = False,
    allow_synthetic_unreadable_file: bool = False,
) -> RealPhotoFilterReport:
    """Apply all 6 mandatory real-photo gates (#20):
    1. resolution
    2. sharpness (blur & flat-image rejection)
    3. watermark_logo (domain/text + pixel scan)
    4. ai_3d (metadata, EXIF/PNG tags, URL/keyword, boolean flags)
    5. context_match (country, location, setting, subject/characters)
    6. rights (license_status + provenance via strict rights_guard)
    """
    media_type = str(candidate.get("media_type") or "photo").strip().lower()
    file_path = str(local_path or candidate.get("path") or "").strip()

    img_metrics: dict[str, Any] = {}
    if media_type != "video" and file_path and os.path.isfile(file_path):
        img_metrics = measure_image_sharpness(file_path)

    # ── Gate 1: Resolution ──
    width = int(img_metrics.get("width") or candidate.get("width") or 0)
    height = int(img_metrics.get("height") or candidate.get("height") or 0)
    res_reasons: list[str] = []
    if width <= 0 or height <= 0:
        res_reasons.append("resolution_unknown")
    else:
        if media_type == "video":
            if min(width, height) < 720 or max(width, height) < 1280:
                res_reasons.append(f"video_low_resolution:{width}x{height}")
        else:
            if width < min_width or height < min_height or min(width, height) < 450:
                res_reasons.append(f"photo_low_resolution:{width}x{height}")
        ratio = max(width, height) / float(max(1, min(width, height)))
        if ratio > 2.6:
            res_reasons.append(f"extreme_aspect_ratio:{ratio:.2f}")
    res_check = {
        "passed": len(res_reasons) == 0,
        "width": width,
        "height": height,
        "reasons": res_reasons,
    }

    # ── Gate 2: Sharpness (blur / flat detection) ──
    sharp_reasons: list[str] = []
    lap_var = img_metrics.get("laplacian_variance")
    stddev = img_metrics.get("stddev")
    if media_type == "video":
        sharp_check = {"passed": True, "skipped": True, "reason": "video_asset", "reasons": []}
    elif file_path and os.path.isfile(file_path):
        if img_metrics.get("readable"):
            if float(stddev or 0.0) < min_stddev:
                sharp_reasons.append(f"flat_or_solid_image:stddev={stddev}")
            if float(lap_var or 0.0) < min_laplacian_variance:
                sharp_reasons.append(f"blurry_image:laplacian_var={lap_var}")
            sharp_check = {
                "passed": len(sharp_reasons) == 0,
                "stddev": stddev,
                "laplacian_variance": lap_var,
                "threshold": min_laplacian_variance,
                "reasons": sharp_reasons,
            }
        elif allow_synthetic_unreadable_file:
            sharp_check = {"passed": True, "skipped": True, "reason": "synthetic_mock_bytes", "reasons": []}
        else:
            sharp_reasons.append(f"unreadable_image_file:{img_metrics.get('error', 'corrupt')}")
            sharp_check = {"passed": False, "reasons": sharp_reasons}
    else:
        sharp_check = {"passed": True, "skipped": True, "reason": "pre_download_metadata_only", "reasons": []}

    # ── Gate 3: Watermark / Logo ──
    wm_check = check_watermark_signals(
        candidate,
        local_path=file_path if (img_metrics.get("readable") or media_type == "video" or watermark_scanner is not None) else "",
        media_type=media_type,
        watermark_scanner=watermark_scanner,
    )

    # ── Gate 4: AI / 3D Detection ──
    is_ai_3d, ai_hits = detect_ai_or_3d_signals(
        candidate,
        image_metadata_text=str(img_metrics.get("metadata_text") or ""),
    )
    ai_check = {
        "passed": not is_ai_3d,
        "reasons": ai_hits,
    }

    # ── Gate 5: Country, Setting & Subject Match ──
    ctx_check = check_context_match(
        candidate,
        brief,
        country_strict=country_strict,
        vision_check=vision_check,
        matched_query=matched_query,
    )

    # ── Gate 6: Rights / License ──
    norm_rights = _normalize_candidate_rights_status(candidate)
    rights_record = {
        "path": file_path or str(candidate.get("local_path") or "pending_download"),
        "asset_url": candidate.get("asset_url") or "",
        "source_url": candidate.get("source_url") or candidate.get("page_url") or "",
        "source_name": candidate.get("source_name") or candidate.get("provider") or "",
        "rights_status": norm_rights,
        "copyright_blocked": bool(candidate.get("copyright_blocked")),
        "do_not_use": bool(candidate.get("do_not_use")),
        "rights_denied": bool(candidate.get("rights_denied")),
    }
    rights_report = guard_media_assets(
        [rights_record],
        policy={
            "mode": "strict",
            "approved_statuses": list(APPROVED_MEDIA_RIGHTS),
            "blocked_statuses": list(BLOCKED_MEDIA_RIGHTS),
        },
    )
    rights_reasons = list(rights_report.errors)
    rights_check = {
        "passed": rights_report.passed,
        "rights_status": norm_rights,
        "reasons": rights_reasons,
    }

    checks = {
        "resolution": res_check,
        "sharpness": sharp_check,
        "watermark_logo": wm_check,
        "ai_3d": ai_check,
        "context_match": ctx_check,
        "rights": rights_check,
    }
    rejected: list[str] = []
    for gate_name, gate_res in checks.items():
        if not gate_res.get("passed"):
            gate_reasons = gate_res.get("reasons") or [f"{gate_name}_failed"]
            for r in gate_reasons:
                rejected.append(f"{gate_name}:{r}")

    return RealPhotoFilterReport(
        passed=len(rejected) == 0,
        rejected_reasons=rejected,
        checks=checks,
    )


# ═══════════════════════ #21: asset_status & media_required Gate ═══════════════════════


def is_intentional_text_only_beat(beat: Mapping[str, Any]) -> bool:
    """Return True ONLY when scene design explicitly allows text-only/graphic card."""
    if bool(beat.get("text_only_allowed")):
        return True
    if str(beat.get("asset_status") or "").strip().lower() == "text_only_intentional":
        return True
    kind = str(beat.get("kind") or "").strip().lower()
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return True
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping):
        if str(vp.get("visual_role") or "").strip().lower() in INTENTIONAL_GRAPHIC_KINDS:
            return True
        if str(vp.get("fallback_plan") or "").strip().lower().startswith("intentional_"):
            return True
    vq = str(beat.get("visual_query") or "").strip()
    if _GRAPHIC_PREFIX_RE.match(vq):
        return True
    return False


def resolve_beat_asset_status(
    beat: Mapping[str, Any],
    *,
    asset_exists: bool | None = None,
    filter_passed: bool | None = None,
) -> str:
    """Determine canonical asset_status for a beat."""
    if is_intentional_text_only_beat(beat):
        return "text_only_intentional"

    if filter_passed is False:
        return "rejected"

    kind = str(beat.get("kind") or "").strip().lower()
    has_asset_ref = bool(
        beat.get("asset_id")
        or (isinstance(beat.get("selected"), Mapping) and beat["selected"].get("asset_url"))
        or (
            isinstance(beat.get("visual_plan"), Mapping)
            and isinstance(beat["visual_plan"].get("selected_asset"), Mapping)
            and (
                beat["visual_plan"]["selected_asset"].get("asset_id")
                or beat["visual_plan"]["selected_asset"].get("local_path")
            )
        )
    )

    if kind == "no_asset_found":
        reason = str(beat.get("reason") or "").lower()
        if any(tok in reason for tok in ("watermark", "vision", "ai_3d", "sharpness", "blurry", "resolution", "rights", "filter", "country", "rejected")):
            return "rejected"
        return "media_required"

    if has_asset_ref:
        if asset_exists is False:
            return "media_required"
        return "ready"

    explicit = str(beat.get("asset_status") or "").strip().lower()
    if explicit in VALID_ASSET_STATUSES:
        return explicit
    return "missing"


def evaluate_job_media_readiness(
    media_plan: Mapping[str, Any] | None,
    *,
    storyboard: Mapping[str, Any] | None = None,
    manifest: Sequence[Mapping[str, Any]] | None = None,
    job_dir: str | None = None,
) -> dict[str, Any]:
    """Evaluate whether all beats requiring real media have valid assets (#21).

    If ANY beat requires real media and lacks a valid passing asset, returns
    ``ready_to_render=False`` and ``job_status="media_required"`` so render is blocked.
    """
    plan_beats = list((media_plan or {}).get("beats") or [])
    sb_beats = list((storyboard or {}).get("beats") or [])
    manifest_by_id = {
        str(item.get("asset_id") or ""): item
        for item in (manifest or [])
        if isinstance(item, Mapping) and item.get("asset_id")
    }
    sb_by_num = {
        int(b.get("beat_number") or i + 1): b
        for i, b in enumerate(sb_beats)
        if isinstance(b, Mapping)
    }

    missing_beats: list[int] = []
    rejected_beats: list[int] = []
    intentional_beats: list[int] = []
    ready_beats: list[int] = []
    beat_statuses: list[dict[str, Any]] = []

    for idx, entry in enumerate(plan_beats, start=1):
        if not isinstance(entry, Mapping):
            continue
        beat_num = int(entry.get("beat_number") or idx)
        merged = dict(sb_by_num.get(beat_num) or {})
        merged.update(entry)

        intentional = is_intentional_text_only_beat(merged)
        asset_id = str(merged.get("asset_id") or "").strip()
        asset_exists: bool | None = None
        if asset_id and manifest_by_id:
            rec = manifest_by_id.get(asset_id)
            if rec is None:
                asset_exists = False
            elif job_dir:
                local_rel = str(rec.get("local_path") or "")
                full = local_rel if os.path.isabs(local_rel) else os.path.join(job_dir, local_rel)
                asset_exists = bool(local_rel and os.path.isfile(full))
            else:
                asset_exists = True

        status = resolve_beat_asset_status(merged, asset_exists=asset_exists)
        requires_real = not intentional

        if status == "text_only_intentional":
            intentional_beats.append(beat_num)
        elif status == "ready":
            ready_beats.append(beat_num)
        elif status == "rejected":
            rejected_beats.append(beat_num)
            missing_beats.append(beat_num)
        else:
            missing_beats.append(beat_num)

        beat_statuses.append({
            "beat_number": beat_num,
            "asset_status": status,
            "requires_real_media": requires_real,
            "text_only_allowed": intentional,
            "asset_id": asset_id or None,
            "reason": str(merged.get("reason") or ""),
        })

    ready_to_render = len(missing_beats) == 0 and len(beat_statuses) > 0
    job_status = "ready" if ready_to_render else "media_required"
    message = (
        "Tất cả beat đều đã đủ media hợp lệ để render."
        if ready_to_render
        else (
            f"Chặn render (media_required): các beat {missing_beats} yêu cầu ảnh/video thật "
            "nhưng chưa có asset đạt chuẩn. Hãy tìm lại ảnh hoặc chọn media thủ công."
        )
    )
    return {
        "ready_to_render": ready_to_render,
        "job_status": job_status,
        "missing_media_beats": missing_beats,
        "rejected_media_beats": rejected_beats,
        "intentional_text_only_beats": intentional_beats,
        "ready_media_beats": ready_beats,
        "beat_statuses": beat_statuses,
        "action_required": "none" if ready_to_render else "retry_search_or_manual_select",
        "message": message,
    }


# ═══════════════════════ #22: Complete 8-Field visual_plan & Schema Validator ═══════════════════════


def _infer_visual_role(beat: Mapping[str, Any], kind: str) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("visual_role") or "") in VALID_VISUAL_ROLES:
        return str(vp["visual_role"])
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return kind
    role = str(beat.get("role") or "development").strip().lower()
    mapping = {
        "hook": "establishing",
        "context": "context_broll",
        "evidence": "evidence_photo",
        "fact": "evidence_photo",
        "development": "action_broll",
        "payoff": "closing_shot",
        "cta": "closing_shot",
    }
    return mapping.get(role, "action_broll")


def _infer_crop_mode(beat: Mapping[str, Any], kind: str, manifest_record: Mapping[str, Any] | None = None) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("crop_mode") or "") in VALID_CROP_MODES:
        return str(vp["crop_mode"])
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return "full_canvas_card"
    text_blob = _norm_lower(
        f"{beat.get('visual_query', '')} {(beat.get('visual_search_brief') or {}).get('subject', '') if isinstance(beat.get('visual_search_brief'), Mapping) else ''}"
    )
    if any(tok in text_blob for tok in ("bac si", "ca si", "nhan vat", "nguoi", "portrait", "face", "canh sat", "hoc sinh", "ceo", "chu tich", "dien vien")):
        return "face_safe_crop"
    if manifest_record:
        w = int(manifest_record.get("width") or 0)
        h = int(manifest_record.get("height") or 0)
        if w > 0 and h > 0 and (w / float(h)) >= 1.75:
            return "fit_blur_bg"
    return "cover_9_16_center"


def _infer_camera_motion(
    beat: Mapping[str, Any],
    kind: str,
    manifest_record: Mapping[str, Any] | None = None,
) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("camera_motion") or "") in VALID_CAMERA_MOTIONS:
        return str(vp["camera_motion"])
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return "static"
    motion = str(beat.get("motion") or "").strip().lower()
    alias = {
        "static": "static",
        "slow_push_in": "slow_push_in",
        "push_in": "slow_push_in",
        "ken_burns": "slow_push_in",
        "zoom_in": "slow_push_in",
        "slow_pull_out": "slow_pull_out",
        "pull_out": "slow_pull_out",
        "zoom_out": "slow_pull_out",
        "pan_left": "pan_left",
        "pan_right": "pan_right",
    }
    if motion in alias:
        return alias[motion]
    media_type = str((manifest_record or {}).get("media_type") or beat.get("media_type") or "").strip().lower()
    return "static" if media_type == "video" else "slow_push_in"


def _infer_caption_zone(beat: Mapping[str, Any], kind: str, safe_box: Mapping[str, int] | None = None) -> dict[str, Any]:
    box = dict(safe_box or DEFAULT_SAFE_BOX)
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and isinstance(vp.get("caption_zone"), Mapping):
        existing_region = str(vp["caption_zone"].get("region") or "").strip()
        if existing_region in VALID_CAPTION_REGIONS:
            existing_box = vp["caption_zone"].get("safe_box")
            return {
                "region": existing_region,
                "safe_box": dict(existing_box) if isinstance(existing_box, Mapping) else box,
            }
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return {"region": "center_card", "safe_box": box}
    role = str(beat.get("role") or "").strip().lower()
    if role == "hook" or int(beat.get("beat_number") or 0) == 1:
        return {"region": "upper_safe", "safe_box": box}
    return {"region": "lower_third_safe", "safe_box": box}


def _infer_fallback_plan(beat: Mapping[str, Any], kind: str) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("fallback_plan") or "") in VALID_FALLBACK_PLANS:
        return str(vp["fallback_plan"])
    if kind == "data_graphic":
        return "intentional_data_graphic"
    if kind == "map_graphic":
        return "intentional_map_graphic"
    if kind == "quote_card":
        return "intentional_quote_card"
    if kind == "fact_card":
        return "intentional_fact_card"
    return "retry_search_then_media_required"


def build_beat_visual_plan(
    beat: Mapping[str, Any],
    *,
    kind: str = "broll",
    manifest_record: Mapping[str, Any] | None = None,
    safe_box: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build complete 8-field visual_plan for a beat (#22)."""
    clean_kind = str(kind or beat.get("kind") or "broll").strip().lower()
    intentional = clean_kind in INTENTIONAL_GRAPHIC_KINDS or is_intentional_text_only_beat(beat)
    if intentional and clean_kind not in INTENTIONAL_GRAPHIC_KINDS:
        clean_kind = "fact_card"

    visual_role = _infer_visual_role(beat, clean_kind)
    crop_mode = _infer_crop_mode(beat, clean_kind, manifest_record)
    camera_motion = _infer_camera_motion(beat, clean_kind, manifest_record)
    caption_zone = _infer_caption_zone(beat, clean_kind, safe_box)
    fallback_plan = _infer_fallback_plan(beat, clean_kind)

    selected_asset: dict[str, Any] | None = None
    source: dict[str, Any] = {"provider": "intentional_graphic" if intentional else "unassigned", "source_name": "", "page_url": ""}
    rights_status = "intentional_graphic" if intentional else "pending_selection"

    if manifest_record:
        selected_asset = {
            "asset_id": str(manifest_record.get("asset_id") or beat.get("asset_id") or ""),
            "local_path": str(manifest_record.get("local_path") or ""),
            "asset_url": str(manifest_record.get("asset_url") or ""),
            "media_type": str(manifest_record.get("media_type") or "photo"),
        }
        source = {
            "provider": str(manifest_record.get("provider") or "unknown"),
            "source_name": str(manifest_record.get("license_source") or manifest_record.get("source_name") or manifest_record.get("provider") or ""),
            "page_url": str(manifest_record.get("page_url") or manifest_record.get("source_url") or manifest_record.get("asset_url") or ""),
        }
        rights_status = _normalize_candidate_rights_status(manifest_record)
    elif isinstance(beat.get("selected"), Mapping) and beat["selected"].get("asset_url"):
        sel = beat["selected"]
        selected_asset = {
            "asset_id": str(beat.get("asset_id") or sel.get("provider_asset_id") or ""),
            "local_path": str(sel.get("local_path") or ""),
            "asset_url": str(sel.get("asset_url") or ""),
            "media_type": str(sel.get("media_type") or "photo"),
        }
        source = {
            "provider": str(sel.get("provider") or "unknown"),
            "source_name": str(sel.get("license_source") or sel.get("provider") or ""),
            "page_url": str(sel.get("page_url") or sel.get("asset_url") or ""),
        }
        rights_status = _normalize_candidate_rights_status(sel)
    elif isinstance(beat.get("visual_plan"), Mapping):
        vp_old = beat["visual_plan"]
        if isinstance(vp_old.get("selected_asset"), Mapping):
            selected_asset = dict(vp_old["selected_asset"])
        if isinstance(vp_old.get("source"), Mapping):
            source = dict(vp_old["source"])
        if str(vp_old.get("rights_status") or "") in VALID_RIGHTS_STATUSES:
            rights_status = str(vp_old["rights_status"])

    return {
        "visual_role": visual_role,
        "selected_asset": selected_asset,
        "source": source,
        "rights_status": rights_status,
        "crop_mode": crop_mode,
        "camera_motion": camera_motion,
        "caption_zone": caption_zone,
        "fallback_plan": fallback_plan,
    }


def validate_visual_plan_schema(
    plan_or_document: Mapping[str, Any],
    *,
    require_media_ready: bool = True,
    job_dir: str | None = None,
) -> dict[str, Any]:
    """Strict pre-render schema validation for all beats (#18-#22).

    Validates:
    - Every beat has a complete 8-field ``visual_search_brief``.
    - Media beats have 3-5 concise, non-vague ``asset_search_queries``.
    - Every beat has a valid ``asset_status``.
    - Every beat has a complete 8-field ``visual_plan`` (`visual_role`, `selected_asset`,
      `source`, `rights_status`, `crop_mode`, `camera_motion`, `caption_zone`, `fallback_plan`).
    - When ``require_media_ready=True``, blocks if any beat requiring real media is not
      ``ready`` or lacks a selected asset with approved rights (job_status -> ``media_required``).
    """
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    missing_media_beats: list[int] = []

    if not isinstance(plan_or_document, Mapping):
        return {
            "passed": False,
            "job_status": "invalid_schema",
            "beat_count": 0,
            "missing_media_beats": [],
            "errors": [{"code": "SCHEMA_NOT_OBJECT", "beat_number": None, "message": "Visual plan phải là JSON object."}],
            "warnings": [],
        }

    beats = plan_or_document.get("beats")
    if not isinstance(beats, list) or not beats:
        return {
            "passed": False,
            "job_status": "invalid_schema",
            "beat_count": 0,
            "missing_media_beats": [],
            "errors": [{"code": "BEATS_EMPTY", "beat_number": None, "message": "Danh sách beats rỗng."}],
            "warnings": [],
        }

    def _err(code: str, beat_num: int, message: str) -> None:
        errors.append({"code": code, "beat_number": beat_num, "message": message})

    def _warn(code: str, beat_num: int, message: str) -> None:
        warnings.append({"code": code, "beat_number": beat_num, "message": message})

    for idx, beat in enumerate(beats, start=1):
        if not isinstance(beat, Mapping):
            _err("BEAT_NOT_OBJECT", idx, f"Beat #{idx} không phải object.")
            continue
        beat_num = int(beat.get("beat_number") or idx)

        # #18 visual_search_brief check
        brief = beat.get("visual_search_brief")
        brief_ok, brief_missing = is_visual_search_brief_complete(brief)
        if not brief_ok:
            _err(
                "VISUAL_SEARCH_BRIEF_INCOMPLETE",
                beat_num,
                f"Beat #{beat_num} thiếu trường trong visual_search_brief: {', '.join(brief_missing)}.",
            )

        # #21 asset_status check
        asset_status = str(beat.get("asset_status") or "").strip().lower()
        if asset_status not in VALID_ASSET_STATUSES:
            _err(
                "ASSET_STATUS_INVALID",
                beat_num,
                f"Beat #{beat_num} có asset_status không hợp lệ: '{asset_status}'.",
            )

        intentional = is_intentional_text_only_beat(beat)

        # #19 search queries check (3-5 short queries for media beats)
        queries = beat.get("asset_search_queries")
        if not intentional:
            if not isinstance(queries, list) or not (3 <= len(queries) <= 5):
                _err(
                    "SEARCH_QUERIES_COUNT_INVALID",
                    beat_num,
                    f"Beat #{beat_num} cần 3-5 asset_search_queries (hiện có {len(queries) if isinstance(queries, list) else 0}).",
                )
            else:
                long_qs = [q for q in queries if is_vague_or_long_query(str(q or ""))]
                if long_qs:
                    _warn(
                        "SEARCH_QUERY_LONG_OR_VAGUE",
                        beat_num,
                        f"Beat #{beat_num} có truy vấn quá dài hoặc mơ hồ: {long_qs[0][:70]}",
                    )

        # #22 8-field visual_plan check
        vp = beat.get("visual_plan")
        if not isinstance(vp, Mapping):
            _err("VISUAL_PLAN_MISSING", beat_num, f"Beat #{beat_num} thiếu trường visual_plan.")
            continue

        if str(vp.get("visual_role") or "") not in VALID_VISUAL_ROLES:
            _err("VISUAL_ROLE_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai visual_role.")

        if str(vp.get("crop_mode") or "") not in VALID_CROP_MODES:
            _err("CROP_MODE_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai crop_mode.")

        if str(vp.get("camera_motion") or "") not in VALID_CAMERA_MOTIONS:
            _err("CAMERA_MOTION_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai camera_motion.")

        cz = vp.get("caption_zone")
        if not isinstance(cz, Mapping) or str(cz.get("region") or "") not in VALID_CAPTION_REGIONS:
            _err("CAPTION_ZONE_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai caption_zone.")

        if str(vp.get("fallback_plan") or "") not in VALID_FALLBACK_PLANS:
            _err("FALLBACK_PLAN_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai fallback_plan.")

        source = vp.get("source")
        if not isinstance(source, Mapping) or not str(source.get("provider") or "").strip():
            _err("SOURCE_INVALID", beat_num, f"Beat #{beat_num} thiếu source.provider trong visual_plan.")

        rights_status = str(vp.get("rights_status") or "").strip().lower()
        if rights_status not in VALID_RIGHTS_STATUSES:
            _err("RIGHTS_STATUS_INVALID", beat_num, f"Beat #{beat_num} có rights_status không hợp lệ: '{rights_status}'.")

        # #21 Pre-render media_required enforcement
        if require_media_ready and not intentional:
            sel = vp.get("selected_asset")
            has_selected = isinstance(sel, Mapping) and bool(sel.get("asset_id") or sel.get("local_path"))
            if asset_status != "ready" or not has_selected:
                missing_media_beats.append(beat_num)
                _err(
                    "MEDIA_REQUIRED",
                    beat_num,
                    f"Beat #{beat_num} yêu cầu media thật (asset_status={asset_status}) nhưng chưa có asset hợp lệ.",
                )
            else:
                if rights_status not in APPROVED_MEDIA_RIGHTS:
                    _err(
                        "RIGHTS_NOT_APPROVED",
                        beat_num,
                        f"Beat #{beat_num} có rights_status='{rights_status}' không được phép render.",
                    )
                if job_dir and sel.get("local_path"):
                    lp = str(sel["local_path"])
                    full = lp if os.path.isabs(lp) else os.path.join(job_dir, lp)
                    if not os.path.isfile(full):
                        missing_media_beats.append(beat_num)
                        _err(
                            "MEDIA_FILE_MISSING",
                            beat_num,
                            f"Beat #{beat_num} không tìm thấy file asset trên đĩa: {lp}.",
                        )

    passed = len(errors) == 0
    if passed:
        job_status = "ready"
    elif missing_media_beats:
        job_status = "media_required"
    else:
        job_status = "invalid_schema"

    return {
        "passed": passed,
        "schema_version": VISUAL_PLAN_SCHEMA_VERSION,
        "job_status": job_status,
        "beat_count": len(beats),
        "missing_media_beats": sorted(set(missing_media_beats)),
        "errors": errors,
        "warnings": warnings,
    }
