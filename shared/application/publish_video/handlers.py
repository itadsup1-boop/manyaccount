"""Command handler coordinating PublishingService and ProductionJobService state transitions."""

from __future__ import annotations

from typing import Any

from shared.application.publish_video.commands import PublishRenderedVideoCommand
from shared.core.editorial.domestic_scope import evaluate_final_publish_scope
from shared.core.production.job_service import ProductionJobService
from shared.core.publishing.service import PublishingService


class PublishVideoHandlers:
    def __init__(
        self,
        *,
        publishing_service: PublishingService,
        job_service: ProductionJobService | None = None,
    ) -> None:
        self.publishing_service = publishing_service
        self.job_service = job_service
        self._published_content_ids: dict[str, dict[str, Any]] = {}

    def handle_publish_rendered_video(self, cmd: PublishRenderedVideoCommand) -> dict[str, Any]:
        # A04: Enforce explicit QA decision gate before uploading to Drive/Sheet
        from shared.core.video.video_qa import upload_verdict

        qa_dec = upload_verdict(cmd.qa_result, cmd.qa_decision)
        if qa_dec in {"REVIEW", "REJECT"}:
            reason = str(
                (cmd.qa_result or {}).get("decision_reason", "")
                if isinstance(cmd.qa_result, dict)
                else ""
            ) or f"qa_blocked:{qa_dec}"
            if self.job_service and cmd.job_id:
                self.job_service.transition_status(
                    cmd.job_id,
                    "qa_review" if qa_dec == "REVIEW" else "qa_failed",
                    event=f"qa_gate_{qa_dec.lower()}",
                    reason=reason,
                    strict=False,
                    jobs_dir=cmd.jobs_dir,
                )
            return {
                "status": "qa_review" if qa_dec == "REVIEW" else "qa_rejected",
                "qa_decision": qa_dec,
                "reason": reason,
                "drive_link": "",
                "uploaded": False,
            }

        # P0 Mandatory Scope Gate: final check across title, hook, script, audio transcript, OCR, subtitle, description
        meta = dict(cmd.metadata or {})
        scope_dec = evaluate_final_publish_scope(
            ai_result=cmd.ai_result,
            title=str(meta.get("title") or ""),
            description=str(meta.get("description") or ""),
            caption=str(meta.get("caption") or ""),
            transcript=str(meta.get("transcript") or meta.get("whisper_transcript") or ""),
            ocr_text=str(meta.get("ocr_text") or ""),
            subtitle_text=str(meta.get("subtitle_text") or ""),
            subtitle_ass_path=str(meta.get("subtitle_ass_path") or ""),
            video_path=str(cmd.local_video_path or ""),
            url=str(cmd.source_url or ""),
            source_type=str(meta.get("source_type") or ""),
            is_community_source=bool(meta.get("is_community_source", False)),
            verified_story=bool(meta.get("verified_story", False)),
            probe_video_ocr=True,
        )
        if not scope_dec.passed:
            scope_status = "scope_review" if scope_dec.decision == "REVIEW" else "scope_rejected"
            if self.job_service and cmd.job_id:
                self.job_service.transition_status(
                    cmd.job_id,
                    scope_status,
                    event=f"domestic_scope_{scope_dec.decision.lower()}",
                    reason=scope_dec.reason,
                    strict=False,
                    jobs_dir=cmd.jobs_dir,
                )
            return {
                "status": scope_status,
                "scope_decision": scope_dec.to_dict(),
                "reason": scope_dec.reason,
                "drive_link": "",
                "uploaded": False,
            }

        # A04/A01: Idempotency guard against duplicate uploads of the same content_id
        cid = str(cmd.content_id or "").strip()
        if cid and cid in self._published_content_ids:
            cached = dict(self._published_content_ids[cid])
            cached["duplicate_prevented"] = True
            return cached

        result = self.publishing_service.publish_rendered_video(
            local_video_path=cmd.local_video_path,
            ai_result=cmd.ai_result,
            source_url=cmd.source_url,
            channel_id=cmd.channel_id,
            sheet_url=cmd.sheet_url,
            drive_folder_id=cmd.drive_folder_id,
            source_name=cmd.source_name,
        )
        if cid and result.get("drive_link"):
            self._published_content_ids[cid] = dict(result)
        if self.job_service and cmd.job_id and result.get("drive_link"):
            self.job_service.transition_status(
                cmd.job_id,
                "uploaded",
                event="drive_and_sheet_uploaded",
                reason=str(result.get("drive_link") or ""),
                strict=False,
                jobs_dir=cmd.jobs_dir,
            )
        return result
