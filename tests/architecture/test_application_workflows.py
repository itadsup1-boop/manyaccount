"""Unit tests for Application Workflows + Ports/Adapters wiring (100% offline with fake ports)."""

from __future__ import annotations

import tempfile
import unittest
from typing import Any

from shared.adapters.storage.production_job_repo import FileSystemProductionJobRepository
from shared.application.article_to_video import (
    ApproveJobCommand,
    ArticleToVideoWorkflow,
    RenderFinalVideoCommand,
    RenderPreviewCommand,
)
from shared.application.learning_cycle import (
    LearningCycleWorkflow,
    RunHarvestCommand,
    can_promote_to_production_prompt,
    is_experiment_sample_sufficient,
)
from shared.application.publish_video import (
    PublishRenderedVideoCommand,
    PublishVideoWorkflow,
)
from shared.application.social_to_video import (
    RouteSocialVideoCommand,
    SocialToVideoWorkflow,
)
from shared.core.production.job_service import ProductionJobService
from shared.core.production.state_machine import PipelineStageError, PipelineStateMachine
from shared.ports.notifier import NotifierPort
from shared.ports.publisher import DriveUploadPort, SheetPublisherPort
from shared.ports.renderer import PreviewRendererPort, VideoRendererPort


class _FakeRenderer:
    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.fail_with = fail_with
        self.calls: list[tuple[str, str]] = []

    def render_preview(
        self, job_id: str, *, jobs_dir: str | None = None, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.calls.append(("preview", job_id))
        return {"ok": True, "output_path": f"{job_id}/preview.mp4"}

    def render_final(
        self, job_id: str, *, jobs_dir: str | None = None, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.calls.append(("final", job_id))
        if self.fail_with is not None:
            raise self.fail_with
        return {"ok": True, "output_path": f"{job_id}/final.mp4"}


class _FakeDrive:
    def upload_video(
        self, local_path: str, *, folder_id: str | None = None, channel_id: str = ""
    ) -> str | None:
        return f"https://drive.google.com/file/d/fake_{channel_id}"


class _FakeSheet:
    def __init__(self) -> None:
        self.saved: list[dict[str, Any]] = []
        self.updated: list[dict[str, Any]] = []

    def save_script_row(
        self,
        *,
        ai_result: dict[str, Any],
        source_url: str,
        channel_id: str,
        sheet_name: str = "tổng",
        sheet_url: str = "",
        source_name: str = "",
    ) -> dict[str, Any] | None:
        self.saved.append({"channel_id": channel_id, "sheet_name": sheet_name})
        return {"status": "success", "row": 42}

    def update_drive_link(
        self,
        *,
        row: int,
        drive_link: str,
        sheet_name: str = "tổng",
        sheet_url: str = "",
    ) -> bool:
        self.updated.append({"row": row, "drive_link": drive_link, "sheet_name": sheet_name})
        return True

    def update_status(self, *, row: int, status: str, sheet_name: str = "tổng") -> bool:
        return True


class _FakeNotifier:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send_message(
        self,
        text: str,
        *,
        channel_id: str = "",
        level: str = "info",
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        self.messages.append(text)
        return True


class TestApplicationWorkflows(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.jobs_dir = self.tmp_dir.name
        self.repo = FileSystemProductionJobRepository(base_dir=self.jobs_dir)
        self.job_service = ProductionJobService(self.repo, PipelineStateMachine())

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_fake_adapters_satisfy_runtime_protocols(self) -> None:
        renderer = _FakeRenderer()
        self.assertIsInstance(renderer, PreviewRendererPort)
        self.assertIsInstance(renderer, VideoRendererPort)
        self.assertIsInstance(_FakeDrive(), DriveUploadPort)
        self.assertIsInstance(_FakeSheet(), SheetPublisherPort)
        self.assertIsInstance(_FakeNotifier(), NotifierPort)

    def test_article_to_video_workflow_approve_preview_final_and_media_block(self) -> None:
        job_id, _ = self.job_service.create_or_get_job(
            {"hook": "Tin ứng dụng"},
            channel_id="Adsupnews",
            status="needs_review",
        )
        renderer = _FakeRenderer()
        wf = ArticleToVideoWorkflow(
            job_service=self.job_service,
            preview_renderer=renderer,
            video_renderer=renderer,
        )

        approved = wf.approve_job(ApproveJobCommand(job_id=job_id, actor="giang"))
        self.assertEqual(approved["status"], "imported")
        self.assertTrue(approved["operator_approved"])

        wf.render_preview(RenderPreviewCommand(job_id=job_id))
        self.assertEqual(self.repo.load_job(job_id)["status"], "preview_ready")

        wf.render_final(RenderFinalVideoCommand(job_id=job_id))
        self.assertEqual(self.repo.load_job(job_id)["status"], "final_ready")

        # Test MEDIA_REQUIRED error cleanly transitions job to media_required
        blocking_wf = ArticleToVideoWorkflow(
            job_service=self.job_service,
            video_renderer=_FakeRenderer(fail_with=RuntimeError("MEDIA_REQUIRED: beat 2 missing")),
        )
        with self.assertRaises(PipelineStageError) as ctx:
            blocking_wf.render_final(RenderFinalVideoCommand(job_id=job_id))
        self.assertEqual(ctx.exception.error_code, "MEDIA_REQUIRED")
        self.assertEqual(self.repo.load_job(job_id)["status"], "media_required")

    def test_publish_video_workflow_updates_drive_sheet_notifier_and_job_state(self) -> None:
        job_id, _ = self.job_service.create_or_get_job(
            {"hook": "Tin publish"},
            channel_id="Adsupnews",
            status="final_ready",
        )
        sheet = _FakeSheet()
        notifier = _FakeNotifier()
        wf = PublishVideoWorkflow(
            drive_uploader=_FakeDrive(),
            sheet_publisher=sheet,
            notifier=notifier,
            job_service=self.job_service,
        )
        from unittest.mock import patch
        scan = patch("shared.core.editorial.domestic_scope.extract_onscreen_text_from_video",
                     return_value=("", False))
        scan.start()
        self.addCleanup(scan.stop)
        res = wf.publish_rendered_video(
            PublishRenderedVideoCommand(
                local_video_path="/tmp/fake.mp4",
                ai_result={"hook": "Giá rau ở chợ Hà Nội", "script_voice": "Bữa cơm gia đình"},
                qa_decision="PASS",
                qa_result={"final_decision": "PASS", "passed": True},
                source_url="https://vnexpress.net/demo",
                channel_id="Adsupnews",
                job_id=job_id,
            )
        )
        self.assertEqual(res["sheet_name"], "tổng")
        self.assertEqual(res["row"], 42)
        self.assertTrue(res["sheet_updated"])
        self.assertEqual(len(notifier.messages), 1)
        self.assertEqual(self.repo.load_job(job_id)["status"], "uploaded")

    def test_learning_cycle_policies_enforce_p0_and_p2_invariants(self) -> None:
        self.assertFalse(can_promote_to_production_prompt({"status": "proposed"}))
        self.assertFalse(can_promote_to_production_prompt({"status": "testing"}))
        self.assertTrue(can_promote_to_production_prompt({"status": "validated"}))
        self.assertTrue(can_promote_to_production_prompt({"status": "approved"}))
        self.assertFalse(is_experiment_sample_sufficient(29, 30))
        self.assertTrue(is_experiment_sample_sufficient(30, 30))

        wf = LearningCycleWorkflow()
        with self.assertRaises(ValueError):
            wf.run_harvest(RunHarvestCommand(auto_approve=True))

    def test_social_to_video_workflow_routes_cleanly(self) -> None:
        wf = SocialToVideoWorkflow()
        dec = wf.route_video(
            RouteSocialVideoCommand(
                source_kind="vnego",
                title_or_caption="Tuyển Việt Nam ghi bàn thắng quyết định ở trận chung kết AFF Cup",
                category="Thể thao",
                use_ai=False,
            )
        )
        self.assertEqual(dec["channel_id"], "adsup_sport")
        self.assertFalse(dec["should_skip"])


if __name__ == "__main__":
    unittest.main()
