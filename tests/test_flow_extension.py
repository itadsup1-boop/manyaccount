"""Unpacked Chrome extension smoke test. Requests go to an isolated FastAPI copy."""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "chrome_extension"


class FlowExtensionTest(unittest.TestCase):
    def test_panel(self):
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            self.check_panel(Path(tmp), pw)

    def check_panel(self, root, pw):
        for name in ("local_affiliate_service", "local_affiliate_router", "local_affiliate_server"):
            shutil.copy(ROOT / (name + ".py"), root)
        config = root / "assets/config"
        config.mkdir(parents=True)
        shutil.copy(ROOT / "assets/config/flow_custom_workflow.json", config)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(root), *sys.path]), patch.dict(os.environ, HOME=str(root)):
            for name in ("local_affiliate_service", "local_affiliate_router", "local_affiliate_server"):
                sys.modules.pop(name, None)
            from local_affiliate_server import app
            from local_affiliate_service import affiliate_queue_service as service, QUEUE_PATH
            assert Path(QUEUE_PATH).parent == config

        calls = []
        service.start = lambda: calls.append("start") or {"status": "started"}
        service.stop = lambda: calls.append("stop") or {"status": "stopped"}
        # A real HTTP socket exercises multipart uploads. Playwright's intercepted
        # request.post_data_buffer omits file contents for multipart forms.
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sandbox = root / "extension"
        shutil.copytree(EXT, sandbox)
        for name in ("affiliate.js", "manifest.json", "panel.html"):
            path = sandbox / name
            path.write_text(path.read_text().replace(":8765", f":{port}"))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        context = pw.chromium.launch_persistent_context(
            root / "chrome", channel="chromium", headless=True,
            args=[f"--disable-extensions-except={sandbox}", f"--load-extension={sandbox}"],
            viewport={"width": 375, "height": 865},
        )
        try:
            worker = (context.service_workers or [None])[0] or context.wait_for_event("serviceworker", timeout=10000)
            self.assertTrue(worker.evaluate("async () => (await chrome.sidePanel.getPanelBehavior()).openPanelOnActionClick"))
            context.route("https://**/*", lambda route: route.abort())
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda msg: errors.append(msg.text) if 'Content Security Policy' in msg.text else None)
            page.set_default_timeout(5000)
            page.goto(worker.url.replace("worker.js", "panel.html"))
            loc = page.locator
            expect(loc("#offline")).to_be_visible()
            expect(loc("#run")).to_be_disabled()
            thread.start()
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.02)
            self.assertTrue(server.started)
            page.click("#retry")
            expect(loc("#run")).to_be_enabled()
            for width in (320, 375, 480):
                page.set_viewport_size({"width":width,"height":865})
                assert page.evaluate("document.body.scrollWidth <= innerWidth && document.querySelector('main').scrollWidth <= innerWidth")
                if output := os.getenv("FLOW_TEST_SCREENSHOTS"):
                    page.screenshot(path=Path(output) / f"panel-{width}.png")
                    if width == 375:
                        snapshot = page.content().replace('<script type="module" src="panel.js"></script>', '')
                        snapshot = snapshot.replace('<head>', f'<head><base href="{EXT.as_uri()}/">')
                        (Path(output)/'flow-panel.html').write_text(snapshot)
            page.click("#run")
            expect(loc("#message")).to_contain_text("ảnh người mẫu")
            for index, category in enumerate(("models", "garments")):
                loc(f'[data-slot="{category}"] input').set_input_files(EXT / "icon128.png")
                expect(loc(".drop img")).to_have_count(index + 1)
            page.click('[data-seconds="16"]')
            page.fill("#scene0", "Bước tới")
            page.fill("#scene1", "Xoay người")
            page.select_option("#videoModel", "Veo 3.1 - Lite")
            page.click("#run")
            page.click('#confirm [value="cancel"]')
            self.assertFalse(service.get_status()["queue"])
            self.assertFalse(calls)
            page.click("#enqueue")
            expect(loc("#jobs")).to_be_visible()
            job, = service.get_status()["queue"]
            self.assertEqual(job["flow_mode"], "custom_main_flow")
            self.assertEqual(job["flow_browser"], "chrome")
            self.assertEqual(job["flow_video_model"], "Veo 3.1 - Lite")
            self.assertEqual(job["video_scene_prompts"], ["Bước tới","Xoay người"])
            self.assertFalse(job["upload_drive"])
            for path in [job["image_file"], *job["garment_images"]]:
                self.assertEqual((root/"assets/inputs"/path).read_bytes(), (EXT/"icon128.png").read_bytes())
            self.assertFalse(calls)
            page.reload()
            expect(loc("#scene1")).to_have_value("Xoay người")
            page.click("#library")
            page.click("#gallery button")
            page.click('[data-kind="image"]')
            page.click("#preset")
            page.click("#run")
            expect(loc("#description")).to_contain_text("1 việc đang chờ")
            page.click('#confirm [value="ok"]')
            expect(loc("#message")).to_contain_text("Đã gửi lệnh")
            self.assertEqual(calls, ["start"])
            image_job = service.get_status()["queue"][1]
            self.assertTrue(image_job["fashion_only_image"])
            self.assertFalse(image_job["video_prompt"])
            self.assertFalse(image_job["video_scene_prompts"])
            loc("#jobList button").last.click()
            page.click('#confirm [value="ok"]')
            expect(loc("#jobList article")).to_have_count(1)
            shutil.copy(EXT / "icon48.png", root/"assets/downloads/test.png")
            page.click('[data-view="results"]')
            with page.expect_download() as download:
                page.click("#outputList button")
            self.assertEqual(download.value.suggested_filename, "test.png")
            self.assertEqual(download.value.path().read_bytes(), (EXT/"icon48.png").read_bytes())
            if shutil.which("ffmpeg") and shutil.which("ffprobe"):
                self.verify_video(service, job, root, page)
            self.assertFalse(errors,errors)
        finally:
            context.close()
            server.should_exit = True
            if thread.is_alive():
                thread.join(5)
            sock.close()

    def verify_video(self, service, job, root, page):
        """Exercise the real clip handoff and FFmpeg merge without a paid Flow call."""
        scenes = []

        def fake_flow(**options):
            scenes.append(options["video_prompt_text"])
            if len(scenes) == 2:
                self.assertTrue(Path(options["initial_generated_image_path"]).is_file())
                self.assertEqual(options["initial_seen_video_ids"], ["clip1"])
            output = Path(options["video_download_dir"]) / options["base_output_name"]
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=90x160:r=12:d=8", "-c:v", "libx264", str(output)], check=True)
            return {"status":"success","files":[str(output)], "project_url":"https://flow.google.com/project/test",
                    "seen_video_ids":["clip1"]}

        with patch.object(sys, "path", [str(ROOT), *sys.path]), patch(
            "modules.automation.flow_custom_runner.run_custom_flow_workflow", side_effect=fake_flow
        ):
            service._execute_job(job)
        finished = next(j for j in service.get_status()["queue"] if j["id"] == job["id"])
        self.assertEqual(finished["status"],"completed",finished["note"])
        self.assertEqual(scenes,["Bước tới","Xoay người"])
        output = root/"assets/downloads"/finished["output_file"]
        page.click("#reload")
        with page.expect_download() as result:
            page.locator("#outputList article").filter(has=page.locator("video")).locator("button").click()
        self.assertEqual(result.value.path().read_bytes(),output.read_bytes())


if __name__ == "__main__":
    unittest.main()
