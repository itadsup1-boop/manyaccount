"""C02: Local visual understanding — scene cuts, subject/face regions, and text/OCR-free box detection.

100% local (OpenCV + NumPy, zero external API calls). Designed to run in <1.5s
per 60s video so C05 (Layout Planner) and C06 (Beat/Scene Alignment) know:
  - Where each shot/scene starts and ends, plus which shot is the strongest hook highlight
  - Where faces and focal subjects sit (and whether multiple subjects span wide across the frame)
  - Where burned-in text, subtitles, banners, and channel credits already live on screen
  - How to map source-pixel boxes cleanly to 1080x1920 output coordinates
"""

from __future__ import annotations

import math
import os
from dataclasses import asdict, dataclass, field
from typing import Any

import cv2
import numpy as np


@dataclass
class TextBox:
    """Normalized [0..1] bounding box of detected burned-in text or banner."""

    x0: float
    y0: float
    x1: float
    y1: float
    band: str  # "top_bar" | "upper_safe" | "middle" | "lower_third" | "bottom_bar"
    confidence: float = 0.0
    persistence: float = 1.0  # fraction of sampled frames where text appears in this area

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SceneSegment:
    index: int
    start_sec: float
    end_sec: float
    duration_sec: float
    motion_score: float = 0.0
    sharpness_score: float = 0.0
    visual_interest_score: float = 0.0
    subject_count: int = 0
    subject_span_x: float = 0.0
    primary_centroid_x: float = 0.5
    primary_centroid_y: float = 0.5
    subject_boxes: list[list[float]] = field(default_factory=list)
    text_boxes: list[dict[str, Any]] = field(default_factory=list)
    text_coverage_ratio: float = 0.0
    is_document_or_data: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VideoVisualAnalysis:
    path: str
    width: int = 0
    height: int = 0
    duration_sec: float = 0.0
    scenes: list[SceneSegment] = field(default_factory=list)
    global_text_boxes: list[TextBox] = field(default_factory=list)
    has_top_text: bool = False
    has_bottom_text: bool = False
    has_middle_text: bool = False
    is_document_heavy: bool = False
    highlight_scene_index: int = 0
    highlight_start_sec: float = 0.0
    overall_subject_span_x: float = 0.0
    overall_centroid_x: float = 0.5

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "duration_sec": round(self.duration_sec, 3),
            "scenes": [s.to_dict() for s in self.scenes],
            "global_text_boxes": [tb.to_dict() for tb in self.global_text_boxes],
            "has_top_text": self.has_top_text,
            "has_bottom_text": self.has_bottom_text,
            "has_middle_text": self.has_middle_text,
            "is_document_heavy": self.is_document_heavy,
            "highlight_scene_index": self.highlight_scene_index,
            "highlight_start_sec": round(self.highlight_start_sec, 3),
            "overall_subject_span_x": round(self.overall_subject_span_x, 3),
            "overall_centroid_x": round(self.overall_centroid_x, 3),
        }


def _classify_band(y_center: float) -> str:
    if y_center < 0.16:
        return "top_bar"
    if y_center < 0.34:
        return "upper_safe"
    if y_center < 0.66:
        return "middle"
    if y_center < 0.84:
        return "lower_third"
    return "bottom_bar"


def detect_subjects_and_faces(frame_bgr: np.ndarray) -> dict[str, Any]:
    """Detect focal subjects & human face/skin candidates locally without external cascade files."""
    if frame_bgr is None or frame_bgr.size == 0:
        return {
            "subject_boxes": [],
            "subject_count": 0,
            "subject_span_x": 0.0,
            "primary_centroid_x": 0.5,
            "primary_centroid_y": 0.5,
        }

    h0, w0 = frame_bgr.shape[:2]
    scale = min(1.0, 320.0 / float(max(1, max(h0, w0))))
    small = cv2.resize(
        frame_bgr,
        (max(32, int(round(w0 * scale))), max(32, int(round(h0 * scale)))),
        interpolation=cv2.INTER_AREA,
    )
    sh, sw = small.shape[:2]
    boxes: list[tuple[float, float, float, float, float]] = []  # x0, y0, x1, y1, weight

    # Cue 1: Skin-tone YCrCb + HSV regions (faces / speakers / people in news frames)
    ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    skin_mask = (
        (ycrcb[:, :, 1] >= 133)
        & (ycrcb[:, :, 1] <= 173)
        & (ycrcb[:, :, 2] >= 77)
        & (ycrcb[:, :, 2] <= 127)
        & (hsv[:, :, 1] >= 25)
        & (hsv[:, :, 2] >= 50)
    ).astype(np.uint8) * 255
    skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n_labels, _, stats, _ = cv2.connectedComponentsWithStats(skin_mask, connectivity=8)
    min_skin_area = max(35, int(sw * sh * 0.004))
    for i in range(1, n_labels):
        x, y, bw, bh, area = stats[i]
        if area < min_skin_area:
            continue
        aspect = bw / float(max(1, bh))
        if 0.35 <= aspect <= 2.2:
            boxes.append((x / sw, y / sh, (x + bw) / sw, (y + bh) / sh, float(area) * 2.5))

    # Cue 2: Gradient-energy + saturation foreground saliency (boats, cars, crowds, subjects)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad_mag = cv2.magnitude(gx, gy)
    sal = cv2.GaussianBlur(grad_mag, (15, 15), 0)
    # Lightly weight against extreme top/bottom ticker zones
    y_weights = np.ones((sh, 1), dtype=np.float32)
    y_weights[: int(sh * 0.08), :] = 0.35
    y_weights[int(sh * 0.90) :, :] = 0.35
    sal = sal * y_weights

    sal_thresh = float(np.percentile(sal, 82))
    if sal_thresh > 8.0:
        sal_mask = (sal >= sal_thresh).astype(np.uint8) * 255
        sal_mask = cv2.morphologyEx(sal_mask, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        n_s, _, s_stats, _ = cv2.connectedComponentsWithStats(sal_mask, connectivity=8)
        min_sal_area = max(80, int(sw * sh * 0.015))
        for i in range(1, n_s):
            x, y, bw, bh, area = s_stats[i]
            if area < min_sal_area or (bw >= sw * 0.92 and bh >= sh * 0.92):
                continue
            boxes.append((x / sw, y / sh, (x + bw) / sw, (y + bh) / sh, float(area)))

    if not boxes:
        return {
            "subject_boxes": [],
            "subject_count": 0,
            "subject_span_x": 0.0,
            "primary_centroid_x": 0.5,
            "primary_centroid_y": 0.5,
        }

    # Merge strongly overlapping boxes & keep top 5 salient regions
    boxes.sort(key=lambda b: b[4], reverse=True)
    merged: list[list[float]] = []
    weights: list[float] = []
    for x0, y0, x1, y1, wt in boxes:
        merged_into = False
        for idx, m in enumerate(merged):
            ix0, iy0 = max(x0, m[0]), max(y0, m[1])
            ix1, iy1 = min(x1, m[2]), min(y1, m[3])
            if ix1 > ix0 and iy1 > iy0:
                inter = (ix1 - ix0) * (iy1 - iy0)
                area_a = max(1e-6, (x1 - x0) * (y1 - y0))
                area_b = max(1e-6, (m[2] - m[0]) * (m[3] - m[1]))
                if inter / min(area_a, area_b) > 0.35:
                    m[0] = min(m[0], x0)
                    m[1] = min(m[1], y0)
                    m[2] = max(m[2], x1)
                    m[3] = max(m[3], y1)
                    weights[idx] += wt
                    merged_into = True
                    break
        if not merged_into and len(merged) < 5:
            merged.append([round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)])
            weights.append(wt)

    total_w = sum(weights) or 1.0
    cx = sum(((b[0] + b[2]) * 0.5) * w for b, w in zip(merged, weights)) / total_w
    cy = sum(((b[1] + b[3]) * 0.5) * w for b, w in zip(merged, weights)) / total_w
    min_x = min(b[0] for b in merged)
    max_x = max(b[2] for b in merged)
    span_x = max(0.0, min(1.0, max_x - min_x))

    return {
        "subject_boxes": [[round(v, 3) for v in b] for b in merged],
        "subject_count": len(merged),
        "subject_span_x": round(span_x, 3),
        "primary_centroid_x": round(max(0.05, min(0.95, cx)), 3),
        "primary_centroid_y": round(max(0.05, min(0.95, cy)), 3),
    }


def detect_text_regions(frame_bgr: np.ndarray) -> list[TextBox]:
    """Detect burned-in text, captions, banners, and credits via local Sobel stroke morphology."""
    if frame_bgr is None or frame_bgr.size == 0:
        return []
    h0, w0 = frame_bgr.shape[:2]
    scale = min(1.0, 540.0 / float(max(1, max(h0, w0))))
    small = cv2.resize(
        frame_bgr,
        (max(64, int(round(w0 * scale))), max(64, int(round(h0 * scale)))),
        interpolation=cv2.INTER_AREA,
    )
    sh, sw = small.shape[:2]
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    # Text characters have crisp vertical stroke transitions (strong |dx|) with high local contrast
    grad_x = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    grad_y = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    # Suppress pure horizontal scanlines (horizon/sea lines) by requiring vertical strokes
    stroke = np.clip(grad_x - 0.25 * grad_y, 0.0, None)
    thresh_val = max(45.0, float(np.percentile(stroke, 90)))
    bin_mask = (stroke >= thresh_val).astype(np.uint8) * 255

    # Connect adjacent letters horizontally into word/line blobs
    k_w = max(9, int(round(sw * 0.032)))
    k_h = max(3, int(round(sh * 0.008)))
    kernel_close = cv2.getStructuringElement(cv2.MORPH_RECT, (k_w, k_h))
    connected = cv2.morphologyEx(bin_mask, cv2.MORPH_CLOSE, kernel_close)
    connected = cv2.morphologyEx(connected, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

    n_labels, _, stats, _ = cv2.connectedComponentsWithStats(connected, connectivity=8)
    found: list[TextBox] = []
    for i in range(1, n_labels):
        x, y, bw, bh, area = stats[i]
        if bw < sw * 0.08 or bh < sh * 0.014 or bh > sh * 0.24:
            continue
        aspect = bw / float(max(1, bh))
        if aspect < 1.8:
            continue
        fill_ratio = area / float(max(1, bw * bh))
        if fill_ratio < 0.28:
            continue
        # Verify high internal contrast (real text vs blurry foliage/waves)
        patch = gray[y : y + bh, x : x + bw]
        if patch.size == 0:
            continue
        p_contrast = float(np.percentile(patch, 92) - np.percentile(patch, 8))
        if p_contrast < 70.0:
            continue
        # Check horizontal stroke alternation frequency (letters alternate dark/bright across X)
        mid_row = patch[bh // 2, :].astype(np.float32)
        mean_val = float(np.mean(mid_row))
        crossings = int(np.sum((mid_row[:-1] < mean_val) != (mid_row[1:] < mean_val)))
        if crossings < 4:
            continue

        x0_n = round(x / float(sw), 3)
        y0_n = round(y / float(sh), 3)
        x1_n = round((x + bw) / float(sw), 3)
        y1_n = round((y + bh) / float(sh), 3)
        conf = round(min(1.0, (p_contrast / 180.0) * 0.55 + min(1.0, crossings / 18.0) * 0.45), 3)
        found.append(
            TextBox(
                x0=x0_n,
                y0=y0_n,
                x1=x1_n,
                y1=y1_n,
                band=_classify_band((y0_n + y1_n) * 0.5),
                confidence=conf,
                persistence=1.0,
            )
        )

    found.sort(key=lambda tb: (tb.y0, tb.x0))
    return found


def _aggregate_persistent_text_boxes(
    per_frame_boxes: list[list[TextBox]],
    *,
    min_persistence: float = 0.34,
) -> list[TextBox]:
    """Merge text boxes appearing in the same spatial zone across multiple scenes/frames."""
    n_frames = max(1, len(per_frame_boxes))
    clusters: list[dict[str, Any]] = []
    for frame_idx, boxes in enumerate(per_frame_boxes):
        for tb in boxes:
            matched = None
            for cl in clusters:
                ix0 = max(tb.x0, cl["x0"])
                iy0 = max(tb.y0, cl["y0"])
                ix1 = min(tb.x1, cl["x1"])
                iy1 = min(tb.y1, cl["y1"])
                if ix1 > ix0 and iy1 > iy0:
                    inter = (ix1 - ix0) * (iy1 - iy0)
                    a1 = max(1e-6, (tb.x1 - tb.x0) * (tb.y1 - tb.y0))
                    a2 = max(1e-6, (cl["x1"] - cl["x0"]) * (cl["y1"] - cl["y0"]))
                    if inter / min(a1, a2) >= 0.30:
                        matched = cl
                        break
                # Also merge same-band horizontally overlapping lines
                if tb.band == cl["band"] and abs(((tb.y0 + tb.y1) - (cl["y0"] + cl["y1"])) * 0.5) < 0.05:
                    if min(tb.x1, cl["x1"]) > max(tb.x0, cl["x0"]) - 0.05:
                        matched = cl
                        break
            if matched is not None:
                matched["x0"] = min(matched["x0"], tb.x0)
                matched["y0"] = min(matched["y0"], tb.y0)
                matched["x1"] = max(matched["x1"], tb.x1)
                matched["y1"] = max(matched["y1"], tb.y1)
                matched["frames"].add(frame_idx)
                matched["confs"].append(tb.confidence)
            else:
                clusters.append(
                    {
                        "x0": tb.x0,
                        "y0": tb.y0,
                        "x1": tb.x1,
                        "y1": tb.y1,
                        "band": tb.band,
                        "frames": {frame_idx},
                        "confs": [tb.confidence],
                    }
                )

    result: list[TextBox] = []
    for cl in clusters:
        persistence = len(cl["frames"]) / float(n_frames)
        if persistence >= min_persistence:
            result.append(
                TextBox(
                    x0=round(cl["x0"], 3),
                    y0=round(cl["y0"], 3),
                    x1=round(cl["x1"], 3),
                    y1=round(cl["y1"], 3),
                    band=_classify_band((cl["y0"] + cl["y1"]) * 0.5),
                    confidence=round(sum(cl["confs"]) / len(cl["confs"]), 3),
                    persistence=round(persistence, 3),
                )
            )
    result.sort(key=lambda tb: (tb.y0, tb.x0))
    return result


def detect_scene_cuts(
    video_path: str,
    *,
    sample_fps: float = 2.0,
    min_scene_sec: float = 2.5,
    hist_cut_threshold: float = 0.52,
    max_scenes: int = 16,
) -> tuple[list[tuple[float, float]], float, int, int]:
    """Detect shot boundaries via HSV histogram correlation + luminance jump."""
    if not video_path or not os.path.isfile(video_path):
        return [], 0.0, 0, 0
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return [], 0.0, 0, 0
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps <= 0 or not math.isfinite(fps):
            fps = 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        duration = (total_frames / fps) if total_frames > 0 else 0.0

        step_frames = max(1, int(round(fps / max(0.5, float(sample_fps)))))
        prev_hist = None
        prev_gray = None
        cuts: list[float] = [0.0]
        idx = 0
        last_t = 0.0
        while True:
            ok = cap.grab()
            if not ok:
                break
            if idx % step_frames == 0:
                ok_ret, frame = cap.retrieve()
                if ok_ret and frame is not None:
                    t = idx / fps
                    last_t = t
                    small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
                    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
                    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
                    cv2.normalize(hist, hist)
                    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
                    if prev_hist is not None and prev_gray is not None:
                        corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
                        mad = float(np.mean(np.abs(gray - prev_gray)))
                        if (corr < hist_cut_threshold or mad > 44.0) and (t - cuts[-1]) >= min_scene_sec:
                            cuts.append(round(t, 3))
                    prev_hist = hist
                    prev_gray = gray
            idx += 1
        if duration <= 0.0:
            duration = last_t + (1.0 / max(0.5, sample_fps))
    finally:
        cap.release()

    if duration <= 0.1:
        return [], 0.0, w, h

    # Ensure tail segment is not tiny
    if len(cuts) > 1 and (duration - cuts[-1]) < max(1.0, min_scene_sec * 0.5):
        cuts.pop()

    # Cap total scenes by keeping evenly spaced cuts if overly fragmented
    if len(cuts) > max_scenes:
        pick = np.linspace(0, len(cuts) - 1, max_scenes, dtype=int)
        cuts = sorted({cuts[int(p)] for p in pick})
        if cuts[0] != 0.0:
            cuts.insert(0, 0.0)

    spans: list[tuple[float, float]] = []
    for i, s0 in enumerate(cuts):
        s1 = cuts[i + 1] if (i + 1) < len(cuts) else round(duration, 3)
        if s1 - s0 >= 0.3:
            spans.append((round(s0, 3), round(s1, 3)))
    if not spans:
        spans = [(0.0, round(duration, 3))]
    return spans, round(duration, 3), w, h


def analyze_video_scenes(
    video_path: str,
    *,
    sample_fps: float = 2.0,
    min_scene_sec: float = 2.5,
    max_scenes: int = 12,
) -> VideoVisualAnalysis:
    """Full C02 local visual understanding pass over a source video."""
    spans, duration, w, h = detect_scene_cuts(
        video_path,
        sample_fps=sample_fps,
        min_scene_sec=min_scene_sec,
        max_scenes=max_scenes,
    )
    analysis = VideoVisualAnalysis(path=str(video_path or ""), width=w, height=h, duration_sec=duration)
    if not spans or not os.path.isfile(video_path):
        return analysis

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return analysis

    all_frame_text_boxes: list[list[TextBox]] = []
    scenes_out: list[SceneSegment] = []
    try:
        for idx, (s0, s1) in enumerate(spans):
            dur_s = max(0.2, s1 - s0)
            t_mid = s0 + dur_s * 0.45
            t_a = s0 + dur_s * 0.20
            t_b = s0 + dur_s * 0.78

            frames_pair: list[np.ndarray] = []
            mid_frame: np.ndarray | None = None
            for tag, t_sec in (("a", t_a), ("mid", t_mid), ("b", t_b)):
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t_sec * 1000.0))
                ok, frm = cap.read()
                if ok and frm is not None:
                    if tag == "mid":
                        mid_frame = frm
                    frames_pair.append(frm)

            if mid_frame is None and frames_pair:
                mid_frame = frames_pair[0]
            if mid_frame is None:
                continue

            # Motion & sharpness
            motion_score = 0.0
            if len(frames_pair) >= 2:
                g0 = cv2.cvtColor(cv2.resize(frames_pair[0], (160, 160)), cv2.COLOR_BGR2GRAY).astype(np.float32)
                g1 = cv2.cvtColor(cv2.resize(frames_pair[-1], (160, 160)), cv2.COLOR_BGR2GRAY).astype(np.float32)
                motion_score = round(float(np.mean(np.abs(g1 - g0))), 2)

            gray_mid = cv2.cvtColor(cv2.resize(mid_frame, (480, 270) if w >= h else (270, 480)), cv2.COLOR_BGR2GRAY)
            sharpness = round(float(cv2.Laplacian(gray_mid, cv2.CV_64F).var()), 2)

            subj = detect_subjects_and_faces(mid_frame)
            tboxes = detect_text_regions(mid_frame)
            all_frame_text_boxes.append(tboxes)

            text_area = sum(max(0.0, tb.x1 - tb.x0) * max(0.0, tb.y1 - tb.y0) for tb in tboxes)
            is_doc = text_area >= 0.16 or len(tboxes) >= 6

            # Visual interest favors active, crisp, subject-rich shots (ideal for opening hook highlight!)
            interest = (
                min(40.0, motion_score * 1.6)
                + min(35.0, math.log1p(max(0.0, sharpness)) * 6.0)
                + min(25.0, subj["subject_count"] * 9.0)
                - (15.0 if is_doc else 0.0)
            )
            scenes_out.append(
                SceneSegment(
                    index=idx,
                    start_sec=round(s0, 3),
                    end_sec=round(s1, 3),
                    duration_sec=round(dur_s, 3),
                    motion_score=motion_score,
                    sharpness_score=sharpness,
                    visual_interest_score=round(max(0.0, interest), 2),
                    subject_count=int(subj["subject_count"]),
                    subject_span_x=float(subj["subject_span_x"]),
                    primary_centroid_x=float(subj["primary_centroid_x"]),
                    primary_centroid_y=float(subj["primary_centroid_y"]),
                    subject_boxes=list(subj["subject_boxes"]),
                    text_boxes=[tb.to_dict() for tb in tboxes],
                    text_coverage_ratio=round(min(1.0, text_area), 3),
                    is_document_or_data=is_doc,
                )
            )
    finally:
        cap.release()

    analysis.scenes = scenes_out
    analysis.global_text_boxes = _aggregate_persistent_text_boxes(all_frame_text_boxes)
    analysis.has_top_text = any(tb.band in {"top_bar", "upper_safe"} for tb in analysis.global_text_boxes)
    analysis.has_bottom_text = any(tb.band in {"lower_third", "bottom_bar"} for tb in analysis.global_text_boxes)
    analysis.has_middle_text = any(tb.band == "middle" for tb in analysis.global_text_boxes)
    analysis.is_document_heavy = bool(
        scenes_out and (sum(1 for s in scenes_out if s.is_document_or_data) / len(scenes_out)) >= 0.5
    )

    if scenes_out:
        analysis.overall_subject_span_x = round(
            float(np.median([s.subject_span_x for s in scenes_out])), 3
        )
        analysis.overall_centroid_x = round(
            float(np.median([s.primary_centroid_x for s in scenes_out])), 3
        )
        # Pick best highlight shot for non-repeating intro hook (preferring shots after 20% of video when long enough)
        later_scenes = [s for s in scenes_out if s.start_sec >= max(4.0, duration * 0.18) and s.duration_sec >= 2.5]
        pool = later_scenes if later_scenes else scenes_out
        best_scene = max(pool, key=lambda s: s.visual_interest_score)
        analysis.highlight_scene_index = best_scene.index
        analysis.highlight_start_sec = best_scene.start_sec

    return analysis


def map_source_box_to_output(
    box_norm: tuple[float, float, float, float],
    *,
    src_w: int,
    src_h: int,
    crop_rect_px: tuple[int, int, int, int],
    dst_rect_px: tuple[int, int, int, int],
) -> tuple[int, int, int, int] | None:
    """Transform a normalized source box (x0, y0, x1, y1) into 1080x1920 output pixel coords (C02)."""
    cx, cy, cw, ch = crop_rect_px
    dx, dy, dw, dh = dst_rect_px
    if cw <= 0 or ch <= 0 or dw <= 0 or dh <= 0 or src_w <= 0 or src_h <= 0:
        return None
    sx0 = box_norm[0] * src_w
    sy0 = box_norm[1] * src_h
    sx1 = box_norm[2] * src_w
    sy1 = box_norm[3] * src_h

    # Intersect with crop rectangle
    ix0 = max(float(cx), sx0)
    iy0 = max(float(cy), sy0)
    ix1 = min(float(cx + cw), sx1)
    iy1 = min(float(cy + ch), sy1)
    if ix1 <= ix0 or iy1 <= iy0:
        return None

    ox0 = int(round(dx + ((ix0 - cx) / float(cw)) * dw))
    oy0 = int(round(dy + ((iy0 - cy) / float(ch)) * dh))
    ox1 = int(round(dx + ((ix1 - cx) / float(cw)) * dw))
    oy1 = int(round(dy + ((iy1 - cy) / float(ch)) * dh))
    return (ox0, oy0, ox1, oy1)
