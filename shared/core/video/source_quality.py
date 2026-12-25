"""C01: Local source media quality prober and multi-candidate selector.

Runs entirely locally with ffprobe + OpenCV + NumPy (zero external APIs).
Measures real technical & perceptual metrics before rendering so blurry,
corrupt, silent, letterboxed, or over-compressed inputs are caught early.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import cv2
import numpy as np

from shared.core.video.ffmpeg_utils import ffprobe_command


@dataclass
class SourceQualityReport:
    path: str
    exists: bool = False
    decode_ok: bool = False
    file_size_bytes: int = 0
    width: int = 0
    height: int = 0
    effective_width: int = 0
    effective_height: int = 0
    aspect_ratio: float = 0.0
    orientation: str = "unknown"  # "vertical" | "horizontal" | "square" | "unknown"
    fps: float = 0.0
    duration_sec: float = 0.0
    video_codec: str = ""
    bitrate_kbps: float = 0.0
    has_audio: bool = False
    audio_codec: str = ""
    audio_sample_rate: int = 0
    audio_channels: int = 0
    audio_duration_sec: float = 0.0
    audio_video_delta_sec: float = 0.0
    sharpness_laplacian: float = 0.0
    blockiness_score: float = 0.0
    noise_estimate: float = 0.0
    static_frame_ratio: float = 0.0
    letterbox_bars: dict[str, int] = field(
        default_factory=lambda: {"top": 0, "bottom": 0, "left": 0, "right": 0}
    )
    upscale_factor_full_916: float = 1.0
    upscale_factor_smart_crop: float = 1.0
    recommended_max_zoom: float = 1.0
    quality_score: int = 0
    decision: str = "REJECT"  # "PASS" | "WARN" | "REJECT"
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        out = float(val)
        return out if math.isfinite(out) else default
    except (TypeError, ValueError):
        return default


def _parse_fps(rate_str: str) -> float:
    raw = str(rate_str or "").strip()
    if not raw or raw == "0/0":
        return 0.0
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        num = _safe_float(num_s, 0.0)
        den = _safe_float(den_s, 0.0)
        return (num / den) if den > 0 else 0.0
    return _safe_float(raw, 0.0)


def _detect_letterbox_bars(gray_frames: list[np.ndarray]) -> dict[str, int]:
    """Detect persistent solid black/dark letterbox or pillarbox bars across sampled frames."""
    if not gray_frames:
        return {"top": 0, "bottom": 0, "left": 0, "right": 0}
    stack = np.stack([f.astype(np.float32) for f in gray_frames], axis=0)
    mean_img = np.mean(stack, axis=0)
    std_img = np.std(stack, axis=0)
    h, w = mean_img.shape

    row_mean = np.mean(mean_img, axis=1)
    row_std = np.std(mean_img, axis=1) + np.mean(std_img, axis=1)
    col_mean = np.mean(mean_img, axis=0)
    col_std = np.std(mean_img, axis=0) + np.mean(std_img, axis=0)

    def _scan_edge(means: np.ndarray, stds: np.ndarray, max_frac: float = 0.32) -> int:
        limit = int(len(means) * max_frac)
        count = 0
        for i in range(limit):
            if means[i] <= 18.0 and stds[i] <= 10.0:
                count += 1
            else:
                break
        return count

    top = _scan_edge(row_mean, row_std)
    bottom = _scan_edge(row_mean[::-1], row_std[::-1])
    left = _scan_edge(col_mean, col_std)
    right = _scan_edge(col_mean[::-1], col_std[::-1])

    # Ignore tiny 1-3px compression borders
    return {
        "top": top if top >= 6 else 0,
        "bottom": bottom if bottom >= 6 else 0,
        "left": left if left >= 6 else 0,
        "right": right if right >= 6 else 0,
    }


def _measure_blockiness_8x8(gray: np.ndarray) -> float:
    """Estimate H.264/MPEG 8x8 macroblock boundary discontinuity ratio (>=1.0, higher = blockier)."""
    h, w = gray.shape
    if h < 32 or w < 32:
        return 1.0
    g = gray.astype(np.float32)
    dx = np.abs(np.diff(g, axis=1))
    dy = np.abs(np.diff(g, axis=0))
    bx_idx = np.arange(7, dx.shape[1], 8)
    by_idx = np.arange(7, dy.shape[0], 8)
    if len(bx_idx) < 2 or len(by_idx) < 2:
        return 1.0
    bx_mask = np.zeros(dx.shape[1], dtype=bool)
    bx_mask[bx_idx] = True
    by_mask = np.zeros(dy.shape[0], dtype=bool)
    by_mask[by_idx] = True
    b_val = 0.5 * (float(np.mean(dx[:, bx_mask])) + float(np.mean(dy[by_mask, :])))
    i_val = 0.5 * (float(np.mean(dx[:, ~bx_mask])) + float(np.mean(dy[~by_mask, :])))
    return round(b_val / max(i_val, 1.0), 3)


def _measure_noise_sigma(gray: np.ndarray) -> float:
    """Immerkaer fast high-pass noise standard deviation estimate."""
    h, w = gray.shape
    if h < 16 or w < 16:
        return 0.0
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
    conv = cv2.filter2D(gray.astype(np.float32), -1, kernel)
    sigma = float(np.sum(np.abs(conv))) * math.sqrt(math.pi / 2.0) / (6.0 * (w - 2) * (h - 2))
    return round(sigma, 3)


def probe_source_quality(
    video_path: str,
    *,
    target_w: int = 1080,
    target_h: int = 1920,
    min_duration_sec: float = 1.5,
    max_upscale: float = 1.75,
    sample_count: int = 5,
    timeout: int = 25,
) -> SourceQualityReport:
    """Inspect a local video file with ffprobe + OpenCV and score its visual/technical health."""
    report = SourceQualityReport(path=str(video_path or ""))
    if not video_path or not os.path.isfile(video_path):
        report.issues.append("FILE_MISSING")
        return report

    report.exists = True
    report.file_size_bytes = os.path.getsize(video_path)
    if report.file_size_bytes < 8192:
        report.issues.append("FILE_TOO_SMALL")
        return report

    # 1. Probe container & streams via ffprobe
    try:
        proc = subprocess.run(
            ffprobe_command(
                "-v", "error",
                "-print_format", "json",
                "-show_format",
                "-show_streams",
                video_path,
            ),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            report.issues.append("FFPROBE_FAILED")
            return report
        meta = json.loads(proc.stdout)
    except Exception:
        report.issues.append("FFPROBE_ERROR")
        return report

    streams = meta.get("streams") if isinstance(meta.get("streams"), list) else []
    fmt = meta.get("format") if isinstance(meta.get("format"), dict) else {}
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream:
        report.issues.append("NO_VIDEO_STREAM")
        return report

    # Respect rotation metadata (common on phone / TikTok / Reels videos)
    raw_w = int(v_stream.get("width") or 0)
    raw_h = int(v_stream.get("height") or 0)
    rotation = 0
    tags = v_stream.get("tags") if isinstance(v_stream.get("tags"), dict) else {}
    if "rotate" in tags:
        rotation = int(_safe_float(tags.get("rotate"), 0.0))
    else:
        for sd in v_stream.get("side_data_list") or []:
            if isinstance(sd, dict) and "rotation" in sd:
                rotation = int(_safe_float(sd.get("rotation"), 0.0))
                break
    if abs(rotation) % 180 == 90:
        raw_w, raw_h = raw_h, raw_w

    report.width = raw_w
    report.height = raw_h
    report.video_codec = str(v_stream.get("codec_name") or "").lower()
    report.fps = round(_parse_fps(str(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "")), 3)
    fmt_dur = _safe_float(fmt.get("duration"), 0.0)
    v_dur = _safe_float(v_stream.get("duration"), 0.0)
    report.duration_sec = round(v_dur if v_dur > 0 else fmt_dur, 3)

    br = _safe_float(v_stream.get("bit_rate"), 0.0) or _safe_float(fmt.get("bit_rate"), 0.0)
    if br <= 0 and report.duration_sec > 0:
        br = (report.file_size_bytes * 8.0) / report.duration_sec
    report.bitrate_kbps = round(br / 1000.0, 1)

    if a_stream:
        report.has_audio = True
        report.audio_codec = str(a_stream.get("codec_name") or "").lower()
        report.audio_sample_rate = int(_safe_float(a_stream.get("sample_rate"), 0.0))
        report.audio_channels = int(_safe_float(a_stream.get("channels"), 0.0))
        report.audio_duration_sec = round(_safe_float(a_stream.get("duration"), fmt_dur), 3)
        if report.duration_sec > 0 and report.audio_duration_sec > 0:
            report.audio_video_delta_sec = round(abs(report.duration_sec - report.audio_duration_sec), 3)

    if report.width <= 0 or report.height <= 0:
        report.issues.append("INVALID_DIMENSIONS")
        return report

    report.aspect_ratio = round(report.width / float(report.height), 4)
    if report.aspect_ratio >= 1.15:
        report.orientation = "horizontal"
    elif report.aspect_ratio <= 0.85:
        report.orientation = "vertical"
    else:
        report.orientation = "square"

    if report.duration_sec < min_duration_sec:
        report.issues.append("DURATION_TOO_SHORT")

    # 2. Sample real frames via OpenCV to measure sharpness, blockiness, noise, bars & decode health
    gray_samples: list[np.ndarray] = []
    cap = cv2.VideoCapture(video_path)
    if cap.isOpened():
        try:
            dur_for_seek = max(0.5, report.duration_sec)
            fracs = np.linspace(0.08, 0.90, max(3, int(sample_count)))
            for frac in fracs:
                cap.set(cv2.CAP_PROP_POS_MSEC, float(dur_for_seek * frac * 1000.0))
                ok, frame = cap.read()
                if ok and frame is not None and frame.size > 0:
                    gray_samples.append(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        finally:
            cap.release()

    if len(gray_samples) < 2:
        report.issues.append("DECODE_FAILED")
        return report

    report.decode_ok = True
    bars = _detect_letterbox_bars(gray_samples)
    report.letterbox_bars = bars

    fh, fw = gray_samples[0].shape
    y0 = min(bars["top"], fh // 3)
    y1 = max(y0 + 16, fh - min(bars["bottom"], fh // 3))
    x0 = min(bars["left"], fw // 3)
    x1 = max(x0 + 16, fw - min(bars["right"], fw // 3))

    # Scale effective dims back to probed dimensions if rotated/scaled
    scale_w = report.width / float(max(1, fw))
    scale_h = report.height / float(max(1, fh))
    report.effective_width = max(1, int(round((x1 - x0) * scale_w)))
    report.effective_height = max(1, int(round((y1 - y0) * scale_h)))

    sharpness_vals: list[float] = []
    block_vals: list[float] = []
    noise_vals: list[float] = []
    mads: list[float] = []

    prev_small: np.ndarray | None = None
    for g in gray_samples:
        roi = g[y0:y1, x0:x1]
        # Measure sharpness on a standardized ~720px max-side ROI so resolution doesn't skew threshold
        rh, rw = roi.shape
        scale_roi = min(1.0, 720.0 / float(max(1, max(rh, rw))))
        roi_eval = (
            cv2.resize(roi, (max(32, int(rw * scale_roi)), max(32, int(rh * scale_roi))), interpolation=cv2.INTER_AREA)
            if scale_roi < 1.0
            else roi
        )
        sharpness_vals.append(float(cv2.Laplacian(roi_eval, cv2.CV_64F).var()))
        block_vals.append(_measure_blockiness_8x8(roi_eval))
        noise_vals.append(_measure_noise_sigma(roi_eval))

        small = cv2.resize(roi, (160, 160), interpolation=cv2.INTER_AREA).astype(np.float32)
        if prev_small is not None:
            mads.append(float(np.mean(np.abs(small - prev_small))))
        prev_small = small

    report.sharpness_laplacian = round(float(np.median(sharpness_vals)), 2)
    report.blockiness_score = round(float(np.median(block_vals)), 3)
    report.noise_estimate = round(float(np.median(noise_vals)), 3)
    static_pairs = sum(1 for m in mads if m < 2.2)
    report.static_frame_ratio = round(static_pairs / float(max(1, len(mads))), 3)

    # Upscale calculation for full 9:16 fill vs 9:16 smart crop
    eff_w = max(1, report.effective_width)
    eff_h = max(1, report.effective_height)
    report.upscale_factor_full_916 = round(
        max(target_w / float(eff_w), target_h / float(eff_h))
        if report.orientation == "vertical"
        else target_w / float(eff_w),
        3,
    )
    # Smart crop of a horizontal frame to 9:16 uses height = eff_h and crop_w = eff_h * 9/16
    crop_w_for_916 = min(float(eff_w), float(eff_h) * (target_w / float(target_h)))
    report.upscale_factor_smart_crop = round(
        max(target_w / max(1.0, crop_w_for_916), target_h / float(eff_h)),
        3,
    )
    # Safe zoom cap without visible pixelation
    report.recommended_max_zoom = round(
        max(1.0, min(max_upscale, (eff_w / float(target_w)) * max_upscale)),
        2,
    )

    # 3. Compute holistic 0..100 score and PASS / WARN / REJECT decision
    score = 100
    min_dim = min(report.effective_width, report.effective_height)
    if min_dim < 360:
        score -= 45
        report.issues.append("RESOLUTION_TOO_LOW")
    elif min_dim < 540:
        score -= 22
        report.issues.append("RESOLUTION_BELOW_HD")
    elif min_dim < 720:
        score -= 10
        report.issues.append("RESOLUTION_SUB_720P")

    if report.fps > 0 and report.fps < 15.0:
        score -= 15
        report.issues.append("LOW_FPS")
    if report.bitrate_kbps > 0 and report.bitrate_kbps < 450.0:
        score -= 15
        report.issues.append("LOW_BITRATE")
    if report.sharpness_laplacian < 35.0:
        score -= 25
        report.issues.append("BLURRY_SOURCE")
    elif report.sharpness_laplacian < 85.0:
        score -= 10
        report.issues.append("SOFT_SOURCE")
    if report.blockiness_score > 1.45:
        score -= 15
        report.issues.append("HEAVY_BLOCKINESS")
    if report.noise_estimate > 14.0:
        score -= 10
        report.issues.append("HIGH_NOISE")
    if report.audio_video_delta_sec > 2.5:
        score -= 15
        report.issues.append("AUDIO_VIDEO_DURATION_MISMATCH")
    if report.static_frame_ratio >= 0.85:
        score -= 8
        report.issues.append("MOSTLY_STATIC_SOURCE")

    report.quality_score = max(0, min(100, int(score)))
    hard_rejects = {"FILE_MISSING", "FILE_TOO_SMALL", "FFPROBE_FAILED", "FFPROBE_ERROR", "NO_VIDEO_STREAM", "INVALID_DIMENSIONS", "DECODE_FAILED", "DURATION_TOO_SHORT"}
    if any(code in hard_rejects for code in report.issues) or report.quality_score < 40:
        report.decision = "REJECT"
    elif report.quality_score < 70 or any(c in {"BLURRY_SOURCE", "RESOLUTION_TOO_LOW", "HEAVY_BLOCKINESS"} for c in report.issues):
        report.decision = "WARN"
    else:
        report.decision = "PASS"
    return report


def select_best_source_candidate(
    candidates: Sequence[Mapping[str, Any]],
    *,
    prefer_no_watermark: bool = True,
) -> dict[str, Any] | None:
    """Rank multiple stream/download candidates and choose the cleanest highest-quality source (C01)."""
    valid = [dict(c) for c in (candidates or ()) if isinstance(c, Mapping)]
    if not valid:
        return None

    def _rank_key(item: Mapping[str, Any]) -> tuple[int, int, int, float, float]:
        has_wm = bool(item.get("has_watermark") or item.get("watermark_detected"))
        wm_ok = 1 if (not prefer_no_watermark or not has_wm) else 0
        has_audio = 1 if item.get("has_audio", True) else 0
        w = int(_safe_float(item.get("width"), 0.0))
        h = int(_safe_float(item.get("height"), 0.0))
        pixels = w * h
        bitrate = _safe_float(item.get("bitrate_kbps") or item.get("tbr"), 0.0)
        q_score = _safe_float(item.get("quality_score"), 50.0)
        return (wm_ok, has_audio, pixels, bitrate, q_score)

    return max(valid, key=_rank_key)
