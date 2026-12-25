"""Build conservative, operator-approved learning for each TikTok channel."""

from __future__ import annotations

import json
import math
import os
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
DEFAULT_CHANNEL_LEARNING_PATH = os.path.join(
    PROJECT_ROOT,
    "data",
    "channel_learning.json",
)
LEARNING_VERSION = 2
_LOCK = threading.RLock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_channel_id(value: Any) -> str:
    return str(value or "").replace("@", "").strip()


def _median(values: Iterable[float]) -> float:
    clean = [float(value) for value in values if math.isfinite(float(value))]
    return statistics.median(clean) if clean else 0.0


def _per_1000(row: Mapping[str, Any], field: str) -> float:
    views = max(0, int(row.get("views", 0) or 0))
    if not views:
        return 0.0
    value = max(0, int(row.get(field, 0) or 0)) / views * 1000.0
    return min(150.0, value)


def _row_score(row: Mapping[str, Any]) -> float | None:
    """Balanced per-video score; caps protect the median from tiny-view ratios."""
    duration = float(row.get("duration", 0) or 0)
    views = int(row.get("views", 0) or 0)
    average_watch_time = float(row.get("average_watch_time", 0) or 0)
    watched_full_rate = float(row.get("watched_full_rate", 0) or 0)
    retention_2s_value = float(row.get("retention_2s", 0) or 0)
    retention_6s_value = float(row.get("retention_6s", 0) or 0)
    has_retention = retention_2s_value > 0 or retention_6s_value > 0
    has_completion = watched_full_rate > 0
    if (
        duration <= 0
        or views <= 0
        or average_watch_time <= 0
        or not has_retention
        or not has_completion
        or retention_6s_value > retention_2s_value + 1e-6
    ):
        return None
    watch_percentage = min(
        120.0,
        max(0.0, average_watch_time / duration * 100.0),
    )
    completion = min(100.0, max(0.0, watched_full_rate * 100.0))
    retention_2s = min(100.0, max(0.0, retention_2s_value * 100.0))
    retention_6s = min(100.0, max(0.0, retention_6s_value * 100.0))
    return (
        watch_percentage * 0.30
        + completion * 0.20
        + retention_2s * 0.10
        + retention_6s * 0.15
        + _per_1000(row, "shares") * 0.10
        + _per_1000(row, "saves") * 0.10
        + _per_1000(row, "follows") * 0.05
    )


def _duration_bucket(value: Any) -> tuple[str, list[int]]:
    duration = float(value or 0)
    if duration < 20:
        return "under_20s", [10, 19]
    if duration < 25:
        return "20_24s", [20, 24]
    if duration < 30:
        return "25_29s", [25, 29]
    if duration < 40:
        return "30_39s", [30, 39]
    return "40s_plus", [40, 60]


def _rank_within_story(
    rows: list[dict[str, Any]],
    field: str,
    *,
    minimum_group_size: int,
) -> list[dict[str, Any]]:
    tagged_rows = []
    ranges: dict[str, list[int]] = {}
    for row in rows:
        if field == "duration":
            value, duration_range = _duration_bucket(row.get("duration"))
            ranges[value] = duration_range
        else:
            value = str(row.get(field) or "unknown").strip().lower()
        if not value or value == "unknown":
            continue
        tagged_rows.append((row, value))

    minimum_cell_size = max(2, minimum_group_size // 2)
    story_counts: dict[str, dict[str, int]] = {}
    for row, value in tagged_rows:
        story_type = str(row.get("story_type") or "unknown")
        story_counts.setdefault(story_type, {}).setdefault(value, 0)
        story_counts[story_type][value] += 1
    comparable_values = {
        story_type: {
            value for value, count in counts.items()
            if count >= minimum_cell_size
        }
        for story_type, counts in story_counts.items()
    }
    comparable_values = {
        story_type: values for story_type, values in comparable_values.items()
        if len(values) >= 2
    }
    comparable_rows = [
        (row, value) for row, value in tagged_rows
        if value in comparable_values.get(
            str(row.get("story_type") or "unknown"),
            set(),
        )
    ]
    story_baselines: dict[str, float] = {}
    for story_type in comparable_values:
        story_baselines[story_type] = _median(
            row["_learning_score"] for row, _value in comparable_rows
            if str(row.get("story_type") or "unknown") == story_type
        )

    groups: dict[str, list[dict[str, Any]]] = {}
    for row, value in comparable_rows:
        groups.setdefault(value, []).append(row)

    ranked = []
    for value, group in groups.items():
        if len(group) < minimum_group_size:
            continue
        relative = [
            float(row["_learning_score"])
            - story_baselines[str(row.get("story_type") or "unknown")]
            for row in group
        ]
        summary = aggregate_performance(group)
        ranked.append({
            "value": value,
            "sample_size": len(group),
            "median_learning_score": round(_median(
                row["_learning_score"] for row in group
            ), 3),
            "median_relative_to_story_type": round(_median(relative), 3),
            "median_watch_percentage": summary["median_watch_percentage"],
            "median_watched_full_rate": summary["median_watched_full_rate"],
            "shares_per_1000": summary["shares_per_1000"],
            "saves_per_1000": summary["saves_per_1000"],
            "follows_per_1000": summary["follows_per_1000"],
            **({"duration_range": ranges[value]} if field == "duration" else {}),
        })
    return sorted(
        ranked,
        key=lambda item: (
            -item["median_relative_to_story_type"],
            -item["sample_size"],
            item["value"],
        ),
    )


def _rank_story_types(
    rows: list[dict[str, Any]],
    *,
    minimum_group_size: int,
) -> list[dict[str, Any]]:
    channel_baseline = _median(row["_learning_score"] for row in rows)
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        value = str(row.get("story_type") or "unknown").strip().lower()
        if value != "unknown":
            groups.setdefault(value, []).append(row)
    ranked = []
    for value, group in groups.items():
        if len(group) < minimum_group_size:
            continue
        score = _median(row["_learning_score"] for row in group)
        summary = aggregate_performance(group)
        ranked.append({
            "value": value,
            "sample_size": len(group),
            "median_learning_score": round(score, 3),
            "median_relative_to_channel": round(score - channel_baseline, 3),
            "median_watch_percentage": summary["median_watch_percentage"],
            "median_watched_full_rate": summary["median_watched_full_rate"],
            "shares_per_1000": summary["shares_per_1000"],
            "saves_per_1000": summary["saves_per_1000"],
            "follows_per_1000": summary["follows_per_1000"],
        })
    return sorted(
        ranked,
        key=lambda item: (
            -item["median_relative_to_channel"],
            -item["sample_size"],
            item["value"],
        ),
    )


def _positive_values(items: list[dict[str, Any]], relative_field: str) -> list[str]:
    positive = [item["value"] for item in items if item[relative_field] > 0]
    return positive[:2]


def _prompt_lessons(learning: Mapping[str, Any]) -> list[str]:
    lessons = []
    hooks = learning.get("winning_hook_types") or []
    stories = learning.get("winning_story_types") or []
    duration_range = learning.get("best_duration_range") or []
    moods = learning.get("winning_music_moods") or []
    weak_patterns = learning.get("weak_patterns") or []
    analysis = learning.get("analysis") or {}
    overview = analysis.get("overview", {}) if isinstance(analysis, Mapping) else {}
    if hooks:
        lessons.append(
            "Ưu tiên hook type đã có median tốt hơn trong cùng story type: "
            + ", ".join(hooks)
            + "."
        )
    if stories:
        lessons.append(
            "Nhóm nội dung đang có tín hiệu tốt hơn trong kênh: "
            + ", ".join(stories)
            + "."
        )
    if len(duration_range) == 2:
        lessons.append(
            "Khoảng thời lượng đang có tín hiệu tốt: "
            f"{duration_range[0]}-{duration_range[1]} giây."
        )
    if moods:
        lessons.append("Music mood đang có tín hiệu tốt: " + ", ".join(moods) + ".")
    if overview.get("median_watch_percentage") is not None and float(overview["median_watch_percentage"]) > 0:
        lessons.append(
            "Watch-time trung vị hiện tại là "
            f"{float(overview['median_watch_percentage']):.1f}% độ dài video; "
            "ưu tiên cấu trúc giữ thông tin mới liên tục."
        )
    retention_drop = overview.get("median_retention_drop_2s_to_6s")
    if retention_drop is not None and float(retention_drop) >= 15:
        lessons.append(
            "Retention rơi mạnh từ 2s xuống 6s "
            f"({float(retention_drop):.1f} điểm phần trăm); cần làm hook và payoff sớm hơn."
        )
    elif overview.get("median_retention_6s") is not None and float(overview["median_retention_6s"]) > 0:
        lessons.append(
            "Retention 6s trung vị là "
            f"{float(overview['median_retention_6s']):.1f}%; "
            "giữ chủ thể/hành động chính xuất hiện ngay đầu video."
        )
    lessons.extend(str(item) for item in weak_patterns[:3])
    return lessons


def build_channel_learning(
    records: Iterable[Mapping[str, Any]],
    channel_id: str,
    *,
    minimum_sample_size: int = 30,
    minimum_group_size: int = 5,
) -> dict[str, Any]:
    """Learn from latest snapshots without allowing one viral video to decide."""
    clean_channel = _clean_channel_id(channel_id)
    minimum_sample = max(1, int(minimum_sample_size))
    minimum_group = max(2, int(minimum_group_size))
    latest = latest_snapshots([
        dict(item) for item in records
        if _clean_channel_id(item.get("channel_id")).lower() == clean_channel.lower()
    ])
    usable = []
    for row in latest:
        score = _row_score(row)
        if score is None:
            continue
        enriched = dict(row)
        enriched["_learning_score"] = score
        usable.append(enriched)
    missing_watch_metrics = sum(
        float(row.get("average_watch_time", 0) or 0) <= 0
        for row in latest
    )
    invalid_retention_rows = sum(
        float(row.get("retention_6s", 0) or 0)
        > float(row.get("retention_2s", 0) or 0) + 1e-6
        for row in latest
    )

    base = {
        "learning_version": LEARNING_VERSION,
        "channel_id": clean_channel,
        "enabled": False,
        "status": "ready" if len(usable) >= minimum_sample else "insufficient_sample",
        "sample_size": len(latest),
        "usable_sample_size": len(usable),
        "excluded_sample_size": max(0, len(latest) - len(usable)),
        "minimum_sample_size": minimum_sample,
        "minimum_group_size": minimum_group,
        "generated_at": _utc_now(),
        "winning_hook_types": [],
        "winning_story_types": [],
        "best_duration_range": [],
        "winning_music_moods": [],
        "weak_patterns": [],
        "prompt_lessons": [],
        "retention_diagnostics": {
            "median_average_watch_time": None,
            "median_watch_percentage": None,
            "median_retention_2s": None,
            "median_retention_6s": None,
            "median_retention_drop_2s_to_6s": None,
        },
        "data_quality": {
            "missing_watch_metrics": missing_watch_metrics,
            "invalid_retention_rows": invalid_retention_rows,
        },
        "analysis": {},
        "method": (
            "latest snapshot/video; median watch/retention metrics; "
            "retention drop 2s-to-6s; engagement per 1,000 views; "
            "hook/duration/music normalized inside story_type"
        ),
    }
    if base["status"] != "ready":
        return base

    hook_ranking = _rank_within_story(
        usable, "hook_type", minimum_group_size=minimum_group,
    )
    duration_ranking = _rank_within_story(
        usable, "duration", minimum_group_size=minimum_group,
    )
    music_ranking = _rank_within_story(
        usable, "music_mood", minimum_group_size=minimum_group,
    )
    story_ranking = _rank_story_types(usable, minimum_group_size=minimum_group)
    base["winning_hook_types"] = _positive_values(
        hook_ranking, "median_relative_to_story_type",
    )
    base["winning_story_types"] = _positive_values(
        story_ranking, "median_relative_to_channel",
    )
    if duration_ranking and duration_ranking[0]["median_relative_to_story_type"] > 0:
        base["best_duration_range"] = duration_ranking[0]["duration_range"]
    base["winning_music_moods"] = _positive_values(
        music_ranking, "median_relative_to_story_type",
    )

    weak_patterns = []
    if hook_ranking and hook_ranking[-1]["median_relative_to_story_type"] < -3:
        weak_patterns.append(
            f"Hạn chế hook_type '{hook_ranking[-1]['value']}': median thấp hơn "
            "baseline của cùng story type."
        )
    if story_ranking and story_ranking[-1]["median_relative_to_channel"] < -3:
        weak_patterns.append(
            f"Cân nhắc kỹ story_type '{story_ranking[-1]['value']}': median thấp hơn "
            "baseline của kênh."
        )
    base["weak_patterns"] = weak_patterns
    base["analysis"] = {
        "overview": aggregate_performance(usable),
        "hook_type": hook_ranking,
        "story_type": story_ranking,
        "duration": duration_ranking,
        "music_mood": music_ranking,
    }
    overview = base["analysis"]["overview"]
    base["retention_diagnostics"] = {
        key: overview.get(key)
        for key in (
            "median_average_watch_time",
            "median_watch_percentage",
            "median_retention_2s",
            "median_retention_6s",
            "median_retention_drop_2s_to_6s",
        )
    }
    base["prompt_lessons"] = _prompt_lessons(base)
    return base


class ChannelLearningStore:
    """Atomic runtime store with explicit operator enable/disable/delete controls."""

    def __init__(self, path: str = DEFAULT_CHANNEL_LEARNING_PATH):
        self.path = os.path.abspath(path)

    def _read(self) -> dict[str, dict[str, Any]]:
        if not os.path.exists(self.path):
            return {}
        with open(self.path, "r", encoding="utf-8") as file:
            payload = json.load(file)
        if not isinstance(payload, Mapping):
            raise ValueError("INVALID_CHANNEL_LEARNING_STORE")
        return {
            str(channel_id): dict(item)
            for channel_id, item in payload.items()
            if isinstance(item, Mapping)
        }

    def _write(self, payload: Mapping[str, Mapping[str, Any]]) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        temporary_path = f"{self.path}.tmp.{os.getpid()}.{threading.get_ident()}"
        with open(temporary_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, self.path)

    def list(self) -> dict[str, dict[str, Any]]:
        with _LOCK:
            return deepcopy(self._read())

    def get(self, channel_id: str) -> dict[str, Any] | None:
        target = _clean_channel_id(channel_id).lower()
        return next((
            deepcopy(item) for key, item in self.list().items()
            if _clean_channel_id(key).lower() == target
        ), None)

    def upsert(
        self,
        learning: Mapping[str, Any],
        *,
        enabled: bool | None = None,
    ) -> dict[str, Any]:
        channel_id = _clean_channel_id(learning.get("channel_id"))
        if not channel_id:
            raise ValueError("MISSING_LEARNING_CHANNEL")
        with _LOCK:
            payload = self._read()
            existing_key = next((
                key for key in payload if _clean_channel_id(key).lower() == channel_id.lower()
            ), channel_id)
            previous = payload.get(existing_key, {})
            item = deepcopy(dict(learning))
            requested_enabled = previous.get("enabled", False) if enabled is None else bool(enabled)
            usable_sample_size = int(item.get("usable_sample_size", 0) or 0)
            if enabled is True and usable_sample_size < 30:
                raise ValueError("CHANNEL_LEARNING_REQUIRES_30_VIDEOS")
            item["enabled"] = bool(
                requested_enabled
                and item.get("status") == "ready"
                and usable_sample_size >= 30
            )
            item["channel_id"] = channel_id
            item["updated_at"] = _utc_now()
            payload[existing_key] = item
            self._write(payload)
        return deepcopy(item)

    def set_enabled(self, channel_id: str, enabled: bool) -> dict[str, Any]:
        item = self.get(channel_id)
        if not item:
            raise ValueError("CHANNEL_LEARNING_NOT_FOUND")
        if enabled and item.get("status") != "ready":
            raise ValueError("CHANNEL_LEARNING_NOT_READY")
        if enabled and int(item.get("usable_sample_size", 0) or 0) < 30:
            raise ValueError("CHANNEL_LEARNING_REQUIRES_30_VIDEOS")
        return self.upsert(item, enabled=enabled)

    def delete(self, channel_id: str) -> bool:
        target = _clean_channel_id(channel_id).lower()
        with _LOCK:
            payload = self._read()
            keys = [key for key in payload if _clean_channel_id(key).lower() == target]
            if not keys:
                return False
            for key in keys:
                payload.pop(key, None)
            self._write(payload)
        return True


def performance_learning_enabled(value: bool | None = None) -> bool:
    if value is not None:
        return bool(value)
    return str(os.environ.get("PERFORMANCE_LEARNING_ENABLED", "")).strip().lower() in {
        "1", "true", "yes", "on", "enabled",
    }


MIN_READY_SAMPLES = 30
MIN_COMPARISON_GROUP_SAMPLES = 10
MAX_ACTIVE_PROMPT_LESSONS = 3


def _is_rule_expired(expires_at: Any, now_dt: datetime | None = None) -> bool:
    raw = str(expires_at or "").strip()
    if not raw:
        return False
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ref = now_dt or datetime.now(timezone.utc)
        return dt < ref
    except Exception:
        return False


def _is_learning_eligible(learning: Mapping[str, Any] | None) -> bool:
    if (
        not learning
        or not learning.get("enabled")
        or learning.get("status") != "ready"
        or int(learning.get("usable_sample_size", 0) or 0) < MIN_READY_SAMPLES
    ):
        return False
    if learning.get("comparison_group_min_size") is not None:
        if int(learning.get("comparison_group_min_size", 0) or 0) < MIN_COMPARISON_GROUP_SAMPLES:
            return False
    if learning.get("operator_approved") is False:
        return False
    return True


def _extract_active_prompt_lessons(
    learning: Mapping[str, Any],
    *,
    now_dt: datetime | None = None,
) -> list[str]:
    active_rules = learning.get("active_rules")
    if isinstance(active_rules, list) and active_rules:
        valid: list[str] = []
        for item in active_rules:
            if not isinstance(item, Mapping):
                continue
            if _is_rule_expired(item.get("expires_at"), now_dt=now_dt):
                continue
            rule_text = str(item.get("rule") or "").strip()
            if rule_text:
                valid.append(rule_text)
        return valid[:MAX_ACTIVE_PROMPT_LESSONS]
    if _is_rule_expired(learning.get("expires_at"), now_dt=now_dt):
        return []
    return [
        str(item).strip()
        for item in (learning.get("prompt_lessons") or [])
        if str(item).strip()
    ][:MAX_ACTIVE_PROMPT_LESSONS]


def load_prompt_learning(
    channel_id: str,
    *,
    path: str | None = None,
    enabled: bool | None = None,
) -> list[str]:
    resolved_path = path or DEFAULT_CHANNEL_LEARNING_PATH
    if not performance_learning_enabled(enabled) or not os.path.exists(resolved_path):
        return []
    learning = ChannelLearningStore(resolved_path).get(channel_id)
    if not _is_learning_eligible(learning):
        return []
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

    return [
        lesson
        for lesson in _extract_active_prompt_lessons(learning)
        if evaluate_domestic_life_scope(title=lesson, stage="hermes_learning").decision == "ALLOW"
    ][:MAX_ACTIVE_PROMPT_LESSONS]


def load_prompt_learning_bundle(
    channel_id: str,
    *,
    path: str | None = None,
    enabled: bool | None = None,
) -> dict[str, list[str]]:
    """Trả về gói bài học đầy đủ gồm `prompt_lessons` (<=3, còn hạn), `winning_hooks` (Few-Shot) và `losing_examples`."""
    empty = {"prompt_lessons": [], "winning_hooks": [], "losing_examples": []}
    resolved_path = path or DEFAULT_CHANNEL_LEARNING_PATH
    if not performance_learning_enabled(enabled) or not os.path.exists(resolved_path):
        return empty
    learning = ChannelLearningStore(resolved_path).get(channel_id)
    if not _is_learning_eligible(learning):
        return empty
    lessons = _extract_active_prompt_lessons(learning)
    if not lessons and (
        _is_rule_expired(learning.get("expires_at"))
        or (isinstance(learning.get("active_rules"), list) and bool(learning.get("active_rules")))
    ):
        return empty
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

    def _in_scope_list(items: Iterable[Any], limit: int) -> list[str]:
        kept: list[str] = []
        for x in items or ():
            s = str(x or "").strip()
            if not s:
                continue
            if evaluate_domestic_life_scope(title=s, stage="hermes_learning").decision != "ALLOW":
                continue
            kept.append(s)
            if len(kept) >= limit:
                break
        return kept

    return {
        "prompt_lessons": _in_scope_list(lessons, MAX_ACTIVE_PROMPT_LESSONS),
        "winning_hooks": _in_scope_list(learning.get("winning_hooks") or [], 3),
        "losing_examples": _in_scope_list(learning.get("losing_examples") or [], 3),
    }
