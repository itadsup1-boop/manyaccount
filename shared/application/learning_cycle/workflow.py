"""High-level Learning Cycle workflow orchestrator facade."""

from __future__ import annotations

from typing import Any

from shared.application.learning_cycle.commands import (
    EvaluateExperimentCommand,
    RecordVideoDecisionCommand,
    RetrieveKnowledgeCommand,
    RunHarvestCommand,
)
from shared.application.learning_cycle.handlers import LearningCycleHandlers
from shared.core.learning.knowledge_vault import KnowledgeVault
from shared.core.runtime.decision_log import VideoDecisionLogStore


class LearningCycleWorkflow:
    def __init__(
        self,
        *,
        vault: KnowledgeVault | None = None,
        decision_store: VideoDecisionLogStore | None = None,
    ) -> None:
        self.handlers = LearningCycleHandlers(vault=vault, decision_store=decision_store)

    def retrieve_knowledge(self, cmd: RetrieveKnowledgeCommand) -> dict[str, Any]:
        return self.handlers.handle_retrieve_knowledge(cmd)

    def run_harvest(self, cmd: RunHarvestCommand) -> dict[str, Any]:
        return self.handlers.handle_run_harvest(cmd)

    def evaluate_experiment(self, cmd: EvaluateExperimentCommand) -> dict[str, Any]:
        return self.handlers.handle_evaluate_experiment(cmd)

    def record_video_decision(self, cmd: RecordVideoDecisionCommand) -> str:
        return self.handlers.handle_record_decision(cmd)
