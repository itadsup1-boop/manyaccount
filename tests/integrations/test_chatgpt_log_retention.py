import json
import os
import tempfile
import unittest
from pathlib import Path

from shared.core.chatgpt_logger import prune_chatgpt_logs


class ChatGPTLogRetentionTests(unittest.TestCase):
    def test_prune_keeps_recent_success_failure_and_debug_budgets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def write_log(name: str, *, channel: str, status: str, mtime: int) -> None:
                path = root / name
                path.write_text(
                    json.dumps({"id_tiktok": channel, "status": status}),
                    encoding="utf-8",
                )
                os.utime(path, (mtime, mtime))

            for index in range(4):
                write_log(
                    f"chatgpt_20260101_00000{index}_000000_channel-a.json",
                    channel="channel-a",
                    status="SUCCESS",
                    mtime=100 + index,
                )
            for index in range(3):
                write_log(
                    f"chatgpt_20260101_00001{index}_000000_channel-a.json",
                    channel="channel-a",
                    status="JSON_DECODE_ERROR",
                    mtime=200 + index,
                )
            for index in range(4):
                path = root / f"reader_debug_{index}_channel-a.json"
                path.write_text("{}", encoding="utf-8")
                os.utime(path, (300 + index, 300 + index))

            result = prune_chatgpt_logs(
                force=True,
                log_dir=root,
                success_keep_per_channel=2,
                failure_keep_per_channel=1,
                reader_debug_keep_total=2,
            )

            self.assertEqual(result["deleted"], 6)
            remaining = {path.name for path in root.glob("*.json")}
            self.assertEqual(len(remaining), 5)
            self.assertIn("chatgpt_20260101_000003_000000_channel-a.json", remaining)
            self.assertIn("chatgpt_20260101_000012_000000_channel-a.json", remaining)
            self.assertIn("reader_debug_3_channel-a.json", remaining)


if __name__ == "__main__":
    unittest.main()
