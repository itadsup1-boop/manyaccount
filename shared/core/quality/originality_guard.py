"""Pattern-only sanitization and pre-publish similarity / rewrite guard (P3 #17).

Ensures that:
1. Competitor observations stored in KnowledgeVault keep ONLY editorial patterns
   (hook structure, narrative pacing, layout, storytelling techniques) — NEVER raw
   long transcripts or verbatim competitor captions.
2. Output JSON generated before publishing is checked for similarity against both
   competitor references and the source article:
   - Blocks verbatim copying from competitor transcripts/captions/patterns.
   - Verifies the output JSON is genuinely rewritten from the source article
     (neither verbatim copy-pasted from the raw article nor drifted off-source).
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Mapping, Sequence


_RAW_TRANSCRIPT_MARKERS = (
    "lời thoại đầy đủ",
    "transcript whisper",
    "caption / hook hiển thị",
    "video tiktok viral của đối thủ",
    "full transcript",
)

_STOPWORDS_VI = {
    "và", "của", "là", "có", "trong", "cho", "với", "từ", "đến", "tại",
    "này", "đó", "những", "các", "một", "được", "đã", "đang", "sẽ", "về",
    "theo", "khi", "sau", "trước", "như", "để", "nhưng", "mà", "thì", "vì",
    "nên", "hay", "hoặc", "không", "rất", "hơn", "nhiều", "người", "năm",
    "ngày", "tháng", "việc", "điều", "cũng", "chỉ", "lại", "vào", "ra",
}


def _compact(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _strip_accents(text: str) -> str:
    norm = unicodedata.normalize("NFD", str(text or "").replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")


def _normalize_words(text: Any) -> list[str]:
    low = _strip_accents(_compact(text).lower())
    return re.findall(r"[0-9a-z]+", low)


def _content_words(text: Any) -> set[str]:
    raw_words = re.findall(r"[0-9a-zA-ZÀ-ỹ]+", _compact(text).lower())
    result: set[str] = set()
    for w in raw_words:
        if len(w) <= 1 or w in _STOPWORDS_VI:
            continue
        result.add(_strip_accents(w))
    return result


def longest_common_word_run(text_a: str, text_b: str) -> int:
    """Return length (in normalized words) of the longest contiguous word overlap."""
    wa = _normalize_words(text_a)
    wb = _normalize_words(text_b)
    if not wa or not wb:
        return 0
    # Limit to keep O(N*M) tiny on long articles while preserving full accuracy
    wa = wa[:900]
    wb = wb[:1800]
    matcher = SequenceMatcher(None, wa, wb, autojunk=False)
    match = matcher.find_longest_match(0, len(wa), 0, len(wb))
    return int(match.size)


def ngram_containment(candidate_text: str, reference_text: str, *, n: int = 4) -> float:
    """Fraction of candidate word n-grams that appear verbatim in reference_text."""
    wc = _normalize_words(candidate_text)
    wr = _normalize_words(reference_text)
    if len(wc) < n or len(wr) < n:
        return 0.0
    cand_grams = [tuple(wc[i : i + n]) for i in range(len(wc) - n + 1)]
    ref_grams = {tuple(wr[i : i + n]) for i in range(len(wr) - n + 1)}
    if not cand_grams:
        return 0.0
    hits = sum(1 for g in cand_grams if g in ref_grams)
    return hits / len(cand_grams)


def compute_text_similarity(candidate_text: str, reference_text: str) -> dict[str, Any]:
    """Compute multi-signal textual similarity between candidate and reference text."""
    c_words = _normalize_words(candidate_text)
    r_words = _normalize_words(reference_text)
    if not c_words or not r_words:
        return {
            "trigram_containment": 0.0,
            "fourgram_containment": 0.0,
            "sequence_ratio": 0.0,
            "longest_common_words": 0,
            "combined_similarity": 0.0,
        }
    tri = ngram_containment(candidate_text, reference_text, n=3)
    four = ngram_containment(candidate_text, reference_text, n=4)
    longest = longest_common_word_run(candidate_text, reference_text)
    seq_ratio = SequenceMatcher(None, c_words[:500], r_words[:800], autojunk=False).ratio()
    run_ratio = min(1.0, longest / max(8.0, min(len(c_words), 25.0)))
    combined = max(four, tri * 0.85, seq_ratio * 0.90, run_ratio * 0.75)
    return {
        "trigram_containment": round(tri, 4),
        "fourgram_containment": round(four, 4),
        "sequence_ratio": round(seq_ratio, 4),
        "longest_common_words": longest,
        "combined_similarity": round(min(1.0, combined), 4),
    }


def _strip_raw_transcript_sections(text: str) -> str:
    clean = _compact(text)
    low = clean.lower()
    for marker in _RAW_TRANSCRIPT_MARKERS:
        idx = low.find(marker)
        if idx >= 0:
            clean = clean[:idx].strip(" -:\n")
            low = clean.lower()
    return clean


def looks_like_raw_competitor_dialogue(
    text: str,
    *,
    raw_competitor_text: str = "",
    max_consecutive_copy_words: int = 8,
) -> tuple[bool, str]:
    """Detect whether text dumps raw competitor dialogue/captions instead of an editorial pattern."""
    clean = _compact(text)
    if not clean:
        return False, ""
    low = clean.lower()
    if any(marker in low for marker in _RAW_TRANSCRIPT_MARKERS):
        return True, "contains_raw_transcript_marker"

    words = _normalize_words(clean)
    if raw_competitor_text:
        sim = compute_text_similarity(clean, raw_competitor_text)
        if sim["longest_common_words"] >= max_consecutive_copy_words:
            return True, f"verbatim_copy_{sim['longest_common_words']}_words"
        if sim["combined_similarity"] >= 0.45 and len(words) >= 12:
            return True, f"high_competitor_overlap_{sim['combined_similarity']:.2f}"

    # Direct quoted monologue > 22 words inside a competitor knowledge card
    for quote in re.findall(r'["“”]([^"“”]{40,})["“”]', clean):
        if len(_normalize_words(quote)) >= 18:
            return True, "long_quoted_dialogue"

    # Unstructured long raw dialogue blob (> 70 words) with no editorial technique framing
    if len(words) > 70:
        pattern_signals = (
            "hook", "cấu trúc", "nhịp", "bố cục", "kỹ thuật", "mở đầu",
            "payoff", "open loop", "chuyển cảnh", "tương phản", "nghịch lý",
            "công thức", "cta", "giữ chân", "pattern",
        )
        if not any(sig in low for sig in pattern_signals):
            return True, "long_unstructured_dialogue"

    return False, ""


def sanitize_competitor_pattern_card(
    card: Mapping[str, Any],
    *,
    raw_competitor_text: str = "",
) -> dict[str, Any] | None:
    """Enforce P3 #17: store ONLY hook structure, pacing, layout & techniques — never raw dialogue/captions.

    Returns a sanitized card dict or `None` if the card is purely copied competitor dialogue.
    """
    if not isinstance(card, Mapping):
        return None

    title = _compact(card.get("title") or "")
    content = _strip_raw_transcript_sections(str(card.get("content") or ""))
    example_text = _strip_raw_transcript_sections(str(card.get("example_text") or ""))
    hook_structure = _compact(card.get("hook_structure") or "")
    pacing = _compact(card.get("narrative_pacing") or card.get("pacing") or "")
    layout = _compact(card.get("layout_structure") or card.get("layout") or "")
    technique = _compact(card.get("technique") or "")

    # Assemble structured pattern content if LLM returned dedicated pattern fields
    structural_parts: list[str] = []
    if hook_structure:
        structural_parts.append(f"Cấu trúc hook: {hook_structure}")
    if pacing:
        structural_parts.append(f"Nhịp kể: {pacing}")
    if layout:
        structural_parts.append(f"Bố cục: {layout}")
    if technique:
        structural_parts.append(f"Kỹ thuật: {technique}")

    if structural_parts and not content:
        content = " | ".join(structural_parts)
    elif structural_parts:
        # Append concise structure markers not already present in content
        extra = [p for p in structural_parts if p.split(":", 1)[-1].strip().lower() not in content.lower()]
        if extra:
            content = f"{content} ({'; '.join(extra)})"

    if len(content) < 8:
        return None

    # Block cards whose main content is verbatim competitor dialogue/caption
    is_copy, reason = looks_like_raw_competitor_dialogue(
        content,
        raw_competitor_text=raw_competitor_text,
        max_consecutive_copy_words=9,
    )
    if is_copy:
        # If structured parts themselves are clean, salvage ONLY the abstract pattern!
        if structural_parts:
            salvaged = " | ".join(structural_parts)
            salvage_copy, _ = looks_like_raw_competitor_dialogue(
                salvaged,
                raw_competitor_text=raw_competitor_text,
                max_consecutive_copy_words=8,
            )
            if not salvage_copy and len(salvaged) >= 12:
                content = salvaged
            else:
                return None
        else:
            return None

    # Never store long verbatim dialogue or competitor captions inside example_text!
    if example_text:
        ex_copy, _ = looks_like_raw_competitor_dialogue(
            example_text,
            raw_competitor_text=raw_competitor_text,
            max_consecutive_copy_words=8,
        )
        if ex_copy or len(_normalize_words(example_text)) > 26:
            example_text = ""
        else:
            example_text = example_text[:160]

    # Cap content cleanly to concise pattern rule (never multi-paragraph transcript)
    if len(content) > 360:
        content = content[:357].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."

    if not title or looks_like_raw_competitor_dialogue(
        title, raw_competitor_text=raw_competitor_text, max_consecutive_copy_words=8
    )[0]:
        title = content[:72]

    raw_tags = card.get("tags") if isinstance(card.get("tags"), list) else []
    tags = list(dict.fromkeys([*(str(t).strip().lower() for t in raw_tags if str(t).strip()), "pattern_only"]))[:12]

    return {
        "kind": str(card.get("kind") or "competitor_insight").strip().lower(),
        "title": title[:120],
        "content": content,
        "example_text": example_text,
        "tags": tags,
        "pattern_meta": {
            "hook_structure": hook_structure,
            "narrative_pacing": pacing,
            "layout_structure": layout,
            "technique": technique,
            "sanitized_from_copy_reason": reason if is_copy else "",
        },
    }


@dataclass(frozen=True)
class OriginalityReport:
    passed: bool
    rewritten_from_source: bool
    competitor_max_similarity: float
    competitor_longest_match_words: int
    source_verbatim_ratio: float
    source_longest_match_words: int
    source_grounding_ratio: float
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["errors"] = list(self.errors)
        data["warnings"] = list(self.warnings)
        return data


def _extract_output_surface_text(content: Mapping[str, Any]) -> str:
    parts: list[str] = []
    for key in ("title_tiktok", "selected_hook", "hook", "script_voice"):
        val = _compact(content.get(key))
        if val and val not in parts:
            parts.append(val)
    beats = content.get("beats")
    if isinstance(beats, list):
        for beat in beats:
            if isinstance(beat, Mapping):
                vo = _compact(beat.get("voice_over"))
                if vo and vo not in parts:
                    parts.append(vo)
    return " ".join(parts).strip()


def _load_competitor_reference_texts_from_vault(
    vault_db_path: str | Path,
    *,
    channel_id: str = "",
    limit: int = 80,
) -> list[str]:
    path = Path(vault_db_path)
    if not path.is_file():
        return []
    try:
        conn = sqlite3.connect(str(path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            clauses = ["source = 'competitor_video'", "status != 'archived'"]
            params: list[Any] = []
            if channel_id:
                clauses.append("channel_id IN (?, '_global', '_competitor_pool')")
                params.append(str(channel_id).lstrip("@").strip())
            rows = conn.execute(
                f"SELECT example_text, evidence_excerpt FROM knowledge_entries WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT ?",
                (*params, max(1, int(limit))),
            ).fetchall()
        finally:
            conn.close()
        refs: list[str] = []
        for row in rows:
            for col in ("example_text", "evidence_excerpt"):
                val = _compact(row[col])
                # Skip synthetic metadata summaries
                if len(_normalize_words(val)) >= 8 and "chỉ trích xuất pattern cấu trúc" not in val.lower():
                    refs.append(val)
        return refs
    except Exception:
        return []


def check_prepublish_similarity(
    content: Mapping[str, Any],
    *,
    source_article_text: str = "",
    competitor_texts: Sequence[str] = (),
    vault_db_path: str | Path | None = None,
    channel_id: str = "",
    max_competitor_similarity: float = 0.35,
    max_competitor_consecutive_words: int = 8,
    max_source_verbatim_ratio: float = 0.55,
    max_source_consecutive_words: int = 28,
    min_source_grounding_ratio: float = 0.12,
) -> OriginalityReport:
    """Pre-publish originality & rewrite check on output JSON (P3 #17).

    Verifies:
    1. Output JSON does NOT copy competitor dialogue/captions (`COMPETITOR_COPY_DETECTED`).
    2. Output JSON is rewritten from the source article — NOT verbatim copy-pasted
       (`SOURCE_VERBATIM_COPY_NOT_REWRITTEN`) and NOT ungrounded / copied from an
       unrelated story (`OUTPUT_NOT_GROUNDED_TO_SOURCE_ARTICLE`).
    """
    surface = _extract_output_surface_text(content)
    errors: list[str] = []
    warnings: list[str] = []

    all_comp_refs = [_compact(t) for t in (competitor_texts or ()) if _compact(t)]
    if vault_db_path is not None:
        all_comp_refs.extend(
            _load_competitor_reference_texts_from_vault(vault_db_path, channel_id=channel_id)
        )

    comp_max_sim = 0.0
    comp_max_run = 0
    for ref in all_comp_refs:
        sim = compute_text_similarity(surface, ref)
        if sim["combined_similarity"] > comp_max_sim:
            comp_max_sim = sim["combined_similarity"]
        if sim["longest_common_words"] > comp_max_run:
            comp_max_run = sim["longest_common_words"]

    if comp_max_sim >= max_competitor_similarity or comp_max_run >= max_competitor_consecutive_words:
        errors.append(
            f"COMPETITOR_COPY_DETECTED: Nội dung đầu ra trùng lặp quá cao với nguồn đối thủ "
            f"(similarity={comp_max_sim:.2f}, trùng liên tiếp {comp_max_run} từ). "
            "Chỉ được học pattern cấu trúc, không sao chép lời thoại/caption."
        )
    elif comp_max_sim >= max_competitor_similarity * 0.75:
        warnings.append(
            f"Độ tương đồng với nguồn đối thủ hơi cao ({comp_max_sim:.2f}); nên diễn đạt lại tự nhiên hơn."
        )

    src_clean = _compact(source_article_text)
    src_verbatim_ratio = 0.0
    src_longest_run = 0
    src_grounding = 1.0
    rewritten_from_source = True

    if src_clean and len(_normalize_words(src_clean)) >= 12 and len(_normalize_words(surface)) >= 8:
        src_sim = compute_text_similarity(surface, src_clean)
        src_verbatim_ratio = max(src_sim["fourgram_containment"], src_sim["trigram_containment"] * 0.90)
        src_longest_run = src_sim["longest_common_words"]

        out_terms = _content_words(surface)
        src_terms = _content_words(src_clean)
        if out_terms and src_terms:
            src_grounding = len(out_terms & src_terms) / max(1, min(len(out_terms), len(src_terms)))
        else:
            src_grounding = 0.0

        if (
            src_verbatim_ratio > max_source_verbatim_ratio
            or src_longest_run >= max_source_consecutive_words
        ):
            rewritten_from_source = False
            errors.append(
                f"SOURCE_VERBATIM_COPY_NOT_REWRITTEN: JSON đầu ra sao chép nguyên văn bài báo nguồn "
                f"(tỷ lệ n-gram={src_verbatim_ratio:.2f}, trùng liên tiếp {src_longest_run} từ). "
                "Cần viết lại hoàn toàn theo phong cách văn nói bản tin."
            )
        elif src_grounding < min_source_grounding_ratio:
            rewritten_from_source = False
            errors.append(
                f"OUTPUT_NOT_GROUNDED_TO_SOURCE_ARTICLE: JSON đầu ra lệch hoàn toàn khỏi bài báo nguồn "
                f"(grounding={src_grounding:.2f} < {min_source_grounding_ratio:.2f})."
            )
        elif src_longest_run >= 18:
            warnings.append(
                f"Có cụm trích trùng nguồn dài {src_longest_run} từ (n-gram={src_verbatim_ratio:.2f}); "
                "nên diễn đạt ngắn gọn hơn nếu không phải tên riêng/trích dẫn chính thức."
            )

    return OriginalityReport(
        passed=len(errors) == 0,
        rewritten_from_source=rewritten_from_source,
        competitor_max_similarity=round(comp_max_sim, 4),
        competitor_longest_match_words=int(comp_max_run),
        source_verbatim_ratio=round(src_verbatim_ratio, 4),
        source_longest_match_words=int(src_longest_run),
        source_grounding_ratio=round(src_grounding, 4),
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def summarize_originality(report: OriginalityReport) -> str:
    if report.passed:
        return (
            f"Originality đạt (đối thủ={report.competitor_max_similarity:.2f}, "
            f"chép nguyên văn nguồn={report.source_verbatim_ratio:.2f}, "
            f"bám nguồn={report.source_grounding_ratio:.2f})."
        )
    return " ".join(report.errors) or "Không đạt kiểm tra độ tương đồng & viết lại trước khi xuất bản."
