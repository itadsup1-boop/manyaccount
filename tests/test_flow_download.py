"""Offline checks for the Chrome download step. Run from Video Affiliate."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from modules.automation import flow_custom_runner as flow


class FlowDownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = Path(self.tmp.name) / "result.mp4"
        self.target = flow._FlowVideoTarget()
        self.page = MagicMock(url="https://flow.google.com/project/test")
        self.page.is_closed.return_value = False
        self.session = MagicMock()
        self.session.ensure_open.return_value = self.page
        self.player = {"url": "https://flow-content.google/video/abc?sig=new",
                       "duration": 8, "width": 720, "height": 1280, "count": 1}

    def download(self):
        return flow._pw_wait_and_download_video(
            self.page, session=self.session, tile_sel="tile", prev_ids={"older"},
            save_path=str(self.output), timeout_sec=45, download_video_fetch_fn=None,
            log_progress=MagicMock(), check_abort=MagicMock(),
        )

    def test_reopen_reuses_target_and_disables_generation_retries(self):
        def attempt(page, *, target, max_error_retries, **kwargs):
            if not target.grid_key:
                target.grid_key = "specific-video"
                raise RuntimeError("Target closed")
            self.assertEqual(target.grid_key, "specific-video")
            self.assertEqual(max_error_retries, 0)
            return str(self.output), [target.grid_key]

        with patch.object(flow, "_pw_download_attempt", side_effect=attempt) as run:
            self.assertEqual(self.download()[1], ["specific-video"])
            self.assertEqual(run.call_count, 2)
            self.session.ensure_open.assert_called_once()
            self.assertEqual(self.page.goto.call_args.args[0], self.page.url)

    def test_no_restart_loop(self):
        with patch.object(flow, "_pw_download_attempt", side_effect=RuntimeError("Target closed")) as run:
            with self.assertRaisesRegex(RuntimeError, "Target closed"):
                self.download()
            self.assertEqual(run.call_count, 2)

    def test_closed_after_publication_does_not_download_twice(self):
        self.page.is_closed.return_value = True
        with patch.object(flow, "_pw_download_attempt", return_value=(str(self.output), ["id"])) as run:
            self.assertEqual(self.download()[1], ["id"])
            run.assert_called_once()
            self.session.ensure_open.assert_not_called()

    def test_button_recovers_only_verified_staged_file(self):
        download = MagicMock()
        self.page.evaluate.return_value = []
        button = MagicMock()
        button.click.side_effect = lambda **kw: self.page.on.call_args.args[1](download)

        def interrupted_save(path):
            Path(path).write_bytes(b"staged")
            raise RuntimeError("Target closed")

        download.save_as.side_effect = interrupted_save
        with patch.object(flow, "_validate_flow_mp4", return_value=(False, "invalid")):
            with self.assertRaisesRegex(RuntimeError, "Target closed"):
                flow._pw_save_button_download(
                    self.page, button, self.target, str(self.output), MagicMock(), MagicMock(),
                )
        self.assertFalse(self.output.exists())
        with patch.object(flow, "_validate_flow_mp4", return_value=(True, "valid")):
            flow._pw_save_button_download(
                self.page, button, self.target, str(self.output), MagicMock(), MagicMock(),
            )
        self.assertEqual(self.output.read_bytes(), b"staged")
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_cancel_does_not_reopen(self):
        self.page.is_closed.return_value = True
        with patch.object(flow, "_pw_download_attempt", side_effect=RuntimeError("USER_CANCEL")):
            with self.assertRaisesRegex(RuntimeError, "USER_CANCEL"):
                self.download()
        self.session.close.assert_not_called()

    def test_signed_url_does_not_make_previous_clip_new(self):
        previous = {flow._player_identity("https://flow-content.google/video/abc?sig=old")}
        with self.assertRaisesRegex(RuntimeError, "cảnh trước"):
            flow._bind_flow_player(self.target, self.player, "/edit/abc", previous)

    def test_mismatched_or_ambiguous_players_rejected(self):
        flow._bind_flow_player(self.target, self.player, "/edit/abc", set())
        for player, path in [
            (self.player, "/edit/other"),
            (dict(self.player, count=2), "/edit/abc"),
            (dict(self.player, url="https://flow-content.google/video/other"), "/edit/abc"),
        ]:
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                flow._bind_flow_player(self.target, player, path, set())

    def test_bad_direct_file_removed_and_old_output_preserved(self):
        self.output.write_bytes(b"existing")
        def fetch(page, url, path):
            Path(path).write_bytes(b"not a video" * 2000)
            return True
        result = flow._pw_try_player_mp4(
            MagicMock(context=None), self.player, self.target, str(self.output), fetch, MagicMock(), MagicMock(),
        )
        self.assertFalse(result)
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])
        self.assertEqual(self.output.read_bytes(), b"existing")

    def test_button_only_used_if_direct_fails(self):
        for direct in (True, False):
            with self.subTest(direct=direct), patch.object(
                flow, "_pw_player_snapshot", return_value=self.player,
            ), patch.object(flow, "_pw_try_player_mp4", return_value=direct), patch.object(
                flow, "_pw_save_button_download",
            ) as button:
                flow._pw_download_selected(
                    self.page, MagicMock(), MagicMock(), self.target, set(), str(self.output),
                    None, MagicMock(), MagicMock(), has_batch_download=False,
                )
                self.assertEqual(button.call_count, int(not direct))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_video_validation(self):
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=8:d=1",
            "-c:v", "mpeg4", str(self.output),
        ], check=True)
        for expected, result in [
            (flow._FlowVideoTarget(duration=1), True),
            (flow._FlowVideoTarget(duration=8), False),
            (flow._FlowVideoTarget(width=1080, height=1920), False),
        ]:
            valid, detail = flow._validate_flow_mp4(str(self.output), expected)
            self.assertEqual(valid, result, detail)
        self.output.write_bytes(self.output.read_bytes()[:15000])
        self.assertFalse(flow._validate_flow_mp4(str(self.output), self.target)[0])
