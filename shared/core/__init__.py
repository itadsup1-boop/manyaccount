"""Core domain packages for Adsup / TiktokNews (Modular Monolith + Hexagonal Architecture).

Subpackages by business bounded context:
- ``shared.core.channels``: Channel registry and automatic topic-to-channel router.
- ``shared.core.editorial``: Content models, normalization, validation, prompts, editorial writer.
- ``shared.core.media``: Visual search briefs, bilingual queries, 6-gate real-photo filter, readiness gates.
- ``shared.core.rendering``: Beat timeline, safe zones, encoding presets, FFmpeg helpers, video QA.
- ``shared.core.production``: Unified persisted Pipeline State Machine and ProductionJob domain service.
- ``shared.core.publishing``: Channel-to-sheet routing policies and port-driven publishing service.
- ``shared.core.learning``: Modular Knowledge Vault, Harvester, Critic, Experiments, Analytics.
- ``shared.core.quality``: Quality gates, evidence guards, rights & visual grounding, quality logs.
- ``shared.core.dedup``: Story semantic vectors and video perceptual vector deduplication.
- ``shared.core.video``: Strangler compatibility package (re-exported under ``media`` & ``rendering``).
- ``shared.core.runtime``: Decision log, production ledger/stats, AI provider port dispatcher, context.

Backward-compatible module aliasing maps legacy ``shared.core.<module>`` and ``core.<module>``
imports onto the exact same module object in ``sys.modules``.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import sys

DOMAIN_MODULES: dict[str, tuple[str, ...]] = {
    "editorial": (
        "channel_editorial",
        "content_models",
        "content_normalizer",
        "content_repair",
        "content_validator",
        "domestic_scope",
        "editorial_writer",
        "locked_script",
        "prompt_builder",
        "vietnamese_accent",
    ),
    "learning": (
        "channel_learning",
        "experiment_manager",
        "hermes_prompt_impact",
        "knowledge_harvester",
        "knowledge_vault",
        "metrics_collector",
        "performance_analyzer",
        "performance_dashboard",
        "prompt_audit_optimizer",
        "self_learning_critic",
        "source_ranker",
    ),
    "quality": (
        "evidence_gate",
        "evidence_guard",
        "originality_guard",
        "quality_gate",
        "quality_log",
        "rights_guard",
        "social_evidence",
        "social_quality_gate",
        "visual_grounding",
    ),
    "dedup": (
        "semantic_vector_db",
        "story_dedup",
        "video_vector_dedup",
    ),
    "video": (
        "ab_inspector",
        "beat_timeline",
        "ffmpeg_utils",
        "frame_detector",
        "layout_planner",
        "safe_zone",
        "scene_analyzer",
        "source_quality",
        "video_encoding",
        "video_qa",
        "visual_plan",
    ),
    "runtime": (
        "ai_provider_factory",
        "chatgpt_cookie_importer",
        "chatgpt_logger",
        "context",
        "decision_log",
        "pipeline_state",
        "production_ledger",
        "production_stats",
    ),
}

_MODULE_TO_DOMAIN: dict[str, str] = {
    mod: domain
    for domain, modules in DOMAIN_MODULES.items()
    for mod in modules
}


class _CoreAliasLoader(importlib.abc.Loader):
    def __init__(self, alias_name: str, target_name: str) -> None:
        self.alias_name = alias_name
        self.target_name = target_name

    def create_module(self, spec):  # noqa: ANN001, ANN201
        mod = importlib.import_module(self.target_name)
        sys.modules[self.alias_name] = mod
        return mod

    def exec_module(self, module) -> None:  # noqa: ANN001
        return None


class _CoreDomainAliasFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path=None, target=None):  # noqa: ANN001, ANN201
        leaf = ""
        if fullname.startswith("shared.core."):
            leaf = fullname[len("shared.core.") :]
        elif fullname.startswith("core."):
            leaf = fullname[len("core.") :]
        else:
            return None

        if "." in leaf:
            return None

        domain = _MODULE_TO_DOMAIN.get(leaf)
        if not domain:
            return None

        target_name = f"shared.core.{domain}.{leaf}"
        return importlib.machinery.ModuleSpec(
            name=fullname,
            loader=_CoreAliasLoader(fullname, target_name),
        )


def _install_alias_finder() -> None:
    if not any(isinstance(finder, _CoreDomainAliasFinder) for finder in sys.meta_path):
        sys.meta_path.insert(0, _CoreDomainAliasFinder())


_install_alias_finder()

__all__ = list(DOMAIN_MODULES.keys())
