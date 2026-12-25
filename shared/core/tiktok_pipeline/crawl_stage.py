"""Stage 1 (Crawl): Candidate discovery, ranking, 3-layer dedup, download, Whisper & routing."""

from __future__ import annotations

import os
from typing import Any

from core.prompt_builder import get_content_profile
from core.rights_guard import guard_source_rights
from core.source_ranker import rank_candidates, should_process_candidate
from modules.video_handler import download_tiktok_video, get_channel_video_candidates
from modules.whisper_transcriber import extract_transcript_from_media
from services.tiktok_clipssaver import title_dedupe_key
from shared.core.tiktok_pipeline.config import resolve_rerouted_channel_bundle


def fetch_and_rank_channel_candidates(
    ctx,
    src_url: str,
    limit: int,
    state: dict,
    pending_urls: set[str],
    pending_titles: set[str],
    resolved_content_profile: dict,
    manual_topic_approval: bool,
) -> tuple[list[dict], list[dict]]:
    """Scan ClipSaver, filter handled/pending videos, and return (new_batch, videos_to_process)."""
    ctx.logger.info(f"🔍 Quét ClipSaver: {src_url} (Lấy tối đa {limit} video)")
    try:
        all_videos = get_channel_video_candidates(src_url, limit=limit)
    except Exception as exc:
        ctx.logger.error(f"   ⚠️ Lỗi quét video: {exc}")
        return [], []

    new_videos_batch: list[dict] = []
    for candidate in all_videos:
        candidate_title_key = str(
            candidate.get("title_key")
            or title_dedupe_key(
                src_url,
                candidate.get("title") or candidate.get("caption") or "",
            )
        )
        if not candidate_title_key:
            ctx.logger.info("   ⏭️ Bỏ qua video không có tiêu đề.")
            continue
        candidate["title_key"] = candidate_title_key
        if candidate.get("url") in pending_urls or candidate_title_key in pending_titles:
            ctx.logger.info("   ⏳ Video đã upload Drive, đang chờ ghi link vào Sheet.")
            continue
        if candidate_title_key in state["crawled_video_titles"]:
            ctx.logger.info(
                f"   ⏭️ Tiêu đề đã xử lý: "
                f"{candidate.get('title') or candidate.get('caption') or ''}"
            )
            continue
        new_videos_batch.append(candidate)

    if not new_videos_batch:
        return [], []

    ranked_videos = rank_candidates(
        new_videos_batch,
        resolved_content_profile,
        source_type="tiktok",
        thresholds={"reject": 0} if manual_topic_approval else None,
    )
    return new_videos_batch, ranked_videos[:limit]


def run_pre_download_gates(ctx, candidate: dict, channel: dict, clean_tid: str):
    """Run SourceRanker, RightsGuard, and Pre-Download Story Dedup.

    Returns ``(passed, rights_report)``.
    """
    vid_url = candidate["url"]
    pre_caption = str(candidate.get("caption") or candidate.get("title") or "").strip()

    # P0 Mandatory Domestic Life Scope Gate (Pre-Download) — runs even with manual_topic_approval / single-channel
    from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

    pre_scope = evaluate_domestic_life_scope(
        title=pre_caption,
        description=str(candidate.get("description") or ""),
        url=vid_url,
        source_type="tiktok",
        stage="pre_download",
    )
    if pre_scope.decision == "REJECT":
        ctx.logger.info(f"   ⛔ [P0 Phạm vi đời sống - Pre-Download] {pre_scope.reason}")
        return False, None

    source_rank = candidate.get("source_rank", {})
    ctx.logger.info(
        f"   🧭 SourceRanker: {source_rank.get('total_score', 0)}/100 "
        f"({source_rank.get('status', 'unscored')})"
    )
    if not should_process_candidate(candidate):
        ctx.logger.info("   ⏭️ SourceRanker loại video không phù hợp kênh.")
        return False, None

    rights = guard_source_rights(candidate, channel)
    if not rights.passed:
        ctx.logger.info(f"   ⛔ RightsGuard chặn: {' '.join(rights.errors)}")
        return False, rights
    if rights.requires_review:
        ctx.logger.info(f"   ⚠️ RightsGuard: {' '.join(rights.warnings)}")

    pre_caption = str(candidate.get("caption") or candidate.get("title") or "").strip()
    try:
        from shared.core.story_dedup import check_duplicate_story

        pre_dup = check_duplicate_story(
            title=pre_caption,
            body=pre_caption,
            url=vid_url,
            channel_id=clean_tid,
            scope="global",
        )
        if pre_dup.is_duplicate:
            ctx.logger.info(
                f"   ⏭️ BỎ QUA TRÙNG SỰ KIỆN (Pre-Download): {pre_dup.reason} "
                f"| khớp bài '{pre_dup.matched_title[:70]}'"
            )
            return False, rights
    except Exception as dedup_err:
        ctx.logger.warning(f"   ⚠️ Lỗi kiểm tra trùng trước khi tải ({dedup_err})")

    return True, rights


def download_dedup_and_transcribe(
    ctx,
    candidate: dict,
    clean_tid: str,
) -> dict[str, Any]:
    """Download video, run Video Vector Dedup, transcribe with Whisper, and run Post-Whisper Dedup.

    Returns a dict with status ``ok`` | ``skip_handled`` | ``skip_retry``.
    """
    vid_url = candidate["url"]
    paths = download_tiktok_video(vid_url, ctx.temp_dir, candidate=candidate)
    if not paths:
        return {"status": "skip_retry"}

    up_path = paths.get("ai_studio") or paths.get("original")
    raw_video_path = paths.get("original") or up_path
    computed_video_sig = None

    if raw_video_path and os.path.exists(raw_video_path):
        try:
            from shared.core.video_vector_dedup import check_duplicate_video_vector

            vid_dup, computed_video_sig = check_duplicate_video_vector(
                raw_video_path,
                video_url=vid_url,
                channel_id=clean_tid,
            )
            if vid_dup.is_duplicate:
                ctx.logger.info(
                    f"   ⏭️ BỎ QUA TRÙNG HÌNH ẢNH VIDEO (Video Vector): {vid_dup.reason} "
                    f"| khớp '{vid_dup.matched_title[:70]}'"
                )
                return {"status": "skip_handled"}
        except Exception as vdup_err:
            ctx.logger.warning(f"   ⚠️ Lỗi kiểm tra Video Vector ({vdup_err})")

    whisper_transcript = ""
    if up_path and os.path.exists(up_path):
        ctx.logger.info("   🎙️ Đang bóc tách thoại video gốc bằng Faster-Whisper...")
        whisper_transcript = extract_transcript_from_media(up_path, model_name="base")

    caption = str(
        candidate.get("caption")
        or candidate.get("title")
        or f"Nguồn TikTok: {vid_url}"
    )

    # P0 Mandatory Domestic Life Scope Gate (Post-Whisper / Pre-Render) — catches hidden OOS in spoken audio or OCR
    from shared.core.editorial.domestic_scope import (
        evaluate_domestic_life_scope,
        extract_onscreen_text_from_video,
    )

    ocr_text_val = str(candidate.get("ocr_text") or "").strip()
    unscanned_ocr = False
    if not ocr_text_val and up_path and os.path.exists(up_path):
        ocr_text_val, unscanned_ocr = extract_onscreen_text_from_video(up_path)
    post_scope = evaluate_domestic_life_scope(
        title=caption,
        description=str(candidate.get("description") or ""),
        transcript=whisper_transcript,
        ocr_text=ocr_text_val,
        url=vid_url,
        source_type="tiktok",
        stage="pre_render",
        has_unscanned_onscreen_text=unscanned_ocr,
    )
    if not post_scope.passed:
        ctx.logger.info(
            f"   ⛔ [P0 Phạm vi đời sống - Pre-Render] {post_scope.decision}: {post_scope.reason}"
        )
        return {"status": "skip_handled", "scope_decision": post_scope.to_dict()}

    try:
        from shared.core.story_dedup import check_duplicate_story

        deep_dup = check_duplicate_story(
            title=caption,
            body=whisper_transcript or caption,
            url=vid_url,
            channel_id=clean_tid,
            scope="global",
        )
        if deep_dup.is_duplicate:
            ctx.logger.info(
                f"   ⏭️ BỎ QUA TRÙNG NỘI DUNG (Vector DB / Event DNA): {deep_dup.reason} "
                f"| khớp bài '{deep_dup.matched_title[:70]}'"
            )
            return {"status": "skip_handled"}
    except Exception as deep_dedup_err:
        ctx.logger.warning(f"   ⚠️ Lỗi kiểm tra trùng sau Whisper ({deep_dedup_err})")

    return {
        "status": "ok",
        "paths": paths,
        "up_path": up_path,
        "caption": caption,
        "whisper_transcript": whisper_transcript,
        "computed_video_sig": computed_video_sig,
    }


TIKTOK_AUTO_REROUTE_ENABLED = (
    os.getenv("TIKTOK_AUTO_REROUTE_ENABLED", "0").strip().lower() in ("1", "true", "yes")
)


def route_candidate_channel(
    ctx,
    *,
    caption: str,
    whisper_transcript: str,
    src_url: str,
    clean_tid: str,
    resolved_content_profile: dict,
    operator_profiles: tuple,
    render_settings: dict,
    tts_voice_id: str,
    rerouted_account_cache: dict,
) -> dict[str, Any]:
    """Keep the configured TikTok channel by default (auto-reroute disabled)."""
    target_tid = clean_tid
    target_content_profile = resolved_content_profile
    target_operator_profiles = operator_profiles
    target_render_settings = render_settings
    target_voice_id = tts_voice_id
    rerouted_bundle = None

    if not TIKTOK_AUTO_REROUTE_ENABLED:
        ctx.logger.info(
            f"   🎯 Giữ nguyên kênh nguồn TikTok: {clean_tid} (đã tắt tự động chuyển kênh)."
        )
        return {
            "status": "ok",
            "target_tid": target_tid,
            "target_content_profile": target_content_profile,
            "target_operator_profiles": target_operator_profiles,
            "target_render_settings": target_render_settings,
            "target_voice_id": target_voice_id,
            "rerouted_bundle": rerouted_bundle,
            "target_sheet_name": "tổng",
        }

    try:
        from shared.core.channels.router import route_tiktok_video

        route_decision = route_tiktok_video(
            caption=caption,
            transcript=whisper_transcript,
            source_url=src_url,
            default_channel=clean_tid,
            use_ai=True,
        )
        if route_decision.get("should_skip"):
            ctx.logger.info(
                f"   ⏭️ Bộ định tuyến bỏ qua video PR/quảng cáo: {route_decision.get('reason', '')}"
            )
            return {"status": "skip_handled"}

        routed_ch = str(route_decision.get("channel_id") or "").strip()
        if routed_ch and routed_ch != clean_tid:
            target_tid = routed_ch
            target_operator_profiles = ()
            target_content_profile = get_content_profile(target_tid)
            rerouted_bundle = resolve_rerouted_channel_bundle(
                target_tid,
                fallback_render_settings=render_settings,
                fallback_voice_id=tts_voice_id,
                account_cache=rerouted_account_cache,
            )
            target_render_settings = rerouted_bundle["render_settings"]
            target_voice_id = rerouted_bundle["voice_id"]
            ctx.logger.info(
                f"   🔀 Chuyển kênh tự động: {clean_tid} → {target_tid} "
                f"({route_decision.get('reason', '')})"
            )
        else:
            ctx.logger.info(
                f"   🎯 Định tuyến kênh giữ nguyên: {target_tid} "
                f"({route_decision.get('reason', '')})"
            )
    except Exception as route_err:
        ctx.logger.warning(f"   ⚠️ Lỗi định tuyến kênh tự động ({route_err}) → giữ kênh {clean_tid}")

    return {
        "status": "ok",
        "target_tid": target_tid,
        "target_content_profile": target_content_profile,
        "target_operator_profiles": target_operator_profiles,
        "target_render_settings": target_render_settings,
        "target_voice_id": target_voice_id,
        "rerouted_bundle": rerouted_bundle,
        "target_sheet_name": "tổng",
    }
