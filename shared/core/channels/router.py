"""Content analyzer & automatic channel router across all system TikTok channels.

Canonical domain location for topic-to-channel classification (formerly hosted inside
``apps/creator_vnego/channel_router.py``). Preserves exact 2-layer scoring + hard guards
+ optional Gemini semantic refinement with zero behavior change.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

from shared.core.channels.registry import (
    ALL_TARGET_CHANNELS,
    PROJECT_ROOT,
    get_all_target_channels,
    load_custom_routing_rules,
)
from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope


def get_effective_channel_rules(
    *,
    routing_rules_path: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Merge built-in channel rules with dynamically registered JSON routing rules."""
    merged: dict[str, dict[str, Any]] = dict(CHANNEL_RULES)
    custom = load_custom_routing_rules(routing_rules_path=routing_rules_path)
    for ch_id, rule in custom.items():
        merged[ch_id] = rule
    return merged


def _norm(text: str) -> str:
    raw = unicodedata.normalize("NFC", str(text or "")).lower()
    return " ".join(raw.split())


CHANNEL_RULES: dict[str, dict[str, Any]] = {
    "adsup_sport": {
        "label": "Adsup Sport",
        "categories": ("thể thao", "the thao", "bóng đá", "bong da", "sport"),
        "strong_keywords": (
            "bóng đá", "premier league", "champions league", "ngoại hạng anh",
            "world cup", "v-league", "sea games", "aff cup", "asian cup",
            "tuyển việt nam", "u23 việt nam", "hlv", "huấn luyện viên",
            "cầu thủ", "thủ môn", "tiền đạo", "trọng tài", "ghi bàn", "bàn thắng",
            "thẻ đỏ", "penalty", "vô địch", "chung kết", "bán kết", "tứ kết",
            "ronaldo", "messi", "mbappe", "haaland", "arsenal", "liverpool",
            "man city", "man utd", "manchester united", "real madrid", "barcelona",
            "barca", "chelsea", "tottenham", "juventus", "cầu lông", "pickleball",
            "tennis", "bóng chuyền", "bóng rổ", "bơi lội", "điền kinh", "olympic",
            "vận động viên", "sân vận động", "cúp c1", "trận đấu", "tỷ số",
            "hiệp 1", "hiệp 2", "pha cứu thua", "đại hội thể thao",
            "quả bóng vàng", "võ tổng hợp", "ufc", "mma", "aerobic", "huy chương vàng",
            "özil", "ozil", "đình bắc", "bật nhả", "dứt điểm",
        ),
        "medium_keywords": (
            "giải đấu", "đội tuyển", "huy chương", "bảng xếp hạng", "chuyển nhượng",
            "marathon", "võ sĩ", "boxing", "golf", "nba", "sân cỏ", "bình luận viên",
            "cổ động viên", "chấn thương", "vff",
        ),
    },
    "gbn.car.24h": {
        "label": "Tin tức xe hơi 24h",
        "categories": ("xe", "ô tô", "xe cộ", "o to"),
        "strong_keywords": (
            "ô tô", "xe điện", "xe hơi", "xe xăng", "xe hybrid", "bán tải",
            "vinfast", "toyota", "hyundai", "honda", "kia", "mazda", "ford",
            "mercedes", "bmw", "audi", "porsche", "lexus", "tesla", "byd",
            "mitsubishi", "suzuki", "subaru", "peugeot", "volvo", "mg",
            "lamborghini", "ferrari", "bugatti", "rolls-royce", "fortuner",
            "colorado", "xpander", "camry", "vios", "raptor", "vf3", "vf5",
            "vf6", "vf7", "vf8", "vf9", "jetson one", "máy bay điện",
            "suv", "sedan", "mpv", "hatchback", "crossover", "siêu xe",
            "giá xe", "ra mắt xe", "lái thử", "đánh giá xe", "trạm sạc",
            "pin xe điện", "động cơ", "mã lực", "xe máy điện", "xe tự lái",
            "triển lãm ô tô", "thị trường ô tô", "lệ phí trước bạ ô tô",
            "độ xe", "chủ xe", "xe bán tải",
        ),
        "medium_keywords": (
            "xe máy", "mô tô", "bằng lái", "đăng kiểm", "lốp xe",
            "phanh xe", "túi khí", "nội thất xe", "ngoại thất xe",
            "tài xế", "cao tốc", "nhập làn", "vượt xe", "tay lái", "phạt nguội",
        ),
    },
    "showbiz124h": {
        "label": "Showbiz24h News",
        "categories": ("giải trí", "giai tri", "showbiz", "phim", "nhạc"),
        "strong_keywords": (
            "showbiz", "ca sĩ", "nam ca sĩ", "nữ ca sĩ", "diễn viên",
            "nam diễn viên", "nữ diễn viên", "hoa hậu", "á hậu", "người mẫu",
            "nghệ sĩ", "nsnd", "nsưt", "nghệ sĩ nhân dân", "nghệ sĩ ưu tú",
            "sao việt", "sao hàn", "sao hoa ngữ", "vbiz", "cbiz", "k-pop", "kpop",
            "idol", "nhóm nhạc", "rapper", "nhạc sĩ", "đạo diễn",
            "concert", "liveshow", "mv mới", "album mới", "ca khúc",
            "phim chiếu rạp", "phim điện ảnh", "phim truyền hình", "doanh thu phòng vé",
            "lễ trao giải", "oscar", "cannes", "hollywood", "marvel", "netflix",
            "ngôi sao", "diễn xuất", "vai diễn", "cảnh nóng", "gameshow",
            "chris hemsworth", "david harbour", "kim entertainment",
            "seventeen", "hoshi", "bts", "blackpink",
            "trấn thành", "sơn tùng", "mỹ tâm", "hồ ngọc hà", "hòa minzy",
            "tăng thanh hà", "trường giang", "lê dương bảo lâm", "ninh dương lan ngọc",
            "duy mạnh", "đàm vĩnh hưng", "hà anh tuấn", "đen vâu", "chi pu",
            "anh trai vượt ngàn chông gai", "anh trai say hi", "chị đẹp đạp gió",
            "miss universe", "miss grand", "miss world", "rap việt",
            "2 ngày 1 đêm", "#28showbiz",
        ),
        "medium_keywords": (
            "đám cưới sao", "fan hâm mộ", "bộ phim", "bài hát", "album", "thảm đỏ",
            "đêm nhạc", "hậu trường", "phòng vé", "cảnh quay", "phóng viên",
        ),
    },
    "taichinh24444h": {
        "label": "Tài chính 24h",
        "categories": ("kinh doanh", "thương trường", "tài chính", "chứng khoán", "bất động sản", "kinh tế"),
        "strong_keywords": (
            "tài chính", "chứng khoán", "vn-index", "cổ phiếu", "trái phiếu",
            "sàn chứng khoán", "thị trường chứng khoán",
            "giá vàng", "vàng sjc", "vàng nhẫn", "vàng miếng", "vàng xuống", "vàng tăng",
            "lãi suất", "ngân hàng", "tiền gửi", "gửi tiết kiệm",
            "tỷ giá", "usd", "đô la", "lạm phát",
            "bất động sản", "giá nhà", "chung cư", "đất nền", "đấu giá đất",
            "bhxh", "bảo hiểm xã hội", "lương hưu", "thuế thu nhập", "thuế vat",
            "thuế đất", "gdp", "xuất khẩu", "nhập khẩu", "thương mại", "thuế quan",
            "fed", "ngân hàng nhà nước", "tỷ phú", "doanh nghiệp", "doanh thu", "lợi nhuận",
            "phá sản", "nợ xấu", "tín dụng", "vay mua nhà", "bitcoin", "crypto",
            "tiền số", "giá xăng", "giá dầu", "giá điện", "lương tối thiểu",
            "chi phí chênh", "chênh lệch chi phí", "hiệp hội doanh nghiệp",
        ),
        "medium_keywords": (
            "đầu tư", "sinh lời", "túi tiền", "chi tiêu", "thu nhập", "kinh tế",
            "thị trường", "cổ đông", "vốn hóa", "ngân sách", "trợ cấp", "tỷ đồng",
        ),
    },
    "tintucthammy24h": {
        "label": "Thẩm mỹ 24h",
        "categories": ("làm đẹp", "thẩm mỹ", "lam dep", "tham my", "sức khỏe"),
        "strong_keywords": (
            "thẩm mỹ", "phẫu thuật thẩm mỹ", "dao kéo", "nâng mũi", "cắt mí",
            "nâng ngực", "hút mỡ", "gọt hàm", "căng da", "tiêm filler", "filler",
            "tiêm botox", "botox", "tiêm meso", "làm đẹp", "chăm sóc da", "skincare",
            "trị mụn", "trị nám", "lão hóa da", "trẻ hóa", "collagen", "retinol",
            "kem chống nắng", "mỹ phẩm", "spa", "thẩm mỹ viện", "biến chứng thẩm mỹ",
            "nha khoa", "niềng răng", "bọc răng sứ", "tẩy trắng răng",
            "giảm cân", "giảm mỡ", "rụng tóc", "cấy tóc", "da liễu",
            "gội đầu", "tóc bết", "dưỡng tóc", "mảng đỏ", "da mặt", "viêm da",
            "dị ứng da", "lỗ chân lông", "tẩy tế bào chết", "tẩy da chết",
            "mụn trứng cá", "sẹo rỗ", "thâm mụn", "serum", "toner", "trắng da",
            "chống lão hóa", "phun xăm", "chân mày", "mí mắt", "sửa mũi",
        ),
        "medium_keywords": (
            "nhan sắc", "ngoại hình", "vóc dáng", "dưỡng da", "làn da",
            "son môi", "trang điểm", "makeup", "tóc đẹp", "dáng đẹp", "bác sĩ da liễu",
        ),
    },
    "Adsupnews": {
        "label": "Adsup News",
        "categories": (
            "trong nước", "đời sống", "công nghệ",
            "giải thích", "news explainer", "nhân ái", "du lịch", "giáo dục", "ẩm thực", "gia đình",
        ),
        "strong_keywords": (
            "cứu hộ", "lũ lụt", "bão", "thiên tai", "sạt lở", "cháy",
            "tai nạn", "thông xe", "cầu mai lĩnh", "metro", "thi công", "giao thông",
            "xe thu gom rác", "giáo dục",
            "học sinh", "sinh viên", "trường lớp", "y tế", "bệnh viện", "thời tiết",
            "công nghệ ai", "trí tuệ nhân tạo", "khoa học", "môi trường",
            "đời sống", "gia đình", "chợ", "bữa cơm", "phòng trọ", "cải tạo phòng",
            "chuyện tử tế", "du lịch", "ẩm thực", "nghề nghiệp", "mẹo tiêu dùng",
        ),
        "medium_keywords": (
            "người dân", "cộng đồng", "trải nghiệm", "sự kiện",
        ),
    },
}

LEGAL_NEWS_GUARD_KEYWORDS = (
    "hầu tòa", "ra tòa", "tạm giam", "phiên tòa", "tòa án", "tand",
    "bị cáo", "bị hại", "xét xử", "khởi tố", "bắt tạm giam",
    "lừa đảo chiếm đoạt", "nhận hối lộ", "shark thủy", "egroup",
)

SHOWBIZ_PERSON_REQUIRED_KEYWORDS = (
    "ca sĩ", "diễn viên", "nghệ sĩ", "hoa hậu", "á hậu", "người mẫu",
    "idol", "nhóm nhạc", "rapper", "nhạc sĩ", "đạo diễn", "showbiz",
    "sao việt", "sao hàn", "sao hoa ngữ", "k-pop", "kpop", "vbiz", "cbiz",
    "concert", "liveshow", "mv mới", "album mới", "phim chiếu rạp",
    "phim điện ảnh", "phim truyền hình", "doanh thu phòng vé",
    "hollywood", "marvel", "netflix", "ngôi sao", "vai diễn", "cảnh nóng",
    "gameshow", "chris hemsworth", "david harbour", "kim entertainment",
    "seventeen", "hoshi", "bts", "blackpink", "trấn thành", "sơn tùng",
    "mỹ tâm", "hồ ngọc hà", "hòa minzy", "tăng thanh hà", "trường giang",
    "lê dương bảo lâm", "ninh dương lan ngọc", "duy mạnh", "đàm vĩnh hưng",
    "hà anh tuấn", "đen vâu", "chi pu", "rap việt",
    "anh trai vượt ngàn chông gai", "anh trai say hi", "chị đẹp đạp gió",
    "miss universe", "miss grand", "miss world", "2 ngày 1 đêm", "#28showbiz",
)

SKIP_KEYWORDS = (
    "tài trợ", "quảng cáo", "pr ", "ưu đãi độc quyền", "khuyến mãi khủng",
    "mở bán căn hộ", "liên hệ hotline",
)


def _load_channel_profile_summaries(
    enabled_channels: list[str],
    *,
    routing_rules_path: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict[str, str]:
    root = str(project_root) if project_root else PROJECT_ROOT
    effective = get_effective_channel_rules(routing_rules_path=routing_rules_path)
    editorial_profiles: dict[str, Any] = {}
    ed_path = os.path.join(root, "config", "channel_editorial_profiles.json")
    if os.path.exists(ed_path):
        try:
            with open(ed_path, "r", encoding="utf-8") as fh:
                loaded_ed = json.load(fh)
            if isinstance(loaded_ed, dict):
                editorial_profiles = loaded_ed
        except Exception:
            pass

    summaries: dict[str, str] = {}
    for ch in enabled_channels:
        cfg_path = os.path.join(root, "assets", "channels", ch, "config.json")
        niche = ""
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                cp = data.get("content_profile") or {}
                niche = " | ".join(
                    part
                    for part in (
                        str(cp.get("channel_name") or "").strip(),
                        str(cp.get("niche") or cp.get("topic") or "").strip(),
                    )
                    if part
                )
            except Exception:
                pass
        ed_entry = editorial_profiles.get(ch) if isinstance(editorial_profiles.get(ch), dict) else {}
        ed_cp = ed_entry.get("content_profile") if isinstance(ed_entry.get("content_profile"), dict) else {}
        avoid_txt = str(ed_cp.get("avoid") or "").strip()
        if not niche and ed_cp:
            niche = " | ".join(
                part
                for part in (
                    str(ed_cp.get("channel_name") or "").strip(),
                    str(ed_cp.get("topic") or "").strip(),
                )
                if part
            )
        if not niche:
            niche = effective.get(ch, {}).get("label", ch)
        if avoid_txt:
            niche = f"{niche} (TRÁNH: {avoid_txt[:140]})"
        summaries[ch] = niche
    return summaries


def _score_by_rules(
    title: str,
    category: str,
    transcript: str,
    description: str,
    enabled_channels: list[str],
    *,
    routing_rules_path: str | Path | None = None,
) -> tuple[dict[str, float], dict[str, list[str]]]:
    title_n = _norm(title)
    cat_n = _norm(category)
    body_n = _norm(f"{description} {transcript[:1200]}")

    scores: dict[str, float] = {ch: 0.0 for ch in enabled_channels}
    hits: dict[str, list[str]] = {ch: [] for ch in enabled_channels}
    effective_rules = get_effective_channel_rules(routing_rules_path=routing_rules_path)

    for ch in enabled_channels:
        rule = effective_rules.get(ch)
        if not rule:
            continue
        for cat_kw in rule["categories"]:
            if cat_kw and cat_kw in cat_n:
                weight = 3.5 if ch != "Adsupnews" else 1.2
                scores[ch] += weight
                hits[ch].append(f"mục:{category}")
                break
        for kw in rule["strong_keywords"]:
            if kw in title_n:
                scores[ch] += 3.0
                hits[ch].append(kw)
            elif kw in body_n:
                scores[ch] += 1.5
                hits[ch].append(kw)
        for kw in rule["medium_keywords"]:
            if kw in title_n:
                scores[ch] += 1.5
                hits[ch].append(kw)
            elif kw in body_n:
                scores[ch] += 0.7
                hits[ch].append(kw)

    return scores, hits


def _ai_route_with_gemini(
    title: str,
    category: str,
    transcript: str,
    enabled_channels: list[str],
    *,
    routing_rules_path: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any] | None:
    from shared.core.gemini_keys import (
        GeminiKeyRotatableError,
        execute_with_gemini_keys,
        has_any_gemini_api_key,
        is_gemini_key_rotatable_error,
    )

    if not has_any_gemini_api_key():
        return None
    try:
        import requests
    except ImportError:
        return None

    summaries = _load_channel_profile_summaries(
        enabled_channels,
        routing_rules_path=routing_rules_path,
        project_root=project_root,
    )
    channels_desc = "\n".join(f"- {ch}: {desc}" for ch, desc in summaries.items())
    prompt = (
        "Bạn là biên tập viên điều phối nội dung cho hệ thống kênh tin tức TikTok.\n"
        "Hãy chọn ĐÚNG 1 kênh PHÙ HỢP NHẤT trong DANH SÁCH KÊNH được phép bên dưới, "
        "hoặc trả về `SKIP` nếu là quảng cáo/PR HOẶC nội dung KHÔNG khớp chủ đề của BẤT KỲ kênh nào trong danh sách được phép "
        "(tuyệt đối KHÔNG ép clip đời sống/học đường/giải trí vào kênh tài chính, thể thao, xe hơi hay thẩm mỹ chỉ để đủ số lượng).\n\n"
        f"DANH SÁCH KÊNH:\n{channels_desc}\n\n"
        "QUY TẮC PHẠM VI BẮT BUỘC (ƯU TIÊN CAO NHẤT — CHỈ LÀM TIN ĐỜI SỐNG TRONG NƯỚC):\n"
        "- BẮT BUỘC trả `SKIP` (TUYỆT ĐỐI không đẩy sang `Adsupnews` hay bất kỳ kênh nào) nếu nội dung thuộc: chính trị, nhân vật/phát ngôn chính trị, hoạt động/phát ngôn cơ quan nhà nước, chỉ đạo điều hành, chính sách, dự thảo, văn bản pháp luật, thủ tục hành chính, giải thích quy định, mức phạt/xử phạt/đăng kiểm/sang tên, vụ án/điều tra/xét xử/tranh chấp pháp lý, hoặc sự kiện ở nước ngoài.\n"
        "- `showbiz124h`: CHỈ chọn khi video nói trực tiếp về văn hóa giải trí/phim Việt/ca sĩ/diễn viên/hậu trường (LOẠI mọi phát ngôn chính trị, vụ kiện, điều tra liên quan nghệ sĩ).\n"
        "- `taichinh24444h`: Chi tiêu gia đình, giá chợ, hóa đơn thực tế, mẹo tiêu dùng, ngân sách cá nhân trong nước (LOẠI quy định mới về giá, trợ cấp, thuế, chính sách nhà nước).\n"
        "- `adsup_sport`: Thể thao phong trào/trong nước, cầu lông, pickleball, chạy bộ, bóng đá (lưu ý: 'luật chơi cầu lông' là thể thao, KHÔNG phải pháp luật).\n"
        "- `gbn.car.24h`: Xe gia đình, chi phí nuôi xe, bảo dưỡng, gara, trải nghiệm đi xa trong nước (LOẠI thay đổi mức phạt, đăng kiểm, thủ tục sang tên).\n"
        "- `tintucthammy24h`: Chăm sóc tóc/da hằng ngày, thói quen làm đẹp, mẹo chăm sóc cá nhân (LOẠI tranh chấp/xử phạt pháp lý).\n"
        "- `Adsupnews`: Đời sống trong nước gần gũi (gia đình, chợ và bữa cơm, nghề nghiệp, trường lớp, cải tạo nhà trọ, chuyện tử tế, du lịch, ẩm thực trong nước).\n\n"
        f"THÔNG TIN VIDEO:\n"
        f"- Chuyên mục gốc: {category or 'Không rõ'}\n"
        f"- Tiêu đề: {title}\n"
        f"- Lời thoại bóc tách: {(transcript or '')[:900]}\n\n"
        'Chỉ trả về JSON thuần: {"channel_id": "...", "confidence": 0.0-1.0, "reason": "1 câu tiếng Việt ngắn gọn"}'
    )
    preferred_model = os.environ.get("VNEGO_ROUTER_GEMINI_MODEL", "").strip()
    model_chain = [m for m in (preferred_model, "gemini-3.5-flash-lite", "gemini-2.5-flash") if m]
    req_body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }

    def _call_one_key(api_key: str) -> dict[str, Any] | None:
        rotatable: tuple[int, str, str, int] | None = None
        for model in model_chain:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            resp = requests.post(endpoint, json=req_body, timeout=15)
            if resp.status_code == 200:
                return resp.json()
            should_rot, reason, cd_sec = is_gemini_key_rotatable_error(resp.status_code, resp.text[:300])
            if should_rot:
                if reason == "invalid_api_key":
                    raise GeminiKeyRotatableError(
                        f"{model} HTTP {resp.status_code}",
                        status_code=resp.status_code,
                        reason=reason,
                        cooldown_seconds=cd_sec,
                    )
                if rotatable is None:
                    rotatable = (resp.status_code, f"{model} HTTP {resp.status_code}", reason, cd_sec)
        if rotatable is not None:
            code, msg, reason, cd_sec = rotatable
            raise GeminiKeyRotatableError(msg, status_code=code, reason=reason, cooldown_seconds=cd_sec)
        return None

    try:
        data = execute_with_gemini_keys(_call_one_key, purpose="Channel Router")
        if not data:
            return None
        raw_text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        m = re.search(r"\{.*\}", raw_text, re.S)
        if not m:
            return None
        parsed = json.loads(m.group(0))
        ch = str(parsed.get("channel_id") or "").strip()
        if ch.upper() == "SKIP":
            return {
                "channel_id": "",
                "should_skip": True,
                "confidence": float(parsed.get("confidence", 0.8) or 0.8),
                "method": "gemini_ai",
                "reason": str(parsed.get("reason") or "AI đánh giá nội dung không phù hợp."),
            }
        if ch in enabled_channels:
            return {
                "channel_id": ch,
                "should_skip": False,
                "confidence": max(0.5, min(1.0, float(parsed.get("confidence", 0.85) or 0.85))),
                "method": "gemini_ai",
                "reason": str(parsed.get("reason") or "Phân loại ngữ nghĩa bằng Gemini AI."),
            }
    except Exception:
        return None
    return None


def route_vnego_video(
    *,
    title: str,
    category: str = "",
    transcript: str = "",
    description: str = "",
    ocr_text: str = "",
    url: str = "",
    enabled_channels: list[str] | None = None,
    use_ai: bool = True,
    enforce_domestic_scope: bool = True,
    routing_rules_path: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    """Analyze a news video and decide which of the system channels should receive it."""
    all_channels = get_all_target_channels(
        routing_rules_path=routing_rules_path,
        project_root=project_root,
    )
    allowed = [c for c in (enabled_channels or all_channels) if c in all_channels]
    if not allowed:
        allowed = list(all_channels)

    # P0 Mandatory Scope Guard — runs BEFORE channel routing, trend score, or fallback!
    if enforce_domestic_scope:
        scope = evaluate_domestic_life_scope(
            title=title,
            description=description,
            transcript=transcript,
            ocr_text=ocr_text,
            category=category,
            url=url,
            stage="pre_render" if (transcript or ocr_text) else "pre_download",
        )
        if not scope.passed:
            return {
                "channel_id": "",
                "should_skip": True,
                "decision": scope.decision,
                "confidence": 0.96 if scope.decision == "REJECT" else 0.5,
                "method": f"domestic_scope_{scope.decision.lower()}",
                "reason": scope.reason,
                "scope_decision": scope.to_dict(),
                "scores": {},
                "eligible_channels": [],
                "is_default_fallback": False,
            }

    combined_norm = _norm(f"{title} {description} {transcript[:400]}")
    for skip_kw in SKIP_KEYWORDS:
        if skip_kw in combined_norm:
            return {
                "channel_id": "",
                "should_skip": True,
                "decision": "SKIP",
                "confidence": 0.9,
                "method": "rule_skip",
                "reason": f"Phát hiện dấu hiệu nội dung quảng cáo/PR ('{skip_kw.strip()}').",
                "scores": {},
            }

    scores, hits = _score_by_rules(
        title,
        category,
        transcript,
        description,
        allowed,
        routing_rules_path=routing_rules_path,
    )
    full_norm = _norm(f"{title} {description} {transcript[:1200]}")
    has_showbiz_person = any(kw in full_norm for kw in SHOWBIZ_PERSON_REQUIRED_KEYWORDS)
    has_legal_case = any(kw in full_norm for kw in LEGAL_NEWS_GUARD_KEYWORDS)

    if has_legal_case:
        if enforce_domestic_scope:
            return {
                "channel_id": "",
                "should_skip": True,
                "decision": "REJECT",
                "confidence": 0.96,
                "method": "domestic_scope_legal_reject",
                "reason": "Loại trên toàn hệ thống: vụ án / phiên tòa / khởi tố không thuộc tin đời sống trong nước.",
                "scores": {k: round(v, 2) for k, v in scores.items()},
                "eligible_channels": [],
                "is_default_fallback": False,
            }
        if not has_showbiz_person and "Adsupnews" in allowed:
            return {
                "channel_id": "Adsupnews",
                "should_skip": False,
                "confidence": 0.94,
                "method": "rule_legal_guard",
                "reason": "Tin thời sự - pháp luật / phiên tòa → xếp về Adsupnews.",
                "scores": {k: round(v, 2) for k, v in scores.items()},
            }

    if "showbiz124h" in scores and not has_showbiz_person:
        scores["showbiz124h"] = 0.0

    # On exact score tie, prefer the specific niche channel over catch-all Adsupnews
    ranked = sorted(scores.items(), key=lambda kv: (kv[1], 0 if kv[0] == "Adsupnews" else 1), reverse=True)
    best_ch, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0

    is_clear_niche = best_ch != "Adsupnews" and best_score >= 4.5 and (best_score - second_score) >= 2.0
    if not is_clear_niche and use_ai:
        ai_decision = _ai_route_with_gemini(
            title,
            category,
            transcript,
            allowed,
            routing_rules_path=routing_rules_path,
            project_root=project_root,
        )
        if ai_decision:
            if (
                ai_decision.get("channel_id") == "showbiz124h"
                and not has_showbiz_person
                and "Adsupnews" in allowed
            ):
                ai_decision["channel_id"] = "Adsupnews"
                ai_decision["reason"] = "Không có nhân vật ca sĩ/diễn viên/nghệ sĩ rõ ràng → chuyển về Adsupnews."
            ai_decision["scores"] = {k: round(v, 2) for k, v in scores.items()}
            ai_decision["is_default_fallback"] = False
            return ai_decision

    effective_rules = get_effective_channel_rules(routing_rules_path=routing_rules_path)
    eligible_channels = [ch for ch, sc in ranked if sc >= 1.5]
    if best_score < 1.5:
        if "Adsupnews" in allowed:
            return {
                "channel_id": "Adsupnews",
                "should_skip": False,
                "decision": "ROUTE",
                "confidence": 0.72,
                "method": "rule_scored",
                "reason": f"Tin tổng hợp ({category or 'Thời sự'}) → xếp về kênh tin nhanh mặc định Adsupnews.",
                "scores": {k: round(v, 2) for k, v in scores.items()},
                "eligible_channels": ["Adsupnews"],
                "is_default_fallback": True,
            }
        # A02: NEVER assign a 0-score / off-topic item to the first niche channel!
        is_sparse = len(full_norm.split()) < 4
        return {
            "channel_id": "",
            "should_skip": True,
            "decision": "REVIEW" if is_sparse else "SKIP",
            "confidence": 0.85 if not is_sparse else 0.5,
            "method": "rule_sparse_review" if is_sparse else "rule_off_topic",
            "reason": (
                "Thiếu dữ kiện tiêu đề/mô tả để xác định chủ đề kênh — chuyển REVIEW sau khi có lời thoại."
                if is_sparse
                else f"Nội dung không khớp chủ đề các kênh mục tiêu ({', '.join(allowed)}) — chặn chia nhầm kênh."
            ),
            "scores": {k: round(v, 2) for k, v in scores.items()},
            "eligible_channels": [],
            "is_default_fallback": False,
        }

    chosen = best_ch
    matched_terms = list(dict.fromkeys(hits.get(chosen, [])))[:4]
    term_str = ", ".join(matched_terms) if matched_terms else (category or "Thời sự")
    reason = f"Khớp chủ đề {effective_rules.get(chosen, {}).get('label', chosen)} ({term_str})."
    conf = min(0.96, round(0.65 + best_score * 0.05, 2))

    return {
        "channel_id": chosen,
        "should_skip": False,
        "decision": "ROUTE",
        "confidence": conf,
        "method": "rule_scored",
        "reason": reason,
        "scores": {k: round(v, 2) for k, v in scores.items()},
        "eligible_channels": eligible_channels or [chosen],
        "is_default_fallback": False,
    }


PURE_NICHE_TIKTOK_HINTS: dict[str, str] = {
    "theanh28.showbiz": "Giải trí",
    "thethao247.vn": "Thể thao",
    "tonghophightlight": "Thể thao",
    "auto5.vn": "Ô tô",
    "infox.thongtinxe": "Ô tô",
    "dubaicarenews": "Ô tô",
    "tamsudaokeo28": "Thẩm mỹ",
    "kienthuckinhte28": "Kinh tế",
    "financex2": "Kinh tế",
    "thongtinkinhte.vn": "Kinh tế",
}


def resolve_tiktok_source_hint(source_url: str) -> str:
    """Return a category hint only for pure-niche TikTok source handles."""
    m = re.search(r"@([a-zA-Z0-9._-]+)", str(source_url or ""))
    if not m:
        return ""
    handle = m.group(1).strip().lower()
    return PURE_NICHE_TIKTOK_HINTS.get(handle, "")


def route_tiktok_video(
    *,
    caption: str,
    transcript: str = "",
    source_url: str = "",
    default_channel: str = "",
    enabled_channels: list[str] | None = None,
    use_ai: bool = True,
    routing_rules_path: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    """Route a scraped TikTok video to the right channel among all active system channels."""
    hint = resolve_tiktok_source_hint(source_url)
    decision = route_vnego_video(
        title=caption,
        category=hint,
        transcript=transcript,
        description="",
        enabled_channels=enabled_channels
        or get_all_target_channels(
            routing_rules_path=routing_rules_path,
            project_root=project_root,
        ),
        use_ai=use_ai,
        routing_rules_path=routing_rules_path,
        project_root=project_root,
    )
    if decision.get("should_skip") and default_channel:
        return decision
    if not decision.get("channel_id") and default_channel:
        decision["channel_id"] = default_channel
    return decision
