"""OpenCV-based Competitor Frame Detector (Zero-Shot, Logo-Immune).

Detects exact start/end timestamps of large competitor graphic frames/overlays
(e.g., news intro overlays, top/bottom full-width banners, outro frames) without
hardcoding any specific channel color or template, while ignoring small persistent
corner logos/watermarks.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from shared.core.ffmpeg_utils import ffmpeg_command


_FRAME_DETECT_CACHE: dict[tuple[str, int, int, float], "FrameDetectionResult"] = {}
_FRAME_DETECT_CACHE_MAX = 64


@dataclass
class FrameDetectionResult:
    has_frame: bool = False
    intro_frame_end_sec: float | None = None
    intervals: list[tuple[float, float]] = field(default_factory=list)
    coverage_ratio: float = 0.0
    full_frame_mode: bool = False
    duration_sec: float = 0.0
    anchor_bands: list[int] = field(default_factory=list)
    confidence: float = 0.0
    frame_mode: str = "none"  # "none" | "intro_only" | "full_duration" | "intermittent_or_outro"
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "has_frame": self.has_frame,
            "intro_frame_end_sec": self.intro_frame_end_sec,
            "intervals": [[round(s, 2), round(e, 2)] for s, e in self.intervals],
            "coverage_ratio": round(self.coverage_ratio, 3),
            "full_frame_mode": self.full_frame_mode,
            "duration_sec": round(self.duration_sec, 2),
            "anchor_bands": self.anchor_bands,
            "confidence": round(self.confidence, 3),
            "frame_mode": self.frame_mode,
            "reason": self.reason,
        }


def _hsv_hist(region_bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(region_bgr, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [18, 8], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _band_slice(h: int, band_idx: int, num_bands: int = 20) -> tuple[int, int]:
    y0 = int(round(band_idx * h / num_bands))
    y1 = int(round((band_idx + 1) * h / num_bands))
    return y0, max(y0 + 1, y1)


def _find_contiguous_runs(indices: list[int], min_len: int = 3) -> list[list[int]]:
    if not indices:
        return []
    sorted_idx = sorted(set(indices))
    runs: list[list[int]] = []
    cur = [sorted_idx[0]]
    for x in sorted_idx[1:]:
        if x == cur[-1] + 1:
            cur.append(x)
        else:
            if len(cur) >= min_len:
                runs.append(cur)
            cur = [x]
    if len(cur) >= min_len:
        runs.append(cur)
    return runs


def _smooth_boolean_timeline(
    flags: list[bool],
    times: list[float],
    duration: float,
    min_segment_sec: float = 0.75,
    merge_gap_sec: float = 0.55,
) -> list[tuple[float, float]]:
    """Convert boolean timeline into clean merged (start, end) intervals."""
    if not flags or not times:
        return []
    step = (times[1] - times[0]) if len(times) > 1 else 0.25
    raw_intervals: list[tuple[float, float]] = []
    in_seg = False
    seg_start = 0.0
    for i, val in enumerate(flags):
        t = times[i]
        if val and not in_seg:
            seg_start = t
            in_seg = True
        elif not val and in_seg:
            raw_intervals.append((seg_start, t))
            in_seg = False
    if in_seg:
        raw_intervals.append((seg_start, min(duration, times[-1] + step)))

    if not raw_intervals:
        return []

    # Merge tiny gaps
    merged: list[tuple[float, float]] = [raw_intervals[0]]
    for s, e in raw_intervals[1:]:
        ps, pe = merged[-1]
        if s - pe <= merge_gap_sec:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))

    # Filter out short noise blips
    cleaned = [(s, e) for s, e in merged if (e - s) >= min_segment_sec]
    return cleaned


def _sample_frames_via_ffmpeg(
    video_path: str,
    *,
    sample_fps: float = 4.0,
    target_w: int = 180,
    target_h: int = 320,
) -> tuple[list[np.ndarray], list[float]]:
    """Sample progressive BGR frames with the system FFmpeg.

    ``bwdif`` is intentional even for streams declared progressive.  Some news
    providers publish H.264 streams whose container says progressive while a
    subset of decoded frames is flagged interlaced.  OpenCV's bundled swscale
    rejects that transition when converting directly to BGR and can return a
    partial, misleading sample.  Deinterlacing here normalizes both cases.
    """
    fps_val = max(1.0, float(sample_fps))
    filters = (
        (
            "bwdif=mode=send_frame:parity=auto:deint=all,"
            f"fps={fps_val:.3f},scale={target_w}:{target_h},format=bgr24"
        ),
        f"fps={fps_val:.3f},scale={target_w}:{target_h},format=bgr24",
    )
    proc = None
    for video_filter in filters:
        cmd = ffmpeg_command(
            "-v",
            "error",
            "-i",
            video_path,
            "-an",
            "-sn",
            "-dn",
            "-vf",
            video_filter,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "pipe:1",
        )
        try:
            candidate = subprocess.run(cmd, capture_output=True, timeout=60)
        except Exception:
            continue
        if candidate.returncode == 0 and candidate.stdout:
            proc = candidate
            break
    if proc is None:
        return [], []

    frame_bytes = target_w * target_h * 3
    n_frames = len(proc.stdout) // frame_bytes
    if n_frames <= 0:
        return [], []
    raw = np.frombuffer(proc.stdout[: n_frames * frame_bytes], dtype=np.uint8)
    arr = raw.reshape((n_frames, target_h, target_w, 3))
    frames_bgr = [arr[i].copy() for i in range(n_frames)]
    times = [i / fps_val for i in range(n_frames)]
    return frames_bgr, times


def detect_competitor_frame_timeline(
    video_path: str,
    *,
    sample_fps: float = 4.0,
    num_bands: int = 20,
    target_w: int = 180,
    target_h: int = 320,
) -> FrameDetectionResult:
    """Scan a video with OpenCV to locate large competitor frame intervals.

    Logo-immune design:
    - Evaluates full-width horizontal bands (100% width, 5% height each).
    - Small corner logos occupy <35% width and <8% height, so they are ignored.
    - Requires >=3 contiguous full-width bands (>=15% of frame height) in the
      top or bottom region that are either:
        (a) temporally static across the intro while the frame itself is active, OR
        (b) strongly saturated/flat graphic overlay bands.
    - Tracks those exact anchor bands through the entire video via HSV histogram
      correlation + L1 structural similarity to pinpoint exact disappearance/reappearance.
    """
    if not video_path or not os.path.exists(video_path):
        return FrameDetectionResult(reason="Video path không tồn tại")

    # C02: Memoize by (abspath, mtime_ns, file_size, sample_fps) to eliminate duplicate scans per job
    cache_key: tuple[str, int, int, float] | None = None
    try:
        st = os.stat(video_path)
        cache_key = (os.path.abspath(video_path), int(st.st_mtime_ns), int(st.st_size), float(sample_fps))
        cached_res = _FRAME_DETECT_CACHE.get(cache_key)
        if cached_res is not None:
            return cached_res
    except OSError:
        cache_key = None

    def _cache_and_return(res: FrameDetectionResult) -> FrameDetectionResult:
        if cache_key is not None:
            if len(_FRAME_DETECT_CACHE) >= _FRAME_DETECT_CACHE_MAX:
                _FRAME_DETECT_CACHE.clear()
            _FRAME_DETECT_CACHE[cache_key] = res
        return res

    step_sec = 1.0 / max(1.0, sample_fps)
    frames_bgr, times = _sample_frames_via_ffmpeg(
        video_path,
        sample_fps=sample_fps,
        target_w=target_w,
        target_h=target_h,
    )
    duration = times[-1] + step_sec if times else 0.0

    # Last-resort compatibility path for environments without a usable FFmpeg
    # executable.  It is deliberately not the primary decoder because OpenCV's
    # bundled swscale can reject mixed interlaced/progressive frame flags.
    if len(frames_bgr) < 4:
        frames_bgr = []
        times = []
        cap = cv2.VideoCapture(video_path)
        if cap.isOpened():
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            step_frames = max(1, int(round(fps * step_sec)))
            frame_idx = 0
            try:
                while True:
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        break
                    if frame_idx % step_frames == 0:
                        frames_bgr.append(
                            cv2.resize(
                                frame,
                                (target_w, target_h),
                                interpolation=cv2.INTER_AREA,
                            )
                        )
                        times.append(frame_idx / fps)
                    frame_idx += 1
                if total_frames > 0:
                    duration = total_frames / fps
                elif times:
                    duration = times[-1] + step_sec
            finally:
                cap.release()

    if len(frames_bgr) < 4:
        return _cache_and_return(FrameDetectionResult(duration_sec=duration, reason="Video quá ngắn để phân tích frame"))

    # C02 frozen/slideshow guard: if the center video itself barely moves across the entire timeline,
    # static top/bottom bands are just still-photo footage, NOT a competitor overlay frame!
    center_y0, center_y1 = _band_slice(target_h, 7, num_bands)[0], _band_slice(target_h, 12, num_bands)[1]
    center_diffs = [
        float(np.mean(np.abs(frames_bgr[i][center_y0:center_y1].astype(np.float32) - frames_bgr[i - 1][center_y0:center_y1].astype(np.float32))))
        for i in range(1, len(frames_bgr))
    ]
    if center_diffs and float(np.percentile(center_diffs, 85)) < 1.2:
        return _cache_and_return(
            FrameDetectionResult(
                has_frame=False,
                duration_sec=duration,
                confidence=0.6,
                frame_mode="none",
                reason="Video dạng tĩnh/ảnh đứng xuyên suốt — không gán nhầm làm frame đối thủ",
            )
        )

    # C02 multi-window anchor discovery: scan intro + mid + outro windows so mid/outro frames are also detected
    inspect_bands = list(range(0, 8)) + list(range(10, num_bands))
    n_f = len(frames_bgr)
    intro_end_idx = min(n_f - 1, max(3, int(round(min(2.0, duration * 0.35) / step_sec))))
    mid_start = max(1, int(n_f * 0.40))
    mid_end = min(n_f - 1, max(mid_start + 3, int(n_f * 0.60)))
    outro_start = max(1, n_f - max(4, int(round(min(2.5, duration * 0.25) / step_sec))))
    candidate_windows: list[tuple[str, int, int]] = [
        ("intro", 1 if n_f > 2 else 0, intro_end_idx),
    ]
    if n_f >= 12:
        candidate_windows.append(("mid", mid_start, mid_end))
        candidate_windows.append(("outro", outro_start, n_f - 1))

    selected_bands: list[int] = []
    band_scores: dict[int, float] = {}
    anchor_frame = frames_bgr[min(n_f - 1, max(1, int(round(0.5 / step_sec))))]

    for _win_name, w_start, w_end in candidate_windows:
        win_frames = frames_bgr[w_start : w_end + 1]
        if len(win_frames) < 2:
            continue
        win_anchor = win_frames[min(len(win_frames) - 1, max(0, len(win_frames) // 3))]
        win_candidates: list[int] = []
        win_scores: dict[int, float] = {}
        for b in inspect_bands:
            y0, y1 = _band_slice(target_h, b, num_bands)
            diffs = [
                np.mean(np.abs(win_frames[i][y0:y1].astype(np.float32) - win_frames[i - 1][y0:y1].astype(np.float32)), axis=2)
                for i in range(1, len(win_frames))
            ]
            mean_diff_map = np.mean(diffs, axis=0) if diffs else np.zeros((y1 - y0, target_w), dtype=np.float32)
            static_ratio = float(np.mean(mean_diff_map < 9.0))

            patch = win_anchor[y0:y1]
            hsv_patch = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            sat_mean = float(np.mean(hsv_patch[:, :, 1]))
            val_mean = float(np.mean(hsv_patch[:, :, 2]))
            gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
            gx = np.abs(np.diff(gray.astype(np.float32), axis=1))
            flat_ratio = float(np.mean(gx < 6.0))

            is_graphic_band = (static_ratio >= 0.72 and flat_ratio >= 0.55) or (static_ratio >= 0.84 and flat_ratio >= 0.40)
            if not is_graphic_band and b >= 12 and sat_mean >= 95.0 and flat_ratio >= 0.58 and static_ratio >= 0.42:
                is_graphic_band = True
            if not is_graphic_band and b >= 14 and val_mean <= 75.0 and flat_ratio >= 0.65 and static_ratio >= 0.48:
                is_graphic_band = True

            if is_graphic_band:
                win_candidates.append(b)
                win_scores[b] = min(1.0, 0.5 * static_ratio + 0.5 * flat_ratio)

        top_runs = _find_contiguous_runs([b for b in win_candidates if b < 8], min_len=3)
        bot_runs = _find_contiguous_runs([b for b in win_candidates if b >= 10], min_len=3)
        win_selected = sorted({b for run in (top_runs + bot_runs) for b in run})
        if win_selected:
            selected_bands = win_selected
            band_scores = win_scores
            anchor_frame = win_anchor
            break

    if not selected_bands:
        return _cache_and_return(
            FrameDetectionResult(
                has_frame=False,
                duration_sec=duration,
                confidence=0.45,
                frame_mode="none",
                reason="Không phát hiện dải frame đồ họa toàn chiều ngang (có thể là video sạch hoặc lớp phủ bán trong suốt)",
            )
        )

    # Guard against a completely frozen/slideshow video where ALL bands are static
    # Check if middle video region (bands 5..13 excluding selected_bands) actually moves or if anchor changes later
    anchor_hists = {}
    anchor_patches = {}
    for b in selected_bands:
        y0, y1 = _band_slice(target_h, b, num_bands)
        patch = anchor_frame[y0:y1]
        anchor_hists[b] = _hsv_hist(patch)
        anchor_patches[b] = patch.astype(np.float32)

    # 2. Track similarity of the anchor frame bands across every sampled frame
    sim_series: list[float] = []
    for frame in frames_bgr:
        band_sims: list[float] = []
        for b in selected_bands:
            y0, y1 = _band_slice(target_h, b, num_bands)
            patch = frame[y0:y1]
            h_corr = float(cv2.compareHist(anchor_hists[b], _hsv_hist(patch), cv2.HISTCMP_CORREL))
            h_corr = max(0.0, min(1.0, h_corr))
            l1_sim = 1.0 - float(np.mean(np.abs(patch.astype(np.float32) - anchor_patches[b]))) / 255.0
            l1_sim = max(0.0, min(1.0, l1_sim))
            band_sims.append(0.6 * h_corr + 0.4 * l1_sim)
        sim_series.append(float(np.mean(band_sims)))

    # Dynamic threshold: frame is present while similarity stays high (>= 0.76)
    flags = [s >= 0.76 for s in sim_series]
    intervals = _smooth_boolean_timeline(flags, times, duration, min_segment_sec=0.75, merge_gap_sec=0.55)

    if not intervals:
        return _cache_and_return(
            FrameDetectionResult(
                has_frame=False,
                duration_sec=duration,
                anchor_bands=selected_bands,
                confidence=0.5,
                frame_mode="none",
                reason="Dải nghi ngờ không duy trì đủ lâu để xác nhận frame",
            )
        )

    covered = sum(max(0.0, e - s) for s, e in intervals)
    coverage_ratio = min(1.0, covered / duration) if duration > 0 else 0.0
    full_frame_mode = coverage_ratio >= 0.65

    # Determine intro frame end timestamp if an interval starts near 0s
    intro_end: float | None = None
    if intervals[0][0] <= 1.25:
        intro_end = round(intervals[0][1], 2)

    if full_frame_mode:
        frame_mode = "full_duration"
    elif intro_end is not None and len(intervals) == 1:
        frame_mode = "intro_only"
    else:
        frame_mode = "intermittent_or_outro"

    # Confidence calculation
    avg_band_score = float(np.mean([band_scores[b] for b in selected_bands]))
    # Higher confidence when there's a clear transition drop (intro -> body)
    min_sim = min(sim_series)
    has_clear_drop = (1.0 - min_sim) >= 0.30
    confidence = min(0.98, 0.55 + 0.25 * avg_band_score + (0.15 if has_clear_drop else 0.05))

    reason = (
        f"OpenCV phát hiện {len(selected_bands)} dải frame ngang ({len(selected_bands) * 5}% chiều cao), "
        f"{len(intervals)} khoảng thời gian ({frame_mode}), phủ {coverage_ratio * 100:.0f}% video"
    )

    return _cache_and_return(
        FrameDetectionResult(
            has_frame=True,
            intro_frame_end_sec=intro_end,
            intervals=intervals,
            coverage_ratio=coverage_ratio,
            full_frame_mode=full_frame_mode,
            duration_sec=duration,
            anchor_bands=selected_bands,
            confidence=confidence,
            frame_mode=frame_mode,
            reason=reason,
        )
    )


def resolve_frame_end_sec(
    video_path: str,
    *,
    ai_have_frame: bool,
    ai_frame_end_sec: float | None = None,
) -> tuple[float | None, FrameDetectionResult]:
    """Hybrid resolver: uses OpenCV for exact timestamps when AI says have_frame=True.

    Returns (resolved_frame_end_sec, detection_result):
    - None means frame covers the whole video (or cannot safely locate end) -> full brand frame.
    - float >= 0 means intro competitor frame ends at that exact timestamp.
    """
    result = detect_competitor_frame_timeline(video_path)
    if not ai_have_frame:
        return ai_frame_end_sec, result

    if result.has_frame and result.confidence >= 0.55:
        if result.full_frame_mode:
            return None, result
        if result.intro_frame_end_sec is not None:
            return result.intro_frame_end_sec, result

    # Fallback to AI timestamp if OpenCV couldn't clearly separate a full-width frame
    return ai_frame_end_sec, result


def cross_check_have_frame(
    video_path: str,
    *,
    ai_have_frame: bool,
    ai_frame_end_sec: float | None = None,
    override_true_conf: float = 0.78,
    allow_override_false: bool = False,
    override_false_conf: float = 0.90,
) -> tuple[bool, float | None, FrameDetectionResult, str]:
    """Safe cross-check: ChatGPT decides first, OpenCV verifies & measures exact timestamps.

    Safety-first design:
    - NEVER turns OFF have_frame=True by default (allow_override_false=False), because
      semi-transparent overlays (e.g., 60s red gradient over moving video) are seen clearly
      by ChatGPT Vision and must NEVER leak uncovered into the final video.
    - When AI says True: keeps True, and uses OpenCV's exact end_sec if OpenCV detects a
      clear intro->body transition (otherwise falls back to AI end_sec / full brand frame).
    - When AI says False: if OpenCV detects a clear large frame (conf >= 0.78), overrides
      to True so competitor frames are never missed.
    """
    cv_res = detect_competitor_frame_timeline(video_path)
    cv_end = None if cv_res.full_frame_mode else cv_res.intro_frame_end_sec

    if ai_have_frame and cv_res.has_frame:
        resolved_end = cv_end if cv_res.confidence >= 0.55 else ai_frame_end_sec
        return True, resolved_end, cv_res, "agreed_true"

    if (not ai_have_frame) and (not cv_res.has_frame):
        return False, None, cv_res, "agreed_false"

    # A full-duration "frame" without a visible transition is also the shape
    # produced by static real-world footage (stages, walls, roads, formations).
    # In that ambiguous case AI/Vision remains the authority; OpenCV may still
    # confirm an AI=True decision but must not flip AI=False to True.
    if (not ai_have_frame) and cv_res.has_frame and cv_res.full_frame_mode:
        return False, None, cv_res, "kept_ai_full_duration_unconfirmed"

    if (not ai_have_frame) and cv_res.has_frame and cv_res.confidence >= override_true_conf:
        return True, cv_end, cv_res, "cv_override_to_true"

    if allow_override_false and ai_have_frame and (not cv_res.has_frame) and cv_res.confidence >= override_false_conf:
        return False, None, cv_res, "cv_override_to_false"

    return bool(ai_have_frame), ai_frame_end_sec, cv_res, "kept_ai"


@dataclass
class AudioContinuityResult:
    same_voice: bool = False
    similarity: float = 0.0
    centroid_diff_hz: float = 0.0
    reason: str = ""


def _extract_mono_pcm(video_path: str, sample_rate: int = 16000, max_sec: float = 35.0) -> np.ndarray | None:
    """Extract mono float32 PCM waveform via FFmpeg (fast, <0.25s)."""
    if not video_path or not os.path.exists(video_path):
        return None
    cmd = ffmpeg_command(
        "-v", "error",
        "-i", video_path,
        "-t", f"{max_sec:.2f}",
        "-vn",
        "-ac", "1",
        "-ar", str(sample_rate),
        "-f", "f32le",
        "pipe:1",
    )
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=20)
        if proc.returncode != 0 or not proc.stdout:
            return None
        samples = np.frombuffer(proc.stdout, dtype=np.float32)
        return samples if len(samples) >= sample_rate else None
    except Exception:
        return None


def _voice_spectral_profile(segment: np.ndarray, sample_rate: int = 16000) -> tuple[np.ndarray, float] | None:
    """Compute a 24-band log-frequency voice profile and mean spectral centroid on active speech frames."""
    frame_len = 512
    hop = 256
    if len(segment) < frame_len * 3:
        return None

    # Slice into overlapping frames
    num_frames = 1 + (len(segment) - frame_len) // hop
    idx = np.arange(frame_len)[None, :] + np.arange(num_frames)[:, None] * hop
    frames = segment[idx]

    # Voice activity detection: keep frames above 25% of peak RMS (and > silence floor)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    peak_rms = float(np.percentile(rms, 95))
    if peak_rms < 0.008:
        return None
    active = frames[rms >= max(0.008, peak_rms * 0.25)]
    if len(active) < 4:
        return None

    window = np.hanning(frame_len).astype(np.float32)
    spec = np.abs(np.fft.rfft(active * window[None, :], axis=1))
    freqs = np.fft.rfftfreq(frame_len, d=1.0 / sample_rate)

    # Focus on speech band: 85 Hz .. 6500 Hz
    speech_mask = (freqs >= 85.0) & (freqs <= 6500.0)
    spec_s = spec[:, speech_mask]
    freqs_s = freqs[speech_mask]
    if spec_s.shape[1] < 24:
        return None

    # Spectral centroid (voice brightness / pitch-tone indicator)
    power = spec_s ** 2 + 1e-12
    centroid = float(np.mean(np.sum(power * freqs_s[None, :], axis=1) / np.sum(power, axis=1)))

    # 24 log-spaced frequency bands
    edges = np.geomspace(85.0, 6500.0, 25)
    bands = np.zeros(24, dtype=np.float32)
    mean_mag = np.mean(spec_s, axis=0)
    for i in range(24):
        m = (freqs_s >= edges[i]) & (freqs_s < edges[i + 1])
        if np.any(m):
            bands[i] = float(np.log1p(np.mean(mean_mag[m])))

    norm = float(np.linalg.norm(bands))
    if norm <= 1e-8:
        return None
    return bands / norm, centroid


def analyze_audio_continuity(
    video_path: str,
    cut_time_sec: float,
    *,
    sample_rate: int = 16000,
    similarity_threshold: float = 0.92,
    max_centroid_diff_hz: float = 380.0,
) -> AudioContinuityResult:
    """Determine if audio before `cut_time_sec` and after `cut_time_sec` share the SAME continuous voice tone.

    - same_voice=True  -> 1 continuous narrator voice across the cut -> body should use AI script_voice.
    - same_voice=False -> 2 different voice tones (e.g. narrator intro -> field/interview audio)
                          or silent intro/body -> body after cut keeps original source voice.
    """
    if cut_time_sec <= 0.6:
        return AudioContinuityResult(same_voice=False, reason="Mốc cắt quá sát đầu video")

    samples = _extract_mono_pcm(video_path, sample_rate=sample_rate, max_sec=max(25.0, cut_time_sec + 15.0))
    if samples is None:
        return AudioContinuityResult(same_voice=False, reason="Không tách được audio nguồn")

    total_sec = len(samples) / sample_rate
    if cut_time_sec >= total_sec - 0.8:
        return AudioContinuityResult(same_voice=False, reason="Đoạn sau mốc cắt quá ngắn")

    # Segment A: before cut (skip first 0.15s fade-in, stop 0.1s before cut)
    a_start = int(0.15 * sample_rate)
    a_end = int(max(a_start + 1, (cut_time_sec - 0.10) * sample_rate))
    # Segment B: after cut (start 0.2s after cut, up to +12s)
    b_start = int((cut_time_sec + 0.20) * sample_rate)
    b_end = int(min(len(samples), (cut_time_sec + 12.20) * sample_rate))

    prof_a = _voice_spectral_profile(samples[a_start:a_end], sample_rate)
    prof_b = _voice_spectral_profile(samples[b_start:b_end], sample_rate)

    if prof_a is None or prof_b is None:
        return AudioContinuityResult(
            same_voice=False,
            reason="Một trong hai đoạn trước/sau mốc cắt không có thoại rõ → giữ voice gốc sau mốc",
        )

    vec_a, cent_a = prof_a
    vec_b, cent_b = prof_b
    sim = float(np.dot(vec_a, vec_b))
    cent_diff = abs(cent_a - cent_b)

    same = (sim >= similarity_threshold) and (cent_diff <= max_centroid_diff_hz)
    reason = (
        f"Cùng 1 tông giọng xuyên suốt (sim={sim:.3f}, Δcentroid={cent_diff:.0f}Hz) → dùng voice script AI cho đoạn sau"
        if same
        else f"2 tông giọng khác nhau trước/sau mốc cắt (sim={sim:.3f}, Δcentroid={cent_diff:.0f}Hz) → giữ voice gốc đoạn sau"
    )
    return AudioContinuityResult(
        same_voice=same,
        similarity=round(sim, 4),
        centroid_diff_hz=round(cent_diff, 1),
        reason=reason,
    )
