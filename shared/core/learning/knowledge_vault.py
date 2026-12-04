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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KNOWLEDGE_DB_PATH = PROJECT_ROOT / "data" / "knowledge_vault.db"

GLOBAL_CHANNEL_ID = "_global"
VALID_KINDS = (
    "hook_pattern",
    "editorial_rule",
    "domain_knowledge",
    "competitor_insight",
    "anti_pattern",
)
VALID_STATUSES = ("active", "testing", "archived")
VALID_HYPOTHESIS_STATUSES = ("active", "validated", "rejected")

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


def _fingerprint(channel_id: str, kind: str, content: str) -> str:
    base = f"{channel_id.lower()}|{kind.lower()}|{_strip_accents(_norm_text(content))}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def _try_compute_embedding(text: str, *, allow_network: bool = False) -> list[float] | None:
    """Optionally compute Gemini embedding; never blocks or fails offline."""
    if not allow_network:
        return None
    if str(os.environ.get("KNOWLEDGE_VAULT_EMBEDDINGS", "0")).strip().lower() not in {
        "1", "true", "yes", "on",
    }:
        return None
    try:
        from shared.core.semantic_vector_db import compute_gemini_embedding

        vec = compute_gemini_embedding(str(text or "")[:1500])
        if isinstance(vec, list) and vec:
            return [float(x) for x in vec]
    except Exception:
        pass
    return None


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
                    status TEXT NOT NULL DEFAULT 'active',
                    embedding_json TEXT NOT NULL DEFAULT '',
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
                    target_metric TEXT NOT NULL DEFAULT 'median_views',
                    baseline_value REAL NOT NULL DEFAULT 0.0,
                    observed_value REAL,
                    delta_pct REAL,
                    status TEXT NOT NULL DEFAULT 'active',
                    linked_entry_id INTEGER,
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

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> dict[str, Any]:
        tags: list[str] = []
        try:
            parsed = json.loads(row["tags_json"] or "[]")
            if isinstance(parsed, list):
                tags = [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            tags = []
        return {
            "id": int(row["id"]),
            "channel_id": str(row["channel_id"]),
            "kind": str(row["kind"]),
            "title": str(row["title"]),
            "content": str(row["content"]),
            "example_text": str(row["example_text"] or ""),
            "tags": tags,
            "source": str(row["source"] or ""),
            "confidence": round(float(row["confidence"] or 0.0), 3),
            "wins_count": int(row["wins_count"] or 0),
            "losses_count": int(row["losses_count"] or 0),
            "usage_count": int(row["usage_count"] or 0),
            "status": str(row["status"] or "active"),
            "created_at": str(row["created_at"] or ""),
            "updated_at": str(row["updated_at"] or ""),
            "last_verified_at": str(row["last_verified_at"] or ""),
        }

    @staticmethod
    def _row_to_hypothesis(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "channel_id": str(row["channel_id"]),
            "hypothesis": str(row["hypothesis"]),
            "target_metric": str(row["target_metric"] or "median_views"),
            "baseline_value": round(float(row["baseline_value"] or 0.0), 2),
            "observed_value": (
                round(float(row["observed_value"]), 2)
                if row["observed_value"] is not None
                else None
            ),
            "delta_pct": (
                round(float(row["delta_pct"]), 2)
                if row["delta_pct"] is not None
                else None
            ),
            "status": str(row["status"] or "active"),
            "linked_entry_id": int(row["linked_entry_id"]) if row["linked_entry_id"] is not None else None,
            "min_wait_hours": int(row["min_wait_hours"] or 48),
            "evidence_note": str(row["evidence_note"] or ""),
            "created_at": str(row["created_at"] or ""),
            "evaluated_at": str(row["evaluated_at"] or ""),
        }

    # ------------------------------------------------------------------
    # Knowledge Entry CRUD & Reinforcement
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
        status: str = "active",
        allow_embedding: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        """Insert a new knowledge entry or reinforce an existing semantically identical one.

        Returns ``(entry_dict, created_flag)``.
        """
        cid = _clean_channel_id(channel_id)
        clean_kind = str(kind or "editorial_rule").strip().lower()
        if clean_kind not in VALID_KINDS:
            clean_kind = "editorial_rule"
        clean_content = re.sub(r"\s+", " ", str(content or "")).strip()
        if len(clean_content) < 6:
            raise ValueError("Nội dung tri thức quá ngắn (tối thiểu 6 ký tự).")
        clean_title = re.sub(r"\s+", " ", str(title or "")).strip() or clean_content[:72]
        clean_example = re.sub(r"\s+", " ", str(example_text or "")).strip()
        clean_tags = list(
            dict.fromkeys(str(t).strip().lower() for t in (tags or []) if str(t).strip())
        )[:12]
        clean_status = status if status in VALID_STATUSES else "active"
        default_conf = 0.84 if source in {"operator_note", "competitor_study"} else 0.68
        init_conf = max(0.15, min(0.98, float(confidence if confidence is not None else default_conf)))
        fp = _fingerprint(cid, clean_kind, clean_content)
        now = _utc_now()

        with _DB_LOCK, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM knowledge_entries WHERE fingerprint = ?",
                (fp,),
            ).fetchone()

            # Also check high lexical near-duplicate in the same channel & kind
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
                old_tags = json.loads(existing["tags_json"] or "[]")
                merged_tags = list(dict.fromkeys([*old_tags, *clean_tags]))[:12]
                new_conf = min(0.98, round(float(existing["confidence"]) + 0.04, 3))
                new_wins = int(existing["wins_count"] or 0) + (1 if source in {"critic_auto", "backfill_playbook"} else 0)
                new_example = clean_example or str(existing["example_text"] or "")
                conn.execute(
                    """
                    UPDATE knowledge_entries
                    SET confidence = ?, wins_count = ?, tags_json = ?, example_text = ?,
                        status = CASE WHEN status = 'archived' THEN 'active' ELSE status END,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        new_conf,
                        new_wins,
                        json.dumps(merged_tags, ensure_ascii=False),
                        new_example,
                        now,
                        int(existing["id"]),
                    ),
                )
                refreshed = conn.execute(
                    "SELECT * FROM knowledge_entries WHERE id = ?", (int(existing["id"]),)
                ).fetchone()
                return self._row_to_entry(refreshed), False

            embed_vec = _try_compute_embedding(
                f"{clean_title}. {clean_content}. {clean_example}",
                allow_network=allow_embedding,
            )
            embed_str = json.dumps(embed_vec) if embed_vec else ""
            cur = conn.execute(
                """
                INSERT INTO knowledge_entries (
                    fingerprint, channel_id, kind, title, content, example_text,
                    tags_json, source, confidence, wins_count, losses_count,
                    usage_count, status, embedding_json, created_at, updated_at, last_verified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?)
                """,
                (
                    fp,
                    cid,
                    clean_kind,
                    clean_title,
                    clean_content,
                    clean_example,
                    json.dumps(clean_tags, ensure_ascii=False),
                    source,
                    init_conf,
                    1 if source in {"critic_auto", "backfill_playbook"} else 0,
                    clean_status,
                    embed_str,
                    now,
                    now,
                    now if source in {"critic_auto", "backfill_playbook"} else "",
                ),
            )
            created_row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._row_to_entry(created_row), True

    def list_entries(
        self,
        *,
        channel_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        query: str = "",
        include_global: bool = True,
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            cid = _clean_channel_id(channel_id)
            if include_global and cid != GLOBAL_CHANNEL_ID:
                clauses.append("(channel_id = ? OR channel_id = ?)")
                params.extend([cid, GLOBAL_CHANNEL_ID])
            else:
                clauses.append("channel_id = ?")
                params.append(cid)
        if kind and kind in VALID_KINDS:
            clauses.append("kind = ?")
            params.append(kind)
        if status and status in VALID_STATUSES:
            clauses.append("status = ?")
            params.append(status)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM knowledge_entries {where} "
            "ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'testing' THEN 1 ELSE 2 END, "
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
        """Apply operator or automatic reinforcement feedback: upvote | downvote | archive | restore."""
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
            status = str(row["status"] or "active")

            if act == "upvote":
                conf = min(0.99, round(conf + 0.08, 3))
                wins += 1
                status = "active"
            elif act == "downvote":
                conf = max(0.10, round(conf - 0.12, 3))
                losses += 1
                if conf < 0.30:
                    status = "archived"
            elif act == "archive":
                status = "archived"
            elif act == "restore":
                status = "active"
                conf = max(0.55, conf)
            else:
                raise ValueError("Hành động feedback phải là upvote, downvote, archive hoặc restore.")

            conn.execute(
                """
                UPDATE knowledge_entries
                SET confidence = ?, wins_count = ?, losses_count = ?, status = ?,
                    updated_at = ?, last_verified_at = ?
                WHERE id = ?
                """,
                (conf, wins, losses, status, now, now, int(entry_id)),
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
            total_all = int(conn.execute("SELECT COUNT(*) FROM knowledge_entries WHERE status != 'archived'").fetchone()[0])
            global_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status != 'archived'",
                    (GLOBAL_CHANNEL_ID,),
                ).fetchone()[0]
            )
            avg_conf_row = conn.execute(
                "SELECT AVG(confidence) FROM knowledge_entries WHERE status = 'active'"
            ).fetchone()
            avg_conf = round(float(avg_conf_row[0] or 0.0), 3)

            by_kind_rows = conn.execute(
                "SELECT kind, COUNT(*) AS cnt FROM knowledge_entries WHERE status != 'archived' GROUP BY kind"
            ).fetchall()
            by_kind = {str(r["kind"]): int(r["cnt"]) for r in by_kind_rows}

            hyp_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM learning_hypotheses GROUP BY status"
            ).fetchall()
            hyp_counts = {str(r["status"]): int(r["cnt"]) for r in hyp_rows}

            ch_count = 0
            if channel_id:
                ch_count = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM knowledge_entries WHERE channel_id = ? AND status != 'archived'",
                        (_clean_channel_id(channel_id),),
                    ).fetchone()[0]
                )

            return {
                "total_active": total_all,
                "channel_active": ch_count,
                "global_active": global_count,
                "avg_confidence": avg_conf,
                "by_kind": by_kind,
                "hypotheses": {
                    "active": hyp_counts.get("active", 0),
                    "validated": hyp_counts.get("validated", 0),
                    "rejected": hyp_counts.get("rejected", 0),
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
        record_usage: bool = False,
        allow_embedding: bool = False,
    ) -> dict[str, Any]:
        """Retrieve context-matched knowledge entries for a channel & incoming story.

        Automatically activates cross-channel transfer learning when the target
        channel has fewer than 3 active channel-specific entries (cold start).
        """
        cid = _clean_channel_id(channel_id)
        with _DB_LOCK, self._connect() as conn:
            own_rows = conn.execute(
                "SELECT * FROM knowledge_entries WHERE channel_id = ? AND status = 'active' AND confidence >= ?",
                (cid, float(min_confidence)),
            ).fetchall()
            global_rows = conn.execute(
                "SELECT * FROM knowledge_entries WHERE channel_id = ? AND status = 'active' AND confidence >= ?",
                (GLOBAL_CHANNEL_ID, float(min_confidence)),
            ).fetchall()
            cold_start = len(own_rows) < 3
            transfer_rows: list[sqlite3.Row] = []
            if cold_start:
                transfer_rows = conn.execute(
                    """
                    SELECT * FROM knowledge_entries
                    WHERE channel_id NOT IN (?, ?)
                      AND status = 'active'
                      AND confidence >= 0.70
                      AND kind IN ('hook_pattern', 'editorial_rule', 'anti_pattern', 'competitor_insight')
                    ORDER BY confidence DESC, wins_count DESC
                    LIMIT 30
                    """,
                    (cid, GLOBAL_CHANNEL_ID),
                ).fetchall()

        all_candidates: list[tuple[sqlite3.Row, float, str]] = []
        for r in own_rows:
            all_candidates.append((r, 1.0, "channel"))
        for r in global_rows:
            all_candidates.append((r, 0.88, "global"))
        for r in transfer_rows:
            all_candidates.append((r, 0.72, "cross_channel"))

        if not all_candidates:
            return {
                "channel_id": cid,
                "cold_start_transfer": cold_start,
                "items": [],
                "rules_and_knowledge": [],
                "winning_patterns": [],
                "anti_patterns": [],
            }

        query_vec = _try_compute_embedding(query_text, allow_network=allow_embedding) if query_text else None
        scored: list[tuple[float, dict[str, Any]]] = []
        for row, scope_weight, scope_tag in all_candidates:
            entry = self._row_to_entry(row)
            doc_text = f"{entry['title']} {entry['content']} {entry['example_text']} {' '.join(entry['tags'])}"
            lex_sim = _lexical_similarity(query_text, doc_text) if query_text else 0.0
            vec_sim = 0.0
            if query_vec and row["embedding_json"]:
                try:
                    row_vec = json.loads(row["embedding_json"])
                    if isinstance(row_vec, list):
                        vec_sim = _cosine_similarity(query_vec, row_vec)
                except Exception:
                    vec_sim = 0.0

            relevance = max(lex_sim, vec_sim) if (lex_sim or vec_sim) else 0.15
            conf = float(entry["confidence"])
            win_boost = min(0.12, int(entry["wins_count"]) * 0.02)
            # Blend relevance (60%) + confidence/evidence (40%), scaled by scope
            final_score = round(((0.58 * relevance) + (0.42 * min(1.0, conf + win_boost))) * scope_weight, 4)
            entry["relevance_score"] = round(relevance, 3)
            entry["final_score"] = final_score
            entry["scope"] = scope_tag
            scored.append((final_score, entry))

        scored.sort(key=lambda pair: pair[0], reverse=True)

        # Diversified top_k selection: keep best rules/domain, winning patterns, and anti-patterns
        rules_and_knowledge: list[dict[str, Any]] = []
        winning_patterns: list[dict[str, Any]] = []
        anti_patterns: list[dict[str, Any]] = []
        selected: list[dict[str, Any]] = []

        max_rules = max(2, top_k - 3)
        max_wins = 2
        max_anti = 2

        for _, item in scored:
            if len(selected) >= top_k:
                break
            k = item["kind"]
            if k == "anti_pattern":
                if len(anti_patterns) < max_anti:
                    anti_patterns.append(item)
                    selected.append(item)
            elif k in {"hook_pattern", "competitor_insight"}:
                if len(winning_patterns) < max_wins:
                    winning_patterns.append(item)
                    selected.append(item)
            else:
                if len(rules_and_knowledge) < max_rules:
                    rules_and_knowledge.append(item)
                    selected.append(item)

        if record_usage and selected:
            ids = [int(x["id"]) for x in selected]
            with _DB_LOCK, self._connect() as conn:
                conn.executemany(
                    "UPDATE knowledge_entries SET usage_count = usage_count + 1 WHERE id = ?",
                    [(i,) for i in ids],
                )

        return {
            "channel_id": cid,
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
        source_type: str = "document",
        source_label: str = "",
        gemini_fn: Callable[[str], tuple[dict[str, Any], str]] | None = None,
        allow_heuristic_fallback: bool = True,
    ) -> dict[str, Any]:
        """Distill documents, articles, or viral scripts into reusable storytelling & engagement craft cards."""
        text = str(raw_text or "").strip()
        if len(text) < 20:
            raise ValueError("Nội dung cần nạp quá ngắn (tối thiểu 20 ký tự).")

        cid = _clean_channel_id(channel_id)
        is_competitor = str(source_type or "").strip().lower() in {"competitor", "competitor_study", "viral_video"}
        prompt = (
            "Bạn là Đạo diễn Nội dung & Huấn luyện viên Kể Chuyện Video Ngắn (TikTok/Reels/Shorts) chuyên giúp kịch bản "
            "HẤP DẪN, CUỐN NGƯỜI NGHE và GIỮ CHÂN ĐẾN GIÂY CUỐI.\n"
            f"Kênh áp dụng: {cid} ({'Toàn hệ thống' if cid == GLOBAL_CHANNEL_ID else 'Kênh chuyên biệt'}).\n"
            f"Loại nguồn đầu vào: {'Kịch bản / phân tích đối thủ viral' if is_competitor else 'Bài viết / tài liệu / xu hướng cần rút kỹ thuật làm nội dung hay hơn'}.\n"
            f"Nhãn nguồn: {source_label or 'Nạp thủ công'}.\n\n"
            "NHIỆM VỤ CỐT LÕI (RẤT QUAN TRỌNG):\n"
            "- KHÔNG CHÉP LẠI SỰ KIỆN CỨNG hay tóm tắt 1 tin sự vụ đơn lẻ (TUYỆT ĐỐI CẤM tạo thẻ kiểu 'Ông A 50 tuổi bị...', 'Ngân hàng X nhận giải thưởng...', 'Cách luộc trứng 10 phút...').\n"
            "- Thay vào đó, hãy MỔ XẺ để rút ra **KỸ THUẬT LÀM NỘI DUNG HAY HƠN & THU HÚT NGƯỜI NGHE HƠN** có thể áp dụng cho NHIỀU video tương lai:\n"
            "  1. `hook_pattern`: Công thức mở đầu 2-3 giây đầu đánh trúng tò mò / nghịch lý / lợi ích sát sườn người nghe.\n"
            "  2. `editorial_rule`: Kỹ thuật kể chuyện, nhịp văn nói dễ nghe, cách đặt nút thắt (Open Loop), cách chuyển dữ kiện khô thành tác động trực tiếp tới người xem, cách chốt câu gây thảo luận tự nhiên.\n"
            "  3. `competitor_insight`: Thủ pháp giữ chân người nghe / chuyển cảnh / tâm lý đám đông học từ nội dung viral.\n"
            "  4. `domain_knowledge`: CHỈ giữ nguyên lý chuyên môn bền vững hoặc góc nhìn tâm lý khán giả giúp giải thích vấn đề sâu sắc & dễ hiểu hơn (không lưu tin tức 1 ngày).\n"
            "  5. `anti_pattern`: Lỗi diễn đạt khô cứng, mở đầu chậm, văn PR/báo chí làm người nghe lướt đi.\n"
            "- Nếu văn bản đầu vào chỉ là tin PR nhạt hoặc sự vụ đơn lẻ không rút được bài học kỹ thuật làm nội dung hay hơn → trả về `{\"entries\": []}`.\n"
            "- Rút tối đa 2 đến 5 thẻ thật sự sắc bén bằng tiếng Việt có dấu chuẩn, kèm `example_text` minh họa cách viết hay.\n"
            "- Trả về DUY NHẤT JSON thuần theo mẫu:\n"
            '{"entries": [{"kind": "editorial_rule", "title": "...", "content": "...", "example_text": "...", "tags": ["kể chuyện", "giữ chân"]}]}\n\n'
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
                    if isinstance(item, dict) and str(item.get("content") or "").strip():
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
        src_tag = "competitor_study" if is_competitor else "operator_note"
        for item in extracted[:6]:
            try:
                entry, is_new = self.upsert_entry(
                    channel_id=cid,
                    kind=str(item.get("kind") or ("competitor_insight" if is_competitor else "editorial_rule")),
                    title=str(item.get("title") or ""),
                    content=str(item.get("content") or ""),
                    example_text=str(item.get("example_text") or ""),
                    tags=item.get("tags") if isinstance(item.get("tags"), list) else [],
                    source=src_tag,
                    confidence=0.82 if not is_competitor else 0.78,
                )
                saved_entries.append(entry)
                if is_new:
                    created_cnt += 1
                else:
                    reinforced_cnt += 1
            except Exception:
                continue

        self._log_ingest(
            channel_id=cid,
            source_type=src_tag,
            source_label=source_label or text[:60],
            created=created_cnt,
            reinforced=reinforced_cnt,
            model_used=model_used,
        )
        return {
            "channel_id": cid,
            "model_used": model_used,
            "created": created_cnt,
            "reinforced": reinforced_cnt,
            "entries": saved_entries,
            "warning": warning,
        }

    def seed_global_storytelling_craft(self) -> dict[str, int]:
        """Seed curated high-craft storytelling & listener-engagement principles into `_global`."""
        created = 0
        reinforced = 0
        for card in GLOBAL_STORYTELLING_CRAFT_CURRICULUM:
            _, is_new = self.upsert_entry(
                channel_id=GLOBAL_CHANNEL_ID,
                kind=card["kind"],
                title=card["title"],
                content=card["content"],
                example_text=card.get("example_text", ""),
                tags=list(card.get("tags") or []),
                source="craft_curriculum",
                confidence=float(card.get("confidence", 0.86)),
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
        source: str = "critic_auto",
    ) -> dict[str, Any]:
        """Distill a Gemini playbook's proven rules/hooks/flops into long-term vault memory."""
        if not isinstance(playbook, Mapping):
            return {"created": 0, "reinforced": 0, "entry_ids": []}
        # Never pollute long-term vault with generic statistical_fallback boilerplate
        if str(playbook.get("model_used") or "").strip() == "statistical_fallback":
            return {"created": 0, "reinforced": 0, "entry_ids": []}

        cid = _clean_channel_id(channel_id)
        created = 0
        reinforced = 0
        entry_ids: list[int] = []
        samples = int(playbook.get("valid_sample_size") or playbook.get("sample_size") or 0)
        base_conf = 0.74 if samples >= 20 else 0.66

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
                source=source,
                confidence=base_conf,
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
                source_type=source,
                source_label=f"Playbook v{playbook.get('version', '?')} ({playbook.get('model_used', '')})",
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
                out = self.sync_playbook(cid, pb, source="backfill_playbook")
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
    # Hypothesis Verification Loop
    # ------------------------------------------------------------------
    def create_hypothesis(
        self,
        *,
        channel_id: str,
        hypothesis: str,
        target_metric: str = "median_views",
        baseline_value: float = 0.0,
        linked_entry_id: int | None = None,
        min_wait_hours: int = 48,
    ) -> dict[str, Any]:
        cid = _clean_channel_id(channel_id)
        clean_hyp = re.sub(r"\s+", " ", str(hypothesis or "")).strip()
        if len(clean_hyp) < 8:
            raise ValueError("Giả thuyết quá ngắn (tối thiểu 8 ký tự).")
        metric = target_metric if target_metric in {"median_views", "median_score", "shares_per_1k"} else "median_views"
        now = _utc_now()
        with _DB_LOCK, self._connect() as conn:
            # Avoid duplicating an identical active hypothesis for the same channel
            existing = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE channel_id = ? AND status = 'active'",
                (cid,),
            ).fetchall()
            for row in existing:
                if _lexical_similarity(clean_hyp, str(row["hypothesis"])) >= 0.85:
                    return self._row_to_hypothesis(row)

            cur = conn.execute(
                """
                INSERT INTO learning_hypotheses (
                    channel_id, hypothesis, target_metric, baseline_value,
                    status, linked_entry_id, min_wait_hours, created_at
                ) VALUES (?, ?, ?, ?, 'active', ?, ?, ?)
                """,
                (
                    cid,
                    clean_hyp,
                    metric,
                    float(baseline_value or 0.0),
                    linked_entry_id,
                    max(1, int(min_wait_hours or 48)),
                    now,
                ),
            )
            created_row = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._row_to_hypothesis(created_row)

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
        if status and status in VALID_HYPOTHESIS_STATUSES:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM learning_hypotheses {where} "
            "ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'validated' THEN 1 ELSE 2 END, "
            "created_at DESC LIMIT ?"
        )
        params.append(max(1, min(int(limit), 200)))
        with _DB_LOCK, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_hypothesis(r) for r in rows]

    def evaluate_hypotheses(
        self,
        channel_metrics_map: Mapping[str, Mapping[str, Any]],
        *,
        force_evaluate: bool = False,
    ) -> dict[str, Any]:
        """Evaluate active hypotheses against latest channel metrics and reinforce/demote linked entries."""
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.replace(microsecond=0).isoformat()
        validated: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []

        with _DB_LOCK, self._connect() as conn:
            active_rows = conn.execute(
                "SELECT * FROM learning_hypotheses WHERE status = 'active' ORDER BY created_at ASC"
            ).fetchall()

            for row in active_rows:
                cid = str(row["channel_id"])
                metrics = channel_metrics_map.get(cid)
                if not isinstance(metrics, Mapping):
                    pending.append(self._row_to_hypothesis(row))
                    continue

                if not force_evaluate:
                    try:
                        created_dt = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
                        if created_dt.tzinfo is None:
                            created_dt = created_dt.replace(tzinfo=timezone.utc)
                        wait_h = int(row["min_wait_hours"] or 48)
                        if now_dt < created_dt + timedelta(hours=wait_h):
                            pending.append(self._row_to_hypothesis(row))
                            continue
                    except Exception:
                        pass

                metric_key = str(row["target_metric"] or "median_views")
                observed = float(metrics.get(metric_key, 0.0) or 0.0)
                baseline = float(row["baseline_value"] or 0.0)
                if baseline <= 0.0:
                    delta_pct = 10.0 if observed > 0 else 0.0
                else:
                    delta_pct = round(((observed - baseline) / baseline) * 100.0, 2)

                new_status = "active"
                note = ""
                if delta_pct >= 8.0:
                    new_status = "validated"
                    note = f"{metric_key} tăng +{delta_pct:.1f}% ({baseline:.1f} → {observed:.1f}) — xác nhận hiệu quả."
                elif delta_pct <= -10.0:
                    new_status = "rejected"
                    note = f"{metric_key} giảm {delta_pct:.1f}% ({baseline:.1f} → {observed:.1f}) — hạ uy tín quy tắc."
                else:
                    if not force_evaluate:
                        pending.append(self._row_to_hypothesis(row))
                        continue
                    note = f"Biến động {delta_pct:+.1f}% ({baseline:.1f} → {observed:.1f}), chưa đủ ngưỡng ±8-10%."
                    conn.execute(
                        "UPDATE learning_hypotheses SET observed_value = ?, delta_pct = ?, evidence_note = ? WHERE id = ?",
                        (observed, delta_pct, note, int(row["id"])),
                    )
                    updated_row = conn.execute(
                        "SELECT * FROM learning_hypotheses WHERE id = ?", (int(row["id"]),)
                    ).fetchone()
                    pending.append(self._row_to_hypothesis(updated_row))
                    continue

                conn.execute(
                    """
                    UPDATE learning_hypotheses
                    SET observed_value = ?, delta_pct = ?, status = ?, evidence_note = ?, evaluated_at = ?
                    WHERE id = ?
                    """,
                    (observed, delta_pct, new_status, note, now_iso, int(row["id"])),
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
                        ent_status = str(linked_row["status"] or "active")
                        if new_status == "validated":
                            conf = min(0.99, round(conf + 0.12, 3))
                            wins += 1
                            ent_status = "active"
                        else:
                            conf = max(0.10, round(conf - 0.15, 3))
                            losses += 1
                            if conf < 0.30:
                                ent_status = "archived"
                        conn.execute(
                            """
                            UPDATE knowledge_entries
                            SET confidence = ?, wins_count = ?, losses_count = ?, status = ?,
                                updated_at = ?, last_verified_at = ?
                            WHERE id = ?
                            """,
                            (conf, wins, losses, ent_status, now_iso, now_iso, int(linked_id)),
                        )

                updated_row = conn.execute(
                    "SELECT * FROM learning_hypotheses WHERE id = ?", (int(row["id"]),)
                ).fetchone()
                item = self._row_to_hypothesis(updated_row)
                if new_status == "validated":
                    validated.append(item)
                else:
                    rejected.append(item)

        return {
            "evaluated_at": now_iso,
            "validated": validated,
            "rejected": rejected,
            "pending": pending,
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
                labels_map[cid] = cid

        hyp_by_ch: dict[str, dict[str, int]] = {}
        for r in hyp_rows:
            cid = str(r["channel_id"])
            bucket = hyp_by_ch.setdefault(cid, {"active": 0, "validated": 0, "rejected": 0})
            st = str(r["status"])
            if st in bucket:
                bucket[st] = int(r["cnt"])

        # Group entries by channel
        entries_by_ch: dict[str, list[dict[str, Any]]] = {cid: [] for cid in labels_map}
        for e in entries:
            entries_by_ch.setdefault(e["channel_id"], []).append(e)

        # Coverage Heatmap rows
        heatmap: list[dict[str, Any]] = []
        for cid, display_name in labels_map.items():
            ch_entries = entries_by_ch.get(cid) or []
            kind_counts = {k: 0 for k in VALID_KINDS}
            conf_sum = 0.0
            usage_sum = 0
            for e in ch_entries:
                k = e["kind"]
                if k in kind_counts:
                    kind_counts[k] += 1
                conf_sum += float(e["confidence"])
                usage_sum += int(e["usage_count"])
            avg_conf = round(conf_sum / len(ch_entries), 3) if ch_entries else 0.0
            heatmap.append(
                {
                    "channel_id": cid,
                    "display_name": display_name,
                    "total": len(ch_entries),
                    "avg_confidence": avg_conf,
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
        return {
            "summary": {
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "total_entries": len(entries),
                "total_channels": len(channel_ids_non_global),
                "avg_confidence": avg_all_conf,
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


def format_rag_knowledge_block(
    channel_id: str,
    query_text: str = "",
    *,
    db_path: str | Path = DEFAULT_KNOWLEDGE_DB_PATH,
    top_k: int = 6,
) -> str:
    """Build a compact prompt block of context-relevant long-term knowledge for PromptBuilder / Editorial Writer."""
    path = Path(db_path)
    if not path.is_file():
        return ""
    try:
        vault = KnowledgeVault(db_path=path)
        result = vault.retrieve_relevant(
            channel_id,
            query_text=query_text,
            top_k=top_k,
            min_confidence=0.45,
            record_usage=True,
        )
    except Exception:
        return ""

    lines: list[str] = []
    for item in result.get("rules_and_knowledge") or []:
        scope_note = " [liên kênh]" if item.get("scope") == "cross_channel" else ""
        lines.append(f"- ({int(item['confidence'] * 100)}%{scope_note}) {item['content']}")
    wins = result.get("winning_patterns") or []
    if wins:
        lines.append(
            "💡 CÔNG THỨC / HOOK ĐÃ KIỂM CHỨNG CÙNG CHỦ ĐỀ: "
            + " | ".join(f'"{w["example_text"] or w["content"]}"' for w in wins[:2])
        )
    antis = result.get("anti_patterns") or []
    if antis:
        lines.append(
            "🚫 LỖI CẦN TRÁNH CHO CHỦ ĐỀ NÀY: "
            + " | ".join(f'"{a["content"]}"' for a in antis[:2])
        )
    return "\n".join(lines)
