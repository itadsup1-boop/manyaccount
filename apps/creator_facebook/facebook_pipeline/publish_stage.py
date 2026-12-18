"""Stage 5-6 (Publish): Group review staging, Drive upload, Sheet persistence, vectors & cleanup."""

from __future__ import annotations

import os
import shutil
from datetime import datetime

from apps.creator_facebook.facebook_pipeline.config import (
    GDRIVE_FOLDER_ID,
    append_fb_quality_log,
    get_source_target_channel,
    read_env,
)
from apps.creator_facebook.facebook_pipeline.group_review import stage_group_review
from apps.creator_facebook.facebook_pipeline.source_config import SOURCE_TYPE_GROUP
from apps.creator_facebook.fb_sheet_api import (
    save_fb_to_sheet,
    update_fb_drive_link,
    update_fb_finished_time,
    update_fb_status,
    update_fb_status_m,
)
from shared.core.pipeline_state import PipelineStageError
from shared.core.story_dedup import record_processed_story
from shared.core.video_vector_dedup import record_processed_video_vector
from shared.services.supabase_api import supabase


def _record_vectors_and_ledger(
    *,
    source: dict,
    video: dict,
    dl: dict,
    ai_result: dict,
    caption: str,
    target_tiktok_id: str,
    computed_video_sig,
    hook_then_original: bool,
    edit_mode: str,
    have_frame: bool,
    detected_competitor_frame: bool,
    qa_result,
    drive_link: str = "",
    sheet_row=None,
    override_source_type: str | None = None,
) -> None:
    try:
        saved_title = (
            f"{ai_result.get('title_tiktok') or ''} | {ai_result.get('hook') or ''}"
        ).strip(" |")
        saved_body = (
            f"{ai_result.get('script_voice') or ''} {ai_result.get('main_idea') or ''} {caption}"
        ).strip()
        if saved_title or saved_body:
            record_processed_story(
                title=saved_title,
                body=saved_body,
                url=str(video.get("url") or ""),
                channel_id=target_tiktok_id,
            )
        if computed_video_sig or dl.get("path"):
            record_processed_video_vector(
                computed_video_sig or dl["path"],
                video_url=str(video.get("url") or ""),
                channel_id=target_tiktok_id,
                title=saved_title,
            )
        from shared.core.production_ledger import record_production_item

        raw_st = str(source.get("source_type") or "").strip().lower()
        source_type_val = override_source_type or (
            "telegram"
            if source.get("is_telegram_bot")
            else (
                "youtube"
                if raw_st == "youtube"
                else (
                    "vnego"
                    if raw_st == "vnego"
                    else (
                        "facebook_group"
                        if source.get("source_type") == SOURCE_TYPE_GROUP
                        else "facebook_page"
                    )
                )
            )
        )
        record_production_item(
            channel_id=target_tiktok_id,
            source_type=source_type_val,
            source_name=str(source.get("source_name") or ""),
            source_url=str(video.get("url") or ""),
            title_tiktok=str(ai_result.get("title_tiktok") or ""),
            hook=str(ai_result.get("hook") or ""),
            script_voice=str(ai_result.get("script_voice") or ""),
            story_type=str(ai_result.get("story_type") or ""),
            hook_type=str(ai_result.get("hook_type") or ""),
            tone=str(ai_result.get("tone") or ""),
            music_mood=str(ai_result.get("music_mood") or ""),
            edit_mode="hook_then_original" if hook_then_original else str(edit_mode or ""),
            have_frame=bool(have_frame or detected_competitor_frame),
            duration_sec=float(getattr(qa_result, "duration", 0.0) or 0.0),
            drive_link=str(drive_link or ""),
            sheet_row=sheet_row,
            experiment_id=str(ai_result.get("experiment_id") or ""),
            experiment_variant=str(ai_result.get("experiment_variant") or ""),
        )
    except Exception as vec_err:
        print(f"      ⚠️ Không lưu được Vector chống trùng: {vec_err}")


def publish_or_stage_fb_video(
    *,
    lifecycle,
    source: dict,
    video: dict,
    dl: dict,
    ai_result: dict,
    final_path: str,
    work_dir: str,
    job_id: str,
    qa_result,
    quality_score: int,
    caption: str,
    target_tiktok_id: str,
    computed_video_sig,
    hook_then_original: bool,
    edit_mode: str,
    have_frame: bool,
    detected_competitor_frame: bool,
    record_id: str | None,
    finalize_video_record_fn,
    on_success=None,
):
    """Either stage Group video for manual review, or upload directly to Drive + Google Sheet."""
    require_group_review = str(
        os.environ.get("FACEBOOK_GROUP_REQUIRE_REVIEW", "false")
    ).strip().lower() in {"1", "true", "yes", "on"}

    if source.get("source_type") == SOURCE_TYPE_GROUP and require_group_review:
        review_id = stage_group_review(
            supabase, source, video, dl, ai_result, final_path, record_id=record_id
        )
        append_fb_quality_log(
            "facebook_group",
            source.get("source_name", ""),
            quality_score,
            "pending_review",
            stage="pending_review",
            item_id=video.get("url", ""),
            review_id=review_id,
            qa=qa_result.to_dict(),
        )
        print(f"      🕵️ [Group] Đã đưa vào hàng chờ duyệt: {review_id}")
        print("      ⛔ [Group] Chờ duyệt trên Web Hub trước khi đẩy lên Google Drive/Google Sheet.")
        _record_vectors_and_ledger(
            source=source,
            video=video,
            dl=dl,
            ai_result=ai_result,
            caption=caption,
            target_tiktok_id=target_tiktok_id,
            computed_video_sig=computed_video_sig,
            hook_then_original=hook_then_original,
            edit_mode=edit_mode,
            have_frame=have_frame,
            detected_competitor_frame=detected_competitor_frame,
            qa_result=qa_result,
            override_source_type="facebook_group",
        )
        try:
            if os.path.exists(work_dir):
                shutil.rmtree(work_dir)
            if (
                not video.get("_caller_owns_download")
                and dl.get("path")
                and os.path.exists(dl["path"])
            ):
                os.remove(dl["path"])
            print("      ✅ Đã dọn file nguồn/tạm; giữ lại 1 MP4 chờ duyệt.")
        except Exception as cleanup_error:
            print(f"      ⚠️ Dọn file tạm chưa hết: {cleanup_error}")
        return "pending_review"

    src_kind_label = "Group" if source.get("source_type") == SOURCE_TYPE_GROUP else "Page/Fanpage"
    print(
        f"      🚀 [{src_kind_label}] Không cần duyệt → Đang upload thẳng lên Google Drive & Google Sheet để chờ đăng..."
    )
    from shared.modules.upload_drive import upload_video_to_drive

    try:
        drive_link = upload_video_to_drive(final_path, GDRIVE_FOLDER_ID)
    except Exception as error:
        raise PipelineStageError("uploaded", "UPLOAD_FAILED", f"Lỗi upload Drive: {error}") from error
    if not drive_link:
        raise PipelineStageError(
            "uploaded", "UPLOAD_FAILED", "Upload video lên Google Drive thất bại hoặc link trống."
        )
    lifecycle.advance("uploaded")
    append_fb_quality_log(
        "facebook",
        source.get("source_name", ""),
        quality_score,
        "uploaded",
        stage="uploaded",
        item_id=video.get("url", ""),
        qa=qa_result.to_dict(),
    )

    print("      📊 [6/6] Lưu kết quả lên Google Sheet & Database...")
    target_channel = get_source_target_channel(source)
    # Gộp chung tất cả nguồn (Facebook, VNE-GO, YouTube Shorts, Telegram Bot) và tất cả kênh vào duy nhất tab 'tổng'
    write_to_tong = True

    if write_to_tong:
        from shared.services.sheet_api import save_to_sheet, update_final_result

        sheet_url_tong = read_env(
            "GOOGLE_SHEET_URL",
            read_env(
                "SHEET_URL",
                "https://script.google.com/macros/s/AKfycbyW2cMY-3kh2qUMWwc2Tta8BrqrZY1mZLhDyQ1i8G94J9QX7LCr7LY2Brri54PVWmcC/exec",
            ),
        )
        sheet_result = save_to_sheet(
            script_url=sheet_url_tong,
            link=video["url"],
            title=ai_result.get("hook", "") or ai_result.get("title_tiktok", ""),
            script=ai_result.get("script_voice", ""),
            combined_hints=ai_result.get("hook", ""),
            original_video=video.get("video_id", "") or source.get("source_name", ""),
            title_tiktok=ai_result.get("title_tiktok", ""),
            tiktok_id=target_channel,
            file_path=drive_link,
        )
        sheet_row = sheet_result.get("row") if isinstance(sheet_result, dict) else None
        if sheet_row:
            update_final_result(sheet_url_tong, sheet_row, drive_link)
            print(f"      ✅ Đã ghi Sheet 'tổng' dòng {sheet_row} (kênh {target_channel})")
            if source.get("is_telegram_bot"):
                update_fb_status_m(sheet_row, "đăng ngay lập tức", sheet_name="tổng")
                try:
                    from shared.services.tool_tk_webhook import notify_new_video

                    if notify_new_video(
                        channel_id=target_channel,
                        row_index=sheet_row,
                        title=ai_result.get("title_tiktok", ""),
                        drive_link=drive_link,
                    ):
                        print(f"      📮 Đã gửi tool_tk đăng ngay (kênh {target_channel}).")
                except Exception as tooltk_err:
                    print(f"      ⚠️ ToolTK webhook bỏ qua: {tooltk_err}")
            else:
                print(
                    f"      ✅ [{src_kind_label}] Đã ghi thẳng lên Sheet 'tổng' dòng {sheet_row} "
                    f"(kênh {target_channel} — chờ Tool TikTok đến lịch tự đăng)."
                )
    else:
        sheet_result = save_fb_to_sheet(
            ai_result=ai_result,
            video_url=video["url"],
            source_name=source.get("source_name", ""),
            id_tiktok=target_channel,
        )
        sheet_row = sheet_result.get("row") if sheet_result else None
        if sheet_row:
            update_fb_status(sheet_row, "uploaded")
            update_fb_drive_link(sheet_row, drive_link)
            update_fb_finished_time(sheet_row, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            if source.get("is_telegram_bot"):
                update_fb_status_m(sheet_row, "đăng ngay lập tức")
                print(f"      ✅ Đã đẩy link Drive vào Sheet 'facebook' dòng {sheet_row} (Telegram: đăng ngay)")
                try:
                    from shared.services.tool_tk_webhook import notify_new_video

                    if notify_new_video(
                        channel_id=target_channel,
                        row_index=sheet_row,
                        title=ai_result.get("title_tiktok", ""),
                        drive_link=drive_link,
                    ):
                        print(f"      📮 Đã gửi tool_tk đăng ngay (kênh {target_channel}).")
                except Exception as tooltk_err:
                    print(f"      ⚠️ ToolTK webhook bỏ qua: {tooltk_err}")
            else:
                print(
                    f"      ✅ [{src_kind_label}] Đã ghi thẳng lên Sheet 'facebook' dòng {sheet_row} "
                    f"(kênh {target_channel}, trạng thái 'uploaded' — chờ Tool TikTok đến lịch tự đăng)."
                )

    if record_id:
        finalize_video_record_fn(
            source, record_id, dl, ai_result, final_path, drive_link=drive_link, sheet_row=sheet_row
        )
        print(f"      ✅ Đã cập nhật record Supabase ID: {record_id}")

    _record_vectors_and_ledger(
        source=source,
        video=video,
        dl=dl,
        ai_result=ai_result,
        caption=caption,
        target_tiktok_id=target_tiktok_id,
        computed_video_sig=computed_video_sig,
        hook_then_original=hook_then_original,
        edit_mode=edit_mode,
        have_frame=have_frame,
        detected_competitor_frame=detected_competitor_frame,
        qa_result=qa_result,
        drive_link=drive_link,
        sheet_row=sheet_row,
    )

    print("      🎉 XONG!")
    print(f"      📁 Video: {final_path}")
    print(f"      🔗 Link Drive: {drive_link}")

    if on_success:
        try:
            on_success(drive_link, final_path, sheet_row)
        except Exception as exc:
            print(f"      ⚠️ Lỗi callback on_success: {exc}")

    print("      🧹 Đang dọn dẹp bộ nhớ tạm...")
    try:
        if os.path.exists(work_dir):
            shutil.rmtree(work_dir)
        if (
            not video.get("_caller_owns_download")
            and dl
            and dl.get("path")
            and os.path.exists(dl["path"])
        ):
            os.remove(dl["path"])
        print(f"      ✅ Đã giải phóng bộ nhớ cho job {job_id}")
    except Exception as exc:
        print(f"      ⚠️ Lỗi khi dọn dẹp: {exc}")

    return True
