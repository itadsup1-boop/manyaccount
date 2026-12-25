"""Stage 2 (Script): AI article script generation, single repair, and editorial quality gates."""

from __future__ import annotations

import os
from typing import Any

from apps.creator_article.pipeline.config import (
    append_article_quality_log,
    save_production_job_snapshot,
    trace_pipeline_step,
)
from apps.creator_article.pipeline.processed_store import normalize_article_url
from shared.core.ai_provider_factory import analyze_article_content, get_configured_ai_provider
from shared.core.content_repair import prepare_content_with_single_repair, summarize_validation
from shared.core.evidence_guard import EVIDENCE_GUARD_ENABLED, guard_evidence, summarize_evidence
from shared.core.learning.knowledge_vault import DEFAULT_KNOWLEDGE_DB_PATH
from shared.core.originality_guard import check_prepublish_similarity, summarize_originality
from shared.core.pipeline_state import PipelineStageError
from shared.core.prompt_builder import get_content_profile
from shared.core.quality_gate import evaluate_editorial_quality, summarize_quality_gate
from shared.core.rights_guard import guard_source_rights
from shared.core.visual_grounding import guard_visual_grounding, summarize_visual_grounding


def generate_and_validate_article_script(
    *,
    lifecycle,
    id_tiktok: str,
    article_url: str,
    article_data: dict,
    art_title: str,
    art_content: str,
    source_verification_text: str,
    source_metadata: dict,
    operator_instruction: str,
    manual_approval: bool,
    hide_chrome: bool,
) -> dict[str, Any]:
    """Generate script via AI provider, repair once, save locked job snapshot & run all gates."""
    active_provider = get_configured_ai_provider().upper()
    trace_pipeline_step(
        id_tiktok, article_url, "ai_script", "started", normalize_url_fn=normalize_article_url
    )
    ai_result = analyze_article_content(
        article_title=art_title,
        article_content=art_content,
        article_url=article_url,
        id_tiktok=id_tiktok,
        extra_content=operator_instruction,
        hide_chrome=hide_chrome,
        article_data=article_data,
    )
    if not ai_result:
        raise PipelineStageError(
            "scripted",
            "SCRIPT_GENERATION_FAILED",
            f"AI Provider ({active_provider}) phân tích thất bại.",
        )
    trace_pipeline_step(
        id_tiktok,
        article_url,
        "ai_script",
        "completed",
        normalize_url_fn=normalize_article_url,
        metadata={"hook_chars": len(str(ai_result.get("hook") or ""))},
    )
    lifecycle.advance("scripted")

    editorial_profile = get_content_profile(id_tiktok)
    trace_pipeline_step(
        id_tiktok, article_url, "content_validation", "started", normalize_url_fn=normalize_article_url
    )
    prepared_content = prepare_content_with_single_repair(
        ai_result,
        source_type="article",
        channel_id=id_tiktok,
        source_url=article_url,
        profile=editorial_profile,
        repair_callback=lambda instruction: analyze_article_content(
            article_title=art_title,
            article_content=art_content,
            article_url=article_url,
            id_tiktok=id_tiktok,
            extra_content=operator_instruction,
            repair_instruction=instruction,
            hide_chrome=hide_chrome,
            article_data=article_data,
        ),
    )
    ai_result = prepared_content.content
    trace_pipeline_step(
        id_tiktok,
        article_url,
        "content_validation",
        "completed" if prepared_content.report.passed else "failed",
        normalize_url_fn=normalize_article_url,
        message=summarize_validation(prepared_content.report),
        metadata={
            "score": prepared_content.report.content_score,
            "repair_attempts": prepared_content.repair_attempts,
        },
    )
    if prepared_content.repair_attempts:
        repair_status = "đạt" if prepared_content.repaired else "chưa đạt"
        print(f"   [KÊNH {id_tiktok}] 🔧 Đã sửa kịch bản 1 lần: {repair_status}.")

    # P0 Mandatory Scope Guard — CANNOT be overridden by manual_approval or topic_fit toggle!
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope, generated_fields

    post_script_scope = evaluate_domestic_life_scope(
        extra_fields=generated_fields(ai_result),
        title=str(article_data.get("title") or ai_result.get("title_tiktok") or ""),
        description=str(article_data.get("description") or ""),
        body=str(source_verification_text or ""),
        hook=str(ai_result.get("hook") or ai_result.get("selected_hook") or ""),
        script_voice=str(ai_result.get("script_voice") or ""),
        url=str(article_url or ""),
        source_type="article",
        stage="pre_render",
    )
    if not post_script_scope.passed:
        print(
            f"   [KÊNH {id_tiktok}] ⛔ P0 Phạm vi đời sống ({post_script_scope.decision}): "
            f"{post_script_scope.reason}"
        )
        trace_pipeline_step(
            id_tiktok,
            article_url,
            "domestic_scope",
            "scope_review" if post_script_scope.decision == "REVIEW" else "scope_rejected",
            normalize_url_fn=normalize_article_url,
            message=post_script_scope.reason,
        )
        append_article_quality_log(
            "article",
            id_tiktok,
            int(ai_result.get("quality_score", 0)),
            "scope_review" if post_script_scope.decision == "REVIEW" else "scope_rejected",
            post_script_scope.reason,
            **source_metadata,
        )
        return {
            "status": "skipped",
            "scope_decision": post_script_scope.to_dict(),
            "source_metadata": source_metadata,
        }

    should_make_video = ai_result.get("should_make_video", True)
    if manual_approval:
        should_make_video = True
    if str(should_make_video).lower() == "false" or not should_make_video:
        skip_reason = ai_result.get("skip_reason", "")
        trace_pipeline_step(
            id_tiktok, article_url, "topic_fit", "skipped",
            normalize_url_fn=normalize_article_url, message=skip_reason,
        )
        print(f"   [KÊNH {id_tiktok}] ⏭️ AI đánh giá không nên làm video này. {skip_reason}")
        append_article_quality_log(
            "article", id_tiktok, int(ai_result.get("quality_score", 0)), "skip", skip_reason,
            **source_metadata,
        )
        return {"status": "skipped", "source_metadata": source_metadata}

    production_source = {
        **ai_result,
        "source_url": str(article_data.get("source_url") or article_url or ""),
        "source_name": str(article_data.get("source_name") or "").strip(),
    }
    prod_job_id, prod_report = save_production_job_snapshot(
        id_tiktok, article_url, production_source, editorial_profile
    )

    topic_fit = True  # TẠM THỜI TẮT LỌC NỘI DUNG THEO YÊU CẦU
    if str(topic_fit).lower() == "false" or not topic_fit:
        topic_fit_reason = ai_result.get("topic_fit_reason") or ai_result.get("skip_reason", "")
        trace_pipeline_step(
            id_tiktok, article_url, "topic_fit", "skipped",
            normalize_url_fn=normalize_article_url, message=topic_fit_reason,
        )
        print(f"   [KÊNH {id_tiktok}] ⏭️ Bài không đúng định vị kênh → bỏ qua. {topic_fit_reason}")
        append_article_quality_log(
            "article", id_tiktok, int(ai_result.get("quality_score", 0)), "skip", topic_fit_reason,
            **source_metadata,
        )
        return {"status": "skipped", "source_metadata": source_metadata}

    if not prepared_content.report.passed:
        validation_reason = summarize_validation(prepared_content.report)
        print(f"   [KÊNH {id_tiktok}] ⏭️ ContentValidator không đạt → bỏ qua. {validation_reason}")
        append_article_quality_log(
            "article", id_tiktok, int(ai_result.get("quality_score", 0)), "skip", validation_reason,
            **source_metadata,
        )
        return {"status": "failed", "source_metadata": source_metadata}
    print(f"   [KÊNH {id_tiktok}] ✅ ContentValidator: {prepared_content.report.content_score}/100")

    source_evidence_text = " ".join(
        str(value or "") for value in (article_data.get("title"), source_verification_text)
    )
    trace_pipeline_step(
        id_tiktok, article_url, "evidence_guard", "started", normalize_url_fn=normalize_article_url
    )
    evidence_report = guard_evidence(
        ai_result,
        source_type="article",
        source_url=article_url,
        source_text=source_evidence_text,
        profile=editorial_profile,
    )
    try:
        quality_threshold = int(os.environ.get("EDITORIAL_QUALITY_THRESHOLD", "70"))
    except (TypeError, ValueError):
        quality_threshold = 70

    trace_pipeline_step(
        id_tiktok, article_url, "source_rights", "started", normalize_url_fn=normalize_article_url
    )
    rights_report = guard_source_rights(article_data)
    trace_pipeline_step(
        id_tiktok,
        article_url,
        "source_rights",
        "completed" if rights_report.passed else "failed",
        normalize_url_fn=normalize_article_url,
        message="; ".join(rights_report.errors or rights_report.warnings),
        metadata={"status": rights_report.status},
    )
    trace_pipeline_step(
        id_tiktok, article_url, "originality_guard", "started", normalize_url_fn=normalize_article_url
    )
    originality_report = check_prepublish_similarity(
        ai_result,
        source_article_text=source_evidence_text,
        vault_db_path=DEFAULT_KNOWLEDGE_DB_PATH,
        channel_id=id_tiktok,
    )
    ai_result["originality_report"] = originality_report.to_dict()
    trace_pipeline_step(
        id_tiktok,
        article_url,
        "originality_guard",
        "completed" if originality_report.passed else "failed",
        normalize_url_fn=normalize_article_url,
        message=summarize_originality(originality_report),
        metadata=originality_report.to_dict(),
    )
    editorial_report = evaluate_editorial_quality(
        ai_result,
        validation_report=prepared_content.report,
        evidence_report=evidence_report,
        rights_report=rights_report,
        originality_report=originality_report,
        threshold=quality_threshold,
    )
    legacy_editorial_score = max(0, min(10, int(round(editorial_report.score / 10))))
    ai_quality_score = int(ai_result.get("quality_score", 0) or 0)
    quality_metadata = {
        **source_metadata,
        "editorial_score": editorial_report.score,
        "ai_quality_score": ai_quality_score,
        "quality_breakdown": editorial_report.breakdown,
        "originality_report": originality_report.to_dict(),
    }

    if not EVIDENCE_GUARD_ENABLED:
        print(f"   [KÊNH {id_tiktok}] ⏭️ EvidenceGuard đã tắt; tiếp tục xử lý bài báo.")
    elif not evidence_report.passed:
        evidence_reason = summarize_evidence(evidence_report)
        trace_pipeline_step(
            id_tiktok, article_url, "evidence_guard", "failed",
            normalize_url_fn=normalize_article_url, message=evidence_reason,
        )
        print(f"   [KÊNH {id_tiktok}] ⏭️ EvidenceGuard không đạt → bỏ qua. {evidence_reason}")
        append_article_quality_log(
            "article", id_tiktok, legacy_editorial_score, "skip", evidence_reason, **quality_metadata
        )
        return {"status": "failed", "source_metadata": quality_metadata}
    else:
        print(f"   [KÊNH {id_tiktok}] ✅ EvidenceGuard: {evidence_report.score}/100")

    trace_pipeline_step(
        id_tiktok, article_url, "evidence_guard", "completed",
        normalize_url_fn=normalize_article_url, metadata={"score": evidence_report.score},
    )
    trace_pipeline_step(
        id_tiktok, article_url, "visual_grounding", "started", normalize_url_fn=normalize_article_url
    )
    visual_report = guard_visual_grounding(
        ai_result,
        source_type="article",
        source_text=source_evidence_text,
    )
    quality_metadata.update({
        "visual_grounding_score": visual_report.score,
        "visual_grounding": visual_report.to_dict(),
    })
    if not visual_report.passed:
        visual_reason = summarize_visual_grounding(visual_report)
        trace_pipeline_step(
            id_tiktok, article_url, "visual_grounding", "failed",
            normalize_url_fn=normalize_article_url, message=visual_reason,
        )
        print(f"   [KÊNH {id_tiktok}] ⏭️ Visual grounding không đạt → bỏ qua. {visual_reason}")
        append_article_quality_log(
            "article", id_tiktok, legacy_editorial_score, "skip", visual_reason, **quality_metadata
        )
        return {"status": "failed", "source_metadata": quality_metadata}

    trace_pipeline_step(
        id_tiktok, article_url, "visual_grounding", "completed",
        normalize_url_fn=normalize_article_url, metadata={"score": visual_report.score},
    )
    trace_pipeline_step(
        id_tiktok, article_url, "quality_gate", "started",
        normalize_url_fn=normalize_article_url, metadata={"score": editorial_report.score},
    )
    if not editorial_report.passed:
        gate_reason = summarize_quality_gate(editorial_report)
        trace_pipeline_step(
            id_tiktok, article_url, "quality_gate", "failed",
            normalize_url_fn=normalize_article_url, message=gate_reason,
            metadata={"score": editorial_report.score},
        )
        print(f"   [KÊNH {id_tiktok}] ⏭️ Editorial Quality Gate: {gate_reason}")
        append_article_quality_log(
            "article", id_tiktok, legacy_editorial_score, "skip", gate_reason, **quality_metadata
        )
        return {"status": "failed", "source_metadata": quality_metadata}

    trace_pipeline_step(
        id_tiktok, article_url, "quality_gate", "completed",
        normalize_url_fn=normalize_article_url, metadata={"score": editorial_report.score},
    )
    print(
        f"   [KÊNH {id_tiktok}] ✅ Editorial Quality Gate: {editorial_report.score}/100 "
        f"(AI tham khảo: {ai_quality_score}/10)"
    )
    lifecycle.advance("validated")
    append_article_quality_log(
        "article", id_tiktok, legacy_editorial_score, "validated",
        stage="validated", item_id=article_url, **quality_metadata,
    )

    # P5 #25: Ghi Nhật Ký Quyết Định ban đầu cho video (bài báo đầu vào, prompt/model, RAG, hook/script, experiment)
    decision_id = ""
    try:
        from shared.core.learning.channel_learning import load_prompt_learning_bundle
        from shared.core.learning.knowledge_vault import (
            detect_topic_domains,
            retrieve_rag_knowledge_with_trace,
        )
        from shared.core.runtime.decision_log import VideoDecisionLogStore

        rag_query = f"{art_title} {ai_result.get('selected_hook') or ai_result.get('hook') or ''} {art_content[:260]}"
        rag_trace = retrieve_rag_knowledge_with_trace(
            id_tiktok, query_text=rag_query, top_k=5, record_usage=False
        )
        pb_bundle = load_prompt_learning_bundle(id_tiktok)
        stage2_meta = ai_result.get("editorial_stage2_meta") if isinstance(ai_result.get("editorial_stage2_meta"), dict) else {}
        decision_rec = VideoDecisionLogStore().record_decision(
            channel_id=id_tiktok,
            source_type="article",
            content_id=str(ai_result.get("content_id") or ""),
            production_job_id=str(prod_job_id or ""),
            input_article={
                "url": normalize_article_url(article_url),
                "title": str(art_title or ""),
                "source_name": str(article_data.get("source_name") or article_data.get("source") or ""),
                "published_at": str(article_data.get("published_at") or ""),
                "excerpt": str(art_content or "")[:400],
                "content_hash": str(source_metadata.get("content_hash") or ""),
                "topic_domains": sorted(detect_topic_domains(f"{art_title} {art_content[:400]}")),
            },
            prompt_model={
                "provider": active_provider.lower(),
                "model_used": str(stage2_meta.get("model") or active_provider.lower()),
                "playbook_version": int(pb_bundle.get("active_version") or 0),
                "prompt_version": f"{active_provider.lower()}_playbook_v{int(pb_bundle.get('active_version') or 0)}",
                "editorial_writer_applied": bool(stage2_meta),
                "editorial_model": str(stage2_meta.get("model") or ""),
            },
            rag_knowledge_used=rag_trace.get("items") or [],
            selected_hook_and_script={
                "title_tiktok": str(ai_result.get("title_tiktok") or art_title or ""),
                "selected_hook": str(ai_result.get("selected_hook") or ai_result.get("hook") or ""),
                "hook_type": str(ai_result.get("hook_type") or ""),
                "hook_variants": ai_result.get("hook_variants") if isinstance(ai_result.get("hook_variants"), list) else [],
                "script_voice": str(ai_result.get("script_voice") or "")[:2500],
                "story_type": str(ai_result.get("story_type") or ""),
                "tone": str(ai_result.get("tone") or ""),
                "music_mood": str(ai_result.get("music_mood") or ""),
                "beats_count": len(ai_result.get("beats") or []) if isinstance(ai_result.get("beats"), list) else 0,
                "editorial_score": editorial_report.score,
                "originality_passed": originality_report.passed,
            },
            experiment_applied={
                "experiment_id": str(ai_result.get("experiment_id") or ""),
                "experiment_variant": str(ai_result.get("experiment_variant") or ""),
                "tested_variable": str(ai_result.get("experiment_variable") or ""),
                "experiment_value": ai_result.get("experiment_value"),
            },
            timeline_event={
                "stage": "script_validated",
                "status": "completed",
                "summary": (
                    f"Kịch bản đạt {editorial_report.score}/100, "
                    f"dùng {len(rag_trace.get('items') or [])} bài học RAG."
                ),
            },
        )
        decision_id = str(decision_rec.get("decision_id") or "")
    except Exception as dec_err:
        print(f"   [KÊNH {id_tiktok}] ⚠️ Ghi nhật ký quyết định (script) lỗi nhẹ: {dec_err}")

    return {
        "status": "ok",
        "ai_result": ai_result,
        "quality_score": legacy_editorial_score,
        "source_metadata": quality_metadata,
        "prod_job_id": prod_job_id,
        "prod_report": prod_report,
        "decision_id": decision_id,
    }
