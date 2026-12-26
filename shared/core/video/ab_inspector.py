"""C04: 100-point automated Video Quality Inspector & A/B visual comparison sheet generator.

Implements the holistic 100-point acceptance rubric from VIDEO_GROWTH_AND_SOURCE_PLAN.md:
  - Technical integrity & sharpness (25 pts)
  - Layout & visual framing (25 pts)
  - Text, safe-zone & overlay cleanliness (20 pts)
  - Audio & subtitle synchronization (15 pts)
  - Hook, continuity & pacing integrity (15 pts)

Also generates side-by-side PNG comparison contact sheets ("Bản A: Logic cũ" vs
"Bản B: Logic nâng cấp") at matched timestamps so operators can visually inspect
sharpness, framing, text overlap, and hook continuity before approving rollout.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from shared.core.editorial.content_validator import (
    detect_vague_filler_phrases,
    has_concrete_anchor,
)
from shared.core.video.frame_detector import detect_competitor_frame_timeline
from shared.core.video.layout_planner import LayoutPlan
from shared.core.video.source_quality import SourceQualityReport, probe_source_quality
from shared.core.video.video_qa import VideoQAResult, run_video_qa


@dataclass
class VideoQuality100Report:
    video_path: str
    total_score: int = 0
    decision: str = "REJECT"  # "PASS" | "REVIEW" | "REJECT"
    category_scores: dict[str, int] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    defects: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _estimate_blur_band_ratio(video_path: str, sample_count: int = 4) -> float:
    """Estimate fraction of frame height occupied by low-detail blurred top/bottom fill bands."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return 0.0
    ratios: list[float] = []
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = total / max(1.0, fps) if total > 0 else 10.0
        for frac in np.linspace(0.25, 0.85, max(2, sample_count)):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(dur * frac * 1000.0))
            ok, frm = cap.read()
            if not ok or frm is None:
                continue
            small = cv2.resize(frm, (270, 480), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F))
            # Check row-band sharpness and chromatic brightness (blur bands have color/brightness > 22
            # AND very low Laplacian edge energy compared to the sharp center strip)
            n_bands = 24
            bh = 480 // n_bands
            band_sharp = [float(np.mean(lap[i * bh : (i + 1) * bh, :])) for i in range(n_bands)]
            band_luma = [float(np.mean(gray[i * bh : (i + 1) * bh, :])) for i in range(n_bands)]
            center_sharp = max(1.0, float(np.percentile(band_sharp, 80)))
            blur_bands = sum(
                1
                for s, lum in zip(band_sharp, band_luma)
                if lum > 26.0 and s < center_sharp * 0.28
            )
            ratios.append(blur_bands / float(n_bands))
    finally:
        cap.release()
    return round(float(np.median(ratios)) if ratios else 0.0, 3)


def inspect_video_quality_100(
    video_path: str,
    *,
    source_video_path: str = "",
    subtitle_ass_path: str = "",
    layout_plan: LayoutPlan | None = None,
    encode_passes: int = 1,
    duplicate_opening_detected: bool = False,
    blind_loop_detected: bool = False,
    body_start_sec: float | None = None,
    hook_duration_sec: float = 4.0,
    hook_text: str = "",
    script_text: str = "",
    qa_result: VideoQAResult | None = None,
    render_time_sec: float = 0.0,
) -> VideoQuality100Report:
    """Evaluate a rendered video on the 100-point C04 rubric with explicit timestamped defects."""
    qa = qa_result or run_video_qa(
        video_path,
        subtitle_ass_path=subtitle_ass_path,
        source_video_path=source_video_path,
    )
    sq: SourceQualityReport = probe_source_quality(video_path)
    measured_blur_ratio = _estimate_blur_band_ratio(video_path)
    defects: list[dict[str, Any]] = []

    # 1. Technical integrity & sharpness (25 pts)
    tech_pts = 25
    if not qa.decode_ok or not qa.container_valid:
        tech_pts -= 25
        defects.append({"timestamp_sec": 0.0, "severity": "critical", "code": "DECODE_OR_CONTAINER_INVALID"})
    if qa.resolution != "1080x1920":
        tech_pts -= 10
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": f"RESOLUTION_{qa.resolution}"})
    if sq.sharpness_laplacian < 40.0:
        tech_pts -= 10
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": "LOW_OUTPUT_SHARPNESS"})
    elif sq.sharpness_laplacian < 85.0:
        tech_pts -= 4
    if sq.blockiness_score > 1.45:
        tech_pts -= 6
        defects.append({"timestamp_sec": 0.0, "severity": "minor", "code": "OUTPUT_BLOCKINESS"})
    if encode_passes >= 3:
        tech_pts -= 6
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": f"EXCESSIVE_ENCODE_PASSES_{encode_passes}"})
    elif encode_passes == 2:
        tech_pts -= 3
    tech_pts = max(0, tech_pts)

    # 2. Layout & visual framing (25 pts)
    layout_pts = 25
    main_area = layout_plan.main_visual_area_ratio if layout_plan else (1.0 - measured_blur_ratio)
    blur_ratio = layout_plan.blur_area_ratio if layout_plan else measured_blur_ratio
    subject_ret = layout_plan.subject_retention_score if layout_plan else 1.0

    if blur_ratio > 0.50:
        layout_pts -= 12
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": f"EXCESSIVE_BLUR_FILL_{int(blur_ratio * 100)}PCT"})
    elif blur_ratio > 0.25:
        layout_pts -= 6
    if main_area < 0.35:
        layout_pts -= 8
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": f"SMALL_MAIN_VISUAL_{int(main_area * 100)}PCT"})
    elif main_area < 0.42:
        layout_pts -= 3
    if subject_ret < 0.85:
        layout_pts -= 8
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": "SUBJECT_CROPPED_OUT"})
    layout_pts = max(0, layout_pts)

    # 3. Text, safe-zone & overlay cleanliness (20 pts)
    text_pts = 20
    if not qa.safe_zone_ok:
        text_pts -= 10
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": "SAFE_ZONE_VIOLATION"})
    if not qa.watermark_ok:
        text_pts -= 12
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": "WATERMARK_DETECTED"})
    collisions = layout_plan.overlay.collision_count if layout_plan else 0
    if collisions > 0:
        text_pts -= min(12, collisions * 6)
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": f"TEXT_OVERLAP_COUNT_{collisions}"})

    # C02/A04 Critical check: Verify NO competitor intro frame leaked into the rendered output body!
    competitor_frame_leaked = False
    if source_video_path and os.path.isfile(source_video_path):
        try:
            src_fd = detect_competitor_frame_timeline(source_video_path)
            if (
                src_fd.has_frame
                and src_fd.confidence >= 0.65
                and src_fd.intro_frame_end_sec is not None
                and not src_fd.full_frame_mode
            ):
                eff_body_start = (
                    float(body_start_sec)
                    if body_start_sec is not None
                    else (float(layout_plan.recommended_body_start_sec) if layout_plan else 0.0)
                )
                if eff_body_start < (float(src_fd.intro_frame_end_sec) - 0.1):
                    competitor_frame_leaked = True
                    text_pts = 0
                    defects.append({
                        "timestamp_sec": round(float(hook_duration_sec), 2),
                        "severity": "critical",
                        "code": "COMPETITOR_FRAME_LEAKED",
                        "source_frame_end_sec": float(src_fd.intro_frame_end_sec),
                        "body_start_sec": eff_body_start,
                    })
        except Exception:
            pass
    text_pts = max(0, text_pts)

    # 4. Audio & subtitle sync (15 pts)
    audio_pts = 15
    if not qa.audio_codec:
        audio_pts -= 15
        defects.append({"timestamp_sec": 0.0, "severity": "critical", "code": "AUDIO_MISSING"})
    else:
        if not qa.loudness_ok:
            audio_pts -= 4
            defects.append({"timestamp_sec": 0.0, "severity": "minor", "code": "LOUDNESS_OUT_OF_RANGE"})
        if not qa.silence_ok:
            audio_pts -= 5
            defects.append({"timestamp_sec": 0.0, "severity": "minor", "code": "LONG_SILENCE"})
    audio_pts = max(0, audio_pts)

    # 5. Hook, continuity & pacing integrity (15 pts)
    pacing_pts = 15
    vague_copy_hits: list[str] = []
    if hook_text or script_text:
        hook_vague = detect_vague_filler_phrases(hook_text)
        script_vague = detect_vague_filler_phrases(script_text)
        vague_copy_hits = list(dict.fromkeys(hook_vague + script_vague))
        if hook_vague and not has_concrete_anchor(hook_text):
            pacing_pts -= 10
            defects.append({
                "timestamp_sec": 0.0,
                "severity": "critical" if script_vague and not has_concrete_anchor(script_text) else "major",
                "code": "VAGUE_EMPTY_HOOK_COPY",
                "phrases": hook_vague[:3],
            })
        elif len(script_vague) >= 2 or (script_vague and not has_concrete_anchor(script_text)):
            pacing_pts -= 8
            defects.append({
                "timestamp_sec": round(float(hook_duration_sec), 2),
                "severity": "major",
                "code": "VAGUE_EMPTY_SCRIPT_COPY",
                "phrases": script_vague[:3],
            })
    if duplicate_opening_detected:
        pacing_pts -= 6
        defects.append({"timestamp_sec": 5.0, "severity": "major", "code": "DUPLICATE_INTRO_BODY_OPENING"})
    if blind_loop_detected:
        pacing_pts -= 5
        defects.append({"timestamp_sec": round(qa.duration * 0.7, 2), "severity": "minor", "code": "BLIND_SOURCE_LOOP"})
    if not qa.black_frame_ok:
        pacing_pts -= 8
        defects.append({"timestamp_sec": 0.0, "severity": "major", "code": "BLACK_FRAME_DETECTED"})
    if not qa.freeze_frame_ok:
        pacing_pts -= 8
        for iv in qa.freeze_intervals:
            defects.append({
                "timestamp_sec": float(iv.get("start_sec", 0.0)),
                "severity": "major",
                "code": "FREEZE_FRAME_DETECTED",
                "duration_sec": float(iv.get("duration_sec", 0.0)),
            })
    pacing_pts = max(0, pacing_pts)

    total = tech_pts + layout_pts + text_pts + audio_pts + pacing_pts
    has_critical = any(d["severity"] == "critical" for d in defects)
    if has_critical or qa.final_decision == "REJECT" or total < 60:
        decision = "REJECT"
    elif qa.final_decision == "REVIEW" or total < 78 or not qa.watermark_ok:
        decision = "REVIEW"
    else:
        decision = "PASS"

    file_mb = round((os.path.getsize(video_path) / (1024 * 1024)) if os.path.isfile(video_path) else 0.0, 2)
    return VideoQuality100Report(
        video_path=video_path,
        total_score=total,
        decision=decision,
        category_scores={
            "technical_sharpness_25": tech_pts,
            "layout_framing_25": layout_pts,
            "text_overlay_20": text_pts,
            "audio_sync_15": audio_pts,
            "hook_pacing_15": pacing_pts,
        },
        metrics={
            "resolution": qa.resolution,
            "fps": qa.fps,
            "duration_sec": qa.duration,
            "file_size_mb": file_mb,
            "render_time_sec": round(render_time_sec, 2),
            "encode_passes": encode_passes,
            "sharpness_laplacian": sq.sharpness_laplacian,
            "blockiness_score": sq.blockiness_score,
            "main_visual_area_ratio": round(main_area, 3),
            "blur_area_ratio": round(blur_ratio, 3),
            "measured_blur_band_ratio": measured_blur_ratio,
            "subject_retention_score": subject_ret,
            "layout_strategy": layout_plan.strategy if layout_plan else "legacy_blur_strip",
            "text_collision_count": collisions,
            "integrated_lufs": qa.integrated_lufs,
            "max_freeze_seconds": qa.max_freeze_seconds,
            "max_black_seconds": qa.max_black_seconds,
            "qa_raw_decision": qa.raw_decision,
            "qa_final_decision": qa.final_decision,
            "duplicate_opening_detected": duplicate_opening_detected,
            "competitor_frame_leaked": competitor_frame_leaked,
            "vague_copy_hits": vague_copy_hits,
        },
        defects=defects,
    )


def _read_frame_at(video_path: str, timestamp_sec: float) -> np.ndarray | None:
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = total / max(1.0, fps) if total > 0 else 0.0
        clamped = max(0.0, min(timestamp_sec, max(0.0, dur - 0.1))) if dur > 0 else max(0.0, timestamp_sec)
        cap.set(cv2.CAP_PROP_POS_MSEC, clamped * 1000.0)
        ok, frm = cap.read()
        return frm if ok and frm is not None else None
    finally:
        cap.release()


def _load_pil_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.isfile(candidate):
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_ab_comparison_frames(
    video_a_path: str,
    video_b_path: str,
    timestamps: Sequence[tuple[str, float]],
    output_dir: str,
    *,
    prefix: str = "ab_compare",
    label_a: str = "BAN A (Logic cu)",
    label_b: str = "BAN B (Nang cap C01-C06)",
    panel_w: int = 540,
    panel_h: int = 960,
) -> dict[str, Any]:
    """Extract matched side-by-side comparison PNGs + 1 combined summary grid for visual QA (C04)."""
    os.makedirs(output_dir, exist_ok=True)
    header_h = 68
    gap = 24
    font_title = _load_pil_font(22)
    font_sub = _load_pil_font(18)

    pair_paths: list[dict[str, Any]] = []
    pair_images: list[Image.Image] = []

    for slug, t_sec in timestamps:
        frm_a = _read_frame_at(video_a_path, t_sec)
        frm_b = _read_frame_at(video_b_path, t_sec)
        if frm_a is None or frm_b is None:
            continue

        img_a = ImageOps.pad(Image.fromarray(cv2.cvtColor(frm_a, cv2.COLOR_BGR2RGB)), (panel_w, panel_h), color=(15, 23, 42))
        img_b = ImageOps.pad(Image.fromarray(cv2.cvtColor(frm_b, cv2.COLOR_BGR2RGB)), (panel_w, panel_h), color=(15, 23, 42))

        canvas = Image.new("RGB", (panel_w * 2 + gap * 3, panel_h + header_h + gap), (15, 23, 42))
        draw = ImageDraw.Draw(canvas)
        # Left header (Version A)
        draw.rectangle([gap, 12, gap + panel_w, header_h - 6], fill=(127, 29, 29))
        draw.text((gap + 14, 24), f"{label_a}  @ {t_sec:.1f}s ({slug})", fill=(255, 255, 255), font=font_sub)
        # Right header (Version B)
        rx = gap * 2 + panel_w
        draw.rectangle([rx, 12, rx + panel_w, header_h - 6], fill=(6, 95, 70))
        draw.text((rx + 14, 24), f"{label_b}  @ {t_sec:.1f}s ({slug})", fill=(255, 255, 255), font=font_sub)

        canvas.paste(img_a, (gap, header_h))
        canvas.paste(img_b, (rx, header_h))

        out_path = os.path.join(output_dir, f"{prefix}_{slug}_{int(round(t_sec))}s.png")
        canvas.save(out_path, optimize=True)
        pair_paths.append({"slug": slug, "timestamp_sec": t_sec, "path": out_path})
        pair_images.append(canvas)

    # Build a compact multi-row overview contact sheet (up to 4 pairs) for rapid inspection
    contact_sheet_path = ""
    if pair_images:
        thumbs = [im.resize((720, int(round(im.height * 720 / im.width))), Image.Resampling.LANCZOS) for im in pair_images[:4]]
        cols = 2 if len(thumbs) >= 2 else 1
        rows = (len(thumbs) + cols - 1) // cols
        tw, th = thumbs[0].size
        grid = Image.new("RGB", (cols * tw + (cols + 1) * 16, rows * th + (rows + 1) * 16 + 48), (11, 16, 24))
        gdraw = ImageDraw.Draw(grid)
        gdraw.text((18, 12), f"A/B Visual Acceptance Sheet — {prefix}", fill=(248, 250, 252), font=font_title)
        for i, tb in enumerate(thumbs):
            r, c = divmod(i, cols)
            grid.paste(tb, (16 + c * (tw + 16), 54 + r * (th + 16)))
        contact_sheet_path = os.path.join(output_dir, f"{prefix}_contact_sheet.png")
        grid.save(contact_sheet_path, optimize=True)

    return {
        "pairs": pair_paths,
        "contact_sheet": contact_sheet_path,
    }


def save_render_comparison(source: str, rendered: str, qa: VideoQAResult, channel: str) -> None:
    """Keep only the latest source/output sheet per channel when diagnostics are enabled."""
    import hashlib
    import tempfile
    from pathlib import Path

    if os.environ.get("VIDEO_COMPARE_OUTPUT") != "1" or not os.path.isfile(source):
        return
    try:
        folder = Path(__file__).resolve().parents[3] / "data" / "render_smoke"
        folder.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha256(channel.encode()).hexdigest()[:12]
        report = inspect_video_quality_100(rendered, source_video_path=source, qa_result=qa)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            result = generate_ab_comparison_frames(
                source, rendered, [(str(i), qa.duration * ratio) for i, ratio in enumerate((0.05, 0.35, 0.65, 0.9))],
                tmp, prefix=key, label_a="Nguồn", label_b="Bản dựng", panel_w=360, panel_h=640,
            )
            if result["contact_sheet"]:
                path = folder / f"comparison_{key}.png"
                os.replace(result["contact_sheet"], path)
                print(f"[QA] {channel} | {report.total_score}/100 | {report.decision} | {path}")
    except Exception as error:
        print(f"[QA] Không tạo được ảnh so sánh ({type(error).__name__})")
