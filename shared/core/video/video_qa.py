"""Technical and editorial pre-upload quality gate for rendered videos."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

from shared.core.safe_zone import validate_ass_file, validate_element_box
from shared.core.ffmpeg_utils import ffmpeg_command, ffprobe_command


@dataclass(frozen=True)
class VideoQAResult:
    container_valid: bool
    video_codec: str
    resolution: str
    aspect_ratio: str
    pixel_format: str
    fps: float
    audio_codec: str
    audio_sample_rate: int
    audio_channels: int
    decode_ok: bool
    safe_zone_ok: bool
    black_frame_ok: bool
    freeze_frame_ok: bool
    silence_ok: bool
    loudness_ok: bool
    watermark_ok: bool
    passed: bool
    blocking_errors: tuple[str, ...]
    warnings: tuple[str, ...]
    duration: float = 0.0
    integrated_lufs: float | None = None
    max_black_seconds: float = 0.0
    max_freeze_seconds: float = 0.0
    max_silence_seconds: float = 0.0
    freeze_intervals: tuple[dict[str, float], ...] = ()
    intentional_static_video: bool = False
    watermark_details: dict[str, Any] | None = None
    raw_decision: str = "PASS"
    final_decision: str = "PASS"
    decision_reason: str = ""
    reviewer: str = "system"
    defect_timestamps: tuple[dict[str, Any], ...] = ()
    source_comparison: dict[str, Any] | None = None

    @property
    def error_code(self) -> str:
        return self.blocking_errors[0] if self.blocking_errors else ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _rate(value: Any) -> float:
    text = str(value or "0")
    try:
        if "/" in text:
            numerator, denominator = text.split("/", 1)
            return float(numerator) / float(denominator or 1)
        return float(text)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _max_metric(log: str, name: str) -> float:
    values = re.findall(rf"{re.escape(name)}\s*:\s*([0-9.]+)", log or "")
    return max((_float(value) for value in values), default=0.0)


def _integrated_loudness(log: str) -> float | None:
    values = re.findall(r"\bI:\s*(-?(?:inf|[0-9.]+))\s+LUFS", log or "", re.IGNORECASE)
    for value in reversed(values):
        if value.lower() != "-inf":
            return _float(value)
    return None


def _freeze_intervals(
    log: str,
    media_duration: float = 0.0,
) -> tuple[dict[str, float], ...]:
    """Extract ordered freezedetect intervals from FFmpeg output."""
    tokens = list(
        re.finditer(
            r"freeze_(start|end|duration)\s*:\s*([0-9.]+)",
            log or "",
        )
    )
    intervals: list[dict[str, float]] = []
    current: dict[str, float] | None = None
    for token in tokens:
        kind = token.group(1)
        value = _float(token.group(2))
        if kind == "start":
            if current:
                intervals.append(current)
            current = {"start_sec": value}
            continue
        if current is None:
            current = {}
        if kind == "end":
            current["end_sec"] = value
        else:
            current["duration_sec"] = value
        if "end_sec" in current and "start_sec" in current:
            current.setdefault(
                "duration_sec",
                max(0.0, current["end_sec"] - current["start_sec"]),
            )
            intervals.append(current)
            current = None
    if current and "start_sec" in current and media_duration > current["start_sec"]:
        current["end_sec"] = media_duration
        current.setdefault(
            "duration_sec",
            max(0.0, media_duration - current["start_sec"]),
        )
    if current:
        intervals.append(current)
    return tuple(intervals)


def evaluate_video_qa(
    probe: Mapping[str, Any],
    *,
    analysis_log: str = "",
    decode_ok: bool = True,
    subtitle_ass_path: str = "",
    text_boxes: Mapping[str, Mapping[str, Any]] | None = None,
    watermark_detected: bool = False,
    watermark_details: Mapping[str, Any] | None = None,
    intentional_static_video: bool = False,
) -> VideoQAResult:
    streams = probe.get("streams", []) if isinstance(probe, Mapping) else []
    video = next((item for item in streams if item.get("codec_type") == "video"), {})
    audio = next((item for item in streams if item.get("codec_type") == "audio"), {})
    media_format = probe.get("format", {}) if isinstance(probe, Mapping) else {}

    format_name = str(media_format.get("format_name", "")).lower()
    duration = _float(media_format.get("duration"))
    size = int(_float(media_format.get("size")))
    width = int(_float(video.get("width")))
    height = int(_float(video.get("height")))
    fps = _rate(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    video_codec = str(video.get("codec_name", "")).lower()
    pixel_format = str(video.get("pix_fmt", "")).lower()
    audio_codec = str(audio.get("codec_name", "")).lower()
    sample_rate = int(_float(audio.get("sample_rate")))
    channels = int(_float(audio.get("channels")))

    blocking: list[str] = []
    warnings: list[str] = []
    container_valid = bool(("mp4" in format_name or "mov" in format_name) and duration > 0 and size > 1024)
    if not container_valid:
        blocking.append("CONTAINER_INVALID")
    if video_codec != "h264":
        blocking.append("VIDEO_CODEC_INVALID")
    if (width, height) != (1080, 1920):
        blocking.append("VIDEO_RESOLUTION_INVALID")
    if width <= 0 or height <= 0 or abs((width / max(height, 1)) - (9 / 16)) > 0.005:
        blocking.append("VIDEO_ASPECT_RATIO_INVALID")
    if pixel_format != "yuv420p":
        blocking.append("VIDEO_PIXEL_FORMAT_INVALID")
    if abs(fps - 30.0) > 0.05:
        blocking.append("VIDEO_FPS_INVALID")
    if not audio:
        blocking.append("AUDIO_MISSING")
    else:
        if audio_codec != "aac":
            blocking.append("AUDIO_CODEC_INVALID")
        if sample_rate != 48000:
            blocking.append("AUDIO_SAMPLE_RATE_INVALID")
        if channels != 2:
            blocking.append("AUDIO_CHANNELS_INVALID")
    if not decode_ok:
        blocking.append("FFMPEG_DECODE_FAILED")

    safe_errors: list[str] = []
    safe_warnings: list[str] = []
    if subtitle_ass_path:
        sync = verify_audio_subtitle_sync(duration, subtitle_ass_path)
        if not sync["sync_ok"]:
            blocking.append("SUBTITLE_TIMING_INVALID")
            warnings.extend(sync["issues"])
        subtitle_result = validate_ass_file(subtitle_ass_path)
        safe_errors.extend(subtitle_result.errors)
        safe_warnings.extend(subtitle_result.warnings)
    for kind, box in (text_boxes or {}).items():
        result = validate_element_box(kind, box)
        safe_errors.extend(result.errors)
        safe_warnings.extend(result.warnings)
    safe_zone_ok = not safe_errors
    if not safe_zone_ok:
        blocking.append("SAFE_ZONE_FAILED")
        warnings.extend(safe_errors)
    warnings.extend(safe_warnings)

    max_black = _max_metric(analysis_log, "black_duration")
    freeze_intervals = _freeze_intervals(analysis_log, duration)
    max_freeze = max(
        _max_metric(analysis_log, "freeze_duration"),
        max(
            (_float(item.get("duration_sec")) for item in freeze_intervals),
            default=0.0,
        ),
    )
    max_silence = _max_metric(analysis_log, "silence_duration")
    integrated_lufs = _integrated_loudness(analysis_log)
    black_frame_ok = max_black < 1.0
    freeze_frame_ok = max_freeze < 8.0
    silence_limit = max(3.0, min(8.0, duration * 0.35))
    silence_ok = max_silence < silence_limit
    loudness_ok = integrated_lufs is not None and -32.0 <= integrated_lufs <= -5.0

    if not black_frame_ok:
        blocking.append("BLACK_FRAME_DETECTED")
    if not freeze_frame_ok and intentional_static_video:
        warnings.append("INTENTIONAL_STATIC_VIDEO")
        freeze_frame_ok = True
    elif not freeze_frame_ok:
        blocking.append("FREEZE_FRAME_DETECTED")
    elif max_freeze >= 3.0:
        warnings.append("FREEZE_FRAME_WARNING")
    if not silence_ok:
        blocking.append("LONG_SILENCE_DETECTED")
    elif max_silence >= 2.0:
        warnings.append("SILENCE_WARNING")
    if integrated_lufs is None:
        blocking.append("LOUDNESS_UNMEASURABLE")
    elif not loudness_ok:
        blocking.append("LOUDNESS_OUT_OF_RANGE")
    elif not -18.0 <= integrated_lufs <= -10.0:
        warnings.append("LOUDNESS_WARNING")

    watermark_ok = not bool(watermark_detected)
    if not watermark_ok:
        blocking.append("WATERMARK_DETECTED")
    elif watermark_details and watermark_details.get("legacy_static_overlap"):
        # Static pixels can remain after delogo because the repaired patch is
        # itself static. Keep the evidence, but do not mislabel it as a logo.
        warnings.append("WATERMARK_STATIC_OVERLAP_UNCERTAIN")

    blocking = list(dict.fromkeys(blocking))
    warnings = list(dict.fromkeys(warnings))

    defect_timestamps: list[dict[str, Any]] = []
    for iv in freeze_intervals:
        if _float(iv.get("duration_sec")) >= 3.0:
            defect_timestamps.append({
                "code": "FREEZE_FRAME_DETECTED" if _float(iv.get("duration_sec")) >= 8.0 else "FREEZE_FRAME_WARNING",
                "start_sec": round(_float(iv.get("start_sec")), 3),
                "end_sec": round(_float(iv.get("end_sec")), 3),
                "duration_sec": round(_float(iv.get("duration_sec")), 3),
            })
    if not watermark_ok:
        defect_timestamps.append({
            "code": "WATERMARK_DETECTED",
            "start_sec": 0.0,
            "end_sec": round(duration, 3),
            "details": dict(watermark_details or {}),
        })

    hard_reject_codes = {
        "CONTAINER_INVALID", "VIDEO_CODEC_INVALID", "VIDEO_RESOLUTION_INVALID",
        "VIDEO_ASPECT_RATIO_INVALID", "VIDEO_PIXEL_FORMAT_INVALID", "VIDEO_FPS_INVALID",
        "AUDIO_MISSING", "AUDIO_CODEC_INVALID", "AUDIO_SAMPLE_RATE_INVALID",
        "AUDIO_CHANNELS_INVALID", "FFMPEG_DECODE_FAILED", "BLACK_FRAME_DETECTED",
        "SAFE_ZONE_FAILED",
    }
    if not blocking:
        raw_decision = "PASS"
        decision_reason = "all_qa_checks_passed"
    elif any(code in hard_reject_codes for code in blocking):
        raw_decision = "REJECT"
        decision_reason = "hard_technical_defect: " + ", ".join(blocking)
    elif set(blocking) <= {"WATERMARK_DETECTED", "FREEZE_FRAME_DETECTED"}:
        raw_decision = "REVIEW"
        decision_reason = "visual_defect_requires_review: " + ", ".join(blocking)
    else:
        raw_decision = "REJECT"
        decision_reason = "blocking_qa_error: " + ", ".join(blocking)

    return VideoQAResult(
        container_valid=container_valid,
        video_codec=video_codec,
        resolution=f"{width}x{height}",
        aspect_ratio="9:16" if width and height and abs((width / height) - (9 / 16)) <= 0.005 else "invalid",
        pixel_format=pixel_format,
        fps=round(fps, 3),
        audio_codec=audio_codec,
        audio_sample_rate=sample_rate,
        audio_channels=channels,
        decode_ok=decode_ok,
        safe_zone_ok=safe_zone_ok,
        black_frame_ok=black_frame_ok,
        freeze_frame_ok=freeze_frame_ok,
        silence_ok=silence_ok,
        loudness_ok=loudness_ok,
        watermark_ok=watermark_ok,
        passed=not blocking,
        blocking_errors=tuple(blocking),
        warnings=tuple(warnings),
        duration=round(duration, 3),
        integrated_lufs=integrated_lufs,
        max_black_seconds=round(max_black, 3),
        max_freeze_seconds=round(max_freeze, 3),
        max_silence_seconds=round(max_silence, 3),
        freeze_intervals=freeze_intervals,
        intentional_static_video=bool(intentional_static_video),
        watermark_details=dict(watermark_details or {}),
        raw_decision=raw_decision,
        final_decision=raw_decision,
        decision_reason=decision_reason,
        reviewer="system",
        defect_timestamps=tuple(defect_timestamps),
        source_comparison=None,
    )


def compare_source_vs_output_freeze(
    source_path: str,
    output_path: str,
    freeze_intervals: Sequence[Mapping[str, Any]] | tuple[dict[str, float], ...],
    *,
    static_mad_threshold: float = 2.0,
) -> dict[str, Any]:
    """Compare source and rendered frames across flagged freeze intervals (A04)."""
    if not source_path or not os.path.isfile(source_path) or not freeze_intervals:
        return {"checked": False, "source_also_static": False, "intervals": []}
    try:
        import cv2
        import numpy as np
    except Exception:
        return {"checked": False, "source_also_static": False, "intervals": []}

    def _mean_mad(path: str, start_s: float, end_s: float) -> float | None:
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return None
        try:
            dur_s = max(0.2, end_s - start_s)
            times = [start_s + dur_s * f for f in (0.15, 0.5, 0.85)]
            frames = []
            for t in times:
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t * 1000.0))
                ok, frame = cap.read()
                if ok and frame is not None:
                    gray = cv2.cvtColor(cv2.resize(frame, (160, 160)), cv2.COLOR_BGR2GRAY)
                    frames.append(gray.astype(np.float32))
            if len(frames) < 2:
                return None
            diffs = [float(np.mean(np.abs(frames[i] - frames[i - 1]))) for i in range(1, len(frames))]
            return round(sum(diffs) / len(diffs), 3)
        finally:
            cap.release()

    checked_rows: list[dict[str, Any]] = []
    all_source_static = True
    for iv in freeze_intervals:
        if isinstance(iv, Mapping):
            s0 = _float(iv.get("start_sec"))
            dur = _float(iv.get("duration_sec"))
            s1 = _float(iv.get("end_sec"), s0 + dur)
            if dur <= 0.0 and s1 > s0:
                dur = s1 - s0
        elif isinstance(iv, (tuple, list)) and len(iv) >= 2:
            s0 = _float(iv[0])
            s1 = _float(iv[1])
            dur = max(0.0, s1 - s0)
        else:
            continue
        if dur < 3.0:
            continue
        src_mad = _mean_mad(source_path, s0, s1)
        out_mad = _mean_mad(output_path, s0, s1) if output_path and os.path.isfile(output_path) else None
        src_static = src_mad is not None and src_mad <= static_mad_threshold
        if not src_static:
            all_source_static = False
        checked_rows.append({
            "start_sec": round(s0, 3),
            "end_sec": round(s1, 3),
            "source_mad": src_mad,
            "output_mad": out_mad,
            "source_also_static": src_static,
        })
    verified = bool(checked_rows) and all_source_static
    return {
        "checked": bool(checked_rows),
        "source_also_static": verified,
        "source_static_verified": verified,
        "intervals": checked_rows,
    }


def upload_verdict(result: Any, declared: str = "") -> str:
    """Check the resolved verdict without reinterpreting source-specific exemptions."""
    explicit = str(declared or "").strip().upper()
    if result is None:
        return "REJECT" if explicit == "REJECT" else "REVIEW"
    get = result.get if isinstance(result, Mapping) else lambda k, default=None: getattr(result, k, default)
    verdict = str(get("final_decision", "") or "").strip().upper()
    passed = get("passed")
    if explicit and verdict != explicit:
        return "REVIEW"
    if verdict == "REJECT" and passed is not True:
        return "REJECT"
    if verdict != "PASS" or passed is not True or get("blocking_errors"):
        return "REVIEW"
    return "PASS"


def resolve_qa_upload_decision(
    qa_result: VideoQAResult,
    *,
    preserve_original_audio: bool = False,
    source_comparison: Mapping[str, Any] | None = None,
    reviewer: str = "system",
) -> VideoQAResult:
    """Separate raw VideoQA outcome from upload gate decision (PASS / REVIEW / REJECT)."""
    blocking = list(getattr(qa_result, "blocking_errors", ()) or ())
    warnings = list(getattr(qa_result, "warnings", ()) or ())
    src_cmp = (
        dict(source_comparison)
        if isinstance(source_comparison, Mapping)
        else getattr(qa_result, "source_comparison", None)
    )
    src_static_verified = bool(
        isinstance(src_cmp, Mapping)
        and (src_cmp.get("source_also_static") or src_cmp.get("source_static_verified"))
    )

    hard_reject_codes = {
        "CONTAINER_INVALID", "VIDEO_CODEC_INVALID", "VIDEO_RESOLUTION_INVALID",
        "VIDEO_ASPECT_RATIO_INVALID", "VIDEO_PIXEL_FORMAT_INVALID", "VIDEO_FPS_INVALID",
        "AUDIO_MISSING", "AUDIO_CODEC_INVALID", "AUDIO_SAMPLE_RATE_INVALID",
        "AUDIO_CHANNELS_INVALID", "FFMPEG_DECODE_FAILED", "BLACK_FRAME_DETECTED",
        "SAFE_ZONE_FAILED",
    }
    audio_orig_ok_codes = {"LONG_SILENCE_DETECTED", "LOUDNESS_OUT_OF_RANGE", "LOUDNESS_UNMEASURABLE"}

    remaining_reject: list[str] = []
    review_codes: list[str] = []
    for code in blocking:
        if code in hard_reject_codes:
            remaining_reject.append(code)
        elif code == "WATERMARK_DETECTED":
            review_codes.append(code)
        elif code == "FREEZE_FRAME_DETECTED":
            if src_static_verified or qa_result.intentional_static_video:
                warnings.append("SOURCE_CONFIRMED_STATIC_SHOT")
            elif isinstance(src_cmp, Mapping) and src_cmp.get("checked") and not src_static_verified:
                remaining_reject.append("RENDER_FREEZE_INTRODUCED")
            else:
                review_codes.append(code)
        elif code in audio_orig_ok_codes and preserve_original_audio:
            warnings.append(f"ORIGINAL_AUDIO_NOTE:{code}")
        else:
            remaining_reject.append(code)

    if not blocking and (getattr(qa_result, "passed", None) is not True
                         or getattr(qa_result, "final_decision", "PASS") != "PASS"):
        review_codes.append("INCONSISTENT_QA")
    if remaining_reject:
        final_decision = "REJECT"
        reason = "Chặn upload do lỗi QA nghiêm trọng: " + ", ".join(remaining_reject)
    elif review_codes:
        final_decision = "REVIEW"
        reason = "Chuyển hàng chờ duyệt QA trước khi upload: " + ", ".join(review_codes)
    else:
        final_decision = "PASS"
        reason = "Đạt chuẩn QA để upload."

    if not isinstance(qa_result, VideoQAResult):
        try:
            qa_result.final_decision = final_decision
            qa_result.decision_reason = reason
            qa_result.reviewer = reviewer
            qa_result.source_comparison = src_cmp
            if final_decision == "PASS":
                qa_result.passed = True
        except Exception:
            pass
        return qa_result

    return VideoQAResult(
        container_valid=qa_result.container_valid,
        video_codec=qa_result.video_codec,
        resolution=qa_result.resolution,
        aspect_ratio=qa_result.aspect_ratio,
        pixel_format=qa_result.pixel_format,
        fps=qa_result.fps,
        audio_codec=qa_result.audio_codec,
        audio_sample_rate=qa_result.audio_sample_rate,
        audio_channels=qa_result.audio_channels,
        decode_ok=qa_result.decode_ok,
        safe_zone_ok=qa_result.safe_zone_ok,
        black_frame_ok=qa_result.black_frame_ok,
        freeze_frame_ok=qa_result.freeze_frame_ok,
        silence_ok=qa_result.silence_ok,
        loudness_ok=qa_result.loudness_ok,
        watermark_ok=qa_result.watermark_ok,
        passed=final_decision == "PASS",
        blocking_errors=() if final_decision == "PASS" else qa_result.blocking_errors,
        warnings=tuple(dict.fromkeys(warnings)),
        duration=qa_result.duration,
        integrated_lufs=qa_result.integrated_lufs,
        max_black_seconds=qa_result.max_black_seconds,
        max_freeze_seconds=qa_result.max_freeze_seconds,
        max_silence_seconds=qa_result.max_silence_seconds,
        freeze_intervals=qa_result.freeze_intervals,
        intentional_static_video=qa_result.intentional_static_video,
        watermark_details=qa_result.watermark_details,
        raw_decision=qa_result.raw_decision,
        final_decision=final_decision,
        decision_reason=reason,
        reviewer=reviewer,
        defect_timestamps=qa_result.defect_timestamps,
        source_comparison=src_cmp,
    )


def verify_audio_subtitle_sync(
    video_duration_sec: float,
    subtitle_ass_path: str,
    *,
    max_tail_overshoot_sec: float = 0.35,
) -> dict[str, Any]:
    """C03: Validate ASS subtitle dialogue timestamps against video/audio duration."""
    if not subtitle_ass_path or not os.path.isfile(subtitle_ass_path):
        return {
            "checked": False,
            "sync_ok": True,
            "dialogue_count": 0,
            "issues": [],
            "max_end_sec": 0.0,
        }

    def _parse_ass_ts(ts: str) -> float:
        parts = str(ts or "").strip().split(":")
        if len(parts) != 3:
            return -1.0
        try:
            return int(parts[0]) * 3600.0 + int(parts[1]) * 60.0 + float(parts[2])
        except ValueError:
            return -1.0

    issues: list[str] = []
    intervals: list[tuple[float, float]] = []
    try:
        with open(subtitle_ass_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.startswith("Dialogue:"):
                    continue
                cols = line.split(",", 9)
                if len(cols) < 3:
                    continue
                s0 = _parse_ass_ts(cols[1])
                s1 = _parse_ass_ts(cols[2])
                if s0 < 0 or s1 <= s0:
                    issues.append(f"INVALID_INTERVAL:{cols[1]}->{cols[2]}")
                    continue
                intervals.append((s0, s1))
    except OSError:
        return {"checked": False, "sync_ok": False, "dialogue_count": 0, "issues": ["ASS_READ_ERROR"], "max_end_sec": 0.0}

    intervals.sort(key=lambda x: x[0])
    overlaps = 0
    for i in range(1, len(intervals)):
        if intervals[i][0] < intervals[i - 1][1] - 0.001:
            overlaps += 1
    if overlaps:
        issues.append(f"SUBTITLE_OVERLAP_COUNT:{overlaps}")

    max_end = max((e for _, e in intervals), default=0.0)
    if video_duration_sec > 0 and max_end > (video_duration_sec + max_tail_overshoot_sec):
        issues.append(f"SUBTITLE_EXCEEDS_DURATION:{max_end:.2f}s>{video_duration_sec:.2f}s")

    return {
        "checked": True,
        "sync_ok": len(issues) == 0,
        "dialogue_count": len(intervals),
        "overlap_count": overlaps,
        "max_end_sec": round(max_end, 3),
        "issues": issues,
    }


def run_video_qa(
    video_path: str,
    *,
    subtitle_ass_path: str = "",
    text_boxes: Mapping[str, Mapping[str, Any]] | None = None,
    watermark_detected: bool = False,
    watermark_details: Mapping[str, Any] | None = None,
    intentional_static_video: bool = False,
    source_video_path: str = "",
    timeout: int = 300,
) -> VideoQAResult:
    if not video_path or not os.path.exists(video_path):
        return evaluate_video_qa({}, analysis_log="", decode_ok=False)
    probe_cmd = ffprobe_command(
        "-v", "error",
        "-show_entries",
        "format=format_name,duration,size:stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,sample_rate,channels",
        "-of", "json", video_path,
    )
    try:
        probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=30)
        probe = json.loads(probe_result.stdout) if probe_result.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        probe = {}

    analysis_cmd = [
        *ffmpeg_command("-hide_banner", "-nostats", "-v", "info", "-i", video_path),
        "-vf", "blackdetect=d=1.0:pix_th=0.10:pic_th=0.98,freezedetect=n=-50dB:d=2.0",
        "-af", "silencedetect=n=-45dB:d=2.0,ebur128=peak=true",
        "-f", "null", "-",
    ]
    try:
        analysis = subprocess.run(analysis_cmd, capture_output=True, text=True, timeout=timeout)
        analysis_log = f"{analysis.stdout}\n{analysis.stderr}"
        decode_ok = analysis.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as exc:
        analysis_log = str(exc)
        decode_ok = False
    qa = evaluate_video_qa(
        probe,
        analysis_log=analysis_log,
        decode_ok=decode_ok,
        subtitle_ass_path=subtitle_ass_path,
        text_boxes=text_boxes,
        watermark_detected=watermark_detected,
        watermark_details=watermark_details,
        intentional_static_video=intentional_static_video,
    )
    if source_video_path and qa.freeze_intervals and not qa.freeze_frame_ok:
        src_cmp = compare_source_vs_output_freeze(source_video_path, video_path, qa.freeze_intervals)
        return resolve_qa_upload_decision(qa, source_comparison=src_cmp)
    return qa
