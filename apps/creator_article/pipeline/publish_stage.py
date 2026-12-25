"""Stage 4 (Publish): Drive upload, Google Sheet persistence, dedup & ledger recording."""

from __future__ import annotations

from apps.creator_article.article_sheet_api import (
    save_article_to_sheet,
    update_article_drive_link,
)
from apps.creator_article.pipeline.config import (
    ENV,
    append_article_quality_log,
    trace_pipeline_step,
)
from apps.creator_article.pipeline.processed_store import normalize_article_url
from shared.core.pipeline_state import PipelineStageError
from shared.core.story_dedup import record_processed_story


def upload_and_publish_article(
    *,
    lifecycle,
    id_tiktok: str,
    article_url: str,
    article_data: dict,
    art_title: str,
    art_content: str,
    ai_result: dict,
    output_video_path: str,
    qa_result,
    quality_score: int,
    source_metadata: dict,
    mark_processed_fn,
    on_success=None,
    decision_id: str = "",
    prod_job_id: str = "",
) -> bool:
    """Upload final MP4 to Drive, write Google Sheet row + link, record dedup & ledger."""
    from shared.core.video.video_qa import upload_verdict
    verdict = upload_verdict(qa_result)
    if verdict != "PASS":
        raise PipelineStageError("qa_passed", f"VIDEO_QA_{verdict}", "QA chưa đạt", retryable=False)

    # P0 Mandatory Domestic Life Scope Gate (Final Pre-Publish)
    from shared.core.editorial.domestic_scope import evaluate_final_publish_scope

    final_scope = evaluate_final_publish_scope(
        ai_result=ai_result,
        title=art_title,
        description=art_content,
        video_path=output_video_path,
        url=article_url,
        source_type="article",
    )
    if not final_scope.passed:
        trace_pipeline_step(
            id_tiktok,
            article_url,
            "domestic_scope_publish",
            "failed",
            normalize_url_fn=normalize_article_url,
            message=final_scope.reason,
            metadata={"scope_decision": final_scope.to_dict()},
        )
        raise PipelineStageError(
            "qa_passed",
            f"DOMESTIC_SCOPE_{final_scope.decision}",
            f"P0 Phạm vi đời sống ({final_scope.decision}) chặn tự động đăng bài báo: {final_scope.reason}",
            retryable=False,
        )

    trace_pipeline_step(
        id_tiktok, article_url, "upload", "started", normalize_url_fn=normalize_article_url
    )
    print(f"   [KÊNH {id_tiktok}] ☁️ Đang upload Google Drive...")
    try:
        from shared.modules.upload_drive import upload_video_to_drive

        gdrive_folder_id = ENV.get(
            "DRIVE_FOLDER_ID", ENV.get("GDRIVE_FOLDER_ID", "1VgkkbUJ82kxzWXJH8cfn7UFMMFBKQkzS")
        )
        drive_link = upload_video_to_drive(output_video_path, gdrive_folder_id)
    except Exception as error:
        raise PipelineStageError("uploaded", "UPLOAD_FAILED", f"Lỗi upload Drive: {error}") from error
    if not drive_link:
        raise PipelineStageError("uploaded", "UPLOAD_FAILED", "Google Drive trả về link rỗng.")

    lifecycle.advance("uploaded")
    trace_pipeline_step(
        id_tiktok, article_url, "upload", "completed",
        normalize_url_fn=normalize_article_url, metadata={"drive_link": drive_link},
    )
    append_article_quality_log(
        "article", id_tiktok, quality_score, "uploaded",
        stage="uploaded", item_id=article_url, qa=qa_result.to_dict(), **source_metadata,
    )
    print(f"   [KÊNH {id_tiktok}] ✅ Upload xong: {drive_link}")

    print(f"   [KÊNH {id_tiktok}] 📊 Ghi Sheet...")
    trace_pipeline_step(
        id_tiktok, article_url, "sheet", "started", normalize_url_fn=normalize_article_url
    )
    sheet_result = save_article_to_sheet(ai_result, article_url, id_tiktok)
    if not sheet_result or sheet_result.get("status") != "success":
        raise PipelineStageError(
            "uploaded", "SHEET_SAVE_FAILED", "Video đã lên Drive nhưng chưa ghi được Google Sheet."
        )
    trace_pipeline_step(
        id_tiktok, article_url, "sheet", "completed",
        normalize_url_fn=normalize_article_url,
        metadata={"row": sheet_result.get("row") if sheet_result else None},
    )
    sheet_row = sheet_result.get("row") if sheet_result else None
    if not sheet_row:
        raise PipelineStageError(
            "uploaded",
            "SHEET_ROW_MISSING",
            "Google Sheet báo thành công nhưng không trả về dòng dữ liệu.",
        )

    try:
        sheet_name = "tổng"
        link_saved = update_article_drive_link(sheet_row, drive_link, sheet_name)
    except Exception as error:
        raise PipelineStageError(
            "uploaded",
            "SHEET_DRIVE_LINK_FAILED",
            f"Chưa ghi được link Drive vào Google Sheet: {error}",
        ) from error
    if not link_saved:
        raise PipelineStageError(
            "uploaded", "SHEET_DRIVE_LINK_FAILED", "Google Sheet chưa xác nhận lưu link Drive."
        )

    try:
        mark_processed_fn(article_url)
        combined_title = (
            f"{art_title} | {ai_result.get('title_tiktok') or ''} | {ai_result.get('hook') or ''}"
        ).strip(" |")
        combined_body = f"{ai_result.get('script_voice') or ''}\n{art_content}".strip()
        record_processed_story(
            title=combined_title,
            body=combined_body,
            url=normalize_article_url(article_url),
            channel_id=id_tiktok,
        )
        from shared.core.production_ledger import record_production_item

        ledger_entry = record_production_item(
            channel_id=id_tiktok,
            source_type="article",
            source_name=str(article_data.get("source_name") or article_data.get("source") or ""),
            source_url=normalize_article_url(article_url),
            title_tiktok=str(ai_result.get("title_tiktok") or art_title or ""),
            hook=str(ai_result.get("hook") or ""),
            script_voice=str(ai_result.get("script_voice") or ""),
            story_type=str(ai_result.get("story_type") or ""),
            hook_type=str(ai_result.get("hook_type") or ""),
            tone=str(ai_result.get("tone") or ""),
            music_mood=str(ai_result.get("music_mood") or ""),
            edit_mode="article_news",
            have_frame=True,
            duration_sec=float(getattr(qa_result, "duration", 0.0) or 0.0),
            drive_link=str(drive_link or ""),
            sheet_row=sheet_row,
            experiment_id=str(ai_result.get("experiment_id") or ""),
            experiment_variant=str(ai_result.get("experiment_variant") or ""),
            decision_id=str(decision_id or ""),
            production_job_id=str(prod_job_id or ""),
            beats_count=len(ai_result.get("beats") or []) if isinstance(ai_result.get("beats"), list) else 0,
            editorial_rubric_score=(
                (ai_result.get("editorial_rubric") or {}).get("total_score")
                if isinstance(ai_result.get("editorial_rubric"), dict)
                else None
            ),
        )
        from shared.core.runtime.decision_log import VideoDecisionLogStore

        VideoDecisionLogStore().record_decision(
            channel_id=id_tiktok,
            decision_id=str(decision_id or ""),
            content_id=str(ledger_entry.get("content_id") or ""),
            production_job_id=str(prod_job_id or ""),
            visual_assets_used={
                "drive_link": str(drive_link or ""),
                "sheet_row": sheet_row,
                "output_video_path": str(output_video_path or ""),
                "duration_sec": float(getattr(qa_result, "duration", 0.0) or 0.0),
            },
            timeline_event={
                "stage": "published_to_drive_and_sheet",
                "status": "completed",
                "summary": f"Đã upload Drive & ghi Sheet dòng #{sheet_row}.",
            },
        )
    except Exception as marker_error:
        print(f"   [KÊNH {id_tiktok}] ⚠️ Không lưu được link đã xử lý: {marker_error}")

    if on_success:
        try:
            on_success(drive_link, output_video_path, sheet_row)
        except Exception as callback_error:
            print(f"   [KÊNH {id_tiktok}] ⚠️ Gửi thông báo thành công thất bại: {callback_error}")

    if prod_job_id:
        try:
            from shared.database.maintenance import cleanup_production_job_media

            cleaned = cleanup_production_job_media(prod_job_id)
            if cleaned.get("freed_mb", 0) > 0:
                print(
                    f"   [KÊNH {id_tiktok}] 🧹 Đã dọn {cleaned['freed_mb']:.1f} MB media "
                    f"của {prod_job_id} sau khi upload Drive xong (giữ lại JSON lịch sử)."
                )
        except Exception as clean_error:
            print(f"   [KÊNH {id_tiktok}] ⚠️ Không dọn được media {prod_job_id}: {clean_error}")

    trace_pipeline_step(
        id_tiktok, article_url, "done", "completed", normalize_url_fn=normalize_article_url
    )
    return True
