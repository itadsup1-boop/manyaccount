"""Long-Term AI Knowledge Vault, Contextual RAG Retrieval & Hypothesis Verification.

Upgrades Adsup's self-learning system from ephemeral 14-day playbook overwrites to a
persistent, confidence-scored, semantically searchable knowledge base stored in SQLite
(`data/knowledge_vault.db`):

1. **Long-Term Knowledge Memory (`knowledge_entries`)**:
   - Stores distilled `hook_pattern`, `editorial_rule`, `domain_knowledge`,
     `competitor_insight`, and `anti_pattern` items per channel or `_global`.
   - Reinforces confidence on repeated wins/approvals; decays or archives rules
     that hurt performance instead of silently overwriting past wisdom.
2. **Contextual Hybrid RAG (`retrieve_relevant_knowledge`)**:
   - Matches incoming article/video context against stored knowledge using
     hybrid similarity (Gemini embedding cosine similarity when available +
     Vietnamese token/bigram overlap offline at <2ms) weighted by confidence.
   - Automatically performs **Cross-Channel Transfer Learning** for new /
     cold-start channels (<3 own entries) by borrowing high-confidence global
     and sibling-channel patterns.
3. **Active Knowledge Acquisition (`distill_raw_knowledge`)**:
   - Accepts raw domain docs, editorial guidelines, or viral competitor scripts
     and distills them via Gemini (with clean deterministic offline fallback)
     into structured knowledge cards.
   - Includes `backfill_from_playbooks()` to recover all historical Gemini
     playbooks from `data/ai_learning_playbooks.json` (even before any
     `statistical_fallback` overwrite).
4. **Hypothesis Verification Loop (`learning_hypotheses`)**:
   - Tracks concrete hypotheses (`baseline_value` -> `observed_value` after
     >= 48h or on manual verification), promoting validated rules (`+0.12`
     confidence) and demoting harmful rules (`-0.15` confidence, auto-archive
     below `0.30`).
"""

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

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KNOWLEDGE_DB_PATH = PROJECT_ROOT / "data" / "knowledge_vault.db"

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


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _clean_channel_id(value: Any) -> str:
    raw = str(value or "").strip()
    if raw.lower() in {"_global", "global", "all", "*"}:
        return GLOBAL_CHANNEL_ID
    return raw.lstrip("@").strip() or GLOBAL_CHANNEL_ID


def _norm_text(text: str) -> str:
    s = unicodedata.normalize("NFC", str(text or "")).lower()
    return re.sub(r"\s+", " ", s).strip()


def _strip_accents(text: str) -> str:
    nfd = unicodedata.normalize("NFD", str(text or ""))
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _tokenize_vi(text: str) -> list[str]:
    norm = _norm_text(text)
    tokens = re.findall(r"[0-9a-zA-ZÀ-ỹ]+", norm)
    return [t for t in tokens if len(t) >= 2 and t not in _VI_STOPWORDS]


def _token_and_bigram_set(text: str) -> set[str]:
    toks = _tokenize_vi(text)
    ascii_toks = [_strip_accents(t) for t in toks]
    bag = set(toks) | set(ascii_toks)
    for i in range(len(toks) - 1):
        bag.add(f"{toks[i]} {toks[i + 1]}")
        bag.add(f"{ascii_toks[i]} {ascii_toks[i + 1]}")
    return bag


_EDITORIAL_GENERIC_STOPWORDS = {
    "hook", "mo dau", "dau tien", "3 giay", "2 giay", "giay dau", "giay", "kich ban",
    "khan gia", "nguoi xem", "nguoi nghe", "giu chan", "tuong tac", "binh luan",
    "comment", "share", "view", "trieu view", "viral", "flop", "quy tac", "bai hoc",
    "cong thuc", "ky thuat", "thu phap", "ke chuyen", "tranh", "luon", "uu tien",
    "cau chuyen", "thong tin", "chu de", "noi dung", "chi tiet", "hieu qua",
    "truc dien", "tu nhien", "cu the", "nghich ly", "to mo", "bat ngo", "con so",
    "thong bao", "hanh chinh", "kho khan", "bao chi",
}

# P1 #6: Vietnamese semantic topic domains for strict cross-topic compatibility filtering
TOPIC_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "weather": (
        "thoi tiet", "con bao", "bao lon", "bao so", "sieu bao", "mua bao", "tam bao",
        "ap thap", "mua lon", "mua to", "mua giong", "giong loc", "lu lut", "ngap lut",
        "lu quet", "sat lo", "nang nong", "khong khi lanh", "ret dam", "ret hai",
        "nhiet do", "suong mu", "trieu cuong", "du bao thoi tiet", "thien tai",
        "han han", "mua da", "gio giat", "chim trong nuoc",
    ),
    "real_estate": (
        "bat dong san", "chung cu", "can ho", "nha dat", "dat nen", "so do", "so hong",
        "gia nha", "gia dat", "mua nha", "thue nha", "nha o xa hoi", "du an nha",
        "quy hoach", "moi gioi", "tien thue nha", "nha pho", "biet thu", "dat tho cu",
        "chuyen nhuong dat", "dau gia dat",
    ),
    "finance": (
        "gia vang", "vang sjc", "vang mieng", "vang nhan", "nhan 9999", "chung khoan",
        "vn-index", "co phieu", "lai suat", "ngan hang", "ty gia", "lam phat",
        "trai phieu", "dau tu", "tai chinh", "thue thu nhap", "bhxh", "bao hiem xa hoi",
        "tien gui", "tiet kiem", "khoi ngoai", "doanh nghiep", "ty phu", "bitcoin",
        "tien dien tu", "chuyen khoan", "gia xang", "tien dien",
    ),
    "sports": (
        "bong da", "the thao", "cau thu", "hlv", "huan luyen vien", "ban thang", "ty so",
        "vo dich", "ngoai hang anh", "world cup", "champions league", "u23", "doi tuyen",
        "tran dau", "san co", "phut bu gio", "the do", "phat den", "pickleball",
        "cau long", "bong ro", "tennis", "quan vot", "sea games", "olympic",
        "messi", "ronaldo", "mbappe", "neymar", "yamal", "real madrid", "manchester united",
    ),
    "automotive": (
        "o to", "oto", "xe dien", "xe may", "xe hoi", "vinfast", "gia lan banh",
        "pin xe", "thue pin", "sac dien", "xe xang", "dong co", "showroom",
        "sieu xe", "xe the thao", "ban tai", "suv", "sedan", "land cruiser", "mau xe",
    ),
    "showbiz": (
        "showbiz", "ca si", "dien vien", "nghe si", "hoa hau", "nguoi mau", "idol",
        "am nhac", "bo phim", "dien anh", "hau truong", "tham do", "concert",
        "scandal", "giai tri", "sao viet", "sao han", "mv ca nhac", "rapper",
        "dao dien", "phim chieu rap",
    ),
    "gaming": (
        "game", "esports", "game thu", "streamer", "lien quan", "lien minh", "pubg",
        "valorant", "free fire", "tft", "dau truong chan ly", "rank", "thach dau",
        "vi tuong", "tuong moi", "cam chon tuong", "chieu cuoi", "skin", "nap game",
        "ban game", "fps", "may chu game", "lat keo tran", "cua hang game",
    ),
    "cooking": (
        "nau an", "mon an", "cong thuc nau", "am thuc", "dau bep", "luoc ga", "luoc trung",
        "chien gion", "xao", "kho to", "nuong thit", "gia vi", "nuoc mam", "nguyen lieu",
        "canh chua", "lam banh", "pha tra", "pha ca phe", "bep an", "thit kho",
        "nau pho", "bun bo", "uop thit",
    ),
    "beauty_health": (
        "tham my", "phau thuat tham my", "filler", "botox", "nang mui", "cat mi",
        "hut mo", "da lieu", "cham soc da", "skincare", "nha khoa", "nieng rang",
        "spa", "lam dep", "tai bien tham my", "hoai tu", "tac mach", "ung thu",
        "benh vien", "bac si", "suc khoe", "so cuu", "ran can", "kich ung da", "benh ly",
    ),
    "traffic_law": (
        "giao thong", "vuot den do", "vuot den vang", "nong do con", "csgt", "phat nguoi",
        "nghi dinh", "bang lai", "tai nan giao thong", "un tac", "cao toc", "xe khach",
        "tai xe", "cong an", "phap luat", "khoi to", "bat khan cap", "lua dao", "toa an",
        "chay kho", "chay nha", "cuu hoa",
    ),
    "tech_ai": (
        "tri tue nhan tao", "chatgpt", "gemini", "openai", "nvidia", "iphone", "samsung",
        "dien thoai", "laptop", "chip ban dan", "phan mem", "cong nghe", "bao mat",
        "hacker", "du lieu ca nhan", "mang xa hoi", "thuat toan", "robot",
    ),
}

COMPATIBLE_DOMAIN_PAIRS: set[frozenset[str]] = {
    frozenset({"real_estate", "finance"}),
}

_TOPIC_DOMAIN_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    dom: tuple(
        re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])")
        for kw in keywords
    )
    for dom, keywords in TOPIC_DOMAIN_KEYWORDS.items()
}


def detect_topic_domains(text: str) -> set[str]:
    """Classify Vietnamese text into semantic topic domains using whole-phrase matching."""
    ascii_norm = _strip_accents(_norm_text(text))
    if not ascii_norm:
        return set()
    matched: set[str] = set()
    for dom, patterns in _TOPIC_DOMAIN_PATTERNS.items():
        for pat in patterns:
            if pat.search(ascii_norm):
                matched.add(dom)
                break
    return matched


def _domains_conflict(q_domains: set[str], e_domains: set[str]) -> bool:
    """Return True if query and entry belong to mutually incompatible topic domains."""
    if not q_domains or not e_domains:
        return False
    if q_domains & e_domains:
        return False
    for qd in q_domains:
        for ed in e_domains:
            if frozenset({qd, ed}) in COMPATIBLE_DOMAIN_PAIRS:
                return False
    return True


def _topical_token_and_bigram_set(text: str) -> set[str]:
    """Token/bigram bag stripped of generic editorial buzzwords so unrelated topics don't collide."""
    toks = _tokenize_vi(text)
    ascii_toks = [_strip_accents(t) for t in toks]
    filtered_pairs = [
        (t, at)
        for t, at in zip(toks, ascii_toks)
        if at not in _EDITORIAL_GENERIC_STOPWORDS
    ]
    bag: set[str] = set()
    for t, at in filtered_pairs:
        bag.add(t)
        bag.add(at)
    for i in range(len(filtered_pairs) - 1):
        bg = f"{filtered_pairs[i][0]} {filtered_pairs[i + 1][0]}"
        abg = f"{filtered_pairs[i][1]} {filtered_pairs[i + 1][1]}"
        if abg not in _EDITORIAL_GENERIC_STOPWORDS:
            bag.add(bg)
            bag.add(abg)
    return bag


def _topical_lexical_similarity(query: str, doc: str) -> float:
    q_set = _topical_token_and_bigram_set(query)
    d_set = _topical_token_and_bigram_set(doc)
    if not q_set or not d_set:
        return 0.0
    inter = q_set & d_set
    if not inter:
        return 0.0
    coverage = len(inter) / max(1, min(len(q_set), 14))
    jaccard = len(inter) / max(1, len(q_set | d_set))
    return min(1.0, round(0.65 * min(1.0, coverage) + 0.35 * jaccard, 4))


def _lexical_similarity(query: str, doc: str) -> float:
    q_set = _token_and_bigram_set(query)
    d_set = _token_and_bigram_set(doc)
    if not q_set or not d_set:
        return 0.0
    inter = q_set & d_set
    if not inter:
        return 0.0
    # Emphasize query coverage + Jaccard blend so short specific rules rank well
    coverage = len(inter) / max(1, min(len(q_set), 18))
    jaccard = len(inter) / max(1, len(q_set | d_set))
    return min(1.0, round(0.65 * min(1.0, coverage) + 0.35 * jaccard, 4))


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _calibrate_vector_similarity(raw_cos: float, model_name: str) -> float:
    """Calibrate raw cosine similarity per embedding model so unrelated texts map near 0.0."""
    m = str(model_name or "").strip().lower()
    if m.startswith(("gemini", "text-embedding")):
        # Measured empirically on gemini-embedding-001 (768d) for Vietnamese:
        # unrelated pairs ~0.71-0.76, semantic paraphrases ~0.85-0.91.
        return max(0.0, min(1.0, round((raw_cos - 0.76) / 0.15, 4)))
    if m.startswith("local-vi-semantic"):
        return max(0.0, min(1.0, round((raw_cos - 0.16) / 0.64, 4)))
    return max(0.0, min(1.0, round((raw_cos - 0.20) / 0.70, 4)))


LOCAL_EMBEDDING_MODEL = "local-vi-semantic-v1"
LOCAL_EMBEDDING_DIM = 384

# Explicit Vietnamese semantic concept clusters (maps synonyms & paraphrases to shared axes)
_VI_SEMANTIC_CONCEPTS: tuple[tuple[str, ...], ...] = (
    # Weather / storm / flood / temperature
    ("thoi tiet", "du bao thoi tiet", "khi hau", "thien tai", "mua bao"),
    ("con bao", "bao lon", "bao so", "sieu bao", "ap thap", "ap thap nhiet doi", "gio giat", "giong loc", "do bo"),
    ("mua to", "mua lon", "mua giong", "ngap lut", "ngap sau", "lu lut", "lu quet", "chim trong nuoc", "trieu cuong", "sat lo"),
    ("nang nong", "ret dam", "ret hai", "khong khi lanh", "nhiet do", "suong mu", "mua da"),
    # Real estate / housing / land / pricing
    ("bat dong san", "nha dat", "thi truong nha dat", "moi gioi", "quy hoach", "du an nha"),
    ("chung cu", "can ho", "nha o", "nha pho", "nha o xa hoi", "noi do", "mua nha", "thue nha"),
    ("dat nen", "so do", "so hong", "gia dat", "dat tho cu", "dau gia dat"),
    # Price surge / drop / affordability
    ("tang gia", "tang vot", "leo thang", "dat do", "mat bang gia moi", "tang soc", "vuot dinh", "lap dinh", "ky luc", "kho tiep can"),
    ("giam gia", "giam manh", "giam soc", "ha nhiet", "re hon", "cat lo"),
    # Finance / gold / stocks / banks / consumer wallet
    ("vang", "gia vang", "vang sjc", "vang mieng", "vang nhan", "nhan 9999", "chenh lech mua ban"),
    ("chung khoan", "vn-index", "co phieu", "khoi ngoai", "trai phieu", "dau tu", "thi truong"),
    ("ngan hang", "lai suat", "tiet kiem", "gui tien", "chuyen khoan", "ty gia", "lam phat", "thue", "bhxh"),
    ("tui tien", "thiet hai", "mat trang", "hoa don", "tien dien", "gia xang", "chi phi"),
    # Sports
    ("bong da", "san co", "tran dau", "doi tuyen", "u23", "world cup", "ngoai hang anh", "giai dau"),
    ("cau thu", "hlv", "huan luyen vien", "ban thang", "ty so", "phut bu gio", "vo dich", "phat den"),
    ("pickleball", "cau long", "bong ro", "tennis", "quan vot", "the thao"),
    # Automotive
    ("o to", "oto", "xe hoi", "xe dien", "xe xang", "xe may", "vinfast", "mau xe", "sieu xe"),
    ("gia lan banh", "pin xe", "thue pin", "sac dien", "nuoi xe", "khau hao", "dong co"),
    # Showbiz
    ("showbiz", "ca si", "dien vien", "nghe si", "hoa hau", "idol", "nguoi noi tieng", "sao viet", "sao han"),
    ("am nhac", "bo phim", "hau truong", "tham do", "concert", "scandal", "giai tri", "mv"),
    # Gaming
    ("game", "esports", "game thu", "streamer", "lien quan", "lien minh", "pubg", "valorant", "free fire"),
    ("rank", "thach dau", "tuong", "chieu cuoi", "skin", "lat keo", "nap game"),
    # Cooking / food
    ("nau an", "mon an", "am thuc", "dau bep", "cong thuc nau", "bep an", "thuc don"),
    ("luoc", "chien", "xao", "nuong", "kho", "uop", "gia vi", "nuoc mam", "nguyen lieu", "thit ga", "luoc ga", "da gion", "thom ngon"),
    # Beauty & health
    ("tham my", "phau thuat", "filler", "botox", "nang mui", "spa", "lam dep", "da lieu", "cham soc da", "nha khoa"),
    ("tai bien", "hoai tu", "tac mach", "bien chung", "ung thu", "benh vien", "bac si", "suc khoe", "so cuu", "kich ung"),
    # Traffic / law / safety
    ("giao thong", "un tac", "gio cao diem", "tuyen duong", "cao toc", "tai nan", "tai xe"),
    ("vuot den do", "vuot den vang", "nong do con", "csgt", "phat nguoi", "muc phat", "nghi dinh", "bang lai"),
    ("cong an", "phap luat", "khoi to", "bat khan cap", "lua dao", "toa an", "chay kho", "cuu hoa"),
    # Tech & AI
    ("tri tue nhan tao", "chatgpt", "gemini", "openai", "nvidia", "chip", "robot", "cong nghe"),
    ("iphone", "samsung", "dien thoai", "laptop", "phan mem", "bao mat", "hacker", "du lieu"),
    # Storytelling / editorial craft concepts (kept separate from niche topics)
    ("nghich ly", "be nguoc ky vong", "phan truc giac", "tuong nhung"),
    ("open loop", "nut that", "cau hoi mo", "diem mu thong tin", "treo cau hoi"),
    ("xung dot", "tranh luan", "gay tranh cai", "hai phe"),
    ("canh bao", "rui ro", "sai lam", "ngo nhan", "vach tran"),
    ("van pr", "thong cao", "nien bieu", "ta canh", "tuong thuat"),
)

_CONCEPT_PATTERNS: tuple[tuple[re.Pattern[str], ...], ...] = tuple(
    tuple(re.compile(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])") for phrase in cluster)
    for cluster in _VI_SEMANTIC_CONCEPTS
)


def compute_local_semantic_embedding(text: str, *, dim: int = LOCAL_EMBEDDING_DIM) -> list[float]:
    """Deterministic offline 384-d L2-normalized semantic vector for Vietnamese text.

    Balances explicit Vietnamese synonym/concept axes (first 36 dims, 61% energy when present)
    with signed feature hashing of topical tokens & bigrams across 348 dims so paraphrases
    with different surface words share high cosine similarity while unrelated texts stay near 0.
    """
    clean = _strip_accents(_norm_text(text))
    if not clean:
        return []
    concept_slots = min(len(_CONCEPT_PATTERNS), dim // 2)
    c_vec = [0.0] * concept_slots
    for idx in range(concept_slots):
        hits = 0
        for pat in _CONCEPT_PATTERNS[idx]:
            if pat.search(clean):
                hits += 1
        if hits:
            c_vec[idx] = math.log1p(hits)

    hash_span = max(1, int(dim) - concept_slots)
    h_vec = [0.0] * hash_span
    topical = _topical_token_and_bigram_set(text)
    for tok in topical:
        at = _strip_accents(tok)
        if at != tok:
            continue
        weight = 1.4 if " " in at else 1.0
        digest = hashlib.blake2b(f"t:{at}".encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "little") % hash_span
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        h_vec[bucket] += sign * weight

    c_norm = math.sqrt(sum(v * v for v in c_vec))
    h_norm = math.sqrt(sum(v * v for v in h_vec))
    if c_norm <= 1e-12 and h_norm <= 1e-12:
        return []

    vec = [0.0] * int(dim)
    if c_norm > 1e-12 and h_norm > 1e-12:
        c_scale = 0.78 / c_norm
        h_scale = 0.62578 / h_norm  # 0.78^2 + 0.62578^2 == 1.0
        for i, v in enumerate(c_vec):
            vec[i] = round(v * c_scale, 6)
        for i, v in enumerate(h_vec):
            vec[concept_slots + i] = round(v * h_scale, 6)
    elif c_norm > 1e-12:
        for i, v in enumerate(c_vec):
            vec[i] = round(v / c_norm, 6)
    else:
        for i, v in enumerate(h_vec):
            vec[concept_slots + i] = round(v / h_norm, 6)
    return vec


def _fingerprint(channel_id: str, kind: str, content: str) -> str:
    base = f"{channel_id.lower()}|{kind.lower()}|{_strip_accents(_norm_text(content))}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def _embeddings_enabled_in_env() -> bool:
    flag = str(os.environ.get("KNOWLEDGE_VAULT_EMBEDDINGS", "on")).strip().lower()
    return flag not in {"0", "false", "off", "no"}


def _get_gemini_api_key() -> str:
    key = str(os.environ.get("GEMINI_API_KEY") or "").strip()
    if key:
        return key
    env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                s = line.strip()
                if s.startswith("GEMINI_API_KEY="):
                    val = s.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except Exception:
            pass
    return ""


def compute_entry_embedding(
    text: str,
    *,
    allow_network: bool = True,
    allow_local_fallback: bool = True,
    max_retries: int = 3,
    embed_fn: Callable[[str], list[float] | None] | None = None,
) -> tuple[list[float] | None, str, str]:
    """Compute a normalized semantic embedding with retry & deterministic fallback.

    Returns `(vector_or_none, model_name, error_message)`.
    """
    clean = re.sub(r"\s+", " ", str(text or "")).strip()[:1600]
    if not clean:
        return None, "", "empty_text"

    # 1. Injectable embedder (used by tests or custom backends) with retry
    if embed_fn is not None:
        last_err = ""
        for attempt in range(max(1, int(max_retries))):
            try:
                raw = embed_fn(clean)
                if raw is not None:
                    vals = raw.tolist() if hasattr(raw, "tolist") else list(raw)
                    if len(vals) >= 4:
                        norm = math.sqrt(sum(float(x) * float(x) for x in vals))
                        if norm > 1e-12:
                            return [round(float(x) / norm, 6) for x in vals], "custom-embedding", ""
                last_err = "empty_embedding"
            except Exception as exc:
                last_err = str(exc)[:200]
            if attempt + 1 < max(1, int(max_retries)):
                continue
        return None, "", last_err or "custom_embedding_failed"

    # 2. Primary production embedder: Gemini `gemini-embedding-001` (768d) with backoff retry
    gemini_err = ""
    if allow_network and _embeddings_enabled_in_env() and _get_gemini_api_key():
        try:
            from shared.core.dedup.semantic_vector_db import (
                DEFAULT_EMBEDDING_MODEL,
                compute_gemini_embedding_with_retry,
            )

            vec_arr, err = compute_gemini_embedding_with_retry(clean, max_retries=max_retries)
            if vec_arr is not None:
                return [round(float(x), 6) for x in vec_arr.tolist()], DEFAULT_EMBEDDING_MODEL, ""
            gemini_err = err or "gemini_embedding_failed"
        except Exception as exc:
            gemini_err = str(exc)[:200]

    # 3. Deterministic local semantic embedding fallback (works 100% offline / CI)
    if allow_local_fallback:
        local_vec = compute_local_semantic_embedding(clean)
        if local_vec:
            return local_vec, LOCAL_EMBEDDING_MODEL, ""

    return None, "", gemini_err or "embedding_unavailable"


def _try_compute_embedding(text: str, *, allow_network: bool = False) -> list[float] | None:
    """Backward-compatible wrapper returning an embedding vector or None."""
    vec, _model, _err = compute_entry_embedding(
        text,
        allow_network=allow_network,
        allow_local_fallback=True,
        max_retries=2,
    )
    return vec


# ------------------------------------------------------------------
# P1 #8 & #9: Provenance Helpers & Multi-Component Trust Scoring
# ------------------------------------------------------------------
_REPUTABLE_PUBLISHERS = (
    "vnexpress", "tuoitre", "dantri", "cafef", "thanhnien", "vietnamnet",
    "vtv", "vov", "baochinhphu", "nhandan", "nld", "tienphong", "sggp",
)


def _infer_publisher_name(
    *,
    publisher_name: str = "",
    source_url: str = "",
    source: str = "operator_note",
    channel_id: str = "",
) -> str:
    clean_pub = re.sub(r"\s+", " ", str(publisher_name or "")).strip()[:120]
    if clean_pub:
        return clean_pub
    clean_url = str(source_url or "").strip()
    if clean_url.startswith(("http://", "https://")):
        parsed = urllib.parse.urlsplit(clean_url)
        host = parsed.netloc.lower().removeprefix("www.")
        if "tiktok.com" in host:
            m = re.search(r"/@([A-Za-z0-9._-]+)", parsed.path)
            return f"TikTok @{m.group(1)}" if m else "TikTok"
        if "youtube.com" in host or "youtu.be" in host:
            return "YouTube"
        if "trends.google.com" in host:
            return "Google Trends VN"
        if host:
            return host
    src = normalize_source(source)
    if src == "operator_note":
        return "Biên tập viên Adsup"
    if src == "critic_generated":
        return f"Hermes Critic ({channel_id})" if channel_id else "Hermes Critic"
    if src == "experiment_result":
        return f"Thử nghiệm A/B ({channel_id})" if channel_id else "Thử nghiệm A/B"
    if src == "trend_signal":
        return "Google Trends VN"
    if src == "competitor_video":
        return "Kênh đối thủ"
    return "Nguồn bài báo"


def _default_verification_method(
    *,
    verification_method: str = "",
    status: str = "proposed",
    source: str = "operator_note",
    ab_test_passed: bool = False,
) -> str:
    clean = re.sub(r"\s+", " ", str(verification_method or "")).strip()
    if clean:
        return clean[:80]
    if ab_test_passed or source == "experiment_result" or status == "validated":
        return "ab_hypothesis_test"
    if status == "approved":
        return "operator_review" if source != "operator_note" else "operator_authored"
    if source == "critic_generated":
        return "unverified_critic_proposal"
    return "unverified_observation"


def compute_source_quality(
    source: str,
    *,
    publisher_name: str = "",
    source_url: str = "",
) -> float:
    """Intrinsic credibility of the source provenance (independent of empirical proof!)."""
    src = normalize_source(source)
    base_map = {
        "experiment_result": 0.92,
        "operator_note": 0.85,
        "publisher_article": 0.72,
        "critic_generated": 0.66,
        "trend_signal": 0.60,
        "competitor_video": 0.56,
    }
    score = base_map.get(src, 0.60)
    hay = _strip_accents(f"{publisher_name} {source_url}").lower()
    if src == "publisher_article" and any(pub in hay for pub in _REPUTABLE_PUBLISHERS):
        score = min(0.84, score + 0.06)
    return round(max(0.10, min(0.98, score)), 3)


def compute_empirical_support(
    *,
    wins_count: int = 0,
    losses_count: int = 0,
    empirical_count: int = 0,
    status: str = "",
    source: str = "",
    ab_test_passed: bool = False,
) -> float:
    """Normalized [0.0, 1.0] empirical proof score from real tests/experiments ONLY.

    P1 #9 invariant: Untested entries MUST have empirical_support == 0.0 even when
    source_quality is very high (e.g., trusted operator_note or reputable newspaper).
    """
    eff_tests = max(
        int(empirical_count or 0),
        int(wins_count or 0),
        1 if (ab_test_passed or source == "experiment_result" or status == "validated") else 0,
    )
    if eff_tests <= 0:
        return 0.0
    # Concave saturation curve: 1->0.45, 2->0.68, 3->0.81, 4->0.89, 5+->0.94..0.98
    pos = 1.0 - math.exp(-0.60 * eff_tests)
    penalty = max(0, int(losses_count or 0)) * 0.14
    return round(max(0.0, min(0.98, pos - penalty)), 3)


def compute_freshness(
    timestamp_iso: str,
    *,
    source: str = "operator_note",
    tags: list[str] | tuple[str, ...] = (),
    now_dt: datetime | None = None,
) -> float:
    """Exponential time-decay freshness score in [0.15, 1.0]."""
    raw = str(timestamp_iso or "").strip()
    if not raw:
        return 0.70
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except Exception:
        return 0.70
    ref = now_dt or datetime.now(timezone.utc)
    age_days = max(0.0, (ref - dt).total_seconds() / 86400.0)
    src = normalize_source(source)
    tag_set = {str(t).strip().lower() for t in tags}
    if "craft_curriculum" in tag_set:
        half_life = 240.0
    elif src == "trend_signal":
        half_life = 14.0
    elif src == "experiment_result":
        half_life = 90.0
    elif src == "operator_note":
        half_life = 180.0
    else:
        half_life = 45.0
    score = math.exp(-math.log(2.0) * (age_days / half_life))
    return round(max(0.15, min(1.0, score)), 3)


def compute_final_priority(
    *,
    source_quality: float,
    empirical_support: float,
    context_relevance: float,
    freshness: float,
    scope_weight: float = 1.0,
    has_query: bool = True,
) -> float:
    """Decomposed priority score separating source quality, empirical proof, relevance, and freshness."""
    sq = max(0.0, min(1.0, float(source_quality)))
    es = max(0.0, min(1.0, float(empirical_support)))
    cr = max(0.0, min(1.0, float(context_relevance)))
    fr = max(0.0, min(1.0, float(freshness)))
    if has_query:
        raw = (0.48 * cr) + (0.24 * es) + (0.16 * sq) + (0.12 * fr)
    else:
        raw = (0.45 * es) + (0.35 * sq) + (0.20 * fr)
    return round(max(0.0, min(1.0, raw * float(scope_weight))), 4)


class KnowledgeVault:
    """Persistent SQLite store for long-term AI knowledge, RAG retrieval, and hypotheses."""

    def __init__(self, db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with _DB_LOCK, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT UNIQUE NOT NULL,
                    channel_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    example_text TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT 'operator_note',
                    confidence REAL NOT NULL DEFAULT 0.70,
                    wins_count INTEGER NOT NULL DEFAULT 0,
                    losses_count INTEGER NOT NULL DEFAULT 0,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'proposed',
                    embedding_json TEXT NOT NULL DEFAULT '',
                    embedding_model TEXT NOT NULL DEFAULT '',
                    embedding_dim INTEGER NOT NULL DEFAULT 0,
                    embedding_status TEXT NOT NULL DEFAULT 'pending',
                    embedding_error TEXT NOT NULL DEFAULT '',
                    embedding_retries INTEGER NOT NULL DEFAULT 0,
                    embedding_updated_at TEXT NOT NULL DEFAULT '',
                    evidence_keys_json TEXT NOT NULL DEFAULT '[]',
                    evidence_channels_json TEXT NOT NULL DEFAULT '[]',
                    observation_count INTEGER NOT NULL DEFAULT 1,
                    source_quality REAL NOT NULL DEFAULT 0.65,
                    empirical_support REAL NOT NULL DEFAULT 0.0,
                    empirical_support_count INTEGER NOT NULL DEFAULT 0,
                    duplicate_count INTEGER NOT NULL DEFAULT 0,
                    source_url TEXT NOT NULL DEFAULT '',
                    publisher_name TEXT NOT NULL DEFAULT '',
                    published_at TEXT NOT NULL DEFAULT '',
                    evidence_excerpt TEXT NOT NULL DEFAULT '',
                    related_videos_json TEXT NOT NULL DEFAULT '[]',
                    related_experiments_json TEXT NOT NULL DEFAULT '[]',
                    verification_method TEXT NOT NULL DEFAULT 'unverified_observation',
                    last_seen_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_verified_at TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_ke_channel_status
                    ON knowledge_entries(channel_id, status);
                CREATE INDEX IF NOT EXISTS idx_ke_kind
                    ON knowledge_entries(kind);

                CREATE TABLE IF NOT EXISTS learning_hypotheses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT NOT NULL,
                    hypothesis TEXT NOT NULL,
                    target_metric TEXT NOT NULL DEFAULT 'median_watch_percentage',
                    baseline_value REAL,
                    observed_value REAL,
                    delta_pct REAL,
                    status TEXT NOT NULL DEFAULT 'collecting_data',
                    linked_entry_id INTEGER,
                    experiment_id TEXT NOT NULL DEFAULT '',
                    tested_variable TEXT NOT NULL DEFAULT '',
                    story_type TEXT NOT NULL DEFAULT '',
                    control_count INTEGER NOT NULL DEFAULT 0,
                    treatment_count INTEGER NOT NULL DEFAULT 0,
                    min_sample_per_arm INTEGER NOT NULL DEFAULT 30,
                    control_video_ids_json TEXT NOT NULL DEFAULT '[]',
                    treatment_video_ids_json TEXT NOT NULL DEFAULT '[]',
                    secondary_metrics_json TEXT NOT NULL DEFAULT '{}',
                    provisional_report_json TEXT NOT NULL DEFAULT '{}',
                    min_wait_hours INTEGER NOT NULL DEFAULT 48,
                    evidence_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    evaluated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_lh_channel_status
                    ON learning_hypotheses(channel_id, status);

                CREATE TABLE IF NOT EXISTS knowledge_ingest_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_label TEXT NOT NULL DEFAULT '',
                    entries_created INTEGER NOT NULL DEFAULT 0,
                    entries_reinforced INTEGER NOT NULL DEFAULT 0,
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for existing DBs (P0 & P1 columns)
            cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(knowledge_entries)").fetchall()
            }
            migrations: list[tuple[str, str]] = [
                ("evidence_keys_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("evidence_channels_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("observation_count", "INTEGER NOT NULL DEFAULT 1"),
                ("source_quality", "REAL NOT NULL DEFAULT 0.65"),
                ("empirical_support", "REAL NOT NULL DEFAULT 0.0"),
                ("empirical_support_count", "INTEGER NOT NULL DEFAULT 0"),
                ("duplicate_count", "INTEGER NOT NULL DEFAULT 0"),
                ("last_seen_at", "TEXT NOT NULL DEFAULT ''"),
                ("embedding_model", "TEXT NOT NULL DEFAULT ''"),
                ("embedding_dim", "INTEGER NOT NULL DEFAULT 0"),
                ("embedding_status", "TEXT NOT NULL DEFAULT 'pending'"),
                ("embedding_error", "TEXT NOT NULL DEFAULT ''"),
                ("embedding_retries", "INTEGER NOT NULL DEFAULT 0"),
                ("embedding_updated_at", "TEXT NOT NULL DEFAULT ''"),
                ("source_url", "TEXT NOT NULL DEFAULT ''"),
                ("publisher_name", "TEXT NOT NULL DEFAULT ''"),
                ("published_at", "TEXT NOT NULL DEFAULT ''"),
                ("evidence_excerpt", "TEXT NOT NULL DEFAULT ''"),
                ("related_videos_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("related_experiments_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("verification_method", "TEXT NOT NULL DEFAULT 'unverified_observation'"),
            ]
            for col_name, col_def in migrations:
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE knowledge_entries ADD COLUMN {col_name} {col_def}")
            conn.execute(
                "UPDATE knowledge_entries SET last_seen_at = updated_at WHERE last_seen_at = ''"
            )

            # Safe schema migration for learning_hypotheses (P2 #10-#14 columns)
            lh_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(learning_hypotheses)").fetchall()
            }
            lh_migrations: list[tuple[str, str]] = [
                ("experiment_id", "TEXT NOT NULL DEFAULT ''"),
                ("tested_variable", "TEXT NOT NULL DEFAULT ''"),
                ("story_type", "TEXT NOT NULL DEFAULT ''"),
                ("control_count", "INTEGER NOT NULL DEFAULT 0"),
                ("treatment_count", "INTEGER NOT NULL DEFAULT 0"),
                ("min_sample_per_arm", "INTEGER NOT NULL DEFAULT 30"),
                ("control_video_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("treatment_video_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("secondary_metrics_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("provisional_report_json", "TEXT NOT NULL DEFAULT '{}'"),
            ]
            for col_name, col_def in lh_migrations:
                if col_name not in lh_cols:
                    conn.execute(f"ALTER TABLE learning_hypotheses ADD COLUMN {col_name} {col_def}")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_lh_experiment ON learning_hypotheses(experiment_id)"
            )

    @staticmethod
    def _parse_json_str_list(raw: Any) -> list[str]:
        try:
            parsed = json.loads(raw or "[]")
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
        return []

    @classmethod
    def _row_to_entry(cls, row: sqlite3.Row) -> dict[str, Any]:
        row_keys = set(row.keys())
        tags = cls._parse_json_str_list(row["tags_json"])
        ev_keys = cls._parse_json_str_list(row["evidence_keys_json"]) if "evidence_keys_json" in row_keys else []
        ev_channels = cls._parse_json_str_list(row["evidence_channels_json"]) if "evidence_channels_json" in row_keys else []
        related_videos = cls._parse_json_str_list(row["related_videos_json"]) if "related_videos_json" in row_keys else []
        related_experiments = cls._parse_json_str_list(row["related_experiments_json"]) if "related_experiments_json" in row_keys else []

        cid = str(row["channel_id"])
        source = str(row["source"] or "operator_note")
        status = str(row["status"] or "proposed")
        wins = int(row["wins_count"] or 0)
        losses = int(row["losses_count"] or 0)
        obs_count = int(row["observation_count"] or 1) if "observation_count" in row_keys else 1
        emp_count = int(row["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0
        raw_emp = float(row["empirical_support"] or 0.0) if "empirical_support" in row_keys else 0.0
        # Backward compat if an old row stored integer count > 1 in empirical_support
        if raw_emp > 1.0:
            emp_count = max(emp_count, int(round(raw_emp)))
            emp_score = compute_empirical_support(
                wins_count=wins,
                losses_count=losses,
                empirical_count=emp_count,
                status=status,
                source=source,
            )
        else:
            emp_score = round(max(0.0, min(1.0, raw_emp)), 3)

        source_url = str(row["source_url"] or "") if "source_url" in row_keys else ""
        publisher_name = (
            str(row["publisher_name"] or "")
            if "publisher_name" in row_keys and str(row["publisher_name"] or "").strip()
            else _infer_publisher_name(source_url=source_url, source=source, channel_id=cid)
        )
        published_at = (
            str(row["published_at"] or "")
            if "published_at" in row_keys and str(row["published_at"] or "").strip()
            else str(row["created_at"] or "")
        )
        evidence_excerpt = (
            str(row["evidence_excerpt"] or "")
            if "evidence_excerpt" in row_keys and str(row["evidence_excerpt"] or "").strip()
            else str(row["example_text"] or row["content"] or "")[:240]
        )
        verification_method = (
            str(row["verification_method"] or "")
            if "verification_method" in row_keys and str(row["verification_method"] or "").strip()
            else _default_verification_method(status=status, source=source)
        )

        raw_sq = float(row["source_quality"] or 0.0) if "source_quality" in row_keys else 0.0
        source_quality = (
            round(raw_sq, 3)
            if raw_sq > 0.0
            else compute_source_quality(source, publisher_name=publisher_name, source_url=source_url)
        )
        freshness_ref = str(row["last_verified_at"] or published_at or row["updated_at"] or "")
        freshness = compute_freshness(freshness_ref, source=source, tags=tags)
        final_priority = compute_final_priority(
            source_quality=source_quality,
            empirical_support=emp_score,
            context_relevance=0.0,
            freshness=freshness,
            has_query=False,
        )

        dup_count = int(row["duplicate_count"] or 0) if "duplicate_count" in row_keys else 0
        last_seen = str(row["last_seen_at"] or row["updated_at"] or "") if "last_seen_at" in row_keys else str(row["updated_at"] or "")
        emb_raw = str(row["embedding_json"] or "")
        emb_model = str(row["embedding_model"] or "") if "embedding_model" in row_keys else ""
        emb_dim = int(row["embedding_dim"] or 0) if "embedding_dim" in row_keys else 0
        emb_status = str(row["embedding_status"] or ("ready" if emb_raw else "pending")) if "embedding_status" in row_keys else ("ready" if emb_raw else "pending")
        emb_error = str(row["embedding_error"] or "") if "embedding_error" in row_keys else ""
        emb_retries = int(row["embedding_retries"] or 0) if "embedding_retries" in row_keys else 0
        emb_updated = str(row["embedding_updated_at"] or "") if "embedding_updated_at" in row_keys else ""

        verif_info = compute_verification_stage(
            status=status,
            source=source,
            verification_method=verification_method,
            related_experiments=related_experiments,
            related_videos=related_videos,
            empirical_support=emp_score,
            channel_id=cid,
            wins_count=wins,
            losses_count=losses,
            confidence=round(float(row["confidence"] or 0.0), 3),
        )
        entry_dict: dict[str, Any] = {
            "id": int(row["id"]),
            "channel_id": cid,
            "kind": str(row["kind"]),
            "title": str(row["title"]),
            "content": str(row["content"]),
            "example_text": str(row["example_text"] or ""),
            "tags": tags,
            "source": source,
            "confidence": round(float(row["confidence"] or 0.0), 3),
            # P1 #9: Decomposed trust & priority scores
            "source_quality": source_quality,
            "empirical_support": emp_score,
            "empirical_support_count": emp_count,
            "context_relevance": 0.0,
            "freshness": freshness,
            "final_priority": final_priority,
            # P5 #23: Explicit 5-state verification classification (never conflate signals with proven results)
            "verification_stage": verif_info["verification_stage"],
            "verification_label": verif_info["verification_label"],
            "is_experiment_verified": verif_info["is_experiment_verified"],
            "operator_approved": verif_info["operator_approved"],
            "has_ab_evidence": verif_info["has_ab_evidence"],
            # P0 #2 metrics
            "wins_count": wins,
            "losses_count": losses,
            "usage_count": int(row["usage_count"] or 0),
            "observation_count": obs_count,
            "duplicate_count": dup_count,
            "evidence_count": len(ev_keys),
            "evidence_channels": ev_channels,
            # P1 #8: Full provenance & evidence
            "source_url": source_url,
            "publisher_name": publisher_name,
            "published_at": published_at,
            "evidence_excerpt": evidence_excerpt,
            "related_videos": related_videos,
            "related_experiments": related_experiments,
            "verification_method": verification_method,
            # P1 #7: Embedding metadata
            "has_embedding": bool(emb_raw and emb_status == "ready"),
            "embedding_model": emb_model,
            "embedding_dim": emb_dim,
            "embedding_status": emb_status,
            "embedding_error": emb_error,
            "embedding_retries": emb_retries,
            "embedding_updated_at": emb_updated,
            "status": status,
            "created_at": str(row["created_at"] or ""),
            "updated_at": str(row["updated_at"] or ""),
            "last_seen_at": last_seen,
            "last_verified_at": str(row["last_verified_at"] or ""),
        }
        entry_domains = (
            set()
            if "craft_curriculum" in tags
            else detect_topic_domains(f"{entry_dict['title']} {entry_dict['content']} {' '.join(tags)}")
        )
        entry_dict["topic_domains"] = sorted(entry_domains)
        entry_dict["do_not_apply_when"] = build_do_not_apply_when(
            entry_dict,
            domains=entry_domains,
            verification_info=verif_info,
            scope="global" if cid == GLOBAL_CHANNEL_ID else "channel",
        )
        return entry_dict

    @classmethod
    def _parse_json_dict(cls, raw: Any) -> dict[str, Any]:
        try:
            parsed = json.loads(raw or "{}")
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
        return {}

    @classmethod
    def _row_to_hypothesis(cls, row: sqlite3.Row) -> dict[str, Any]:
        row_keys = set(row.keys())
        hyp_id = int(row["id"])
        linked_entry_id = int(row["linked_entry_id"]) if row["linked_entry_id"] is not None else None
        exp_id = str(row["experiment_id"] or "").strip() if "experiment_id" in row_keys else ""
        tested_var = str(row["tested_variable"] or "").strip() if "tested_variable" in row_keys else ""
        story_type = str(row["story_type"] or "").strip() if "story_type" in row_keys else ""
        min_sample = max(
            MIN_HYPOTHESIS_SAMPLE_PER_ARM,
            int(row["min_sample_per_arm"] or MIN_HYPOTHESIS_SAMPLE_PER_ARM)
            if "min_sample_per_arm" in row_keys
            else MIN_HYPOTHESIS_SAMPLE_PER_ARM,
        )
        ctrl_cnt = int(row["control_count"] or 0) if "control_count" in row_keys else 0
        trt_cnt = int(row["treatment_count"] or 0) if "treatment_count" in row_keys else 0
        ctrl_vids = (
            cls._parse_json_str_list(row["control_video_ids_json"])
            if "control_video_ids_json" in row_keys
            else []
        )
        trt_vids = (
            cls._parse_json_str_list(row["treatment_video_ids_json"])
            if "treatment_video_ids_json" in row_keys
            else []
        )
        secondary_metrics = (
            cls._parse_json_dict(row["secondary_metrics_json"])
            if "secondary_metrics_json" in row_keys
            else {}
        )
        provisional_report = (
            cls._parse_json_dict(row["provisional_report_json"])
            if "provisional_report_json" in row_keys
            else {}
        )
        raw_status = str(row["status"] or "collecting_data").strip().lower()
        status = "collecting_data" if raw_status == "active" else raw_status
        primary_metric = str(row["target_metric"] or "median_watch_percentage")
        baseline_val = (
            round(float(row["baseline_value"]), 3)
            if row["baseline_value"] is not None
            else None
        )
        observed_val = (
            round(float(row["observed_value"]), 3)
            if row["observed_value"] is not None
            else None
        )
        delta_val = (
            round(float(row["delta_pct"]), 3)
            if row["delta_pct"] is not None
            else None
        )
        return {
            "id": hyp_id,
            "hypothesis_id": hyp_id,
            "knowledge_id": linked_entry_id,
            "channel_id": str(row["channel_id"]),
            "hypothesis": str(row["hypothesis"]),
            "target_metric": primary_metric,
            "primary_metric": primary_metric,
            "baseline_value": baseline_val,
            "observed_value": observed_val,
            "delta_pct": delta_val,
            "status": status,
            "linked_entry_id": linked_entry_id,
            "experiment_id": exp_id,
            "tested_variable": tested_var,
            "story_type": story_type,
            "control_count": ctrl_cnt,
            "treatment_count": trt_cnt,
            "min_sample_per_arm": min_sample,
            "missing_control": max(0, min_sample - ctrl_cnt),
            "missing_treatment": max(0, min_sample - trt_cnt),
            "control_video_ids": ctrl_vids,
            "treatment_video_ids": trt_vids,
            "secondary_metrics": secondary_metrics,
            "provisional_report": provisional_report,
            "linkage_chain": {
                "knowledge_id": linked_entry_id,
                "hypothesis_id": hyp_id,
                "experiment_id": exp_id or None,
                "control_videos": ctrl_vids,
                "treatment_videos": trt_vids,
                "result": status,
            },
            "min_wait_hours": int(row["min_wait_hours"] or 48),
            "evidence_note": str(row["evidence_note"] or ""),
            "created_at": str(row["created_at"] or ""),
            "evaluated_at": str(row["evaluated_at"] or ""),
        }

    # ------------------------------------------------------------------
    # Knowledge Entry CRUD & Evidence-Backed Reinforcement
    # ------------------------------------------------------------------
    def upsert_entry(
        self,
        *,
        channel_id: str,
        kind: str,
        content: str,
        title: str = "",
        example_text: str = "",
        tags: list[str] | None = None,
        source: str = "operator_note",
        confidence: float | None = None,
        status: str | None = None,
        evidence_key: str = "",
        independent_evidence: bool = False,
        ab_test_passed: bool = False,
        approved_by_operator: bool = False,
        allow_embedding: bool = False,
        allow_local_embedding_fallback: bool = True,
        embed_fn: Callable[[str], list[float] | None] | None = None,
        source_url: str = "",
        publisher_name: str = "",
        published_at: str = "",
        evidence_excerpt: str = "",
        related_videos: list[str] | None = None,
        related_experiments: list[str] | None = None,
        verification_method: str = "",
    ) -> tuple[dict[str, Any], bool]:
        """Insert a new knowledge entry or update an existing one without inflating duplicate syncs.

        P0 & P1 Rules enforced:
        - P0 #1: New AI/harvested lessons start as `proposed` (Critic) or `testing` (observations).
          ONLY `validated` (A/B tested) or `approved` (human operator approved) entries can enter
          production prompts. Hermes NEVER self-transitions entries to `approved`.
        - P0 #2: Duplicate re-syncs NEVER increase `wins_count`, `confidence`, or `empirical_support`;
          they ONLY update `last_seen_at` and increment `duplicate_count`.
        - P0 #4/#5: Canonical 6-source classification; competitor insights never go directly to `_global`.
        - P1 #7: Automatically generates & refreshes semantic embeddings (Gemini / local fallback).
        - P1 #8: Records full provenance (`source_url`, `publisher_name`, `published_at`,
          `evidence_excerpt`, `related_videos`, `related_experiments`, `verification_method`).
        - P1 #9: Decomposes `source_quality`, `empirical_support` (0.0 when untested!), `freshness`,
          and `final_priority`.
        """
        cid = _clean_channel_id(channel_id)
        clean_kind = str(kind or "editorial_rule").strip().lower()
        if clean_kind not in VALID_KINDS:
            clean_kind = "editorial_rule"
        clean_source = normalize_source(source)
        clean_content = re.sub(r"\s+", " ", str(content or "")).strip()
        if len(clean_content) < 6:
            raise ValueError("Nội dung tri thức quá ngắn (tối thiểu 6 ký tự).")
        clean_title = re.sub(r"\s+", " ", str(title or "")).strip() or clean_content[:72]
        clean_example = re.sub(r"\s+", " ", str(example_text or "")).strip()
        clean_tags = list(
            dict.fromkeys(str(t).strip().lower() for t in (tags or []) if str(t).strip())
        )[:12]

        # P3 #17: For competitor videos, store ONLY editorial patterns (hook structure, pacing,
        # layout, technique) — NEVER raw long transcripts or verbatim competitor captions!
        if clean_source == "competitor_video":
            from shared.core.quality.originality_guard import looks_like_raw_competitor_dialogue

            is_raw_copy, copy_reason = looks_like_raw_competitor_dialogue(clean_content)
            if is_raw_copy:
                raise ValueError(
                    "P3 #17: Kho chỉ lưu pattern kỹ thuật (cấu trúc hook, nhịp kể, bố cục, kỹ thuật), "
                    f"không lưu nguyên lời thoại dài hoặc caption đối thủ ({copy_reason})."
                )
            if clean_example:
                ex_raw, _ = looks_like_raw_competitor_dialogue(clean_example)
                if ex_raw or len(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", clean_example)) > 26:
                    clean_example = ""
                else:
                    clean_example = clean_example[:160]
            if "pattern_only" not in clean_tags and len(clean_tags) < 12:
                clean_tags.append("pattern_only")

        # P0 #5: Competitor video observations must NOT go directly into `_global`
        requested_global_competitor = (
            clean_source == "competitor_video"
            and cid == GLOBAL_CHANNEL_ID
            and not ab_test_passed
        )
        if requested_global_competitor:
            cid = COMPETITOR_STAGING_CHANNEL_ID

        # P0 #1 & #5: Strict status assignment — Hermes NEVER self-approves!
        is_operator_authorized = bool(approved_by_operator or clean_source == "operator_note")
        req_status = normalize_entry_status(status)
        if req_status is None:
            if ab_test_passed or clean_source == "experiment_result":
                clean_status = "validated"
            elif is_operator_authorized:
                clean_status = "approved"
            elif clean_source == "critic_generated":
                clean_status = "proposed"
            else:
                clean_status = "testing"
        else:
            clean_status = req_status
            if clean_status == "approved" and not is_operator_authorized:
                clean_status = "proposed" if clean_source == "critic_generated" else "testing"
            if clean_status == "validated" and not (
                ab_test_passed or clean_source == "experiment_result" or is_operator_authorized
            ):
                clean_status = "testing"
            if requested_global_competitor and clean_status in PRODUCTION_STATUSES:
                clean_status = "testing"

        now = _utc_now()
        clean_url = str(source_url or "").strip()[:500]
        clean_pub = _infer_publisher_name(
            publisher_name=publisher_name,
            source_url=clean_url,
            source=clean_source,
            channel_id=cid,
        )
        clean_pub_at = str(published_at or "").strip()[:64] or now
        raw_excerpt = re.sub(r"\s+", " ", str(evidence_excerpt or "")).strip()
        if clean_source == "competitor_video":
            from shared.core.quality.originality_guard import looks_like_raw_competitor_dialogue

            if raw_excerpt and looks_like_raw_competitor_dialogue(raw_excerpt)[0]:
                raw_excerpt = ""
            clean_excerpt = (
                raw_excerpt[:220]
                if raw_excerpt
                else f"Pattern cấu trúc từ {clean_pub} — chỉ lưu kỹ thuật biên tập, không lưu lời thoại gốc."
            )
        else:
            clean_excerpt = raw_excerpt[:400] or (clean_example or clean_content[:240])
        clean_rel_videos = list(
            dict.fromkeys(str(v).strip()[:300] for v in (related_videos or []) if str(v).strip())
        )[:12]
        clean_rel_exps = list(
            dict.fromkeys(str(e).strip()[:200] for e in (related_experiments or []) if str(e).strip())
        )[:12]
        clean_verif = _default_verification_method(
            verification_method=verification_method,
            status=clean_status,
            source=clean_source,
            ab_test_passed=ab_test_passed,
        )
        init_source_quality = compute_source_quality(
            clean_source, publisher_name=clean_pub, source_url=clean_url
        )

        default_conf_map = {
            "operator_note": 0.84,
            "experiment_result": 0.82,
            "critic_generated": 0.68,
            "competitor_video": 0.62,
            "publisher_article": 0.64,
            "trend_signal": 0.60,
        }
        default_conf = default_conf_map.get(clean_source, 0.65)
        init_conf = max(0.15, min(0.98, float(confidence if confidence is not None else default_conf)))
        clean_ev_key = str(evidence_key or "").strip()
        fp = _fingerprint(cid, clean_kind, clean_content)

        with _DB_LOCK, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM knowledge_entries WHERE fingerprint = ?",
                (fp,),
            ).fetchone()

            if existing is None:
                candidates = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE channel_id = ? AND kind = ? AND status != 'archived'",
                    (cid, clean_kind),
                ).fetchall()
                for cand in candidates:
                    if _lexical_similarity(clean_content, str(cand["content"])) >= 0.82:
                        existing = cand
                        break

            if existing is not None:
                row_keys = set(existing.keys())
                old_tags = self._parse_json_str_list(existing["tags_json"])
                merged_tags = list(dict.fromkeys([*old_tags, *clean_tags]))[:12]
                old_ev_keys = self._parse_json_str_list(existing["evidence_keys_json"])
                old_ev_channels = self._parse_json_str_list(existing["evidence_channels_json"])
                old_rel_videos = self._parse_json_str_list(existing["related_videos_json"]) if "related_videos_json" in row_keys else []
                old_rel_exps = self._parse_json_str_list(existing["related_experiments_json"]) if "related_experiments_json" in row_keys else []
                merged_rel_videos = list(dict.fromkeys([*old_rel_videos, *clean_rel_videos]))[:12]
                merged_rel_exps = list(dict.fromkeys([*old_rel_exps, *clean_rel_exps]))[:12]

                old_obs = int(existing["observation_count"] or 1)
                old_emp_cnt = int(existing["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0
                old_emp_score = float(existing["empirical_support"] or 0.0)
                if old_emp_score > 1.0:
                    old_emp_cnt = max(old_emp_cnt, int(round(old_emp_score)))
                old_dup = int(existing["duplicate_count"] or 0)
                old_conf = float(existing["confidence"] or 0.65)
                old_wins = int(existing["wins_count"] or 0)
                old_losses = int(existing["losses_count"] or 0)
                old_status = str(existing["status"] or "proposed")
                old_source = str(existing["source"] or clean_source)
                old_verified = str(existing["last_verified_at"] or "")
                old_url = str(existing["source_url"] or "") if "source_url" in row_keys else ""
                old_pub = str(existing["publisher_name"] or "") if "publisher_name" in row_keys else ""
                old_pub_at = str(existing["published_at"] or "") if "published_at" in row_keys else ""
                old_excerpt = str(existing["evidence_excerpt"] or "") if "evidence_excerpt" in row_keys else ""
                old_verif = str(existing["verification_method"] or "") if "verification_method" in row_keys else ""
                old_sq = float(existing["source_quality"] or 0.0) if "source_quality" in row_keys else 0.0

                # P0 #2: Only genuine new independent evidence or new non-sync source key can reinforce!
                is_new_ev_key = bool(
                    clean_ev_key
                    and not clean_ev_key.startswith("sync:")
                    and clean_ev_key not in old_ev_keys
                )
                has_new_independent_evidence = bool(independent_evidence or ab_test_passed or is_new_ev_key)
                is_empirical_event = bool(independent_evidence or ab_test_passed or clean_source == "experiment_result")

                new_ev_keys = list(old_ev_keys)
                if clean_ev_key and clean_ev_key not in new_ev_keys:
                    new_ev_keys.append(clean_ev_key)
                new_ev_keys = new_ev_keys[-30:]

                new_ev_channels = list(old_ev_channels)
                if cid not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID} and cid not in new_ev_channels:
                    new_ev_channels.append(cid)

                new_status = old_status
                if old_status in PENDING_STATUSES:
                    if clean_status == "validated" and (ab_test_passed or clean_source == "experiment_result"):
                        new_status = "validated"
                    elif clean_status == "approved" and is_operator_authorized:
                        new_status = "approved"
                new_source = "experiment_result" if (ab_test_passed or clean_source == "experiment_result") else old_source

                if has_new_independent_evidence:
                    new_conf = min(0.98, round(old_conf + 0.04, 3))
                    new_wins = old_wins + (1 if is_empirical_event else 0)
                    new_emp_cnt = old_emp_cnt + (1 if is_empirical_event else 0)
                    new_emp_score = (
                        compute_empirical_support(
                            wins_count=new_wins,
                            losses_count=old_losses,
                            empirical_count=new_emp_cnt,
                            status=new_status,
                            source=new_source,
                            ab_test_passed=ab_test_passed,
                        )
                        if is_empirical_event
                        else old_emp_score
                    )
                    new_obs = old_obs + 1
                    new_dup = old_dup
                else:
                    # P0 #2: Duplicate re-sync — NEVER change wins, confidence, empirical_support, or observation_count!
                    new_conf = old_conf
                    new_wins = old_wins
                    new_emp_cnt = old_emp_cnt
                    new_emp_score = old_emp_score
                    new_obs = old_obs
                    new_dup = old_dup + 1

                new_verified = (
                    now
                    if (is_empirical_event or (new_status == "approved" and old_status != "approved"))
                    else old_verified
                )
                new_example = clean_example or str(existing["example_text"] or "")
                new_url = old_url or clean_url
                new_pub = old_pub or clean_pub
                new_pub_at = old_pub_at or clean_pub_at
                new_excerpt = old_excerpt or clean_excerpt
                new_verif = (
                    "ab_hypothesis_test"
                    if (ab_test_passed or new_status == "validated")
                    else ("operator_review" if (new_status == "approved" and old_status != "approved") else (old_verif or clean_verif))
                )
                new_sq = max(old_sq, compute_source_quality(new_source, publisher_name=new_pub, source_url=new_url))

                # P1 #7: Refresh embedding if missing/failed or if tags/example meaningfully changed
                old_emb_json = str(existing["embedding_json"] or "")
                old_emb_model = str(existing["embedding_model"] or "") if "embedding_model" in row_keys else ""
                old_emb_dim = int(existing["embedding_dim"] or 0) if "embedding_dim" in row_keys else 0
                old_emb_status = str(existing["embedding_status"] or "") if "embedding_status" in row_keys else ""
                old_emb_err = str(existing["embedding_error"] or "") if "embedding_error" in row_keys else ""
                old_emb_retries = int(existing["embedding_retries"] or 0) if "embedding_retries" in row_keys else 0
                old_emb_updated = str(existing["embedding_updated_at"] or "") if "embedding_updated_at" in row_keys else ""

                needs_embed = (not old_emb_json) or (old_emb_status != "ready") or (embed_fn is not None)
                if needs_embed:
                    embed_text = f"{existing['title']}. {existing['content']}. {new_example}. {' '.join(merged_tags)}"
                    vec, emodel, eerr = compute_entry_embedding(
                        embed_text,
                        allow_network=allow_embedding,
                        allow_local_fallback=allow_local_embedding_fallback,
                        embed_fn=embed_fn,
                    )
                    if vec:
                        old_emb_json = json.dumps(vec)
                        old_emb_model = emodel
                        old_emb_dim = len(vec)
                        old_emb_status = "ready"
                        old_emb_err = ""
                        old_emb_updated = now
                    else:
                        old_emb_status = "failed"
                        old_emb_err = eerr[:220]
                        old_emb_retries += 1

                conn.execute(
                    """
                    UPDATE knowledge_entries
                    SET confidence = ?, wins_count = ?, tags_json = ?, example_text = ?,
                        status = ?, source = ?, evidence_keys_json = ?, evidence_channels_json = ?,
                        observation_count = ?, source_quality = ?, empirical_support = ?,
                        empirical_support_count = ?, duplicate_count = ?,
                        source_url = ?, publisher_name = ?, published_at = ?,
                        evidence_excerpt = ?, related_videos_json = ?, related_experiments_json = ?,
                        verification_method = ?, embedding_json = ?, embedding_model = ?,
                        embedding_dim = ?, embedding_status = ?, embedding_error = ?,
                        embedding_retries = ?, embedding_updated_at = ?,
                        last_seen_at = ?, updated_at = ?, last_verified_at = ?
                    WHERE id = ?
                    """,
                    (
                        new_conf,
                        new_wins,
                        json.dumps(merged_tags, ensure_ascii=False),
                        new_example,
                        new_status,
                        new_source,
                        json.dumps(new_ev_keys, ensure_ascii=False),
                        json.dumps(new_ev_channels, ensure_ascii=False),
                        new_obs,
                        new_sq,
                        new_emp_score,
                        new_emp_cnt,
                        new_dup,
                        new_url,
                        new_pub,
                        new_pub_at,
                        new_excerpt,
                        json.dumps(merged_rel_videos, ensure_ascii=False),
                        json.dumps(merged_rel_exps, ensure_ascii=False),
                        new_verif,
                        old_emb_json,
                        old_emb_model,
                        old_emb_dim,
                        old_emb_status,
                        old_emb_err,
                        old_emb_retries,
                        old_emb_updated,
                        now,
                        now if (has_new_independent_evidence or new_status != old_status) else str(existing["updated_at"] or now),
                        new_verified,
                        int(existing["id"]),
                    ),
                )
                refreshed = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE id = ?", (int(existing["id"]),)
                ).fetchone()
                entry_dict = self._row_to_entry(refreshed)
                created_flag = False
            else:
                embed_text = f"{clean_title}. {clean_content}. {clean_example}. {' '.join(clean_tags)}"
                embed_vec, emb_model, emb_err = compute_entry_embedding(
                    embed_text,
                    allow_network=allow_embedding,
                    allow_local_fallback=allow_local_embedding_fallback,
                    embed_fn=embed_fn,
                )
                if embed_vec:
                    embed_str = json.dumps(embed_vec)
                    emb_dim = len(embed_vec)
                    emb_status = "ready"
                    emb_retries = 0
                    emb_updated = now
                    emb_err = ""
                else:
                    embed_str = ""
                    emb_dim = 0
                    emb_status = "failed"
                    emb_retries = 1
                    emb_updated = ""

                init_ev_keys = [clean_ev_key] if clean_ev_key else []
                init_ev_channels = (
                    [cid] if cid not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID} else []
                )
                # P1 #9: Untested entries ALWAYS have empirical_support == 0.0, even when source_quality is high!
                is_empirical = bool(clean_source == "experiment_result" or independent_evidence or ab_test_passed)
                init_wins = 1 if is_empirical else 0
                init_emp_cnt = 1 if is_empirical else 0
                init_emp_score = compute_empirical_support(
                    wins_count=init_wins,
                    losses_count=0,
                    empirical_count=init_emp_cnt,
                    status=clean_status,
                    source=clean_source,
                    ab_test_passed=ab_test_passed,
                )
                init_verified = now if (clean_status in PRODUCTION_STATUSES or ab_test_passed) else ""
                cur = conn.execute(
                    """
                    INSERT INTO knowledge_entries (
                        fingerprint, channel_id, kind, title, content, example_text,
                        tags_json, source, confidence, wins_count, losses_count,
                        usage_count, status, embedding_json, embedding_model, embedding_dim,
                        embedding_status, embedding_error, embedding_retries, embedding_updated_at,
                        evidence_keys_json, evidence_channels_json, observation_count,
                        source_quality, empirical_support, empirical_support_count, duplicate_count,
                        source_url, publisher_name, published_at, evidence_excerpt,
                        related_videos_json, related_experiments_json, verification_method,
                        last_seen_at, created_at, updated_at, last_verified_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fp,
                        cid,
                        clean_kind,
                        clean_title,
                        clean_content,
                        clean_example,
                        json.dumps(clean_tags, ensure_ascii=False),
                        clean_source,
                        init_conf,
                        init_wins,
                        clean_status,
                        embed_str,
                        emb_model,
                        emb_dim,
                        emb_status,
                        emb_err[:220],
                        emb_retries,
                        emb_updated,
                        json.dumps(init_ev_keys, ensure_ascii=False),
                        json.dumps(init_ev_channels, ensure_ascii=False),
                        init_source_quality,
                        init_emp_score,
                        init_emp_cnt,
                        clean_url,
                        clean_pub,
                        clean_pub_at,
                        clean_excerpt,
                        json.dumps(clean_rel_videos, ensure_ascii=False),
                        json.dumps(clean_rel_exps, ensure_ascii=False),
                        clean_verif,
                        now,
                        now,
                        now,
                        init_verified,
                    ),
                )
                created_row = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE id = ?", (int(cur.lastrowid),)
                ).fetchone()
                entry_dict = self._row_to_entry(created_row)
                created_flag = True

        # P0 #5: Check if a competitor/channel observation now meets global promotion criteria
        if entry_dict["channel_id"] != GLOBAL_CHANNEL_ID and entry_dict["status"] != "archived":
            if clean_source == "competitor_video" or ab_test_passed or clean_source == "experiment_result":
                self.maybe_promote_to_global(entry_dict["id"], ab_test_passed=ab_test_passed)

        return entry_dict, created_flag

    def update_entry(
        self,
        entry_id: int,
        *,
        title: str | None = None,
        content: str | None = None,
        example_text: str | None = None,
        tags: list[str] | None = None,
        kind: str | None = None,
        source_url: str | None = None,
        publisher_name: str | None = None,
        published_at: str | None = None,
        evidence_excerpt: str | None = None,
        related_videos: list[str] | None = None,
        related_experiments: list[str] | None = None,
        verification_method: str | None = None,
        allow_embedding: bool = True,
        allow_local_embedding_fallback: bool = True,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """Edit an existing entry and automatically refresh its semantic embedding (P1 #7 & #8)."""
        now = _utc_now()
        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy tri thức #{entry_id}.")

            cid = str(row["channel_id"])
            new_kind = str(kind).strip().lower() if kind is not None else str(row["kind"])
            if new_kind not in VALID_KINDS:
                new_kind = str(row["kind"])
            new_content = re.sub(r"\s+", " ", str(content)).strip() if content is not None else str(row["content"])
            if len(new_content) < 6:
                raise ValueError("Nội dung tri thức quá ngắn (tối thiểu 6 ký tự).")
            new_title = re.sub(r"\s+", " ", str(title)).strip() if title is not None else str(row["title"])
            if not new_title:
                new_title = new_content[:72]
            new_example = re.sub(r"\s+", " ", str(example_text)).strip() if example_text is not None else str(row["example_text"] or "")
            new_tags = (
                list(dict.fromkeys(str(t).strip().lower() for t in tags if str(t).strip()))[:12]
                if tags is not None
                else self._parse_json_str_list(row["tags_json"])
            )
            new_url = str(source_url).strip()[:500] if source_url is not None else str(row["source_url"] or "")
            new_pub = (
                re.sub(r"\s+", " ", str(publisher_name)).strip()[:120]
                if publisher_name is not None
                else str(row["publisher_name"] or "")
            ) or _infer_publisher_name(source_url=new_url, source=str(row["source"]), channel_id=cid)
            new_pub_at = str(published_at).strip()[:64] if published_at is not None else str(row["published_at"] or "")
            new_excerpt = (
                re.sub(r"\s+", " ", str(evidence_excerpt)).strip()[:400]
                if evidence_excerpt is not None
                else str(row["evidence_excerpt"] or "")
            )
            new_rel_videos = (
                list(dict.fromkeys(str(v).strip()[:300] for v in related_videos if str(v).strip()))[:12]
                if related_videos is not None
                else self._parse_json_str_list(row["related_videos_json"])
            )
            new_rel_exps = (
                list(dict.fromkeys(str(e).strip()[:200] for e in related_experiments if str(e).strip()))[:12]
                if related_experiments is not None
                else self._parse_json_str_list(row["related_experiments_json"])
            )
            new_verif = (
                re.sub(r"\s+", " ", str(verification_method)).strip()[:80]
                if verification_method is not None
                else str(row["verification_method"] or "")
            )
            new_sq = compute_source_quality(str(row["source"]), publisher_name=new_pub, source_url=new_url)

            embed_text = f"{new_title}. {new_content}. {new_example}. {' '.join(new_tags)}"
            vec, emodel, eerr = compute_entry_embedding(
                embed_text,
                allow_network=allow_embedding,
                allow_local_fallback=allow_local_embedding_fallback,
                embed_fn=embed_fn,
            )
            if vec:
                emb_json = json.dumps(vec)
                emb_dim = len(vec)
                emb_status = "ready"
                emb_err = ""
                emb_retries = 0
                emb_updated = now
            else:
                emb_json = str(row["embedding_json"] or "")
                emodel = str(row["embedding_model"] or "")
                emb_dim = int(row["embedding_dim"] or 0)
                emb_status = "failed"
                emb_err = eerr[:220]
                emb_retries = int(row["embedding_retries"] or 0) + 1
                emb_updated = str(row["embedding_updated_at"] or "")

            new_fp = _fingerprint(cid, new_kind, new_content)
            # Avoid colliding with another entry's fingerprint on edit
            conflict = conn.execute(
                "SELECT id FROM knowledge_entries WHERE fingerprint = ? AND id != ?",
                (new_fp, int(entry_id)),
            ).fetchone()
            if conflict is not None:
                new_fp = str(row["fingerprint"])

            conn.execute(
                """
                UPDATE knowledge_entries
                SET fingerprint = ?, kind = ?, title = ?, content = ?, example_text = ?,
                    tags_json = ?, source_quality = ?, source_url = ?, publisher_name = ?,
                    published_at = ?, evidence_excerpt = ?, related_videos_json = ?,
                    related_experiments_json = ?, verification_method = ?,
                    embedding_json = ?, embedding_model = ?, embedding_dim = ?,
                    embedding_status = ?, embedding_error = ?, embedding_retries = ?,
                    embedding_updated_at = ?, updated_at = ?, last_seen_at = ?
                WHERE id = ?
                """,
                (
                    new_fp,
                    new_kind,
                    new_title,
                    new_content,
                    new_example,
                    json.dumps(new_tags, ensure_ascii=False),
                    new_sq,
                    new_url,
                    new_pub,
                    new_pub_at,
                    new_excerpt,
                    json.dumps(new_rel_videos, ensure_ascii=False),
                    json.dumps(new_rel_exps, ensure_ascii=False),
                    new_verif,
                    emb_json,
                    emodel,
                    emb_dim,
                    emb_status,
                    emb_err,
                    emb_retries,
                    emb_updated,
                    now,
                    now,
                    int(entry_id),
                ),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            return self._row_to_entry(updated)

    def backfill_embeddings(
        self,
        *,
        only_active: bool = False,
        retry_failed: bool = True,
        force: bool = False,
        allow_network: bool = True,
        allow_local_fallback: bool = True,
        max_retries: int = 3,
        batch_size: int = 32,
        limit: int = 1000,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """P1 #7: Backfill missing/stale/failed embeddings with Gemini batching, retry & local fallback."""
        clauses: list[str] = []
        if only_active:
            clauses.append("status IN ('validated', 'approved')")
        else:
            clauses.append("status != 'archived'")
        if not force:
            if retry_failed:
                clauses.append("(embedding_json = '' OR embedding_status != 'ready' OR embedding_dim = 0)")
            else:
                clauses.append("(embedding_json = '' OR embedding_status = 'pending' OR embedding_dim = 0)")

        where = f"WHERE {' AND '.join(clauses)}"
        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM knowledge_entries {where} ORDER BY id ASC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()

        if not rows:
            return {
                "processed": 0,
                "succeeded": 0,
                "failed": 0,
                "models": {},
                "errors": [],
            }

        texts: list[str] = []
        for r in rows:
            tags = self._parse_json_str_list(r["tags_json"])
            texts.append(f"{r['title']}. {r['content']}. {r['example_text'] or ''}. {' '.join(tags)}")

        computed: list[tuple[list[float] | None, str, str]] = []
        use_gemini_batch = (
            embed_fn is None
            and allow_network
            and _embeddings_enabled_in_env()
            and bool(_get_gemini_api_key())
        )
        if use_gemini_batch:
            try:
                from shared.core.dedup.semantic_vector_db import (
                    DEFAULT_EMBEDDING_MODEL,
                    compute_gemini_embeddings_batch,
                )

                batch_out = compute_gemini_embeddings_batch(
                    texts, batch_size=batch_size, max_retries=max_retries
                )
                for txt, (vec_arr, err) in zip(texts, batch_out):
                    if vec_arr is not None:
                        computed.append(([round(float(x), 6) for x in vec_arr.tolist()], DEFAULT_EMBEDDING_MODEL, ""))
                    elif allow_local_fallback:
                        lvec = compute_local_semantic_embedding(txt)
                        if lvec:
                            computed.append((lvec, LOCAL_EMBEDDING_MODEL, ""))
                        else:
                            computed.append((None, "", err or "local_fallback_empty"))
                    else:
                        computed.append((None, "", err or "gemini_batch_failed"))
            except Exception as exc:
                for txt in texts:
                    if allow_local_fallback:
                        lvec = compute_local_semantic_embedding(txt)
                        computed.append((lvec, LOCAL_EMBEDDING_MODEL, "") if lvec else (None, "", str(exc)[:200]))
                    else:
                        computed.append((None, "", str(exc)[:200]))
        else:
            for txt in texts:
                computed.append(
                    compute_entry_embedding(
                        txt,
                        allow_network=allow_network,
                        allow_local_fallback=allow_local_fallback,
                        max_retries=max_retries,
                        embed_fn=embed_fn,
                    )
                )

        now = _utc_now()
        succeeded = 0
        failed = 0
        models: dict[str, int] = {}
        errors: list[str] = []
        with _DB_LOCK, self._connect() as conn:
            for r, (vec, model_name, err) in zip(rows, computed):
                eid = int(r["id"])
                if vec:
                    conn.execute(
                        """
                        UPDATE knowledge_entries
                        SET embedding_json = ?, embedding_model = ?, embedding_dim = ?,
                            embedding_status = 'ready', embedding_error = '',
                            embedding_updated_at = ?
                        WHERE id = ?
                        """,
                        (json.dumps(vec), model_name, len(vec), now, eid),
                    )
                    succeeded += 1
                    models[model_name] = models.get(model_name, 0) + 1
                else:
                    conn.execute(
                        """
                        UPDATE knowledge_entries
                        SET embedding_status = 'failed', embedding_error = ?,
                            embedding_retries = embedding_retries + 1
                        WHERE id = ?
                        """,
                        (str(err or "embedding_failed")[:220], eid),
                    )
                    failed += 1
                    if len(errors) < 10:
                        errors.append(f"#{eid}: {err}")

        return {
            "processed": len(rows),
            "succeeded": succeeded,
            "failed": failed,
            "models": models,
            "errors": errors,
        }

    def retry_failed_embeddings(
        self,
        *,
        allow_network: bool = True,
        allow_local_fallback: bool = True,
        max_retries: int = 3,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """Retry entries whose embedding generation previously failed."""
        return self.backfill_embeddings(
            only_active=False,
            retry_failed=True,
            force=False,
            allow_network=allow_network,
            allow_local_fallback=allow_local_fallback,
            max_retries=max_retries,
            embed_fn=embed_fn,
        )

    def maybe_promote_to_global(
        self,
        entry_id: int,
        *,
        ab_test_passed: bool = False,
    ) -> dict[str, Any] | None:
        """Promote a validated/repeated observation into `_global` ONLY if P0 #5 criteria are met:
        1. Observed across >= 2 distinct real channels, OR
        2. Repeated across >= 3 distinct videos/observations, OR
        3. Passed an A/B test / validated experiment (`ab_test_passed=True` or `source='experiment_result'`).
        """
        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            if row is None or str(row["status"]) == "archived":
                return None
            if str(row["channel_id"]) == GLOBAL_CHANNEL_ID:
                return self._row_to_entry(row)

            content = str(row["content"])
            kind = str(row["kind"])
            ev_keys = json.loads(row["evidence_keys_json"] or "[]")
            ev_channels = set(json.loads(row["evidence_channels_json"] or "[]"))
            if str(row["channel_id"]) not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID}:
                ev_channels.add(str(row["channel_id"]))

            # Also find matching observations across OTHER entries
            others_full = conn.execute(
                """
                SELECT channel_id, content, evidence_keys_json, observation_count
                FROM knowledge_entries
                WHERE id != ? AND kind = ? AND status != 'archived'
                """,
                (int(entry_id), kind),
            ).fetchall()
            all_video_keys = {k for k in ev_keys if isinstance(k, str) and not k.startswith("sync:")}
            total_obs = int(row["observation_count"] or 1)
            for o in others_full:
                if _lexical_similarity(content, str(o["content"])) >= 0.78:
                    och = str(o["channel_id"])
                    if och not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID}:
                        ev_channels.add(och)
                    for k in json.loads(o["evidence_keys_json"] or "[]"):
                        if isinstance(k, str) and not k.startswith("sync:"):
                            all_video_keys.add(k)
                    total_obs += int(o["observation_count"] or 1)

            passed_experiment = bool(
                ab_test_passed or str(row["source"]) == "experiment_result"
            )
            meets_channels = len(ev_channels) >= 2
            meets_videos = len(all_video_keys) >= 3 or (
                not all_video_keys and str(row["source"]) == "competitor_video" and total_obs >= 3
            )
            if not (meets_channels or meets_videos or passed_experiment):
                return None

            reason_tag = (
                "ab_tested"
                if passed_experiment
                else ("multi_channel" if meets_channels else "multi_video_3x")
            )
            tags = list(dict.fromkeys([*json.loads(row["tags_json"] or "[]"), "promoted_global", reason_tag]))[:12]
            promo_source = "experiment_result" if passed_experiment else str(row["source"])
            promo_conf = max(0.75, float(row["confidence"] or 0.72))

            # Upsert cleanly into _global:
            # ONLY entries that passed an A/B experiment get status='validated' ("Đã kiểm chứng").
            # Multi-channel / multi-video corroboration without A/B proof gets status='approved'
            # so Final Condition #5 (every validated lesson has A/B test + video evidence) holds strictly.
            promo_status = "validated" if passed_experiment else "approved"
            g_fp = _fingerprint(GLOBAL_CHANNEL_ID, kind, content)
            g_existing = conn.execute(
                "SELECT * FROM knowledge_entries WHERE fingerprint = ?", (g_fp,)
            ).fetchone()
            now = _utc_now()
            row_keys = set(row.keys())
            promo_verif = (
                "ab_hypothesis_test"
                if passed_experiment
                else ("multi_channel_corroboration" if meets_channels else "multi_video_3x_corroboration")
            )
            emp_cnt = max(
                int(row["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0,
                1 if passed_experiment else 0,
            )
            emp_score = compute_empirical_support(
                wins_count=1 if passed_experiment else int(row["wins_count"] or 0),
                losses_count=int(row["losses_count"] or 0),
                empirical_count=emp_cnt,
                status="validated" if passed_experiment else "",
                source=promo_source,
                ab_test_passed=passed_experiment,
            )
            promo_sq = compute_source_quality(
                promo_source,
                publisher_name=str(row["publisher_name"] or "") if "publisher_name" in row_keys else "",
                source_url=str(row["source_url"] or "") if "source_url" in row_keys else "",
            )
            row_rel_vids = (
                self._parse_json_str_list(row["related_videos_json"]) if "related_videos_json" in row_keys else []
            )[:50]
            row_rel_exps = (
                self._parse_json_str_list(row["related_experiments_json"]) if "related_experiments_json" in row_keys else []
            )[:30]
            if g_existing is not None:
                ge_keys = set(g_existing.keys())
                ge_rel_vids = (
                    self._parse_json_str_list(g_existing["related_videos_json"]) if "related_videos_json" in ge_keys else []
                )
                ge_rel_exps = (
                    self._parse_json_str_list(g_existing["related_experiments_json"]) if "related_experiments_json" in ge_keys else []
                )
                merged_rel_vids = list(dict.fromkeys([*ge_rel_vids, *row_rel_vids]))[:50]
                merged_rel_exps = list(dict.fromkeys([*ge_rel_exps, *row_rel_exps]))[:30]
                merged_status = (
                    "validated"
                    if (passed_experiment or str(g_existing["status"] or "") == "validated")
                    else "approved"
                )
                merged_url = (
                    str(g_existing["source_url"] or "") if "source_url" in ge_keys else ""
                ) or (str(row["source_url"] or "") if "source_url" in row_keys else "")
                merged_pub = (
                    str(g_existing["publisher_name"] or "") if "publisher_name" in ge_keys else ""
                ) or (str(row["publisher_name"] or "") if "publisher_name" in row_keys else "")
                merged_excerpt = (
                    str(g_existing["evidence_excerpt"] or "") if "evidence_excerpt" in ge_keys else ""
                ) or (str(row["evidence_excerpt"] or "") if "evidence_excerpt" in row_keys else "")
                conn.execute(
                    """
                    UPDATE knowledge_entries
                    SET status = ?, confidence = MAX(confidence, ?),
                        source = ?,
                        source_quality = MAX(source_quality, ?),
                        tags_json = ?, evidence_keys_json = ?, evidence_channels_json = ?,
                        observation_count = MAX(observation_count, ?),
                        empirical_support = MAX(empirical_support, ?),
                        empirical_support_count = MAX(empirical_support_count, ?),
                        source_url = ?, publisher_name = ?, evidence_excerpt = ?,
                        related_videos_json = ?, related_experiments_json = ?,
                        verification_method = ?,
                        last_seen_at = ?, updated_at = ?, last_verified_at = ?
                    WHERE id = ?
                    """,
                    (
                        merged_status,
                        promo_conf,
                        promo_source if passed_experiment else str(g_existing["source"] or promo_source),
                        promo_sq,
                        json.dumps(tags, ensure_ascii=False),
                        json.dumps(sorted(all_video_keys)[-30:], ensure_ascii=False),
                        json.dumps(sorted(ev_channels), ensure_ascii=False),
                        max(total_obs, len(all_video_keys)),
                        emp_score,
                        emp_cnt,
                        merged_url,
                        merged_pub,
                        merged_excerpt,
                        json.dumps(merged_rel_vids, ensure_ascii=False),
                        json.dumps(merged_rel_exps, ensure_ascii=False),
                        promo_verif,
                        now,
                        now,
                        now,
                        int(g_existing["id"]),
                    ),
                )
                g_row = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE id = ?", (int(g_existing["id"]),)
                ).fetchone()
                return self._row_to_entry(g_row)

            cur = conn.execute(
                """
                INSERT INTO knowledge_entries (
                    fingerprint, channel_id, kind, title, content, example_text,
                    tags_json, source, confidence, wins_count, losses_count,
                    usage_count, status, embedding_json, embedding_model, embedding_dim,
                    embedding_status, embedding_error, embedding_retries, embedding_updated_at,
                    evidence_keys_json, evidence_channels_json, observation_count,
                    source_quality, empirical_support, empirical_support_count, duplicate_count,
                    source_url, publisher_name, published_at, evidence_excerpt,
                    related_videos_json, related_experiments_json, verification_method,
                    last_seen_at, created_at, updated_at, last_verified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, '', 0, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    g_fp,
                    GLOBAL_CHANNEL_ID,
                    kind,
                    str(row["title"]),
                    content,
                    str(row["example_text"] or ""),
                    json.dumps(tags, ensure_ascii=False),
                    promo_source,
                    promo_conf,
                    1 if passed_experiment else 0,
                    promo_status,
                    str(row["embedding_json"] or ""),
                    str(row["embedding_model"] or "") if "embedding_model" in row_keys else "",
                    int(row["embedding_dim"] or 0) if "embedding_dim" in row_keys else 0,
                    str(row["embedding_status"] or "pending") if "embedding_status" in row_keys else "pending",
                    str(row["embedding_updated_at"] or "") if "embedding_updated_at" in row_keys else "",
                    json.dumps(sorted(all_video_keys)[-30:], ensure_ascii=False),
                    json.dumps(sorted(ev_channels), ensure_ascii=False),
                    max(total_obs, len(all_video_keys)),
                    promo_sq,
                    emp_score,
                    emp_cnt,
                    str(row["source_url"] or "") if "source_url" in row_keys else "",
                    str(row["publisher_name"] or "") if "publisher_name" in row_keys else "",
                    str(row["published_at"] or now) if "published_at" in row_keys else now,
                    str(row["evidence_excerpt"] or "") if "evidence_excerpt" in row_keys else "",
                    json.dumps(row_rel_vids, ensure_ascii=False),
                    json.dumps(row_rel_exps, ensure_ascii=False),
                    promo_verif,
                    now,
                    now,
                    now,
                    now,
                ),
            )
            g_row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._row_to_entry(g_row)

    def archive_test_and_junk_entries(self) -> dict[str, Any]:
        """P0 #3: Move test/placeholder/junk entries and test hypotheses to `archived` (never hard-delete)."""
        junk_patterns = (
            re.compile(r"^(?:nhịp & góc mở hook đã thắng thật trên kênh [^:]+:\s*)?hook\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"^bài học(?:\s+phiên bản)?\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"^quy tắc\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"^tránh\s*(?:\d+|v\d+)$", re.I),
            re.compile(r"vừa bày thịt lên nướng,\s*cả bếp bất ngờ bốc cháy", re.I),
            re.compile(r"ưu tiên mở hook trực diện vào sự cố trong 8-14 từ", re.I),
            re.compile(r"mở đầu nêu thẳng sự cố cụ thể trong 8-14 từ", re.I),
            re.compile(r"tránh mở đầu kiểu thông báo hành chính khô khan", re.I),
        )
        now = _utc_now()
        archived_entry_ids: list[int] = []
        archived_hyp_ids: list[int] = []

        def _is_junk(title: str, content: str) -> bool:
            t = re.sub(r"\s+", " ", str(title or "")).strip()
            c = re.sub(r"\s+", " ", str(content or "")).strip()
            for pat in junk_patterns:
                if pat.search(t) or pat.search(c):
                    return True
            return False

        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, content FROM knowledge_entries WHERE status != 'archived'"
            ).fetchall()
            for r in rows:
                if _is_junk(str(r["title"]), str(r["content"])):
                    archived_entry_ids.append(int(r["id"]))
            if archived_entry_ids:
                conn.executemany(
                    "UPDATE knowledge_entries SET status = 'archived', updated_at = ? WHERE id = ?",
                    [(now, eid) for eid in archived_entry_ids],
                )

            hyp_rows = conn.execute(
                "SELECT id, hypothesis, linked_entry_id FROM learning_hypotheses WHERE status != 'archived'"
            ).fetchall()
            archived_set = set(archived_entry_ids)
            for hr in hyp_rows:
                hid = int(hr["id"])
                linked = int(hr["linked_entry_id"]) if hr["linked_entry_id"] is not None else None
                htxt = str(hr["hypothesis"] or "")
                is_test_hyp = (
                    (linked is not None and linked in archived_set)
                    or bool(re.search(r"bài học\s*(?:\d+|v\d+)|ưu tiên mở hook trực diện vào sự cố trong 8-14 từ", htxt, re.I))
                )
                if is_test_hyp:
                    archived_hyp_ids.append(hid)
            if archived_hyp_ids:
                conn.executemany(
                    "UPDATE learning_hypotheses SET status = 'archived', evidence_note = ? WHERE id = ?",
                    [("Lưu trữ dữ liệu thử nghiệm (P0 cleanup).", hid) for hid in archived_hyp_ids],
                )

        return {
            "archived_entries": len(archived_entry_ids),
            "archived_entry_ids": archived_entry_ids,
            "archived_hypotheses": len(archived_hyp_ids),
            "archived_hypothesis_ids": archived_hyp_ids,
        }

    def list_entries(
        self,
        *,
        channel_id: str | None = None,
        kind: str | None = None,
        source: str | None = None,
        status: str | None = None,
        query: str = "",
        include_global: bool = True,
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            cid = _clean_channel_id(channel_id)
            if include_global and cid not in {GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID}:
                clauses.append("(channel_id = ? OR channel_id = ?)")
                params.extend([cid, GLOBAL_CHANNEL_ID])
            else:
                clauses.append("channel_id = ?")
                params.append(cid)
        if kind and kind in VALID_KINDS:
            clauses.append("kind = ?")
            params.append(kind)
        if source and source in VALID_SOURCES:
            clauses.append("source = ?")
            params.append(source)
        if status:
            st = str(status).strip().lower()
            if st in {"active", "production"}:
                clauses.append("status IN ('validated', 'approved')")
            elif st == "pending":
                clauses.append("status IN ('proposed', 'testing')")
            elif st in VALID_STATUSES:
                clauses.append("status = ?")
                params.append(st)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM knowledge_entries {where} "
            "ORDER BY CASE status WHEN 'validated' THEN 0 WHEN 'approved' THEN 1 "
            "WHEN 'testing' THEN 2 WHEN 'proposed' THEN 3 ELSE 4 END, "
            "confidence DESC, wins_count DESC, updated_at DESC LIMIT ?"
        )
        params.append(max(1, min(int(limit), 500)))

        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        entries = [self._row_to_entry(r) for r in rows]
        clean_q = _norm_text(query)
        if clean_q:
            q_ascii = _strip_accents(clean_q)
            filtered = []
            for e in entries:
                hay = _norm_text(f"{e['title']} {e['content']} {e['example_text']} {' '.join(e['tags'])}")
                if clean_q in hay or q_ascii in _strip_accents(hay):
                    filtered.append(e)
            return filtered
        return entries

    def apply_feedback(self, entry_id: int, action: str) -> dict[str, Any]:
        """Apply explicit operator feedback: approve | upvote | downvote | archive | restore."""
        act = str(action or "").strip().lower()
        now = _utc_now()
        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy tri thức #{entry_id}.")
            conf = float(row["confidence"] or 0.65)
            wins = int(row["wins_count"] or 0)
            losses = int(row["losses_count"] or 0)
            row_keys = set(row.keys())
            emp_cnt = int(row["empirical_support_count"] or 0) if "empirical_support_count" in row_keys else 0
            status = str(row["status"] or "proposed")
            verif = str(row["verification_method"] or "") if "verification_method" in row_keys else ""

            if act == "approve":
                status = "approved"
                conf = max(0.68, conf)
                if not verif or verif.startswith("unverified"):
                    verif = "operator_review"
            elif act == "upvote":
                conf = min(0.99, round(conf + 0.08, 3))
                wins += 1
                emp_cnt += 1
            elif act == "downvote":
                conf = max(0.10, round(conf - 0.12, 3))
                losses += 1
                if conf < 0.30:
                    status = "archived"
            elif act == "reject":
                status = "rejected"
                conf = max(0.10, round(conf - 0.15, 3))
                losses += 1
                verif = "operator_rejected"
            elif act == "archive":
                status = "archived"
            elif act == "restore":
                status = "approved"
                conf = max(0.55, conf)
                if not verif or verif.startswith("unverified") or verif.endswith("rejected"):
                    verif = "operator_review"
            else:
                raise ValueError("Hành động feedback phải là approve, upvote, downvote, reject, archive hoặc restore.")

            emp_score = compute_empirical_support(
                wins_count=wins,
                losses_count=losses,
                empirical_count=emp_cnt,
                status=status,
                source=str(row["source"] or ""),
            )
            conn.execute(
                """
                UPDATE knowledge_entries
                SET confidence = ?, wins_count = ?, losses_count = ?,
                    empirical_support = ?, empirical_support_count = ?,
                    status = ?, verification_method = ?,
                    last_seen_at = ?, updated_at = ?, last_verified_at = ?
                WHERE id = ?
                """,
                (conf, wins, losses, emp_score, emp_cnt, status, verif, now, now, now, int(entry_id)),
            )
            updated = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(entry_id),)
            ).fetchone()
            return self._row_to_entry(updated)

    def delete_entry(self, entry_id: int) -> bool:
        with _DB_LOCK, self._connect() as conn:
            cur = conn.execute("DELETE FROM knowledge_entries WHERE id = ?", (int(entry_id),))
            return cur.rowcount > 0

    def get_stats(self, channel_id: str | None = None) -> dict[str, Any]:
        with _DB_LOCK, self._connect() as conn:
            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM knowledge_entries GROUP BY status"
            ).fetchall()
            by_status = {str(r["status"]): int(r["cnt"]) for r in status_rows}
            total_approved = by_status.get("approved", 0)
            total_validated = by_status.get("validated", 0)
            total_active = total_approved + total_validated
            total_proposed = by_status.get("proposed", 0)
            total_testing = by_status.get("testing", 0)
            total_rejected = by_status.get("rejected", 0)
            total_pending = total_proposed + total_testing
            total_archived = by_status.get("archived", 0)

            all_non_archived = conn.execute(
                "SELECT * FROM knowledge_entries WHERE status != 'archived'"
            ).fetchall()
            by_verification_stage = {k: 0 for k in VALID_VERIFICATION_STAGES}
            for r in all_non_archived:
                parsed_e = self._row_to_entry(r)
                st_stage = str(parsed_e.get("verification_stage") or "observation")
                if st_stage in by_verification_stage:
                    by_verification_stage[st_stage] += 1
            total_verified = by_verification_stage["verified"]
            global_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved')",
                    (GLOBAL_CHANNEL_ID,),
                ).fetchone()[0]
            )
            competitor_staging_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status != 'archived'",
                    (COMPETITOR_STAGING_CHANNEL_ID,),
                ).fetchone()[0]
            )
            avg_conf_row = conn.execute(
                "SELECT AVG(confidence) FROM knowledge_entries WHERE status IN ('validated', 'approved')"
            ).fetchone()
            avg_conf = round(float(avg_conf_row[0] or 0.0), 3)

            by_kind_rows = conn.execute(
                "SELECT kind, COUNT(*) AS cnt FROM knowledge_entries WHERE status IN ('validated', 'approved') GROUP BY kind"
            ).fetchall()
            by_kind = {str(r["kind"]): int(r["cnt"]) for r in by_kind_rows}

            by_source_rows = conn.execute(
                "SELECT source, COUNT(*) AS cnt FROM knowledge_entries WHERE status != 'archived' GROUP BY source"
            ).fetchall()
            by_source = {str(r["source"]): int(r["cnt"]) for r in by_source_rows}

            hyp_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM learning_hypotheses GROUP BY status"
            ).fetchall()
            hyp_counts = {str(r["status"]): int(r["cnt"]) for r in hyp_rows}

            active_with_emb = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM knowledge_entries
                    WHERE status IN ('validated', 'approved')
                      AND embedding_json != '' AND embedding_status = 'ready' AND embedding_dim > 0
                    """
                ).fetchone()[0]
            )
            emb_failed = int(
                conn.execute(
                    "SELECT COUNT(*) FROM knowledge_entries WHERE status != 'archived' AND embedding_status = 'failed'"
                ).fetchone()[0]
            )
            emb_pending = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM knowledge_entries
                    WHERE status != 'archived'
                      AND (embedding_json = '' OR embedding_status = 'pending' OR embedding_dim = 0)
                    """
                ).fetchone()[0]
            )
            emb_model_rows = conn.execute(
                """
                SELECT embedding_model, COUNT(*) AS cnt FROM knowledge_entries
                WHERE status != 'archived' AND embedding_status = 'ready' AND embedding_model != ''
                GROUP BY embedding_model
                """
            ).fetchall()
            emb_models = {str(r["embedding_model"]): int(r["cnt"]) for r in emb_model_rows}
            active_emb_pct = round((active_with_emb / total_active) * 100.0, 1) if total_active else 100.0

            ch_count = 0
            ch_testing = 0
            if channel_id:
                clean_cid = _clean_channel_id(channel_id)
                ch_count = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved')",
                        (clean_cid,),
                    ).fetchone()[0]
                )
                ch_testing = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status IN ('proposed', 'testing')",
                        (clean_cid,),
                    ).fetchone()[0]
                )

            return {
                "total_active": total_active,
                "total_approved": total_approved,
                "total_validated": total_validated,
                "total_verified": total_verified,
                "total_proposed": total_proposed,
                "total_testing": total_testing,
                "total_rejected": total_rejected,
                "total_pending": total_pending,
                "total_archived": total_archived,
                "by_verification_stage": by_verification_stage,
                "channel_active": ch_count,
                "channel_testing": ch_testing,
                "global_active": global_count,
                "competitor_staging": competitor_staging_count,
                "avg_confidence": avg_conf,
                "by_kind": by_kind,
                "by_source": by_source,
                "by_status": by_status,
                "embedding_coverage": {
                    "active_total": total_active,
                    "active_with_embedding": active_with_emb,
                    "active_embedding_pct": active_emb_pct,
                    "failed_count": emb_failed,
                    "pending_count": emb_pending,
                    "models": emb_models,
                },
                "hypotheses": {
                    "collecting_data": hyp_counts.get("collecting_data", 0) + hyp_counts.get("active", 0),
                    "active": hyp_counts.get("collecting_data", 0) + hyp_counts.get("active", 0),
                    "validated": hyp_counts.get("validated", 0),
                    "rejected": hyp_counts.get("rejected", 0),
                    "archived": hyp_counts.get("archived", 0),
                },
            }

    # ------------------------------------------------------------------
    # Contextual Hybrid RAG + Cross-Channel Transfer Learning
    # ------------------------------------------------------------------
    def retrieve_relevant(
        self,
        channel_id: str,
        query_text: str = "",
        *,
        top_k: int = 6,
        min_confidence: float = 0.40,
        min_relevance: float = 0.26,
        record_usage: bool = False,
        allow_embedding: bool | None = None,
        embed_fn: Callable[[str], list[float] | None] | None = None,
    ) -> dict[str, Any]:
        """Retrieve context-matched knowledge entries for a channel & incoming story.

        P1 #6 / #7 / #9 guarantees:
        - Hard topic-domain compatibility filter (e.g. weather never gets game/showbiz;
          real estate never gets cooking).
        - True relevance threshold (`min_relevance`): unrelated queries cleanly return `[]`.
        - Semantic embedding cosine similarity (Gemini 768d or local Vietnamese semantic
          concept vectors) + topical lexical overlap.
        - Decomposed ranking via `final_priority` (`source_quality`, `empirical_support`,
          `context_relevance`, `freshness`).
        """
        cid = _clean_channel_id(channel_id)
        clean_query = re.sub(r"\s+", " ", str(query_text or "")).strip()
        q_domains = detect_topic_domains(clean_query) if clean_query else set()

        with _DB_LOCK, self._connect() as conn:
            # P0 #1: ONLY validated or approved entries may ever enter production prompts!
            own_rows = conn.execute(
                "SELECT * FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved') AND confidence >= ?",
                (cid, float(min_confidence)),
            ).fetchall()
            global_rows = conn.execute(
                "SELECT * FROM knowledge_entries WHERE channel_id = ? AND status IN ('validated', 'approved') AND confidence >= ?",
                (GLOBAL_CHANNEL_ID, float(min_confidence)),
            ).fetchall()
            cold_start = len(own_rows) < 3
            transfer_rows: list[sqlite3.Row] = []
            if cold_start:
                transfer_rows = conn.execute(
                    """
                    SELECT * FROM knowledge_entries
                    WHERE channel_id NOT IN (?, ?, ?)
                      AND status IN ('validated', 'approved')
                      AND confidence >= 0.70
                      AND kind IN ('hook_pattern', 'editorial_rule', 'anti_pattern', 'competitor_insight')
                    ORDER BY confidence DESC, wins_count DESC
                    LIMIT 40
                    """,
                    (cid, GLOBAL_CHANNEL_ID, COMPETITOR_STAGING_CHANNEL_ID),
                ).fetchall()

        all_candidates: list[tuple[sqlite3.Row, float, str]] = []
        for r in own_rows:
            all_candidates.append((r, 1.0, "channel"))
        for r in global_rows:
            all_candidates.append((r, 0.88, "global"))
        for r in transfer_rows:
            all_candidates.append((r, 0.76, "cross_channel"))

        if not all_candidates:
            return {
                "channel_id": cid,
                "query_domains": sorted(q_domains),
                "cold_start_transfer": cold_start,
                "items": [],
                "rules_and_knowledge": [],
                "winning_patterns": [],
                "anti_patterns": [],
            }

        # P1 #7: Compute matching query embeddings (network Gemini if stored rows use Gemini, plus local semantic vector)
        stored_models = {
            str(r["embedding_model"] or "")
            for r, _, _ in all_candidates
            if "embedding_model" in set(r.keys()) and str(r["embedding_model"] or "")
        }
        has_gemini_rows = any(m.startswith(("gemini", "text-embedding")) for m in stored_models)
        use_network_embed = (
            bool(allow_embedding)
            if allow_embedding is not None
            else (has_gemini_rows and _embeddings_enabled_in_env() and bool(_get_gemini_api_key()))
        )

        primary_q_vec: list[float] | None = None
        primary_q_model = ""
        if clean_query:
            if embed_fn is not None:
                primary_q_vec, primary_q_model, _ = compute_entry_embedding(
                    clean_query,
                    allow_network=False,
                    allow_local_fallback=False,
                    max_retries=2,
                    embed_fn=embed_fn,
                )
            elif use_network_embed:
                primary_q_vec, primary_q_model, _ = compute_entry_embedding(
                    clean_query,
                    allow_network=True,
                    allow_local_fallback=False,
                    max_retries=2,
                )
        local_q_vec = compute_local_semantic_embedding(clean_query) if clean_query else []

        scored: list[tuple[float, bool, dict[str, Any]]] = []
        for row, scope_weight, scope_tag in all_candidates:
            entry = self._row_to_entry(row)
            doc_text = f"{entry['title']} {entry['content']} {entry['example_text']} {' '.join(entry['tags'])}"
            is_craft_card = "craft_curriculum" in entry["tags"]
            domain_probe_text = (
                f"{entry['title']} {entry['content']} {' '.join(entry['tags'])}"
                if is_craft_card
                else doc_text
            )
            e_domains = set() if is_craft_card else detect_topic_domains(domain_probe_text)

            # P1 #6: Hard domain-conflict rejection (e.g. weather vs gaming/showbiz, real_estate vs cooking)
            if clean_query and _domains_conflict(q_domains, e_domains):
                continue

            if clean_query:
                lex_sim = _topical_lexical_similarity(clean_query, doc_text)
                vec_sim = 0.0
                row_emb_raw = str(row["embedding_json"] or "")
                row_emb_model = entry.get("embedding_model") or ""

                # 1. Compare in stored vector space when models & dimensions match
                if row_emb_raw:
                    try:
                        row_vec = json.loads(row_emb_raw)
                    except Exception:
                        row_vec = None
                    if isinstance(row_vec, list) and row_vec:
                        if primary_q_vec and len(primary_q_vec) == len(row_vec) and (
                            not row_emb_model or row_emb_model == primary_q_model
                        ):
                            raw_cos = _cosine_similarity(primary_q_vec, row_vec)
                            vec_sim = _calibrate_vector_similarity(raw_cos, row_emb_model or primary_q_model)
                        elif local_q_vec and len(local_q_vec) == len(row_vec) and row_emb_model == LOCAL_EMBEDDING_MODEL:
                            raw_cos = _cosine_similarity(local_q_vec, row_vec)
                            vec_sim = _calibrate_vector_similarity(raw_cos, LOCAL_EMBEDDING_MODEL)

                # 2. Fallback to offline local semantic vector space if Gemini query was unavailable
                if vec_sim <= 0.0 and local_q_vec and embed_fn is None:
                    local_doc_vec = compute_local_semantic_embedding(doc_text)
                    if local_doc_vec:
                        raw_cos = _cosine_similarity(local_q_vec, local_doc_vec)
                        vec_sim = _calibrate_vector_similarity(raw_cos, LOCAL_EMBEDDING_MODEL)

                domain_overlap = sorted(q_domains & e_domains)
                if domain_overlap:
                    domain_bonus = 0.16
                elif q_domains and e_domains:
                    # Compatible cross-domain (e.g. real_estate <-> finance)
                    domain_bonus = 0.05
                else:
                    domain_bonus = 0.0

                base_rel = max(vec_sim, lex_sim)
                if vec_sim > 0.0 and lex_sim > 0.0:
                    base_rel = min(1.0, base_rel + 0.15 * min(vec_sim, lex_sim))
                context_relevance = min(1.0, round(base_rel + domain_bonus, 4))

                # P1 #6: Strict relevance gate — allow returning [] when nothing matches!
                is_domain_agnostic = bool(is_craft_card or (q_domains and not e_domains))
                effective_min_rel = max(float(min_relevance), 0.42) if is_domain_agnostic else float(min_relevance)
                if context_relevance < effective_min_rel:
                    continue

                final_priority = compute_final_priority(
                    source_quality=entry["source_quality"],
                    empirical_support=entry["empirical_support"],
                    context_relevance=context_relevance,
                    freshness=entry["freshness"],
                    scope_weight=scope_weight,
                    has_query=True,
                )
            else:
                lex_sim = 0.0
                vec_sim = 0.0
                domain_bonus = 0.0
                context_relevance = 0.0
                domain_overlap = []
                is_domain_agnostic = False
                final_priority = compute_final_priority(
                    source_quality=entry["source_quality"],
                    empirical_support=entry["empirical_support"],
                    context_relevance=0.0,
                    freshness=entry["freshness"],
                    scope_weight=scope_weight,
                    has_query=False,
                )

            entry["context_relevance"] = round(context_relevance, 3)
            entry["relevance_score"] = round(context_relevance, 3)
            entry["semantic_similarity"] = round(vec_sim, 3)
            entry["lexical_similarity"] = round(lex_sim, 3)
            entry["domain_bonus"] = round(domain_bonus, 3)
            entry["final_priority"] = final_priority
            entry["final_score"] = final_priority
            entry["scope"] = scope_tag
            entry["matched_domains"] = domain_overlap
            entry["matched_topic_labels"] = [
                TOPIC_DOMAIN_LABELS_VI.get(d, d) for d in domain_overlap
            ]
            explanation = build_selection_explanation(
                entry,
                query_text=clean_query,
                query_domains=q_domains,
                entry_domains=e_domains,
                matched_domains=domain_overlap,
                lex_sim=lex_sim,
                vec_sim=vec_sim,
                domain_bonus=domain_bonus,
                context_relevance=context_relevance,
                final_priority=final_priority,
                scope=scope_tag,
            )
            entry["selection_explanation"] = explanation
            entry["matched_keywords"] = explanation["matched_keywords"]
            entry["do_not_apply_when"] = explanation["do_not_apply_when"]
            scored.append((final_priority, is_domain_agnostic, entry))

        # Prefer topic-matched entries ahead of domain-agnostic cards of similar score
        scored.sort(key=lambda tup: (0 if not tup[1] else 1, -tup[0]))

        # Diversified top_k selection: keep best rules/domain, winning patterns, and anti-patterns
        # Cap domain-agnostic cards to at most 1 when query has explicit topic domains (prevents
        # 3 unrelated topics from all returning the same generic global craft cards!).
        rules_and_knowledge: list[dict[str, Any]] = []
        winning_patterns: list[dict[str, Any]] = []
        anti_patterns: list[dict[str, Any]] = []
        selected: list[dict[str, Any]] = []

        max_rules = max(2, top_k - 3)
        max_wins = 2
        max_anti = 2
        agnostic_taken = 0

        for _, is_agnostic, item in scored:
            if len(selected) >= top_k:
                break
            if is_agnostic and q_domains:
                if agnostic_taken >= 1:
                    continue
                if not selected and float(item["context_relevance"]) < 0.48:
                    continue
            k = item["kind"]
            added = False
            if k == "anti_pattern":
                if len(anti_patterns) < max_anti:
                    anti_patterns.append(item)
                    selected.append(item)
                    added = True
            elif k in {"hook_pattern", "competitor_insight"}:
                if len(winning_patterns) < max_wins:
                    winning_patterns.append(item)
                    selected.append(item)
                    added = True
            else:
                if len(rules_and_knowledge) < max_rules:
                    rules_and_knowledge.append(item)
                    selected.append(item)
                    added = True
            if added and is_agnostic:
                agnostic_taken += 1

        if record_usage and selected:
            ids = [int(x["id"]) for x in selected]
            with _DB_LOCK, self._connect() as conn:
                conn.executemany(
                    "UPDATE knowledge_entries SET usage_count = usage_count + 1 WHERE id = ?",
                    [(i,) for i in ids],
                )

        return {
            "channel_id": cid,
            "query_domains": sorted(q_domains),
            "cold_start_transfer": cold_start,
            "items": selected,
            "rules_and_knowledge": rules_and_knowledge,
            "winning_patterns": winning_patterns,
            "anti_patterns": anti_patterns,
        }

    # ------------------------------------------------------------------
    # Active Distillation (Documents / Viral Competitor Scripts -> Knowledge)
    # ------------------------------------------------------------------
    def _log_ingest(
        self,
        *,
        channel_id: str,
        source_type: str,
        source_label: str,
        created: int,
        reinforced: int,
        model_used: str,
    ) -> None:
        with _DB_LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_ingest_logs (
                    channel_id, source_type, source_label, entries_created,
                    entries_reinforced, model_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _clean_channel_id(channel_id),
                    source_type,
                    source_label[:160],
                    int(created),
                    int(reinforced),
                    model_used,
                    _utc_now(),
                ),
            )

    def distill_raw_knowledge(
        self,
        *,
        channel_id: str,
        raw_text: str,
        source_type: str = "operator_note",
        source_label: str = "",
        evidence_key: str = "",
        source_url: str = "",
        publisher_name: str = "",
        published_at: str = "",
        evidence_excerpt: str = "",
        related_videos: list[str] | None = None,
        related_experiments: list[str] | None = None,
        verification_method: str = "",
        allow_embedding: bool = False,
        gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
        allow_heuristic_fallback: bool = True,
    ) -> dict[str, Any]:
        """Distill documents, articles, trends, or competitor scripts into reusable storytelling cards."""
        text = str(raw_text or "").strip()
        if len(text) < 20:
            raise ValueError("Nội dung cần nạp quá ngắn (tối thiểu 20 ký tự).")

        cid = _clean_channel_id(channel_id)
        canonical_source = normalize_source(source_type)
        is_competitor = canonical_source == "competitor_video"
        source_desc_map = {
            "competitor_video": "Kịch bản / phân tích video đối thủ viral",
            "publisher_article": "Bài báo chuyên ngành cần rút kỹ thuật kể chuyện & góc khai thác",
            "trend_signal": "Tín hiệu xu hướng đang nóng (Google Trends) cần rút góc bắt trend",
            "operator_note": "Tài liệu / ghi chú biên tập do người vận hành nạp",
            "experiment_result": "Kết quả thử nghiệm A/B đã kiểm chứng",
            "critic_generated": "Phân tích hiệu suất tự học",
        }
        competitor_pattern_rules = (
            "\nQUY TẮC BẢN QUYỀN & CHỈ HỌC PATTERN (P3 #17 — BẮT BUỘC VỚI VIDEO ĐỐI THỦ):\n"
            "- CHỈ trích xuất **cấu trúc hook (`hook_structure`)**, **nhịp kể (`narrative_pacing`)**, "
            "**bố cục (`layout_structure`)** và **kỹ thuật biên tập (`technique`)** ở dạng công thức trừu tượng tái sử dụng được.\n"
            "- TUYỆT ĐỐI CẤM chép nguyên lời thoại dài hoặc chép nguyên caption của đối thủ vào `content` hay `example_text`.\n"
            "- `example_text` (nếu có) chỉ được là công thức khung ngắn gọn ≤ 20 từ hoặc ví dụ viết mới hoàn toàn khác chủ đề.\n"
            if is_competitor
            else ""
        )
        prompt = (
            "Bạn là Đạo diễn Nội dung & Huấn luyện viên Kể Chuyện Video Ngắn (TikTok/Reels/Shorts) chuyên giúp kịch bản "
            "HẤP DẪN, CUỐN NGƯỜI NGHE và GIỮ CHÂN ĐẾN GIÂY CUỐI.\n"
            f"Kênh áp dụng: {cid} ({'Toàn hệ thống' if cid == GLOBAL_CHANNEL_ID else 'Kênh chuyên biệt'}).\n"
            f"Loại nguồn đầu vào: {source_desc_map.get(canonical_source, 'Tài liệu biên tập')}.\n"
            f"Nhãn nguồn: {source_label or 'Nạp thủ công'}.\n\n"
            "NHIỆM VỤ CỐT LÕI (RẤT QUAN TRỌNG):\n"
            "- KHÔNG CHÉP LẠI SỰ KIỆN CỨNG hay tóm tắt 1 tin sự vụ đơn lẻ (TUYỆT ĐỐI CẤM tạo thẻ kiểu 'Ông A 50 tuổi bị...', 'Ngân hàng X nhận giải thưởng...', 'Cách luộc trứng 10 phút...').\n"
            "- Thay vào đó, hãy MỔ XẺ để rút ra **KỸ THUẬT LÀM NỘI DUNG HAY HƠN & THU HÚT NGƯỜI NGHE HƠN** có thể áp dụng cho NHIỀU video tương lai:\n"
            "  1. `hook_pattern`: Công thức mở đầu 2-3 giây đầu đánh trúng tò mò / nghịch lý / lợi ích sát sườn người nghe.\n"
            "  2. `editorial_rule`: Kỹ thuật kể chuyện, nhịp văn nói dễ nghe, cách đặt nút thắt (Open Loop), cách chuyển dữ kiện khô thành tác động trực tiếp tới người xem, cách chốt câu gây thảo luận tự nhiên.\n"
            "  3. `competitor_insight`: Thủ pháp giữ chân người nghe / chuyển cảnh / bố cục / nhịp kể học từ nội dung viral.\n"
            "  4. `domain_knowledge`: CHỈ giữ nguyên lý chuyên môn bền vững hoặc góc nhìn tâm lý khán giả giúp giải thích vấn đề sâu sắc & dễ hiểu hơn (không lưu tin tức 1 ngày).\n"
            "  5. `anti_pattern`: Lỗi diễn đạt khô cứng, mở đầu chậm, văn PR/báo chí làm người nghe lướt đi.\n"
            + competitor_pattern_rules
            + "- Nếu văn bản đầu vào chỉ là tin PR nhạt hoặc sự vụ đơn lẻ không rút được bài học kỹ thuật làm nội dung hay hơn → trả về `{\"entries\": []}`.\n"
            "- Rút tối đa 2 đến 5 thẻ thật sự sắc bén bằng tiếng Việt có dấu chuẩn, kèm `example_text` minh họa ngắn gọn (không chép nguyên văn).\n"
            "- Trả về DUY NHẤT JSON thuần theo mẫu:\n"
            '{"entries": [{"kind": "editorial_rule", "title": "...", "content": "...", "hook_structure": "...", "narrative_pacing": "...", "layout_structure": "...", "technique": "...", "example_text": "...", "tags": ["kể chuyện", "giữ chân"]}]}\n\n'
            f"NỘI DUNG ĐẦU VÀO:\n{text[:8000]}"
        )

        extracted: list[dict[str, Any]] = []
        model_used = "heuristic_distiller"
        warning = ""
        gemini_succeeded = False

        try:
            caller = gemini_fn
            if caller is None:
                from shared.core.self_learning_critic import call_gemini_text_json

                caller = call_gemini_text_json
            raw_json, model_used = caller(prompt)
            gemini_succeeded = True
            items = raw_json.get("entries") if isinstance(raw_json, dict) else []
            if isinstance(items, list):
                for item in items[:6]:
                    if isinstance(item, dict) and (
                        str(item.get("content") or "").strip()
                        or str(item.get("hook_structure") or "").strip()
                        or str(item.get("technique") or "").strip()
                    ):
                        extracted.append(item)
        except Exception as exc:
            if not allow_heuristic_fallback:
                raise RuntimeError(
                    f"Gemini API tạm thời chưa phản hồi ({exc}) — bỏ qua để tránh nạp văn bản thô vào Kho Tri Thức."
                ) from exc
            warning = f"Gemini chưa khả dụng ({exc}) → đã tách tri thức bằng bộ phân tích cấu trúc local."

        if not extracted and not gemini_succeeded and allow_heuristic_fallback:
            model_used = "heuristic_distiller"
            extracted = _heuristic_distill_lines(text, is_competitor=is_competitor)

        saved_entries: list[dict[str, Any]] = []
        created_cnt = 0
        reinforced_cnt = 0
        rejected_copy_cnt = 0
        # P0 #1 & #5: Only operator_note (approved) / experiment_result (validated) enter production;
        # Critic proposals start as `proposed`; harvested articles/trends/competitor videos start as `testing`.
        if canonical_source == "operator_note":
            entry_status = "approved"
        elif canonical_source == "experiment_result":
            entry_status = "validated"
        elif canonical_source == "critic_generated":
            entry_status = "proposed"
        else:
            entry_status = "testing"
        init_conf = 0.82 if canonical_source == "operator_note" else (0.62 if canonical_source == "competitor_video" else 0.64)
        if is_competitor:
            clean_ev_ex = re.sub(r"\s+", " ", str(evidence_excerpt or "")).strip()[:220]
            base_excerpt = clean_ev_ex or (
                f"Pattern biên tập rút từ {source_label or publisher_name or 'video đối thủ'} "
                "(chỉ lưu cấu trúc & kỹ thuật, không lưu lời thoại gốc)."
            )
        else:
            base_excerpt = re.sub(r"\s+", " ", str(evidence_excerpt or "")).strip()[:360] or re.sub(r"\s+", " ", text).strip()[:320]

        from shared.core.quality.originality_guard import sanitize_competitor_pattern_card

        for item in extracted[:6]:
            if is_competitor:
                sanitized = sanitize_competitor_pattern_card(item, raw_competitor_text=text)
                if sanitized is None:
                    rejected_copy_cnt += 1
                    continue
                item = sanitized
            try:
                entry, is_new = self.upsert_entry(
                    channel_id=cid,
                    kind=str(item.get("kind") or ("competitor_insight" if is_competitor else "editorial_rule")),
                    title=str(item.get("title") or ""),
                    content=str(item.get("content") or ""),
                    example_text=str(item.get("example_text") or ""),
                    tags=item.get("tags") if isinstance(item.get("tags"), list) else [],
                    source=canonical_source,
                    confidence=init_conf,
                    status=entry_status,
                    evidence_key=evidence_key,
                    approved_by_operator=(canonical_source == "operator_note"),
                    allow_embedding=allow_embedding,
                    source_url=source_url,
                    publisher_name=publisher_name or source_label,
                    published_at=published_at,
                    evidence_excerpt=base_excerpt,
                    related_videos=related_videos,
                    related_experiments=related_experiments,
                    verification_method=verification_method,
                )
                saved_entries.append(entry)
                if is_new:
                    created_cnt += 1
                else:
                    reinforced_cnt += 1
            except Exception:
                if is_competitor:
                    rejected_copy_cnt += 1
                continue

        self._log_ingest(
            channel_id=cid,
            source_type=canonical_source,
            source_label=source_label or text[:60],
            created=created_cnt,
            reinforced=reinforced_cnt,
            model_used=model_used,
        )
        return {
            "channel_id": cid,
            "source": canonical_source,
            "model_used": model_used,
            "created": created_cnt,
            "reinforced": reinforced_cnt,
            "rejected_copy": rejected_copy_cnt,
            "entries": saved_entries,
            "warning": warning,
        }

    def seed_global_storytelling_craft(self) -> dict[str, int]:
        """Seed curated high-craft storytelling & listener-engagement principles into `_global`."""
        created = 0
        reinforced = 0
        for card in GLOBAL_STORYTELLING_CRAFT_CURRICULUM:
            tags = list(dict.fromkeys([*(card.get("tags") or []), "craft_curriculum"]))
            _, is_new = self.upsert_entry(
                channel_id=GLOBAL_CHANNEL_ID,
                kind=card["kind"],
                title=card["title"],
                content=card["content"],
                example_text=card.get("example_text", ""),
                tags=tags,
                source="operator_note",
                confidence=float(card.get("confidence", 0.86)),
                status="approved",
                evidence_key=f"sync:craft_curriculum:{card['title']}",
                approved_by_operator=True,
                publisher_name="Adsup Editorial Standards",
                evidence_excerpt=str(card.get("example_text") or card["content"])[:260],
                verification_method="curated_editorial_standard",
            )
            if is_new:
                created += 1
            else:
                reinforced += 1
        return {"created": created, "reinforced": reinforced, "total": len(GLOBAL_STORYTELLING_CRAFT_CURRICULUM)}

    # ------------------------------------------------------------------
    # Sync & Backfill from Self-Learning Playbooks
    # ------------------------------------------------------------------
    def sync_playbook(
        self,
        channel_id: str,
        playbook: Mapping[str, Any] | None,
        *,
        source: str = "critic_generated",
        approved: bool = False,
    ) -> dict[str, Any]:
        """Distill a Gemini playbook's rules/hooks/flops into vault memory.

        P0 #1: Unapproved Critic proposals are synced with `status='testing'` (never injected into
        production prompts until operator approves or hypothesis validates).
        P0 #2: Re-syncing the same playbook uses `sync:` evidence keys so it NEVER inflates
        `wins_count` or `confidence`.
        """
        if not isinstance(playbook, Mapping):
            return {"created": 0, "reinforced": 0, "entry_ids": []}
        # Never pollute long-term vault with generic statistical_fallback boilerplate
        if str(playbook.get("model_used") or "").strip() == "statistical_fallback":
            return {"created": 0, "reinforced": 0, "entry_ids": []}

        cid = _clean_channel_id(channel_id)
        clean_source = normalize_source(source)
        # P0 #1: Only explicit operator approval (`approved=True`) can produce `approved` status!
        # Hermes self-sync ALWAYS passes `approved=False` -> status='proposed' (never auto-approved).
        is_approved = bool(approved)
        target_status = "approved" if is_approved else "proposed"
        pb_ver = playbook.get("version") or playbook.get("proposed_version") or "draft"
        sync_ev_key = f"sync:playbook:{cid}:v{pb_ver}"

        created = 0
        reinforced = 0
        entry_ids: list[int] = []
        samples = int(playbook.get("valid_sample_size") or playbook.get("sample_size") or 0)
        base_conf = 0.74 if samples >= 20 else 0.66

        pb_summary = re.sub(r"\s+", " ", str(playbook.get("summary") or "")).strip()[:320]
        pb_created_at = str(playbook.get("created_at") or playbook.get("approved_at") or "")
        pb_rel_videos = [str(h).strip()[:160] for h in (playbook.get("winning_hooks") or [])[:3] if str(h).strip()]
        pb_rel_exps = [f"playbook:{cid}:v{pb_ver}"]
        pb_verif = "operator_review" if is_approved else "unverified_critic_proposal"

        def _add(kind: str, content: str, *, title: str = "", example: str = "", tags: list[str] | None = None) -> None:
            nonlocal created, reinforced
            clean = str(content or "").strip()
            if len(clean) < 10:
                return
            entry, is_new = self.upsert_entry(
                channel_id=cid,
                kind=kind,
                title=title or clean[:72],
                content=clean,
                example_text=example,
                tags=tags or [cid.lower(), kind],
                source=clean_source,
                confidence=base_conf,
                status=target_status,
                evidence_key=sync_ev_key,
                independent_evidence=False,
                approved_by_operator=is_approved,
                publisher_name=f"Hermes Critic ({cid})",
                published_at=pb_created_at,
                evidence_excerpt=pb_summary or example or clean[:220],
                related_videos=pb_rel_videos,
                related_experiments=pb_rel_exps,
                verification_method=pb_verif,
            )
            entry_ids.append(int(entry["id"]))
            if is_new:
                created += 1
            else:
                reinforced += 1

        for rule in (playbook.get("prompt_lessons") or [])[:5]:
            _add("editorial_rule", str(rule), tags=[cid.lower(), "playbook", "rule"])
        for rule in (playbook.get("do_rules") or [])[:5]:
            _add("editorial_rule", str(rule), tags=[cid.lower(), "playbook", "do"])
        for hook in (playbook.get("winning_hooks") or [])[:5]:
            _add(
                "hook_pattern",
                f"Nhịp & góc mở hook đã thắng thật trên kênh {cid}: {hook}",
                title=str(hook)[:72],
                example=str(hook),
                tags=[cid.lower(), "winning_hook"],
            )
        for avoid in (playbook.get("avoid_rules") or [])[:4]:
            _add("anti_pattern", str(avoid), tags=[cid.lower(), "avoid"])
        for flop in (playbook.get("losing_examples") or [])[:4]:
            _add(
                "anti_pattern",
                f"Tránh lặp kiểu mở đầu/chủ đề flop: {flop}",
                title=f"Flop cần né: {str(flop)[:58]}",
                example=str(flop),
                tags=[cid.lower(), "flop_example"],
            )

        if created or reinforced:
            self._log_ingest(
                channel_id=cid,
                source_type=clean_source,
                source_label=f"Playbook v{pb_ver} ({playbook.get('model_used', '')})",
                created=created,
                reinforced=reinforced,
                model_used=str(playbook.get("model_used") or ""),
            )
        return {"created": created, "reinforced": reinforced, "entry_ids": entry_ids}

    def backfill_from_playbooks(
        self,
        playbooks_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Recover all real Gemini-learned lessons across all historical playbook versions."""
        path = Path(playbooks_path) if playbooks_path else (PROJECT_ROOT / "data" / "ai_learning_playbooks.json")
        if not path.is_file():
            return {"channels": 0, "created": 0, "reinforced": 0}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"Không đọc được file playbook: {exc}") from exc

        total_created = 0
        total_reinforced = 0
        per_channel: dict[str, dict[str, int]] = {}
        for cid, state in (data.items() if isinstance(data, dict) else []):
            if not isinstance(state, dict):
                continue
            ch_created = 0
            ch_reinforced = 0
            # Scan active_playbook plus latest 3 real Gemini historical versions
            candidates: list[Mapping[str, Any]] = []
            if isinstance(state.get("active_playbook"), dict):
                candidates.append(state["active_playbook"])
            versions = state.get("versions") or []
            if isinstance(versions, list):
                gemini_versions = [
                    v for v in versions
                    if isinstance(v, dict) and str(v.get("model_used") or "") != "statistical_fallback"
                ]
                candidates.extend(gemini_versions[-3:])

            for pb in candidates:
                out = self.sync_playbook(
                    cid,
                    pb,
                    source="critic_generated",
                    approved=bool(pb.get("approved_at")),
                )
                ch_created += out["created"]
                ch_reinforced += out["reinforced"]

            per_channel[cid] = {"created": ch_created, "reinforced": ch_reinforced}
            total_created += ch_created
            total_reinforced += ch_reinforced

        return {
            "channels": len(per_channel),
            "created": total_created,
            "reinforced": total_reinforced,
            "per_channel": per_channel,
        }

    # ------------------------------------------------------------------
    # Hypothesis Verification Loop (P2 #10-#14: Experiment-Backed)
    # ------------------------------------------------------------------
    def _append_related_experiment_to_entry(
        self,
        conn: sqlite3.Connection,
        entry_id: int | None,
        tags_to_add: list[str],
        videos_to_add: list[str] | None = None,
    ) -> None:
        if entry_id is None:
            return
        row = conn.execute(
            "SELECT related_experiments_json, related_videos_json FROM knowledge_entries WHERE id = ?",
            (int(entry_id),),
        ).fetchone()
        if row is None:
            return
        rel_exps = self._parse_json_str_list(row["related_experiments_json"])
        for tag in tags_to_add:
            clean_tag = str(tag or "").strip()[:200]
            if clean_tag and clean_tag not in rel_exps:
                rel_exps.append(clean_tag)
        rel_vids = self._parse_json_str_list(row["related_videos_json"])
        for vid in (videos_to_add or [])[:6]:
            clean_vid = str(vid or "").strip()[:300]
            if clean_vid and clean_vid not in rel_vids:
                rel_vids.append(clean_vid)
        conn.execute(
            "UPDATE knowledge_entries SET related_experiments_json = ?, related_videos_json = ? WHERE id = ?",
            (
                json.dumps(rel_exps[-12:], ensure_ascii=False),
                json.dumps(rel_vids[-12:], ensure_ascii=False),
                int(entry_id),
            ),
        )

    def create_hypothesis(
        self,
        *,
        channel_id: str,
        hypothesis: str,
        target_metric: str = "median_watch_percentage",
        primary_metric: str | None = None,
        baseline_value: float | None = None,
        linked_entry_id: int | None = None,
        knowledge_id: int | None = None,
        experiment_id: str = "",
        tested_variable: str = "",
        story_type: str = "",
        control_value: Any = None,
        treatment_value: Any = None,
        changed_variables: list[str] | None = None,
        extra_changes: Mapping[str, Any] | None = None,
        auto_create_experiment: bool = False,
        experiment_status: str = "draft",
        experiments_path: str | Path | None = None,
        min_sample_per_arm: int = MIN_HYPOTHESIS_SAMPLE_PER_ARM,
        min_wait_hours: int = 48,
    ) -> dict[str, Any]:
        """Create a hypothesis strictly tied to a primary quality metric & optional Experiment (P2 #10-#14)."""
        from shared.core.experiment_manager import (
            DEFAULT_EXPERIMENTS_PATH,
            EXPERIMENT_VARIABLES,
            ExperimentManager,
            validate_experiment_design,
        )

        cid = _clean_channel_id(channel_id)
        clean_hyp = re.sub(r"\s+", " ", str(hypothesis or "")).strip()
        if len(clean_hyp) < 8:
            raise ValueError("Giả thuyết quá ngắn (tối thiểu 8 ký tự).")

        resolved_metric = normalize_hypothesis_primary_metric(primary_metric or target_metric)
        resolved_entry_id = (
            int(linked_entry_id)
            if linked_entry_id is not None
            else (int(knowledge_id) if knowledge_id is not None else None)
        )
        clean_exp_id = str(experiment_id or "").strip()
        clean_var = str(tested_variable or "").strip()
        clean_story_type = str(story_type or "").strip().lower()
        min_sample = max(MIN_HYPOTHESIS_SAMPLE_PER_ARM, int(min_sample_per_arm or MIN_HYPOTHESIS_SAMPLE_PER_ARM))

        # P2 #11: Always enforce single-variable design whenever variables/changes are specified
        if clean_var or changed_variables or extra_changes or auto_create_experiment:
            design_payload: dict[str, Any] = {
                "tested_variable": clean_var,
                "primary_metric": resolved_metric,
                "minimum_sample_size": min_sample,
            }
            if changed_variables:
                design_payload["changed_variables"] = list(changed_variables)
            if extra_changes:
                design_payload["extra_changes"] = dict(extra_changes)
            design = validate_experiment_design(design_payload)
            if not design["valid"]:
                raise ValueError(design["errors"][0])
            if auto_create_experiment and not clean_var:
                raise ValueError("Cần chọn đúng 1 `tested_variable` khi tạo Experiment cho giả thuyết.")
            if clean_var and clean_var not in EXPERIMENT_VARIABLES:
                raise ValueError(f"UNSUPPORTED_EXPERIMENT_VARIABLE:{clean_var}")

        exp_mgr_path = str(experiments_path or DEFAULT_EXPERIMENTS_PATH)
        exp_manager = ExperimentManager(exp_mgr_path)

        # If linking an existing experiment, validate its channel & sync variable/story_type
        existing_exp: dict[str, Any] | None = None
        if clean_exp_id and not auto_create_experiment and os.path.exists(exp_mgr_path):
            existing_exp = exp_manager.get(clean_exp_id)
            if existing_exp is not None:
                if existing_exp["channel_id"].lower() != cid.lower():
                    raise ValueError(
                        f"Experiment '{clean_exp_id}' thuộc kênh '{existing_exp['channel_id']}', "
                        f"không khớp với kênh '{cid}'."
                    )
                if not clean_var:
                    clean_var = str(existing_exp.get("tested_variable") or existing_exp.get("variable") or "")
                if not clean_story_type:
                    clean_story_type = str(existing_exp.get("story_type") or "")

        clean_baseline = float(baseline_value) if baseline_value is not None else None
        now = _utc_now()
        with _DB_LOCK, self._connect() as conn:
            # Avoid duplicating an identical in-progress hypothesis for the same channel
            existing = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE channel_id = ? AND status IN ('collecting_data', 'active')",
                (cid,),
            ).fetchall()
            for row in existing:
                if _lexical_similarity(clean_hyp, str(row["hypothesis"])) >= 0.85:
                    return self._row_to_hypothesis(row)

            init_note = (
                f"Đang thu thập mẫu thực nghiệm: cần Control ≥ {min_sample} & Treatment ≥ {min_sample} "
                f"video cùng kênh ({cid})"
                + (f" & story_type='{clean_story_type}'" if clean_story_type else " & cùng story_type")
                + "."
            )
            cur = conn.execute(
                """
                INSERT INTO learning_hypotheses (
                    channel_id, hypothesis, target_metric, baseline_value,
                    status, linked_entry_id, experiment_id, tested_variable,
                    story_type, control_count, treatment_count, min_sample_per_arm,
                    min_wait_hours, evidence_note, created_at
                ) VALUES (?, ?, ?, ?, 'collecting_data', ?, ?, ?, ?, 0, 0, ?, ?, ?, ?)
                """,
                (
                    cid,
                    clean_hyp,
                    resolved_metric,
                    clean_baseline,
                    resolved_entry_id,
                    clean_exp_id,
                    clean_var,
                    clean_story_type,
                    min_sample,
                    max(1, int(min_wait_hours or 48)),
                    init_note,
                    now,
                ),
            )
            hyp_id = int(cur.lastrowid)

            if auto_create_experiment:
                if control_value is None or treatment_value is None:
                    raise ValueError(
                        "Cần truyền đầy đủ `control_value` và `treatment_value` khác nhau để tạo Experiment."
                    )
                safe_cid = re.sub(r"[^A-Za-z0-9_.-]+", "_", cid).strip("_")[:24] or "ch"
                clean_exp_id = clean_exp_id or f"exp_h{hyp_id}_{safe_cid}_{clean_var}"[:78]
                created_exp = exp_manager.upsert({
                    "experiment_id": clean_exp_id,
                    "name": clean_hyp[:120],
                    "channel_id": cid,
                    "status": experiment_status or "draft",
                    "tested_variable": clean_var,
                    "knowledge_id": resolved_entry_id,
                    "hypothesis_id": hyp_id,
                    "story_type": clean_story_type,
                    "primary_metric": resolved_metric,
                    "minimum_sample_size": min_sample,
                    "variants": [
                        {"name": "control", "weight": 50, "changes": {clean_var: control_value}},
                        {"name": "treatment", "weight": 50, "changes": {clean_var: treatment_value}},
                    ],
                })
                clean_exp_id = created_exp["experiment_id"]
                conn.execute(
                    "UPDATE learning_hypotheses SET experiment_id = ? WHERE id = ?",
                    (clean_exp_id, hyp_id),
                )
            elif existing_exp is not None:
                # Sync bidirectional link knowledge_id + hypothesis_id -> ExperimentManager
                updated_exp = dict(existing_exp)
                updated_exp["hypothesis_id"] = hyp_id
                if resolved_entry_id is not None:
                    updated_exp["knowledge_id"] = resolved_entry_id
                try:
                    exp_manager.upsert(updated_exp)
                except ValueError:
                    pass

            if resolved_entry_id is not None:
                exp_tags = [f"hypothesis:#{hyp_id}"]
                if clean_exp_id:
                    exp_tags.append(f"experiment:{clean_exp_id}")
                self._append_related_experiment_to_entry(conn, resolved_entry_id, exp_tags)

            created_row = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
            ).fetchone()
            return self._row_to_hypothesis(created_row)

    def link_hypothesis_experiment(
        self,
        hypothesis_id: int,
        experiment_id: str,
        *,
        experiments_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Bind an existing hypothesis to a validated single-variable Experiment (P2 #10)."""
        from shared.core.experiment_manager import DEFAULT_EXPERIMENTS_PATH, ExperimentManager

        clean_exp_id = str(experiment_id or "").strip()
        if not clean_exp_id:
            raise ValueError("Cần cung cấp `experiment_id` hợp lệ.")
        exp_manager = ExperimentManager(str(experiments_path or DEFAULT_EXPERIMENTS_PATH))
        exp = exp_manager.get(clean_exp_id)
        if exp is None:
            raise ValueError(f"Không tìm thấy Experiment '{clean_exp_id}' trong Experiment Manager.")

        with _DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE id = ?", (int(hypothesis_id),)
            ).fetchone()
            if row is None:
                raise ValueError(f"Không tìm thấy giả thuyết #{hypothesis_id}.")
            if exp["channel_id"].lower() != str(row["channel_id"]).lower():
                raise ValueError(
                    f"Experiment '{clean_exp_id}' thuộc kênh '{exp['channel_id']}', "
                    f"không khớp với kênh '{row['channel_id']}'."
                )
            tested_var = str(exp.get("tested_variable") or exp.get("variable") or "")
            story_type = str(exp.get("story_type") or row["story_type"] or "")
            min_sample = max(
                MIN_HYPOTHESIS_SAMPLE_PER_ARM,
                int(exp.get("minimum_sample_size") or MIN_HYPOTHESIS_SAMPLE_PER_ARM),
            )
            conn.execute(
                """
                UPDATE learning_hypotheses
                SET experiment_id = ?, tested_variable = ?, story_type = ?, min_sample_per_arm = ?
                WHERE id = ?
                """,
                (clean_exp_id, tested_var, story_type, min_sample, int(hypothesis_id)),
            )
            linked_entry_id = int(row["linked_entry_id"]) if row["linked_entry_id"] is not None else None
            if linked_entry_id is not None:
                self._append_related_experiment_to_entry(
                    conn, linked_entry_id, [f"hypothesis:#{int(hypothesis_id)}", f"experiment:{clean_exp_id}"]
                )
            updated_exp = dict(exp)
            updated_exp["hypothesis_id"] = int(hypothesis_id)
            if linked_entry_id is not None:
                updated_exp["knowledge_id"] = linked_entry_id
            try:
                exp_manager.upsert(updated_exp)
            except ValueError:
                pass
            updated_row = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE id = ?", (int(hypothesis_id),)
            ).fetchone()
            return self._row_to_hypothesis(updated_row)

    def list_hypotheses(
        self,
        *,
        channel_id: str | None = None,
        status: str | None = None,
        limit: int = 60,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            clauses.append("channel_id = ?")
            params.append(_clean_channel_id(channel_id))
        if status:
            norm_st = str(status).strip().lower()
            if norm_st in {"collecting_data", "active"}:
                clauses.append("status IN ('collecting_data', 'active')")
            elif norm_st in VALID_HYPOTHESIS_STATUSES:
                clauses.append("status = ?")
                params.append(norm_st)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM learning_hypotheses {where} "
            "ORDER BY CASE status WHEN 'collecting_data' THEN 0 WHEN 'active' THEN 0 WHEN 'validated' THEN 1 ELSE 2 END, "
            "created_at DESC LIMIT ?"
        )
        params.append(max(1, min(int(limit), 200)))
        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_hypothesis(r) for r in rows]

    def evaluate_hypotheses(
        self,
        channel_metrics_map: Mapping[str, Mapping[str, Any]] | None = None,
        *,
        experiment_records: list[Mapping[str, Any]] | None = None,
        experiments_path: str | Path | None = None,
        performance_db_path: str | Path | None = None,
        force_evaluate: bool = False,
        minimum_group_size: int = 5,
    ) -> dict[str, Any]:
        """Evaluate hypotheses strictly via linked Experiment Manager video records (P2 #10-#14).

        Rules enforced:
        - #10: Traceability chain `knowledge_id -> hypothesis_id -> experiment_id -> control/treatment videos -> result`.
               NEVER validates or rejects a hypothesis from channel-wide aggregate metrics!
        - #12: Requires Control >= 30 AND Treatment >= 30 videos inside the same channel & story_type;
               otherwise status stays `collecting_data`.
        - #13: `force_evaluate=True` ONLY refreshes `provisional_report` (with exact missing counts)
               and NEVER transitions to `validated` or `rejected` when sample is insufficient.
        - #14: Evaluates the hypothesis's single `primary_metric` (retention/completion/share/save/follow),
               NEVER fills missing metrics with 0, and records views strictly as normalized secondary metrics.
        """
        from shared.core.experiment_manager import (
            DEFAULT_EXPERIMENTS_PATH,
            ExperimentManager,
            evaluate_experiment,
        )

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.replace(microsecond=0).isoformat()
        validated: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        provisional: list[dict[str, Any]] = []
        validated_entry_ids: list[int] = []

        exp_path_str = str(experiments_path or DEFAULT_EXPERIMENTS_PATH)
        exp_by_id: dict[str, dict[str, Any]] = {}
        exp_by_hyp_id: dict[int, dict[str, Any]] = {}
        if os.path.exists(exp_path_str):
            try:
                for exp_item in ExperimentManager(exp_path_str).list():
                    exp_by_id[exp_item["experiment_id"]] = exp_item
                    if exp_item.get("hypothesis_id") is not None:
                        exp_by_hyp_id[int(exp_item["hypothesis_id"])] = exp_item
            except Exception:
                pass

        all_records: list[dict[str, Any]] = []
        if experiment_records is not None:
            all_records = [dict(r) for r in experiment_records]
        else:
            try:
                from shared.services.performance_store import DEFAULT_PERFORMANCE_DB, PerformanceStore

                perf_path_str = str(performance_db_path or DEFAULT_PERFORMANCE_DB)
                if os.path.exists(perf_path_str):
                    with PerformanceStore(perf_path_str) as store:
                        all_records = store.list_measurements(limit=100_000)
            except Exception:
                all_records = []

        with _DB_LOCK, self._connect() as conn:
            active_rows = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE status IN ('collecting_data', 'active') ORDER BY created_at ASC"
            ).fetchall()

            for row in active_rows:
                hyp_id = int(row["id"])
                cid = str(row["channel_id"])
                row_keys = set(row.keys())
                exp_id = str(row["experiment_id"] or "").strip() if "experiment_id" in row_keys else ""
                min_sample = max(
                    MIN_HYPOTHESIS_SAMPLE_PER_ARM,
                    int(row["min_sample_per_arm"] or MIN_HYPOTHESIS_SAMPLE_PER_ARM)
                    if "min_sample_per_arm" in row_keys
                    else MIN_HYPOTHESIS_SAMPLE_PER_ARM,
                )
                raw_metric = str(row["target_metric"] or "median_watch_percentage")
                try:
                    metric_key = normalize_hypothesis_primary_metric(raw_metric)
                except ValueError:
                    # Legacy row created before P2 #14 with raw views -> keep collecting_data, never validate
                    prov_legacy = {
                        "provisional_only": True,
                        "reason": "legacy_view_metric_disallowed",
                        "primary_metric": raw_metric,
                        "control_count": 0,
                        "treatment_count": 0,
                        "min_sample_per_arm": min_sample,
                        "missing_control": min_sample,
                        "missing_treatment": min_sample,
                        "control_value": None,
                        "treatment_value": None,
                        "provisional_delta_pct": None,
                        "checked_at": now_iso,
                        "force_requested": bool(force_evaluate),
                    }
                    note_legacy = (
                        f"Chỉ số '{raw_metric}' là lượt xem thô (chỉ dùng làm chỉ số phụ). "
                        "Hãy tạo giả thuyết gắn Experiment với chỉ số chính retention/completion/share/save/follow."
                    )
                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data', provisional_report_json = ?, evidence_note = ?
                        WHERE id = ?
                        """,
                        (json.dumps(prov_legacy, ensure_ascii=False), note_legacy, hyp_id),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                exp = exp_by_id.get(exp_id) if exp_id else exp_by_hyp_id.get(hyp_id)
                if exp is None:
                    # P2 #10 & #13: NEVER fall back to channel-wide metrics — keep collecting_data!
                    prov_missing = {
                        "provisional_only": True,
                        "reason": "missing_experiment_link",
                        "experiment_id": exp_id or None,
                        "primary_metric": metric_key,
                        "control_count": 0,
                        "treatment_count": 0,
                        "min_sample_per_arm": min_sample,
                        "missing_control": min_sample,
                        "missing_treatment": min_sample,
                        "control_value": None,
                        "treatment_value": None,
                        "provisional_delta_pct": None,
                        "checked_at": now_iso,
                        "force_requested": bool(force_evaluate),
                    }
                    note_missing = (
                        f"Chưa liên kết Experiment Manager ({exp_id or 'chưa gán experiment_id'}). "
                        f"Cần Control 0/{min_sample} (thiếu {min_sample}) & Treatment 0/{min_sample} (thiếu {min_sample}) "
                        "video cùng kênh/story_type — không đánh giá bằng số liệu chung toàn kênh."
                    )
                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data', control_count = 0, treatment_count = 0,
                            provisional_report_json = ?, evidence_note = ?
                        WHERE id = ?
                        """,
                        (json.dumps(prov_missing, ensure_ascii=False), note_missing, hyp_id),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                exp_for_eval = dict(exp)
                exp_for_eval["primary_metric"] = metric_key
                exp_for_eval["minimum_sample_size"] = max(
                    min_sample,
                    int(exp.get("minimum_sample_size") or MIN_HYPOTHESIS_SAMPLE_PER_ARM),
                )
                row_story_type = str(row["story_type"] or "").strip().lower() if "story_type" in row_keys else ""
                if row_story_type and not exp_for_eval.get("story_type"):
                    exp_for_eval["story_type"] = row_story_type

                ch_views_baseline: float | None = None
                if isinstance(channel_metrics_map, Mapping):
                    ch_m = channel_metrics_map.get(cid)
                    if isinstance(ch_m, Mapping) and ch_m.get("median_views") is not None:
                        try:
                            v = float(ch_m["median_views"])
                            if v > 0:
                                ch_views_baseline = v
                        except (TypeError, ValueError):
                            pass

                eval_report = evaluate_experiment(
                    exp_for_eval,
                    all_records,
                    minimum_group_size=minimum_group_size,
                    channel_baseline_views=ch_views_baseline,
                )

                ctrl_name = eval_report["control_variant"]
                trt_name = eval_report["treatment_variant"]
                ctrl_cnt = int(eval_report["control_count"])
                trt_cnt = int(eval_report["treatment_count"])
                miss_ctrl = int(eval_report["missing_control"])
                miss_trt = int(eval_report["missing_treatment"])
                ctrl_vids = list(eval_report["control_video_ids"])
                trt_vids = list(eval_report["treatment_video_ids"])
                sec_metrics = eval_report["secondary_metrics"]
                tested_var = str(eval_report["tested_variable"])
                resolved_story_type = (
                    row_story_type
                    or str(eval_report.get("story_type_filter") or "")
                    or (eval_report["comparable_story_types"][0] if eval_report["comparable_story_types"] else "")
                )

                prov_ctrl = eval_report["provisional_primary_metric"].get(ctrl_name)
                prov_trt = eval_report["provisional_primary_metric"].get(trt_name)
                prov_delta = eval_report["provisional_delta_pct"]

                provisional_payload = {
                    "provisional_only": not bool(eval_report["eligible"]),
                    "status": eval_report["status"],
                    "experiment_id": eval_report["experiment_id"],
                    "tested_variable": tested_var,
                    "held_constant": eval_report["held_constant"],
                    "primary_metric": metric_key,
                    "lower_is_better": bool(eval_report["lower_is_better"]),
                    "control_variant": ctrl_name,
                    "treatment_variant": trt_name,
                    "control_count": ctrl_cnt,
                    "treatment_count": trt_cnt,
                    "raw_control_count": int(eval_report["raw_control_count"]),
                    "raw_treatment_count": int(eval_report["raw_treatment_count"]),
                    "min_sample_per_arm": int(eval_report["minimum_sample_size_per_variant"]),
                    "missing_control": miss_ctrl,
                    "missing_treatment": miss_trt,
                    "comparable_story_types": eval_report["comparable_story_types"],
                    "control_value": (
                        eval_report["balanced_primary_metric"].get(ctrl_name)
                        if eval_report["eligible"]
                        else prov_ctrl
                    ),
                    "treatment_value": (
                        eval_report["balanced_primary_metric"].get(trt_name)
                        if eval_report["eligible"]
                        else prov_trt
                    ),
                    "provisional_delta_pct": prov_delta,
                    "metric_available": bool(eval_report["metric_available"]),
                    "secondary_metrics": sec_metrics,
                    "views_baseline_scale": eval_report["views_baseline_scale"],
                    "checked_at": now_iso,
                    "force_requested": bool(force_evaluate),
                }

                # P2 #12, #13, #14: Insufficient sample, mismatched story_type, or missing metric ->
                # ALWAYS stay collecting_data (even when force_evaluate=True!), update provisional report only!
                if not eval_report["eligible"]:
                    if not eval_report["sample_sufficient"]:
                        mismatch_hint = ""
                        if (
                            (eval_report["raw_control_count"] > 0 or eval_report["raw_treatment_count"] > 0)
                            and ctrl_cnt == 0
                            and trt_cnt == 0
                        ):
                            mismatch_hint = " (các video hiện có khác story_type nên không thể ghép cặp so sánh)"
                        note_prov = (
                            f"Báo cáo tạm thời — chưa đủ mẫu{mismatch_hint}: "
                            f"Control {ctrl_cnt}/{min_sample} (còn thiếu {miss_ctrl} video), "
                            f"Treatment {trt_cnt}/{min_sample} (còn thiếu {miss_trt} video)."
                        )
                        if prov_ctrl is not None and prov_trt is not None and prov_delta is not None:
                            note_prov += (
                                f" Xu hướng tạm thời {metric_key}: {prov_ctrl:.2f} → {prov_trt:.2f} "
                                f"({prov_delta:+.1f}%) — giữ nguyên collecting_data."
                            )
                    else:
                        note_prov = (
                            f"Đủ mẫu ({ctrl_cnt}/{trt_cnt} video) nhưng thiếu dữ liệu chỉ số chính "
                            f"'{metric_key}' (None, không tự điền 0) — giữ nguyên collecting_data."
                        )

                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data',
                            experiment_id = ?, tested_variable = ?, story_type = ?,
                            control_count = ?, treatment_count = ?, min_sample_per_arm = ?,
                            control_video_ids_json = ?, treatment_video_ids_json = ?,
                            secondary_metrics_json = ?, provisional_report_json = ?,
                            evidence_note = ?
                        WHERE id = ?
                        """,
                        (
                            eval_report["experiment_id"],
                            tested_var,
                            resolved_story_type,
                            ctrl_cnt,
                            trt_cnt,
                            int(eval_report["minimum_sample_size_per_variant"]),
                            json.dumps(ctrl_vids, ensure_ascii=False),
                            json.dumps(trt_vids, ensure_ascii=False),
                            json.dumps(sec_metrics, ensure_ascii=False),
                            json.dumps(provisional_payload, ensure_ascii=False),
                            note_prov,
                            hyp_id,
                        ),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                # Eligible: Control >= 30 & Treatment >= 30 in same channel & story_type + primary metric present!
                ctrl_val = float(eval_report["balanced_primary_metric"][ctrl_name])
                trt_val = float(eval_report["balanced_primary_metric"][trt_name])
                delta_pct = eval_report["treatment_vs_control_delta_pct"]

                new_status = "collecting_data"
                note = ""
                if delta_pct is not None and delta_pct >= 5.0:
                    new_status = "validated"
                    note = (
                        f"[{eval_report['experiment_id']}] {metric_key} cải thiện +{delta_pct:.1f}% "
                        f"(Control {ctrl_val:.2f} [n={ctrl_cnt}] → Treatment {trt_val:.2f} [n={trt_cnt}], "
                        f"story_type={','.join(eval_report['comparable_story_types'])}) — xác nhận hiệu quả."
                    )
                elif delta_pct is not None and delta_pct <= -5.0:
                    new_status = "rejected"
                    note = (
                        f"[{eval_report['experiment_id']}] {metric_key} suy giảm {delta_pct:.1f}% "
                        f"(Control {ctrl_val:.2f} [n={ctrl_cnt}] → Treatment {trt_val:.2f} [n={trt_cnt}], "
                        f"story_type={','.join(eval_report['comparable_story_types'])}) — bác bỏ giả thuyết."
                    )
                else:
                    delta_str = f"{delta_pct:+.1f}%" if delta_pct is not None else "0.0%"
                    note = (
                        f"[{eval_report['experiment_id']}] Đủ mẫu (Control n={ctrl_cnt}, Treatment n={trt_cnt}) "
                        f"nhưng chênh lệch {metric_key} chỉ {delta_str} (Control {ctrl_val:.2f} → Treatment {trt_val:.2f}), "
                        "chưa vượt ngưỡng ±5%."
                    )
                    conn.execute(
                        """
                        UPDATE learning_hypotheses
                        SET status = 'collecting_data',
                            experiment_id = ?, tested_variable = ?, story_type = ?,
                            baseline_value = ?, observed_value = ?, delta_pct = ?,
                            control_count = ?, treatment_count = ?, min_sample_per_arm = ?,
                            control_video_ids_json = ?, treatment_video_ids_json = ?,
                            secondary_metrics_json = ?, provisional_report_json = ?,
                            evidence_note = ?
                        WHERE id = ?
                        """,
                        (
                            eval_report["experiment_id"],
                            tested_var,
                            resolved_story_type,
                            ctrl_val,
                            trt_val,
                            delta_pct,
                            ctrl_cnt,
                            trt_cnt,
                            int(eval_report["minimum_sample_size_per_variant"]),
                            json.dumps(ctrl_vids, ensure_ascii=False),
                            json.dumps(trt_vids, ensure_ascii=False),
                            json.dumps(sec_metrics, ensure_ascii=False),
                            json.dumps(provisional_payload, ensure_ascii=False),
                            note,
                            hyp_id,
                        ),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                    ).fetchone()
                    h_item = self._row_to_hypothesis(updated_row)
                    pending.append(h_item)
                    provisional.append(h_item)
                    continue

                conn.execute(
                    """
                    UPDATE learning_hypotheses
                    SET experiment_id = ?, tested_variable = ?, story_type = ?,
                        baseline_value = ?, observed_value = ?, delta_pct = ?,
                        status = ?, control_count = ?, treatment_count = ?, min_sample_per_arm = ?,
                        control_video_ids_json = ?, treatment_video_ids_json = ?,
                        secondary_metrics_json = ?, provisional_report_json = ?,
                        evidence_note = ?, evaluated_at = ?
                    WHERE id = ?
                    """,
                    (
                        eval_report["experiment_id"],
                        tested_var,
                        resolved_story_type,
                        ctrl_val,
                        trt_val,
                        delta_pct,
                        new_status,
                        ctrl_cnt,
                        trt_cnt,
                        int(eval_report["minimum_sample_size_per_variant"]),
                        json.dumps(ctrl_vids, ensure_ascii=False),
                        json.dumps(trt_vids, ensure_ascii=False),
                        json.dumps(sec_metrics, ensure_ascii=False),
                        json.dumps(provisional_payload, ensure_ascii=False),
                        note,
                        now_iso,
                        hyp_id,
                    ),
                )
                linked_id = row["linked_entry_id"]
                if linked_id is not None:
                    linked_row = conn.execute(
                        "SELECT * FROM knowledge_entries WHERE id = ?", (int(linked_id),)
                    ).fetchone()
                    if linked_row is not None:
                        conf = float(linked_row["confidence"] or 0.65)
                        wins = int(linked_row["wins_count"] or 0)
                        losses = int(linked_row["losses_count"] or 0)
                        lkeys = set(linked_row.keys())
                        emp_cnt = int(linked_row["empirical_support_count"] or 0) if "empirical_support_count" in lkeys else 0
                        ent_status = str(linked_row["status"] or "proposed")
                        ent_source = str(linked_row["source"] or "critic_generated")
                        ent_verif = str(linked_row["verification_method"] or "") if "verification_method" in lkeys else ""
                        rel_exps = self._parse_json_str_list(linked_row["related_experiments_json"]) if "related_experiments_json" in lkeys else []
                        rel_vids = self._parse_json_str_list(linked_row["related_videos_json"]) if "related_videos_json" in lkeys else []
                        for tag in (
                            f"experiment:{eval_report['experiment_id']}",
                            f"hypothesis:#{hyp_id} ({new_status}: {note[:90]})",
                        ):
                            if tag not in rel_exps:
                                rel_exps.append(tag)
                        rel_exps = rel_exps[-12:]
                        for vid in trt_vids[:6]:
                            if vid not in rel_vids:
                                rel_vids.append(vid)
                        rel_vids = rel_vids[-12:]
                        if new_status == "validated":
                            conf = min(0.99, round(conf + 0.12, 3))
                            wins += 1
                            emp_cnt += 1
                            ent_status = "validated"
                            ent_source = "experiment_result"
                            ent_verif = "ab_hypothesis_test"
                        else:
                            conf = max(0.10, round(conf - 0.15, 3))
                            losses += 1
                            ent_status = "rejected"
                            ent_verif = "ab_hypothesis_rejected"
                        emp_score = compute_empirical_support(
                            wins_count=wins,
                            losses_count=losses,
                            empirical_count=emp_cnt,
                            status=ent_status,
                            source=ent_source,
                            ab_test_passed=(new_status == "validated"),
                        )
                        ent_sq = compute_source_quality(
                            ent_source,
                            publisher_name=str(linked_row["publisher_name"] or "") if "publisher_name" in lkeys else "",
                            source_url=str(linked_row["source_url"] or "") if "source_url" in lkeys else "",
                        )
                        conn.execute(
                            """
                            UPDATE knowledge_entries
                            SET confidence = ?, wins_count = ?, losses_count = ?,
                                source_quality = ?, empirical_support = ?, empirical_support_count = ?,
                                status = ?, source = ?, verification_method = ?,
                                related_videos_json = ?, related_experiments_json = ?,
                                last_seen_at = ?, updated_at = ?, last_verified_at = ?
                            WHERE id = ?
                            """,
                            (
                                conf,
                                wins,
                                losses,
                                ent_sq,
                                emp_score,
                                emp_cnt,
                                ent_status,
                                ent_source,
                                ent_verif,
                                json.dumps(rel_vids, ensure_ascii=False),
                                json.dumps(rel_exps, ensure_ascii=False),
                                now_iso,
                                now_iso,
                                now_iso,
                                int(linked_id),
                            ),
                        )
                        if new_status == "validated":
                            validated_entry_ids.append(int(linked_id))

                updated_row = conn.execute(
                    "SELECT * FROM learning_hypotheses WHERE id = ?", (hyp_id,)
                ).fetchone()
                item = self._row_to_hypothesis(updated_row)
                if new_status == "validated":
                    validated.append(item)
                else:
                    rejected.append(item)

        promoted_global: list[dict[str, Any]] = []
        for eid in validated_entry_ids:
            promoted = self.maybe_promote_to_global(eid, ab_test_passed=True)
            if promoted is not None:
                promoted_global.append(promoted)

        return {
            "evaluated_at": now_iso,
            "validated": validated,
            "rejected": rejected,
            "pending": pending,
            "provisional": provisional,
            "promoted_global": promoted_global,
        }

    # ------------------------------------------------------------------
    # Knowledge Brain Map Graph & Coverage Heatmap
    # ------------------------------------------------------------------
    def build_knowledge_graph(
        self,
        *,
        include_archived: bool = False,
        channel_labels: Mapping[str, str] | None = None,
        max_cross_bridges: int = 36,
    ) -> dict[str, Any]:
        """Build full node-edge graph + coverage heatmap matrix for the Brain Map visualization."""
        status_clause = "" if include_archived else "WHERE status != 'archived'"
        with _DB_LOCK, self._connect() as conn:
            entry_rows = conn.execute(
                f"SELECT * FROM knowledge_entries {status_clause} ORDER BY confidence DESC, usage_count DESC, id DESC"
            ).fetchall()
            hyp_rows = conn.execute(
                "SELECT channel_id, status, COUNT(*) AS cnt FROM learning_hypotheses GROUP BY channel_id, status"
            ).fetchall()
            source_counts: dict[str, int] = {}
            try:
                src_rows = conn.execute(
                    "SELECT channel_id, COUNT(*) AS cnt FROM knowledge_sources WHERE enabled = 1 GROUP BY channel_id"
                ).fetchall()
                source_counts = {str(r["channel_id"]): int(r["cnt"]) for r in src_rows}
            except Exception:
                source_counts = {}

        entries = [self._row_to_entry(r) for r in entry_rows]

        # Build canonical channel order: _global + configured channels + any extra channels in DB
        labels_map: dict[str, str] = {GLOBAL_CHANNEL_ID: "Toàn hệ thống"}
        if channel_labels:
            for cid, label in channel_labels.items():
                clean = _clean_channel_id(cid)
                if clean:
                    labels_map[clean] = str(label or clean)
        else:
            try:
                from shared.core.metrics_collector import HUB_TO_ANALYTICS_CHANNELS

                for cid, meta in HUB_TO_ANALYTICS_CHANNELS.items():
                    labels_map[cid] = str(meta.get("display_name") or cid)
            except Exception:
                pass

        for e in entries:
            cid = e["channel_id"]
            if cid not in labels_map:
                if cid == COMPETITOR_STAGING_CHANNEL_ID:
                    labels_map[cid] = "Quan sát đối thủ (Chờ kiểm chứng)"
                else:
                    labels_map[cid] = cid

        hyp_by_ch: dict[str, dict[str, int]] = {}
        for r in hyp_rows:
            cid = str(r["channel_id"])
            bucket = hyp_by_ch.setdefault(cid, {"active": 0, "validated": 0, "rejected": 0})
            st = str(r["status"])
            if st == "collecting_data":
                bucket["active"] += int(r["cnt"])
            elif st in bucket:
                bucket[st] += int(r["cnt"])

        # Group entries by channel
        entries_by_ch: dict[str, list[dict[str, Any]]] = {cid: [] for cid in labels_map}
        for e in entries:
            entries_by_ch.setdefault(e["channel_id"], []).append(e)

        # Coverage Heatmap rows
        heatmap: list[dict[str, Any]] = []
        for cid, display_name in labels_map.items():
            ch_entries = entries_by_ch.get(cid) or []
            kind_counts = {k: 0 for k in VALID_KINDS}
            stage_counts_ch = {k: 0 for k in VALID_VERIFICATION_STAGES}
            conf_sum = 0.0
            usage_sum = 0
            for e in ch_entries:
                k = e["kind"]
                if k in kind_counts:
                    kind_counts[k] += 1
                st_k = str(e.get("verification_stage") or "observation")
                if st_k in stage_counts_ch:
                    stage_counts_ch[st_k] += 1
                conf_sum += float(e["confidence"])
                usage_sum += int(e["usage_count"])
            avg_conf = round(conf_sum / len(ch_entries), 3) if ch_entries else 0.0
            heatmap.append(
                {
                    "channel_id": cid,
                    "display_name": display_name,
                    "total": len(ch_entries),
                    "avg_confidence": avg_conf,
                    "verified_count": stage_counts_ch["verified"],
                    "by_verification_stage": stage_counts_ch,
                    "total_usage": usage_sum,
                    "sources_count": source_counts.get(cid, 0),
                    "counts": kind_counts,
                    "hypotheses": hyp_by_ch.get(cid, {"active": 0, "validated": 0, "rejected": 0}),
                }
            )

        # Graph Nodes & Edges
        generic_tags = {
            "playbook",
            "rule",
            "do",
            "avoid",
            "winning_hook",
            "flop_example",
            "editorial_rule",
            "hook_pattern",
            "anti_pattern",
            "domain_knowledge",
            "competitor_insight",
            "năm",
            "ngày",
            "tháng",
            "người",
            "việc",
            "nhiều",
            "chiếc",
            "cách",
            "điều",
            "hội",
            "ban",
            "dân",
            "nhà",
            "nước",
            "mới",
            "cũ",
            "lớn",
            "nhỏ",
            "thiếu",
            "tướng",
            "nguyễn",
            "trần",
            "phạm",
            "hoàng",
            "với",
            "trong",
            "được",
            "không",
            "theo",
            "những",
            "trước",
            "thành",
            "phần",
        }
        generic_tags.update(cid.lower() for cid in labels_map)

        def _is_meaningful_tag(raw_tag: Any) -> str:
            t = re.sub(r"\s+", " ", str(raw_tag or "")).strip().lower()
            if not t or t in generic_tags:
                return ""
            if re.fullmatch(r"[\d.,%+-]+", t):
                return ""
            if " " not in t and len(t) < 4:
                return ""
            return t

        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []

        global_entries = entries_by_ch.get(GLOBAL_CHANNEL_ID) or []
        nodes.append(
            {
                "id": f"hub:{GLOBAL_CHANNEL_ID}",
                "type": "core",
                "channel_id": GLOBAL_CHANNEL_ID,
                "label": "Não AI Toàn Hệ Thống",
                "count": len(global_entries),
                "avg_confidence": round(
                    sum(e["confidence"] for e in global_entries) / len(global_entries), 3
                )
                if global_entries
                else 0.0,
            }
        )

        # Channel nodes + Topic cluster nodes + Entry nodes
        channel_ids_non_global = [cid for cid in labels_map if cid != GLOBAL_CHANNEL_ID]
        for cid in channel_ids_non_global:
            ch_entries = entries_by_ch.get(cid) or []
            ch_node_id = f"ch:{cid}"
            avg_conf = (
                round(sum(e["confidence"] for e in ch_entries) / len(ch_entries), 3)
                if ch_entries
                else 0.0
            )
            nodes.append(
                {
                    "id": ch_node_id,
                    "type": "channel",
                    "channel_id": cid,
                    "label": labels_map[cid],
                    "count": len(ch_entries),
                    "avg_confidence": avg_conf,
                    "sources_count": source_counts.get(cid, 0),
                }
            )
            edges.append(
                {
                    "source": f"hub:{GLOBAL_CHANNEL_ID}",
                    "target": ch_node_id,
                    "kind": "core_channel",
                    "weight": 1.0,
                }
            )

        # Create up to 6 meaningful topic clusters per channel (tags appearing >= 2 times)
        entry_primary_topic: dict[int, str] = {}
        for cid in labels_map:
            ch_entries = entries_by_ch.get(cid) or []
            parent_id = f"hub:{GLOBAL_CHANNEL_ID}" if cid == GLOBAL_CHANNEL_ID else f"ch:{cid}"
            tag_freq: dict[str, int] = {}
            for e in ch_entries:
                for raw_tag in e.get("tags") or []:
                    t = _is_meaningful_tag(raw_tag)
                    if t:
                        tag_freq[t] = tag_freq.get(t, 0) + 1
            top_tags = [
                (t, cnt)
                for t, cnt in sorted(tag_freq.items(), key=lambda kv: (-kv[1], kv[0]))
                if cnt >= 2
            ][:6]
            top_tag_set = {t for t, _ in top_tags}
            for tag, cnt in top_tags:
                tag_node_id = f"tag:{cid}:{tag}"
                nodes.append(
                    {
                        "id": tag_node_id,
                        "type": "topic",
                        "channel_id": cid,
                        "label": f"#{tag}",
                        "tag": tag,
                        "count": cnt,
                    }
                )
                edges.append(
                    {
                        "source": parent_id,
                        "target": tag_node_id,
                        "kind": "channel_topic",
                        "weight": min(1.0, 0.35 + cnt * 0.08),
                    }
                )

            for e in ch_entries:
                e_node_id = f"entry:{e['id']}"
                matched_tag = next(
                    (
                        _is_meaningful_tag(t)
                        for t in (e.get("tags") or [])
                        if _is_meaningful_tag(t) in top_tag_set
                    ),
                    "",
                )
                if matched_tag:
                    entry_primary_topic[e["id"]] = f"tag:{cid}:{matched_tag}"
                nodes.append(
                    {
                        "id": e_node_id,
                        "type": "entry",
                        "entry_id": e["id"],
                        "channel_id": cid,
                        "kind": e["kind"],
                        "label": e["title"][:44],
                        "title": e["title"],
                        "content": e["content"],
                        "example_text": e["example_text"],
                        "tags": e["tags"],
                        "source": e["source"],
                        "confidence": e["confidence"],
                        "source_quality": e["source_quality"],
                        "empirical_support": e["empirical_support"],
                        "freshness": e["freshness"],
                        "final_priority": e["final_priority"],
                        "verification_stage": e["verification_stage"],
                        "verification_label": e["verification_label"],
                        "is_experiment_verified": e["is_experiment_verified"],
                        "operator_approved": e["operator_approved"],
                        "has_ab_evidence": e["has_ab_evidence"],
                        "source_url": e["source_url"],
                        "publisher_name": e["publisher_name"],
                        "related_experiments": e["related_experiments"],
                        "related_videos": e["related_videos"],
                        "do_not_apply_when": e["do_not_apply_when"],
                        "wins_count": e["wins_count"],
                        "losses_count": e["losses_count"],
                        "usage_count": e["usage_count"],
                        "status": e["status"],
                        "updated_at": e["updated_at"],
                    }
                )
                edges.append(
                    {
                        "source": entry_primary_topic.get(e["id"], parent_id),
                        "target": e_node_id,
                        "kind": "belongs_to",
                        "weight": round(0.4 + 0.6 * float(e["confidence"]), 3),
                    }
                )

        # Cross-channel semantic/tag bridges between high-confidence entries across different channels
        bridge_candidates: list[tuple[float, str, str, str]] = []
        top_pool = [e for e in entries if float(e["confidence"]) >= 0.65][:120]
        meaningful_tag_sets: dict[int, set[str]] = {
            e["id"]: {
                str(t).strip().lower()
                for t in (e.get("tags") or [])
                if len(str(t).strip()) >= 3 and str(t).strip().lower() not in generic_tags
            }
            for e in top_pool
        }
        for i in range(len(top_pool)):
            a = top_pool[i]
            tags_a = meaningful_tag_sets[a["id"]]
            for j in range(i + 1, len(top_pool)):
                b = top_pool[j]
                if a["channel_id"] == b["channel_id"]:
                    continue
                shared_tags = tags_a & meaningful_tag_sets[b["id"]]
                if shared_tags:
                    score = 0.55 + min(0.35, len(shared_tags) * 0.15)
                    bridge_candidates.append(
                        (score, f"entry:{a['id']}", f"entry:{b['id']}", next(iter(shared_tags)))
                    )
                else:
                    sim = _lexical_similarity(a["content"], b["content"])
                    if sim >= 0.36:
                        bridge_candidates.append((sim, f"entry:{a['id']}", f"entry:{b['id']}", "ngữ nghĩa"))

        bridge_candidates.sort(key=lambda item: item[0], reverse=True)
        used_degree: dict[str, int] = {}
        cross_bridges = 0
        for score, src_id, dst_id, reason in bridge_candidates:
            if cross_bridges >= max_cross_bridges:
                break
            if used_degree.get(src_id, 0) >= 2 or used_degree.get(dst_id, 0) >= 2:
                continue
            edges.append(
                {
                    "source": src_id,
                    "target": dst_id,
                    "kind": "cross_bridge",
                    "weight": round(score, 3),
                    "label": reason,
                }
            )
            used_degree[src_id] = used_degree.get(src_id, 0) + 1
            used_degree[dst_id] = used_degree.get(dst_id, 0) + 1
            cross_bridges += 1

        avg_all_conf = (
            round(sum(e["confidence"] for e in entries) / len(entries), 3) if entries else 0.0
        )
        stage_counts = {k: 0 for k in VALID_VERIFICATION_STAGES}
        for e in entries:
            st_key = str(e.get("verification_stage") or "observation")
            if st_key in stage_counts:
                stage_counts[st_key] += 1
        return {
            "summary": {
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "total_entries": len(entries),
                "total_channels": len(channel_ids_non_global),
                "avg_confidence": avg_all_conf,
                "total_verified": stage_counts["verified"],
                "by_verification_stage": stage_counts,
                "cross_bridges": cross_bridges,
            },
            "heatmap": heatmap,
            "nodes": nodes,
            "edges": edges,
        }


def _heuristic_distill_lines(raw_text: str, *, is_competitor: bool = False) -> list[dict[str, Any]]:
    """Deterministic offline splitter when Gemini API is unavailable."""
    chunks = [
        re.sub(r"^[\-\*\•\d\.\)\s]+", "", line).strip()
        for line in re.split(r"[\r\n]+", raw_text)
        if len(line.strip()) >= 18
    ]
    if not chunks:
        chunks = [re.sub(r"\s+", " ", raw_text).strip()[:280]]

    entries: list[dict[str, Any]] = []
    for chunk in chunks[:6]:
        lower = chunk.lower()
        if any(
            w in lower
            for w in ("tránh", "đừng", "cấm", "flop", "không nên", "tránh lỗi", "lỗi cần né", "sai lầm")
        ):
            kind = "anti_pattern"
        elif any(w in lower for w in ("hook", "mở đầu", "3 giây", "giật tít", "câu đầu")):
            kind = "hook_pattern"
        elif is_competitor:
            kind = "competitor_insight"
        else:
            kind = "domain_knowledge"
        tags = _tokenize_vi(chunk)[:5]
        entries.append(
            {
                "kind": kind,
                "title": chunk[:72],
                "content": chunk[:320],
                "example_text": "",
                "tags": tags,
            }
        )
    return entries


def retrieve_rag_knowledge_with_trace(
    channel_id: str,
    query_text: str = "",
    *,
    db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH,
    top_k: int = 6,
    record_usage: bool = True,
) -> dict[str, Any]:
    """Retrieve RAG knowledge text AND structured explainability items for decision logging (P5 #24/#25)."""
    path = Path(db_path)
    if not path.is_file():
        return {"block_text": "", "items": [], "query_domains": [], "cold_start_transfer": False}
    try:
        vault = KnowledgeVault(db_path=path)
        result = vault.retrieve_relevant(
            channel_id,
            query_text=query_text,
            top_k=top_k,
            min_confidence=0.45,
            record_usage=record_usage,
        )
    except Exception:
        return {"block_text": "", "items": [], "query_domains": [], "cold_start_transfer": False}

    lines: list[str] = []
    for item in result.get("rules_and_knowledge") or []:
        scope_note = " | liên kênh" if item.get("scope") == "cross_channel" else ""
        stage_label = (
            "Đã kiểm chứng A/B"
            if item.get("is_experiment_verified")
            else ("Duyệt dùng thử" if item.get("operator_approved") else str(item.get("verification_label") or "Đề xuất"))
        )
        lines.append(f"- [{stage_label}{scope_note}] {item['content']}")
    wins = result.get("winning_patterns") or []
    if wins:
        has_verified_win = any(bool(w.get("is_experiment_verified")) for w in wins[:2])
        win_heading = (
            "💡 CÔNG THỨC / HOOK ĐÃ KIỂM CHỨNG A/B CÙNG CHỦ ĐỀ: "
            if has_verified_win
            else "💡 MẪU HOOK THAM KHẢO ĐÃ DUYỆT CÙNG CHỦ ĐỀ: "
        )
        lines.append(
            win_heading
            + " | ".join(f'"{w["example_text"] or w["content"]}"' for w in wins[:2])
        )
    antis = result.get("anti_patterns") or []
    if antis:
        lines.append(
            "🚫 LỖI CẦN TRÁNH CHO CHỦ ĐỀ NÀY: "
            + " | ".join(f'"{a["content"]}"' for a in antis[:2])
        )
    return {
        "block_text": "\n".join(lines),
        "items": list(result.get("items") or []),
        "query_domains": list(result.get("query_domains") or []),
        "cold_start_transfer": bool(result.get("cold_start_transfer", False)),
    }


def format_rag_knowledge_block(
    channel_id: str,
    query_text: str = "",
    *,
    db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH,
    top_k: int = 6,
) -> str:
    """Build a compact prompt block of context-relevant long-term knowledge for PromptBuilder / Editorial Writer."""
    traced = retrieve_rag_knowledge_with_trace(
        channel_id,
        query_text=query_text,
        db_path=db_path,
        top_k=top_k,
        record_usage=True,
    )
    return str(traced.get("block_text") or "")
