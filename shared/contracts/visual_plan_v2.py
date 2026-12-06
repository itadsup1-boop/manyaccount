"""Versioned Visual Plan Contract (v2).

Canonical enumerations and DTOs for visual search briefs, per-beat visual plans,
real-photo filtering status, and asset manifest records.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

VISUAL_PLAN_CONTRACT_VERSION = 2

BRIEF_REQUIRED_FIELDS: tuple[str, ...] = (
    "country",
    "location",
    "subject",
    "action",
    "setting",
    "time_context",
    "composition",
    "exclusions",
)

DEFAULT_EXCLUSIONS: tuple[str, ...] = (
    "no_ai_generated",
    "no_3d_render",
    "no_watermark_logo",
    "no_cartoon_vector",
    "no_blurry_low_res",
)

VALID_ASSET_STATUSES: tuple[str, ...] = (
    "ready",
    "missing",
    "media_required",
    "text_only_intentional",
    "rejected",
)

BLOCKING_ASSET_STATUSES: frozenset[str] = frozenset({"missing", "media_required", "rejected"})

INTENTIONAL_GRAPHIC_KINDS: frozenset[str] = frozenset(
    {
        "data_graphic",
        "map_graphic",
        "quote_card",
        "fact_card",
    }
)

VALID_VISUAL_ROLES: tuple[str, ...] = (
    "establishing",
    "evidence_photo",
    "subject_closeup",
    "action_broll",
    "context_broll",
    "closing_shot",
    "data_graphic",
    "map_graphic",
    "quote_card",
    "fact_card",
)

VALID_CROP_MODES: tuple[str, ...] = (
    "cover_9_16_center",
    "cover_9_16_top_bias",
    "face_safe_crop",
    "fit_blur_bg",
    "full_canvas_card",
)

VALID_CAMERA_MOTIONS: tuple[str, ...] = (
    "static",
    "slow_push_in",
    "slow_pull_out",
    "pan_left",
    "pan_right",
)

VALID_CAPTION_REGIONS: tuple[str, ...] = (
    "lower_third_safe",
    "upper_safe",
    "center_card",
    "none",
)

VALID_FALLBACK_PLANS: tuple[str, ...] = (
    "retry_search_then_media_required",
    "operator_select_media",
    "intentional_data_graphic",
    "intentional_map_graphic",
    "intentional_quote_card",
    "intentional_fact_card",
)


@dataclass
class VisualSearchBriefV2:
    country: str = "Vietnam"
    location: str = ""
    subject: str = ""
    action: str = ""
    setting: str = ""
    time_context: str = ""
    composition: str = "vertical 9:16 editorial documentary framing"
    exclusions: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUSIONS))
    brief_text: str = ""

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "VisualSearchBriefV2":
        raw_exclusions = value.get("exclusions")
        if isinstance(raw_exclusions, list):
            exclusions = [str(item).strip() for item in raw_exclusions if str(item).strip()]
        else:
            exclusions = list(DEFAULT_EXCLUSIONS)
        return cls(
            country=str(value.get("country") or "Vietnam").strip(),
            location=str(value.get("location") or "").strip(),
            subject=str(value.get("subject") or "").strip(),
            action=str(value.get("action") or "").strip(),
            setting=str(value.get("setting") or "").strip(),
            time_context=str(value.get("time_context") or "").strip(),
            composition=str(
                value.get("composition") or "vertical 9:16 editorial documentary framing"
            ).strip(),
            exclusions=exclusions or list(DEFAULT_EXCLUSIONS),
            brief_text=str(value.get("brief_text") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BeatVisualPlanV2:
    beat_number: int = 1
    visual_role: str = "context_broll"
    visual_search_brief: VisualSearchBriefV2 = field(default_factory=VisualSearchBriefV2)
    asset_search_queries: list[str] = field(default_factory=list)
    asset_status: str = "missing"
    text_only_allowed: bool = False
    crop_mode: str = "cover_9_16_center"
    camera_motion: str = "slow_push_in"
    caption_region: str = "lower_third_safe"
    fallback_plan: str = "retry_search_then_media_required"
    kind: str = ""
    selected: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AssetManifestEntryV2:
    asset_id: str = ""
    beat_number: int = 1
    media_type: str = "photo"
    local_path: str = ""
    provider: str = ""
    source_url: str = ""
    rights_status: str = "unknown"
    license_source: str = ""
    width: int = 0
    height: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VisualPlanContractV2:
    schema_version: int = VISUAL_PLAN_CONTRACT_VERSION
    job_id: str = ""
    status: str = "missing"
    job_status: str = "media_required"
    beats: list[BeatVisualPlanV2] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
