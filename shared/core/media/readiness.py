"""Beat asset readiness gate, visual_plan builder, and pre-render schema validator (P4 #21-#22)."""

from __future__ import annotations

import os
from typing import Any, Mapping, Sequence

from shared.core.media.brief_builder import (
    _norm_lower,
    build_visual_search_brief,
    is_visual_search_brief_complete,
)
from shared.core.media.constants import (
    APPROVED_MEDIA_RIGHTS,
    BLOCKING_ASSET_STATUSES,
    DEFAULT_SAFE_BOX,
    INTENTIONAL_GRAPHIC_KINDS,
    VALID_ASSET_STATUSES,
    VALID_CAMERA_MOTIONS,
    VALID_CAPTION_REGIONS,
    VALID_CROP_MODES,
    VALID_FALLBACK_PLANS,
    VALID_RIGHTS_STATUSES,
    VALID_VISUAL_ROLES,
    VISUAL_PLAN_SCHEMA_VERSION,
    _GRAPHIC_PREFIX_RE,
)
from shared.core.media.photo_filter import _normalize_candidate_rights_status
from shared.core.media.query_builder import (
    generate_search_queries_from_brief,
    is_vague_or_long_query,
)

# ═══════════════════════ #21: asset_status & media_required Gate ═══════════════════════


def is_intentional_text_only_beat(beat: Mapping[str, Any]) -> bool:
    """Return True ONLY when scene design explicitly allows text-only/graphic card."""
    if bool(beat.get("text_only_allowed")):
        return True
    if str(beat.get("asset_status") or "").strip().lower() == "text_only_intentional":
        return True
    kind = str(beat.get("kind") or "").strip().lower()
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return True
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping):
        if str(vp.get("visual_role") or "").strip().lower() in INTENTIONAL_GRAPHIC_KINDS:
            return True
        if str(vp.get("fallback_plan") or "").strip().lower().startswith("intentional_"):
            return True
    vq = str(beat.get("visual_query") or "").strip()
    if _GRAPHIC_PREFIX_RE.match(vq):
        return True
    return False


def resolve_beat_asset_status(
    beat: Mapping[str, Any],
    *,
    asset_exists: bool | None = None,
    filter_passed: bool | None = None,
) -> str:
    """Determine canonical asset_status for a beat."""
    if is_intentional_text_only_beat(beat):
        return "text_only_intentional"

    if filter_passed is False:
        return "rejected"

    kind = str(beat.get("kind") or "").strip().lower()
    has_asset_ref = bool(
        beat.get("asset_id")
        or (isinstance(beat.get("selected"), Mapping) and beat["selected"].get("asset_url"))
        or (
            isinstance(beat.get("visual_plan"), Mapping)
            and isinstance(beat["visual_plan"].get("selected_asset"), Mapping)
            and (
                beat["visual_plan"]["selected_asset"].get("asset_id")
                or beat["visual_plan"]["selected_asset"].get("local_path")
            )
        )
    )

    if kind == "no_asset_found":
        reason = str(beat.get("reason") or "").lower()
        if any(tok in reason for tok in ("watermark", "vision", "ai_3d", "sharpness", "blurry", "resolution", "rights", "filter", "country", "rejected")):
            return "rejected"
        return "media_required"

    if has_asset_ref:
        if asset_exists is False:
            return "media_required"
        return "ready"

    explicit = str(beat.get("asset_status") or "").strip().lower()
    if explicit in VALID_ASSET_STATUSES:
        return explicit
    return "missing"


def evaluate_job_media_readiness(
    media_plan: Mapping[str, Any] | None,
    *,
    storyboard: Mapping[str, Any] | None = None,
    manifest: Sequence[Mapping[str, Any]] | None = None,
    job_dir: str | None = None,
) -> dict[str, Any]:
    """Evaluate whether all beats requiring real media have valid assets (#21).

    If ANY beat requires real media and lacks a valid passing asset, returns
    ``ready_to_render=False`` and ``job_status="media_required"`` so render is blocked.
    """
    plan_beats = list((media_plan or {}).get("beats") or [])
    sb_beats = list((storyboard or {}).get("beats") or [])
    manifest_by_id = {
        str(item.get("asset_id") or ""): item
        for item in (manifest or [])
        if isinstance(item, Mapping) and item.get("asset_id")
    }
    sb_by_num = {
        int(b.get("beat_number") or i + 1): b
        for i, b in enumerate(sb_beats)
        if isinstance(b, Mapping)
    }

    missing_beats: list[int] = []
    rejected_beats: list[int] = []
    intentional_beats: list[int] = []
    ready_beats: list[int] = []
    beat_statuses: list[dict[str, Any]] = []

    for idx, entry in enumerate(plan_beats, start=1):
        if not isinstance(entry, Mapping):
            continue
        beat_num = int(entry.get("beat_number") or idx)
        merged = dict(sb_by_num.get(beat_num) or {})
        merged.update(entry)

        intentional = is_intentional_text_only_beat(merged)
        asset_id = str(merged.get("asset_id") or "").strip()
        asset_exists: bool | None = None
        filter_passed: bool | None = None
        if asset_id and manifest_by_id:
            rec = manifest_by_id.get(asset_id)
            if rec is None:
                asset_exists = False
            else:
                vc = rec.get("vision_check")
                if isinstance(vc, Mapping) and (
                    bool(vc.get("skipped"))
                    or vc.get("verified") is False
                    or str(vc.get("status") or "").strip().lower() == "unverified"
                    or vc.get("passed") is False
                ):
                    filter_passed = False
                    merged = dict(merged)
                    merged["reason"] = str(merged.get("reason") or f"vision_unverified:{vc.get('reason', '')}")
                if job_dir:
                    local_rel = str(rec.get("local_path") or "")
                    full = local_rel if os.path.isabs(local_rel) else os.path.join(job_dir, local_rel)
                    asset_exists = bool(local_rel and os.path.isfile(full))
                else:
                    asset_exists = True

        status = resolve_beat_asset_status(merged, asset_exists=asset_exists, filter_passed=filter_passed)
        requires_real = not intentional

        if status == "text_only_intentional":
            intentional_beats.append(beat_num)
        elif status == "ready":
            ready_beats.append(beat_num)
        elif status == "rejected":
            rejected_beats.append(beat_num)
            missing_beats.append(beat_num)
        else:
            missing_beats.append(beat_num)

        beat_statuses.append({
            "beat_number": beat_num,
            "asset_status": status,
            "requires_real_media": requires_real,
            "text_only_allowed": intentional,
            "asset_id": asset_id or None,
            "reason": str(merged.get("reason") or ""),
        })

    ready_to_render = len(missing_beats) == 0 and len(beat_statuses) > 0
    job_status = "ready" if ready_to_render else "media_required"
    message = (
        "Tất cả beat đều đã đủ media hợp lệ để render."
        if ready_to_render
        else (
            f"Chặn render (media_required): các beat {missing_beats} yêu cầu ảnh/video thật "
            "nhưng chưa có asset đạt chuẩn. Hãy tìm lại ảnh hoặc chọn media thủ công."
        )
    )
    return {
        "ready_to_render": ready_to_render,
        "job_status": job_status,
        "missing_media_beats": missing_beats,
        "rejected_media_beats": rejected_beats,
        "intentional_text_only_beats": intentional_beats,
        "ready_media_beats": ready_beats,
        "beat_statuses": beat_statuses,
        "action_required": "none" if ready_to_render else "retry_search_or_manual_select",
        "message": message,
    }


# ═══════════════════════ #22: Complete 8-Field visual_plan & Schema Validator ═══════════════════════


def _infer_visual_role(beat: Mapping[str, Any], kind: str) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("visual_role") or "") in VALID_VISUAL_ROLES:
        return str(vp["visual_role"])
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return kind
    role = str(beat.get("role") or "development").strip().lower()
    mapping = {
        "hook": "establishing",
        "context": "context_broll",
        "evidence": "evidence_photo",
        "fact": "evidence_photo",
        "development": "action_broll",
        "payoff": "closing_shot",
        "cta": "closing_shot",
    }
    return mapping.get(role, "action_broll")


def _infer_crop_mode(beat: Mapping[str, Any], kind: str, manifest_record: Mapping[str, Any] | None = None) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("crop_mode") or "") in VALID_CROP_MODES:
        return str(vp["crop_mode"])
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return "full_canvas_card"
    text_blob = _norm_lower(
        f"{beat.get('visual_query', '')} {(beat.get('visual_search_brief') or {}).get('subject', '') if isinstance(beat.get('visual_search_brief'), Mapping) else ''}"
    )
    if any(tok in text_blob for tok in ("bac si", "ca si", "nhan vat", "nguoi", "portrait", "face", "canh sat", "hoc sinh", "ceo", "chu tich", "dien vien")):
        return "face_safe_crop"
    if manifest_record:
        w = int(manifest_record.get("width") or 0)
        h = int(manifest_record.get("height") or 0)
        if w > 0 and h > 0 and (w / float(h)) >= 1.75:
            return "fit_blur_bg"
    return "cover_9_16_center"


def _infer_camera_motion(
    beat: Mapping[str, Any],
    kind: str,
    manifest_record: Mapping[str, Any] | None = None,
) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("camera_motion") or "") in VALID_CAMERA_MOTIONS:
        return str(vp["camera_motion"])
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return "static"
    motion = str(beat.get("motion") or "").strip().lower()
    alias = {
        "static": "static",
        "slow_push_in": "slow_push_in",
        "push_in": "slow_push_in",
        "ken_burns": "slow_push_in",
        "zoom_in": "slow_push_in",
        "slow_pull_out": "slow_pull_out",
        "pull_out": "slow_pull_out",
        "zoom_out": "slow_pull_out",
        "pan_left": "pan_left",
        "pan_right": "pan_right",
    }
    if motion in alias:
        return alias[motion]
    media_type = str((manifest_record or {}).get("media_type") or beat.get("media_type") or "").strip().lower()
    return "static" if media_type == "video" else "slow_push_in"


def _infer_caption_zone(beat: Mapping[str, Any], kind: str, safe_box: Mapping[str, int] | None = None) -> dict[str, Any]:
    box = dict(safe_box or DEFAULT_SAFE_BOX)
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and isinstance(vp.get("caption_zone"), Mapping):
        existing_region = str(vp["caption_zone"].get("region") or "").strip()
        if existing_region in VALID_CAPTION_REGIONS:
            existing_box = vp["caption_zone"].get("safe_box")
            return {
                "region": existing_region,
                "safe_box": dict(existing_box) if isinstance(existing_box, Mapping) else box,
            }
    if kind in INTENTIONAL_GRAPHIC_KINDS:
        return {"region": "center_card", "safe_box": box}
    role = str(beat.get("role") or "").strip().lower()
    if role == "hook" or int(beat.get("beat_number") or 0) == 1:
        return {"region": "upper_safe", "safe_box": box}
    return {"region": "lower_third_safe", "safe_box": box}


def _infer_fallback_plan(beat: Mapping[str, Any], kind: str) -> str:
    vp = beat.get("visual_plan")
    if isinstance(vp, Mapping) and str(vp.get("fallback_plan") or "") in VALID_FALLBACK_PLANS:
        return str(vp["fallback_plan"])
    if kind == "data_graphic":
        return "intentional_data_graphic"
    if kind == "map_graphic":
        return "intentional_map_graphic"
    if kind == "quote_card":
        return "intentional_quote_card"
    if kind == "fact_card":
        return "intentional_fact_card"
    return "retry_search_then_media_required"


def build_beat_visual_plan(
    beat: Mapping[str, Any],
    *,
    kind: str = "broll",
    manifest_record: Mapping[str, Any] | None = None,
    safe_box: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build complete 8-field visual_plan for a beat (#22)."""
    clean_kind = str(kind or beat.get("kind") or "broll").strip().lower()
    intentional = clean_kind in INTENTIONAL_GRAPHIC_KINDS or is_intentional_text_only_beat(beat)
    if intentional and clean_kind not in INTENTIONAL_GRAPHIC_KINDS:
        clean_kind = "fact_card"

    visual_role = _infer_visual_role(beat, clean_kind)
    crop_mode = _infer_crop_mode(beat, clean_kind, manifest_record)
    camera_motion = _infer_camera_motion(beat, clean_kind, manifest_record)
    caption_zone = _infer_caption_zone(beat, clean_kind, safe_box)
    fallback_plan = _infer_fallback_plan(beat, clean_kind)

    selected_asset: dict[str, Any] | None = None
    source: dict[str, Any] = {"provider": "intentional_graphic" if intentional else "unassigned", "source_name": "", "page_url": ""}
    rights_status = "intentional_graphic" if intentional else "pending_selection"

    if manifest_record:
        selected_asset = {
            "asset_id": str(manifest_record.get("asset_id") or beat.get("asset_id") or ""),
            "local_path": str(manifest_record.get("local_path") or ""),
            "asset_url": str(manifest_record.get("asset_url") or ""),
            "media_type": str(manifest_record.get("media_type") or "photo"),
        }
        source = {
            "provider": str(manifest_record.get("provider") or "unknown"),
            "source_name": str(manifest_record.get("license_source") or manifest_record.get("source_name") or manifest_record.get("provider") or ""),
            "page_url": str(manifest_record.get("page_url") or manifest_record.get("source_url") or manifest_record.get("asset_url") or ""),
        }
        rights_status = _normalize_candidate_rights_status(manifest_record)
    elif isinstance(beat.get("selected"), Mapping) and beat["selected"].get("asset_url"):
        sel = beat["selected"]
        selected_asset = {
            "asset_id": str(beat.get("asset_id") or sel.get("provider_asset_id") or ""),
            "local_path": str(sel.get("local_path") or ""),
            "asset_url": str(sel.get("asset_url") or ""),
            "media_type": str(sel.get("media_type") or "photo"),
        }
        source = {
            "provider": str(sel.get("provider") or "unknown"),
            "source_name": str(sel.get("license_source") or sel.get("provider") or ""),
            "page_url": str(sel.get("page_url") or sel.get("asset_url") or ""),
        }
        rights_status = _normalize_candidate_rights_status(sel)
    elif isinstance(beat.get("visual_plan"), Mapping):
        vp_old = beat["visual_plan"]
        if isinstance(vp_old.get("selected_asset"), Mapping):
            selected_asset = dict(vp_old["selected_asset"])
        if isinstance(vp_old.get("source"), Mapping):
            source = dict(vp_old["source"])
        if str(vp_old.get("rights_status") or "") in VALID_RIGHTS_STATUSES:
            rights_status = str(vp_old["rights_status"])

    return {
        "visual_role": visual_role,
        "selected_asset": selected_asset,
        "source": source,
        "rights_status": rights_status,
        "crop_mode": crop_mode,
        "camera_motion": camera_motion,
        "caption_zone": caption_zone,
        "fallback_plan": fallback_plan,
    }


def validate_visual_plan_schema(
    plan_or_document: Mapping[str, Any],
    *,
    require_media_ready: bool = True,
    job_dir: str | None = None,
) -> dict[str, Any]:
    """Strict pre-render schema validation for all beats (#18-#22).

    Validates:
    - Every beat has a complete 8-field ``visual_search_brief``.
    - Media beats have 3-5 concise, non-vague ``asset_search_queries``.
    - Every beat has a valid ``asset_status``.
    - Every beat has a complete 8-field ``visual_plan`` (`visual_role`, `selected_asset`,
      `source`, `rights_status`, `crop_mode`, `camera_motion`, `caption_zone`, `fallback_plan`).
    - When ``require_media_ready=True``, blocks if any beat requiring real media is not
      ``ready`` or lacks a selected asset with approved rights (job_status -> ``media_required``).
    """
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    missing_media_beats: list[int] = []

    if not isinstance(plan_or_document, Mapping):
        return {
            "passed": False,
            "job_status": "invalid_schema",
            "beat_count": 0,
            "missing_media_beats": [],
            "errors": [{"code": "SCHEMA_NOT_OBJECT", "beat_number": None, "message": "Visual plan phải là JSON object."}],
            "warnings": [],
        }

    beats = plan_or_document.get("beats")
    if not isinstance(beats, list) or not beats:
        return {
            "passed": False,
            "job_status": "invalid_schema",
            "beat_count": 0,
            "missing_media_beats": [],
            "errors": [{"code": "BEATS_EMPTY", "beat_number": None, "message": "Danh sách beats rỗng."}],
            "warnings": [],
        }

    def _err(code: str, beat_num: int, message: str) -> None:
        errors.append({"code": code, "beat_number": beat_num, "message": message})

    def _warn(code: str, beat_num: int, message: str) -> None:
        warnings.append({"code": code, "beat_number": beat_num, "message": message})

    for idx, beat in enumerate(beats, start=1):
        if not isinstance(beat, Mapping):
            _err("BEAT_NOT_OBJECT", idx, f"Beat #{idx} không phải object.")
            continue
        beat_num = int(beat.get("beat_number") or idx)

        # #18 visual_search_brief check
        brief = beat.get("visual_search_brief")
        brief_ok, brief_missing = is_visual_search_brief_complete(brief)
        if not brief_ok:
            _err(
                "VISUAL_SEARCH_BRIEF_INCOMPLETE",
                beat_num,
                f"Beat #{beat_num} thiếu trường trong visual_search_brief: {', '.join(brief_missing)}.",
            )

        # #21 asset_status check
        asset_status = str(beat.get("asset_status") or "").strip().lower()
        if asset_status not in VALID_ASSET_STATUSES:
            _err(
                "ASSET_STATUS_INVALID",
                beat_num,
                f"Beat #{beat_num} có asset_status không hợp lệ: '{asset_status}'.",
            )

        intentional = is_intentional_text_only_beat(beat)

        # #19 search queries check (3-5 short queries for media beats)
        queries = beat.get("asset_search_queries")
        if not intentional:
            if not isinstance(queries, list) or not (3 <= len(queries) <= 5):
                _err(
                    "SEARCH_QUERIES_COUNT_INVALID",
                    beat_num,
                    f"Beat #{beat_num} cần 3-5 asset_search_queries (hiện có {len(queries) if isinstance(queries, list) else 0}).",
                )
            else:
                long_qs = [q for q in queries if is_vague_or_long_query(str(q or ""))]
                if long_qs:
                    _warn(
                        "SEARCH_QUERY_LONG_OR_VAGUE",
                        beat_num,
                        f"Beat #{beat_num} có truy vấn quá dài hoặc mơ hồ: {long_qs[0][:70]}",
                    )

        # #22 8-field visual_plan check
        vp = beat.get("visual_plan")
        if not isinstance(vp, Mapping):
            _err("VISUAL_PLAN_MISSING", beat_num, f"Beat #{beat_num} thiếu trường visual_plan.")
            continue

        if str(vp.get("visual_role") or "") not in VALID_VISUAL_ROLES:
            _err("VISUAL_ROLE_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai visual_role.")

        if str(vp.get("crop_mode") or "") not in VALID_CROP_MODES:
            _err("CROP_MODE_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai crop_mode.")

        if str(vp.get("camera_motion") or "") not in VALID_CAMERA_MOTIONS:
            _err("CAMERA_MOTION_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai camera_motion.")

        cz = vp.get("caption_zone")
        if not isinstance(cz, Mapping) or str(cz.get("region") or "") not in VALID_CAPTION_REGIONS:
            _err("CAPTION_ZONE_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai caption_zone.")

        if str(vp.get("fallback_plan") or "") not in VALID_FALLBACK_PLANS:
            _err("FALLBACK_PLAN_INVALID", beat_num, f"Beat #{beat_num} thiếu/sai fallback_plan.")

        source = vp.get("source")
        if not isinstance(source, Mapping) or not str(source.get("provider") or "").strip():
            _err("SOURCE_INVALID", beat_num, f"Beat #{beat_num} thiếu source.provider trong visual_plan.")

        rights_status = str(vp.get("rights_status") or "").strip().lower()
        if rights_status not in VALID_RIGHTS_STATUSES:
            _err("RIGHTS_STATUS_INVALID", beat_num, f"Beat #{beat_num} có rights_status không hợp lệ: '{rights_status}'.")

        # #21 Pre-render media_required enforcement
        if require_media_ready and not intentional:
            sel = vp.get("selected_asset")
            has_selected = isinstance(sel, Mapping) and bool(sel.get("asset_id") or sel.get("local_path"))
            if asset_status != "ready" or not has_selected:
                missing_media_beats.append(beat_num)
                _err(
                    "MEDIA_REQUIRED",
                    beat_num,
                    f"Beat #{beat_num} yêu cầu media thật (asset_status={asset_status}) nhưng chưa có asset hợp lệ.",
                )
            else:
                if rights_status not in APPROVED_MEDIA_RIGHTS:
                    _err(
                        "RIGHTS_NOT_APPROVED",
                        beat_num,
                        f"Beat #{beat_num} có rights_status='{rights_status}' không được phép render.",
                    )
                if job_dir and sel.get("local_path"):
                    lp = str(sel["local_path"])
                    full = lp if os.path.isabs(lp) else os.path.join(job_dir, lp)
                    if not os.path.isfile(full):
                        missing_media_beats.append(beat_num)
                        _err(
                            "MEDIA_FILE_MISSING",
                            beat_num,
                            f"Beat #{beat_num} không tìm thấy file asset trên đĩa: {lp}.",
                        )

    passed = len(errors) == 0
    if passed:
        job_status = "ready"
    elif missing_media_beats:
        job_status = "media_required"
    else:
        job_status = "invalid_schema"

    return {
        "passed": passed,
        "schema_version": VISUAL_PLAN_SCHEMA_VERSION,
        "job_status": job_status,
        "beat_count": len(beats),
        "missing_media_beats": sorted(set(missing_media_beats)),
        "errors": errors,
        "warnings": warnings,
    }
