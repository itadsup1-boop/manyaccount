"""Turn normalized content beats into a deterministic render timeline."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence


ALLOWED_MOTIONS = {
    "static",
    "slow_push_in",
    "slow_pull_out",
    "pan_left",
    "pan_right",
}
ALLOWED_TRANSITIONS = {"cut", "fade"}
ROLE_WEIGHTS = {
    "hook": 2.2,
    "context": 2.8,
    "evidence": 3.8,
    "development": 3.5,
    "turn": 2.8,
    "payoff": 2.8,
    "close": 2.2,
}


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def compact_overlay_text(value: Any, fallback: Any = "", max_words: int = 7) -> str:
    """Create a short first-frame/beat headline without inventing new words."""
    primary = _text(value).strip(" .,:;!?-–—")
    fallback_text = _text(fallback).strip(" .,:;!?-–—")
    source = primary or fallback_text
    words = source.split()
    if len(words) < 3 and fallback_text and fallback_text != source:
        words = (source + " " + fallback_text).split()
    return " ".join(words[:max(3, int(max_words))]).strip(" .,:;!?-–—")


def _float(value: Any, default: float) -> float:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return default


def _allocate(weights: list[float], total: float, minimum: float = 0.45) -> list[float]:
    if not weights:
        return []
    total = max(0.1, float(total))
    if total <= minimum * len(weights):
        return [total / len(weights)] * len(weights)
    positive = [max(0.1, value) for value in weights]
    free = total - minimum * len(weights)
    weight_sum = sum(positive)
    return [minimum + free * value / weight_sum for value in positive]


@dataclass(frozen=True)
class BeatSegment:
    index: int
    role: str
    start: float
    end: float
    duration: float
    media_index: int
    voice_over: str = ""
    visual_query: str = ""
    on_screen_text: str = ""
    motion: str = "static"
    transition: str = "cut"
    sfx: str = ""
    must_show: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BeatTimeline:
    total_duration: float
    hook_duration: float
    first_frame_text: str
    segments: tuple[BeatSegment, ...]
    used_fallback: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_intro_overlay_text(
    spoken_title: Any,
    timeline: BeatTimeline | None = None,
) -> str:
    """Keep the intro overlay synchronized with the title voice-over.

    ``first_frame_text`` is deliberately compact and remains useful as a
    fallback when no dedicated title voice exists.  When the renderer does
    have a spoken title, showing a different compact beat label makes the
    first frame feel disconnected from the audio.
    """
    spoken = _text(spoken_title)
    if spoken:
        return spoken
    return _text(timeline.first_frame_text if timeline else "")


def _fallback_beats(
    media_count: int,
    hook_text: str,
    script_text: str = "",
) -> list[dict[str, Any]]:
    """Create usable beats when an AI response omitted the beat array.

    Source-video remixes commonly have one physical video asset but several
    sentences in the generated script.  Splitting those sentences gives the
    renderer meaningful cut points instead of holding one source segment for
    the entire voice-over.
    """
    script_sentences = [
        _text(item)
        for item in re.split(r"(?<=[.!?;:])\s+|\n+", _text(script_text))
        if _text(item)
    ]
    if script_sentences and media_count <= 1:
        clean_hook = _text(hook_text)
        if clean_hook and clean_hook.casefold() not in {
            item.casefold() for item in script_sentences
        }:
            script_sentences.insert(0, clean_hook)
        script_sentences = script_sentences[:6]
        result = []
        for index, sentence in enumerate(script_sentences):
            if index == 0:
                role = "hook"
            elif index == len(script_sentences) - 1:
                role = "payoff"
            else:
                role = "development"
            result.append({
                "role": role,
                "duration_hint": max(1.0, min(8.0, len(sentence.split()) / 3.0)),
                "voice_over": sentence,
                "visual_query": sentence,
                "on_screen_text": compact_overlay_text(sentence),
                "motion": "slow_push_in" if index == 0 else "static",
                "transition": "cut",
            })
        if result:
            return result

    count = max(1, media_count)
    result = []
    for index in range(count):
        role = "hook" if index == 0 else "payoff" if index == count - 1 else "development"
        result.append({
            "role": role,
            "duration_hint": ROLE_WEIGHTS[role],
            "on_screen_text": compact_overlay_text(hook_text) if index == 0 else "",
            "motion": "slow_push_in" if index == 0 else "static",
            "transition": "cut",
        })
    return result


def plan_beat_timeline(
    beats: Sequence[Mapping[str, Any]] | None,
    *,
    total_duration: float,
    hook_duration: float = 0.0,
    media_count: int = 1,
    hook_text: str = "",
    script_text: str = "",
) -> BeatTimeline:
    """Allocate the real audio duration across semantic beats.

    The hook beat follows the real hook audio when available. Remaining beats
    are normalized from ``duration_hint``/role weights, so the video is never
    stretched to a hard-coded target duration.
    """
    total = max(0.1, float(total_duration or 0.0))
    media_count = max(1, int(media_count or 1))
    clean_beats = [dict(item) for item in (beats or []) if isinstance(item, Mapping)]
    used_fallback = not clean_beats
    if not clean_beats:
        clean_beats = _fallback_beats(media_count, hook_text, script_text)

    weights = []
    for item in clean_beats:
        role = _text(item.get("role")).lower() or "development"
        hint = _float(item.get("duration_hint"), 0.0) or max(0.0, _float(item.get("end_sec"), 0.0) - _float(item.get("start_sec"), 0.0))
        weights.append(hint if hint > 0 else ROLE_WEIGHTS.get(role, 3.0))

    durations: list[float]
    real_hook = min(max(0.0, float(hook_duration or 0.0)), total)
    first_role = _text(clean_beats[0].get("role")).lower()
    if len(clean_beats) > 1 and first_role == "hook" and real_hook > 0:
        minimum_total = 0.45 * len(clean_beats)
        if total <= minimum_total:
            durations = [total / len(clean_beats)] * len(clean_beats)
        else:
            max_hook = total - 0.45 * (len(clean_beats) - 1)
            first_duration = min(max_hook, max(0.45, real_hook))
            durations = [first_duration] + _allocate(
                weights[1:],
                total - first_duration,
            )
    else:
        durations = _allocate(weights, total)

    # Remove floating-point drift from the final segment.
    if durations:
        durations[-1] += total - sum(durations)

    segments: list[BeatSegment] = []
    cursor = 0.0
    denominator = max(1, len(clean_beats) - 1)
    for index, (item, duration) in enumerate(zip(clean_beats, durations)):
        role = _text(item.get("role")).lower() or "development"
        motion = _text(item.get("motion")).lower()
        if motion not in ALLOWED_MOTIONS:
            motion = "slow_push_in" if index == 0 else "static"
        transition = _text(item.get("transition")).lower()
        if transition not in ALLOWED_TRANSITIONS:
            transition = "cut"
        must_show = item.get("must_show") or []
        if isinstance(must_show, str):
            must_show = [must_show]
        media_index = min(
            media_count - 1,
            round(index * (media_count - 1) / denominator),
        )
        end = total if index == len(clean_beats) - 1 else cursor + duration
        segments.append(BeatSegment(
            index=index,
            role=role,
            start=round(cursor, 3),
            end=round(end, 3),
            duration=round(max(0.05, end - cursor), 3),
            media_index=media_index,
            voice_over=_text(item.get("voice_over")),
            visual_query=_text(item.get("visual_query")),
            on_screen_text=compact_overlay_text(item.get("on_screen_text"), max_words=7),
            motion=motion,
            transition=transition,
            sfx=_text(item.get("sfx")),
            must_show=tuple(_text(value) for value in must_show if _text(value)),
        ))
        cursor = end

    first = segments[0]
    first_frame_text = compact_overlay_text(
        first.on_screen_text,
        hook_text or first.voice_over,
        max_words=7,
    )
    return BeatTimeline(
        total_duration=round(total, 3),
        hook_duration=round(real_hook, 3),
        first_frame_text=first_frame_text,
        segments=tuple(segments),
        used_fallback=used_fallback,
    )


def narration_pauses(audio_path: str, intro_duration: float) -> list[float]:
    """Return pause midpoints on the complete narration clock, without a transcription request."""
    import subprocess
    from shared.core.ffmpeg_utils import resolve_ffmpeg_binary

    try:
        result = subprocess.run(
            [resolve_ffmpeg_binary(), "-nostdin", "-hide_banner", "-i", audio_path,
             "-vn", "-af", "silencedetect=n=-38dB:d=0.16", "-f", "null", "-"],
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode:
        return []
    return [intro_duration + float(end) - float(length) / 2
            for end, length in re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", result.stderr)]


def align_beats_to_scenes_and_speech(
    beats: Sequence[Mapping[str, Any]] | None,
    *,
    scenes: Sequence[Mapping[str, Any]] | None,
    audio_duration_sec: float,
    source_duration_sec: float = 0.0,
    hook_duration: float = 0.0,
    fps: int = 30,
    speech_segments: Sequence[Mapping[str, Any]] | None = None,
    pauses: Sequence[float] = (),
    hook_text: str = "",
    script_text: str = "",
) -> dict[str, Any]:
    """C06: Align beats to real speech timing + distinct source SceneSpans quantized to 30fps grid.

    Guarantees:
    - Every beat boundary snaps to exact ``1/fps`` frame boundaries (<= 1 frame drift).
    - Consecutive beats map to distinct non-overlapping source scene spans whenever possible.
    - Explicitly surfaces ``timing_source`` and ``loop_required`` instead of blind looping.
    """
    fps_val = max(1, int(fps or 30))
    total_dur = max(0.1, float(audio_duration_sec or 0.1))

    def _snap(sec: float) -> float:
        return round(round(max(0.0, sec) * fps_val) / float(fps_val), 4)

    base_tl = plan_beat_timeline(
        beats,
        total_duration=total_dur,
        hook_duration=hook_duration,
        media_count=max(1, len(scenes or ())),
        hook_text=hook_text,
        script_text=script_text,
    )

    clean_speech = [
        {
            "start": float(seg.get("start", 0.0)),
            "end": float(seg.get("end", 0.0)),
            "text": _text(seg.get("text", "")),
        }
        for seg in (speech_segments or ())
        if isinstance(seg, Mapping) and float(seg.get("end", 0.0)) > float(seg.get("start", 0.0))
    ]
    if len(clean_speech) != len(base_tl.segments) or any(
        row["start"] < 0 or row["end"] > total_dur + 0.05
        or (i and row["start"] < clean_speech[i - 1]["end"])
        for i, row in enumerate(clean_speech)
    ):
        clean_speech = []
    timing_source = "whisper_speech" if clean_speech else "proportional_quantized"

    # Normalize source scene spans
    scene_pool: list[dict[str, float]] = []
    for idx, sc in enumerate(scenes or ()):
        if not isinstance(sc, Mapping):
            continue
        s0 = float(sc.get("start_sec", 0.0))
        s1 = float(sc.get("end_sec", 0.0))
        if s1 > s0 + 0.2:
            scene_pool.append(
                {
                    "scene_index": float(sc.get("index", idx)),
                    "start_sec": s0,
                    "end_sec": s1,
                    "duration_sec": s1 - s0,
                    "interest": float(sc.get("visual_interest_score", 0.0)),
                }
            )
    if not scene_pool and source_duration_sec > 0.2:
        # Partition clean source evenly into distinct visual windows
        n_segs = max(1, len(base_tl.segments))
        win = source_duration_sec / float(n_segs)
        for i in range(n_segs):
            scene_pool.append(
                {
                    "scene_index": float(i),
                    "start_sec": round(i * win, 3),
                    "end_sec": round(min(source_duration_sec, (i + 1) * win), 3),
                    "duration_sec": win,
                    "interest": 50.0,
                }
            )

    aligned_beats: list[dict[str, Any]] = []
    used_scenes: set[int] = set()
    cursor = 0.0
    max_drift = 0.0
    for idx, seg in enumerate(base_tl.segments):
        if clean_speech and idx < len(clean_speech):
            raw_s0 = cursor
            raw_s1 = clean_speech[idx + 1]["start"] if idx + 1 < len(clean_speech) else total_dur
        else:
            raw_s0 = cursor
            raw_s1 = total_dur if idx == len(base_tl.segments) - 1 else seg.end

        if idx == 0 and hook_duration and seg.role == "hook" and len(base_tl.segments) > 1:
            raw_s1 = seg.end
        elif not clean_speech and pauses and idx + 1 < len(base_tl.segments):
            nearby = [p for p in pauses if abs(p - seg.end) <= 0.45
                      and cursor + 0.3 <= p <= base_tl.segments[idx + 1].end - 0.3]
            if nearby:
                raw_s1 = min(nearby, key=lambda p: abs(p - seg.end))
                timing_source = "audio_pauses"
        q_s0 = _snap(max(cursor, raw_s0))
        q_s1 = _snap(max(q_s0 + (1.0 / fps_val), min(total_dur, raw_s1)))
        if idx == len(base_tl.segments) - 1:
            q_s1 = _snap(total_dur)
        max_drift = max(max_drift, abs(q_s1 - raw_s1))
        cursor = q_s1

        # Pick distinct source scene span (prefer high interest for hook, monotonic order for body)
        chosen_span = {"scene_index": 0, "start_sec": 0.0, "end_sec": round(q_s1 - q_s0, 3)}
        if scene_pool:
            unused = [sc for i, sc in enumerate(scene_pool) if i not in used_scenes]
            candidates = unused if unused else scene_pool
            if idx == 0 and len(candidates) > 1:
                picked = max(candidates, key=lambda c: c["interest"])
            else:
                picked = candidates[0]
            pick_idx = scene_pool.index(picked)
            used_scenes.add(pick_idx)
            need_dur = max(0.2, q_s1 - q_s0)
            span_start = picked["start_sec"]
            span_end = min(picked["end_sec"], span_start + need_dur)
            chosen_span = {
                "scene_index": int(picked["scene_index"]),
                "start_sec": round(span_start, 3),
                "end_sec": round(span_end, 3),
            }

        aligned_beats.append(
            {
                "index": idx,
                "role": seg.role,
                "start_sec": q_s0,
                "end_sec": q_s1,
                "duration_sec": round(max(0.0, q_s1 - q_s0), 4),
                "voice_over": seg.voice_over,
                "on_screen_text": seg.on_screen_text,
                "source_scene": chosen_span,
            }
        )

    total_source = source_duration_sec or sum(sc["duration_sec"] for sc in scene_pool)
    loop_required = bool(total_source > 0 and total_dur > total_source + 0.5)
    distinct_scenes = len({b["source_scene"]["scene_index"] for b in aligned_beats})
    return {
        "fps": fps_val,
        "total_duration_sec": _snap(total_dur),
        "timing_source": timing_source,
        "max_frame_drift_sec": round(max_drift, 4),
        "loop_required": loop_required,
        "distinct_scene_count": distinct_scenes,
        "beats": aligned_beats,
    }
