"""Unit tests for the unified `shared/database/` storage & maintenance layer."""

from __future__ import annotations

import gzip
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from shared.core.quality_log import append_pipeline_event, append_quality_event
from shared.database import (
    append_jsonl_rotating,
    get_storage_health,
    read_json_safe,
    read_jsonl_tail,
    rotate_jsonl_if_needed,
    run_storage_maintenance,
    write_json_atomic,
)
from shared.database import learning_store, paths, sqlite_vectors, supabase_repo


class TestDatabaseLayer(unittest.TestCase):
    def test_atomic_json_read_write_and_corrupt_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "nested" / "state.json"
            self.assertEqual(read_json_safe(p, default={"empty": True}), {"empty": True})
            write_json_atomic(p, {"channel": "Adsupnews", "count": 42})
            self.assertEqual(read_json_safe(p), {"channel": "Adsupnews", "count": 42})
            p.write_text("{corrupt json", encoding="utf-8")
            self.assertEqual(read_json_safe(p, default={}), {})

    def test_jsonl_rotation_archives_gzip_and_preserves_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "events.jsonl"
            arch_dir = Path(tmp) / "archives"
            for i in range(60):
                append_jsonl_rotating(
                    log_path,
                    {"idx": i, "msg": "payload_" + ("x" * 120)},
                    max_bytes=1024 * 1024,
                    keep_tail_lines=15,
                    archive_dir=arch_dir,
                )

            res = rotate_jsonl_if_needed(
                log_path,
                max_bytes=1024,
                keep_tail_lines=15,
                archive_dir=arch_dir,
                max_archives=3,
            )
            self.assertTrue(res["rotated"], msg=res)
            self.assertEqual(res["kept_lines"], 15)
            self.assertEqual(res["archived_lines"], 45)

            tail = read_jsonl_tail(log_path, limit=50)
            self.assertEqual(len(tail), 15)
            self.assertEqual([row["idx"] for row in tail], list(range(45, 60)))

            gz_path = Path(res["archive_path"])
            self.assertTrue(gz_path.is_file())
            with gzip.open(gz_path, "rt", encoding="utf-8") as fh:
                archived = [json.loads(line) for line in fh if line.strip()]
            self.assertEqual(len(archived), 45)
            self.assertEqual(archived[0]["idx"], 0)
            self.assertEqual(archived[-1]["idx"], 44)

    def test_quality_log_and_maintenance_on_isolated_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_log = root / "pipeline_events.jsonl"
            q_log = root / "quality_log.jsonl"
            db_path = root / "test.sqlite3"

            for i in range(25):
                append_pipeline_event("article", f"item_{i}", "render", "completed", log_path=str(p_log))
                append_quality_event("article", "vnexpress", 9, "ok", log_path=str(q_log))

            conn = sqlite3.connect(str(db_path))
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
            conn.execute("INSERT INTO t (v) VALUES ('ok')")
            conn.commit()
            conn.close()

            report = run_storage_maintenance(
                max_bytes=512,
                keep_tail_lines=5,
                jsonl_targets=(p_log, q_log),
                sqlite_targets=(db_path,),
            )
            self.assertTrue(report["rotations"]["pipeline_events.jsonl"]["rotated"])
            self.assertTrue(report["rotations"]["quality_log.jsonl"]["rotated"])
            self.assertEqual(report["rotations"]["pipeline_events.jsonl"]["kept_lines"], 5)
            self.assertTrue(report["sqlite"]["test.sqlite3"]["exists"])

    def test_facades_and_storage_health_endpoint(self):
        self.assertTrue(hasattr(sqlite_vectors, "search_semantic_duplicate"))
        self.assertTrue(hasattr(learning_store, "SelfLearningStore"))
        self.assertTrue(hasattr(learning_store, "PerformanceStore"))
        self.assertTrue(hasattr(supabase_repo, "get_supabase_client"))
        self.assertIn("semantic_vectors_db", paths.all_managed_storage_paths())

        health = get_storage_health()
        self.assertIn("total_managed_mb", health)
        self.assertIn("files", health)

        from fastapi.testclient import TestClient
        from adsup_central_hub.backend import main
        from adsup_central_hub.backend.core.auth_service import (
            create_session_token,
            ensure_auth_store,
        )

        ensure_auth_store()
        admin_token = create_session_token("admin")
        client = TestClient(main.app)
        resp = client.get(
            "/api/system/storage/health",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("files", body)
        self.assertIn("pipeline_events_log", body["files"])

    def test_cleanup_production_job_media_preserves_json(self):
        from shared.database.maintenance import (
            cleanup_production_job_media,
            cleanup_stale_production_jobs,
        )

        with tempfile.TemporaryDirectory() as tmp:
            jobs_root = Path(tmp)
            job_dir = jobs_root / "prod_abc12345"
            (job_dir / "assets").mkdir(parents=True)
            (job_dir / "voice").mkdir(parents=True)
            (job_dir / "job.json").write_text('{"status": "final_ready"}', encoding="utf-8")
            (job_dir / "storyboard.json").write_text('{"beats": []}', encoding="utf-8")
            (job_dir / "final.mp4").write_bytes(b"0" * 4096)
            (job_dir / "assets" / "stock_001.jpg").write_bytes(b"1" * 2048)
            (job_dir / "voice" / "voice.wav").write_bytes(b"2" * 1024)

            res = cleanup_production_job_media("prod_abc12345", jobs_dir=jobs_root)
            self.assertEqual(res["removed_files"], 3)
            self.assertEqual(res["freed_bytes"], 7168)
            self.assertFalse((job_dir / "final.mp4").exists())
            self.assertFalse((job_dir / "assets").exists())
            self.assertFalse((job_dir / "voice").exists())
            # 100% of JSON metadata preserved!
            self.assertTrue((job_dir / "job.json").is_file())
            self.assertTrue((job_dir / "storyboard.json").is_file())

            # Stale cleanup respects max_age_days_published=0.0
            (job_dir / "final.mp4").write_bytes(b"9" * 1024)
            stale_res = cleanup_stale_production_jobs(
                jobs_dir=jobs_root,
                max_age_days_published=0.0,
                max_age_days_stale=3.0,
            )
            self.assertEqual(stale_res["jobs_cleaned"], 1)
            self.assertFalse((job_dir / "final.mp4").exists())
            self.assertTrue((job_dir / "job.json").is_file())


if __name__ == "__main__":
    unittest.main()
