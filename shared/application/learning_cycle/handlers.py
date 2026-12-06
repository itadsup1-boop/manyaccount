"""Handlers executing Hermes Learning Cycle commands against KnowledgeVault & DecisionLog."""

from __future__ import annotations

from typing import Any

from shared.application.learning_cycle.commands import (
    EvaluateExperimentCommand,
    RecordVideoDecisionCommand,
    RetrieveKnowledgeCommand,
    RunHarvestCommand,
)
from shared.core.learning.knowledge_vault import (
    KnowledgeVault,
    retrieve_rag_knowledge_with_trace,
)
from shared.core.runtime.decision_log import VideoDecisionLogStore


class LearningCycleHandlers:
    def __init__(
        self,
        *,
        vault: KnowledgeVault | None = None,
        decision_store: VideoDecisionLogStore | None = None,
    ) -> None:
        self._vault = vault
        self._decision_store = decision_store

    @property
    def vault(self) -> KnowledgeVault:
        if self._vault is None:
            self._vault = KnowledgeVault()
        return self._vault

    @property
    def decision_store(self) -> VideoDecisionLogStore:
        if self._decision_store is None:
            self._decision_store = VideoDecisionLogStore()
        return self._decision_store

    def handle_retrieve_knowledge(self, cmd: RetrieveKnowledgeCommand) -> dict[str, Any]:
        return retrieve_rag_knowledge_with_trace(
            channel_id=cmd.channel_id,
            query_text=cmd.query_text,
            story_type=cmd.story_type,
            top_k=cmd.top_k,
            include_global=cmd.include_global,
            vault=self.vault,
        )

    def handle_run_harvest(self, cmd: RunHarvestCommand) -> dict[str, Any]:
        if cmd.auto_approve:
            raise ValueError("P0 safety guard: auto_approve=True is prohibited in learning cycle")
        from shared.core.learning.knowledge_harvester import KnowledgeHarvester

        harvester = KnowledgeHarvester(vault=self.vault)
        return harvester.harvest_all(
            channel_id=cmd.channel_id or None,
            max_sources=cmd.max_sources,
        )

    def handle_evaluate_experiment(self, cmd: EvaluateExperimentCommand) -> dict[str, Any]:
        from shared.core.learning.experiment_manager import ExperimentManager

        mgr = ExperimentManager()
        return mgr.evaluate_experiment(
            cmd.experiment_id,
            force=cmd.force_report_only,
        )

    def handle_record_decision(self, cmd: RecordVideoDecisionCommand) -> str:
        return self.decision_store.create_or_update(
            channel_id=cmd.channel_id,
            source_type=cmd.source_type,
            content_id=cmd.content_id,
            production_job_id=cmd.production_job_id,
            **cmd.payload,
        )
