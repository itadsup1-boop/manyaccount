"""C05: Automatic per-scene layout planner, Smart Crop & collision-free overlay solver.

Implements the 5 deterministic layout strategies for 1080x1920 vertical news video:
  1. ``vertical_native_clean``       — Clean 9:16 native footage (no fake blur bars)
  2. ``smart_crop_single_subject``   — Single focal subject in HD landscape -> crisp tracked crop
  3. ``editorial_framed_wide``       — Wide / multi-subject landscape -> crisp dark editorial news
                                       canvas with safe-margin subject framing (0% mushy blur!)
  4. ``document_or_data_preserve``   — Dense text / document / chart footage -> 0% text cropping
  5. ``safe_stable_fallback``        — Low-res / uncertain footage -> safe editorial framing without
                                       excessive upscaling

Also solves collision-free coordinates for ``source_credit``, ``title``, and ``subtitles``
against C02-detected burned-in text boxes and TikTok UI safe zones.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

from shared.core.video.frame_detector import detect_competitor_frame_timeline
from shared.core.video.safe_zone import get_safe_zone
from shared.core.video.scene_analyzer import (
    TextBox,
    VideoVisualAnalysis,
    analyze_video_scenes,
    map_source_box_to_output,
)
from shared.core.video.source_quality import SourceQualityReport, probe_source_quality


CANVAS_W = 1080
CANVAS_H = 1920


@dataclass
class OverlayPlacement:
    source_credit_x: int = 70
    source_credit_y: int = 165
    title_y: int = 260
    title_max_width: int = 860
    subtitle_margin_v: int = 340
    occupied_output_boxes: list[list[int]] = field(default_factory=list)
    source_credit_shifted: bool = False
    subtitle_shifted: bool = False
    collision_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LayoutPlan:
    strategy: str  # one of the 5 strategies
    reason: str
    canvas_w: int = CANVAS_W
    canvas_h: int = CANVAS_H
    src_w: int = 0
    src_h: int = 0
    crop_x: int = 0
    crop_y: int = 0
    crop_w: int = 0
    crop_h: int = 0
    dst_x: int = 0
    dst_y: int = 0
    dst_w: int = CANVAS_W
    dst_h: int = CANVAS_H
    main_visual_area_ratio: float = 1.0
    blur_area_ratio: float = 0.0
    effective_upscale: float = 1.0
    subject_retention_score: float = 1.0
    use_editorial_dark_canvas: bool = False
    canvas_bg_hex: str = "0x0B1018"
    accent_hex: str = "0xE11D48"
    intro_start_sec: float = 0.0
    recommended_body_start_sec: float = 0.0
    recommended_body_end_sec: float | None = None
    duplicate_opening_avoided: bool = False
    competitor_frame_detected: bool = False
    competitor_frame_mode: str = "none"
    competitor_frame_end_sec: float | None = None
    competitor_frame_intervals: list[list[float]] = field(default_factory=list)
    requires_body_brand_frame: bool = False
    overlay: OverlayPlacement = field(default_factory=OverlayPlacement)
    scene_count: int = 0
    per_scene_strategies: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["overlay"] = self.overlay.to_dict()
        return data


def _rect_intersects(
    a: tuple[int, int, int, int],
    b: tuple[int, int, int, int],
    pad: int = 8,
) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return not (
        (ax1 + pad) <= bx0
        or (bx1 + pad) <= ax0
        or (ay1 + pad) <= by0
        or (by1 + pad) <= ay0
    )


def _even(value: int, minimum: int = 2) -> int:
    v = max(minimum, int(round(value)))
    return v - (v % 2)


def compute_safe_overlay_positions(
    occupied_output_boxes: Sequence[tuple[int, int, int, int]],
    *,
    stage_rect: tuple[int, int, int, int],
    strategy: str,
    canvas_w: int = CANVAS_W,
    canvas_h: int = CANVAS_H,
) -> OverlayPlacement:
    """Compute collision-free coordinates for source credit, headline title, and subtitles (C05)."""
    sz = get_safe_zone() or {}
    safe_left = int(sz.get("safe_left", sz.get("left_margin", 60)) or 60)
    safe_right = int(sz.get("safe_right", canvas_w - int(sz.get("right_ui_width", 170) or 170)) or 910)
    safe_top = int(sz.get("safe_top", sz.get("top_margin", 120)) or 120)
    safe_bottom = int(sz.get("safe_bottom", canvas_h - int(sz.get("bottom_ui_height", 280) or 280)) or 1640)

    dst_x, dst_y, dst_w, dst_h = stage_rect
    boxes = [tuple(int(v) for v in b) for b in occupied_output_boxes]

    # 1. Source credit candidate slots (width ~460, height ~56)
    credit_w, credit_h = 460, 56
    if strategy in {"editorial_framed_wide", "document_or_data_preserve", "safe_stable_fallback"}:
        # Place cleanly in top editorial header bar, never colliding with video stage
        credit_candidates = [
            (70, max(safe_top + 10, min(155, dst_y - 180))),
            (70, max(safe_top + 10, dst_y - 74)),
            (max(safe_left, safe_right - credit_w), max(safe_top + 10, 155)),
            (70, min(safe_bottom - 70, dst_y + dst_h + 18)),
        ]
    else:
        credit_candidates = [
            (70, 165),
            (max(safe_left, safe_right - credit_w), 165),
            (70, 260),
            (max(safe_left, safe_right - credit_w), 260),
            (70, 118),
            (70, 340),
        ]

    chosen_cx, chosen_cy = credit_candidates[0]
    credit_shifted = False
    credit_collided = True
    for idx, (cx, cy) in enumerate(credit_candidates):
        cx_c = max(safe_left, min(safe_right - credit_w, int(cx)))
        cy_c = max(safe_top, min(safe_bottom - credit_h, int(cy)))
        cand_rect = (cx_c, cy_c, cx_c + credit_w, cy_c + credit_h)
        if not any(_rect_intersects(cand_rect, ob, pad=10) for ob in boxes):
            chosen_cx, chosen_cy = cx_c, cy_c
            credit_shifted = idx > 0 or (chosen_cx != 70 or chosen_cy != 165)
            credit_collided = False
            break
    if credit_collided:
        # Pick the candidate with minimum overlap area
        best_area = 10**12
        for cx, cy in credit_candidates:
            cx_c = max(safe_left, min(safe_right - credit_w, int(cx)))
            cy_c = max(safe_top, min(safe_bottom - credit_h, int(cy)))
            area = 0
            for ob in boxes:
                ix0, iy0 = max(cx_c, ob[0]), max(cy_c, ob[1])
                ix1, iy1 = min(cx_c + credit_w, ob[2]), min(cy_c + credit_h, ob[3])
                if ix1 > ix0 and iy1 > iy0:
                    area += (ix1 - ix0) * (iy1 - iy0)
            if area < best_area:
                best_area = area
                chosen_cx, chosen_cy = cx_c, cy_c
                credit_shifted = chosen_cx != 70 or chosen_cy != 165

    # 2. Title placement
    if strategy in {"editorial_framed_wide", "document_or_data_preserve", "safe_stable_fallback"}:
        # Cleanly sits in the dedicated top editorial canvas above the video stage
        title_y = max(chosen_cy + 74, min(260, max(210, dst_y - 230)))
    else:
        title_y = 1230
        title_rect = (70, title_y, 880, title_y + 180)
        if any(_rect_intersects(title_rect, ob, pad=8) for ob in boxes):
            for alt_y in (300, 980, 1100, 1320):
                alt_rect = (70, alt_y, 880, alt_y + 180)
                if not any(_rect_intersects(alt_rect, ob, pad=8) for ob in boxes):
                    title_y = alt_y
                    break

    # 3. Subtitle MarginV (distance from bottom of 1920 canvas; ASS Alignment=2 bottom-center)
    # Safe bottom of TikTok UI is y=1640 -> minimum MarginV = 1920 - 1640 = 280
    if strategy in {"editorial_framed_wide", "document_or_data_preserve", "safe_stable_fallback"}:
        # Sit squarely in the dedicated dark canvas band below the video stage!
        stage_bottom = dst_y + dst_h
        ideal_sub_bottom_y = min(safe_bottom - 20, max(stage_bottom + 140, 1540))
        sub_margin_v = max(290, min(520, canvas_h - ideal_sub_bottom_y))
        sub_shifted = False
    else:
        # Prefer safe upper-lower-third positions (well above bottom date stamps & TikTok UI)
        # BEFORE ever considering lower MarginV bands.
        sub_candidates_mv = [530, 660, 780, 420, 880, 340]
        sub_margin_v = sub_candidates_mv[0]
        sub_shifted = False
        for idx, mv in enumerate(sub_candidates_mv):
            sub_y1 = canvas_h - mv
            sub_y0 = sub_y1 - 150
            sub_rect = (80, sub_y0, 900, sub_y1)
            if not any(_rect_intersects(sub_rect, ob, pad=10) for ob in boxes):
                sub_margin_v = mv
                sub_shifted = idx > 0
                break

    # Count any remaining collisions for transparency in QA report
    credit_rect = (chosen_cx, chosen_cy, chosen_cx + credit_w, chosen_cy + credit_h)
    sub_y1 = canvas_h - sub_margin_v
    sub_rect = (80, sub_y1 - 150, 900, sub_y1)
    collisions = sum(1 for ob in boxes if _rect_intersects(credit_rect, ob, pad=4))
    collisions += sum(1 for ob in boxes if _rect_intersects(sub_rect, ob, pad=4))

    return OverlayPlacement(
        source_credit_x=chosen_cx,
        source_credit_y=chosen_cy,
        title_y=title_y,
        title_max_width=860,
        subtitle_margin_v=sub_margin_v,
        occupied_output_boxes=[list(b) for b in boxes],
        source_credit_shifted=credit_shifted,
        subtitle_shifted=sub_shifted,
        collision_count=collisions,
    )


def _compute_subject_retention(
    scenes: Sequence[Any],
    crop_x: int,
    crop_w: int,
    src_w: int,
) -> float:
    """Fraction of detected subject boxes that remain inside the horizontal crop window."""
    if not scenes or src_w <= 0 or crop_w <= 0:
        return 1.0
    cx0 = crop_x / float(src_w)
    cx1 = (crop_x + crop_w) / float(src_w)
    kept = 0.0
    total = 0.0
    for sc in scenes:
        for box in getattr(sc, "subject_boxes", ()) or ():
            if len(box) < 4:
                continue
            bx0, bx1 = float(box[0]), float(box[2])
            bw = max(1e-4, bx1 - bx0)
            inter = max(0.0, min(cx1, bx1) - max(cx0, bx0))
            kept += inter / bw
            total += 1.0
    if total <= 0.0:
        return 1.0
    return round(min(1.0, max(0.0, kept / total)), 3)


def plan_video_layout(
    video_path: str,
    *,
    quality: SourceQualityReport | None = None,
    analysis: VideoVisualAnalysis | None = None,
    hook_duration: float = 5.0,
    body_start_sec: float = 0.0,
    channel_id: str = "",
    force_strategy: str = "",
) -> LayoutPlan:
    """Choose the optimal C05 layout strategy & geometry for a real source video."""
    q = quality or probe_source_quality(video_path)
    an = analysis or analyze_video_scenes(video_path)

    src_w = max(2, q.width or an.width or 1080)
    src_h = max(2, q.height or an.height or 1920)
    bars = q.letterbox_bars or {"top": 0, "bottom": 0, "left": 0, "right": 0}

    # Trim persistent black letterbox/pillarbox bars from source coordinates first
    clean_x = min(bars.get("left", 0), src_w // 4)
    clean_y = min(bars.get("top", 0), src_h // 4)
    clean_w = _even(max(64, src_w - clean_x - min(bars.get("right", 0), src_w // 4)))
    clean_h = _even(max(64, src_h - clean_y - min(bars.get("bottom", 0), src_h // 4)))
    clean_aspect = clean_w / float(max(1, clean_h))

    # Channel accent palette (editorial consistency per channel)
    accent_map = {
        "adsupnews": "0xE11D48",       # Breaking crimson
        "adsup_sport": "0x10B981",     # Sport emerald
        "gbn.car.24h": "0xF59E0B",     # Auto amber
        "taichinh24444h": "0x2563EB",  # Finance royal blue
        "showbiz124h": "0xEC4899",     # Showbiz magenta
        "tintucthammy24h": "0xA855F7", # Beauty violet
    }
    accent_hex = accent_map.get(str(channel_id or "").strip().lstrip("@").lower(), "0xE11D48")

    # Classify each scene individually for auditability
    per_scene: list[dict[str, Any]] = []
    for sc in an.scenes:
        if clean_aspect <= 0.72:
            sc_strat = "vertical_native_clean"
        elif sc.is_document_or_data:
            sc_strat = "document_or_data_preserve"
        elif sc.subject_count == 1 and sc.subject_span_x <= 0.44 and clean_h >= 720:
            sc_strat = "smart_crop_single_subject"
        else:
            sc_strat = "editorial_framed_wide"
        per_scene.append(
            {
                "scene_index": sc.index,
                "start_sec": sc.start_sec,
                "end_sec": sc.end_sec,
                "strategy": sc_strat,
                "subject_count": sc.subject_count,
                "subject_span_x": sc.subject_span_x,
                "centroid_x": sc.primary_centroid_x,
            }
        )

    # Decide overall video-stage strategy (respecting force_strategy override if provided)
    if force_strategy in {
        "vertical_native_clean",
        "smart_crop_single_subject",
        "editorial_framed_wide",
        "document_or_data_preserve",
        "safe_stable_fallback",
    }:
        strategy = force_strategy
        reason = f"forced_strategy:{force_strategy}"
    elif clean_aspect <= 0.72:
        strategy = "vertical_native_clean"
        reason = f"Nguồn dọc chuẩn ({clean_w}x{clean_h}, ratio={clean_aspect:.2f}) → giữ toàn khung 9:16 sắc nét, không blur."
    elif an.is_document_heavy:
        strategy = "document_or_data_preserve"
        reason = "Phát hiện nội dung văn bản/số liệu dày đặc → bảo toàn 100% khung hình, không crop mất chữ."
    elif min(clean_w, clean_h) < 480 or q.quality_score < 50:
        strategy = "safe_stable_fallback"
        reason = f"Nguồn độ phân giải thấp/mềm ({clean_w}x{clean_h}, score={q.quality_score}) → khung biên tập an toàn, tránh phóng vỡ."
    elif (
        an.overall_subject_span_x > 0.0
        and an.overall_subject_span_x <= 0.42
        and clean_h >= 900
        and q.upscale_factor_smart_crop <= 1.80
        and not an.has_middle_text
    ):
        strategy = "smart_crop_single_subject"
        reason = (
            f"Nguồn ngang HD ({clean_w}x{clean_h}) có 1 cụm chủ thể gọn (span_x={an.overall_subject_span_x:.2f}) "
            "→ Smart Crop bám chủ thể lấp đầy khung dọc."
        )
    else:
        strategy = "editorial_framed_wide"
        reason = (
            f"Nguồn ngang góc rộng/nhiều chủ thể ({clean_w}x{clean_h}, span_x={an.overall_subject_span_x:.2f}) "
            "→ Bố cục Editorial Dark Canvas không nền blur nhòe, phóng khung an toàn giữ đủ chủ thể."
        )

    # Compute exact crop & destination stage coordinates for 1080x1920
    use_dark_canvas = False
    if strategy == "vertical_native_clean":
        crop_x, crop_y, crop_w, crop_h = clean_x, clean_y, clean_w, clean_h
        # Fit crisply to 1080x1920 (cover slight aspect variance without black edges)
        target_ratio = CANVAS_W / float(CANVAS_H)
        if clean_aspect > target_ratio * 1.04:
            new_cw = _even(int(round(clean_h * target_ratio)))
            cx_center = clean_x + int(round(clean_w * an.overall_centroid_x))
            crop_x = max(clean_x, min(clean_x + clean_w - new_cw, cx_center - new_cw // 2))
            crop_w = new_cw
        dst_x, dst_y, dst_w, dst_h = 0, 0, CANVAS_W, CANVAS_H
        eff_upscale = max(dst_w / float(crop_w), dst_h / float(crop_h))

    elif strategy == "smart_crop_single_subject":
        # Smart crop: crop a crisp ~0.64 aspect window (or 9:16 if >=1080p) centered on focal subject
        desired_crop_aspect = 0.62 if clean_h >= 1000 else 0.72
        crop_h = clean_h
        crop_w = _even(min(clean_w, int(round(clean_h * desired_crop_aspect))))
        cx_center = clean_x + int(round(clean_w * an.overall_centroid_x))
        crop_x = _even(max(clean_x, min(clean_x + clean_w - crop_w, cx_center - crop_w // 2)), minimum=0)
        crop_y = clean_y
        # Guarantee subject retention >= 0.85; if too tight, widen crop smoothly
        if _compute_subject_retention(an.scenes, crop_x, crop_w, src_w) < 0.85:
            crop_w = _even(min(clean_w, int(round(clean_w * 0.78))))
            crop_x = _even(max(clean_x, min(clean_x + clean_w - crop_w, cx_center - crop_w // 2)), minimum=0)
        dst_w = CANVAS_W
        dst_h = _even(min(CANVAS_H, int(round(dst_w * (crop_h / float(crop_w))))))
        if dst_h >= CANVAS_H - 120:
            dst_h = CANVAS_H
            dst_y = 0
            use_dark_canvas = False
        else:
            use_dark_canvas = True
            dst_y = _even(max(180, (CANVAS_H - dst_h) // 2 - 40))
        dst_x = 0
        eff_upscale = max(dst_w / float(crop_w), dst_h / float(crop_h))

    elif strategy == "editorial_framed_wide":
        use_dark_canvas = True
        # Intelligent safe-margin reframe: trim empty horizontal side margins when subjects fit cleanly
        # so the main video stage grows from tiny 608px (31.7%) up to 800-880px (42-46%) WITHOUT cutting subjects!
        span_x = an.overall_subject_span_x
        if span_x > 0.0 and span_x <= 0.68 and not an.has_middle_text:
            # Target ~4:3 to 1.35:1 crop (1440x1080 on 1080p -> 1080x810 output = 0.75x downscale = RAZOR SHARP!)
            desired_w = int(round(clean_w * max(0.74, min(0.88, span_x + 0.24))))
        else:
            # Wide edge-to-edge subjects: gentle 6% side trim max or full width so ZERO subjects are clipped
            desired_w = int(round(clean_w * 0.90)) if clean_w >= 1280 else clean_w
        crop_w = _even(min(clean_w, max(int(clean_h * 1.25), desired_w)))
        crop_h = clean_h
        cx_center = clean_x + int(round(clean_w * an.overall_centroid_x))
        crop_x = _even(max(clean_x, min(clean_x + clean_w - crop_w, cx_center - crop_w // 2)), minimum=0)
        crop_y = clean_y

        # Verify subject retention >= 0.90 AND never slice halfway through an edge text/logo box!
        slices_edge_text = any(
            (tb.x0 * src_w < crop_x < tb.x1 * src_w)
            or (tb.x0 * src_w < (crop_x + crop_w) < tb.x1 * src_w)
            for tb in an.global_text_boxes
        )
        if slices_edge_text or _compute_subject_retention(an.scenes, crop_x, crop_w, src_w) < 0.90:
            crop_w = clean_w
            crop_x = clean_x

        dst_w = CANVAS_W
        dst_h = _even(min(940, int(round(dst_w * (crop_h / float(crop_w))))))
        # Place stage centrally in the sweet spot [500..1360] leaving crisp room for top headline & bottom subtitles!
        dst_x = 0
        dst_y = _even(max(440, min(580, (CANVAS_H - dst_h) // 2 - 40)))
        eff_upscale = max(dst_w / float(crop_w), dst_h / float(crop_h))

    else:
        # document_or_data_preserve OR safe_stable_fallback: 0% crop, full preservation
        use_dark_canvas = True
        crop_x, crop_y, crop_w, crop_h = clean_x, clean_y, clean_w, clean_h
        max_w = CANVAS_W if strategy == "document_or_data_preserve" else min(CANVAS_W, int(round(clean_w * 1.45)))
        dst_w = _even(min(CANVAS_W, max(720, max_w)))
        dst_h = _even(min(1080, int(round(dst_w * (crop_h / float(crop_w))))))
        dst_x = _even((CANVAS_W - dst_w) // 2, minimum=0)
        dst_y = _even(max(440, (CANVAS_H - dst_h) // 2 - 40))
        eff_upscale = max(dst_w / float(crop_w), dst_h / float(crop_h))

    main_area_ratio = round((dst_w * dst_h) / float(CANVAS_W * CANVAS_H), 4)
    subject_ret = _compute_subject_retention(an.scenes, crop_x, crop_w, src_w)

    # C02/A04 defense-in-depth: ALWAYS detect competitor frame intervals directly on the source video
    # so competitor intro/outro/full-duration frames NEVER leak into the rendered body!
    src_dur = q.duration_sec or an.duration_sec
    rec_body_start = max(0.0, float(body_start_sec or 0.0))
    rec_body_end: float | None = None
    comp_detected = False
    comp_mode = "none"
    comp_end_sec: float | None = None
    comp_intervals: list[list[float]] = []
    requires_brand_frame = False

    if video_path and os.path.isfile(video_path):
        try:
            fd = detect_competitor_frame_timeline(video_path)
            if fd.has_frame and fd.confidence >= 0.55:
                comp_detected = True
                comp_mode = str(getattr(fd, "frame_mode", "intro_only") or "intro_only")
                comp_intervals = [[round(float(s), 3), round(float(e), 3)] for s, e in (fd.intervals or ())]
                comp_end_sec = fd.intro_frame_end_sec
                if fd.full_frame_mode or (
                    comp_end_sec is not None and src_dur > 0 and (comp_end_sec + 0.35) >= src_dur * (2.0 / 3.0)
                ):
                    comp_mode = "full_duration"
                    requires_brand_frame = True
                else:
                    if comp_end_sec is not None and comp_end_sec > 0.0:
                        safe_cut = round(min(max(0.0, src_dur - 1.5), float(comp_end_sec) + 0.15), 3)
                        if safe_cut > rec_body_start:
                            rec_body_start = safe_cut
                    # Trim trailing outro competitor frame if present in the final 35% of the video
                    for iv_s, iv_e in comp_intervals:
                        if src_dur > 0 and iv_s >= max(rec_body_start + 3.0, src_dur * 0.65) and iv_e >= src_dur - 1.5:
                            rec_body_end = round(max(rec_body_start + 2.0, iv_s - 0.15), 3)
                            break
        except Exception:
            pass

    # Filter C02 text boxes to the CLEAN body region (ignore boxes from discarded competitor intro frames!)
    body_text_boxes: list[TextBox] = []
    if comp_detected and rec_body_start > 0.5 and an.scenes:
        clean_scenes = [sc for sc in an.scenes if sc.end_sec > rec_body_start + 0.5]
        for sc in clean_scenes:
            for tb_dict in sc.text_boxes or ():
                if isinstance(tb_dict, Mapping):
                    body_text_boxes.append(
                        TextBox(
                            x0=float(tb_dict.get("x0", 0.0)),
                            y0=float(tb_dict.get("y0", 0.0)),
                            x1=float(tb_dict.get("x1", 0.0)),
                            y1=float(tb_dict.get("y1", 0.0)),
                            band=str(tb_dict.get("band", "middle")),
                            confidence=float(tb_dict.get("confidence", 0.5)),
                            persistence=1.0,
                        )
                    )
    effective_text_boxes = body_text_boxes if body_text_boxes else list(an.global_text_boxes)

    # Map C02 detected source text boxes into 1080x1920 output coordinates
    occupied_out: list[tuple[int, int, int, int]] = []
    for tb in effective_text_boxes:
        mapped = map_source_box_to_output(
            (tb.x0, tb.y0, tb.x1, tb.y1),
            src_w=src_w,
            src_h=src_h,
            crop_rect_px=(crop_x, crop_y, crop_w, crop_h),
            dst_rect_px=(dst_x, dst_y, dst_w, dst_h),
        )
        if mapped is not None:
            occupied_out.append(mapped)

    overlay = compute_safe_overlay_positions(
        occupied_out,
        stage_rect=(dst_x, dst_y, dst_w, dst_h),
        strategy=strategy,
    )

    # C06: Choose clean non-repeating intro highlight strictly OUTSIDE competitor frame intervals!
    clean_end = rec_body_end if rec_body_end is not None else src_dur
    clean_span = max(0.0, clean_end - rec_body_start)
    intro_start = rec_body_start
    dup_avoided = False
    if clean_span > (hook_duration + 4.5):
        # Prefer a strong highlight scene well AFTER rec_body_start so intro & body opening never duplicate
        clean_later_scenes = [
            sc
            for sc in an.scenes
            if sc.start_sec >= (rec_body_start + max(hook_duration + 0.5, 4.0))
            and (sc.start_sec + hook_duration) <= (clean_end - 0.8)
        ]
        if clean_later_scenes:
            best_hl = max(clean_later_scenes, key=lambda s: s.visual_interest_score)
            intro_start = round(float(best_hl.start_sec), 3)
            dup_avoided = True
        else:
            # Pick a clean mid-body timestamp strictly past rec_body_start + hook_duration
            mid_pick = round(rec_body_start + max(hook_duration + 1.0, clean_span * 0.40), 3)
            if mid_pick + hook_duration <= clean_end - 0.5:
                intro_start = mid_pick
                dup_avoided = True
            elif rec_body_start <= 0.001:
                rec_body_start = round(min(hook_duration, src_dur * 0.25), 3)
                intro_start = 0.0
                dup_avoided = True
    elif comp_detected and rec_body_start > 0.0:
        # Short clean tail after stripping competitor frame: still keep intro clean past competitor frame
        intro_start = rec_body_start

    return LayoutPlan(
        strategy=strategy,
        reason=reason,
        canvas_w=CANVAS_W,
        canvas_h=CANVAS_H,
        src_w=src_w,
        src_h=src_h,
        crop_x=crop_x,
        crop_y=crop_y,
        crop_w=crop_w,
        crop_h=crop_h,
        dst_x=dst_x,
        dst_y=dst_y,
        dst_w=dst_w,
        dst_h=dst_h,
        main_visual_area_ratio=main_area_ratio,
        blur_area_ratio=0.0,
        effective_upscale=round(eff_upscale, 3),
        subject_retention_score=subject_ret,
        use_editorial_dark_canvas=use_dark_canvas,
        canvas_bg_hex="0x0B1018",
        accent_hex=accent_hex,
        intro_start_sec=intro_start,
        recommended_body_start_sec=rec_body_start,
        recommended_body_end_sec=rec_body_end,
        duplicate_opening_avoided=dup_avoided,
        competitor_frame_detected=comp_detected,
        competitor_frame_mode=comp_mode,
        competitor_frame_end_sec=comp_end_sec,
        competitor_frame_intervals=comp_intervals,
        requires_body_brand_frame=requires_brand_frame,
        overlay=overlay,
        scene_count=len(an.scenes),
        per_scene_strategies=per_scene,
    )


def build_layout_video_filter_chain(
    plan: LayoutPlan,
    *,
    input_label: str = "[0:v]",
    output_label: str = "[bg]",
    eq_filter: str = "",
    apply_crisp_unsharp: bool = True,
    dst_y_override: int | None = None,
) -> list[str]:
    """Generate clean FFmpeg filtergraph nodes implementing a C05 LayoutPlan (0% mushy blur)."""
    sharp = ",unsharp=3:3:0.35:3:3:0.0" if apply_crisp_unsharp else ""
    crop_step = f"crop={plan.crop_w}:{plan.crop_h}:{plan.crop_x}:{plan.crop_y}"
    scale_step = f"scale={plan.dst_w}:{plan.dst_h}:flags=lanczos"

    if not plan.use_editorial_dark_canvas and plan.dst_w == plan.canvas_w and plan.dst_h == plan.canvas_h:
        return [
            f"{input_label}{crop_step},{scale_step}{eq_filter}{sharp},setsar=1{output_label}"
        ]

    eff_dst_y = _even(
        max(0, min(plan.canvas_h - plan.dst_h, int(dst_y_override)))
        if dst_y_override is not None
        else plan.dst_y,
        minimum=0,
    )
    # Crisp dark editorial studio canvas + subtle hairline accent divider above/below video stage
    top_accent_y = max(0, eff_dst_y - 4)
    bot_accent_y = min(plan.canvas_h - 4, eff_dst_y + plan.dst_h)
    return [
        f"{input_label}{crop_step},{scale_step}{eq_filter}{sharp},setsar=1[fg_stage]",
        (
            f"[fg_stage]pad={plan.canvas_w}:{plan.canvas_h}:{plan.dst_x}:{eff_dst_y}:color={plan.canvas_bg_hex},"
            f"drawbox=x=0:y={top_accent_y}:w={plan.canvas_w}:h=4:color={plan.accent_hex}@0.90:t=fill,"
            f"drawbox=x=0:y={bot_accent_y}:w={plan.canvas_w}:h=3:color=0x334155@0.85:t=fill"
            f"{output_label}"
        ),
    ]
