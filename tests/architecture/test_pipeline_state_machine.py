"""Unit tests for the unified PipelineStateMachine and ProductionJobService."""

from __future__ import annotations

import tempfile
import unittest

from adsup_central_hub.backend.services import production_jobs
from shared.adapters.storage.production_job_repo import FileSystemProductionJobRepository
from shared.contracts.events import PipelineTransitionEvent
from shared.core.production.job_service import ProductionJobService
from shared.core.production.state_machine import (
    InvalidStateTransitionError,
    PipelineLifecycle,
    PipelineStageError,
    PipelineStateMachine,
)
from shared.core.runtime.pipeline_state import PipelineLifecycle as LegacyPipelineLifecycle


class TestPipelineStateMachine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.jobs_dir = self.tmp_dir.name

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_legacy_pipeline_state_shim_is_exact_same_class(self) -> None:
        self.assertIs(LegacyPipelineLifecycle, PipelineLifecycle)

    def test_strict_state_machine_allows_happy_path_and_blocks_illegal_media_bypass(self) -> None:
        events: list[PipelineTransitionEvent] = []
        sm = PipelineStateMachine(event_sink=events.append)

        # Valid transitions
        rec1 = sm.transition("imported", "media_required", job_id="prod_123456789abc", reason="missing_photo")
        self.assertEqual(rec1.from_state, "imported")
        self.assertEqual(rec1.to_state, "media_required")

        # P4 #21 invariant: media_required MUST NOT jump directly to preview_ready or final_ready
        with self.assertRaises(InvalidStateTransitionError):
            sm.transition("media_required", "final_ready", job_id="prod_123456789abc", strict=True)
        with self.assertRaises(InvalidStateTransitionError):
            sm.transition("media_required", "preview_ready", job_id="prod_123456789abc", strict=True)
        with self.assertRaises(InvalidStateTransitionError):
            sm.transition("media_required", "published", job_id="prod_123456789abc", strict=True)

        # Recovering media -> assets_ready -> preview_ready -> final_ready -> published -> measured
        sm.transition("media_required", "assets_ready", job_id="prod_123456789abc")
        sm.transition("assets_ready", "preview_ready", job_id="prod_123456789abc")
        sm.transition("preview_ready", "final_ready", job_id="prod_123456789abc")
        sm.transition("final_ready", "published", job_id="prod_123456789abc")
        sm.transition("published", "measured", job_id="prod_123456789abc")
        self.assertEqual(len(events), 6)

    def test_persisted_job_records_state_history_and_operator_approval(self) -> None:
        repo = FileSystemProductionJobRepository(base_dir=self.jobs_dir)
        service = ProductionJobService(repo, PipelineStateMachine())
        job_id, created = service.create_or_get_job(
            {"hook": "Tin nóng kiểm thử FSM"},
            channel_id="Adsupnews",
            validation={"passed": False, "beat_count": 7},
            storyboard={"beats": []},
            status="needs_review",
        )
        self.assertTrue(created)

        approved = service.approve_job(job_id, actor="giang")
        self.assertIsNotNone(approved)
        self.assertEqual(approved["status"], "imported")
        self.assertTrue(approved["operator_approved"])

        updated = service.transition_status(
            job_id, "media_required", event="media_check_failed", error_code="MEDIA_REQUIRED"
        )
        self.assertEqual(updated["status"], "media_required")

        with self.assertRaises(InvalidStateTransitionError):
            service.transition_status(job_id, "final_ready", strict=True)

        updated = service.transition_status(job_id, "assets_ready", event="operator_uploaded_media")
        self.assertEqual(updated["status"], "assets_ready")
        history = service.get_history(job_id)
        self.assertEqual(
            [item["to_state"] for item in history],
            ["needs_review", "imported", "media_required", "assets_ready"],
        )

    def test_hub_production_jobs_shim_persists_state_history(self) -> None:
        job_id, created = production_jobs.save_job(
            {"hook": "Test shim compatibility"},
            channel_id="Adsupnews",
            status="imported",
            jobs_dir=self.jobs_dir,
        )
        self.assertTrue(created)
        meta = production_jobs.transition_job_status(
            job_id, "assets_ready", reason="all_assets_ok", jobs_dir=self.jobs_dir
        )
        self.assertEqual(meta["status"], "assets_ready")
        self.assertGreaterEqual(len(meta.get("state_history") or []), 2)

    def test_pipeline_lifecycle_non_retryable_error(self) -> None:
        lc = PipelineLifecycle("article", "https://vnexpress.net/test")
        lc.advance("scripted")
        lc.advance("validated")
        failure = lc.fail_from_exception(
            PipelineStageError("rendered", "MEDIA_REQUIRED", "Missing real photo")
        )
        self.assertFalse(failure.retryable)
        self.assertEqual(failure.error_code, "MEDIA_REQUIRED")
        event = lc.event(channel_id="Adsupnews")
        self.assertEqual(event["status"], "failed")
        self.assertEqual(event["channel_id"], "Adsupnews")


if __name__ == "__main__":
    unittest.main()
