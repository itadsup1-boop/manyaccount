"""Stage 1-2 (Download + Script): Download, Vector Dedup, Whisper, AI analysis, Fallback & Gates."""

from __future__ import annotations

import os
from typing import Any

from apps.creator_facebook.facebook_pipeline.config import (
    append_fb_quality_log,
    get_source_target_channel,
    resolve_channel_edit_mode,
)
from apps.creator_facebook.facebook_pipeline.hook_mode import (
    build_low_data_hook_fallback,
    clean_facebook_caption,
    is_low_data_reason,
    prepare_hook_content,
)
from apps.creator_facebook.facebook_pipeline.source_config import (
    EDIT_MODE_HOOK_THEN_ORIGINAL,
    EDIT_MODE_KEEP_ALL,
    EDIT_MODE_TITLE_ONLY,
    EDIT_MODE_TITLE_SCRIPT,
)
from apps.creator_facebook.facebook_pipeline.title_mode import prepare_title_only_content
from apps.creator_facebook.fb_downloader import download_video
from shared.core.ai_provider_factory import analyze_video_content, get_configured_ai_provider
from shared.core.content_repair import prepare_content_with_single_repair, summarize_validation
from shared.core.evidence_guard import EVIDENCE_GUARD_ENABLED, guard_evidence, summarize_evidence
from shared.core.pipeline_state import PipelineStageError
from shared.core.prompt_builder import get_content_profile
from shared.core.social_evidence import build_social_evidence_pack
from shared.core.social_quality_gate import evaluate_social_quality, summarize_social_quality
from shared.core.story_dedup import check_duplicate_story
from shared.core.video_vector_dedup import check_duplicate_video_vector
from shared.core.visual_grounding import guard_visual_grounding, summarize_visual_grounding
from shared.modules.whisper_transcriber import extract_transcript_from_media


def download_dedup_and_transcribe_fb(
    video: dict,
    source: dict,
    *,
    is_vnego_source: bool,
    keep_all: bool,
    check_hash_exists_fn,
) -> dict[str, Any]:
    """Download media, run file-hash & Video Vector dedup, clean caption, and run Faster-Whisper."""
    caption = video.get("caption", "").strip()
    if isinstance(video.get("pre_downloaded"), dict) and video["pre_downloaded"].get("path"):
        dl = video["pre_downloaded"]
        print(f"      📥 [1/6] Dùng video đã tải sẵn ({os.path.basename(dl['path'])})")
    else:
        print("      📥 [1/6] Download...")
        dl = download_video(
            video["url"],
            video["video_id"],
            source_type=source.get("source_type", "page"),
            channel_id=get_source_target_channel(source),
        )
    if not dl:
        raise PipelineStageError(
            "selected",
            "SOURCE_DOWNLOAD_FAILED",
            "Không tải được video nguồn. Với TikTok, đã thử TikWM và yt-dlp; "
            "hãy kiểm tra lại link hoặc thử lại sau.",
        )

    # Ghi nhận ngay sau khi tải xong để pipeline ngoài vẫn dọn được
    # nếu vector dedup, Whisper hoặc bất kỳ bước nào bên dưới phát sinh lỗi.
    video["_runtime_download_path"] = str(dl.get("path") or "")

    if not is_vnego_source and check_hash_exists_fn(dl["hash"], source):
        print("      ⏭️ Trùng file hash → skip")
        return {"status": "duplicate", "dl": dl}

    computed_video_sig = None
    if not source.get("is_telegram_bot") and not video.get("allow_cross_channel_broadcast"):
        vid_dup, computed_video_sig = check_duplicate_video_vector(
            dl["path"],
            video_url=str(video.get("url") or ""),
            channel_id=get_source_target_channel(source),
        )
        if vid_dup.is_duplicate:
            print(
                f"      ⏭️ [Chống trùng Video Vector] {vid_dup.reason} "
                f"(trùng với video đã làm: {vid_dup.matched_url}) → Bỏ qua ngay trước khi gửi ChatGPT!"
            )
            return {"status": "duplicate", "dl": dl}

    if dl.get("title") and len(dl["title"]) > 5:
        real_title = str(dl["title"]).strip()
        parts = [p.strip() for p in real_title.split(" | ") if p.strip()]
        stat_tokens = (
            "views", "lượt xem", "reactions", "lượt thích",
            "comments", "bình luận", "shares", "lượt chia sẻ",
        )
        candidate_caption = ""
        for part in parts:
            part_lower = part.lower()
            if any(tok in part_lower for tok in stat_tokens) and len(part.split()) <= 8:
                continue
            cleaned_part = clean_facebook_caption(part)
            if cleaned_part:
                candidate_caption = cleaned_part
                break
        if not candidate_caption:
            candidate_caption = clean_facebook_caption(real_title)
        if candidate_caption:
            caption = candidate_caption
            print(f'      📝 Tìm thấy Caption xịn: "{caption[:80]}..."')

    caption = clean_facebook_caption(caption)

    whisper_transcript = ""
    # P0 Phạm vi bắt buộc: luôn bóc tách lời thoại gốc (kể cả chế độ keep_all) để không lọt nội dung bị loại ẩn trong tiếng gốc.
    if video.get("pre_transcript") is not None:
        whisper_transcript = str(video.get("pre_transcript") or "")
        print(f"      🎙️ Dùng lại lời thoại Whisper đã bóc tách ({len(whisper_transcript.split())} từ)")
    else:
        print("      🎙️ Đang bóc tách lời thoại âm thanh từ video (Faster-Whisper)...")
        whisper_transcript = extract_transcript_from_media(
            dl["path"], model_name="base", language="vi"
        )

    return {
        "status": "ok",
        "dl": dl,
        "caption": caption,
        "whisper_transcript": whisper_transcript,
        "computed_video_sig": computed_video_sig,
    }


def analyze_and_validate_fb_script(
    *,
    lifecycle,
    video: dict,
    source: dict,
    dl: dict,
    caption: str,
    whisper_transcript: str,
    rights,
) -> dict[str, Any]:
    """Run AI analysis, low-data hook fallback, Story Vector dedup, all quality gates & OpenCV check."""
    target_tiktok_id = get_source_target_channel(source)
    mode_cfg = resolve_channel_edit_mode(source, target_tiktok_id)
    effective_base_mode = str(mode_cfg.get("base_mode") or source.get("edit_mode") or "")
    edit_mode = (
        "full_ai_voiceover"
        if (
            (mode_cfg.get("has_override") or mode_cfg.get("is_custom"))
            and mode_cfg.get("body_audio") == "voice_ai"
            and effective_base_mode in (EDIT_MODE_HOOK_THEN_ORIGINAL, EDIT_MODE_TITLE_ONLY)
        )
        else effective_base_mode
    )
    hook_then_original = effective_base_mode == EDIT_MODE_HOOK_THEN_ORIGINAL
    keep_all = effective_base_mode == EDIT_MODE_KEEP_ALL
    title_only = effective_base_mode == EDIT_MODE_TITLE_ONLY
    title_script = effective_base_mode == EDIT_MODE_TITLE_SCRIPT
    intro_frame_clean_ai = effective_base_mode == "intro_frame_body_clean_ai_voice"
    if mode_cfg.get("has_override") or mode_cfg.get("is_custom"):
        if mode_cfg.get("body_audio") == "voice_ai" and hook_then_original:
            hook_then_original = False
            intro_frame_clean_ai = not bool(mode_cfg.get("body_frame_enabled", False))
    pass_through = keep_all
    operator_instruction = source.get("extra_content", "")
    ocr_text_val = str(video.get("ocr_text") or dl.get("ocr_text") or "").strip()

    # P0 Mandatory Domestic Life Scope Gate (Pre-Render) — applies to ALL modes (including keep_all,
    # skip_topic_filter=True, single-channel, hook_then_original, title_only, Telegram bot!)
    from shared.core.editorial.domestic_scope import (
        evaluate_domestic_life_scope,
        extract_onscreen_text_from_video,
    )

    unscanned_ocr = False
    if not ocr_text_val and dl.get("path") and os.path.isfile(str(dl.get("path"))):
        ocr_text_val, unscanned_ocr = extract_onscreen_text_from_video(str(dl["path"]))

    dl["whisper_transcript"] = whisper_transcript
    dl["ocr_text"] = ocr_text_val
    is_comm = str(source.get("source_type") or "").strip().lower() in {"group", "facebook_group"}
    pre_render_scope = evaluate_domestic_life_scope(
        title=caption,
        description=str(video.get("description") or ""),
        transcript=whisper_transcript,
        ocr_text=ocr_text_val,
        url=str(video.get("url") or ""),
        source_type=str(source.get("source_type") or "facebook"),
        stage="pre_render",
        is_community_source=is_comm,
        verified_story=bool(video.get("verified_story", False)),
        has_unscanned_onscreen_text=unscanned_ocr,
    )
    # An unverified group post can be rendered only for an explicitly enabled manual queue.
    queue_only = (
        is_comm and pre_render_scope.primary_category == "unverified_community_source"
        and os.getenv("FACEBOOK_GROUP_REQUIRE_REVIEW", "false").strip().lower() in {"1", "true", "yes", "on"}
    )
    if not pre_render_scope.passed and not queue_only:
        print(f"      ⛔ [P0 Phạm vi đời sống - Pre-Render] {pre_render_scope.decision}: {pre_render_scope.reason}")
        append_fb_quality_log(
            "facebook",
            source.get("source_name", ""),
            0,
            "scope_review" if pre_render_scope.decision == "REVIEW" else "scope_rejected",
            pre_render_scope.reason,
            stage="pre_render_scope",
            item_id=str(video.get("url") or ""),
            scope_decision=pre_render_scope.to_dict(),
        )
        return {
            "status": "scope_review" if pre_render_scope.decision == "REVIEW" else "skip",
            "scope_decision": pre_render_scope.to_dict(),
        }

    evidence_pack = build_social_evidence_pack(
        source_type="facebook",
        source_url=video.get("url", ""),
        caption=caption,
        transcript=whisper_transcript,
        ocr_text=ocr_text_val,
        metadata={**video, **dl},
    )

    if keep_all:
        print("      🧷 [2/6] Mode GIỮ NGUYÊN TOÀN BỘ — bỏ qua AI phân tích.")
        ai_result = {
            "title_tiktok": caption[:100],
            "hook": "",
            "script_voice": "",
            "main_idea": caption[:150],
            "have_frame": False,
            "detected_competitor_frame_end_sec": None,
            "should_make_video": True,
            "scenes": [],
            "tone": "Trung tính",
            "quality_score": 7,
        }
    else:
        active_provider = get_configured_ai_provider().upper()
        print(f"      🤖 [2/6] {active_provider} phân tích video...")
        ai_result = analyze_video_content(
            dl["path"],
            caption,
            is_tele_bot=source.get("is_telegram_bot", False),
            extra_content=operator_instruction,
            profile_id=target_tiktok_id,
            edit_mode=edit_mode,
            whisper_transcript=whisper_transcript,
            hide_chrome=bool(source.get("hide_chrome", False)),
        )

    ai_was_unavailable = False
    if not ai_result:
        ai_was_unavailable = True
        if source.get("is_telegram_bot"):
            print("      ℹ️ AI không khả dụng — dùng caption gốc")
            ai_result = {
                "title_tiktok": caption[:100],
                "hook": caption[:80],
                "script_voice": caption[:200],
                "main_idea": caption[:150],
                "have_frame": False,
                "detected_competitor_frame_end_sec": None,
                "should_make_video": True,
                "scenes": [],
            }
        else:
            print("      ℹ️ AI không khả dụng — chuyển sang chế độ đọc Title/Hook + video gốc")
            ai_result = {
                "title_tiktok": "",
                "hook": "",
                "script_voice": "",
                "main_idea": caption[:150],
                "have_frame": False,
                "detected_competitor_frame_end_sec": None,
                "should_make_video": False,
                "skip_reason": "AI không khả dụng — thiếu dữ liệu để viết bản tin đầy đủ",
                "scenes": [],
            }
    lifecycle.advance("scripted")

    editorial_profile = get_content_profile(target_tiktok_id, operator_instruction)
    if hook_then_original:
        prepared_content = prepare_hook_content(
            ai_result, caption=caption, channel_id=target_tiktok_id, source_url=video["url"]
        )
    elif title_only:
        prepared_content = prepare_title_only_content(
            ai_result, caption=caption, channel_id=target_tiktok_id, source_url=video["url"]
        )
    else:
        prepared_content = prepare_content_with_single_repair(
            ai_result,
            source_type="facebook",
            channel_id=target_tiktok_id,
            source_url=video["url"],
            profile=editorial_profile,
            repair_callback=lambda instruction: analyze_video_content(
                dl["path"],
                caption,
                is_tele_bot=source.get("is_telegram_bot", False),
                extra_content=operator_instruction,
                profile_id=target_tiktok_id,
                repair_instruction=instruction,
                edit_mode=edit_mode,
                whisper_transcript=whisper_transcript,
                hide_chrome=bool(source.get("hide_chrome", False)),
            ),
        )
    ai_result = prepared_content.content
    if prepared_content.repair_attempts:
        repair_status = "đạt" if prepared_content.repaired else "chưa đạt"
        print(f"      🔧 Đã sửa kịch bản 1 lần: {repair_status}.")

    def _check_vector_duplicate() -> bool:
        if pass_through or source.get("is_telegram_bot") or video.get("allow_cross_channel_broadcast"):
            return False
        ai_title_for_vec = (
            f"{ai_result.get('title_tiktok') or ''} | {ai_result.get('hook') or ''}"
        ).strip(" |")
        ai_content_for_vec = (
            f"{ai_result.get('script_voice') or ''} {ai_result.get('main_idea') or ''} {caption}"
        ).strip()
        if not (ai_title_for_vec or ai_content_for_vec):
            return False
        dup_story = check_duplicate_story(
            title=ai_title_for_vec,
            body=ai_content_for_vec,
            url=str(video.get("url") or ""),
            channel_id=target_tiktok_id,
        )
        if dup_story.is_duplicate:
            dup_reason = (
                f"Trùng nội dung Vector ({dup_story.reason}) với bài đã làm: "
                f"'{dup_story.matched_title[:65]}' ({dup_story.matched_url})"
            )
            print(f"      ⏭️ [Chống trùng Vector FB/TikTok] {dup_reason} → Bỏ qua không làm lại!")
            append_fb_quality_log(
                "facebook",
                source.get("source_name", ""),
                int(ai_result.get("quality_score", 0) or 0),
                "skip",
                dup_reason,
            )
            return True
        return False

    if _check_vector_duplicate():
        return {"status": "skip"}

    hook_fallback_active = False

    def _activate_low_data_hook_fallback(trigger_reason: str) -> bool:
        nonlocal ai_result, prepared_content, hook_then_original, title_script, intro_frame_clean_ai, hook_fallback_active
        if pass_through or title_only or source.get("is_telegram_bot") or hook_fallback_active:
            return False
        rewrite_cb = None
        if not ai_was_unavailable:
            rewrite_cb = lambda long_caption: analyze_video_content(
                "",
                long_caption,
                is_tele_bot=False,
                extra_content=operator_instruction,
                profile_id=target_tiktok_id,
                edit_mode=EDIT_MODE_HOOK_THEN_ORIGINAL,
                whisper_transcript=whisper_transcript,
                hide_chrome=bool(source.get("hide_chrome", False)),
            )
        fallback = build_low_data_hook_fallback(
            ai_result,
            caption=caption,
            channel_id=target_tiktok_id,
            source_url=video["url"],
            rewrite_hook_callback=rewrite_cb,
        )
        if not fallback:
            return False
        prepared_content, strategy = fallback
        ai_result = prepared_content.content
        hook_then_original = True
        title_script = False
        intro_frame_clean_ai = False
        hook_fallback_active = True
        strategy_labels = {
            "short_caption_direct": "Title ngắn → lấy trực tiếp title bài làm Hook",
            "long_caption_ai_hook": "Title dài → dùng Hook AI đã biến tấu",
            "long_caption_ai_title": "Title dài → dùng tiêu đề gọn AI đã biến tấu",
            "long_caption_rewritten_by_ai": "Title dài → AI biến tấu lại thành Hook",
            "long_caption_condensed": "Title dài → tự động rút gọn thành Hook",
            "no_caption_ai_hook": "Không có caption → dùng Hook AI nhận diện từ video",
            "no_caption_ai_title": "Không có caption → dùng tiêu đề AI nhận diện từ video",
        }
        label = strategy_labels.get(strategy, strategy)
        print(
            f"      🪄 [Thiếu dữ liệu → Chế độ Hook + Video gốc] ({label})\n"
            f"         ↳ Lý do ban đầu: {str(trigger_reason)[:140]}\n"
            f"         ↳ Hook cho Voice AI đọc: \"{ai_result.get('hook', '')}\""
        )
        return True

    should_make_video = ai_result.get("should_make_video", True)
    if source.get("is_telegram_bot"):
        should_make_video = True

    topic_fit = ai_result.get("topic_fit", True)
    if (
        not pass_through
        and not source.get("is_telegram_bot")
        and not source.get("skip_topic_filter")
        and (str(topic_fit).lower() == "false" or not topic_fit)
    ):
        # A02: NEVER switch edit mode or activate low-data fallback to bypass an explicit off-topic verdict!
        topic_fit_reason = ai_result.get("topic_fit_reason") or ai_result.get("skip_reason", "")
        print(f"      ⏭️ Video không đúng định vị kênh → skip (chặn bypass bằng fallback). {topic_fit_reason}")
        append_fb_quality_log(
            "facebook", source.get("source_name", ""), int(ai_result.get("quality_score", 0)), "skip", topic_fit_reason
        )
        return {"status": "skip"}

    if not pass_through and (str(should_make_video).lower() == "false" or not should_make_video):
        skip_reason = ai_result.get("skip_reason", "")
        if _activate_low_data_hook_fallback(skip_reason or "AI đánh giá thiếu dữ liệu"):
            if _check_vector_duplicate():
                return {"status": "skip"}
        else:
            print(f"      ⏭️ AI đánh giá: KHÔNG NÊN làm video này. {f'Lý do: {skip_reason}' if skip_reason else ''}")
            return {"status": "skip"}

    if not pass_through and not prepared_content.report.passed:
        validation_reason = summarize_validation(prepared_content.report)
        if _activate_low_data_hook_fallback(validation_reason):
            if _check_vector_duplicate():
                return {"status": "skip"}
        else:
            print(f"      ⏭️ ContentValidator không đạt → skip. {validation_reason}")
            append_fb_quality_log(
                "facebook", source.get("source_name", ""), int(ai_result.get("quality_score", 0)), "skip", validation_reason
            )
            return {"status": "skip"}
    print(f"      ✅ ContentValidator: {prepared_content.report.content_score}/100")

    evidence_report = guard_evidence(
        ai_result,
        source_type="facebook",
        source_url=video["url"],
        source_text=evidence_pack.source_text,
        profile=editorial_profile,
    )
    if not EVIDENCE_GUARD_ENABLED or pass_through or title_only or hook_then_original:
        print("      ⏭️ EvidenceGuard bỏ qua (tắt hoặc chế độ Hook/Tiêu đề + Video gốc).")
    elif not evidence_report.passed:
        evidence_reason = summarize_evidence(evidence_report)
        if _activate_low_data_hook_fallback(evidence_reason):
            if _check_vector_duplicate():
                return {"status": "skip"}
        else:
            print(f"      ⏭️ EvidenceGuard không đạt → skip. {evidence_reason}")
            append_fb_quality_log(
                "facebook", source.get("source_name", ""), int(ai_result.get("quality_score", 0)), "skip", evidence_reason
            )
            return {"status": "skip"}
    else:
        print(f"      ✅ EvidenceGuard: {evidence_report.score}/100")

    visual_report = guard_visual_grounding(
        ai_result,
        source_type="facebook",
        source_text=evidence_pack.source_text,
    )
    if not pass_through and not title_only and not hook_then_original and not visual_report.passed:
        visual_reason = summarize_visual_grounding(visual_report)
        if _activate_low_data_hook_fallback(visual_reason):
            if _check_vector_duplicate():
                return {"status": "skip"}
        else:
            print(f"      ⏭️ VisualGrounding không đạt → skip. {visual_reason}")
            append_fb_quality_log(
                "facebook", source.get("source_name", ""), int(ai_result.get("quality_score", 0)), "skip", visual_reason
            )
            return {"status": "skip"}
    print(f"      ✅ VisualGrounding: {visual_report.score}/100")

    social_report = evaluate_social_quality(
        ai_result,
        source_type="facebook",
        validation_report=prepared_content.report,
        evidence_report=evidence_report,
        visual_report=visual_report,
        rights_report=rights,
        evidence_pack=evidence_pack.to_dict(),
        frame_mode=bool(ai_result.get("have_frame")),
        threshold=int(os.environ.get("SOCIAL_QUALITY_THRESHOLD", "70")),
    )
    if (
        not social_report.passed
        and not pass_through
        and not source.get("is_telegram_bot")
        and not hook_then_original
        and not hook_fallback_active
    ):
        social_reason = summarize_social_quality(social_report)
        if _activate_low_data_hook_fallback(social_reason):
            if _check_vector_duplicate():
                return {"status": "skip"}
        else:
            print(f"      Social Quality Gate: {social_reason}")
            append_fb_quality_log(
                "facebook",
                source.get("source_name", ""),
                int(ai_result.get("quality_score", 0)),
                "skip",
                social_reason,
                editorial_score=social_report.score,
                ai_quality_score=int(ai_result.get("quality_score", 0) or 0),
                quality_breakdown=social_report.breakdown,
            )
            return {"status": "skip"}

    quality_score = int(ai_result.get("quality_score", 5))
    print(f"      ✅ Quality score: {quality_score}/10")
    lifecycle.advance("validated")
    append_fb_quality_log(
        "facebook",
        source.get("source_name", ""),
        quality_score,
        "validated",
        stage="validated",
        item_id=video.get("url", ""),
        source_url=video.get("url", ""),
        editorial_score=social_report.score,
        ai_quality_score=quality_score,
        quality_breakdown=social_report.breakdown,
    )

    hook = str(ai_result.get("hook", "") or "").strip()
    script_voice = str(ai_result.get("script_voice", "") or "").strip()
    if hook and script_voice:
        hook_clean = "".join(c for c in hook.lower() if c.isalnum() or c.isspace()).strip()
        script_clean = "".join(c for c in script_voice.lower() if c.isalnum() or c.isspace()).strip()
        if hook_clean and script_clean.startswith(hook_clean):
            hook_words = hook.split()
            script_words = script_voice.split()
            if len(script_words) > len(hook_words):
                script_voice = " ".join(script_words[len(hook_words) :]).strip()
                while script_voice and script_voice[0] in ".,!?:; -":
                    script_voice = script_voice[1:].strip()
                if script_voice:
                    script_voice = script_voice[0].upper() + script_voice[1:]

    title = str(ai_result.get("title_tiktok", "") or "").strip()
    if not hook and title:
        hook = title

    channel_force_frame = bool(source.get("force_full_frame"))
    have_frame_ai = bool(ai_result.get("have_frame", False))
    have_frame_opencv: bool | None = None
    frame_intervals: list[list[float]] = []
    detected_competitor_frame = have_frame_ai
    cv_frame_detected = False
    if not pass_through and not (
        channel_force_frame and not (hook_then_original or title_script or title_only)
    ):
        try:
            from shared.core.frame_detector import cross_check_have_frame

            final_hf, final_end, cv_res, tag = cross_check_have_frame(
                dl["path"],
                ai_have_frame=have_frame_ai,
                ai_frame_end_sec=ai_result.get("detected_competitor_frame_end_sec"),
            )
            if tag in (
                "cv_override_to_true",
                "cv_override_to_false",
                "kept_ai_full_duration_unconfirmed",
            ):
                print(
                    f"      🔄 Kiểm chéo 2 chiều (ChatGPT={have_frame_ai} → OpenCV={final_hf}, "
                    f"tag={tag}, conf={cv_res.confidence:.2f}): {cv_res.reason}"
                )
            detected_competitor_frame = final_hf
            cv_frame_detected = bool(cv_res.has_frame and cv_res.confidence >= 0.55)
            have_frame_opencv = cv_frame_detected
            raw_intervals = getattr(cv_res, "intervals", None)
            if isinstance(raw_intervals, (list, tuple)) and raw_intervals:
                frame_intervals = [
                    [round(float(seg[0]), 3), round(float(seg[1]), 3)]
                    for seg in raw_intervals
                    if isinstance(seg, (list, tuple)) and len(seg) >= 2
                ]
            elif cv_frame_detected and getattr(cv_res, "frame_end_sec", None):
                frame_intervals = [[0.0, round(float(cv_res.frame_end_sec), 3)]]
            ai_result["have_frame_ai"] = have_frame_ai
            ai_result["have_frame_opencv"] = have_frame_opencv
            ai_result["frame_intervals"] = frame_intervals
            ai_result["have_frame"] = final_hf
            if final_hf:
                ai_result["detected_competitor_frame_end_sec"] = final_end
        except Exception as cv_err:
            print(f"      ⚠️ OpenCV kiểm chéo 2 chiều lỗi ({cv_err}) → giữ theo ChatGPT")

    if channel_force_frame and not (pass_through or hook_then_original or title_script or title_only):
        have_frame = True
        print("      🖼️ Kênh bật force_full_frame → ép render CÓ FRAME xuyên suốt")
    else:
        have_frame = (
            False
            if (hook_then_original or title_script or title_only)
            else detected_competitor_frame
        )

    return {
        "status": "ok",
        "ai_result": ai_result,
        "quality_score": quality_score,
        "hook": hook,
        "script_voice": script_voice,
        "title": title,
        "have_frame": have_frame,
        "have_frame_ai": have_frame_ai,
        "have_frame_opencv": have_frame_opencv,
        "frame_intervals": frame_intervals,
        "detected_competitor_frame": detected_competitor_frame,
        "cv_frame_detected": cv_frame_detected,
        "channel_force_frame": channel_force_frame,
        "hook_then_original": hook_then_original,
        "title_only": title_only,
        "title_script": title_script,
        "intro_frame_clean_ai": intro_frame_clean_ai,
        "pass_through": pass_through,
        "target_tiktok_id": target_tiktok_id,
        "edit_mode_cfg": mode_cfg,
    }
