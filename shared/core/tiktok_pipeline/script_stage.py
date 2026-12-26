"""Stage 2 (Script): AI analysis, single repair, Content/Evidence/Visual/Social quality gates."""

from __future__ import annotations

import os
from typing import Any

from core.content_repair import prepare_content_with_single_repair, summarize_validation
from core.evidence_guard import EVIDENCE_GUARD_ENABLED, guard_evidence, summarize_evidence
from core.pipeline_state import PipelineStageError
from core.prompt_builder import build_channel_instruction
from core.quality_log import append_quality_event
from core.social_evidence import build_social_evidence_pack
from core.social_quality_gate import evaluate_social_quality, summarize_social_quality
from core.visual_grounding import guard_visual_grounding, summarize_visual_grounding
from shared.core.ai_provider_factory import analyze_video_content, get_configured_ai_provider


def generate_and_validate_script(
    ctx,
    *,
    lifecycle,
    candidate: dict,
    up_path: str,
    caption: str,
    whisper_transcript: str,
    clean_tid: str,
    target_tid: str,
    target_content_profile: dict,
    target_operator_profiles: tuple,
    rights,
    cfg: dict,
    manual_topic_approval: bool,
) -> dict[str, Any]:
    """Run AI video analysis, single repair, and all 4 editorial/quality gates.

    Returns dict with ``status`` = ``ok`` | ``skip_handled`` | ``skip_retry``.
    """
    vid_url = candidate["url"]
    active_provider = get_configured_ai_provider().upper()
    ctx.logger.info(
        f"   🤖 Gửi video cho {active_provider} phân tích (kênh đích: {target_tid}), bỏ qua Google AI Studio..."
    )
    content_instruction = build_channel_instruction(
        target_tid,
        source_type="tiktok",
        operator_profiles=target_operator_profiles,
    )
    evidence_pack = build_social_evidence_pack(
        source_type="tiktok",
        source_url=vid_url,
        caption=caption,
        transcript=whisper_transcript,
        metadata=candidate,
    )
    ai_result = analyze_video_content(
        up_path,
        caption,
        is_tele_bot=False,
        extra_content=content_instruction,
        profile_id=clean_tid,
        channel_id=target_tid,
        source_type="tiktok",
        experiment_content_key=vid_url,
        whisper_transcript=whisper_transcript,
        hide_chrome=bool(cfg.get("hide_chrome", False)),
    )

    if not ai_result:
        raise PipelineStageError(
            "scripted",
            "SCRIPT_GENERATION_FAILED",
            "AI Provider không trả về kịch bản hợp lệ.",
        )

    # P0 Mandatory Scope Guard — CANNOT be bypassed by manual_topic_approval!
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope, generated_fields

    post_script_scope = evaluate_domestic_life_scope(
        extra_fields=generated_fields(ai_result),
        title=str(ai_result.get("title_tiktok") or caption or ""),
        description=str(caption or ""),
        transcript=str(whisper_transcript or ""),
        hook=str(ai_result.get("hook") or ai_result.get("selected_hook") or ""),
        script_voice=str(ai_result.get("script_voice") or ""),
        url=str(vid_url or ""),
        source_type="tiktok",
        stage="pre_render",
    )
    if not post_script_scope.passed:
        ctx.logger.info(
            f"   ⛔ [P0 Phạm vi đời sống - Script Stage] {post_script_scope.decision}: "
            f"{post_script_scope.reason}"
        )
        return {
            "status": "skip_handled",
            "reason": post_script_scope.reason,
            "scope_decision": post_script_scope.to_dict(),
        }

    if manual_topic_approval and (
        str(ai_result.get("topic_fit", True)).lower() == "false"
        or not ai_result.get("topic_fit", True)
    ):
        topic_text = str(
            ai_result.get("topic_fit_reason") or ai_result.get("skip_reason") or ""
        ).lower()
        topic_markers = (
            "chủ đề", "định vị", "không phù hợp", "tệp người xem",
            "showbiz", "topic", "channel",
        )
        is_topic_decline = any(marker in topic_text for marker in topic_markers)
        ctx.logger.info(
            "   ✅ TikTok source đã qua bộ định tuyến kênh; bỏ qua topic_fit của AI."
        )
        ai_result["topic_fit"] = True
        ai_result["topic_fit_reason"] = f"Đã định tuyến về đúng kênh {target_tid}."
        if is_topic_decline:
            if (
                str(ai_result.get("should_make_video", True)).lower() == "false"
                or not ai_result.get("should_make_video", True)
            ):
                ai_result["should_make_video"] = True
                ai_result["skip_reason"] = ""
    lifecycle.advance("scripted")

    prepared_content = prepare_content_with_single_repair(
        ai_result,
        source_type="tiktok",
        channel_id=target_tid,
        source_url=vid_url,
        profile=target_content_profile,
        repair_callback=lambda instruction: analyze_video_content(
            up_path,
            caption,
            is_tele_bot=False,
            extra_content=content_instruction,
            profile_id=clean_tid,
            repair_instruction=instruction,
            source_type="tiktok",
            experiment_content_key=vid_url,
            whisper_transcript=whisper_transcript,
            hide_chrome=bool(cfg.get("hide_chrome", False)),
        ),
    )
    ai_result = prepared_content.content
    if prepared_content.repair_attempts:
        repair_status = "đạt" if prepared_content.repaired else "chưa đạt"
        ctx.logger.info(f"   🔧 Đã sửa kịch bản 1 lần: {repair_status}.")

    should_make_video = ai_result.get("should_make_video", True)
    if str(should_make_video).lower() == "false" or not should_make_video:
        active_provider = get_configured_ai_provider().upper()
        ctx.logger.info(
            f"   ⏭️ {active_provider} đánh giá không nên làm video này: {ai_result.get('skip_reason', '')}"
        )
        return {"status": "skip_handled"}

    if str(ai_result.get("topic_fit", True)).lower() == "false":
        if manual_topic_approval:
            ctx.logger.info("   ✅ TikTok topic_fit được bỏ qua sau định tuyến.")
        else:
            topic_fit_reason = ai_result.get("topic_fit_reason") or ai_result.get("skip_reason", "")
            ctx.logger.info(f"   ⏭️ Video không đúng định vị kênh: {topic_fit_reason}")
            return {"status": "skip_handled"}

    if not prepared_content.report.passed:
        validation_reason = summarize_validation(prepared_content.report)
        ctx.logger.info(f"   ⏭️ ContentValidator không đạt: {validation_reason}")
        ctx.logger.info("   🔁 Giữ video để retry ở đợt kế tiếp sau khi sửa nội dung.")
        return {"status": "skip_retry"}
    ctx.logger.info(f"   ✅ ContentValidator: {prepared_content.report.content_score}/100")

    evidence_report = guard_evidence(
        ai_result,
        source_type="tiktok",
        source_url=vid_url,
        source_text=evidence_pack.source_text,
        profile=target_content_profile,
    )
    if not EVIDENCE_GUARD_ENABLED:
        ctx.logger.info("   ⏭️ EvidenceGuard đã tắt; tiếp tục xử lý video.")
    elif not evidence_report.passed:
        ctx.logger.info(f"   ⏭️ EvidenceGuard không đạt: {summarize_evidence(evidence_report)}")
        return {"status": "skip_handled"}
    else:
        ctx.logger.info(f"   ✅ EvidenceGuard: {evidence_report.score}/100")

    visual_report = guard_visual_grounding(
        ai_result,
        source_type="tiktok",
        source_text=evidence_pack.source_text,
    )
    if not visual_report.passed:
        ctx.logger.info(f"   ⏭️ VisualGrounding không đạt: {summarize_visual_grounding(visual_report)}")
        return {"status": "skip_handled"}
    ctx.logger.info(f"   ✅ VisualGrounding: {visual_report.score}/100")

    social_report = evaluate_social_quality(
        ai_result,
        source_type="tiktok",
        validation_report=prepared_content.report,
        evidence_report=evidence_report,
        visual_report=visual_report,
        rights_report=rights,
        evidence_pack=evidence_pack.to_dict(),
        frame_mode=bool(ai_result.get("have_frame")),
        threshold=int(os.environ.get("SOCIAL_QUALITY_THRESHOLD", "70")),
    )
    if not social_report.passed:
        ctx.logger.info(f"   ⏭️ Social Quality Gate: {summarize_social_quality(social_report)}")
        return {"status": "skip_handled"}
    ctx.logger.info(f"   ✅ Social Quality Gate: {social_report.score}/100")

    quality_score = int(ai_result.get("quality_score", 0) or 0)
    lifecycle.advance("validated")
    append_quality_event(
        "tiktok_matrix",
        target_tid,
        quality_score,
        "validated",
        stage="validated",
        item_id=vid_url,
        source_url=vid_url,
        editorial_score=social_report.score,
        ai_quality_score=quality_score,
        quality_breakdown=social_report.breakdown,
    )

    return {
        "status": "ok",
        "ai_result": ai_result,
        "quality_score": quality_score,
    }
