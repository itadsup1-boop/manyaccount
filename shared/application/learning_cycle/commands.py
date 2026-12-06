"""Immutable command DTOs for the Hermes Learning Cycle application workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RetrieveKnowledgeCommand:
    channel_id: str
    query_text: str
    story_type: str = ""
    top_k: int = 5
    include_global: bool = True


@dataclass(frozen=True)
class RunHarvestCommand:
    channel_id: str = ""
    max_sources: int = 10
    auto_approve: bool = False  # P0 invariant: must stay False!


@dataclass(frozen=True)
class EvaluateExperimentCommand:
    experiment_id: str
    force_report_only: bool = False


@dataclass(frozen=True)
class RecordVideoDecisionCommand:
    channel_id: str
    source_type: str = "article"
    content_id: str = ""
    production_job_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
