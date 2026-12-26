"""TikTok Matrix worker CLI entrypoint & thin stage orchestrator.

Stage implementations live in ``shared/core/tiktok_pipeline/``:
- ``config.py``: paths, credentials, rerouted channel bundle & voice lookup
- ``crawl_stage.py``: ClipSaver discovery, ranking, 3-layer dedup, download, Whisper & routing
- ``script_stage.py``: AI analysis, single repair, Content/Evidence/Visual/Social quality gates
- ``render_stage.py``: Voice TTS, frame/logo/font assets, OpenCV check, Remix & VideoQA
- ``publish_stage.py``: Drive upload, Sheet recovery/persistence, vectors, ledger & webhook
"""

from __future__ import annotations

import os
import sys
import time

# =========================================================================
# 1. THIẾT LẬP ĐƯỜNG DẪN HỆ THỐNG TRƯỚC TIÊN (Để chống lỗi ModuleNotFoundError)
# =========================================================================
SHARED_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKSPACE_ROOT = os.path.dirname(SHARED_DIR)
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
if SHARED_DIR not in sys.path:
    sys.path.insert(0, SHARED_DIR)
PROJECT_ROOT = SHARED_DIR

try:
    from core.context import AccountContext
    from core.pipeline_state import PipelineLifecycle
    from core.prompt_builder import get_content_profile
    from core.quality_log import append_quality_event
    from services.supabase_api import SupabaseAPI
    from services.tele_reporter import TeleReporter
    from shared.core.tiktok_pipeline.config import (
        CREDENTIALS_FILE,
        FONT_DIR,
        FRAME_DIR,
        LOGO_DIR,
        TEMP_VOICE_DIR,
        is_valid_vietnamese,
        load_credentials,
        resolve_rerouted_channel_bundle as _resolve_rerouted_channel_bundle,
    )
    from shared.core.tiktok_pipeline.crawl_stage import (
        download_dedup_and_transcribe,
        fetch_and_rank_channel_candidates,
        route_candidate_channel,
        run_pre_download_gates,
    )
    from shared.core.tiktok_pipeline.publish_stage import (
        create_sheet_script_row,
        persist_drive_link_to_sheet as _persist_drive_link_to_sheet,
        retry_pending_sheet_results,
        update_channel_checkpoint,
        upload_and_publish_video,
    )
    from shared.core.tiktok_pipeline.render_stage import (
        handle_tts_and_update_sheet,
        voice_render_and_qa,
    )
    from shared.core.tiktok_pipeline.script_stage import generate_and_validate_script
except ImportError as exc:
    print(f"❌ Lỗi Import thư viện: {exc}")
    sys.exit(1)


def run_worker_process(account_id: str) -> None:
    ctx = AccountContext(account_id)
    ctx.logger.info(f"🚀 WORKER STARTED: {account_id}")

    cfg = ctx.config
    if not cfg:
        ctx.logger.error("❌ Không lấy được config từ Supabase. Dừng worker.")
        return

    tiktok_id = cfg.get("tiktok_id")
    folder_id = load_credentials().get("id_folder")
    settings = SupabaseAPI.get_system_config("app_settings") or {}
    sheet_url = settings.get("sheet_url") or settings.get("google_sheet_url")
    tts_api_key = settings.get("api_key") or settings.get("everai_api_key")
    tts_voice_id = cfg.get("voice_id") or settings.get("voice_id") or settings.get("everai_voice_id", "1")

    if not sheet_url or not tts_api_key:
        ctx.logger.error("❌ Lỗi: Thiếu Sheet URL hoặc API Key.")
        return

    state = ctx.load_state()
    state.setdefault("crawled_videos", [])
    state.setdefault("crawled_video_titles", [])
    state.setdefault("pending_video_index_increments", {})

    retry_pending_sheet_results(ctx, sheet_url, state)
    pending_results = ctx.load_pending_results()
    pending_urls = {str(item.get("candidate_url") or "") for item in pending_results}
    pending_titles = {str(item.get("title_key") or "") for item in pending_results}

    processed_count = 0
    acc_limit = cfg.get("video_limit_per_run", 3)
    rerouted_account_cache: dict = {}

    for channel in cfg.get("channels", []):
        if processed_count >= acc_limit:
            ctx.logger.info(f"🛑 Đã đạt giới hạn tài khoản ({acc_limit} video). Dừng quét kênh tiếp theo.")
            break
        if not channel.get("active", True):
            continue

        src_url = channel.get("url") or channel.get("channel_url")
        if not src_url:
            continue

        limit = max(1, min(int(channel.get("limit", 3) or 3), 3))
        render_settings = channel.get("render_settings", {})
        clean_tid = tiktok_id.replace("@", "").strip()
        operator_profiles = (
            cfg.get("content_profile"),
            cfg.get("extra_content"),
            cfg.get("content_instruction"),
            cfg.get("profile_instruction"),
        )
        resolved_content_profile = get_content_profile(clean_tid, *operator_profiles)
        manual_topic_approval = str(
            os.environ.get("TIKTOK_TOPIC_GATE", "off")
        ).strip().lower() not in {"1", "true", "yes", "on"}

        new_videos_batch, videos_to_process = fetch_and_rank_channel_candidates(
            ctx,
            src_url,
            limit,
            state,
            pending_urls,
            pending_titles,
            resolved_content_profile,
            manual_topic_approval,
        )
        if not videos_to_process:
            continue

        def mark_candidate_handled(handled_candidate: dict) -> None:
            video_url = handled_candidate.get("url", "")
            handled_title_key = handled_candidate.get("title_key", "")
            if video_url not in state["crawled_videos"]:
                state["crawled_videos"].append(video_url)
            if handled_title_key and handled_title_key not in state["crawled_video_titles"]:
                state["crawled_video_titles"].append(handled_title_key)
            state["crawled_videos"] = state["crawled_videos"][-2000:]
            state["crawled_video_titles"] = state["crawled_video_titles"][-2000:]
            ctx.save_state(state)

        for candidate in videos_to_process:
            vid_url = candidate["url"]
            if processed_count >= acc_limit:
                ctx.logger.info(
                    f"🛑 Đã đạt giới hạn tài khoản ({acc_limit} video). Ngừng xử lý các video còn lại trong kênh."
                )
                break

            ctx.logger.info(f"▶️ BẮT ĐẦU VIDEO: {vid_url}")
            gate_ok, rights = run_pre_download_gates(ctx, candidate, channel, clean_tid)
            if not gate_ok:
                mark_candidate_handled(candidate)
                continue

            lifecycle = PipelineLifecycle("tiktok_matrix", vid_url)
            quality_score = 0
            qa_result = None
            try:
                dl = download_dedup_and_transcribe(ctx, candidate, clean_tid)
                if dl["status"] == "skip_handled":
                    mark_candidate_handled(candidate)
                    continue
                if dl["status"] != "ok":
                    continue

                route = route_candidate_channel(
                    ctx,
                    caption=dl["caption"],
                    whisper_transcript=dl["whisper_transcript"],
                    src_url=src_url,
                    clean_tid=clean_tid,
                    resolved_content_profile=resolved_content_profile,
                    operator_profiles=operator_profiles,
                    render_settings=render_settings,
                    tts_voice_id=tts_voice_id,
                    rerouted_account_cache=rerouted_account_cache,
                )
                if route["status"] == "skip_handled":
                    mark_candidate_handled(candidate)
                    continue

                target_tid = route["target_tid"]
                target_sheet_name = route["target_sheet_name"]

                script_out = generate_and_validate_script(
                    ctx,
                    lifecycle=lifecycle,
                    candidate=candidate,
                    up_path=dl["up_path"],
                    caption=dl["caption"],
                    whisper_transcript=dl["whisper_transcript"],
                    clean_tid=clean_tid,
                    target_tid=target_tid,
                    target_content_profile=route["target_content_profile"],
                    target_operator_profiles=route["target_operator_profiles"],
                    rights=rights,
                    cfg=cfg,
                    manual_topic_approval=manual_topic_approval,
                )
                if script_out["status"] == "skip_handled":
                    mark_candidate_handled(candidate)
                    continue
                if script_out["status"] != "ok":
                    continue

                ai_result = script_out["ai_result"]
                quality_score = script_out["quality_score"]

                row_data = create_sheet_script_row(
                    ctx,
                    ai_result=ai_result,
                    vid_url=vid_url,
                    src_url=src_url,
                    target_tid=target_tid,
                    target_sheet_name=target_sheet_name,
                    sheet_url=sheet_url,
                )
                if not row_data:
                    continue

                if not is_valid_vietnamese(row_data.get("content_text", "")) and is_valid_vietnamese(
                    row_data.get("title_text", "")
                ):
                    ctx.logger.error(
                        "   ❌ LỖI AI: Content trả về là tiếng Việt không dấu (hoặc bị rỗng). BỎ QUA video này!"
                    )
                    _persist_drive_link_to_sheet(
                        sheet_url, row_data["row"], "LỖI: AI TRẢ TEXT KHÔNG DẤU", sheet_name=target_sheet_name
                    )
                    continue

                rendered = voice_render_and_qa(
                    ctx,
                    lifecycle=lifecycle,
                    ai_result=ai_result,
                    row_data=row_data,
                    paths=dl["paths"],
                    vid_url=vid_url,
                    src_url=src_url,
                    source_name=str(channel.get("source_name") or ""),
                    target_tid=target_tid,
                    target_voice_id=route["target_voice_id"],
                    target_render_settings=route["target_render_settings"],
                    target_sheet_name=target_sheet_name,
                    sheet_url=sheet_url,
                    tts_api_key=tts_api_key,
                    rerouted_bundle=route["rerouted_bundle"],
                    rerouted_account_cache=rerouted_account_cache,
                    quality_score=quality_score,
                )
                qa_result = rendered["qa_result"]

                upload_and_publish_video(
                    ctx,
                    lifecycle=lifecycle,
                    candidate=candidate,
                    ai_result=ai_result,
                    row_data=row_data,
                    final_path=rendered["final_path"],
                    qa_result=qa_result,
                    caption=dl["caption"],
                    whisper_transcript=dl["whisper_transcript"],
                    computed_video_sig=dl["computed_video_sig"],
                    vid_url=vid_url,
                    src_url=src_url,
                    target_tid=target_tid,
                    target_sheet_name=target_sheet_name,
                    sheet_url=sheet_url,
                    folder_id=folder_id,
                    quality_score=quality_score,
                    state=state,
                    mark_candidate_handled=mark_candidate_handled,
                    content_id=rendered.get("content_id", ""),
                    have_frame_ai=rendered.get("have_frame_ai"),
                    have_frame_opencv=rendered.get("have_frame_opencv"),
                    frame_intervals=rendered.get("frame_intervals"),
                )
                processed_count += 1

            except Exception as exc:
                failure = lifecycle.fail_from_exception(exc)
                exception_qa = getattr(exc, "qa_result", None)
                if exception_qa is not None:
                    qa_result = exception_qa
                append_quality_event(
                    "tiktok_matrix",
                    clean_tid,
                    quality_score,
                    "failed",
                    stage=failure.stage,
                    item_id=vid_url,
                    error_code=failure.error_code,
                    retryable=failure.retryable,
                    message=failure.message,
                    qa=qa_result.to_dict() if qa_result else None,
                    evidence_path=str(getattr(exc, "evidence_path", "") or ""),
                )
                try:
                    TeleReporter.log_pipeline_failure(clean_tid, failure)
                except Exception as report_error:
                    ctx.logger.error(f"   ⚠️ Không ghi được failure stats: {report_error}")
                ctx.logger.error(f"   🔥 {failure.error_code} ({failure.stage}): {failure.message}")
                if not failure.retryable:
                    mark_candidate_handled(candidate)
                    ctx.logger.info(
                        "   ⏭️ Lỗi không thể tự hồi phục; đã đánh dấu video để không xử lý lặp."
                    )
            finally:
                ctx.cleanup_temp()
                time.sleep(5)

        update_channel_checkpoint(
            ctx,
            tiktok_id=tiktok_id,
            src_url=src_url,
            channel=channel,
            new_videos_batch=new_videos_batch,
            state=state,
        )

    ctx.logger.info(f"🏁 WORKER FINISHED. Tổng video thành công: {processed_count}/{acc_limit}")


if __name__ == "__main__":
    args = sys.argv[1:]
    account_id = None
    for arg in args:
        arg = arg.strip()
        if not arg.startswith("--"):
            account_id = arg

    if not account_id:
        print("\n❌ LỖI: Thiếu ID tài khoản! (Ví dụ: @tai_khoan)")
    else:
        try:
            run_worker_process(account_id)
        except Exception as exc:
            print(f"🔥 WORKER CRASHED: {exc}")
            import traceback

            traceback.print_exc()
