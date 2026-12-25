"""Stage 4 (Publish): Sheet persistence, Drive upload, vector & ledger recording, webhook, checkpoint."""

from __future__ import annotations

import os
import shutil
import time
from typing import Any

from core.pipeline_state import PipelineStageError
from core.quality_log import append_quality_event
from modules.upload_drive import upload_video_to_drive
from services.sheet_api import save_to_sheet, update_final_result
from services.supabase_api import SupabaseAPI
from services.tele_reporter import TeleReporter


def persist_drive_link_to_sheet(
    sheet_url: str,
    row: int,
    drive_link: str,
    sheet_name: str = "tổng",
) -> bool:
    """Update Drive link on the matching Google Sheet tab (`facebook` for Adsupnews, `tổng` for others)."""
    if sheet_name == "facebook":
        from datetime import datetime as _dt
        from services.sheet_api import (
            update_fb_drive_link,
            update_fb_finished_time,
            update_fb_status,
        )

        ok = update_fb_drive_link(row, drive_link)
        if ok:
            update_fb_status(row, "uploaded")
            update_fb_finished_time(row, _dt.now().strftime("%Y-%m-%d %H:%M:%S"))
        return bool(ok)
    return bool(update_final_result(sheet_url, row, drive_link))


def retry_pending_sheet_results(ctx, sheet_url: str, state: dict) -> int:
    """Ghi bù link Drive đã upload nhưng Sheet từng trả lỗi/rỗng."""
    pending = ctx.load_pending_results()
    if not pending:
        return 0

    remaining = []
    recovered = 0
    for item in pending:
        row = item.get("row")
        drive_link = str(item.get("drive_link") or "").strip()
        item_sheet_name = str(item.get("sheet_name") or "tổng").strip()
        if not row or not drive_link:
            remaining.append(item)
            continue
        from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

        pending_scope = evaluate_domestic_life_scope(
            title=str(item.get("title") or item.get("title_key") or ""),
            url=str(item.get("candidate_url") or item.get("source_url") or ""),
            source_type="tiktok",
            stage="pre_publish",
        )
        if pending_scope.decision == "REJECT":
            ctx.logger.warning(
                f"⛔ [P0 Hàng đợi cũ] Chặn ghi bù dòng {row} vì ngoài phạm vi đời sống trong nước: {pending_scope.reason}"
            )
            continue
        if persist_drive_link_to_sheet(sheet_url, row, drive_link, sheet_name=item_sheet_name):
            candidate_url = str(item.get("candidate_url") or "").strip()
            title_key = str(item.get("title_key") or "").strip()
            if candidate_url and candidate_url not in state.setdefault("crawled_videos", []):
                state["crawled_videos"].append(candidate_url)
            if title_key and title_key not in state.setdefault("crawled_video_titles", []):
                state["crawled_video_titles"].append(title_key)
            source_url = str(item.get("source_url") or "").strip()
            if source_url:
                counts = state.setdefault("pending_video_index_increments", {})
                counts[source_url] = int(counts.get(source_url, 0)) + 1
            local_path = str(item.get("local_path") or "").strip()
            if local_path and os.path.exists(local_path):
                try:
                    os.remove(local_path)
                except OSError:
                    pass
            recovered += 1
            ctx.logger.info(f"✅ Đã khôi phục kết quả pending: dòng {row} -> {drive_link}")
        else:
            remaining.append(item)

    ctx.save_pending_results(remaining)
    if recovered:
        ctx.save_state(state)
    if remaining:
        ctx.logger.warning(f"⚠️ Còn {len(remaining)} kết quả Drive chờ ghi lại vào Sheet.")
    return recovered


def create_sheet_script_row(
    ctx,
    *,
    ai_result: dict,
    vid_url: str,
    src_url: str,
    target_tid: str,
    target_sheet_name: str,
    sheet_url: str,
) -> dict[str, Any] | None:
    """Create the initial Google Sheet row for the validated script."""
    if target_sheet_name == "facebook":
        from services.sheet_api import save_fb_to_sheet

        sheet_result = save_fb_to_sheet(
            ai_result=ai_result,
            video_url=vid_url,
            source_name=str(src_url or ""),
            id_tiktok=target_tid,
        )
    else:
        sheet_result = save_to_sheet(
            script_url=sheet_url,
            link=vid_url,
            title=ai_result.get("hook", "") or ai_result.get("title_tiktok", "Video Viral"),
            script=ai_result.get("script_voice", ""),
            combined_hints=ai_result.get("hook", ""),
            original_video=vid_url,
            title_tiktok=ai_result.get("title_tiktok", ""),
            tiktok_id=target_tid,
            file_path="",
        )
    row_idx = sheet_result.get("row") if isinstance(sheet_result, dict) else None
    if not row_idx:
        ctx.logger.error(
            f"   ❌ Không ghi được kịch bản vào Google Sheet ({target_sheet_name}): {sheet_result}"
        )
        return None

    return {
        "row": row_idx,
        "title_text": ai_result.get("hook", "") or ai_result.get("title_tiktok", "Video Viral"),
        "content_text": ai_result.get("script_voice", ""),
        "tone": ai_result.get("tone", "Trung tính"),
        "music_mood": ai_result.get("music_mood"),
        "music_energy": ai_result.get("music_energy", 2),
        "is_sensitive": ai_result.get("is_sensitive", False),
        "tiktok_id_sheet": target_tid,
        "sheet_name": target_sheet_name,
    }


def upload_and_publish_video(
    ctx,
    *,
    lifecycle,
    candidate: dict,
    ai_result: dict,
    row_data: dict,
    final_path: str,
    qa_result,
    caption: str,
    whisper_transcript: str,
    computed_video_sig,
    vid_url: str,
    src_url: str,
    target_tid: str,
    target_sheet_name: str,
    sheet_url: str,
    folder_id: str | None,
    quality_score: int,
    state: dict,
    mark_candidate_handled,
    content_id: str = "",
    have_frame_ai: bool | None = None,
    have_frame_opencv: bool | None = None,
    frame_intervals: list[list[float]] | None = None,
) -> None:
    """Upload MP4 to Drive, persist Sheet link with outbox recovery, record vectors/ledger & notify."""
    from shared.core.production_ledger import make_stable_content_id
    from shared.core.video.video_qa import upload_verdict

    qa_decision = upload_verdict(qa_result)
    if qa_decision != "PASS":
        raise PipelineStageError(
            "qa_passed", f"VIDEO_QA_{qa_decision}",
            f"VideoQA ({qa_decision}) chặn upload tại publish_stage.",
            retryable=False,
        )

    # P0 Mandatory Domestic Life Scope Gate (Final Pre-Publish)
    from shared.core.editorial.domestic_scope import evaluate_final_publish_scope

    final_scope = evaluate_final_publish_scope(
        ai_result=ai_result,
        title=str(row_data.get("title_text") or ""),
        caption=caption,
        transcript=whisper_transcript,
        ocr_text=str(candidate.get("ocr_text") or ""),
        video_path=final_path,
        url=vid_url,
        source_type="tiktok",
    )
    if not final_scope.passed:
        raise PipelineStageError(
            "qa_passed",
            f"DOMESTIC_SCOPE_{final_scope.decision}",
            f"P0 Phạm vi đời sống ({final_scope.decision}) chặn tự động đăng: {final_scope.reason}",
            retryable=False,
        )

    resolved_content_id = str(content_id or "").strip() or make_stable_content_id(
        channel_id=target_tid,
        source_type="tiktok",
        source_url=vid_url,
        title=str(ai_result.get("title_tiktok") or row_data.get("title_text") or ""),
    )
    try:
        drv_link = upload_video_to_drive(final_path, folder_id=folder_id)
    except Exception as error:
        raise PipelineStageError("uploaded", "UPLOAD_FAILED", f"Lỗi upload Drive: {error}") from error
    if not drv_link:
        raise PipelineStageError("uploaded", "UPLOAD_FAILED", "Google Drive trả về link rỗng.")

    lifecycle.advance("uploaded")
    append_quality_event(
        "tiktok_matrix",
        target_tid,
        quality_score,
        "uploaded",
        stage="uploaded",
        item_id=vid_url,
        content_id=resolved_content_id,
        channel_id=target_tid,
        source_type="tiktok",
        qa=qa_result.to_dict(),
    )

    preserved_path = ""
    if final_path and os.path.exists(final_path):
        preserved_path = os.path.join(ctx.outbox_dir, os.path.basename(final_path))
        try:
            shutil.copy2(final_path, preserved_path)
        except OSError as copy_error:
            ctx.logger.warning(f"⚠️ Không sao lưu được MP4 chờ Sheet: {copy_error}")
            preserved_path = ""

    ctx.enqueue_pending_result({
        "candidate_url": vid_url,
        "title_key": candidate.get("title_key", ""),
        "source_url": src_url,
        "row": row_data["row"],
        "sheet_name": target_sheet_name,
        "drive_link": drv_link,
        "local_path": preserved_path,
        "created_at": time.time(),
    })

    if not persist_drive_link_to_sheet(sheet_url, row_data["row"], drv_link, sheet_name=target_sheet_name):
        raise PipelineStageError(
            "uploaded",
            "RESULT_PERSIST_FAILED",
            "Đã upload Drive nhưng không ghi được link vào Sheet.",
        )

    ctx.logger.info(f"   ✅ HOÀN TẤT (kênh {target_tid} → Sheet '{target_sheet_name}' #{row_data['row']})!")
    try:
        from shared.core.story_dedup import record_processed_story

        recorded_title = str(ai_result.get("title_tiktok") or caption or row_data.get("title_text") or "").strip()
        recorded_body = " ".join(
            part for part in (caption, whisper_transcript, str(ai_result.get("script_voice") or "")) if part
        ).strip()
        record_processed_story(
            title=recorded_title,
            body=recorded_body,
            url=vid_url,
            channel_id=target_tid,
            source_type="tiktok",
        )
    except Exception as rec_story_err:
        ctx.logger.warning(f"   ⚠️ Không lưu được vào Semantic Vector DB: {rec_story_err}")

    if computed_video_sig is not None:
        try:
            from shared.core.video_vector_dedup import record_processed_video_vector

            record_processed_video_vector(
                computed_video_sig,
                video_url=vid_url,
                title=str(ai_result.get("title_tiktok") or caption or ""),
                channel_id=target_tid,
            )
        except Exception as rec_vid_err:
            ctx.logger.warning(f"   ⚠️ Không lưu được Video Vector: {rec_vid_err}")

    try:
        from shared.core.production_ledger import record_production_item

        record_production_item(
            channel_id=target_tid,
            source_type="tiktok",
            source_name=str(src_url or ""),
            source_url=str(vid_url or ""),
            title_tiktok=str(ai_result.get("title_tiktok") or row_data.get("title_text") or ""),
            hook=str(ai_result.get("hook") or ""),
            script_voice=str(ai_result.get("script_voice") or ""),
            story_type=str(ai_result.get("story_type") or ""),
            hook_type=str(ai_result.get("hook_type") or ""),
            tone=str(ai_result.get("tone") or ""),
            music_mood=str(ai_result.get("music_mood") or ""),
            edit_mode="full_ai_voiceover",
            have_frame=bool(
                have_frame_opencv
                if have_frame_opencv is not None
                else (have_frame_ai if have_frame_ai is not None else ai_result.get("have_frame", False))
            ),
            have_frame_ai=(
                bool(have_frame_ai)
                if have_frame_ai is not None
                else bool(ai_result.get("have_frame", False))
            ),
            have_frame_opencv=have_frame_opencv,
            frame_intervals=frame_intervals,
            content_id=resolved_content_id,
            publish_status="uploaded",
            duration_sec=float(getattr(qa_result, "duration", 0.0) or 0.0),
            drive_link=str(drv_link or ""),
            sheet_row=row_data.get("row"),
            experiment_id=str(ai_result.get("experiment_id") or ""),
            experiment_variant=str(ai_result.get("experiment_variant") or ""),
            beats_count=len(ai_result.get("beats") or []) if isinstance(ai_result.get("beats"), list) else 0,
            editorial_rubric_score=(
                (ai_result.get("editorial_rubric") or {}).get("total_score")
                if isinstance(ai_result.get("editorial_rubric"), dict)
                else None
            ),
        )
    except Exception:
        pass

    try:
        try:
            from services.tool_tk_webhook import notify_new_video
        except ImportError:
            from shared.services.tool_tk_webhook import notify_new_video
        if notify_new_video(
            channel_id=target_tid,
            row_index=row_data["row"],
            title=row_data["title_text"],
            drive_link=drv_link,
        ):
            ctx.logger.info(f"   📮 Đã gửi tool_tk đăng ngay (kênh {target_tid}).")
    except Exception as tooltk_err:
        ctx.logger.warning(f"⚠️ ToolTK webhook bỏ qua: {tooltk_err}")

    ctx.remove_pending_result(vid_url, row_data["row"])
    if preserved_path and os.path.exists(preserved_path):
        os.remove(preserved_path)

    mark_candidate_handled(candidate)
    pending_counts = state["pending_video_index_increments"]
    pending_counts[src_url] = int(pending_counts.get(src_url, 0)) + 1
    ctx.save_state(state)
    if os.path.exists(final_path):
        os.remove(final_path)

    try:
        TeleReporter.log_success_video(target_tid, src_url)
    except Exception as exc:
        ctx.logger.error(f"   ⚠️ Lỗi ghi nháp Telegram: {exc}")


def update_channel_checkpoint(
    ctx,
    *,
    tiktok_id: str,
    src_url: str,
    channel: dict,
    new_videos_batch: list[dict],
    state: dict,
) -> None:
    """Update Supabase channel tracking checkpoint when the current batch is fully handled."""
    batch_title_keys = [item.get("title_key", "") for item in new_videos_batch]
    batch_fully_handled = batch_title_keys and all(
        item_key in state["crawled_video_titles"] for item_key in batch_title_keys
    )
    if batch_fully_handled:
        safe_checkpoint = new_videos_batch[0]["url"]
        try:
            pending_counts = state["pending_video_index_increments"]
            pending_increment = int(pending_counts.get(src_url, 0))
            new_index = channel.get("video_index", 0) + pending_increment
            checkpoint_updated = SupabaseAPI.update_channel_tracking(
                tiktok_id,
                src_url,
                safe_checkpoint,
                new_index,
            )
            if not checkpoint_updated:
                raise RuntimeError("Không tìm thấy channel để cập nhật checkpoint")
            ctx.logger.info(f"   ☁️ Batch tiêu đề đã xử lý xong; giữ mốc tương thích: {safe_checkpoint}")
            pending_counts.pop(src_url, None)
            ctx.save_state(state)
        except Exception as exc:
            ctx.logger.error(f"   ⚠️ Lỗi cập nhật checkpoint Supabase: {exc}")
    elif batch_title_keys:
        ctx.logger.info("   📥 Còn tiêu đề chưa xử lý; chưa cập nhật mốc tương thích.")
