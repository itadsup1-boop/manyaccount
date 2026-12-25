"""P0 Mandatory Editorial Scope Guard — Chỉ làm tin đời sống trong nước (Việt Nam).

Áp dụng cho MỌI kênh, MỌI nguồn (TikTok Matrix, Facebook Page/Group, YouTube Shorts,
Video nhà báo, Bài báo), Scout, Hermes và MỌI chế độ dựng (kể cả giữ nguyên video gốc,
bỏ qua bộ lọc chủ đề kênh hoặc chỉ có một kênh đích).

Quy tắc ưu tiên cao nhất (đứng trước điểm xu hướng, lượt xem dự kiến, chỉ tiêu sản lượng):
- CHỌN: Câu chuyện xảy ra ở Việt Nam, gần gũi, có ích hoặc giải trí lành mạnh
  (gia đình, chợ & bữa cơm, nghề nghiệp, trường lớp, nhà ở, mẹo tiêu dùng, chuyện tử tế,
  du lịch, ẩm thực, thể thao phong trào, xe gia đình, văn hóa giải trí Việt, chăm sóc cá nhân).
- LOẠI trên toàn hệ thống (`REJECT`): Chính trị, nhân vật/phát ngôn chính trị, hoạt động/phát ngôn
  cơ quan nhà nước, chỉ đạo điều hành, chính sách, dự thảo, văn bản pháp luật, thủ tục hành chính,
  giải thích quy định, xử phạt, vụ án, điều tra, xét xử, tranh chấp pháp lý, hoặc tin xảy ra ở nước ngoài.
  KHÔNG chuyển sang kênh khác, KHÔNG đổi tiêu đề để lách luật.
- BÀI LẪN CHỦ ĐỀ / THIẾU DỮ KIỆN: Nếu phải dựa vào yếu tố bị loại ở BẤT KỲ trường nào
  (tiêu đề, mô tả, toàn văn, lời thoại gốc, chữ trong hình OCR, phụ đề) -> `REJECT` cả bài.
  Nếu chưa đủ dữ kiện hoặc mơ hồ -> `REVIEW` và dừng tự động.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit


@dataclass(frozen=True)
class ScopeDecision:
    decision: str  # "ALLOW" | "REJECT" | "REVIEW"
    passed: bool
    stage: str
    primary_category: str = ""
    reason: str = ""
    evidence: tuple[dict[str, str], ...] = ()
    domestic_signals: tuple[str, ...] = ()
    context_exemptions: tuple[str, ...] = ()
    requires_item_filter: bool = True
    community_discovery_only: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["evidence"] = list(self.evidence)
        data["domestic_signals"] = list(self.domestic_signals)
        data["context_exemptions"] = list(self.context_exemptions)
        return data


def _norm(text: Any) -> str:
    raw = unicodedata.normalize("NFC", str(text or "")).lower()
    raw = re.sub(r"[\r\n\t]+", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def _words(text: Any) -> list[str]:
    return re.findall(r"[0-9a-zA-ZÀ-ỹĐđ]+", _norm(text))


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(_norm(phrase))
    return re.compile(rf"(?<![0-9a-zà-ỹđ]){escaped}(?![0-9a-zà-ỹđ])", re.IGNORECASE)


# ---------------------------------------------------------------------------
# 1. Context-aware non-legal / non-policy exemptions (stripped BEFORE checking)
# ---------------------------------------------------------------------------
CONTEXT_EXEMPTION_PHRASES: tuple[str, ...] = (
    "luật chơi cầu lông",
    "luật chơi bóng đá",
    "luật chơi bóng bàn",
    "luật chơi bóng rổ",
    "luật chơi bóng chuyền",
    "luật chơi pickleball",
    "luật chơi tennis",
    "luật chơi cờ",
    "luật chơi gameshow",
    "luật chơi trò chơi",
    "luật chơi",
    "luật thi đấu",
    "quy tắc trò chơi",
    "quy định trò chơi",
    "đá phạt đền",
    "quả phạt đền",
    "phạt đền",
    "đá phạt góc",
    "quả phạt góc",
    "phạt góc",
    "đá phạt trực tiếp",
    "đá phạt gián tiếp",
    "quả đá phạt",
    "cú đá phạt",
    "thẻ phạt",
    "nội quy lớp học",
    "nội quy ký túc xá",
    "thủ tục nhận phòng",
    "thủ tục check-in",
    "thủ tục check in",
    "thủ tục lên máy bay",
    "quyết định nghỉ việc",
    "quyết định bỏ phố về quê",
    "quyết định mua xe",
    "quyết định cải tạo phòng trọ",
    "quyết định sống một mình",
    "quyết định đổi nghề",
    "quyết định khởi nghiệp",
)

_EXEMPTION_RES = [(p, _phrase_pattern(p)) for p in CONTEXT_EXEMPTION_PHRASES]


# ---------------------------------------------------------------------------
# 2. Hard System-Wide REJECT Rule Groups (NEVER allow, NEVER reroute)
# ---------------------------------------------------------------------------
BLOCKED_RULE_GROUPS: dict[str, tuple[str, ...]] = {
    "politics_and_officials": (
        "ubnd", "hđnd", "ủy ban nhân dân", "uỷ ban nhân dân", "hội đồng nhân dân",
        "csgt", "cảnh sát giao thông", "ủy ban thường vụ", "chính phủ",
        "chính trị",
        "phát ngôn chính trị",
        "nhân vật chính trị",
        "chính trường",
        "bầu cử",
        "quốc hội",
        "đảng ủy",
        "đảng bộ",
        "bộ chính trị",
        "trung ương đảng",
        "đại hội đảng",
        "nghị quyết đảng",
        "tổng bí thư",
        "chủ tịch nước",
        "thủ tướng",
        "phó thủ tướng",
        "chủ tịch quốc hội",
        "bộ trưởng",
        "thứ trưởng",
        "bí thư tỉnh ủy",
        "bí thư thành ủy",
        "chủ tịch ubnd",
        "phó chủ tịch ubnd",
        "đại biểu quốc hội",
        "ngoại giao",
        "hội nghị thượng đỉnh",
        "lệnh trừng phạt",
        "chiến tranh",
        "xung đột quân sự",
        "quân sự",
        "tổng thống",
        "nhà trắng",
        "điện kremlin",
        "lầu năm góc",
        "ứng cử viên tổng thống",
        "phe đối lập",
    ),
    "state_agency_and_policy": (
        "cơ quan nhà nước",
        "chỉ đạo điều hành",
        "chính phủ yêu cầu",
        "chính phủ ban hành",
        "chính phủ quyết định",
        "chính phủ phê duyệt",
        "chính phủ đề xuất",
        "chính sách mới",
        "chính sách thuế",
        "chính sách trợ cấp",
        "chính sách hỗ trợ của nhà nước",
        "dự thảo luật",
        "dự thảo nghị định",
        "dự thảo thông tư",
        "dự thảo quy định",
        "nghị định",
        "thông tư",
        "chỉ thị của",
        "công văn của",
        "quy định mới về giá",
        "quy định mới về trợ cấp",
        "quy định mới về thuế",
        "quy định mới về học phí",
        "quy định mới về tuyển sinh",
        "quy định mới về đất đai",
        "quy định mới về biển số",
        "quy định mới về bảo hiểm",
        "quy định mới về lương",
        "quy định về giá",
        "quy định về trợ cấp",
        "quy định mới của bộ",
        "quyết định thay đổi học phí",
        "quyết định thay đổi tuyển sinh",
        "thay đổi học phí",
        "thay đổi tuyển sinh",
        "quy chế tuyển sinh",
        "phương án tuyển sinh",
        "điều chỉnh trợ cấp",
        "mức trợ cấp mới",
        "bộ tài chính",
        "bộ giao thông",
        "bộ xây dựng",
        "bộ giáo dục",
        "bộ y tế",
        "bộ công thương",
        "bộ lao động",
        "bộ nội vụ",
        "bộ tư pháp",
        "bộ công an",
        "bộ quốc phòng",
        "bộ ngoại giao",
        "ubnd tỉnh",
        "ubnd thành phố",
        "ubnd tp",
        "ubnd quận",
        "ubnd huyện",
        "ubnd xã",
        "ubnd phường",
        "sở giáo dục",
        "sở giao thông",
        "sở xây dựng",
        "sở tài chính",
        "sở y tế",
        "cục thuế",
        "tổng cục thuế",
        "cục đăng kiểm",
        "cục csgt",
        "ngân hàng nhà nước",
        "bảo hiểm xã hội việt nam",
        "thuế tiêu thụ đặc biệt",
        "thuế thu nhập cá nhân",
        "thuế chống trợ cấp",
        "thuế quan",
        "đề xuất đánh thuế",
        "tăng thuế",
        "cải cách tiền lương",
        "lương tối thiểu vùng",
        "điều chỉnh giá điện",
        "điều hành giá xăng",
    ),
    "law_admin_and_fines": (
        "văn bản pháp luật",
        "bộ luật",
        "luật giao thông",
        "luật trật tự an toàn giao thông",
        "luật đất đai",
        "luật nhà ở",
        "luật lao động",
        "luật thuế",
        "luật kinh doanh",
        "luật bảo hiểm",
        "luật căn cước",
        "tư vấn pháp luật",
        "giải thích quy định",
        "phổ biến pháp luật",
        "thủ tục hành chính",
        "thủ tục sang tên",
        "thủ tục đăng kiểm",
        "thủ tục cấp sổ đỏ",
        "thủ tục làm sổ đỏ",
        "thủ tục cấp giấy phép",
        "thủ tục làm căn cước",
        "thủ tục đăng ký xe",
        "thủ tục tách thửa",
        "thủ tục hoàn thuế",
        "thủ tục nộp thuế",
        "dịch vụ công trực tuyến",
        "thay đổi mức phạt",
        "mức phạt mới",
        "mức phạt khi",
        "mức phạt",
        "tăng mức phạt",
        "xử phạt",
        "bị xử phạt",
        "bị phạt tiền",
        "bị phạt hành chính",
        "phạt hành chính",
        "phạt nguội",
        "biên bản xử phạt",
        "tước bằng lái",
        "tước giấy phép lái xe",
        "trừ điểm bằng lái",
        "trừ điểm giấy phép lái xe",
        "tịch thu phương tiện",
        "tạm giữ phương tiện",
        "đăng kiểm",
        "chu kỳ đăng kiểm",
        "quy định đăng kiểm",
        "lệ phí trước bạ",
        "định danh biển số",
        "đấu giá biển số",
        "đấu giá đất",
        "cưỡng chế thu hồi",
    ),
    "crime_court_and_legal_dispute": (
        "vụ án",
        "khởi tố",
        "bắt tạm giam",
        "tạm giam",
        "tạm giữ hình sự",
        "lệnh bắt",
        "truy nã",
        "điều tra vụ",
        "cơ quan điều tra",
        "cơ quan cảnh sát điều tra",
        "công an điều tra",
        "công an vào cuộc",
        "công an khởi tố",
        "công an bắt giữ",
        "công an triệu tập",
        "triệu tập làm việc",
        "điều tra liên quan",
        "đang bị điều tra",
        "vào tầm ngắm điều tra",
        "cảnh sát hình sự",
        "viện kiểm sát",
        "tòa án",
        "tand",
        "phiên tòa",
        "xét xử",
        "hầu tòa",
        "ra tòa",
        "tuyên án",
        "bị cáo",
        "bị hại",
        "bị can",
        "phạm nhân",
        "trại giam",
        "án tù",
        "tù chung thân",
        "án tử hình",
        "lừa đảo chiếm đoạt",
        "chiếm đoạt tài sản",
        "nhận hối lộ",
        "đưa hối lộ",
        "tham ô",
        "rửa tiền",
        "buôn lậu",
        "tàng trữ ma túy",
        "mua bán ma túy",
        "tranh chấp hợp đồng",
        "tranh chấp đất đai",
        "tranh chấp pháp lý",
        "hướng dẫn kiện",
        "khởi kiện",
        "nộp đơn kiện",
        "đơn kiện",
        "vụ kiện",
        "kiện tụng",
        "kiện ra tòa",
        "đòi bồi thường ra tòa",
        "luật sư tư vấn kiện",
        "shark thủy",
    ),
}

def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.replace("đ", "d"))
                   if not unicodedata.combining(c))


_FOLDED_BLOCK = re.compile(
    r"\b(?:ubnd|hdnd|csgt|uy ban nhan dan|hoi dong nhan dan|quoc hoi|chinh phu|"
    r"thu tuong|chu tich nuoc|bo chinh tri|nghi dinh|du thao luat|phap luat|"
    r"xu phat|muc phat|khoi to|xet xu|toa an|bat tam giam|canh sat giao thong)\b"
)
_LIFE_TOPIC = re.compile(
    r"\b(?:chợ|giá rau|giá thực phẩm|bữa ăn|nấu ăn|quán ăn|món ngon|cà phê|"
    r"trường học|trường lớp|giáo viên|nuôi con|cha mẹ|trẻ em|người trẻ|nhà ở|căn hộ|"
    r"chung cư|sửa nhà|nhà trọ|chi tiêu|mua sắm|tiết kiệm|việc làm|làng nghề|"
    r"người tốt|việc tốt|thể thao|bóng đá|bóng chuyền|xe máy|ô tô|bảo dưỡng|"
    r"ca sĩ|nghệ sĩ|diễn viên|âm nhạc|điện ảnh|phim việt|sao việt|giải trí|"
    r"ngư dân|tàu cá|cứu người|tới giúp|ngắm hoàng hôn|trò chơi|người chơi|bìa các tông|chăm sóc|sức khỏe|làm vườn|đặc sản|ẩm thực|thú cưng|lễ hội|thời trang)\b"
)
_EXTRA_PLACES = re.compile(
    r"\b(?:tphcm|tp hcm|tp\. hcm|tp hồ chí minh|hà tĩnh|quảng ninh|quảng nam|quảng ngãi|"
    r"bắc ninh|bắc giang|bắc kạn|bạc liêu|bến tre|bình định|bình phước|bình thuận|cà mau|"
    r"cao bằng|đắk lắk|đắk nông|điện biên|đồng tháp|gia lai|hải dương|hà nam|hậu giang|"
    r"hòa bình|hưng yên|khánh hòa|kiên giang|kon tum|lạng sơn|lào cai|lâm đồng|long an|"
    r"nam định|ninh bình|ninh thuận|phú thọ|phú yên|quảng trị|sóc trăng|sơn la|tây ninh|"
    r"thái bình|thái nguyên|tiền giang|trà vinh|tuyên quang|vĩnh long|vĩnh phúc|yên bái|"
    r"an giang|hội an|bà rịa|quy nhơn|biên hòa|côn đảo|thủ đức)\b"
)


_BLOCKED_PATTERNS: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    group: [(phrase, _phrase_pattern(phrase)) for phrase in phrases]
    for group, phrases in BLOCKED_RULE_GROUPS.items()
}

# Soft / ambiguous cues that require human REVIEW (never auto-publish blindly)
AMBIGUOUS_REVIEW_PHRASES: tuple[str, ...] = (
    "quy định mới",
    "quy định",
    "chính sách",
    "trợ cấp",
    "pháp luật",
    "pháp lý",
    "hợp đồng thuê nhà",
    "tranh chấp",
    "khiếu nại",
    "tố cáo",
    "công an",
    "cảnh sát",
    "chính quyền",
    "cơ quan chức năng",
    "điều tra",
    "nộp phạt",
    "đóng phạt",
    "tiền thuế",
    "nợ thuế",
    "học phí",
    "tuyển sinh",
)
_AMBIGUOUS_PATTERNS = [(p, _phrase_pattern(p)) for p in AMBIGUOUS_REVIEW_PHRASES]

# Explicit Vietnam domestic context signals
DOMESTIC_VIETNAM_SIGNALS: tuple[str, ...] = (
    "việt nam",
    "trong nước",
    "phim việt",
    "sao việt",
    "người việt",
    "hà nội",
    "sài gòn",
    "tp.hcm",
    "thành phố hồ chí minh",
    "đà nẵng",
    "hải phòng",
    "cần thơ",
    "huế",
    "nha trang",
    "đà lạt",
    "vũng tàu",
    "phú quốc",
    "lai châu",
    "sapa",
    "sa pa",
    "hà giang",
    "mộc châu",
    "quảng bình",
    "nhật lệ",
    "nghệ an",
    "thanh hóa",
    "bình dương",
    "đồng nai",
    "miền tây",
    "miền bắc",
    "miền trung",
    "miền nam",
    "tây bắc",
    "tây nguyên",
    "đồng",
    "nghìn đồng",
    "triệu đồng",
    "v-league",
    "đi chợ",
    "bữa cơm",
    "phòng trọ",
    "xe gia đình",
    "nuôi xe",
    "học sinh",
    "sinh viên",
    "gia đình",
    "cải tạo phòng",
    "ẩm thực",
    "món ăn",
    "du lịch",
    "chăm sóc da",
    "làm đẹp",
    "tóc",
    "cầu lông",
    "pickleball",
    "chạy bộ",
    "chuyện tử tế",
    "hậu trường",
    "nghề nghiệp",
    "tiêu dùng",
    "mẹo vặt",
    "đời sống",
)
_DOMESTIC_PATTERNS = [(p, _phrase_pattern(p)) for p in DOMESTIC_VIETNAM_SIGNALS]

# Foreign / non-Vietnam location & entity signals (rejected unless anchored to Vietnam domestic life)
FOREIGN_EVENT_SIGNALS: tuple[str, ...] = (
    "paris", "london", "tokyo", "bangkok", "new york", "singapore", "dubai",
    "du lịch nhật bản", "du lịch hàn quốc", "du lịch thái lan", "du lịch mỹ",
    "tại mỹ",
    "ở mỹ",
    "nước mỹ",
    "hoa kỳ",
    "tại nhật bản",
    "ở nhật bản",
    "tại hàn quốc",
    "ở hàn quốc",
    "tại trung quốc",
    "ở trung quốc",
    "tại nga",
    "ở nga",
    "tại ukraine",
    "tại thái lan",
    "ở thái lan",
    "tại pháp",
    "tại anh",
    "tại đức",
    "tại úc",
    "tại canada",
    "tại ấn độ",
    "tại argentina",
    "ở argentina",
    "tại seoul",
    "ở seoul",
    "afghanistan",
    "tại israel",
    "tại gaza",
    "ở châu âu",
    "tại châu âu",
    "trung đông",
    "saudi arabia",
    "al nassr",
    "premier league",
    "ngoại hạng anh",
    "champions league",
    "real madrid",
    "barcelona",
    "manchester united",
    "man city",
    "arsenal",
    "liverpool",
    "hollywood",
    "oscar",
    "cannes",
    "sao hàn",
    "sao hoa ngữ",
    "k-pop",
    "kpop",
    "cbiz",
    "blackpink",
    "bts",
    "u-know yunho",
    "daesung",
    "big bang",
    "donald trump",
    "ông trump",
    "joe biden",
    "putin",
    "zelensky",
    "fed",
)
_FOREIGN_PATTERNS = [(p, _phrase_pattern(p)) for p in FOREIGN_EVENT_SIGNALS]

# Explicit Vietnam place anchors (stronger than generic everyday words when checking foreign vs domestic)
STRONG_VIETNAM_PLACE_SIGNALS: tuple[str, ...] = (
    "việt nam",
    "trong nước",
    "phim việt",
    "người việt",
    "hà nội",
    "sài gòn",
    "tp.hcm",
    "thành phố hồ chí minh",
    "đà nẵng",
    "hải phòng",
    "cần thơ",
    "huế",
    "nha trang",
    "đà lạt",
    "phú quốc",
    "lai châu",
    "sapa",
    "hà giang",
    "quảng bình",
    "miền tây",
    "tây bắc",
    "tây nguyên",
)
_STRONG_VN_PLACE_PATTERNS = [(p, _phrase_pattern(p)) for p in STRONG_VIETNAM_PLACE_SIGNALS]


# ---------------------------------------------------------------------------
# 3. Source / Category Auto-Scan Policy (P0 Bullet 1)
# ---------------------------------------------------------------------------
BLOCKED_CATEGORY_SLUGS_OR_KEYWORDS: tuple[str, ...] = (
    "chinh-tri",
    "chính trị",
    "phap-luat",
    "pháp luật",
    "thoi-su",
    "thời sự",
    "quoc-te",
    "quốc tế",
    "the-gioi",
    "thế giới",
    "chinh-sach",
    "chính sách",
    "van-ban",
    "văn bản",
    "thong-bao",
    "thông báo cơ quan",
    "co-quan-nha-nuoc",
    "cơ quan nhà nước",
    "hinh-su",
    "hình sự",
    "toa-an",
    "tòa án",
    "cong-an",
    "công an",
    "quan-su",
    "quân sự",
    "ngoai-giao",
    "ngoại giao",
    "discover",
    "trang-chu",
    "trang chính",
    "trang chủ",
    "moi-nhat",
    "mới nhất",
    "tin-nong",
    "tin nóng",
    "30s-nong",
    "30s nóng",
    "ban-tin-tong-hop",
    "tin tổng hợp",
)

MULTI_TOPIC_CATEGORY_HINTS: tuple[str, ...] = (
    "kinh-doanh",
    "kinh doanh",
    "tai-chinh",
    "tài chính",
    "oto-xe-may",
    "o-to-xe-may",
    "ô tô",
    "giai-tri",
    "giải trí",
    "the-thao",
    "thể thao",
    "giao-duc",
    "giáo dục",
    "suc-khoe",
    "sức khỏe",
    "cong-nghe",
    "công nghệ",
    "doi-song",
    "đời sống",
    "doi-thuong",
    "đời thường",
    "gia-dinh",
    "gia đình",
    "du-lich",
    "du lịch",
    "am-thuc",
    "ẩm thực",
    "dt360",
    "trong-nuoc",
    "trong nước",
    "giai-thich",
    "giải thích",
)

COMMUNITY_SOURCE_TYPES = frozenset({"group", "facebook_group", "community", "forum", "reddit"})

NEWS_PORTAL_HOSTS = (
    "vnexpress.net",
    "tuoitre.vn",
    "dantri.com.vn",
    "thanhnien.vn",
    "vietnamnet.vn",
    "kenh14.vn",
    "cafef.vn",
    "baochinhphu.vn",
    "chinhphu.vn",
    "quochoi.vn",
    "bocongan.gov.vn",
    "cand.com.vn",
    "qdnd.vn",
    "nhandan.vn",
)

STATE_OFFICIAL_DOMAINS = (
    ".gov.vn",
    "baochinhphu.vn",
    "chinhphu.vn",
    "quochoi.vn",
    "cand.com.vn",
    "qdnd.vn",
    "nhandan.vn",
    "congly.vn",
    "baophapluat.vn",
    "plo.vn",
)


def evaluate_source_category_scope(
    *,
    url: str = "",
    category: str = "",
    label: str = "",
    source_type: str = "",
) -> ScopeDecision:
    """Kiểm tra chuyên mục/luồng nguồn có được phép đưa vào danh sách quét tự động hay không."""
    clean_url = str(url or "").strip()
    parsed = urlsplit(clean_url)
    host = parsed.netloc.lower().removeprefix("www.")
    path = (parsed.path or "").strip().lower()
    st = _norm(source_type)

    # 1. Cổng thông tin cơ quan nhà nước / báo pháp luật / chính trị chuyên biệt -> LOẠI
    for dom in STATE_OFFICIAL_DOMAINS:
        if host.endswith(dom) or dom in host:
            return ScopeDecision(
                decision="REJECT",
                passed=False,
                stage="source_category",
                primary_category="blocked_source_category",
                reason=f"Loại nguồn cơ quan nhà nước / pháp luật / chính trị khỏi danh sách quét tự động ({host}).",
                evidence=({"field": "url", "matched": host, "rule": "state_official_domain"},),
                requires_item_filter=True,
            )

    # 2. Trang chủ tổng hợp của báo/portal (không đi vào chuyên mục cụ thể) -> LOẠI khỏi tự động
    if any(host == p or host.endswith(f".{p}") for p in NEWS_PORTAL_HOSTS):
        if path in {"", "/", "/home", "/index.html", "/index.htm", "/vne-go", "/video.htm"}:
            return ScopeDecision(
                decision="REJECT",
                passed=False,
                stage="source_category",
                primary_category="blocked_source_category",
                reason=f"Loại trang chủ tổng hợp khỏi danh sách đề xuất quét tự động ({clean_url}).",
                evidence=({"field": "url", "matched": path or "/", "rule": "general_homepage"},),
                requires_item_filter=True,
            )

    # 3. Chuyên mục bị loại (chính trị, pháp luật, thời sự, quốc tế, thế giới, tin nóng, discover)
    surfaces = [
        ("url", path),
        ("category", _norm(category)),
        ("label", _norm(label)),
    ]
    for field_name, val in surfaces:
        if not val:
            continue
        for bad in BLOCKED_CATEGORY_SLUGS_OR_KEYWORDS:
            bad_norm = _norm(bad)
            if bad_norm in val:
                return ScopeDecision(
                    decision="REJECT",
                    passed=False,
                    stage="source_category",
                    primary_category="blocked_source_category",
                    reason=(
                        f"Loại chuyên mục ngoài phạm vi đời sống trong nước ('{bad}') "
                        "khỏi danh sách quét tự động."
                    ),
                    evidence=({"field": field_name, "matched": bad, "rule": "blocked_category"},),
                    requires_item_filter=True,
                )

    # 4. Nguồn cộng đồng (Group/Forum): chỉ dùng phát hiện đề tài cho tới khi xác minh được
    is_community = st in COMMUNITY_SOURCE_TYPES or "/groups/" in path
    if is_community:
        return ScopeDecision(
            decision="ALLOW",
            passed=True,
            stage="source_category",
            primary_category="",
            reason="Nguồn cộng đồng chỉ dùng phát hiện đề tài; bắt buộc xác minh & lọc từng bài trước khi dựng/đăng.",
            requires_item_filter=True,
            community_discovery_only=True,
        )

    return ScopeDecision(
        decision="ALLOW",
        passed=True,
        stage="source_category",
        primary_category="",
        reason="Chuyên mục phù hợp phạm vi quét; vẫn bắt buộc kiểm tra từng bài trước tải, trước dựng và trước đăng.",
        requires_item_filter=True,
        community_discovery_only=False,
    )


# ---------------------------------------------------------------------------
# 4. Item-Level Content Scope Classifier (Pre-download / Pre-render / Pre-publish / Hermes)
# ---------------------------------------------------------------------------
def _strip_exemptions(text_norm: str) -> tuple[str, list[str]]:
    cleaned = text_norm
    found: list[str] = []
    for phrase, pat in _EXEMPTION_RES:
        if pat.search(cleaned):
            found.append(phrase)
            cleaned = pat.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip(), found


def evaluate_domestic_life_scope(
    *,
    title: str = "",
    description: str = "",
    body: str = "",
    transcript: str = "",
    ocr_text: str = "",
    subtitle_text: str = "",
    hook: str = "",
    script_voice: str = "",
    category: str = "",
    url: str = "",
    source_type: str = "",
    stage: str = "pre_render",
    is_community_source: bool = False,
    verified_story: bool = False,
    has_unscanned_onscreen_text: bool = False,
    extra_fields: Mapping[str, Any] | None = None,
) -> ScopeDecision:
    """Đánh giá bắt buộc xem nội dung có thuộc 'Tin đời sống trong nước (Việt Nam)' hay không.

    Trả về:
    - `ALLOW`: Thuộc đời sống trong nước, không chứa yếu tố bị loại.
    - `REJECT`: Chứa yếu tố chính trị / cơ quan nhà nước / chính sách / pháp luật / xử phạt /
      vụ án / tranh chấp pháp lý / tin nước ngoài ở BẤT KỲ trường nào (kể cả ẩn trong tiếng gốc,
      chữ trên hình OCR hay thân bài).
    - `REVIEW`: Thiếu dữ kiện để quyết định, có chữ trên hình chưa đọc được OCR, nguồn cộng đồng
      chưa xác minh, hoặc chứa yếu tố giao thoa chưa rõ ràng → bắt buộc dừng tự động.
    """
    field_map: list[tuple[str, str]] = [
        ("title", str(title or "")),
        ("hook", str(hook or "")),
        ("description", str(description or "")),
        ("body", str(body or "")),
        ("transcript", str(transcript or "")),
        ("ocr_text", str(ocr_text or "")),
        ("subtitle_text", str(subtitle_text or "")),
        ("script_voice", str(script_voice or "")),
        ("category", str(category or "")),
    ]

    field_map.extend((str(k), str(v or "")) for k, v in (extra_fields or {}).items())

    # Check state/official source domain immediately if URL points to one
    if url:
        host = urlsplit(str(url)).netloc.lower().removeprefix("www.")
        for dom in STATE_OFFICIAL_DOMAINS:
            if host.endswith(dom) or dom in host:
                return ScopeDecision(
                    decision="REJECT",
                    passed=False,
                    stage=stage,
                    primary_category="state_agency_and_policy",
                    reason=f"Loại toàn hệ thống: nguồn thuộc cổng cơ quan nhà nước / pháp luật ({host}).",
                    evidence=({"field": "url", "matched": host, "rule": "state_official_domain"},),
                )

    all_exemptions: list[str] = []
    cleaned_fields: list[tuple[str, str]] = []
    evidence: list[dict[str, str]] = []
    blocked_groups_hit: list[str] = []

    for fname, raw_val in field_map:
        norm_val = _norm(raw_val)
        if not norm_val:
            continue
        cleaned_val, exemptions = _strip_exemptions(norm_val)
        for ex in exemptions:
            if ex not in all_exemptions:
                all_exemptions.append(ex)
        cleaned_fields.append((fname, cleaned_val))

        folded_hit = _FOLDED_BLOCK.search(_fold(cleaned_val))
        if folded_hit and not any(p.search(cleaned_val) for pats in _BLOCKED_PATTERNS.values() for _, p in pats):
            evidence.append({"field": fname, "matched": folded_hit.group(), "rule": "politics_and_officials"})
            blocked_groups_hit.append("politics_and_officials")
        # Check all hard REJECT groups on every field independently!
        for group_name, patterns in _BLOCKED_PATTERNS.items():
            for phrase, pat in patterns:
                if pat.search(cleaned_val):
                    evidence.append({"field": fname, "matched": phrase, "rule": group_name})
                    if group_name not in blocked_groups_hit:
                        blocked_groups_hit.append(group_name)
                    break  # 1 clear match per group per field is sufficient evidence

    if blocked_groups_hit:
        primary = blocked_groups_hit[0]
        labels = {
            "politics_and_officials": "chính trị / nhân vật hoặc phát ngôn chính trị",
            "state_agency_and_policy": "cơ quan nhà nước / chính sách / quyết định điều hành",
            "law_admin_and_fines": "pháp luật / thủ tục hành chính / quy định / mức phạt",
            "crime_court_and_legal_dispute": "vụ án / điều tra / xét xử / tranh chấp pháp lý",
        }
        ev_summary = ", ".join(f"{e['field']}:'{e['matched']}'" for e in evidence[:3])
        return ScopeDecision(
            decision="REJECT",
            passed=False,
            stage=stage,
            primary_category=primary,
            reason=(
                f"Loại trên toàn hệ thống (nhóm {labels.get(primary, primary)}) — "
                f"phát hiện bằng chứng [{ev_summary}]. Không chuyển kênh khác và không đổi tiêu đề."
            ),
            evidence=tuple(evidence[:8]),
            context_exemptions=tuple(all_exemptions),
        )

    combined_cleaned = " ".join(val for _f, val in cleaned_fields).strip()
    domestic_hits = [p for p, pat in _DOMESTIC_PATTERNS if pat.search(combined_cleaned)]
    strong_vn_place_hits = [p for p, pat in _STRONG_VN_PLACE_PATTERNS if pat.search(combined_cleaned)]

    # A Vietnamese point of departure does not establish the event location.
    foreign_evidence: list[dict[str, str]] = []
    for fname, cleaned_val in cleaned_fields:
        if fname == "category":
            if any(tok in cleaned_val for tok in ("quốc tế", "thế giới")):
                foreign_evidence.append({"field": fname, "matched": cleaned_val, "rule": "foreign_category"})
            continue
        for phrase, pat in _FOREIGN_PATTERNS:
            if pat.search(cleaned_val):
                foreign_evidence.append({"field": fname, "matched": phrase, "rule": "foreign_or_non_vietnam"})
                break
    if foreign_evidence:
        ev_summary = ", ".join(f"{e['field']}:'{e['matched']}'" for e in foreign_evidence[:3])
        return ScopeDecision(
            decision="REJECT",
            passed=False,
            stage=stage,
            primary_category="foreign_or_non_vietnam",
            reason=(
                f"Loại vì sự kiện/nội dung ngoài Việt Nam ([{ev_summary}]) — "
                "quy tắc bắt buộc chỉ làm tin đời sống trong nước."
            ),
            evidence=tuple(foreign_evidence[:6]),
            domestic_signals=tuple(domestic_hits[:6]),
            context_exemptions=tuple(all_exemptions),
        )

    # Check ambiguous mixed-topic cues -> REVIEW & halt auto-publish
    review_evidence: list[dict[str, str]] = []
    for fname, cleaned_val in cleaned_fields:
        if fname == "category":
            continue
        for phrase, pat in _AMBIGUOUS_PATTERNS:
            if pat.search(cleaned_val):
                review_evidence.append({"field": fname, "matched": phrase, "rule": "ambiguous_mixed_context"})
                break
    if review_evidence:
        ev_summary = ", ".join(f"{e['field']}:'{e['matched']}'" for e in review_evidence[:3])
        return ScopeDecision(
            decision="REVIEW",
            passed=False,
            stage=stage,
            primary_category="unclear_mixed_context",
            reason=(
                f"Chuyển REVIEW và dừng tự động: xuất hiện tín hiệu giao thoa/nhạy cảm "
                f"([{ev_summary}]) cần người duyệt xác nhận không thuộc chính sách/pháp lý/nhà nước."
            ),
            evidence=tuple(review_evidence[:6]),
            domestic_signals=tuple(domestic_hits[:6]),
            context_exemptions=tuple(all_exemptions),
        )

    # Check insufficient evidence -> REVIEW (halt auto-publish, NEVER blindly ALLOW!)
    # Category labels alone must NOT inflate substantive content word count!
    content_cleaned = " ".join(val for fname, val in cleaned_fields if fname != "category").strip()
    word_count = len(_words(content_cleaned))
    min_words = 3 if stage == "pre_download" else 4
    if word_count < min_words:
        return ScopeDecision(
            decision="REVIEW",
            passed=False,
            stage=stage,
            primary_category="insufficient_evidence",
            reason=(
                f"Chuyển REVIEW và dừng tự động: thiếu dữ liệu văn bản/thoại/OCR "
                f"({word_count} từ < {min_words} từ) để xác nhận thuộc tin đời sống trong nước."
            ),
            evidence=({"field": "combined", "matched": content_cleaned[:80], "rule": "insufficient_text"},),
            domestic_signals=tuple(domestic_hits[:6]),
            context_exemptions=tuple(all_exemptions),
        )

    if stage == "pre_publish":
        places = set(strong_vn_place_hits) - {"người việt"}
        places.update(set(domestic_hits) & set(DOMESTIC_VIETNAM_SIGNALS[5:DOMESTIC_VIETNAM_SIGNALS.index("đồng")]))
        topic = _LIFE_TOPIC.search(content_cleaned) or set(domestic_hits).intersection(
            DOMESTIC_VIETNAM_SIGNALS[DOMESTIC_VIETNAM_SIGNALS.index("v-league"):]
        )
        if not topic or not (places or _EXTRA_PLACES.search(content_cleaned)):
            missing = "chủ đề đời sống" if not topic else "địa điểm tại Việt Nam"
            return ScopeDecision("REVIEW", False, stage, "insufficient_evidence",
                                 f"Chưa xác nhận được {missing}.", domestic_signals=tuple(domestic_hits[:6]))

    if has_unscanned_onscreen_text and stage in {"pre_render", "pre_publish"}:
        return ScopeDecision(
            decision="REVIEW",
            passed=False,
            stage=stage,
            primary_category="insufficient_evidence",
            reason=(
                "Chuyển REVIEW và dừng tự động: phát hiện chữ trên khung hình nhưng chưa trích xuất "
                "được OCR để kiểm tra nội dung ẩn trong hình."
            ),
            evidence=({"field": "ocr_text", "matched": "unscanned_onscreen_text", "rule": "missing_ocr"},),
            domestic_signals=tuple(domestic_hits[:6]),
            context_exemptions=tuple(all_exemptions),
        )

    # Community source rule: community is topic-discovery only until verified
    st_norm = _norm(source_type)
    eff_community = bool(is_community_source or st_norm in COMMUNITY_SOURCE_TYPES)
    if eff_community and not verified_story and stage in {"pre_render", "pre_publish"}:
        return ScopeDecision(
            decision="REVIEW",
            passed=False,
            stage=stage,
            primary_category="unverified_community_source",
            reason=(
                "Chuyển REVIEW và dừng tự động: nguồn cộng đồng chưa xác minh độc lập "
                "(chỉ dùng phát hiện đề tài cho tới khi xác minh được)."
            ),
            evidence=({"field": "source_type", "matched": source_type or "community", "rule": "community_unverified"},),
            domestic_signals=tuple(domestic_hits[:6]),
            context_exemptions=tuple(all_exemptions),
            community_discovery_only=True,
        )

    return ScopeDecision(
        decision="ALLOW",
        passed=True,
        stage=stage,
        primary_category="",
        reason=(
            f"Đạt phạm vi tin đời sống trong nước ({', '.join(domestic_hits[:3])})."
            if domestic_hits
            else "Đạt bước kiểm tra phạm vi đời sống trong nước (không phát hiện yếu tố bị loại)."
        ),
        domestic_signals=tuple(domestic_hits[:8]),
        context_exemptions=tuple(all_exemptions),
        community_discovery_only=eff_community,
    )


# ---------------------------------------------------------------------------
# 5. Media Helper: Extract ASS subtitle text + optional local OCR / text-box probe
# ---------------------------------------------------------------------------
def extract_text_from_subtitle_file(subtitle_path: str) -> str:
    """Đọc toàn bộ text hiển thị từ file phụ đề .ass / .srt để kiểm tra trước khi đăng."""
    if not subtitle_path or not os.path.isfile(subtitle_path):
        return ""
    try:
        raw = Path(subtitle_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines: list[str] = []
    if subtitle_path.lower().endswith(".ass"):
        for ln in raw.splitlines():
            if ln.startswith("Dialogue:"):
                parts = ln.split(",", 9)
                if len(parts) >= 10:
                    txt = re.sub(r"\{[^}]*\}", "", parts[9])
                    txt = txt.replace(r"\N", " ").replace(r"\n", " ")
                    txt = " ".join(txt.split()).strip()
                    if txt:
                        lines.append(txt)
    else:
        for ln in raw.splitlines():
            s = ln.strip()
            if not s or s.isdigit() or "-->" in s:
                continue
            lines.append(re.sub(r"<[^>]+>", "", s))
    return " ".join(lines).strip()


def _ocr_runtime() -> tuple[str, dict[str, str]]:
    import sys

    env = os.environ.copy()
    env["OMP_THREAD_LIMIT"] = "1"
    root = Path(sys.prefix) / "ocr" / "usr"
    binary = root / "bin/tesseract"
    if binary.is_file():
        env["LD_LIBRARY_PATH"] = str(root / "lib/x86_64-linux-gnu")
        env["TESSDATA_PREFIX"] = str(root / "share/tesseract-ocr/5/tessdata")
        return str(binary), env
    return shutil.which("tesseract") or "", env


def extract_onscreen_text_from_video(
    video_path: str, *, sample_count: int = 4,
) -> tuple[str, bool]:
    """Sample each scene at least once and every two seconds. Flag incomplete reads."""
    import math

    texts: list[str] = []
    cap = None
    incomplete = False
    try:
        import cv2
        from shared.core.video.scene_analyzer import detect_scene_cuts, detect_text_regions

        binary, env = _ocr_runtime()
        spans, duration, _, _ = detect_scene_cuts(video_path, min_scene_sec=0.6, max_scenes=100)
        if not spans or not 0 < duration <= 600:
            return "", True
        count = max(1, sample_count, math.ceil(duration / 2))
        times = {(i + 0.5) * duration / count for i in range(count)}
        for start, end in spans:
            if not any(start <= ts < end for ts in times):
                times.add((start + end) / 2)
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return "", True
        for ts in sorted(times):
            cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000)
            ok, frame = cap.read()
            if not ok or frame is None:
                incomplete = True
                continue
            if frame.shape[1] > 1280:
                frame = cv2.resize(frame, (1280, round(frame.shape[0] * 1280 / frame.shape[1])))
            if not binary:
                incomplete = True
                break
            ok, img = cv2.imencode(".png", cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
            if not ok:
                incomplete = True
                continue
            proc = subprocess.run(
                [binary, "stdin", "stdout", "-l", "vie+eng", "--psm", "11"],
                input=img.tobytes(), capture_output=True, timeout=8, env=env,
            )
            if proc.returncode or b"Failed loading language" in proc.stderr:
                incomplete = True
                break
            text = " ".join(proc.stdout.decode("utf-8", errors="replace").split())
            if any(len(w) >= 2 for w in _words(text)):
                texts.append(text)
            elif any(b.x1 - b.x0 >= 0.18 for b in detect_text_regions(frame)):
                incomplete = True
    except Exception as error:
        print(f"[OCR] Chưa đọc hết video ({type(error).__name__})")
        incomplete = True
    finally:
        if cap is not None:
            cap.release()
    return " ".join(dict.fromkeys(texts)), incomplete


def generated_fields(ai: Mapping[str, Any]) -> dict[str, Any]:
    fields = {key: ai.get(key) for key in (
        "title_tiktok", "title", "hook", "selected_hook", "full_voice_over", "caption", "script_voice",
        "description", "transcript", "whisper_transcript", "ocr_text", "subtitle_text", "on_screen_text",
    )}
    for i, beat in enumerate(ai.get("beats") or ()):
        if isinstance(beat, Mapping):
            for key in ("voice_over", "on_screen_text", "text", "subtitle", "caption", "voice", "narration", "chapter", "stat_label"):
                if beat.get(key):
                    fields[f"beats[{i}].{key}"] = beat[key]
    return fields


def evaluate_final_publish_scope(
    *,
    ai_result: Mapping[str, Any] | None = None,
    title: str = "",
    description: str = "",
    caption: str = "",
    transcript: str = "",
    ocr_text: str = "",
    subtitle_text: str = "",
    subtitle_ass_path: str = "",
    video_path: str = "",
    url: str = "",
    source_type: str = "",
    is_community_source: bool = False,
    verified_story: bool = False,
    probe_video_ocr: bool = True,
) -> ScopeDecision:
    """Kiểm tra bản cuối (tiêu đề, lời dẫn, âm thanh gốc, phụ đề, chữ trong hình, mô tả) trước khi đăng."""
    ai = dict(ai_result or {})
    sub_txt = str(subtitle_text or "").strip()
    if subtitle_ass_path:
        sub_txt += " " + extract_text_from_subtitle_file(subtitle_ass_path)
    eff_ocr = str(ocr_text or "").strip()
    unscanned_ocr = False
    if probe_video_ocr and video_path:
        final_text, unscanned_ocr = extract_onscreen_text_from_video(video_path)
        eff_ocr += " " + final_text

    return evaluate_domestic_life_scope(
        title=title,
        extra_fields=generated_fields(ai),
        description=" ".join(p for p in (description, caption, str(ai.get("main_idea") or "")) if p),
        transcript=transcript,
        ocr_text=eff_ocr,
        subtitle_text=sub_txt,
        url=url,
        source_type=source_type,
        stage="pre_publish",
        is_community_source=is_community_source,
        verified_story=verified_story,
        has_unscanned_onscreen_text=unscanned_ocr,
    )


# ---------------------------------------------------------------------------
# 6. Pending Queue & Auto-Scan Source Auditor (Read-Only, keeps history intact)
# ---------------------------------------------------------------------------
def audit_pending_queues_and_sources(project_root: str | Path) -> dict[str, Any]:
    """Rà soát hàng đợi cũ & cấu hình quét tự động (CHỈ ĐỌC — giữ nguyên toàn bộ lịch sử)."""
    root = Path(project_root)
    report: dict[str, Any] = {
        "pending_results": [],
        "group_review_dirs": [],
        "production_jobs_pending": [],
        "auto_scan_sources": [],
        "hermes_playbooks_flagged": [],
        "summary": {"total_flagged": 0, "reject_count": 0, "review_count": 0},
    }

    def _count(dec: ScopeDecision) -> None:
        if dec.decision == "REJECT":
            report["summary"]["reject_count"] += 1
            report["summary"]["total_flagged"] += 1
        elif dec.decision == "REVIEW":
            report["summary"]["review_count"] += 1
            report["summary"]["total_flagged"] += 1

    # 1. shared/data/*/pending_results.json
    for pr_file in sorted((root / "shared" / "data").glob("*/pending_results.json")):
        try:
            items = json.loads(pr_file.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, Mapping):
                continue
            dec = evaluate_domestic_life_scope(
                title=str(item.get("title") or item.get("title_key") or ""),
                url=str(item.get("candidate_url") or item.get("source_url") or ""),
                stage="queue_audit",
            )
            if not dec.passed:
                _count(dec)
                report["pending_results"].append({
                    "file": str(pr_file.relative_to(root)),
                    "title": str(item.get("title") or item.get("title_key") or "")[:120],
                    "decision": dec.decision,
                    "primary_category": dec.primary_category,
                    "reason": dec.reason,
                })

    # 2. apps/creator_facebook/data/group_review/
    gr_root = root / "apps" / "creator_facebook" / "data" / "group_review"
    if gr_root.is_dir():
        for entry in sorted(gr_root.iterdir()):
            if entry.is_dir() and (entry / "video.mp4").is_file():
                report["group_review_dirs"].append({
                    "review_id": entry.name,
                    "video_path": str((entry / "video.mp4").relative_to(root)),
                    "decision": "REVIEW",
                    "reason": "Video Group chờ duyệt thủ công — bắt buộc qua kiểm tra phạm vi đời sống trước khi xuất bản.",
                })
                report["summary"]["review_count"] += 1
                report["summary"]["total_flagged"] += 1

    # 3. apps/creator_vnego/data/vnego_config.json (auto-scan categories)
    vnego_cfg_path = root / "apps" / "creator_vnego" / "data" / "vnego_config.json"
    if vnego_cfg_path.is_file():
        try:
            vcfg = json.loads(vnego_cfg_path.read_text(encoding="utf-8", errors="replace"))
            for slug in vcfg.get("enabled_categories") or []:
                dec = evaluate_source_category_scope(category=str(slug), label=str(slug), source_type="vnego")
                if not dec.passed:
                    _count(dec)
                    report["auto_scan_sources"].append({
                        "source": "vnego_config.json",
                        "category": str(slug),
                        "decision": dec.decision,
                        "reason": dec.reason,
                    })
        except Exception:
            pass

    # 4. data/ai_learning_playbooks.json & data/channel_learning.json (Hermes out-of-scope lessons/hooks)
    for pb_rel in ("data/ai_learning_playbooks.json", "data/channel_learning.json"):
        pb_path = root / pb_rel
        if not pb_path.is_file():
            continue
        try:
            data = json.loads(pb_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        channels_map = data.get("channels") if isinstance(data, Mapping) and isinstance(data.get("channels"), Mapping) else (data if isinstance(data, Mapping) else {})
        for ch_id, ch_state in channels_map.items():
            if not isinstance(ch_state, Mapping):
                continue
            pb_candidates = [ch_state]
            for sub_key in ("active_playbook", "pending_playbook"):
                if isinstance(ch_state.get(sub_key), Mapping):
                    pb_candidates.append(ch_state[sub_key])
            for pb in pb_candidates:
                for field_key in ("winning_hooks", "prompt_lessons", "do_rules"):
                    for txt in pb.get(field_key) or []:
                        dec = evaluate_domestic_life_scope(title=str(txt), stage="hermes_learning")
                        if dec.decision == "REJECT":
                            _count(dec)
                            report["hermes_playbooks_flagged"].append({
                                "file": pb_rel,
                                "channel_id": str(ch_id),
                                "field": field_key,
                                "text": str(txt)[:140],
                                "primary_category": dec.primary_category,
                                "reason": dec.reason,
                            })

    # 5. data/production_jobs/<job_id>/job.json + source.json (read-only audit of pending non-uploaded jobs)
    jobs_root = root / "data" / "production_jobs"
    if jobs_root.is_dir():
        pending_statuses = {"imported", "media_required", "assets_ready", "final_ready", "blocked"}
        job_counts: dict[str, int] = {}
        total_jobs_scanned = 0
        for jf in sorted(jobs_root.glob("*/job.json")):
            try:
                job = json.loads(jf.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if not isinstance(job, Mapping):
                continue
            total_jobs_scanned += 1
            st = str(job.get("status") or "").strip().lower()
            if st and st not in pending_statuses:
                continue
            src_data: Mapping[str, Any] = {}
            src_file = jf.parent / "source.json"
            if src_file.is_file():
                try:
                    loaded_src = json.loads(src_file.read_text(encoding="utf-8", errors="replace"))
                    if isinstance(loaded_src, Mapping):
                        src_data = loaded_src
                except Exception:
                    pass
            dec = evaluate_domestic_life_scope(
                title=str(src_data.get("title_tiktok") or src_data.get("title") or job.get("title_tiktok") or ""),
                hook=str(src_data.get("hook") or src_data.get("selected_hook") or ""),
                script_voice=str(src_data.get("script_voice") or ""),
                url=str(job.get("source_url") or src_data.get("source_url") or ""),
                stage="queue_audit",
            )
            if not dec.passed:
                _count(dec)
                job_counts[st or "unknown"] = job_counts.get(st or "unknown", 0) + 1
                if len(report["production_jobs_pending"]) < 50:
                    report["production_jobs_pending"].append({
                        "job_id": str(job.get("job_id") or jf.parent.name),
                        "status": st or "unknown",
                        "channel_id": str(job.get("channel_id") or ""),
                        "title": str(src_data.get("title_tiktok") or src_data.get("title") or "")[:120],
                        "decision": dec.decision,
                        "primary_category": dec.primary_category,
                    })
        report["production_jobs_summary"] = {
            "total_scanned": total_jobs_scanned,
            "flagged_by_status": job_counts,
            "total_flagged": sum(job_counts.values()),
        }

    # 6. data/knowledge_vault.db (read-only audit of approved RAG entries & enabled sources)
    kv_path = root / "data" / "knowledge_vault.db"
    if kv_path.is_file():
        import sqlite3

        kv_summary = {"approved_flagged": 0, "other_flagged": 0, "sources_flagged": []}
        try:
            conn = sqlite3.connect(f"file:{kv_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            for row in conn.execute("SELECT id, channel_id, status, title, content, example_text, source_url FROM knowledge_entries"):
                dec = evaluate_domestic_life_scope(
                    title=str(row["title"] or ""),
                    body=str(row["content"] or ""),
                    description=str(row["example_text"] or ""),
                    url=str(row["source_url"] or ""),
                    stage="hermes_learning",
                )
                if dec.decision == "REJECT":
                    _count(dec)
                    if str(row["status"] or "") == "approved":
                        kv_summary["approved_flagged"] += 1
                    else:
                        kv_summary["other_flagged"] += 1
            for row in conn.execute("SELECT id, label, url, topic, source_type, enabled FROM knowledge_sources WHERE enabled = 1"):
                cat_dec = evaluate_source_category_scope(
                    url=str(row["url"] or ""),
                    category=str(row["topic"] or ""),
                    label=str(row["label"] or ""),
                    source_type=str(row["source_type"] or ""),
                )
                if not cat_dec.passed:
                    _count(cat_dec)
                    kv_summary["sources_flagged"].append({
                        "id": row["id"],
                        "label": str(row["label"] or ""),
                        "url": str(row["url"] or ""),
                        "reason": cat_dec.reason,
                    })
            conn.close()
        except Exception:
            pass
        report["knowledge_vault_summary"] = kv_summary

    return report
