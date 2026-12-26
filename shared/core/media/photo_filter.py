"""6-gate real-photo quality, authenticity, watermark, context, and rights filter (P4 #20)."""

from __future__ import annotations

import math
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

from shared.core.media.brief_builder import _norm_lower, _translate_phrase_to_en
from shared.core.media.constants import (
    AI_3D_SIGNALS,
    APPROVED_MEDIA_RIGHTS,
    BLOCKED_MEDIA_RIGHTS,
    WATERMARK_DOMAINS,
    WATERMARK_TEXT_SIGNALS,
    _CONTEXT_STOPWORDS,
    _FOREIGN_COUNTRIES,
)
from shared.core.quality.rights_guard import guard_media_assets

# ═══════════════════════ #20: 6-Gate Real Photo Filter ═══════════════════════


@dataclass
class RealPhotoFilterReport:
    passed: bool
    rejected_reasons: list[str] = field(default_factory=list)
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def measure_image_sharpness(local_path: str) -> dict[str, Any]:
    """Compute real resolution, luminance stddev, and Laplacian sharpness via Pillow."""
    if not local_path or not os.path.isfile(local_path):
        return {"readable": False, "error": "file_missing"}
    try:
        from PIL import Image, ImageFilter, ImageStat

        with Image.open(local_path) as img:
            img.load()
            width, height = img.size
            info_meta = {str(k): str(v)[:300] for k, v in (img.info or {}).items() if v is not None}
            try:
                exif_obj = img.getexif()
                if exif_obj:
                    for tag_id, val in exif_obj.items():
                        info_meta[f"exif_{tag_id}"] = str(val)[:300]
            except Exception:
                pass

            gray = img.convert("L")
            # Normalize large images so Laplacian variance is comparable across resolutions
            max_side = max(width, height)
            if max_side > 900:
                scale = 900.0 / float(max_side)
                gray = gray.resize(
                    (max(64, int(width * scale)), max(64, int(height * scale))),
                    Image.Resampling.BILINEAR,
                )

            stddev = float(ImageStat.Stat(gray).stddev[0])
            lap_kernel = ImageFilter.Kernel(
                size=(3, 3),
                kernel=(0, -1, 0, -1, 4, -1, 0, -1, 0),
                scale=1,
                offset=128,
            )
            lap = gray.filter(lap_kernel)
            lap_var = float(ImageStat.Stat(lap).var[0])

            return {
                "readable": True,
                "width": width,
                "height": height,
                "stddev": round(stddev, 2),
                "laplacian_variance": round(lap_var, 2),
                "metadata_text": " ".join(f"{k}:{v}" for k, v in info_meta.items()),
            }
    except Exception as exc:
        return {"readable": False, "error": str(exc)[:180]}


def detect_ai_or_3d_signals(
    candidate: Mapping[str, Any],
    *,
    image_metadata_text: str = "",
) -> tuple[bool, list[str]]:
    """Detect AI-generated, 3D render, CGI, cartoon, or vector illustration assets."""
    hits: list[str] = []
    if bool(candidate.get("is_ai_generated")):
        hits.append("flag:is_ai_generated")
    if bool(candidate.get("is_3d_render")):
        hits.append("flag:is_3d_render")
    if bool(candidate.get("is_illustration")):
        hits.append("flag:is_illustration")

    tags = candidate.get("tags")
    tags_str = " ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags or "")
    corpus = " ".join(
        str(x or "")
        for x in (
            candidate.get("description"),
            candidate.get("title"),
            candidate.get("alt"),
            tags_str,
            candidate.get("asset_url"),
            candidate.get("page_url"),
            candidate.get("source_url"),
            candidate.get("source_name"),
            candidate.get("author"),
            candidate.get("category"),
            image_metadata_text,
        )
    )
    norm_corpus = _norm_lower(corpus)
    for sig in AI_3D_SIGNALS:
        if sig in norm_corpus:
            hits.append(f"signal:{sig}")
            if len(hits) >= 4:
                break
    return (len(hits) > 0), hits


def check_watermark_signals(
    candidate: Mapping[str, Any],
    *,
    local_path: str = "",
    media_type: str = "photo",
    watermark_scanner: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    """Check URL/domain/metadata watermark signals plus pixel scanner when available."""
    reasons: list[str] = []
    for url_key in ("asset_url", "page_url", "source_url", "thumbnail_url"):
        raw_url = str(candidate.get(url_key) or "").strip()
        if not raw_url:
            continue
        host = (urlparse(raw_url).hostname or "").lower()
        for bad_dom in WATERMARK_DOMAINS:
            if host == bad_dom or host.endswith(f".{bad_dom}"):
                reasons.append(f"watermark_domain:{bad_dom}")
                break

    text_blob = _norm_lower(
        " ".join(
            str(candidate.get(k) or "")
            for k in ("description", "title", "source_name", "asset_url", "page_url", "license_source")
        )
    )
    for sig in WATERMARK_TEXT_SIGNALS:
        if sig in text_blob:
            reasons.append(f"watermark_text:{sig}")
            break

    # Respect pre-computed scan results attached on record
    if str(candidate.get("logo_scan") or "").lower() in {"detected", "error"}:
        reasons.append(f"logo_scan:{candidate.get('logo_scan')}")
    ws = candidate.get("watermark_scan")
    if isinstance(ws, Mapping) and bool(ws.get("detected")):
        reasons.append("pixel_watermark_detected")

    pixel_scan: dict[str, Any] | None = None
    if not reasons and watermark_scanner is not None and local_path and os.path.isfile(local_path):
        try:
            res = watermark_scanner(local_path, media_type)
            pixel_scan = res.to_dict() if hasattr(res, "to_dict") else dict(res)
            if bool(pixel_scan.get("detected")):
                reasons.append(f"pixel_watermark:{pixel_scan.get('region', 'frame')}")
        except Exception as exc:
            reasons.append(f"watermark_scan_error:{str(exc)[:80]}")

    return {
        "passed": len(reasons) == 0,
        "reasons": reasons,
        "pixel_scan": pixel_scan,
    }


def check_context_match(
    candidate: Mapping[str, Any],
    brief: Mapping[str, Any] | None,
    *,
    country_strict: bool = False,
    vision_check: Mapping[str, Any] | None = None,
    matched_query: str = "",
) -> dict[str, Any]:
    """Verify country, location, setting, and subject alignment against visual_search_brief."""
    if not brief:
        return {"passed": True, "score": 1.0, "reasons": []}

    reasons: list[str] = []

    # 1. Optional Vision AI verdict: NEVER treat skipped/unverified Vision as verified passing (A03)
    if isinstance(vision_check, Mapping) and vision_check:
        is_unverified = (
            bool(vision_check.get("skipped"))
            or vision_check.get("verified") is False
            or str(vision_check.get("status") or "").strip().lower() == "unverified"
        )
        if is_unverified:
            reasons.append(f"vision_unverified:{vision_check.get('reason', 'skipped')}")
            return {"passed": False, "verified": False, "score": None, "reasons": reasons}
        if vision_check.get("passed") is not True:
            reasons.append(f"vision_mismatch:{vision_check.get('reason', '')}")
            raw_score = vision_check.get("score")
            norm_score = (float(raw_score) / 100.0) if raw_score is not None else None
            return {"passed": False, "verified": True, "score": norm_score, "reasons": reasons}

    tags = candidate.get("tags")
    tags_str = " ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags or "")
    cand_text_raw = " ".join(
        str(candidate.get(k) or "")
        for k in ("description", "title", "alt", "country", "city", "location", "page_url", "source_name")
    ) + " " + tags_str
    cand_norm = _norm_lower(cand_text_raw)

    req_country = str(brief.get("country") or "").strip()
    req_location = str(brief.get("location") or "").strip()
    req_country_norm = _norm_lower(req_country)
    req_location_norm = _norm_lower(req_location)

    # 2. Country conflict & strict verification
    cand_country = _norm_lower(str(candidate.get("country") or ""))
    if req_country_norm and req_country_norm not in {"global", "any"}:
        vn_markers = ("vietnam", "viet nam", "ha noi", "hanoi", "ho chi minh", "sai gon", "da nang", "tp.hcm", "vnexpress", "tuoitre", "thanhnien", "dantri", "vietnamnet")
        req_is_vn = req_country_norm in {"vietnam", "viet nam"}

        if cand_country and cand_country != req_country_norm:
            if not (req_is_vn and cand_country in {"vietnam", "viet nam", "vn"}):
                reasons.append(f"country_mismatch:expected_{req_country}_got_{candidate.get('country')}")

        if not reasons and cand_norm:
            if req_is_vn:
                mentions_vn = any(m in cand_norm for m in vn_markers)
                if not mentions_vn:
                    for needles, cname, _ in _FOREIGN_COUNTRIES:
                        if any(re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", cand_norm) for n in needles if len(n) >= 3):
                            reasons.append(f"country_conflict:mentions_{cname}")
                            break
                    if country_strict and not reasons:
                        reasons.append("country_unverified")
            else:
                # Non-VN required country (e.g. United States, Japan)
                req_aliases = {req_country_norm, req_location_norm}
                for needles, cname, vi_name in _FOREIGN_COUNTRIES:
                    if cname.lower() == req_country_norm:
                        req_aliases.update(needles)
                        req_aliases.add(_norm_lower(vi_name))
                mentions_req = any(a and a in cand_norm for a in req_aliases)
                if country_strict and not mentions_req:
                    reasons.append("country_unverified")

    # 3. Subject / setting semantic overlap (bilingual VI + EN)
    if bool(candidate.get("operator_verified")):
        return {"passed": len(reasons) == 0, "score": 1.0 if not reasons else 0.0, "reasons": reasons}

    subject_raw = str(brief.get("subject") or "")
    setting_raw = str(brief.get("setting") or "")
    subject_en = _translate_phrase_to_en(subject_raw)
    setting_en = _translate_phrase_to_en(setting_raw)
    matched_q_en = _translate_phrase_to_en(matched_query) if matched_query else ""
    brief_corpus = f"{subject_raw} {setting_raw} {req_location} {subject_en} {setting_en} {matched_query} {matched_q_en}"
    brief_tokens = {
        tok for tok in re.findall(r"[a-z0-9]{3,}", _norm_lower(brief_corpus))
        if tok not in _CONTEXT_STOPWORDS
    }
    # Match subject/setting against actual descriptive metadata when available (not stale URL slugs)
    desc_only = " ".join(
        str(candidate.get(k) or "") for k in ("description", "title", "alt")
    ) + " " + tags_str
    subject_corpus = _norm_lower(desc_only) if desc_only.strip() else cand_norm
    cand_tokens = {
        tok for tok in re.findall(r"[a-z0-9]{3,}", subject_corpus)
        if tok not in _CONTEXT_STOPWORDS
    }

    overlap_score = 1.0
    if brief_tokens and cand_tokens:
        overlap = brief_tokens.intersection(cand_tokens)
        overlap_score = round(len(overlap) / max(1, min(len(brief_tokens), 4)), 4)
        if not overlap:
            reasons.append("subject_setting_mismatch")

    return {
        "passed": len(reasons) == 0,
        "score": overlap_score,
        "reasons": reasons,
    }


def _normalize_candidate_rights_status(candidate: Mapping[str, Any]) -> str:
    explicit = str(candidate.get("rights_status") or candidate.get("license_status") or "").strip().lower()
    if explicit in APPROVED_MEDIA_RIGHTS or explicit in BLOCKED_MEDIA_RIGHTS:
        return explicit
    source = str(candidate.get("license_source") or "").strip().lower()
    provider = str(candidate.get("provider") or "").strip().lower()
    if any(k in source for k in ("pexels", "pixabay", "unsplash", "cc-by", "cc0", "wikimedia")):
        return "licensed" if "cc0" not in source and "public" not in source else "public_domain"
    if provider in {"pexels", "pixabay", "unsplash", "wikimedia"}:
        return "licensed"
    if explicit:
        return explicit
    return "unknown"


def filter_real_photo_asset(
    candidate: Mapping[str, Any],
    *,
    brief: Mapping[str, Any] | None = None,
    local_path: str = "",
    watermark_scanner: Callable[[str, str], Any] | None = None,
    vision_check: Mapping[str, Any] | None = None,
    matched_query: str = "",
    min_width: int = 700,
    min_height: int = 450,
    min_laplacian_variance: float = 45.0,
    min_stddev: float = 10.0,
    country_strict: bool = False,
    allow_synthetic_unreadable_file: bool = False,
) -> RealPhotoFilterReport:
    """Apply all 6 mandatory real-photo gates (#20):
    1. resolution
    2. sharpness (blur & flat-image rejection)
    3. watermark_logo (domain/text + pixel scan)
    4. ai_3d (metadata, EXIF/PNG tags, URL/keyword, boolean flags)
    5. context_match (country, location, setting, subject/characters)
    6. rights (license_status + provenance via strict rights_guard)
    """
    media_type = str(candidate.get("media_type") or "photo").strip().lower()
    file_path = str(local_path or candidate.get("path") or "").strip()

    img_metrics: dict[str, Any] = {}
    if media_type != "video" and file_path and os.path.isfile(file_path):
        img_metrics = measure_image_sharpness(file_path)

    # ── Gate 1: Resolution ──
    width = int(img_metrics.get("width") or candidate.get("width") or 0)
    height = int(img_metrics.get("height") or candidate.get("height") or 0)
    res_reasons: list[str] = []
    if width <= 0 or height <= 0:
        res_reasons.append("resolution_unknown")
    else:
        if media_type == "video":
            if min(width, height) < 720 or max(width, height) < 1280:
                res_reasons.append(f"video_low_resolution:{width}x{height}")
        else:
            if width < min_width or height < min_height or min(width, height) < 450:
                res_reasons.append(f"photo_low_resolution:{width}x{height}")
        ratio = max(width, height) / float(max(1, min(width, height)))
        if ratio > 2.6:
            res_reasons.append(f"extreme_aspect_ratio:{ratio:.2f}")
    res_check = {
        "passed": len(res_reasons) == 0,
        "width": width,
        "height": height,
        "reasons": res_reasons,
    }

    # ── Gate 2: Sharpness (blur / flat detection) ──
    sharp_reasons: list[str] = []
    lap_var = img_metrics.get("laplacian_variance")
    stddev = img_metrics.get("stddev")
    if media_type == "video":
        sharp_check = {"passed": True, "skipped": True, "reason": "video_asset", "reasons": []}
    elif file_path and os.path.isfile(file_path):
        if img_metrics.get("readable"):
            if float(stddev or 0.0) < min_stddev:
                sharp_reasons.append(f"flat_or_solid_image:stddev={stddev}")
            if float(lap_var or 0.0) < min_laplacian_variance:
                sharp_reasons.append(f"blurry_image:laplacian_var={lap_var}")
            sharp_check = {
                "passed": len(sharp_reasons) == 0,
                "stddev": stddev,
                "laplacian_variance": lap_var,
                "threshold": min_laplacian_variance,
                "reasons": sharp_reasons,
            }
        elif allow_synthetic_unreadable_file:
            sharp_check = {"passed": True, "skipped": True, "reason": "synthetic_mock_bytes", "reasons": []}
        else:
            sharp_reasons.append(f"unreadable_image_file:{img_metrics.get('error', 'corrupt')}")
            sharp_check = {"passed": False, "reasons": sharp_reasons}
    else:
        sharp_check = {"passed": True, "skipped": True, "reason": "pre_download_metadata_only", "reasons": []}

    # ── Gate 3: Watermark / Logo ──
    wm_check = check_watermark_signals(
        candidate,
        local_path=file_path if (img_metrics.get("readable") or media_type == "video" or watermark_scanner is not None) else "",
        media_type=media_type,
        watermark_scanner=watermark_scanner,
    )

    # ── Gate 4: AI / 3D Detection ──
    is_ai_3d, ai_hits = detect_ai_or_3d_signals(
        candidate,
        image_metadata_text=str(img_metrics.get("metadata_text") or ""),
    )
    ai_check = {
        "passed": not is_ai_3d,
        "reasons": ai_hits,
    }

    # ── Gate 5: Country, Setting & Subject Match ──
    ctx_check = check_context_match(
        candidate,
        brief,
        country_strict=country_strict,
        vision_check=vision_check,
        matched_query=matched_query,
    )

    # ── Gate 6: Rights / License ──
    norm_rights = _normalize_candidate_rights_status(candidate)
    rights_record = {
        "path": file_path or str(candidate.get("local_path") or "pending_download"),
        "asset_url": candidate.get("asset_url") or "",
        "source_url": candidate.get("source_url") or candidate.get("page_url") or "",
        "source_name": candidate.get("source_name") or candidate.get("provider") or "",
        "rights_status": norm_rights,
        "copyright_blocked": bool(candidate.get("copyright_blocked")),
        "do_not_use": bool(candidate.get("do_not_use")),
        "rights_denied": bool(candidate.get("rights_denied")),
    }
    rights_report = guard_media_assets(
        [rights_record],
        policy={
            "mode": "strict",
            "approved_statuses": list(APPROVED_MEDIA_RIGHTS),
            "blocked_statuses": list(BLOCKED_MEDIA_RIGHTS),
        },
    )
    rights_reasons = list(rights_report.errors)
    rights_check = {
        "passed": rights_report.passed,
        "rights_status": norm_rights,
        "reasons": rights_reasons,
    }

    checks = {
        "resolution": res_check,
        "sharpness": sharp_check,
        "watermark_logo": wm_check,
        "ai_3d": ai_check,
        "context_match": ctx_check,
        "rights": rights_check,
    }
    rejected: list[str] = []
    for gate_name, gate_res in checks.items():
        if not gate_res.get("passed"):
            gate_reasons = gate_res.get("reasons") or [f"{gate_name}_failed"]
            for r in gate_reasons:
                rejected.append(f"{gate_name}:{r}")

    return RealPhotoFilterReport(
        passed=len(rejected) == 0,
        rejected_reasons=rejected,
        checks=checks,
    )
