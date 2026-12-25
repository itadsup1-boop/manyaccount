"""Prompt, kiểm định nhẹ và fallback chế độ Hook + phát video gốc."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from shared.core.content_normalizer import normalize_content
from shared.core.content_repair import PreparedContent
from shared.core.content_validator import (
    ContentValidationReport,
    ValidationIssue,
    detect_vague_filler_phrases,
    has_concrete_anchor,
)
from shared.core.prompt_builder import build_channel_instruction


SHORT_CAPTION_MAX_WORDS = 18
HOOK_MAX_WORDS = 22

_VIEW_COUNT_RE = re.compile(
    r"^\s*\d+(?:[.,]\d+)?\s*(?:k|m|b|nghìn|ngàn|triệu|tr|tỷ)?\s*(?:views?|lượt xem|lượt thích|likes?|reactions?|comments?|bình luận|shares?|lượt chia sẻ)?\s*$",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"(?:https?://\S+|www\.\S+)", re.IGNORECASE)
_HASHTAG_RE = re.compile(r"#[^\s#]+")
_SEE_MORE_RE = re.compile(
    r"(?:…|\.{2,}|\s)*(?:xem thêm|see more)\s*\.?\s*$",
    re.IGNORECASE,
)
_EMOTICON_RE = re.compile(r"(?:=\)+|:\)+|:\(+|:v\b|:-?\)+|:-?\(+|<3)", re.IGNORECASE)
# Xóa emoji/ký tự trang trí để TTS không đọc lỗi, vẫn giữ trọn chữ Việt có dấu và dấu câu cơ bản.
_ALLOWED_CHAR_RE = re.compile(
    r"[^0-9A-Za-zÀ-ỹĐđ\s,.;:!?%()'\"/\-+–—]"
)
_TRAILING_CONNECTORS = {
    "và", "nhưng", "thì", "mà", "của", "với", "để", "khi", "tại", "ở",
    "trong", "về", "cho", "từ", "là", "bị", "được", "đã", "đang", "sẽ",
    "hay", "hoặc", "nên", "vì", "do", "bởi", "như", "rằng", "nếu",
}
_SAFETY_REJECTION_TERMS = (
    "vi phạm chính sách",
    "khiêu dâm",
    "đồi trụy",
    "cờ bạc",
    "cá độ",
    "lừa đảo",
    "máu me",
    "bạo lực cực đoan",
    "bạo lực nặng",
    "phản động",
    "kích động thù hận",
    "18+",
    "vi phạm bản quyền nghiêm trọng",
    "illegal",
    "nsfw",
    "explicit sexual",
    "extreme violence",
    "gore",
    "scam",
    "gambling",
)
_LOW_DATA_REASON_TERMS = (
    "thiếu dữ kiện",
    "chưa đủ dữ kiện",
    "không đủ dữ kiện",
    "thiếu dữ liệu",
    "chưa đủ dữ liệu",
    "không đủ thông tin",
    "không cung cấp thông tin",
    "chưa xác minh",
    "chưa trích xuất được lời thoại",
    "chưa có bản bóc tách lời thoại",
    "không có lời thoại",
    "lỗi đọc video",
    "lỗi phiên xử lý",
    "lỗi xử lý",
    "quá ngắn",
    "bản tin dài",
    "50 đến 55",
    "50-55",
    "chưa giải mã được",
)


def _words(text: Any) -> list[str]:
    return re.findall(r"[0-9A-Za-zÀ-ỹĐđ]+", str(text or ""))


def clean_facebook_caption(raw_caption: Any) -> str:
    """Làm sạch tiêu đề/caption Facebook để dùng làm Hook hoặc truyền cho AI."""
    text = str(raw_caption or "").strip()
    if not text:
        return ""
    text = _URL_RE.sub(" ", text)
    text = _HASHTAG_RE.sub(" ", text)
    text = _EMOTICON_RE.sub(" ", text)
    text = _SEE_MORE_RE.sub("", text)
    text = _ALLOWED_CHAR_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.strip(" -–—•|:,.;\"'“”‘’")
    text = _SEE_MORE_RE.sub("", text).strip(" -–—•|:,.;\"'“”‘’")
    if not text or _VIEW_COUNT_RE.match(text):
        return ""

    # Nhiều bài Facebook bị lặp đôi nguyên câu khi ghép DOM/yt-dlp: "abc abc" -> "abc"
    tokens = text.split()
    if len(tokens) >= 4 and len(tokens) % 2 == 0:
        half = len(tokens) // 2
        left = [t.strip(",.;:!?\"'").lower() for t in tokens[:half]]
        right = [t.strip(",.;:!?\"'").lower() for t in tokens[half:]]
        if left == right:
            text = " ".join(tokens[:half]).strip(" -–—•|:,.;\"'")

    if len(_words(text)) < 2:
        return ""
    return text


def is_long_caption(caption: Any, *, max_short_words: int = SHORT_CAPTION_MAX_WORDS) -> bool:
    """Phân biệt tiêu đề ngắn gọn với tiêu đề/caption dài đầy đủ nội dung."""
    cleaned = clean_facebook_caption(caption)
    if not cleaned:
        return False
    word_count = len(_words(cleaned))
    if word_count > max_short_words:
        return True
    sentences = [
        part.strip()
        for part in re.split(r"[.!?…\n]+", cleaned)
        if len(_words(part)) >= 4
    ]
    return len(sentences) >= 2 and word_count >= 14


def condense_caption_to_hook(caption: Any, *, max_words: int = SHORT_CAPTION_MAX_WORDS) -> str:
    """Rút gọn caption dài thành 1 câu hook súc tích (dùng khi không gọi AI hoặc AI rỗng)."""
    cleaned = clean_facebook_caption(caption)
    if not cleaned:
        return ""
    if len(_words(cleaned)) <= max_words:
        return cleaned

    sentences = [
        part.strip(" ,.;:-–—")
        for part in re.split(r"[.!?…\n]+", cleaned)
        if len(_words(part)) >= 4
    ]
    # Ưu tiên câu có độ dài vừa tầm (7..max_words từ) mang nội dung đầy đủ nhất
    good_sentences = [
        sent for sent in sentences if 7 <= len(_words(sent)) <= max_words
    ]
    if good_sentences:
        # Nếu có nhiều câu đạt độ dài đẹp, ưu tiên câu giàu thông tin hơn (nhiều từ hơn)
        best = max(good_sentences, key=lambda s: len(_words(s)))
        return best.strip(" ,.;:-–—")

    # Nếu chưa có câu nào lọt khung, thử tách theo mệnh đề rồi ghép từ đầu
    clauses = [
        part.strip(" ,.;:-–—")
        for part in re.split(r"[,;:–—]+", cleaned)
        if len(_words(part)) >= 3
    ]
    built: list[str] = []
    built_words = 0
    for clause in clauses:
        cw = len(_words(clause))
        if built and built_words + cw > max_words:
            break
        if not built and cw > max_words:
            break
        built.append(clause)
        built_words += cw
    if built and built_words >= 5:
        return ", ".join(built).strip(" ,.;:-–—")

    words = cleaned.split()[:max_words]
    while len(words) > 4 and words[-1].strip(",.;:!?").lower() in _TRAILING_CONNECTORS:
        words.pop()
    return " ".join(words).strip(" ,.;:-–—")


def is_safety_rejection(ai_result: Mapping[str, Any] | None) -> bool:
    """Trả về True nếu AI từ chối vì vi phạm an toàn/chính sách nghiêm trọng (không được cứu)."""
    if not isinstance(ai_result, Mapping):
        return False
    risk_flags = ai_result.get("risk_flags") or []
    flags_text = (
        " ".join(str(x) for x in risk_flags)
        if isinstance(risk_flags, (list, tuple, set))
        else str(risk_flags)
    )
    reason_text = " ".join(
        str(ai_result.get(k) or "")
        for k in ("skip_reason", "topic_fit_reason")
    )
    combined = f"{flags_text} {reason_text}".lower()
    return any(term in combined for term in _SAFETY_REJECTION_TERMS)


def is_low_data_reason(reason: Any) -> bool:
    """Nhận diện lý do bị loại xuất phát từ việc thiếu dữ liệu/dữ kiện."""
    text = str(reason or "").strip().lower()
    if not text:
        return False
    return any(term in text for term in _LOW_DATA_REASON_TERMS)


def build_low_data_fallback_prompt_note() -> str:
    """Hướng dẫn bổ sung cho mode Full AI trên Facebook khi bài bị thiếu dữ liệu."""
    return (
        "QUY TẮC DỰ PHÒNG KHI BÀI THIẾU DỮ LIỆU (GHÉP HOOK + VIDEO GỐC):\n"
        "- Nếu video đủ dữ kiện (lời thoại Whisper, hình ảnh hoặc caption rõ ràng), "
        "hãy viết bản tin đầy đủ bình thường với should_make_video=true.\n"
        "- Nếu bài THIẾU DỮ LIỆU để viết bản tin dài 50-55 giây (ví dụ: clip ngắn, "
        "không có lời thoại, hoặc thiếu diễn biến chi tiết), bạn VẪN BẮT BUỘC điền "
        "trường `hook` và `title_tiktok` thật chuẩn để hệ thống chuyển sang chế độ "
        "Voice AI đọc Hook + phát video gốc:\n"
        "  + Nếu Caption/Tiêu đề bài viết gốc ngắn gọn (≤ 18 từ): giữ sát tiêu đề gốc "
        "thành câu `hook` tự nhiên.\n"
        "  + Nếu Caption/Tiêu đề bài viết gốc dài, đầy đủ nội dung (> 18 từ): hãy biến tấu "
        "lại thành ĐÚNG MỘT đoạn `hook` tiếng Việt súc tích, thu hút (7-18 từ) nêu bật ý chính."
    )


def build_hook_prompt(
    *,
    caption: str,
    channel_id: str,
    extra_content: str = "",
    repair_instruction: str = "",
    whisper_transcript: str = "",
) -> str:
    schema = {
        "schema_version": 1,
        "source_type": "facebook",
        "story_type": "explainer",
        "title_tiktok": "",
        "main_idea": "",
        "hook": "",
        "selected_hook": "",
        "should_make_video": True,
        "topic_fit": True,
        "topic_fit_reason": "",
        "skip_reason": "",
        "tone": "Trung tính",
        "music_mood": "neutral_news",
        "music_energy": 2,
        "is_sensitive": False,
        "quality_score": 7,
        "have_frame": False,
        "script_voice": "",
        "beats": [],
        "risk_flags": [],
    }
    cleaned_caption = clean_facebook_caption(caption) or str(caption or "").strip()
    operator_profiles = (extra_content,) if extra_content else ()
    sections = [
        "CHẾ ĐỘ HOOK RỒI GIỮ ÂM THANH VIDEO GỐC — ƯU TIÊN CAO",
        build_channel_instruction(
            channel_id,
            source_type="facebook",
            operator_profiles=operator_profiles,
        ),
        (
            "Xem video, lời thoại (nếu có) và caption để tạo ĐÚNG MỘT câu `hook` tiếng Việt tự nhiên (9-18 từ) cho Voice AI đọc mở đầu:\n"
            "- QUY TẮC B04 CỐT LÕI (CHỐNG VIẾT VÔ NGHĨA): Phải nêu thẳng CHỦ THỂ + SỰ VIỆC/CẢNH TƯỢNG CỤ THỂ + ĐỊA ĐIỂM/CON SỐ (nếu có) ngay trong câu hook để người xem hiểu ngay vì sao đáng xem.\n"
            "  + Cấm tuyệt đối câu mơ hồ rỗng nghĩa không nói rõ chuyện gì: 'Khoảnh khắc đáng chú ý...', 'Diễn biến bất ngờ...', 'Đang gây xôn xao mạng xã hội...', 'Khiến ai xem cũng phải ngỡ ngàng...'.\n"
            "  + Ví dụ: thay 'Khoảnh khắc đáng chú ý đang gây xôn xao' bằng 'Mây vàng phủ kín đỉnh núi lúc hoàng hôn ngay giữa thành phố Lai Châu'.\n"
            "- Viết câu `hook` súc tích, thu hút, KHÔNG chép y hệt `title_tiktok` và TUYỆT ĐỐI KHÔNG bịa thêm dữ kiện ngoài caption/lời thoại/video.\n"
            "- Áp dụng ưu tiên các bài học hiệu suất & mẫu Hook thắng/flop mà Hermes tự học bên dưới (nếu có) để quyết định góc mở và cách dẫn.\n"
            "- LẰN RANH ĐỎ AN TOÀN BẮT BUỘC:\n"
            "  + CHÍNH TRỊ & NHÀ NƯỚC: TUYỆT ĐỐI KHÔNG nhắc đến, không ám chỉ, không tạo hiểu lầm hay kích động tranh cãi liên quan tới chính trị, Đảng, Nhà nước, lãnh đạo, cơ quan công quyền.\n"
            "  + TIN BUỒN (tai nạn thương vong, tang lễ, mất mát, thiên tai chết người, bệnh hiểm nghèo): bắt buộc viết NGHIÊM TÚC, CHUẨN XÁC, TRANG TRỌNG và tôn trọng nạn nhân.\n"
            "- Giọng TTS chỉ đọc câu này ở đầu video; phần sau giữ nguyên video và âm thanh gốc nên `script_voice` và `beats` bắt buộc "
            "để trống, `have_frame` bắt buộc false.\n"
            "- Nếu nội dung SAI CHỦ ĐỀ định vị kênh hoặc vi phạm an toàn/chính sách nghiêm trọng, BẮT BUỘC đặt `topic_fit=false` và `should_make_video=false` "
            "(TUYỆT ĐỐI không ép `topic_fit=true` để kéo sang kênh khác chủ đề). Chỉ bỏ qua thiếu dữ kiện khi nội dung thực sự đúng chủ đề kênh."
        ),
        f"CAPTION / TIÊU ĐỀ BÀI VIẾT\n{cleaned_caption}",
    ]
    if whisper_transcript and whisper_transcript.strip():
        sections.append(
            f"LỜI THOẠI BÓC TÁCH TỪ VIDEO (WHISPER)\n{whisper_transcript.strip()}"
        )
    try:
        from shared.core.channel_learning import load_prompt_learning_bundle

        bundle = load_prompt_learning_bundle(channel_id)
        learning_lines: list[str] = [f"- {lesson}" for lesson in (bundle.get("prompt_lessons") or [])[:4]]
        winners = bundle.get("winning_hooks") or []
        if winners:
            learning_lines.append(
                "🔥 MẪU HOOK THẮNG THẬT CỦA KÊNH (học nhịp & góc mở, không chép dữ kiện): "
                + " | ".join(f'"{h}"' for h in winners[:3])
            )
        flops = bundle.get("losing_examples") or []
        if flops:
            learning_lines.append(
                "❄️ MẪU HOOK FLOP CẦN NÉ TUYỆT ĐỐI: "
                + " | ".join(f'"{h}"' for h in flops[:3])
            )
        if learning_lines:
            sections.append(
                "BÀI HỌC HIỆU SUẤT KÊNH (ƯU TIÊN ÁP DỤNG ĐỂ VIẾT HOOK TRANH LUẬN KÉO VIEW/LIKE/CMT, KHÔNG BỊA DỮ KIỆN)\n"
                + "\n".join(learning_lines)
            )
    except Exception:
        pass
    if repair_instruction.strip():
        sections.append(f"YÊU CẦU SỬA\n{repair_instruction.strip()}")
    sections.append(
        "Chỉ trả JSON thuần đúng cấu trúc sau:\n"
        + json.dumps(schema, ensure_ascii=False, indent=2)
    )
    sections.append("chỉ được trả về text json")
    return "\n\n".join(section for section in sections if section)


def _fallback_hook(caption: str, maximum_words: int = SHORT_CAPTION_MAX_WORDS) -> str:
    return condense_caption_to_hook(caption, max_words=maximum_words)


def prepare_hook_content(
    raw_content: Mapping[str, Any] | None,
    *,
    caption: str,
    channel_id: str,
    source_url: str,
) -> PreparedContent:
    raw = dict(raw_content or {})
    hook = clean_facebook_caption(
        raw.get("selected_hook") or raw.get("hook") or ""
    )
    if not hook:
        hook = _fallback_hook(caption)
    if len(_words(hook)) > HOOK_MAX_WORDS:
        hook = condense_caption_to_hook(hook, max_words=SHORT_CAPTION_MAX_WORDS)
    title_tiktok = clean_facebook_caption(raw.get("title_tiktok") or "") or hook
    raw.update(
        {
            "hook": hook,
            "selected_hook": hook,
            "title_tiktok": title_tiktok,
            "script_voice": "",
            "beats": [],
            "have_frame": False,
        }
    )
    content = normalize_content(
        raw,
        source_type="facebook",
        channel_id=channel_id,
        source_url=source_url,
    )
    # normalize_content có thể giữ beats từ alias cũ; Mode này tuyệt đối không
    # tạo full script/beat để phản hồi AI ngắn và không sinh TTS body.
    content["script_voice"] = ""
    content["beats"] = []
    content["have_frame"] = False

    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    final_hook = str(content.get("selected_hook") or content.get("hook") or "").strip()
    hook_words = _words(final_hook)
    if len(hook_words) < 2:
        errors.append(
            ValidationIssue("HOOK_EMPTY", "Không tạo được hook từ video/caption.", "hook", "error")
        )
    elif not 7 <= len(hook_words) <= 18:
        warnings.append(
            ValidationIssue(
                "HOOK_OUTSIDE_TARGET",
                "Hook ngoài khung 7-18 từ nhưng vẫn hợp lệ cho chế độ đọc title/hook.",
                "hook",
                "warning",
            )
        )
    vague_hook_hits = detect_vague_filler_phrases(final_hook)
    if vague_hook_hits:
        if not has_concrete_anchor(final_hook):
            errors.append(
                ValidationIssue(
                    "HOOK_VAGUE_CLICKBAIT",
                    (
                        f"Hook chỉ chứa cụm mơ hồ vô nghĩa ({vague_hook_hits[:2]}) và không có "
                        "địa điểm/chủ thể/sự kiện cụ thể; hãy nêu thẳng chuyện gì xảy ra ở đâu."
                    ),
                    "hook",
                    "error",
                )
            )
        else:
            warnings.append(
                ValidationIssue(
                    "HOOK_CONTAINS_CLICHE",
                    f"Hook vẫn còn cụm sáo rỗng ({vague_hook_hits[:2]}); nên cắt gọn để giữ chi tiết cụ thể.",
                    "hook",
                    "warning",
                )
            )
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

    hook_scope = evaluate_domestic_life_scope(
        title=str(content.get("title_tiktok") or ""),
        hook=final_hook,
        description=caption,
        url=source_url,
        source_type="facebook",
        stage="pre_render",
    )
    if hook_scope.decision == "REJECT":
        errors.append(
            ValidationIssue(
                "DOMESTIC_SCOPE_REJECTED",
                hook_scope.reason,
                "hook",
                "error",
            )
        )
    if not str(content.get("title_tiktok") or "").strip():
        errors.append(
            ValidationIssue("TITLE_EMPTY", "Thiếu title_tiktok.", "title_tiktok", "error")
        )

    score = max(0, 100 - len(errors) * 35 - len(warnings) * 5)
    report = ContentValidationReport(
        passed=not errors,
        content_score=score,
        errors=errors,
        warnings=warnings,
        score_breakdown={
            "hook": 35 if not errors else 0,
            "evidence": 20,
            "structure": 20,
            "clarity": 15,
            "safety": 5,
            "brand_fit": 5,
        },
    )
    content["content_score"] = report.content_score
    content["content_validation"] = report.to_dict()
    content["content_validation_repaired"] = False
    content["content_repair_attempts"] = 0
    return PreparedContent(content=content, report=report)


def build_low_data_hook_fallback(
    raw_content: Mapping[str, Any] | None,
    *,
    caption: str,
    channel_id: str,
    source_url: str,
    rewrite_hook_callback: Callable[[str], Mapping[str, Any] | None] | None = None,
) -> tuple[PreparedContent, str] | None:
    """Chuyển bài thiếu dữ liệu sang chế độ Voice AI đọc Title/Hook + ghép video gốc.

    Quy tắc:
    1. Nếu AI từ chối vì vi phạm an toàn/chính sách nghiêm trọng -> không cứu (trả None).
    2. Nếu caption/title bài viết DÀI, đầy đủ nội dung (> 18 từ hoặc nhiều câu):
       - Ưu tiên dùng hook gọn mà AI đã biến tấu sẵn trong lần phân tích đầu.
       - Nếu AI chưa trả hook/title, gọi rewrite_hook_callback (text-only) để biến tấu thành 1 đoạn hook.
       - Nếu vẫn không có, tự rút gọn thông minh bằng condense_caption_to_hook.
    3. Nếu caption/title bài viết NGẮN GỌN (2..18 từ):
       - Lấy trực tiếp chính title bài viết đó cho Voice AI đọc làm Hook.
    4. Nếu caption gốc rỗng/chỉ là số lượt xem (VD: '10K'):
       - Lấy hook hoặc title mà AI đã tóm tắt từ hình ảnh video (nếu có); ngược lại trả None.
    """
    raw = dict(raw_content or {})
    if is_safety_rejection(raw):
        return None
    # A02: Never rescue an explicit off-topic rejection by switching into hook_then_original mode
    if raw.get("topic_fit") is False or str(raw.get("topic_fit", "")).strip().lower() == "false":
        return None

    clean_cap = clean_facebook_caption(caption)
    ai_hook = clean_facebook_caption(raw.get("selected_hook") or raw.get("hook") or "")
    ai_title = clean_facebook_caption(raw.get("title_tiktok") or "")

    chosen_hook = ""
    chosen_title = ""
    strategy = ""

    if clean_cap and is_long_caption(clean_cap):
        # Title bài viết dài đầy đủ nội dung -> biến tấu thành 1 đoạn hook
        if ai_hook and 4 <= len(_words(ai_hook)) <= HOOK_MAX_WORDS and ai_hook.lower() != clean_cap.lower():
            chosen_hook = ai_hook
            chosen_title = ai_title or ai_hook
            strategy = "long_caption_ai_hook"
        elif ai_title and 4 <= len(_words(ai_title)) <= HOOK_MAX_WORDS and ai_title.lower() != clean_cap.lower():
            chosen_hook = ai_title
            chosen_title = ai_title
            strategy = "long_caption_ai_title"
        else:
            if rewrite_hook_callback is not None:
                try:
                    rewritten = rewrite_hook_callback(clean_cap)
                except Exception:
                    rewritten = None
                if isinstance(rewritten, Mapping) and not is_safety_rejection(rewritten):
                    rw_hook = clean_facebook_caption(
                        rewritten.get("selected_hook") or rewritten.get("hook") or ""
                    )
                    rw_title = clean_facebook_caption(rewritten.get("title_tiktok") or "")
                    if rw_hook and len(_words(rw_hook)) >= 3:
                        chosen_hook = rw_hook
                        chosen_title = rw_title or rw_hook
                        strategy = "long_caption_rewritten_by_ai"
                    elif rw_title and len(_words(rw_title)) >= 3:
                        chosen_hook = rw_title
                        chosen_title = rw_title
                        strategy = "long_caption_rewritten_by_ai"
            if not chosen_hook:
                chosen_hook = condense_caption_to_hook(clean_cap, max_words=SHORT_CAPTION_MAX_WORDS)
                chosen_title = chosen_hook
                strategy = "long_caption_condensed"
    elif clean_cap:
        # Bài thiếu dữ liệu với title ngắn -> lấy luôn title bài đó cho Voice AI đọc làm hook
        chosen_hook = clean_cap
        chosen_title = ai_title or clean_cap
        strategy = "short_caption_direct"
    else:
        # Caption gốc rỗng / chỉ là view count -> tận dụng hook/title AI đọc được từ video
        if ai_hook:
            chosen_hook = ai_hook
            chosen_title = ai_title or ai_hook
            strategy = "no_caption_ai_hook"
        elif ai_title:
            chosen_hook = ai_title
            chosen_title = ai_title
            strategy = "no_caption_ai_title"
        else:
            return None

    if len(_words(chosen_hook)) > HOOK_MAX_WORDS:
        chosen_hook = condense_caption_to_hook(chosen_hook, max_words=SHORT_CAPTION_MAX_WORDS)
    if len(_words(chosen_hook)) < 2:
        return None

    fallback_raw = dict(raw)
    fallback_raw.update(
        {
            "hook": chosen_hook,
            "selected_hook": chosen_hook,
            "title_tiktok": chosen_title or chosen_hook,
            "should_make_video": True,
            "topic_fit": True,
            "skip_reason": "",
            "topic_fit_reason": "",
            "script_voice": "",
            "beats": [],
            "have_frame": False,
            "quality_score": max(int(fallback_raw.get("quality_score") or 0), 7),
            "fallback_hook_mode": strategy,
        }
    )
    prepared = prepare_hook_content(
        fallback_raw,
        caption=clean_cap or chosen_hook,
        channel_id=channel_id,
        source_url=source_url,
    )
    if not prepared.report.passed:
        return None
    prepared.content["should_make_video"] = True
    prepared.content["topic_fit"] = True
    prepared.content["fallback_hook_mode"] = strategy
    return prepared, strategy


_ORIGINAL_SOURCE_QA_NON_BLOCKING = frozenset(
    {
        "LONG_SILENCE_DETECTED",
        "LOUDNESS_OUT_OF_RANGE",
        "LOUDNESS_UNMEASURABLE",
    }
)


def filter_qa_blocking_errors(
    blocking_errors: Any,
    *,
    preserve_original_audio: bool = False,
    source_static_verified: bool = False,
) -> tuple[list[str], list[str]]:
    """Tách lỗi VideoQA thực sự chặn/chuyển duyệt khỏi cảnh báo nguồn gốc hợp lệ (A04).

    - KHÔNG tự động bỏ qua WATERMARK_DETECTED (phải chặn/chuyển duyệt REVIEW).
    - KHÔNG tự động bỏ qua FREEZE_FRAME_DETECTED trừ khi đã đối chiếu khung nguồn
      xác nhận chính nguồn là cảnh tĩnh hợp lệ (`source_static_verified=True`).
    - Với chế độ giữ âm thanh gốc, chỉ miễn các lỗi im lặng / loudness thuộc âm thanh gốc.
    """
    ignored: set[str] = set()
    if preserve_original_audio:
        ignored.update(_ORIGINAL_SOURCE_QA_NON_BLOCKING)
    if source_static_verified:
        ignored.add("FREEZE_FRAME_DETECTED")
    real_blocking: list[str] = []
    downgraded: list[str] = []
    for err in blocking_errors or ():
        code = str(err or "").strip()
        if not code:
            continue
        if code in ignored:
            downgraded.append(code)
        else:
            real_blocking.append(code)
    return real_blocking, downgraded
