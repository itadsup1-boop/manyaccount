"""Constants, curriculum seeds, status/source normalizers, and P5 explainability helpers."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import unicodedata
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from shared.infra.paths import KNOWLEDGE_VAULT_DB, PROJECT_ROOT

DEFAULT_KNOWLEDGE_DB_PATH = KNOWLEDGE_VAULT_DB

GLOBAL_CHANNEL_ID = "_global"
COMPETITOR_STAGING_CHANNEL_ID = "_competitor_pool"
VALID_KINDS = (
    "hook_pattern",
    "editorial_rule",
    "domain_knowledge",
    "competitor_insight",
    "anti_pattern",
)
VALID_SOURCES = (
    "operator_note",
    "publisher_article",
    "competitor_video",
    "trend_signal",
    "critic_generated",
    "experiment_result",
)
VALID_STATUSES = ("proposed", "testing", "validated", "approved", "rejected", "archived")
PRODUCTION_STATUSES = ("validated", "approved")
PENDING_STATUSES = ("proposed", "testing")
VALID_VERIFICATION_STAGES = ("observation", "proposed", "testing", "verified", "rejected")

VERIFICATION_STAGE_LABELS_VI: dict[str, str] = {
    "observation": "Quan sát",
    "proposed": "Đề xuất",
    "testing": "Đang thử nghiệm",
    "verified": "Đã kiểm chứng",
    "rejected": "Bị bác bỏ",
}

TOPIC_DOMAIN_LABELS_VI: dict[str, str] = {
    "weather": "Thời tiết & Thiên tai",
    "gaming": "Game & Esports",
    "showbiz": "Giải trí & Showbiz",
    "real_estate": "Bất động sản & Nhà đất",
    "cooking": "Ẩm thực & Nấu ăn",
    "finance": "Tài chính & Kinh tế",
    "automotive": "Ô tô & Giao thông",
    "sport": "Thể thao",
    "health_beauty": "Sức khỏe & Làm đẹp",
    "tech_ai": "Công nghệ & AI",
    "policy_law": "Chính sách & Pháp luật",
}

SOURCE_LABELS_VI: dict[str, str] = {
    "operator_note": "Người vận hành nhập",
    "publisher_article": "Bài báo (RSS/Web)",
    "competitor_video": "Video đối thủ",
    "trend_signal": "Tín hiệu xu hướng",
    "critic_generated": "Hermes tự đề xuất",
    "experiment_result": "Kết quả thử nghiệm A/B",
}

VERIFICATION_METHOD_LABELS_VI: dict[str, str] = {
    "ab_hypothesis_test": "Kiểm chứng A/B (≥30 video/nhánh)",
    "ab_hypothesis_testing": "Đang chạy thử nghiệm A/B",
    "ab_hypothesis_rejected": "Bị bác bỏ qua thử nghiệm A/B",
    "operator_review": "Người vận hành duyệt dùng thử (chưa qua A/B)",
    "operator_authored": "Biên tập viên nhập (chưa qua A/B)",
    "operator_rejected": "Người vận hành bác bỏ",
    "curated_editorial_standard": "Chuẩn biên tập Adsup (chưa qua A/B)",
    "multi_channel_corroboration": "Đối chiếu ≥2 kênh",
    "multi_video_3x_corroboration": "Lặp ≥3 video độc lập",
    "unverified_critic_proposal": "Đề xuất tự động từ Hermes (chưa kiểm chứng)",
    "unverified_observation": "Tín hiệu quan sát (chưa kiểm chứng)",
    "archived_test_fixture": "Dữ liệu thử nghiệm đã lưu trữ",
}


def _is_real_ab_experiment_ref(ref: str) -> bool:
    """Return True only for actual A/B experiment or hypothesis links (not playbook/curriculum provenance)."""
    low = str(ref or "").strip().lower()
    if not low:
        return False
    if low.startswith(("playbook:", "curriculum:", "source:", "rss:", "article:")):
        return False
    return low.startswith(("experiment:", "exp_", "exp-", "hypothesis:", "ab_"))


def compute_verification_stage(
    *,
    status: str,
    source: str,
    verification_method: str = "",
    related_experiments: list[str] | None = None,
    related_videos: list[str] | None = None,
    empirical_support: float = 0.0,
    channel_id: str = "",
    wins_count: int = 0,
    losses_count: int = 0,
    confidence: float = 0.0,
) -> dict[str, Any]:
    """Classify an entry into the 5 transparent verification stages (P5 #23).

    STRICT INVARIANT:
    ONLY entries that passed a valid A/B experiment (`status == 'validated'` with
    real experiment proof & evidence videos/empirical support) may receive
    `verification_stage == 'verified'` ("Đã kiểm chứng").
    Operator-approved or collected signals are NEVER labeled "Đã kiểm chứng".
    """
    st = str(status or "proposed").strip().lower()
    src = str(source or "operator_note").strip().lower()
    verif = str(verification_method or "").strip().lower()
    exps = [str(x).strip() for x in (related_experiments or []) if str(x).strip()]
    ab_exps = [x for x in exps if _is_real_ab_experiment_ref(x)]
    vids = [str(x).strip() for x in (related_videos or []) if str(x).strip()]
    has_exp_link = bool(ab_exps)
    has_video_evidence = bool(vids)
    has_ab_evidence = has_exp_link and has_video_evidence

    is_experiment_verified = (
        st == "validated"
        and (verif == "ab_hypothesis_test" or src == "experiment_result")
        and has_exp_link
        and (has_video_evidence or float(empirical_support or 0.0) > 0.0)
    )
    operator_approved = st == "approved"

    if st == "rejected" or verif in {"ab_hypothesis_rejected", "operator_rejected"} or (
        st == "archived" and losses_count > wins_count and float(confidence or 0.0) < 0.35
    ):
        stage = "rejected"
    elif is_experiment_verified:
        stage = "verified"
    elif (st == "testing" and (has_exp_link or verif == "ab_hypothesis_testing")) or (
        st in {"proposed", "approved"} and has_exp_link and not is_experiment_verified
    ):
        stage = "testing"
    elif st in {"proposed", "approved"}:
        stage = "proposed"
    else:
        # Unverified signals: testing without active A/B experiment, competitor pool, trend/article observations
        stage = "observation"

    return {
        "verification_stage": stage,
        "verification_label": VERIFICATION_STAGE_LABELS_VI[stage],
        "is_experiment_verified": is_experiment_verified,
        "operator_approved": operator_approved,
        "has_ab_evidence": has_ab_evidence,
    }


def build_do_not_apply_when(
    entry: Mapping[str, Any],
    *,
    domains: set[str] | list[str] | None = None,
    verification_info: Mapping[str, Any] | None = None,
    scope: str = "",
) -> list[str]:
    """Generate concrete Vietnamese 'do not apply when' guardrails for a lesson (P5 #24)."""
    rules: list[str] = []
    kind = str(entry.get("kind") or "editorial_rule").strip().lower()
    cid = str(entry.get("channel_id") or "")
    verif = verification_info or {}
    is_verified = bool(verif.get("is_experiment_verified"))
    domain_set = set(domains or [])

    if kind == "anti_pattern":
        rules.append("Đây là lỗi cần TRÁNH — không dùng làm mẫu câu mở đầu, nhịp dựng hoặc kịch bản chuẩn.")

    if domain_set:
        from shared.core.learning.vault.embeddings import _domains_conflict

        conflict_labels: list[str] = []
        for other_dom in sorted(TOPIC_DOMAIN_LABELS_VI.keys()):
            if other_dom in domain_set:
                continue
            if _domains_conflict(domain_set, {other_dom}):
                conflict_labels.append(TOPIC_DOMAIN_LABELS_VI[other_dom])
        if conflict_labels:
            shown = ", ".join(conflict_labels[:4])
            rules.append(f"Không áp dụng cho bài báo thuộc nhóm chủ đề xung đột: {shown}.")

    if kind in {"hook_pattern", "competitor_insight"}:
        rules.append(
            "Không dùng giọng giật gân/kịch tính cho tin tai nạn nghiêm trọng, thiên tai gây thương vong, tang lễ hoặc thông báo pháp lý nhạy cảm."
        )
    elif kind == "domain_knowledge":
        rules.append("Không suy diễn hoặc bịa thêm số liệu ngoài bài báo nguồn khi số liệu bối cảnh đã cũ.")

    if not is_verified:
        rules.append(
            "Bài học chưa qua kiểm chứng A/B đủ mẫu (≥30 video/nhánh); không tự nhân rộng sang kênh khác khi chưa theo dõi retention thực tế."
        )

    if scope == "channel" and cid and cid not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID}:
        rules.append(f"Tối ưu cho tệp khán giả kênh {cid}; tránh sao chép máy móc sang kênh khác định vị.")
    elif scope == "cross_channel":
        rules.append("Đây là bài học mượn liên kênh (cold-start); dừng áp dụng nếu kênh riêng đã có dữ liệu A/B trái chiều.")

    # Preserve uniqueness while keeping concise top 3-4 guardrails
    deduped: list[str] = []
    for r in rules:
        if r and r not in deduped:
            deduped.append(r)
    return deduped[:4]


def build_selection_explanation(
    entry: Mapping[str, Any],
    *,
    query_text: str,
    query_domains: set[str],
    entry_domains: set[str],
    matched_domains: list[str],
    lex_sim: float,
    vec_sim: float,
    domain_bonus: float,
    context_relevance: float,
    final_priority: float,
    scope: str,
) -> dict[str, Any]:
    """Build the 6-part Hermes recommendation explanation payload (P5 #24):
    1. relevance_reason (Lý do liên quan)
    2. matched_topics (Chủ đề khớp)
    3. evidence_source (Nguồn bằng chứng)
    4. relevance_score (Điểm liên quan)
    5. verification_status (Trạng thái kiểm chứng)
    6. do_not_apply_when (Những trường hợp không nên áp dụng)
    """
    from shared.core.learning.vault.embeddings import _tokenize_vi

    q_tokens = set(_tokenize_vi(query_text))
    doc_text = f"{entry.get('title', '')} {entry.get('content', '')} {' '.join(entry.get('tags') or [])}"
    doc_tokens = set(_tokenize_vi(doc_text))
    matched_keywords = sorted(tok for tok in (q_tokens & doc_tokens) if len(tok) >= 3)[:6]

    topic_items = [
        {"domain": dom, "label": TOPIC_DOMAIN_LABELS_VI.get(dom, dom)}
        for dom in matched_domains
    ]
    if not topic_items and entry_domains:
        topic_items = [
            {"domain": dom, "label": TOPIC_DOMAIN_LABELS_VI.get(dom, dom)}
            for dom in sorted(entry_domains)
        ]

    scope_vi = {
        "channel": f"tri thức riêng kênh {entry.get('channel_id')}",
        "global": "tri thức toàn hệ thống",
        "cross_channel": "chuyển giao liên kênh (cold-start)",
    }.get(scope, "kho tri thức")

    reason_parts: list[str] = []
    if matched_domains:
        dom_names = ", ".join(TOPIC_DOMAIN_LABELS_VI.get(d, d) for d in matched_domains)
        reason_parts.append(f"Khớp trực tiếp chủ đề {dom_names}")
    elif query_domains and not entry_domains:
        reason_parts.append("Nguyên tắc biên tập cốt lõi phù hợp ngữ cảnh truy vấn")
    elif query_text:
        reason_parts.append("Khớp ngữ nghĩa với nội dung bài báo đầu vào")
    else:
        reason_parts.append("Ưu tiên cao nhất trong kho tri thức của kênh")

    if matched_keywords:
        reason_parts.append(f"trùng từ khóa: {', '.join(matched_keywords[:4])}")
    if vec_sim > 0.0:
        reason_parts.append(f"tương đồng vector ngữ nghĩa {round(vec_sim * 100)}%")
    if lex_sim > 0.0:
        reason_parts.append(f"khớp từ vựng {round(lex_sim * 100)}%")
    reason_parts.append(f"phạm vi {scope_vi}")
    relevance_reason = "; ".join(reason_parts) + "."

    verif_info = {
        "stage": entry.get("verification_stage", "observation"),
        "label": entry.get("verification_label", "Quan sát"),
        "is_experiment_verified": bool(entry.get("is_experiment_verified")),
        "operator_approved": bool(entry.get("operator_approved")),
        "has_ab_evidence": bool(entry.get("has_ab_evidence")),
        "status": entry.get("status", "proposed"),
        "empirical_support": round(float(entry.get("empirical_support") or 0.0), 3),
        "source_quality": round(float(entry.get("source_quality") or 0.0), 3),
    }

    src_code = str(entry.get("source") or "operator_note")
    verif_method = str(entry.get("verification_method") or "")
    evidence_source = {
        "publisher_name": str(entry.get("publisher_name") or "Chưa rõ nguồn"),
        "source_type": src_code,
        "source_type_label": SOURCE_LABELS_VI.get(src_code, src_code),
        "source_url": str(entry.get("source_url") or ""),
        "published_at": str(entry.get("published_at") or ""),
        "evidence_excerpt": str(entry.get("evidence_excerpt") or ""),
        "related_experiments": list(entry.get("related_experiments") or []),
        "related_videos": list(entry.get("related_videos") or []),
        "verification_method": verif_method,
        "verification_method_label": VERIFICATION_METHOD_LABELS_VI.get(verif_method, verif_method),
    }

    do_not_apply = build_do_not_apply_when(
        entry,
        domains=entry_domains or set(matched_domains),
        verification_info=verif_info,
        scope=scope,
    )

    return {
        "relevance_reason": relevance_reason,
        "matched_topics": topic_items,
        "matched_keywords": matched_keywords,
        "evidence_source": evidence_source,
        "relevance_score": {
            "context_relevance": round(float(context_relevance), 3),
            "semantic_similarity": round(float(vec_sim), 3),
            "lexical_similarity": round(float(lex_sim), 3),
            "domain_bonus": round(float(domain_bonus), 3),
            "final_priority": round(float(final_priority), 3),
        },
        "verification_status": verif_info,
        "do_not_apply_when": do_not_apply,
    }
MIN_HYPOTHESIS_SAMPLE_PER_ARM = 30
VALID_HYPOTHESIS_STATUSES = ("collecting_data", "active", "validated", "rejected", "archived")
PENDING_HYPOTHESIS_STATUSES = ("collecting_data", "active")
HYPOTHESIS_PRIMARY_METRICS = (
    "median_watch_percentage",
    "median_watched_full_rate",
    "median_retention_2s",
    "median_retention_6s",
    "median_retention_drop_2s_to_6s",
    "shares_per_1000",
    "saves_per_1000",
    "follows_per_1000",
    "engagements_per_1000",
)
HYPOTHESIS_DISALLOWED_VIEW_METRICS = {
    "views",
    "median_views",
    "total_views",
    "avg_views",
    "median_score",
}


def normalize_hypothesis_primary_metric(raw: Any) -> str:
    """Validate hypothesis primary_metric (P2 #14): prioritize retention/completion/share/save/follow.

    Rejects raw view metrics (`median_views`, `views`, etc.) as primary metrics — views are
    tracked strictly as secondary metrics normalized by channel scale.
    """
    val = str(raw or "").strip().lower()
    if not val:
        return "median_watch_percentage"
    if val == "shares_per_1k":
        val = "shares_per_1000"
    if val in HYPOTHESIS_DISALLOWED_VIEW_METRICS:
        raise ValueError(
            f"Chỉ số '{val}' không được dùng làm chỉ số chính (primary_metric). "
            "Lượt xem chỉ là chỉ số phụ đã chuẩn hóa theo quy mô kênh; hãy chọn chỉ số ưu tiên "
            "retention, completion, share, save hoặc follow."
        )
    if val not in HYPOTHESIS_PRIMARY_METRICS:
        raise ValueError(
            f"Chỉ số chính '{val}' không hợp lệ. Các chỉ số được phép: "
            + ", ".join(HYPOTHESIS_PRIMARY_METRICS)
            + "."
        )
    return val


def normalize_entry_status(raw: Any) -> str | None:
    """Normalize entry status into canonical lifecycle states:
    proposed | testing | validated | approved | archived.
    Legacy 'active' maps to 'approved' (only permitted for operator-approved actions).
    """
    val = str(raw or "").strip().lower()
    if not val:
        return None
    if val == "active":
        return "approved"
    return val if val in VALID_STATUSES else None


def normalize_source(raw: Any) -> str:
    """Normalize source tags into the 6 canonical provenance categories."""
    val = str(raw or "").strip().lower()
    mapping = {
        "operator_note": "operator_note",
        "manual": "operator_note",
        "craft_curriculum": "operator_note",
        "document": "operator_note",
        "publisher_article": "publisher_article",
        "article": "publisher_article",
        "rss": "publisher_article",
        "url": "publisher_article",
        "competitor_video": "competitor_video",
        "competitor_study": "competitor_video",
        "competitor": "competitor_video",
        "viral_video": "competitor_video",
        "tiktok_video": "competitor_video",
        "tiktok_channel": "competitor_video",
        "youtube": "competitor_video",
        "trend_signal": "trend_signal",
        "google_trends": "trend_signal",
        "trends": "trend_signal",
        "critic_generated": "critic_generated",
        "critic_auto": "critic_generated",
        "backfill_playbook": "critic_generated",
        "experiment_result": "experiment_result",
        "ab_test": "experiment_result",
        "validated": "experiment_result",
    }
    return mapping.get(val, "operator_note")

GLOBAL_STORYTELLING_CRAFT_CURRICULUM: tuple[dict[str, Any], ...] = (
    {
        "kind": "hook_pattern",
        "title": "Hook Nghịch Lý / Phản Trực Giác 2 giây đầu",
        "content": "Mở bài bằng cú bẻ ngược kỳ vọng quen thuộc ('Tưởng X nhưng thực tế lại là Y') để kích hoạt tò mò tức thì và buộc người nghe dừng tay lướt.",
        "example_text": "Tưởng mua xe điện rẻ hơn xe xăng, nhưng khoản chi phí sau 5 năm này mới là thứ khiến nhiều chủ xe giật mình.",
        "tags": ["hook tâm lý", "nghịch lý", "giữ chân"],
        "confidence": 0.88,
    },
    {
        "kind": "hook_pattern",
        "title": "Hook Tác Động Trực Diện Túi Tiền & Quyền Lợi",
        "content": "Đưa thẳng con số thiệt hại, mức phạt, hoặc quyền lợi sát sườn người nghe ngay trong 8-12 từ đầu thay vì dẫn dắt vòng vo về cơ quan hay văn bản.",
        "example_text": "Chỉ một thao tác sai quen thuộc khi chuyển khoản cũng có thể khiến bạn mất trắng tiền mà ngân hàng khó hỗ trợ.",
        "tags": ["hook lợi ích", "tác động trực diện", "con số"],
        "confidence": 0.88,
    },
    {
        "kind": "hook_pattern",
        "title": "Mở Đầu Giữa Cao Trào (In Medias Res)",
        "content": "Nhảy thẳng vào khoảnh khắc căng thẳng nhất hoặc kết cục bất ngờ nhất ở giây đầu tiên, rồi mới tua nhanh về nguyên nhân phía sau.",
        "example_text": "Cả khán phòng chết lặng ở phút bù giờ thứ 94 khi quyết định bất ngờ của trọng tài lật ngược toàn bộ cục diện trận đấu.",
        "tags": ["hook cao trào", "kể chuyện", "giữ chân"],
        "confidence": 0.85,
    },
    {
        "kind": "editorial_rule",
        "title": "Treo Nút Thắt (Open Loop) Giữ Người Nghe Đến Cuối",
        "content": "Trong 10 giây đầu, luôn gieo 1 câu hỏi ngầm hoặc chi tiết 'chưa giải đáp ngay' (lý do thật sự / bước ngoặt ở cuối) và chỉ mở khóa đáp án ở 15 giây cuối để kéo trọn retention 50-55 giây.",
        "example_text": "Giá niêm yết giảm mạnh là bề nổi, nhưng lý do thật sự phía sau động thái này mới đáng lo cho người mua.",
        "tags": ["open loop", "giữ chân", "cấu trúc kể chuyện"],
        "confidence": 0.89,
    },
    {
        "kind": "editorial_rule",
        "title": "Nhịp Văn Nói Cho Tai Nghe (Ngắn – Dài – Ngắn)",
        "content": "Viết để ĐỌC THÀNH TIẾNG, không viết kiểu báo giấy: mỗi câu gói 1 ý trong 10-18 từ, xen kẽ câu đinh 5-7 từ tạo điểm nhấn, ưu tiên động từ chủ động mạnh thay vì mệnh đề bị động dài lê thê.",
        "example_text": "Con số nghe qua tưởng nhỏ. Nhưng nhân lên cho cả năm, người dùng đang âm thầm trả thêm hàng chục triệu đồng.",
        "tags": ["nhịp giọng đọc", "văn nói", "cuốn người nghe"],
        "confidence": 0.88,
    },
    {
        "kind": "editorial_rule",
        "title": "Tạo Bước Ngoặt Giữa Bài (Pattern Interrupt giây 15-22)",
        "content": "Tránh kể đều đều 1 tông từ đầu tới cuối: đến khoảng 1/3 kịch bản, tạo 1 cú bẻ nhịp bằng 'Nhưng bất ngờ nằm ở chỗ...', 'Trái ngược hoàn toàn...', hoặc đối chiếu 2 luồng ý kiến trái chiều để kéo lại sự tập trung.",
        "example_text": "Tưởng câu chuyện đã ngã ngũ, nhưng đến khi kiểm tra lại hồ sơ, chi tiết gây tranh cãi nhất mới lộ ra.",
        "tags": ["pattern interrupt", "bước ngoặt", "giữ chân"],
        "confidence": 0.87,
    },
    {
        "kind": "editorial_rule",
        "title": "Chốt Bài Có Dư Âm & Tự Nhiên Kéo Bình Luận",
        "content": "Thay vì kết bằng câu hỏi sáo rỗng ('Theo bạn thì sao?'), hãy chốt bằng 1 nhận định tương phản, bài học thực chiến hoặc hệ quả dài hạn khiến người nghe tự muốn nêu quan điểm ở phần bình luận.",
        "example_text": "Rẻ hơn vài triệu trước mắt, nhưng cái giá phải trả cho sự chủ quan đôi khi lại là sức khỏe cả đời.",
        "tags": ["câu chốt", "kéo bình luận", "dư âm"],
        "confidence": 0.86,
    },
    {
        "kind": "domain_knowledge",
        "title": "Quy Tắc Dịch Dữ Kiện Khô Sang Trải Nghiệm Đời Thường",
        "content": "Mỗi khi gặp số liệu vĩ mô, thuật ngữ chuyên ngành hoặc điều luật khô cứng, bắt buộc quy đổi sang 1 hình ảnh hoặc phép so sánh gần gũi với cuộc sống hằng ngày để người nghe hiểu ngay trong 1 lần nghe.",
        "example_text": "Thay vì chỉ nói 'biên độ chênh lệch 3%', hãy diễn đạt rõ: vừa mua xong quay đầu bán lại ngay đã lỗ gần 3 triệu mỗi lượng.",
        "tags": ["dễ hiểu", "tâm lý khán giả", "so sánh trực quan"],
        "confidence": 0.86,
    },
    {
        "kind": "competitor_insight",
        "title": "Công Thức 1 Câu Chuyện — 1 Trục Xung Đột Duy Nhất",
        "content": "Các video triệu view ngắn hiếm khi ôm đồm 4-5 ý rải rác; họ chỉ chọn ĐÚNG 1 góc xung đột sắc nhất của tin tức và đào sâu mạch nguyên nhân → hệ quả → bài học để người nghe không bị loãng.",
        "example_text": "Bỏ qua 5 chi tiết phụ trong bài báo, chỉ xoáy thẳng vào mâu thuẫn giữa mức giá quảng cáo và chi phí thực tế.",
        "tags": ["góc khai thác", "tập trung xung đột", "viral"],
        "confidence": 0.85,
    },
    {
        "kind": "anti_pattern",
        "title": "Cấm Mở Đầu Vòng Vo & Văn Báo Hành Chính",
        "content": "Tuyệt đối tránh mở đầu bằng 'Mới đây trên mạng xã hội...', 'Vừa qua...', 'Như chúng ta đã biết...', 'Theo thông tin từ...' hoặc câu dài 25+ từ — đây là nguyên nhân hàng đầu khiến người nghe lướt bỏ trong 2 giây đầu.",
        "example_text": "Tránh: 'Mới đây trên mạng xã hội đang xôn xao trước vụ việc...' → Thay bằng sự việc gây sốc ngay từ chữ đầu.",
        "tags": ["chống flop", "cấm mở đầu chậm", "giữ chân"],
        "confidence": 0.90,
    },
    {
        "kind": "anti_pattern",
        "title": "Cấm Văn Thông Cáo PR & Kể Lể Niên Biểu Khô",
        "content": "Không biến bản tin thành bài khen PR doanh nghiệp hay liệt kê mốc năm kiểu Wikipedia (năm 2010... năm 2015... năm 2020...) — người nghe TikTok muốn biết điều này có gì đáng chú ý và ảnh hưởng gì tới họ ngay lúc này.",
        "example_text": "Lọc bỏ hoàn toàn tin tự khen giải thưởng/thành tích nội bộ không có xung đột hay lợi ích cho người xem.",
        "tags": ["chống nhàm chán", "cấm văn pr", "chống flop"],
        "confidence": 0.89,
    },
    {
        "kind": "anti_pattern",
        "title": "Cấm Tường Thuật Camera & Tả Cảnh Bề Mặt Thừa",
        "content": "Không viết kiểu 'Đoạn video cho thấy người đàn ông mặc áo xanh đang đứng...' vì mắt người xem đã thấy rồi — lời đọc phải cung cấp BỐI CẢNH ẨN, NGUYÊN NHÂN hoặc HỆ QUẢ mà khung hình chưa nói ra.",
        "example_text": "Hình ảnh chỉ làm nền minh họa; giọng đọc phải hé lộ điều khán giả KHÔNG tự thấy được trên màn hình.",
        "tags": ["cấm tả cảnh", "kể chuyện sâu", "chống flop"],
        "confidence": 0.88,
    },
)

_VI_STOPWORDS = {
    "và", "của", "cho", "với", "trong", "khi", "để", "này", "đó", "các", "những",
    "một", "là", "có", "không", "được", "bị", "về", "từ", "tại", "trên", "dưới",
    "như", "đã", "đang", "sẽ", "thì", "nhưng", "hoặc", "vì", "nên", "cũng", "chỉ",
    "người", "việt", "nam", "video", "tin", "bài", "kênh", "nội", "dung",
}

_DB_LOCK = threading.RLock()


__all__ = ['COMPETITOR_STAGING_CHANNEL_ID', 'DEFAULT_KNOWLEDGE_DB_PATH', 'GLOBAL_CHANNEL_ID', 'GLOBAL_STORYTELLING_CRAFT_CURRICULUM', 'HYPOTHESIS_DISALLOWED_VIEW_METRICS', 'HYPOTHESIS_PRIMARY_METRICS', 'MIN_HYPOTHESIS_SAMPLE_PER_ARM', 'PENDING_HYPOTHESIS_STATUSES', 'PENDING_STATUSES', 'PRODUCTION_STATUSES', 'PROJECT_ROOT', 'SOURCE_LABELS_VI', 'TOPIC_DOMAIN_LABELS_VI', 'VALID_HYPOTHESIS_STATUSES', 'VALID_KINDS', 'VALID_SOURCES', 'VALID_STATUSES', 'VALID_VERIFICATION_STAGES', 'VERIFICATION_METHOD_LABELS_VI', 'VERIFICATION_STAGE_LABELS_VI', '_DB_LOCK', '_VI_STOPWORDS', '_is_real_ab_experiment_ref', 'build_do_not_apply_when', 'build_selection_explanation', 'compute_verification_stage', 'normalize_entry_status', 'normalize_hypothesis_primary_metric', 'normalize_source']
