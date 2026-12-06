"""Canonical visual-plan constants, gazetteers, and filter signatures."""

from __future__ import annotations

import re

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

