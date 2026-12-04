"""Unified facade for self-learning playbooks, channel learning, SQLite performance metrics, and production ledger."""

from __future__ import annotations

from shared.core.channel_learning import (
    DEFAULT_CHANNEL_LEARNING_PATH,
    ChannelLearningStore,
    load_prompt_learning,
    load_prompt_learning_bundle,
)
from shared.core.knowledge_harvester import (
    KnowledgeHarvester,
    run_daily_knowledge_harvest,
)
from shared.core.knowledge_vault import (
    DEFAULT_KNOWLEDGE_DB_PATH,
    KnowledgeVault,
    format_rag_knowledge_block,
)
from shared.core.production_ledger import (
    DEFAULT_LEDGER_PATH,
    extract_content_tags,
    load_production_ledger,
    record_production_item,
)
from shared.core.self_learning_critic import (
    DEFAULT_PLAYBOOKS_PATH,
    SelfLearningStore,
    enforce_governance_all_channels,
)
from shared.services.performance_store import (
    DEFAULT_PERFORMANCE_DB,
    PerformanceStore,
)

__all__ = [
    "DEFAULT_CHANNEL_LEARNING_PATH",
    "DEFAULT_KNOWLEDGE_DB_PATH",
    "DEFAULT_LEDGER_PATH",
    "DEFAULT_PLAYBOOKS_PATH",
    "DEFAULT_PERFORMANCE_DB",
    "ChannelLearningStore",
    "KnowledgeHarvester",
    "KnowledgeVault",
    "SelfLearningStore",
    "PerformanceStore",
    "format_rag_knowledge_block",
    "run_daily_knowledge_harvest",
    "load_prompt_learning",
    "load_prompt_learning_bundle",
    "extract_content_tags",
    "load_production_ledger",
    "record_production_item",
    "enforce_governance_all_channels",
]
