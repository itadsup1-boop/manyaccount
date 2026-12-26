"""Two-Stage Editorial Writer (Bước 2 — Biên tập viên chuyên biệt qua Gemini Text API).

Kiến trúc tách 2 vai trò:
- Bước 1 (Analyst — ChatGPT Web / Gemini): Xem video/bài báo + Whisper, quyết định
  `should_make_video`, `have_frame`, `detected_competitor_frame_end_sec`, `beats`,
  `tone`, `music_mood`, `fact_sheet`, `image_prompts`, và tạo bản nháp dữ kiện gốc.
- Bước 2 (Editorial Writer — module này): Nhận kho dữ kiện gốc + bản nháp Bước 1 +
  Playbook tự học + Few-Shot Winning/Flop Hooks của đúng kênh, chỉ tập trung 100%
  vào việc viết lại `title_tiktok`, `hook_variants`, `selected_hook`, `script_voice`,
  `main_angle`, `audience_payoff` thật sắc bén, giàu nhịp điệu, chống tả cảnh nhạt
  và chống liệt kê niên biểu Wikipedia.

An toàn dữ kiện (4 chốt bảo vệ):
1. 100% tiếng Việt có dấu chuẩn (`is_vietnamese_accented_valid`).
2. Zero Invented Numbers: mọi số liệu trong bản nâng cấp phải tồn tại trong Fact Base.
3. Chống tả cảnh nhạt, chống liệt kê >= 4 mốc năm, chống lặp hook & CTA sáo rỗng.
4. So sánh `validate_content` Trước vs Sau — chỉ chấp nhận khi không tăng lỗi validation;
   mọi lỗi API/mạng đều fallback giữ nguyên bản Bước 1 an toàn tuyệt đối.
"""

from __future__ import annotations

import json
import os
import re
from copy import deepcopy
from typing import Any, Callable, Mapping

from shared.core.channel_learning import load_prompt_learning_bundle
from shared.core.content_validator import (
    FLAT_DESCRIPTIVE_HOOK_MARKERS,
    GENERIC_CTAS,
    GENERIC_HOOK_PREFIXES,
    detect_vague_filler_phrases,
    validate_content,
)
from shared.core.prompt_builder import get_content_profile
from shared.core.self_learning_critic import call_gemini_text_json
from shared.core.vietnamese_accent import is_vietnamese_accented_valid


_SMALL_SAFE_NUMBERS = {"0", "1", "2", "3", "4", "5"}


def two_stage_editorial_enabled() -> bool:
    # Mặc định tắt Bước 2 Gemini để giữ nguyên kịch bản ChatGPT Bước 1 (đã bơm đủ RAG/Playbook/A/B)
    # và dành quota GEMINI_API_KEY cho Vision Filter + Hermes Critic/Harvester.
    flag = str(os.environ.get("TWO_STAGE_EDITORIAL", "off")).strip().lower()
    return flag in {"1", "true", "on", "yes"}


def _compact(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _words(text: Any) -> list[str]:
    return [w for w in re.findall(r"[0-9a-zA-ZÀ-ỹ]+", _compact(text).lower()) if w]


def _extract_significant_numbers(text: str) -> set[str]:
    """Trích các con số đáng kể (chuẩn hóa dấu phẩy/chấm) để kiểm tra chống bịa số liệu."""
    found: set[str] = set()
    for raw in re.findall(r"(?<![\w])\d[\d.,]*", str(text or "")):
        norm = raw.replace(",", ".").strip(".")
        # Bỏ phân tách hàng nghìn kiểu 10.000 -> 10000 để so khớp linh hoạt hơn
        plain = re.sub(r"\.(?=\d{3}(?:\D|$))", "", norm)
        if not plain or plain in _SMALL_SAFE_NUMBERS:
            continue
        found.add(plain)
        found.add(norm)
    return found


def _has_invented_numbers(rewritten_text: str, fact_base: str) -> list[str]:
    """Trả về danh sách con số xuất hiện trong bản viết lại nhưng KHÔNG hề có trong Fact Base."""
    base_nums = _extract_significant_numbers(fact_base)
    base_digits_only = {re.sub(r"[^0-9]", "", n) for n in base_nums if re.sub(r"[^0-9]", "", n)}
    invented: list[str] = []
    for raw in re.findall(r"(?<![\w])\d[\d.,]*", str(rewritten_text or "")):
        norm = raw.replace(",", ".").strip(".")
        plain = re.sub(r"\.(?=\d{3}(?:\D|$))", "", norm)
        if not plain or plain in _SMALL_SAFE_NUMBERS:
            continue
        digits = re.sub(r"[^0-9]", "", plain)
        if plain not in base_nums and norm not in base_nums and digits not in base_digits_only:
            invented.append(raw)
    return list(dict.fromkeys(invented))


def _load_active_directive_safe(channel_id: str) -> str:
    try:
        from shared.core.prompt_audit_optimizer import load_active_prompt_directive

        return str(load_active_prompt_directive(channel_id) or "").strip()
    except Exception:
        return ""


def build_editorial_polish_prompt(
    *,
    channel_id: str,
    source_type: str,
    draft_result: Mapping[str, Any],
    caption: str = "",
    whisper_transcript: str = "",
    article_content: str = "",
    edit_mode: str = "",
) -> tuple[str, bool]:
    """Xây dựng prompt ngắn gọn cho Biên tập viên Bước 2.

    Returns `(prompt_text, is_hook_only_mode)`.
    """
    draft_script = _compact(draft_result.get("script_voice"))
    is_hook_only = (
        not draft_script
        or str(edit_mode or "").strip().lower() in {"hook_then_original", "title_only"}
    )

    profile = get_content_profile(channel_id)
    bundle = load_prompt_learning_bundle(channel_id)
    active_directive = _load_active_directive_safe(channel_id)

    channel_block_lines = [
        f"- Kênh: {profile.get('channel_name') or channel_id}",
        f"- Chủ đề: {profile.get('topic') or 'Tin tức tổng hợp'}",
        f"- Khán giả: {profile.get('audience') or 'Người xem TikTok Việt Nam'}",
        f"- Giọng văn: {profile.get('tone_style') or 'Nhanh, sắc, trực diện'}",
        f"- Kiểu hook: {profile.get('hook_style') or 'Đi thẳng vào sự kiện/xung đột trong 2 giây đầu'}",
    ]

    learning_lines: list[str] = []
    for item in bundle.get("prompt_lessons") or []:
        learning_lines.append(f"- {item}")
    if bundle.get("winning_hooks"):
        learning_lines.append(
            "🔥 MẪU HOOK THẮNG THẬT (học nhịp & góc mở, không chép dữ kiện): "
            + " | ".join(f'"{h}"' for h in bundle["winning_hooks"][:3])
        )
    if bundle.get("losing_examples"):
        learning_lines.append(
            "❄️ MẪU HOOK FLOP CẦN NÉ TUYỆT ĐỐI: "
            + " | ".join(f'"{h}"' for h in bundle["losing_examples"][:3])
        )
    if active_directive:
        learning_lines.append(f"🎯 CHỈ ĐẠO TỐI ƯU: {active_directive}")

    learning_block = (
        "\nBÀI HỌC TỰ HỌC CỦA KÊNH (ƯU TIÊN CAO NHẤT):\n" + "\n".join(learning_lines) + "\n"
        if learning_lines
        else ""
    )

    rag_block = ""
    if str(os.environ.get("KNOWLEDGE_VAULT_ENABLED", "on")).strip().lower() not in {"0", "false", "off", "no"}:
        try:
            from shared.core.knowledge_vault import format_rag_knowledge_block

            rag_query = " ".join(
                part
                for part in (
                    _compact(draft_result.get("title_tiktok")),
                    _compact(draft_result.get("selected_hook") or draft_result.get("hook")),
                    _compact(caption)[:240],
                    _compact(article_content)[:300],
                    draft_script[:300],
                )
                if part
            )
            rag_text = format_rag_knowledge_block(channel_id, query_text=rag_query, top_k=5)
            if rag_text:
                rag_block = f"\nKHO TRI THỨC NGỮ CẢNH TÍCH LŨY (RAG):\n{rag_text}\n"
        except Exception:
            rag_block = ""

    fact_parts: list[str] = []
    if _compact(caption):
        fact_parts.append(f"- Caption / Tiêu đề gốc: {_compact(caption)[:600]}")
    if _compact(whisper_transcript):
        fact_parts.append(f"- Lời thoại gốc (Whisper): {_compact(whisper_transcript)[:1800]}")
    if _compact(article_content):
        fact_parts.append(f"- Nội dung bài báo gốc: {_compact(article_content)[:2200]}")

    draft_summary = {
        "title_tiktok": _compact(draft_result.get("title_tiktok")),
        "main_idea": _compact(draft_result.get("main_idea")),
        "main_angle": _compact(draft_result.get("main_angle")),
        "selected_hook": _compact(draft_result.get("selected_hook") or draft_result.get("hook")),
        "script_voice": draft_script,
        "audience_payoff": _compact(draft_result.get("audience_payoff")),
    }

    if is_hook_only:
        task_rules = (
            "CHẾ ĐỘ: CHỈ NÂNG CẤP HOOK & TIÊU ĐỀ (giữ nguyên `script_voice`: \"\").\n"
            "- Viết 3 phương án `hook_variants` hoàn toàn khác góc (`result`, `conflict`, `impact`), mỗi câu 10-15 từ, sắc bén, mở thẳng vào sự kiện/nghịch lý/tác động.\n"
            "- Chọn câu đắt nhất làm `selected_hook` (và `hook` giống hệt `selected_hook`).\n"
            "- Viết `title_tiktok` ngắn gọn (8-16 từ), gợi tò mò tự nhiên, không giật tít sai sự thật.\n"
        )
        schema = {
            "title_tiktok": "",
            "main_angle": "",
            "audience_payoff": "",
            "hook_variants": [
                {"text": "", "hook_type": "result", "promise": "", "score": 9},
                {"text": "", "hook_type": "conflict", "promise": "", "score": 8},
                {"text": "", "hook_type": "impact", "promise": "", "score": 8},
            ],
            "selected_hook": "",
            "selected_hook_reason": "",
        }
    else:
        task_rules = (
            "CHẾ ĐỘ: NÂNG CẤP TOÀN BỘ HOOK + KỊCH BẢN VOICE (50-55 giây).\n"
            "- `hook_variants`: 3 góc hoàn toàn khác nhau (`result`, `conflict`, `impact`), mỗi câu 10-16 từ.\n"
            "- `selected_hook`: chọn câu sắc nhất trong 3 phương án; CẤM mở đầu tả cảnh bề mặt (*'Màn sương mờ...'*, *'Người mặc áo...'*, *'Khoảnh khắc...'*, *'Mới đây...'*, *'Có những...'*).\n"
            "- `script_voice`: nối tiếp ngay sau `selected_hook` (KHÔNG lặp lại hook), **BẮT BUỘC gói gọn trong 125-145 từ (tuyệt đối KHÔNG vượt quá 155 từ)**, chia 7-9 câu ngắn gọn giàu nhịp điệu.\n"
            "- Mạch kể chuyện: mở thẳng vào cao trào/sự kiện hiện tại → rút ra 1-2 bước ngoặt đắt giá nhất (**TUYỆT ĐỐI chỉ được nhắc tối đa 2 mốc 'năm xxxx' trong toàn bộ `script_voice`**, xóa sạch kiểu liệt kê niên biểu!) → tác động trực diện → 1 câu chốt có dư âm (CẤM CTA sáo rỗng *'Theo bạn thì sao?'*).\n"
            "- CẤM tường thuật camera (*'video cho thấy'*, *'máy quay'*, *'góc quay'*).\n"
        )
        schema = {
            "title_tiktok": "",
            "main_angle": "",
            "audience_payoff": "",
            "hook_variants": [
                {"text": "", "hook_type": "result", "promise": "", "score": 9},
                {"text": "", "hook_type": "conflict", "promise": "", "score": 8},
                {"text": "", "hook_type": "impact", "promise": "", "score": 8},
            ],
            "selected_hook": "",
            "selected_hook_reason": "",
            "script_voice": "",
        }

    prompt = (
        "Bạn là Biên tập viên Trưởng chuyên viết lại (Editorial Polish) kịch bản tin ngắn TikTok/Reels đạt triệu view.\n"
        "Bạn KHÔNG cần lo kỹ thuật dựng video hay 35 trường JSON — hãy dồn 100% tập trung vào việc biến bản nháp dưới đây "
        "thành một bản tin **sắc bén, giàu nhịp điệu, gây tò mò mạnh nhưng tuyệt đối trung thực 100% dữ kiện gốc**.\n\n"
        "HỒ SƠ KÊNH ĐÍCH:\n"
        + "\n".join(channel_block_lines)
        + "\n"
        + learning_block
        + rag_block
        + "\nQUY TẮC BẮT BUỘC:\n"
        + task_rules
        + "- **100% tiếng Việt có dấu chuẩn**, không viết tắt (`không` thay vì `ko`, `thành phố Hồ Chí Minh` thay vì `TPHCM`), không emoji.\n"
        + "- **CHỈ HỌC PATTERN, VIẾT LẠI HOÀN TOÀN TỪ BÀI NGUỒN (P3 #17):** áp dụng cấu trúc hook và nhịp kể từ bài học, tuyệt đối không sao chép lời thoại hay caption đối thủ, và viết lại hoàn toàn bằng văn nói tự nhiên thay vì copy nguyên đoạn văn bài báo.\n"
        + "- **TUYỆT ĐỐI KHÔNG BỊA SỐ LIỆU HAY TÌNH TIẾT:** mọi tên riêng, con số, mốc thời gian chỉ được lấy từ KHO DỮ KIỆN GỐC & BẢN NHÁP bên dưới.\n\n"
        + "KHO DỮ KIỆN GỐC (CHỈ ĐƯỢC BÁM VÀO ĐÂY):\n"
        + ("\n".join(fact_parts) if fact_parts else "- (Dùng dữ kiện trong bản nháp Bước 1)")
        + "\n\nBẢN NHÁP BƯỚC 1 CẦN NÂNG CẤP:\n"
        + json.dumps(draft_summary, ensure_ascii=False, indent=2)
        + "\n\nChỉ trả về DUY NHẤT JSON thuần đúng cấu trúc:\n"
        + json.dumps(schema, ensure_ascii=False, indent=2)
    )
    return prompt, is_hook_only


def _merge_polished_fields(
    draft_result: Mapping[str, Any],
    polished: Mapping[str, Any],
    *,
    is_hook_only: bool,
) -> dict[str, Any]:
    """Trộn sạch các trường biên tập Bước 2 vào bản sao của `draft_result`, giữ nguyên 100% field kỹ thuật."""
    merged = deepcopy(dict(draft_result))
    new_title = _compact(polished.get("title_tiktok"))
    new_hook = _compact(polished.get("selected_hook") or polished.get("hook"))
    new_reason = _compact(polished.get("selected_hook_reason"))
    new_angle = _compact(polished.get("main_angle"))
    new_payoff = _compact(polished.get("audience_payoff"))
    new_script = _compact(polished.get("script_voice"))

    if new_title:
        merged["title_tiktok"] = new_title
    if new_angle:
        merged["main_angle"] = new_angle
    if new_payoff:
        merged["audience_payoff"] = new_payoff
    if new_reason:
        merged["selected_hook_reason"] = new_reason

    raw_variants = polished.get("hook_variants")
    if isinstance(raw_variants, list) and len(raw_variants) >= 3:
        clean_variants: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_variants[:3]):
            if not isinstance(item, Mapping):
                continue
            txt = _compact(item.get("text"))
            if not txt:
                continue
            htype = _compact(item.get("hook_type") or ("result", "conflict", "impact")[idx]).lower()
            clean_variants.append(
                {
                    "text": txt,
                    "hook_type": htype,
                    "promise": _compact(item.get("promise") or new_payoff or "Làm rõ diễn biến chính"),
                    "score": int(item.get("score") or 8),
                }
            )
        if len(clean_variants) == 3:
            if new_hook and not any(v["text"].lower() == new_hook.lower() for v in clean_variants):
                clean_variants[0]["text"] = new_hook
            merged["hook_variants"] = clean_variants

    if new_hook:
        merged["selected_hook"] = new_hook
        merged["hook"] = new_hook
        beats = merged.get("beats")
        if isinstance(beats, list) and beats and isinstance(beats[0], dict):
            beats[0]["voice_over"] = new_hook

    if not is_hook_only and new_script:
        merged["script_voice"] = new_script
    elif is_hook_only:
        merged["script_voice"] = ""

    return merged


_CAMERA_NARRATION_MARKERS = (
    "video cho thấy",
    "đoạn video cho thấy",
    "clip cho thấy",
    "trong clip",
    "máy quay",
    "góc quay",
    "ống kính ghi lại",
)
_SPECULATION_MARKERS = (
    "nghe đồn",
    "chưa rõ thực hư",
    "chắc chắn 100%",
    "đồn đoán chưa kiểm chứng",
)
_VIEWER_VALUE_SIGNALS = (
    "người dân",
    "người dùng",
    "khách hàng",
    "hành khách",
    "tài xế",
    "nhà đầu tư",
    "người mua",
    "túi tiền",
    "chi phí",
    "giá ",
    "thời gian",
    "quyền lợi",
    "an toàn",
    "cảnh báo",
    "lưu ý",
    "bài học",
    "tác động",
    "thay đổi",
    "rủi ro",
    "cơ hội",
    "tiết kiệm",
    "di chuyển",
    "cần biết",
    "hưởng lợi",
    "ảnh hưởng",
)
_CONFLICT_OR_CONCRETE_SIGNALS = (
    "nhưng",
    "tuy nhiên",
    "bất ngờ",
    "trái ngược",
    "mất ",
    "tăng ",
    "giảm ",
    "vượt ",
    "phạt ",
    "cấm ",
    "thay đổi",
    "lần đầu",
    "kỷ lục",
    "nguy cơ",
    "tranh cãi",
    "?",
)
_RUBRIC_MAX_SCORES: dict[str, int] = {
    "fact_accuracy": 15,
    "angle_sharpness": 15,
    "hook_specificity": 15,
    "narrative_arc": 15,
    "viewer_value": 15,
    "prose_craft": 15,
    "originality": 10,
}


def evaluate_editorial_rubric(
    content: Mapping[str, Any],
    *,
    fact_base: str = "",
    source_text: str = "",
    is_hook_only: bool = False,
) -> dict[str, Any]:
    """Tầng 1 (Editorial Quality Rubric) — Chấm điểm chất lượng biên tập 7 tiêu chí (0-100)
    trước khi xuất JSON/dựng video:
    1. fact_accuracy (0-15): trung thực dữ kiện, không bịa số liệu
    2. angle_sharpness (0-15): góc khai thác sắc bén, đủ phương án hook khác góc
    3. hook_specificity (0-15): hook cụ thể, tránh tả cảnh nhạt/chung chung
    4. narrative_arc (0-15): diễn biến mạch lạc, không liệt kê niên biểu khô cứng
    5. viewer_value (0-15): ích lợi rõ ràng cho người xem
    6. prose_craft (0-15): câu chữ tự nhiên, tiếng Việt chuẩn dấu, không CTA sáo
    7. originality (0-10): viết mới sáng tạo, không chép nguyên văn nguồn
    """
    title = _compact(content.get("title_tiktok"))
    hook = _compact(content.get("selected_hook") or content.get("hook"))
    script = _compact(content.get("script_voice"))
    main_angle = _compact(content.get("main_angle"))
    payoff = _compact(content.get("audience_payoff"))
    hook_variants = content.get("hook_variants") if isinstance(content.get("hook_variants"), list) else []

    hook_low = hook.lower()
    script_low = script.lower()
    surface = f"{title}\n{hook}\n{script}".strip()
    surface_low = surface.lower()

    # 1. Fact accuracy (0-15)
    fact_score = 15
    if fact_base.strip():
        invented = _has_invented_numbers(surface, fact_base)
        if invented:
            fact_score -= min(12, 6 * len(invented))
    if any(m in surface_low for m in _SPECULATION_MARKERS):
        fact_score -= 5
    fact_score = max(0, fact_score)

    # 2. Angle sharpness (0-15)
    angle_score = 0
    if len(_words(main_angle)) >= 4 and main_angle.lower() != title.lower():
        angle_score += 8
    elif main_angle:
        angle_score += 4
    variant_types = {
        _compact(v.get("hook_type")).lower()
        for v in hook_variants
        if isinstance(v, Mapping) and _compact(v.get("text"))
    }
    if len(variant_types) >= 3:
        angle_score += 7
    elif len(variant_types) == 2:
        angle_score += 4
    elif hook:
        angle_score += 2

    # 3. Hook specificity (0-15)
    hook_score = 0
    hook_words = _words(hook)
    if 8 <= len(hook_words) <= 16:
        hook_score += 5
    elif 6 <= len(hook_words) <= 20:
        hook_score += 3
    has_generic = any(hook_low.startswith(p) for p in GENERIC_HOOK_PREFIXES)
    has_flat = any(m in hook_low for m in FLAT_DESCRIPTIVE_HOOK_MARKERS)
    has_vague_hook = bool(detect_vague_filler_phrases(hook))
    if hook and not has_generic and not has_flat and not has_vague_hook:
        hook_score += 5
    has_num = bool(re.search(r"\d", hook))
    has_proper = bool(re.search(r"(?<!^)\b[A-ZÀ-Ỹ][a-zà-ỹ]{2,}", hook))
    has_signal = any(sig in hook_low for sig in _CONFLICT_OR_CONCRETE_SIGNALS)
    if (has_num or has_signal or has_proper) and not has_vague_hook:
        hook_score += 5
    elif hook and not has_vague_hook:
        hook_score += 2

    # 4. Narrative arc (0-15)
    if is_hook_only or not script:
        narrative_score = 0
        if hook and title:
            narrative_score += 8
            if hook_low != title.lower():
                narrative_score += 4
            if len(_words(title)) <= 18:
                narrative_score += 3
    else:
        narrative_score = 0
        script_words = _words(script)
        if 125 <= len(script_words) <= 155:
            narrative_score += 5
        elif 110 <= len(script_words) <= 170:
            narrative_score += 3
        sentences = [s.strip() for s in re.split(r"[.!?]+", script) if len(_words(s)) >= 3]
        if 5 <= len(sentences) <= 11:
            narrative_score += 4
        elif len(sentences) >= 3:
            narrative_score += 2
        year_mentions = len(re.findall(r"\bnăm\s+(?:19|20)\d{2}\b", script_low))
        if year_mentions <= 2:
            narrative_score += 3
        elif year_mentions == 3:
            narrative_score += 1
        if hook_low and hook_low not in script_low[: len(hook_low) + 25]:
            narrative_score += 3

    # 5. Viewer value (0-15)
    value_score = 0
    if len(_words(payoff)) >= 4:
        value_score += 8
    elif payoff:
        value_score += 4
    value_hits = sum(1 for sig in _VIEWER_VALUE_SIGNALS if sig in surface_low)
    if value_hits >= 2:
        value_score += 7
    elif value_hits == 1:
        value_score += 4
    elif not is_hook_only:
        value_score += 2
    vague_surface_hits = detect_vague_filler_phrases(surface)
    if vague_surface_hits:
        value_score = max(0, value_score - min(10, 5 * len(vague_surface_hits)))

    # 6. Prose craft (0-15)
    prose_score = 0
    ok_hook, _, _ = is_vietnamese_accented_valid(hook, max_unaccented_ratio=0.45, min_words_to_check=12)
    ok_script = True if (is_hook_only or not script) else is_vietnamese_accented_valid(
        script, max_unaccented_ratio=0.30, min_words_to_check=15
    )[0]
    if hook and ok_hook and ok_script:
        prose_score += 5
    if not any(cta in script_low for cta in GENERIC_CTAS):
        prose_score += 4
    if not any(cam in surface_low for cam in _CAMERA_NARRATION_MARKERS):
        prose_score += 3
    has_shorthand = bool(re.search(r"\b(?:ko|đc|dc|tphcm|tp\.hcm)\b", surface_low))
    if not has_shorthand:
        prose_score += 3

    # 7. Originality (0-10)
    orig_score = 0
    target_tokens = _words(script if (not is_hook_only and script) else hook)
    if target_tokens:
        unique_ratio = len(set(target_tokens)) / max(1, len(target_tokens))
        if (is_hook_only and unique_ratio >= 0.72) or (not is_hook_only and unique_ratio >= 0.48):
            orig_score += 5
        elif unique_ratio >= 0.35:
            orig_score += 3
    ref_tokens = set(_words(source_text))
    if ref_tokens and target_tokens:
        cand_set = set(target_tokens)
        overlap = len(cand_set & ref_tokens) / max(1, len(cand_set))
        if overlap < 0.75:
            orig_score += 5
        elif overlap < 0.88:
            orig_score += 3
        else:
            orig_score += 1
    else:
        orig_score += 5

    scores = {
        "fact_accuracy": fact_score,
        "angle_sharpness": angle_score,
        "hook_specificity": hook_score,
        "narrative_arc": narrative_score,
        "viewer_value": value_score,
        "prose_craft": prose_score,
        "originality": orig_score,
    }
    total_score = sum(scores.values())
    weak_criteria = [
        name
        for name, val in scores.items()
        if val < int(_RUBRIC_MAX_SCORES[name] * 0.65)
    ]
    passed = (
        total_score >= 65
        and scores["fact_accuracy"] >= 10
        and scores["hook_specificity"] >= 10
    )
    return {
        "rubric_version": 1,
        "total_score": total_score,
        "passed": passed,
        "scores": scores,
        "weak_criteria": weak_criteria,
    }


def polish_editorial_content(
    draft_result: Mapping[str, Any],
    *,
    channel_id: str,
    source_type: str = "tiktok",
    caption: str = "",
    whisper_transcript: str = "",
    article_content: str = "",
    edit_mode: str = "",
    competitor_texts: tuple[str, ...] | list[str] = (),
    gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Chạy Bước 2 (Editorial Writer Pass) với 4 chốt kiểm định an toàn.

    Trả về `(final_result, meta)` với `meta["applied"] = True/False` và `meta["reason"]`.
    """
    base = deepcopy(dict(draft_result))
    if not two_stage_editorial_enabled() and gemini_fn is None:
        return base, {"applied": False, "reason": "disabled"}

    should_make = base.get("should_make_video", True)
    if str(should_make).strip().lower() == "false" or not should_make:
        return base, {"applied": False, "reason": "skipped_by_stage1"}

    source_text = "\n".join(
        [
            str(caption or ""),
            str(whisper_transcript or ""),
            str(article_content or ""),
        ]
    ).strip()
    fact_base = "\n".join(
        [
            source_text,
            str(base.get("title_tiktok") or ""),
            str(base.get("hook") or ""),
            str(base.get("script_voice") or ""),
            str(base.get("main_idea") or ""),
        ]
    )

    prompt, is_hook_only = build_editorial_polish_prompt(
        channel_id=channel_id,
        source_type=source_type,
        draft_result=base,
        caption=caption,
        whisper_transcript=whisper_transcript,
        article_content=article_content,
        edit_mode=edit_mode,
    )

    before_rubric = evaluate_editorial_rubric(
        base,
        fact_base=fact_base,
        source_text=source_text,
        is_hook_only=is_hook_only,
    )
    base["editorial_rubric"] = before_rubric

    _stage2_models = ("gemini-2.5-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite")
    caller = gemini_fn or (lambda p: call_gemini_text_json(p, models=_stage2_models, timeout=18.0))
    try:
        polished_raw, model_used = caller(prompt)
    except Exception as exc:
        return base, {
            "applied": False,
            "reason": f"api_error: {exc}",
            "before_rubric_score": before_rubric["total_score"],
        }

    if not isinstance(polished_raw, Mapping):
        return base, {
            "applied": False,
            "reason": "invalid_json_type",
            "before_rubric_score": before_rubric["total_score"],
        }

    candidate = _merge_polished_fields(base, polished_raw, is_hook_only=is_hook_only)
    cand_hook = _compact(candidate.get("selected_hook") or candidate.get("hook"))
    cand_script = _compact(candidate.get("script_voice"))

    # Chốt 1: Tiếng Việt có dấu chuẩn (câu hook ngắn thường có nhiều từ thanh ngang như "bay, Long, sau, cho, khai")
    ok_hook, _, hook_acc_err = is_vietnamese_accented_valid(cand_hook, max_unaccented_ratio=0.45, min_words_to_check=12)
    if not cand_hook or not ok_hook:
        return base, {"applied": False, "reason": f"hook_accent_failed: {hook_acc_err}"}
    if not is_hook_only:
        ok_script, _, script_acc_err = is_vietnamese_accented_valid(
            cand_script, max_unaccented_ratio=0.30, min_words_to_check=15
        )
        if not cand_script or not ok_script:
            return base, {"applied": False, "reason": f"script_accent_failed: {script_acc_err}"}

    # Chốt 2: Zero Invented Numbers (mọi con số mới phải có trong Fact Base)
    rewritten_surface = f"{candidate.get('title_tiktok', '')}\n{cand_hook}\n{cand_script}"
    invented_nums = _has_invented_numbers(rewritten_surface, fact_base)
    if invented_nums:
        return base, {"applied": False, "reason": f"invented_numbers_blocked: {invented_nums[:5]}"}

    # Chốt 3: Độ dài & chất lượng kể chuyện cơ bản
    hook_wc = len(_words(cand_hook))
    if hook_wc < 7 or hook_wc > 20:
        return base, {"applied": False, "reason": f"hook_word_count_out_of_range({hook_wc})"}
    hook_low = cand_hook.lower()
    if (
        any(hook_low.startswith(p) for p in GENERIC_HOOK_PREFIXES)
        or any(m in hook_low for m in FLAT_DESCRIPTIVE_HOOK_MARKERS)
        or bool(detect_vague_filler_phrases(cand_hook))
    ):
        return base, {"applied": False, "reason": "hook_still_flat_or_generic"}

    if not is_hook_only:
        script_wc = len(_words(cand_script))
        if script_wc < 120:
            return base, {"applied": False, "reason": f"script_word_count_out_of_range({script_wc})"}
        script_low = cand_script.lower()
        if any(cta in script_low for cta in GENERIC_CTAS):
            return base, {"applied": False, "reason": "generic_cta_detected"}
        if len(detect_vague_filler_phrases(cand_script)) >= 2:
            return base, {"applied": False, "reason": "script_vague_filler_detected"}
        if len(re.findall(r"\bnăm\s+(?:19|20)\d{2}\b", script_low)) >= 4:
            return base, {"applied": False, "reason": "timeline_listing_detected"}

    # Chốt 5 (P3 #17): Kiểm tra độ tương đồng & viết lại hoàn toàn trước khi xuất bản
    if article_content or competitor_texts:
        from shared.core.quality.originality_guard import check_prepublish_similarity

        orig_report = check_prepublish_similarity(
            candidate,
            source_article_text=article_content,
            competitor_texts=tuple(competitor_texts or ()),
            channel_id=channel_id,
        )
        candidate["originality_report"] = orig_report.to_dict()
        if not orig_report.passed:
            return base, {
                "applied": False,
                "reason": f"originality_guard_blocked: {orig_report.errors[0]}",
                "originality_report": orig_report.to_dict(),
                "before_rubric_score": before_rubric["total_score"],
            }

    # Chốt 4 (Tầng 1): Chấm điểm Rubric Biên tập 7 tiêu chí + validate_content Trước vs Sau
    after_rubric = evaluate_editorial_rubric(
        candidate,
        fact_base=fact_base,
        source_text=source_text,
        is_hook_only=is_hook_only,
    )
    candidate["editorial_rubric"] = after_rubric

    if not is_hook_only:
        profile = get_content_profile(channel_id)
        before_rep = validate_content(base, source_type=source_type, profile=profile)
        after_rep = validate_content(candidate, source_type=source_type, profile=profile)
        if len(after_rep.errors) > len(before_rep.errors):
            return base, {
                "applied": False,
                "reason": f"validation_regression({len(before_rep.errors)}->{len(after_rep.errors)})",
                "before_rubric_score": before_rubric["total_score"],
                "after_rubric_score": after_rubric["total_score"],
            }
        if (
            len(after_rep.errors) == len(before_rep.errors)
            and after_rubric["total_score"] + 3 < before_rubric["total_score"]
        ):
            return base, {
                "applied": False,
                "reason": f"rubric_regression({before_rubric['total_score']}->{after_rubric['total_score']})",
                "before_rubric_score": before_rubric["total_score"],
                "after_rubric_score": after_rubric["total_score"],
            }
        candidate["editorial_stage2_meta"] = {
            "model": model_used,
            "before_score": before_rep.content_score,
            "after_score": after_rep.content_score,
            "before_errors": len(before_rep.errors),
            "after_errors": len(after_rep.errors),
            "before_rubric_score": before_rubric["total_score"],
            "after_rubric_score": after_rubric["total_score"],
        }
        return candidate, {
            "applied": True,
            "model": model_used,
            "before_score": before_rep.content_score,
            "after_score": after_rep.content_score,
            "before_errors": len(before_rep.errors),
            "after_errors": len(after_rep.errors),
            "before_rubric_score": before_rubric["total_score"],
            "after_rubric_score": after_rubric["total_score"],
        }

    candidate["editorial_stage2_meta"] = {
        "model": model_used,
        "mode": "hook_only",
        "before_rubric_score": before_rubric["total_score"],
        "after_rubric_score": after_rubric["total_score"],
    }
    return candidate, {
        "applied": True,
        "model": model_used,
        "mode": "hook_only",
        "before_rubric_score": before_rubric["total_score"],
        "after_rubric_score": after_rubric["total_score"],
    }
