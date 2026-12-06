"""Versioned News Video Script Contract (v2).

Canonical structured payload exchanged between Editorial, Media Planning,
Rendering, Learning, and Delivery layers without coupling them together.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

NEWS_VIDEO_CONTRACT_VERSION = "2.0"

STORY_TYPES: tuple[str, ...] = (
    "breaking_update",
    "warning",
    "explainer",
    "conflict",
    "human_story",
    "achievement",
    "comparison",
    "sports_moment",
    "entertainment_drama",
)

HOOK_TYPES: tuple[str, ...] = (
    "result",
    "conflict",
    "impact",
    "question",
    "warning",
    "number",
    "curiosity",
)

BEAT_ROLES: tuple[str, ...] = (
    "hook",
    "context",
    "evidence",
    "development",
    "turn",
    "payoff",
    "close",
)

CONFIDENCE_LEVELS: tuple[str, ...] = ("high", "medium", "low")

CLAIM_TYPES: tuple[str, ...] = (
    "fact",
    "number",
    "date",
    "location",
    "attribution",
    "observation",
    "quote",
    "inference",
)


@dataclass
class HookVariantV2:
    text: str = ""
    hook_type: str = "result"
    promise: str = ""
    score: int = 0

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "HookVariantV2":
        return cls(
            text=str(value.get("text", "")).strip(),
            hook_type=str(value.get("hook_type", "result")).strip(),
            promise=str(value.get("promise", "")).strip(),
            score=int(value.get("score", 0) or 0),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceClaimV2:
    claim: str = ""
    source_text: str = ""
    source_url: str = ""
    confidence: str = "medium"
    claim_id: str = ""
    claim_type: str = "fact"
    numeric_values: list[str] = field(default_factory=list)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "EvidenceClaimV2":
        numeric_values = value.get("numeric_values") or value.get("numbers") or []
        if isinstance(numeric_values, str):
            numeric_values = [numeric_values]
        if not isinstance(numeric_values, list):
            numeric_values = []
        return cls(
            claim_id=str(value.get("claim_id", "")).strip(),
            claim=str(value.get("claim", "")).strip(),
            claim_type=str(value.get("claim_type", "fact")).strip(),
            numeric_values=[str(item).strip() for item in numeric_values if str(item).strip()],
            source_text=str(value.get("source_text", "")).strip(),
            source_url=str(value.get("source_url", "")).strip(),
            confidence=str(value.get("confidence", "medium")).strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScriptBeatV2:
    beat_number: int = 1
    role: str = "development"
    duration_hint: float = 2.5
    voice_over: str = ""
    visual_query: str = ""
    on_screen_text: str = ""
    motion: str = "static"
    transition: str = "cut"
    sfx: str = ""
    must_show: list[str] = field(default_factory=list)
    visual_search_brief: dict[str, Any] = field(default_factory=dict)
    asset_search_queries: list[str] = field(default_factory=list)
    asset_status: str = "missing"
    text_only_allowed: bool = False
    visual_plan: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ScriptBeatV2":
        must_show = value.get("must_show") or []
        if isinstance(must_show, str):
            must_show = [must_show]
        queries = value.get("asset_search_queries") or []
        if isinstance(queries, str):
            queries = [queries]
        return cls(
            beat_number=int(value.get("beat_number", 1) or 1),
            role=str(value.get("role", "development")).strip(),
            duration_hint=float(value.get("duration_hint", 2.5) or 2.5),
            voice_over=str(value.get("voice_over", "")).strip(),
            visual_query=str(value.get("visual_query", "")).strip(),
            on_screen_text=str(value.get("on_screen_text", "")).strip(),
            motion=str(value.get("motion", "static")).strip(),
            transition=str(value.get("transition", "cut")).strip(),
            sfx=str(value.get("sfx", "")).strip(),
            must_show=[str(item).strip() for item in must_show if str(item).strip()],
            visual_search_brief=(
                dict(value.get("visual_search_brief") or {})
                if isinstance(value.get("visual_search_brief"), Mapping)
                else {}
            ),
            asset_search_queries=[str(item).strip() for item in queries if str(item).strip()],
            asset_status=str(value.get("asset_status", "missing")).strip() or "missing",
            text_only_allowed=bool(value.get("text_only_allowed", False)),
            visual_plan=(
                dict(value.get("visual_plan") or {})
                if isinstance(value.get("visual_plan"), Mapping)
                else {}
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NewsVideoContractV2:
    contract_version: str = NEWS_VIDEO_CONTRACT_VERSION
    channel_id: str = ""
    source_url: str = ""
    story_type: str = "breaking_update"
    hook: str = ""
    title_tiktok: str = ""
    script_voice: str = ""
    music_mood: str = "neutral_news"
    hook_variants: list[HookVariantV2] = field(default_factory=list)
    evidence: list[EvidenceClaimV2] = field(default_factory=list)
    beats: list[ScriptBeatV2] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "NewsVideoContractV2":
        raw_hooks = value.get("hook_variants") or []
        raw_evidence = value.get("evidence") or value.get("evidence_items") or []
        raw_beats = value.get("beats") or value.get("scenes") or []
        return cls(
            contract_version=str(
                value.get("contract_version") or NEWS_VIDEO_CONTRACT_VERSION
            ).strip(),
            channel_id=str(value.get("channel_id") or value.get("id_tiktok") or "").strip(),
            source_url=str(value.get("source_url") or value.get("article_url") or "").strip(),
            story_type=str(value.get("story_type") or "breaking_update").strip(),
            hook=str(value.get("hook") or "").strip(),
            title_tiktok=str(value.get("title_tiktok") or value.get("title") or "").strip(),
            script_voice=str(value.get("script_voice") or "").strip(),
            music_mood=str(value.get("music_mood") or "neutral_news").strip(),
            hook_variants=[
                HookVariantV2.from_mapping(item)
                for item in raw_hooks
                if isinstance(item, Mapping)
            ],
            evidence=[
                EvidenceClaimV2.from_mapping(item)
                for item in raw_evidence
                if isinstance(item, Mapping)
            ],
            beats=[
                ScriptBeatV2.from_mapping(item)
                for item in raw_beats
                if isinstance(item, Mapping)
            ],
            metadata=dict(value.get("metadata") or {})
            if isinstance(value.get("metadata"), Mapping)
            else {},
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
