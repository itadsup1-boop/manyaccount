from __future__ import annotations

import tempfile
import unittest
import uuid
from pathlib import Path

from apps.creator_facebook.facebook_pipeline.group_review import (
    APPROVED,
    PENDING_REVIEW,
    REJECTED,
    approve_group_review,
    list_group_reviews,
    reject_group_review,
    stage_group_review,
)
from apps.creator_facebook.facebook_pipeline.source_repository import (
    GROUP_VIDEOS_TABLE,
    claim_video_record,
)


class _MemoryResponse:
    def __init__(self, data):
        self.data = data


class _MemoryQuery:
    def __init__(self, client, table, operation="select", payload=None):
        self.client = client
        self.table = table
        self.operation = operation
        self.payload = payload
        self.filters = []
        self.in_filter = None

    def insert(self, payload):
        return _MemoryQuery(self.client, self.table, "insert", payload)

    def select(self, *_args):
        return self

    def update(self, payload):
        return _MemoryQuery(self.client, self.table, "update", payload)

    def delete(self):
        return _MemoryQuery(self.client, self.table, "delete")

    def eq(self, key, value):
        self.filters.append((key, value))
        return self

    def in_(self, key, values):
        self.in_filter = (key, set(values))
        return self

    def limit(self, *_args):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def _matches(self, row):
        if any(row.get(key) != value for key, value in self.filters):
            return False
        if self.in_filter:
            key, values = self.in_filter
            return row.get(key) in values
        return True

    def execute(self):
        rows = self.client.rows.setdefault(self.table, [])
        if self.operation == "insert":
            row = dict(self.payload)
            if not row.get("id"):
                row["id"] = str(uuid.uuid4())
            if self.table == GROUP_VIDEOS_TABLE:
                key = (row.get("source_id"), row.get("facebook_video_id"))
                if any(
                    (existing.get("source_id"), existing.get("facebook_video_id")) == key
                    for existing in rows
                ):
                    raise RuntimeError(
                        "duplicate key value violates unique constraint "
                        '"facebook_group_videos_source_video_unique" (code: 23505)'
                    )
            rows.append(row)
            return _MemoryResponse([dict(row)])
        if self.operation == "update":
            changed = []
            for row in rows:
                if self._matches(row):
                    row.update(self.payload)
                    changed.append(dict(row))
            return _MemoryResponse(changed)
        if self.operation == "delete":
            deleted = [dict(row) for row in rows if self._matches(row)]
            self.client.rows[self.table] = [
                row for row in rows if not self._matches(row)
            ]
            return _MemoryResponse(deleted)
        return _MemoryResponse([dict(row) for row in rows if self._matches(row)])


class _MemoryClient:
    def __init__(self):
        self.rows = {}

    def table(self, name):
        return _MemoryQuery(self, name)


class FacebookGroupReviewTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        ocr = patch("shared.core.editorial.domestic_scope.extract_onscreen_text_from_video",
                    return_value=("Bảo dưỡng xe máy tại Hà Nội", False))
        ocr.start()
        self.addCleanup(ocr.stop)

    def _stage(self, client, root):
        rendered = root / "rendered.mp4"
        rendered.write_bytes(b"fake mp4 data")
        review_id = stage_group_review(
            client,
            {"id": 7, "source_name": "Nhóm xe", "id_tiktok": "gbn.car.24h"},
            {
                "video_id": "12345",
                "url": "https://facebook.com/groups/1/posts/12345",
                "caption": "Video thử nghiệm",
            },
            {"hash": "abc", "size": 13},
            {"title_tiktok": "Tiêu đề", "hook": "Hook thử nghiệm"},
            str(rendered),
            qa_result={"passed": True, "final_decision": "PASS"},
            review_root=root / "queue",
        )
        return review_id, root / "queue" / review_id / "video.mp4"

    def test_legacy_review_without_qa_stays_pending(self):
        client = _MemoryClient()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            review_id, queued = self._stage(client, root)
            row = client.rows[GROUP_VIDEOS_TABLE][0]
            row["review_payload"].pop("qa_result")
            with self.assertRaisesRegex(ValueError, "QA"):
                approve_group_review(client, review_id, "folder", review_root=root / "queue",
                                     upload_fn=lambda *_: self.fail("Unexpected upload"))
            self.assertEqual(row["status"], PENDING_REVIEW)
            self.assertTrue(queued.is_file())

    def test_stage_keeps_one_video_and_does_not_upload(self):
        client = _MemoryClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_id, queued_video = self._stage(client, root)
            self.assertTrue(queued_video.is_file())
            row = client.rows["facebook_group_videos"][0]
            self.assertEqual(row["id"], review_id)
            self.assertEqual(row["status"], PENDING_REVIEW)
            self.assertEqual(row["review_payload"]["source_name"], "Nhóm xe")

    def test_approve_uploads_then_removes_local_video(self):
        client = _MemoryClient()
        updates = []
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_id, queued_video = self._stage(client, root)
            result = approve_group_review(
                client,
                review_id,
                "drive-folder",
                upload_fn=lambda path, folder: (
                    "https://drive.test/video" if Path(path).is_file() and folder else ""
                ),
                save_sheet_fn=lambda **_kwargs: {"status": "success", "row": 12},
                update_status_fn=lambda row, value: updates.append(("status", row, value)) or True,
                update_drive_fn=lambda row, value: updates.append(("drive", row, value)) or True,
                update_finished_fn=lambda row, value: updates.append(("time", row, value)) or True,
                review_root=root / "queue",
            )
            self.assertEqual(result["status"], APPROVED)
            self.assertFalse(queued_video.exists())
            self.assertEqual(client.rows["facebook_group_videos"][0]["status"], APPROVED)
            self.assertEqual(updates[0], ("status", 12, "uploaded"))

    def test_reject_deletes_video_and_database_record(self):
        client = _MemoryClient()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_id, queued_video = self._stage(client, root)
            result = reject_group_review(
                client, review_id, review_root=root / "queue"
            )
            self.assertEqual(result, {"status": REJECTED, "file_removed": True})
            self.assertFalse(queued_video.exists())
            self.assertEqual(client.rows["facebook_group_videos"], [])

    def test_retry_reuses_drive_link_and_sheet_row(self):
        client = _MemoryClient()
        calls = {"drive": 0, "sheet": 0}
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_id, _queued_video = self._stage(client, root)

            def upload(_path, _folder):
                calls["drive"] += 1
                return "https://drive.test/video"

            def save_sheet(**_kwargs):
                calls["sheet"] += 1
                return {"status": "success", "row": 21}

            with self.assertRaisesRegex(
                RuntimeError, "Không cập nhật được trạng thái"
            ):
                approve_group_review(
                    client,
                    review_id,
                    "drive-folder",
                    upload_fn=upload,
                    save_sheet_fn=save_sheet,
                    update_status_fn=lambda _row, _value: False,
                    update_drive_fn=lambda _row, _value: True,
                    update_finished_fn=lambda _row, _value: True,
                    review_root=root / "queue",
                )

            result = approve_group_review(
                client,
                review_id,
                "drive-folder",
                upload_fn=upload,
                save_sheet_fn=save_sheet,
                update_status_fn=lambda _row, _value: True,
                update_drive_fn=lambda _row, _value: True,
                update_finished_fn=lambda _row, _value: True,
                review_root=root / "queue",
            )
            self.assertEqual(result["status"], APPROVED)
            self.assertEqual(calls, {"drive": 1, "sheet": 1})

    def test_stage_updates_claimed_record_without_duplicate_key_error(self):
        client = _MemoryClient()
        source = {
            "id": 2,
            "source_name": "Hóng Hớt Đường Phố",
            "id_tiktok": "Adsupnews",
            "_video_table": GROUP_VIDEOS_TABLE,
        }
        video = {
            "video_id": "2165061507717381",
            "url": "https://www.facebook.com/groups/1618339848938145/posts/2396878937750895",
            "caption": "Hai người đi xe ga đổ đèo",
        }
        record_id = claim_video_record(client, source, video)
        self.assertIsNotNone(record_id)
        self.assertEqual(client.rows[GROUP_VIDEOS_TABLE][0]["status"], "pending")

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rendered = root / "final.mp4"
            rendered.write_bytes(b"rendered group mp4")
            review_id = stage_group_review(
                client,
                source,
                video,
                {"hash": "hash123", "size": 18},
                {"title_tiktok": "Tiêu đề Group", "script_voice": "Nội dung"},
                str(rendered),
                qa_result={"passed": True, "final_decision": "PASS"},
                record_id=record_id,
                review_root=root / "queue",
            )
            self.assertEqual(review_id, record_id)
            self.assertEqual(len(client.rows[GROUP_VIDEOS_TABLE]), 1)
            row = client.rows[GROUP_VIDEOS_TABLE][0]
            self.assertEqual(row["status"], PENDING_REVIEW)
            self.assertEqual(row["ai_title"], "Tiêu đề Group")
            queued_video = root / "queue" / review_id / "video.mp4"
            self.assertTrue(queued_video.is_file())
            self.assertEqual(len(list_group_reviews(client)), 1)

            approved = approve_group_review(
                client,
                review_id,
                "drive-folder",
                upload_fn=lambda path, _folder: "https://drive.test/group-ok" if Path(path).is_file() else "",
                save_sheet_fn=lambda **_kwargs: {"status": "success", "row": 55},
                update_status_fn=lambda _row, _val: True,
                update_drive_fn=lambda _row, _val: True,
                update_finished_fn=lambda _row, _val: True,
                review_root=root / "queue",
            )
            self.assertEqual(approved["status"], APPROVED)
            self.assertFalse(queued_video.exists())

    def test_stage_updates_claimed_record_when_record_id_not_passed(self):
        client = _MemoryClient()
        source = {
            "id": 2,
            "source_name": "Hóng Hớt Đường Phố",
            "id_tiktok": "Adsupnews",
            "_video_table": GROUP_VIDEOS_TABLE,
        }
        video = {
            "video_id": "398323476603705",
            "url": "https://www.facebook.com/groups/1618339848938145/posts/1783357919103003",
            "caption": "Chú chó rời nhà",
        }
        record_id = claim_video_record(client, source, video)
        self.assertIsNotNone(record_id)

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rendered = root / "final.mp4"
            rendered.write_bytes(b"rendered group mp4 2")
            review_id = stage_group_review(
                client,
                source,
                video,
                {"hash": "hash456", "size": 20},
                {"title_tiktok": "Chú chó 10 năm", "script_voice": "Script"},
                str(rendered),
                review_root=root / "queue",
            )
            self.assertEqual(review_id, record_id)
            self.assertEqual(len(client.rows[GROUP_VIDEOS_TABLE]), 1)
            self.assertEqual(client.rows[GROUP_VIDEOS_TABLE][0]["status"], PENDING_REVIEW)
            self.assertTrue((root / "queue" / review_id / "video.mp4").is_file())


if __name__ == "__main__":
    unittest.main()
