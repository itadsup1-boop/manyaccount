"""Controlled, single-variable experiments for short-form video production."""

from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
import threading
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from shared.core.performance_analyzer import (
    aggregate_performance,
    latest_snapshots,
)


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_EXPERIMENTS_PATH = os.path.join(PROJECT_ROOT, "data", "experiments.json")
EXPERIMENT_STORE_VERSION = 2
MIN_SAMPLE_PER_ARM = 30
RUNNING_STATUS = "running"
EXPERIMENT_STATUSES = {"draft", RUNNING_STATUS, "paused", "completed"}
EXPERIMENT_SOURCE_TYPES = {"article", "facebook", "tiktok", "video"}
PRIMARY_METRICS = {
    "median_watch_percentage",
    "median_watched_full_rate",
    "median_retention_2s",
    "median_retention_6s",
    "median_retention_drop_2s_to_6s",
    "shares_per_1000",
    "saves_per_1000",
    "follows_per_1000",
    "engagements_per_1000",
}
VIEW_ONLY_METRICS = {
    "views",
    "median_views",
    "total_views",
    "avg_views",
    "median_score",
}
LOWER_IS_BETTER_METRICS = {
    "median_retention_drop_2s_to_6s",
}

EXPERIMENT_VARIABLES: dict[str, dict[str, Any]] = {
    "hook_type": {"values": {"result", "conflict", "impact"}},
    "target_duration_seconds": {"minimum": 10, "maximum": 60},
    "subtitle_style": {"values": {"normal", "keyword_highlight"}},
    "visual_beat_count": {"minimum": 3, "maximum": 12},
    "cta_mode": {"values": {"none", "specific"}},
    "music_energy": {"minimum": 1, "maximum": 3},
}

_LOCK = threading.RLock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_channel_id(value: Any) -> str:
    return str(value or "").replace("@", "").strip()


def _clean_source_types(value: Any) -> list[str]:
    if not value:
        return []
    items = value if isinstance(value, (list, tuple, set)) else [value]
    normalized = sorted({
        str(item).strip().lower() for item in items if str(item).strip()
    })
    unsupported = [item for item in normalized if item not in EXPERIMENT_SOURCE_TYPES]
    if unsupported:
        raise ValueError("INVALID_EXPERIMENT_SOURCE_TYPE:" + ",".join(unsupported))
    return normalized


def _normalize_datetime(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = datetime.fromisoformat(
            text[:-1] + "+00:00" if text.endswith("Z") else text
        )
    except ValueError as error:
        raise ValueError("INVALID_EXPERIMENT_DATETIME") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def _validate_change(variable: str, value: Any) -> Any:
    rule = EXPERIMENT_VARIABLES[variable]
    if "values" in rule:
        normalized = str(value).strip().lower()
        if normalized not in rule["values"]:
            allowed = ", ".join(sorted(rule["values"]))
            raise ValueError(f"INVALID_EXPERIMENT_VALUE:{variable}; allowed={allowed}")
        return normalized
    try:
        normalized_number = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"INVALID_EXPERIMENT_VALUE:{variable}") from error
    if not rule["minimum"] <= normalized_number <= rule["maximum"]:
        raise ValueError(
            f"INVALID_EXPERIMENT_VALUE:{variable}; "
            f"range={rule['minimum']}-{rule['maximum']}"
        )
    return normalized_number


def validate_experiment_design(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate single-variable experimental design & primary metric rules (P2 #11, #12, #14).

    Returns structured warnings/errors so both API/UI and `normalize_experiment()` can warn
    immediately whenever an operator tries to change multiple variables simultaneously or
    uses raw views as a primary metric.
    """
    warnings: list[str] = []
    errors: list[str] = []
    if not isinstance(payload, Mapping):
        return {
            "valid": False,
            "tested_variable": "",
            "changed_variables": [],
            "held_constant": [],
            "warnings": [],
            "errors": ["EXPERIMENT_MUST_BE_OBJECT"],
        }

    declared_var = str(payload.get("tested_variable") or payload.get("variable") or "").strip()
    changed_vars: list[str] = []
    if declared_var:
        changed_vars.append(declared_var)

    # Check explicit multi-variable hints from UI/API callers
    for list_field in ("changed_variables", "extra_variables"):
        raw_extra = payload.get(list_field)
        if isinstance(raw_extra, (list, tuple, set)):
            for item in raw_extra:
                v = str(item or "").strip()
                if v and v not in changed_vars:
                    changed_vars.append(v)
    raw_extra_changes = payload.get("extra_changes")
    if isinstance(raw_extra_changes, Mapping):
        for k in raw_extra_changes.keys():
            v = str(k or "").strip()
            if v and v not in changed_vars:
                changed_vars.append(v)

    variants = payload.get("variants")
    variant_vars: set[str] = set()
    if isinstance(variants, list):
        for idx, raw_variant in enumerate(variants):
            if not isinstance(raw_variant, Mapping):
                continue
            changes = raw_variant.get("changes")
            if isinstance(changes, Mapping):
                keys = [str(k).strip() for k in changes.keys() if str(k).strip()]
                if len(keys) > 1:
                    msg = (
                        f"Cảnh báo P2 #11: Nhánh #{idx + 1} đang thay đổi đồng thời {len(keys)} biến "
                        f"({', '.join(keys)}). Mỗi thử nghiệm chỉ được thay đổi ĐÚNG 1 biến để xác định "
                        "chính xác nguyên nhân tác động."
                    )
                    warnings.append(msg)
                    errors.append(f"EACH_VARIANT_MUST_CHANGE_EXACTLY_ONE_VARIABLE: {msg}")
                for k in keys:
                    variant_vars.add(k)
                    if k not in changed_vars:
                        changed_vars.append(k)

    unique_vars = sorted(set(changed_vars))
    if len(unique_vars) > 1:
        msg = (
            f"Cảnh báo P2 #11: Không được thay đổi đồng thời {len(unique_vars)} biến "
            f"({', '.join(unique_vars)}) trong cùng một thử nghiệm. "
            "Hãy chỉ chọn 1 `tested_variable` và giữ nguyên cố định tất cả các yếu tố còn lại."
        )
        if msg not in warnings:
            warnings.append(msg)
        errors.append(f"MULTI_VARIABLE_EXPERIMENT_NOT_ALLOWED: {msg}")

    tested_variable = declared_var or (next(iter(variant_vars)) if len(variant_vars) == 1 else "")
    if tested_variable and tested_variable not in EXPERIMENT_VARIABLES:
        errors.append(f"UNSUPPORTED_EXPERIMENT_VARIABLE:{tested_variable}")

    primary_metric = str(payload.get("primary_metric") or "median_watch_percentage").strip()
    if primary_metric in VIEW_ONLY_METRICS:
        msg = (
            f"Chỉ số '{primary_metric}' là lượt xem thô, chỉ được dùng làm chỉ số phụ đã chuẩn hóa theo quy mô kênh. "
            "Chỉ số chính phải ưu tiên retention, completion, share, save hoặc follow."
        )
        warnings.append(msg)
        errors.append(f"INVALID_EXPERIMENT_PRIMARY_METRIC: {msg}")
    elif primary_metric not in PRIMARY_METRICS:
        errors.append(f"INVALID_EXPERIMENT_PRIMARY_METRIC:{primary_metric}")

    raw_min_sample = payload.get("minimum_sample_size")
    if raw_min_sample is not None and str(raw_min_sample).strip() != "":
        try:
            if int(raw_min_sample) < MIN_SAMPLE_PER_ARM:
                warnings.append(
                    f"Ngưỡng mẫu tối thiểu được tự nâng lên {MIN_SAMPLE_PER_ARM} video mỗi nhánh "
                    f"(control >= {MIN_SAMPLE_PER_ARM} và treatment >= {MIN_SAMPLE_PER_ARM})."
                )
        except (TypeError, ValueError):
            errors.append("INVALID_EXPERIMENT_MINIMUM_SAMPLE")

    held_constant = (
        sorted(var for var in EXPERIMENT_VARIABLES if var != tested_variable)
        if tested_variable in EXPERIMENT_VARIABLES
        else []
    )
    return {
        "valid": len(errors) == 0,
        "tested_variable": tested_variable,
        "changed_variables": unique_vars,
        "held_constant": held_constant,
        "warnings": warnings,
        "errors": errors,
    }


def normalize_experiment(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate an A/B definition and prove both arms change one variable only."""
    if not isinstance(value, Mapping):
        raise ValueError("EXPERIMENT_MUST_BE_OBJECT")

    # P2 #11 & #14 pre-check: reject multi-variable designs & raw-view primary metrics cleanly
    design_check = validate_experiment_design(value)
    if not design_check["valid"]:
        raise ValueError(design_check["errors"][0])

    experiment_id = str(value.get("experiment_id") or value.get("id") or "").strip()
    if not experiment_id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,79}", experiment_id):
        raise ValueError("INVALID_EXPERIMENT_ID")
    channel_id = _clean_channel_id(value.get("channel_id"))
    if not channel_id:
        raise ValueError("MISSING_EXPERIMENT_CHANNEL")
    status = str(value.get("status") or "draft").strip().lower()
    if status not in EXPERIMENT_STATUSES:
        raise ValueError("INVALID_EXPERIMENT_STATUS")

    variants = value.get("variants")
    if not isinstance(variants, list) or len(variants) != 2:
        raise ValueError("EXPERIMENT_REQUIRES_EXACTLY_TWO_VARIANTS")
    normalized_variants = []
    variables = set()
    names = set()
    values = []
    for index, raw_variant in enumerate(variants):
        if not isinstance(raw_variant, Mapping):
            raise ValueError("INVALID_EXPERIMENT_VARIANT")
        name = str(raw_variant.get("name") or ("control" if index == 0 else "treatment")).strip()
        if not name or name in names:
            raise ValueError("DUPLICATE_EXPERIMENT_VARIANT")
        names.add(name)
        changes = raw_variant.get("changes")
        if not isinstance(changes, Mapping) or len(changes) != 1:
            raise ValueError("EACH_VARIANT_MUST_CHANGE_EXACTLY_ONE_VARIABLE")
        variable, raw_change = next(iter(changes.items()))
        variable = str(variable).strip()
        if variable not in EXPERIMENT_VARIABLES:
            raise ValueError(f"UNSUPPORTED_EXPERIMENT_VARIABLE:{variable}")
        variables.add(variable)
        normalized_change = _validate_change(variable, raw_change)
        values.append(normalized_change)
        try:
            weight = int(raw_variant.get("weight", 50))
        except (TypeError, ValueError) as error:
            raise ValueError("INVALID_EXPERIMENT_WEIGHT") from error
        if weight <= 0:
            raise ValueError("INVALID_EXPERIMENT_WEIGHT")
        normalized_variants.append({
            "name": name,
            "changes": {variable: normalized_change},
            "weight": weight,
        })
    if len(variables) != 1:
        raise ValueError("EXPERIMENT_VARIANTS_MUST_CHANGE_THE_SAME_VARIABLE")
    if values[0] == values[1]:
        raise ValueError("EXPERIMENT_VARIANTS_MUST_HAVE_DISTINCT_VALUES")

    tested_variable = next(iter(variables))
    held_constant = sorted(var for var in EXPERIMENT_VARIABLES if var != tested_variable)

    primary_metric = str(
        value.get("primary_metric") or "median_watch_percentage"
    ).strip()
    if primary_metric not in PRIMARY_METRICS:
        raise ValueError("INVALID_EXPERIMENT_PRIMARY_METRIC")
    try:
        minimum_sample_size = max(
            MIN_SAMPLE_PER_ARM,
            int(value.get("minimum_sample_size", MIN_SAMPLE_PER_ARM)),
        )
    except (TypeError, ValueError) as error:
        raise ValueError("INVALID_EXPERIMENT_MINIMUM_SAMPLE") from error

    raw_knowledge_id = value.get("knowledge_id")
    knowledge_id = int(raw_knowledge_id) if raw_knowledge_id not in (None, "") else None
    raw_hypothesis_id = value.get("hypothesis_id")
    hypothesis_id = int(raw_hypothesis_id) if raw_hypothesis_id not in (None, "") else None
    story_type = str(value.get("story_type") or "").strip().lower()

    created_at = str(value.get("created_at") or _utc_now())
    updated_at = str(value.get("updated_at") or created_at)
    starts_at = _normalize_datetime(value.get("starts_at"))
    ends_at = _normalize_datetime(value.get("ends_at"))
    if starts_at and ends_at and ends_at <= starts_at:
        raise ValueError("EXPERIMENT_END_MUST_BE_AFTER_START")
    return {
        "experiment_id": experiment_id,
        "name": str(value.get("name") or experiment_id).strip(),
        "channel_id": channel_id,
        "status": status,
        "variable": tested_variable,
        "tested_variable": tested_variable,
        "held_constant": held_constant,
        "knowledge_id": knowledge_id,
        "hypothesis_id": hypothesis_id,
        "story_type": story_type,
        "variants": normalized_variants,
        "primary_metric": primary_metric,
        "minimum_sample_size": minimum_sample_size,
        "source_types": _clean_source_types(value.get("source_types")),
        "starts_at": starts_at,
        "ends_at": ends_at,
        "created_at": created_at,
        "updated_at": updated_at,
        "operator_notes": str(value.get("operator_notes") or "").strip(),
    }


def _in_active_window(experiment: Mapping[str, Any], now: str) -> bool:
    starts_at = str(experiment.get("starts_at") or "")
    ends_at = str(experiment.get("ends_at") or "")
    return (not starts_at or starts_at <= now) and (not ends_at or now < ends_at)


def assign_experiment(
    experiment: Mapping[str, Any],
    content_key: str,
) -> dict[str, Any]:
    """Deterministically assign the same source to the same experiment arm."""
    normalized = normalize_experiment(experiment)
    stable_key = str(content_key or "").strip()
    if not stable_key:
        raise ValueError("MISSING_EXPERIMENT_CONTENT_KEY")
    variants = normalized["variants"]
    total_weight = sum(item["weight"] for item in variants)
    assignment_key = (
        f"{normalized['experiment_id']}|"
        f"{normalized['channel_id'].lower()}|{stable_key}"
    )
    digest = hashlib.blake2b(
        assignment_key.encode("utf-8"),
        digest_size=8,
    ).digest()
    bucket = int.from_bytes(digest, "big") % total_weight
    cursor = 0
    selected = variants[-1]
    for variant in variants:
        cursor += variant["weight"]
        if bucket < cursor:
            selected = variant
            break
    variable, selected_value = next(iter(selected["changes"].items()))
    return {
        "experiment_id": normalized["experiment_id"],
        "experiment_variant": selected["name"],
        "experiment_variable": variable,
        "experiment_value": selected_value,
        "channel_id": normalized["channel_id"],
        "content_key": stable_key,
    }


def experiment_instruction(assignment: Mapping[str, Any]) -> str:
    variable = str(assignment.get("experiment_variable") or "")
    value = assignment.get("experiment_value")
    instructions = {
        "hook_type": (
            f"Chọn selected_hook thuộc hook_type='{value}'. "
            "Vẫn tạo đủ ba hook variants, "
            "nhưng chỉ biến lựa chọn hook được phép thay đổi."
        ),
        "target_duration_seconds": (
            f"Viết tổng hook + script_voice cho thời lượng mục tiêu {value} giây; "
            "không đổi tone, hook type hoặc phong cách hình vì thử nghiệm này."
        ),
        "subtitle_style": (
            f"Đặt subtitle_style='{value}'. Không đổi hook, độ dài hoặc nhạc "
            "vì thử nghiệm này."
        ),
        "visual_beat_count": (
            f"Tạo đúng {value} beats có nội dung thực; không kéo dài hoặc "
            "chia câu giả để đủ số."
        ),
        "cta_mode": (
            "Không thêm CTA vào hook hoặc script_voice."
            if value == "none"
            else (
                "Thêm đúng một CTA cụ thể, gắn trực tiếp với chi tiết "
                "trong nội dung."
            )
        ),
        "music_energy": (
            f"Đặt music_energy={value}; quy tắc an toàn cho nội dung "
            "nhạy cảm vẫn có ưu tiên cao hơn."
        ),
    }
    if variable not in instructions:
        raise ValueError(f"UNSUPPORTED_EXPERIMENT_VARIABLE:{variable}")
    held_constant = sorted(var for var in EXPERIMENT_VARIABLES if var != variable)
    return (
        instructions[variable]
        + " Giữ nguyên cố định các biến khác: "
        + ", ".join(held_constant)
        + "."
    )


def apply_experiment_metadata(
    content: Mapping[str, Any] | None,
    assignment: Mapping[str, Any] | None,
) -> dict[str, Any]:
    result = dict(content or {})
    if not assignment:
        return result
    for key in (
        "experiment_id", "experiment_variant", "experiment_variable",
        "experiment_value",
    ):
        result[key] = assignment.get(key, "")
    return result


def _enabled(value: bool | None, environment_name: str) -> bool:
    if value is not None:
        return bool(value)
    return str(os.environ.get(environment_name, "")).strip().lower() in {
        "1", "true", "yes", "on", "enabled",
    }


class ExperimentManager:
    """Atomic JSON registry; only one running experiment is allowed per channel."""

    def __init__(self, path: str = DEFAULT_EXPERIMENTS_PATH):
        self.path = os.path.abspath(path)

    def _read(self) -> list[dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, "r", encoding="utf-8") as file:
            payload = json.load(file)
        experiments = payload.get("experiments", []) if isinstance(payload, Mapping) else []
        if not isinstance(experiments, list):
            raise ValueError("INVALID_EXPERIMENT_STORE")
        return [normalize_experiment(item) for item in experiments]

    def _write(self, experiments: Iterable[Mapping[str, Any]]) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        payload = {
            "version": EXPERIMENT_STORE_VERSION,
            "experiments": [deepcopy(dict(item)) for item in experiments],
        }
        temporary_path = f"{self.path}.tmp.{os.getpid()}.{threading.get_ident()}"
        with open(temporary_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, self.path)

    def list(self) -> list[dict[str, Any]]:
        with _LOCK:
            return deepcopy(self._read())

    def get(self, experiment_id: str) -> dict[str, Any] | None:
        target = str(experiment_id or "").strip()
        return next((item for item in self.list() if item["experiment_id"] == target), None)

    def upsert(self, experiment: Mapping[str, Any]) -> dict[str, Any]:
        normalized = normalize_experiment(experiment)
        now = _utc_now()
        with _LOCK:
            experiments = self._read()
            existing = next((
                item for item in experiments
                if item["experiment_id"] == normalized["experiment_id"]
            ), None)
            if existing:
                normalized["created_at"] = existing["created_at"]
                immutable_fields = (
                    "channel_id", "variable", "variants", "primary_metric",
                    "minimum_sample_size", "source_types",
                )
                definition_changed = any(
                    normalized[field] != existing[field]
                    for field in immutable_fields
                )
                if existing["status"] == RUNNING_STATUS and definition_changed:
                    raise ValueError("PAUSE_EXPERIMENT_BEFORE_EDITING_DEFINITION")
            normalized["updated_at"] = now
            if normalized["status"] == RUNNING_STATUS:
                conflicts = [
                    item["experiment_id"] for item in experiments
                    if item["experiment_id"] != normalized["experiment_id"]
                    and item["status"] == RUNNING_STATUS
                    and item["channel_id"].lower() == normalized["channel_id"].lower()
                ]
                if conflicts:
                    raise ValueError(
                        "CHANNEL_ALREADY_HAS_RUNNING_EXPERIMENT:" + ",".join(conflicts)
                    )
            experiments = [
                item for item in experiments
                if item["experiment_id"] != normalized["experiment_id"]
            ]
            experiments.append(normalized)
            experiments.sort(key=lambda item: item["experiment_id"])
            self._write(experiments)
        return deepcopy(normalized)

    def set_status(self, experiment_id: str, status: str) -> dict[str, Any]:
        experiment = self.get(experiment_id)
        if not experiment:
            raise ValueError("EXPERIMENT_NOT_FOUND")
        experiment["status"] = status
        return self.upsert(experiment)

    def delete(self, experiment_id: str) -> bool:
        target = str(experiment_id or "").strip()
        with _LOCK:
            experiments = self._read()
            remaining = [item for item in experiments if item["experiment_id"] != target]
            if len(remaining) == len(experiments):
                return False
            self._write(remaining)
        return True

    def active_for(
        self,
        channel_id: str,
        *,
        source_type: str = "",
        now: str = "",
    ) -> dict[str, Any] | None:
        target = _clean_channel_id(channel_id).lower()
        source = str(source_type or "").strip().lower()
        current = now or _utc_now()
        matches = []
        for experiment in self.list():
            if experiment["status"] != RUNNING_STATUS:
                continue
            if experiment["channel_id"].lower() != target:
                continue
            if experiment["source_types"] and source not in experiment["source_types"]:
                continue
            if _in_active_window(experiment, current):
                matches.append(experiment)
        if len(matches) > 1:
            raise ValueError("MULTIPLE_RUNNING_EXPERIMENTS_FOR_CHANNEL")
        return matches[0] if matches else None

    def assign(
        self,
        channel_id: str,
        content_key: str,
        *,
        source_type: str = "",
    ) -> dict[str, Any] | None:
        experiment = self.active_for(channel_id, source_type=source_type)
        return assign_experiment(experiment, content_key) if experiment else None


def resolve_experiment_assignment(
    channel_id: str,
    content_key: str,
    *,
    source_type: str = "",
    path: str = DEFAULT_EXPERIMENTS_PATH,
    enabled: bool | None = None,
) -> dict[str, Any] | None:
    if not _enabled(enabled, "CONTENT_EXPERIMENTS_ENABLED"):
        return None
    if not os.path.exists(path):
        return None
    return ExperimentManager(path).assign(
        channel_id,
        content_key,
        source_type=source_type,
    )


def _compute_signed_improvement_pct(
    control_val: float | None,
    treatment_val: float | None,
    *,
    lower_is_better: bool = False,
) -> float | None:
    """Return signed % change where positive ALWAYS means treatment improved over control."""
    if control_val is None or treatment_val is None:
        return None
    if abs(control_val) < 1e-9:
        return None
    raw_diff = (control_val - treatment_val) if lower_is_better else (treatment_val - control_val)
    return round(raw_diff / abs(control_val) * 100.0, 3)


def evaluate_experiment(
    experiment: Mapping[str, Any],
    records: Iterable[Mapping[str, Any]],
    *,
    minimum_group_size: int = 5,
    channel_baseline_views: float | None = None,
) -> dict[str, Any]:
    """Compare arms strictly inside the same channel & story_type with >=30 videos/arm (P2 #10-#14)."""
    normalized = normalize_experiment(experiment)
    variant_names = [item["name"] for item in normalized["variants"]]
    control_name, treatment_name = variant_names[0], variant_names[1]
    required_story_type = str(normalized.get("story_type") or "").strip().lower()

    rows = latest_snapshots([
        dict(item) for item in records
        if str(item.get("experiment_id") or "") == normalized["experiment_id"]
        and _clean_channel_id(item.get("channel_id")).lower()
        == normalized["channel_id"].lower()
        and str(item.get("experiment_variant") or "") in variant_names
        and (
            not required_story_type
            or str(item.get("story_type") or "unknown").strip().lower() == required_story_type
        )
    ])
    minimum_group = max(1, int(minimum_group_size))
    story_groups: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in rows:
        story_type = str(row.get("story_type") or "unknown").strip().lower() or "unknown"
        variant = str(row.get("experiment_variant") or "")
        story_groups.setdefault(story_type, {}).setdefault(variant, []).append(row)

    comparable_story_types = []
    comparable_rows = []
    paired_progress_rows = []
    group_reports = []
    for story_type, variants in sorted(story_groups.items()):
        # Require explicit matching story_type across both arms (never mix unknown with typed stories)
        story_type_valid = story_type != "unknown" or required_story_type == "unknown"
        group_eligible = story_type_valid and all(
            len(variants.get(name, [])) >= minimum_group for name in variant_names
        )
        group_paired = story_type_valid and (
            all(len(variants.get(name, [])) > 0 for name in variant_names)
            or (bool(required_story_type) and story_type == required_story_type)
        )
        report = {
            "story_type": story_type,
            "eligible": group_eligible,
            "variants": {
                name: aggregate_performance(variants.get(name, []))
                for name in variant_names
            },
        }
        group_reports.append(report)
        if group_eligible:
            comparable_story_types.append(story_type)
            for name in variant_names:
                comparable_rows.extend(variants[name])
        if group_paired:
            for name in variant_names:
                paired_progress_rows.extend(variants.get(name, []))

    active_rows = comparable_rows if comparable_story_types else paired_progress_rows
    control_rows = [row for row in active_rows if row.get("experiment_variant") == control_name]
    treatment_rows = [row for row in active_rows if row.get("experiment_variant") == treatment_name]
    control_video_ids = sorted({
        str(row.get("video_id") or "").strip()
        for row in control_rows
        if str(row.get("video_id") or "").strip()
    })
    treatment_video_ids = sorted({
        str(row.get("video_id") or "").strip()
        for row in treatment_rows
        if str(row.get("video_id") or "").strip()
    })

    summaries = {
        name: aggregate_performance([
            row for row in comparable_rows
            if row.get("experiment_variant") == name
        ])
        for name in variant_names
    }
    provisional_summaries = {
        name: aggregate_performance([
            row for row in (active_rows if active_rows else rows)
            if row.get("experiment_variant") == name
        ])
        for name in variant_names
    }

    minimum_sample = normalized["minimum_sample_size"]
    comparable_control_count = summaries[control_name]["sample_size"]
    comparable_treatment_count = summaries[treatment_name]["sample_size"]
    control_count = len(control_rows)
    treatment_count = len(treatment_rows)
    missing_control = max(0, minimum_sample - control_count)
    missing_treatment = max(0, minimum_sample - treatment_count)

    metric = normalized["primary_metric"]
    lower_is_better = metric in LOWER_IS_BETTER_METRICS

    # P2 #14: Missing primary metric stays None — NEVER auto-filled with 0.0!
    metric_values: dict[str, float | None] = {}
    for name in variant_names:
        per_group_vals = [
            float(report["variants"][name][metric])
            for report in group_reports
            if report["eligible"] and report["variants"][name].get(metric) is not None
        ]
        metric_values[name] = (
            round(float(statistics.median(per_group_vals)), 3)
            if per_group_vals else None
        )

    provisional_metric_values: dict[str, float | None] = {
        name: (
            round(float(provisional_summaries[name][metric]), 3)
            if provisional_summaries[name].get(metric) is not None
            else None
        )
        for name in variant_names
    }

    metric_available = all(metric_values[name] is not None for name in variant_names)
    sample_sufficient = bool(comparable_story_types) and (
        comparable_control_count >= minimum_sample
        and comparable_treatment_count >= minimum_sample
    )
    eligible = sample_sufficient and metric_available

    # P2 #14: Views strictly as secondary metric normalized by channel scale
    control_views = summaries[control_name].get("median_views")
    if control_views is None:
        control_views = provisional_summaries[control_name].get("median_views")
    views_scale: float | None = None
    if channel_baseline_views is not None and float(channel_baseline_views) > 0:
        views_scale = float(channel_baseline_views)
    elif control_views is not None and float(control_views) > 0:
        views_scale = float(control_views)

    secondary_metrics: dict[str, dict[str, float | None]] = {}
    for name in variant_names:
        src_summary = summaries[name] if summaries[name]["sample_size"] > 0 else provisional_summaries[name]
        arm_views = src_summary.get("median_views")
        norm_views = (
            round(float(arm_views) / views_scale, 3)
            if (arm_views is not None and views_scale and views_scale > 0)
            else None
        )
        secondary_metrics[name] = {
            "median_views": arm_views,
            "normalized_views_ratio": norm_views,
            "median_watch_percentage": src_summary.get("median_watch_percentage"),
            "median_watched_full_rate": src_summary.get("median_watched_full_rate"),
            "shares_per_1000": src_summary.get("shares_per_1000"),
            "saves_per_1000": src_summary.get("saves_per_1000"),
            "follows_per_1000": src_summary.get("follows_per_1000"),
        }

    leader = ""
    uplift_percent: float | None = None
    absolute_difference: float | None = None
    treatment_vs_control_delta_pct: float | None = None
    if eligible:
        ctrl_v = float(metric_values[control_name])  # type: ignore[arg-type]
        trt_v = float(metric_values[treatment_name])  # type: ignore[arg-type]
        treatment_vs_control_delta_pct = _compute_signed_improvement_pct(
            ctrl_v, trt_v, lower_is_better=lower_is_better
        )
        if ctrl_v != trt_v:
            non_null_metrics = {k: float(v) for k, v in metric_values.items() if v is not None}
            leader = (
                min(non_null_metrics, key=non_null_metrics.get)
                if lower_is_better
                else max(non_null_metrics, key=non_null_metrics.get)
            )
            other = next(name for name in variant_names if name != leader)
            absolute_difference = round(
                (non_null_metrics[other] - non_null_metrics[leader])
                if lower_is_better
                else (non_null_metrics[leader] - non_null_metrics[other]),
                3,
            )
            uplift_percent = (
                round(absolute_difference / abs(non_null_metrics[other]) * 100.0, 3)
                if non_null_metrics[other] else None
            )
        else:
            absolute_difference = 0.0
            uplift_percent = 0.0

    provisional_delta_pct = _compute_signed_improvement_pct(
        provisional_metric_values[control_name],
        provisional_metric_values[treatment_name],
        lower_is_better=lower_is_better,
    )

    return {
        "status": "ready_for_operator_review" if eligible else "collecting_data",
        "eligible": eligible,
        "sample_sufficient": sample_sufficient,
        "metric_available": metric_available,
        "experiment_id": normalized["experiment_id"],
        "channel_id": normalized["channel_id"],
        "knowledge_id": normalized["knowledge_id"],
        "hypothesis_id": normalized["hypothesis_id"],
        "variable": normalized["variable"],
        "tested_variable": normalized["tested_variable"],
        "held_constant": normalized["held_constant"],
        "story_type_filter": required_story_type,
        "primary_metric": metric,
        "lower_is_better": lower_is_better,
        "minimum_sample_size_per_variant": minimum_sample,
        "minimum_group_size_per_variant": minimum_group,
        "control_variant": control_name,
        "treatment_variant": treatment_name,
        "control_count": control_count,
        "treatment_count": treatment_count,
        "raw_control_count": provisional_summaries[control_name]["sample_size"],
        "raw_treatment_count": provisional_summaries[treatment_name]["sample_size"],
        "missing_control": missing_control,
        "missing_treatment": missing_treatment,
        "control_video_ids": control_video_ids,
        "treatment_video_ids": treatment_video_ids,
        "comparable_story_types": comparable_story_types,
        "variants": summaries,
        "balanced_primary_metric": metric_values,
        "provisional_primary_metric": provisional_metric_values,
        "provisional_delta_pct": provisional_delta_pct,
        "treatment_vs_control_delta_pct": treatment_vs_control_delta_pct,
        "secondary_metrics": secondary_metrics,
        "views_baseline_scale": round(views_scale, 3) if views_scale is not None else None,
        "leader": leader,
        "winner": "",
        "operator_review_required": True,
        "absolute_difference": absolute_difference,
        "uplift_percent": uplift_percent,
        "story_type_comparisons": group_reports,
    }
