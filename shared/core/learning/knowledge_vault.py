"""Long-Term AI Knowledge Vault, Contextual RAG Retrieval & Hypothesis Verification facade.

Decomposed from a 4,955-line monolith into cohesive submodules under ``vault/``:
- ``vault/constants.py``        (enums, curriculum, status/source normalizers, explainability)
- ``vault/embeddings.py``       (tokenization, topic domains, embeddings, trust components)
- ``vault/schema_mixin.py``     (SQLite connection, DDL migrations, row hydrators)
- ``vault/entries_mixin.py``    (upsert with P0 dedup guard, update_entry)
- ``vault/promotion_mixin.py``  (embedding backfill, global promotion, junk cleanup, feedback, stats)
- ``vault/retrieval_mixin.py``  (hybrid RAG retrieval, distillation, craft seeding, playbook sync)
- ``vault/hypotheses_mixin.py`` (hypothesis creation, experiment linking, listing)
- ``vault/evaluation_mixin.py`` (empirical hypothesis evaluation & statistical promotion/demotion)
- ``vault/graph_mixin.py``      (knowledge brain-map graph builder)
- ``vault/distill_helpers.py``  (offline heuristic distiller)

Preserves 100% of public/private symbols and ``DEFAULT_KNOWLEDGE_DB_PATH`` monkeypatch compatibility.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from shared.core.learning.vault.constants import *  # noqa: F401, F403
from shared.core.learning.vault.distill_helpers import _heuristic_distill_lines
from shared.core.learning.vault.embeddings import *  # noqa: F401, F403
from shared.core.learning.vault.entries_mixin import KnowledgeVaultEntriesMixin
from shared.core.learning.vault.evaluation_mixin import KnowledgeVaultEvaluationMixin
from shared.core.learning.vault.graph_mixin import KnowledgeVaultGraphMixin
from shared.core.learning.vault.hypotheses_mixin import KnowledgeVaultHypothesesMixin
from shared.core.learning.vault.promotion_mixin import KnowledgeVaultPromotionMixin
from shared.core.learning.vault.retrieval_mixin import KnowledgeVaultRetrievalMixin
from shared.core.learning.vault.schema_mixin import KnowledgeVaultSchemaMixin


class KnowledgeVault(
    KnowledgeVaultSchemaMixin,
    KnowledgeVaultEntriesMixin,
    KnowledgeVaultPromotionMixin,
    KnowledgeVaultRetrievalMixin,
    KnowledgeVaultHypothesesMixin,
    KnowledgeVaultEvaluationMixin,
    KnowledgeVaultGraphMixin,
):
    """Persistent SQLite Knowledge Vault, Hybrid RAG Engine & Hypothesis Verifier."""


def retrieve_rag_knowledge_with_trace(
    channel_id: str,
    query_text: str = "",
    *,
    db_path: str | Path | None = None,
    top_k: int = 6,
    record_usage: bool = True,
    story_type: str = "",
    include_global: bool = True,
    vault: KnowledgeVault | None = None,
) -> dict[str, Any]:
    """Retrieve RAG knowledge text AND structured explainability items for decision logging (P5 #24/#25)."""
    resolved_db = DEFAULT_KNOWLEDGE_DB_PATH if db_path is None else db_path
    path = Path(resolved_db)
    if vault is None and not path.is_file():
        return {"block_text": "", "items": [], "query_domains": [], "cold_start_transfer": False}
    try:
        active_vault = vault or KnowledgeVault(db_path=path)
        result = active_vault.retrieve_relevant(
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
            else (
                "Duyệt dùng thử"
                if item.get("operator_approved")
                else str(item.get("verification_label") or "Đề xuất")
            )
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
    db_path: str | Path | None = None,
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
