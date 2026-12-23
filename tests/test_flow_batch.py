"""Isolated unit, API, cooldown, and headless Google-Sheet UI tests for batch jobs."""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _load_isolated_app(root: Path):
    for name in ("local_affiliate_service.py", "local_affiliate_router.py", "local_affiliate_server.py", "local_ui.html"):
        shutil.copy(ROOT / name, root / name)
    config = root / "assets" / "config"
    config.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "assets" / "config" / "flow_custom_workflow.json", config)
    with patch.dict(sys.modules), patch.object(sys, "path", [str(root), *sys.path]), patch.dict(os.environ, HOME=str(root)):
        for mod in ("local_affiliate_service", "local_affiliate_router", "local_affiliate_server"):
            sys.modules.pop(mod, None)
        from local_affiliate_server import app
        from local_affiliate_service import (
            DEFAULT_BATCH_PROMPT_PRESETS,
            MAX_BATCH_ENQUEUE_SIZE,
            MAX_BATCH_PROMPT_PRESETS,
            QUEUE_PATH,
            SETTINGS_PATH,
            affiliate_queue_service as service,
            save_affiliate_settings,
        )

        assert Path(QUEUE_PATH).parent == config
        assert Path(SETTINGS_PATH).parent == config
        return (
            app,
            service,
            Path(QUEUE_PATH),
            DEFAULT_BATCH_PROMPT_PRESETS,
            MAX_BATCH_ENQUEUE_SIZE,
            MAX_BATCH_PROMPT_PRESETS,
            save_affiliate_settings,
        )


class FlowBatchTests(unittest.TestCase):
    def test_enqueue_batch_presets_and_cooldown_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, service, queue_path, defaults, max_batch, max_presets, _ = _load_isolated_app(Path(tmp))
            client = TestClient(app)

            # Default presets and cooldown
            r = client.get("/api/affiliate/settings")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["settings"]["batch_prompt_presets"], list(defaults))
            self.assertEqual(r.json()["settings"]["job_cooldown_sec"], 0)

            # Cooldown clamping 0..3600 & flow_video_clip_seconds clamping 3..15
            self.assertEqual(r.json()["settings"]["flow_video_clip_seconds"], 8)
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"flow_video_clip_seconds": 15}).json()["settings"]["flow_video_clip_seconds"],
                15,
            )
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"flow_video_clip_seconds": 99}).json()["settings"]["flow_video_clip_seconds"],
                15,
            )
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"flow_video_clip_seconds": 1}).json()["settings"]["flow_video_clip_seconds"],
                3,
            )
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"flow_video_clip_seconds": 8}).json()["settings"]["flow_video_clip_seconds"],
                8,
            )
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"job_cooldown_sec": 45}).json()["settings"]["job_cooldown_sec"],
                45,
            )
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"job_cooldown_sec": -10}).json()["settings"]["job_cooldown_sec"],
                0,
            )
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"job_cooldown_sec": 99999}).json()["settings"]["job_cooldown_sec"],
                3600,
            )

            # Save deduplicated / trimmed / capped presets
            raw_presets = ["  Prompt A  ", "", "Prompt A", "Prompt B"] + [f"P{i}" for i in range(max_presets + 10)]
            r = client.post("/api/affiliate/settings", json={"batch_prompt_presets": raw_presets})
            self.assertEqual(r.status_code, 200)
            saved = r.json()["settings"]["batch_prompt_presets"]
            self.assertEqual(len(saved), max_presets)
            self.assertEqual(saved[:2], ["Prompt A", "Prompt B"])
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"batch_prompt_presets": []}).json()["settings"]["batch_prompt_presets"],
                [],
            )
            self.assertEqual(
                client.post("/api/affiliate/settings", json={"batch_prompt_presets": None}).json()["settings"]["batch_prompt_presets"],
                list(defaults),
            )

            # Invalid batch payloads
            self.assertEqual(client.post("/api/affiliate/start-render-batch", json={"jobs": []}).status_code, 400)
            self.assertEqual(client.post("/api/affiliate/start-render-batch", json={"jobs": "bad"}).status_code, 400)
            too_many = [{"image_file": "models/m.png", "prompt": "p"}] * (max_batch + 1)
            self.assertEqual(client.post("/api/affiliate/start-render-batch", json={"jobs": too_many}).status_code, 400)

            # Atomic rollback if item 2 is invalid
            bad_batch = [
                {
                    "video_engine": "flow",
                    "flow_mode": "custom_main_flow",
                    "image_file": "models/m1.png",
                    "garment_images": ["garments/g1.png"],
                    "fashion_only_image": False,
                    "prompt": "img",
                    "video_prompt": "vid",
                },
                {
                    "video_engine": "flow",
                    "flow_mode": "custom_main_flow",
                    "image_file": "models/m1.png",
                    "garment_images": ["garments/g2.png"],
                    "fashion_only_image": False,
                    "prompt": "img",
                    "video_prompt": "",
                    "video_scene_prompts": ["", ""],
                },
            ]
            r = client.post("/api/affiliate/start-render-batch", json={"jobs": bad_batch})
            self.assertEqual(r.status_code, 400)
            self.assertIn("Dòng 2", r.json()["detail"])
            self.assertEqual(len(service.get_status()["queue"]), 0)

            # Atomic success + cooldown saved
            good_batch = [
                {"id": "dup", "image_file": "models/m1.png", "garment_images": ["garments/g1.png"], "prompt": "p1"},
                {"id": "dup", "image_file": "models/m1.png", "garment_images": ["garments/g2.png"], "prompt": "p2"},
                {"image_file": "models/m2.png", "garment_images": ["garments/g1.png"], "prompt": "p3"},
            ]
            r = client.post("/api/affiliate/start-render-batch", json={"jobs": good_batch, "job_cooldown_sec": 12})
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertEqual(body["count"], 3)
            self.assertEqual(body["job_cooldown_sec"], 12)
            self.assertEqual(len({j["id"] for j in body["jobs"]}), 3)
            self.assertEqual([j["row_index"] for j in body["jobs"]], [1, 2, 3])
            self.assertEqual(len(json.loads(queue_path.read_text(encoding="utf-8"))), 3)

    def test_run_loop_waits_between_jobs_and_cancels_immediately(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, service, _, _, _, _, save_settings = _load_isolated_app(Path(tmp))
            save_settings({"job_cooldown_sec": 1})

            exec_times: list[tuple[str, float]] = []

            def fake_exec(job, *, flow_session=None):
                exec_times.append((job["id"], time.monotonic()))
                service._update_job(job["id"], status="completed", note="ok", progress=100)

            service._execute_job = fake_exec
            service.enqueue_batch([
                {"id": "j1", "video_engine": "grok", "image_file": "models/m1.png", "prompt": "p1"},
                {"id": "j2", "video_engine": "grok", "image_file": "models/m2.png", "prompt": "p2"},
            ])
            t0 = time.monotonic()
            service._run_loop()
            total_elapsed = time.monotonic() - t0
            self.assertEqual([x[0] for x in exec_times], ["j1", "j2"])
            # Must rest ~1s between j1 and j2, and NOT rest another 1s after j2
            gap = exec_times[1][1] - exec_times[0][1]
            self.assertGreaterEqual(gap, 0.9)
            self.assertLess(total_elapsed - gap, 0.4)
            self.assertEqual(service.get_status()["cooldown_remaining_sec"], 0)

            # Long cooldown is interrupted immediately by stop()
            save_settings({"job_cooldown_sec": 60})
            service.enqueue_batch([
                {"id": "j3", "video_engine": "grok", "image_file": "models/m1.png", "prompt": "p3"},
                {"id": "j4", "video_engine": "grok", "image_file": "models/m2.png", "prompt": "p4"},
            ])
            service.start()
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and service.get_status()["cooldown_remaining_sec"] == 0:
                time.sleep(0.05)
            self.assertGreater(service.get_status()["cooldown_remaining_sec"], 0)
            t_stop = time.monotonic()
            service.stop()
            service._worker_thread.join(timeout=3.0)
            self.assertLess(time.monotonic() - t_stop, 1.0)
            self.assertEqual(service.get_status()["cooldown_remaining_sec"], 0)

    def test_sheet_tab_ui_and_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            root = Path(tmp)
            app, service, queue_path, _, _, _, _ = _load_isolated_app(root)
            start_calls = []
            service.start = lambda: start_calls.append("start") or {"status": "started"}

            sample_dir = root / "samples"
            sample_dir.mkdir()
            for fn in ("m1.png", "m2.png", "g1.png", "g2.png", "g3.png"):
                (sample_dir / fn).write_bytes(TINY_PNG)

            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()

            browser = pw.chromium.launch(channel="chromium", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
            page.on(
                "console",
                lambda msg: errors.append(f"console.error: {msg.text} ({msg.location.get('url', '')})")
                if msg.type == "error" and not msg.location.get("url", "").endswith("/favicon.ico")
                else None,
            )

            try:
                page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
                page.click("#btnModeCustomMain")
                page.click('button[data-tab="batch"]')
                page.wait_for_selector("#tab-batch:not(.hidden)")

                # Sheet starts with 1 ready row; fits viewport with ZERO horizontal scroll by default
                self.assertEqual(page.locator("#batchPreviewBody tr[data-row-id]").count(), 1)
                no_overflow_1440 = page.evaluate(
                    "() => { const w = document.getElementById('batchPreviewWrap'); return w.scrollWidth <= w.clientWidth + 1; }"
                )
                self.assertTrue(no_overflow_1440, "Sheet should fit 1440px viewport without horizontal scrollbar by default")
                self.assertFalse(
                    page.locator("#batchPreviewBody tr[data-row-id]").first.locator('[data-row-action="ratio"]').is_visible()
                )
                # Toggling Advanced Columns reveals per-row Ratio/Age/Model/Voice/ImagePrompt columns
                page.check("#chkSheetAdvancedCols")
                self.assertTrue(
                    page.locator("#batchPreviewBody tr[data-row-id]").first.locator('[data-row-action="ratio"]').is_visible()
                )
                page.uncheck("#chkSheetAdvancedCols")

                # Footer add-row button adds a row, then clear back or keep testing
                page.click("#btnSheetAddFooter")
                self.assertEqual(page.locator("#batchPreviewBody tr[data-row-id]").count(), 2)
                page.locator("#batchPreviewBody tr[data-row-id]").nth(1).locator('button[data-row-action="remove"]').click()
                self.assertEqual(page.locator("#batchPreviewBody tr[data-row-id]").count(), 1)

                # Defaults bar applies ratio/age to checked rows
                page.select_option("#sheetDefaultRatio", "4:5")
                page.select_option("#sheetDefaultAge", "Trẻ em")
                page.click("#btnSheetApplyDefaults")

                # Set cooldown = 15s and verify persistence + sync to Tab 3
                page.fill("#batchCooldownSec", "15")
                page.locator("#batchCooldownSec").dispatch_event("change")
                page.wait_for_function("document.getElementById('queueCooldownSec').value === '15'")
                page.reload(wait_until="networkidle")
                page.click('button[data-tab="batch"]')
                page.wait_for_function("document.getElementById('batchCooldownSec').value === '15'")

                # Bulk column uploads fill Column B (2 models -> rows 1..2) & Column C (3 garments -> rows 1..3)
                page.set_input_files("#sheetBulkModelInput", [str(sample_dir / "m1.png"), str(sample_dir / "m2.png")])
                page.wait_for_function("document.querySelectorAll('#batchPreviewBody tr[data-row-id]').length === 2")
                page.set_input_files(
                    "#sheetBulkGarmentInput",
                    [str(sample_dir / "g1.png"), str(sample_dir / "g2.png"), str(sample_dir / "g3.png")],
                )
                page.wait_for_selector("#garmentInfoPromptDialog[open]")
                self.assertEqual(page.locator("#garmentPromptList .garment-prompt-item").count(), 3)
                page.click("#btnSkipGarmentPromptDlg")
                page.wait_for_selector("#garmentInfoPromptDialog", state="hidden")
                page.wait_for_function("document.querySelectorAll('#batchPreviewBody tr[data-row-id]').length === 3")

                # Fill down Column B (model) from row 1 -> row 3 gets m1.png
                page.select_option("#sheetFillColumn", "model")
                page.click("#btnSheetFillDown")
                row3_model = page.locator("#batchPreviewBody tr[data-row-id]").nth(2).locator('[data-row-action="model"]').input_value()
                self.assertEqual(row3_model, "models/m1.png")

                # Multi-row paste into Column K (motion prompt) of row 1 spreads to 4 rows (auto-adding row 4!)
                page.evaluate(
                    """() => {
                        const ta = document.querySelector('#batchPreviewBody tr[data-row-id] textarea[data-row-action="motionPrompt"]');
                        const dt = new DataTransfer();
                        dt.setData('text/plain', 'Cảnh dán 1\\nCảnh dán 2\\nCảnh dán 3\\nCảnh dán 4');
                        ta.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
                    }"""
                )
                self.assertEqual(page.locator("#batchPreviewBody tr[data-row-id]").count(), 4)
                pasted = page.eval_on_selector_all(
                    "#batchPreviewBody textarea[data-row-action='motionPrompt']",
                    "els => els.map(e => e.value)",
                )
                self.assertEqual(pasted, ["Cảnh dán 1", "Cảnh dán 2", "Cảnh dán 3", "Cảnh dán 4"])

                # Switch row 1 to 24s (1 line entered -> 1/3 scenes, 2 blank for Gemini)
                row1 = page.locator("#batchPreviewBody tr[data-row-id]").nth(0)
                row1.locator('[data-row-action="duration"]').select_option("24s")
                self.assertIn("1/3 cảnh", row1.locator(".sheet-scene-badge").text_content() or "")

                # Switch row 2 to 15s/clip x 2 scenes = 30s and type 2 lines (1 line = 1 scene); multi-line paste stays in cell
                row2 = page.locator("#batchPreviewBody tr[data-row-id]").nth(1)
                row2.locator('[data-row-action="clipSeconds"]').select_option("15")
                row2.locator('[data-row-action="duration"]').select_option("30s")
                paste_prevented = page.evaluate(
                    """() => {
                        const ta = document.querySelectorAll('#batchPreviewBody tr[data-row-id] textarea[data-row-action="motionPrompt"]')[1];
                        const dt = new DataTransfer();
                        dt.setData('text/plain', 'Dòng A\\nDòng B');
                        const ev = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true });
                        ta.dispatchEvent(ev);
                        return ev.defaultPrevented;
                    }"""
                )
                self.assertFalse(paste_prevented, "Plain multi-line paste on 30s (2x15s) row should stay inside the cell")
                row2.locator('[data-row-action="motionPrompt"]').fill("Cảnh 1: Bước đi tự tin\n\nCảnh 2: Xoay lưng khoe dáng")
                row2_badge = row2.locator(".sheet-scene-badge").text_content() or ""
                self.assertIn("Đủ 2/2 cảnh", row2_badge)
                self.assertIn("15s/cảnh", row2_badge)

                # Switch row 3 to Ảnh mode -> disables duration & motionPrompt
                row3 = page.locator("#batchPreviewBody tr[data-row-id]").nth(2)
                row3.locator('[data-row-action="outputKind"]').select_option("only_image")
                self.assertTrue(row3.locator('[data-row-action="duration"]').is_disabled())
                self.assertTrue(row3.locator('[data-row-action="motionPrompt"]').is_disabled())

                # Row 4 has no model -> submit blocked with validation error
                page.click("#btnBatchSubmitQueue")
                page.wait_for_selector("#batchErrorSummary:not(.hidden)")
                self.assertIn("Dòng #4", page.text_content("#batchErrorSummary") or "")
                self.assertFalse(queue_path.exists())

                # Uncheck row 4, apply defaults (4:5 + Trẻ em + 15s/cảnh), and submit rows 1..3 (with cooldown 20s)
                page.locator("#batchPreviewBody tr[data-row-id]").nth(3).locator('[data-row-action="check"]').uncheck()
                page.select_option("#sheetDefaultRatio", "4:5")
                page.select_option("#sheetDefaultAge", "Trẻ em")
                page.select_option("#sheetDefaultClipSec", "15")
                page.click("#btnSheetApplyDefaults")
                # Row 1 had 3 scenes (24s) -> converted cleanly to 45s (3x15s)!
                self.assertEqual(row1.locator('[data-row-action="duration"]').input_value(), "45s")
                page.fill("#batchCooldownSec", "20")
                page.click("#btnBatchSubmitRun")
                page.wait_for_selector("#tab-queue:not(.hidden)")
                persisted = json.loads(queue_path.read_text(encoding="utf-8"))
                self.assertEqual(len(persisted), 3)
                self.assertFalse(persisted[0]["fashion_only_image"])
                self.assertEqual(persisted[0]["flow_aspect_ratio"], "4:5")
                self.assertEqual(persisted[0]["age_group"], "Trẻ em")
                self.assertEqual(persisted[0]["duration"], "45s")
                self.assertEqual(persisted[0]["flow_video_clip_seconds"], 15)
                self.assertEqual(persisted[0]["video_scene_prompts"], ["Cảnh dán 1", "", ""])
                self.assertEqual(persisted[1]["duration"], "30s")
                self.assertEqual(persisted[1]["flow_video_clip_seconds"], 15)
                self.assertEqual(persisted[1]["video_scene_prompts"], ["Bước đi tự tin", "Xoay lưng khoe dáng"])
                self.assertIn("Cảnh dán 1", persisted[0]["video_prompt"])
                self.assertTrue(persisted[2]["fashion_only_image"])
                self.assertEqual(persisted[2]["video_prompt"], "")
                self.assertEqual(start_calls, ["start"])
                self.assertEqual(page.input_value("#queueCooldownSec"), "20")

                # Verify Tab 1 clip-seconds selector switches 8s/16s/24s/32s -> 15s/30s/45s/60s
                page.click('button[data-tab="create"]')
                page.click('#customMainTaskTypeGroup button[data-val="full_video"]')
                page.select_option("#customMainClipSec", "15")
                tab1_durs = page.eval_on_selector_all(
                    "#fashionDurGroup button.choice-card",
                    "els => els.map(e => e.dataset.val)",
                )
                self.assertEqual(tab1_durs, ["15s", "30s", "45s", "60s"])

                # Open collapsible Presets & Quick-Pair tools, verify 1-1 pairing populates sheet
                page.click('button[data-tab="batch"]')
                self.assertEqual(page.locator("#batchPreviewBody tr[data-row-id]").count(), 1)  # unchecked row 4 stayed
                page.click("#batchQuickPairDetails > summary")
                page.click("#btnBatchModelAll")
                page.click("#btnBatchGarmentAll")
                page.click("#btnBatchGenerate")
                self.assertEqual(page.locator("#batchPreviewBody tr[data-row-id]").count(), 2)  # 1-1: min(2, 3) = 2

                self.assertEqual(errors, [])
            finally:
                browser.close()
                server.should_exit = True
                thread.join(timeout=5)
                sock.close()

    def test_flow_duration_slider_sets_15s_and_resets_8s(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from modules.automation import flow_custom_runner as flow

        slider_html = """<!doctype html><html><body>
        <div class="prompt-box-content">
          <flow-base-prompt-box>
            <button type="button" class="settings-trigger-button" aria-label="Điều kiện kích hoạt cài đặt">
              <span class="settings-summary">Video · 8 giây x1</span>
            </button>
          </flow-base-prompt-box>
        </div>
        <div class="cdk-overlay-container">
          <div class="cdk-overlay-pane">
            <flow-prompt-box-settings class="settings-content-overlay" style="display:none">
              <flow-toggles aria-label="Chế độ">
                <button type="button" role="radio" aria-checked="true"><span class="toggle-text">Video</span></button>
              </flow-toggles>
              <button type="button" aria-label="Chọn nhóm mô hình">
                <span class="model-select-trigger-content">Omni 1.2 Flash</span>
              </button>
              <div class="duration-slider-section">
                <div class="duration-slider-header">
                  <span class="duration-slider-title">Độ dài</span>
                  <span class="duration-slider-value">8 giây</span>
                </div>
                <mat-slider class="mat-mdc-slider mdc-slider duration-slider mat-primary" style="display:block;width:240px;height:32px">
                  <input type="range" matsliderthumb="" class="mdc-slider__input" aria-label="Độ dài" aria-valuetext="5" step="1" min="0" max="12" value="5" style="width:240px;height:32px">
                </mat-slider>
              </div>
            </flow-prompt-box-settings>
          </div>
        </div>
        <script>
          const trig = document.querySelector('.settings-trigger-button');
          const ov = document.querySelector('flow-prompt-box-settings');
          const inp = document.querySelector('input[aria-label="Độ dài"]');
          const valEl = document.querySelector('.duration-slider-value');
          const sumEl = document.querySelector('.settings-summary');
          let ignoreSynthetic = false;
          window.__setIgnoreSynthetic = (v) => { ignoreSynthetic = Boolean(v); };
          trig.addEventListener('click', () => {
            ov.style.display = ov.style.display === 'none' ? 'block' : 'none';
          });
          document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') ov.style.display = 'none';
          });
          const syncLabel = () => {
            const sec = Number(inp.value) + 3;
            inp.setAttribute('aria-valuetext', String(inp.value));
            valEl.textContent = sec + ' giây';
            sumEl.textContent = 'Video · ' + sec + ' giây x1';
          };
          inp.addEventListener('input', (e) => {
            if (ignoreSynthetic && !e.isTrusted) {
              inp.value = String(parseInt(valEl.textContent, 10) - 3);
              return;
            }
            syncLabel();
          });
        </script>
        </body></html>"""

        logs: list[tuple[str, str]] = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chromium", headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            try:
                page.set_content(slider_html)
                # Strategy 1 (synthetic Angular input/change): 8s -> 15s
                flow._pw_configure_flow_settings(
                    page,
                    mode="video",
                    video_model="Omni 1.2 Flash",
                    video_clip_seconds=15,
                    step_delay=0.0,
                    timeout_sec=5.0,
                    log_progress=lambda s, m: logs.append((s, m)),
                    check_abort=lambda: None,
                )
                self.assertEqual(page.text_content(".duration-slider-value"), "15 giây")
                self.assertEqual(page.eval_on_selector('input[aria-label="Độ dài"]', "el => el.value"), "12")
                self.assertIn("15 giây", page.text_content(".settings-summary") or "")

                # Strategy 2 (trusted keyboard only — synthetic input ignored): 15s -> 8s -> 15s
                page.evaluate("window.__setIgnoreSynthetic(true)")
                flow._pw_configure_flow_settings(
                    page,
                    mode="video",
                    video_model="Omni 1.2 Flash",
                    video_clip_seconds=8,
                    step_delay=0.0,
                    timeout_sec=5.0,
                    log_progress=lambda s, m: logs.append((s, m)),
                    check_abort=lambda: None,
                )
                self.assertEqual(page.text_content(".duration-slider-value"), "8 giây")
                self.assertEqual(page.eval_on_selector('input[aria-label="Độ dài"]', "el => el.value"), "5")

                flow._pw_configure_flow_settings(
                    page,
                    mode="video",
                    video_model="Omni 1.2 Flash",
                    video_clip_seconds=15,
                    step_delay=0.0,
                    timeout_sec=5.0,
                    log_progress=lambda s, m: logs.append((s, m)),
                    check_abort=lambda: None,
                )
                self.assertEqual(page.text_content(".duration-slider-value"), "15 giây")
                self.assertEqual(page.eval_on_selector('input[aria-label="Độ dài"]', "el => el.value"), "12")
            finally:
                browser.close()

    def test_product_info_binding_and_gemini_prompt_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("local_affiliate_service.py", "local_affiliate_router.py", "local_affiliate_server.py", "local_ui.html"):
                shutil.copy(ROOT / name, root / name)
            config = root / "assets" / "config"
            config.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / "assets" / "config" / "flow_custom_workflow.json", config)

            with patch.dict(sys.modules), patch.object(sys, "path", [str(root), *sys.path]), patch.dict(os.environ, HOME=str(root)):
                for mod in ("local_affiliate_service", "local_affiliate_router", "local_affiliate_server"):
                    sys.modules.pop(mod, None)
                import local_affiliate_service as svc_mod
                from local_affiliate_server import app

                client = TestClient(app)

                # 1. Settings return voice_presets & persist speech_mode + character_voice
                r_set = client.get("/api/affiliate/settings")
                self.assertEqual(r_set.status_code, 200)
                body_set = r_set.json()
                self.assertEqual(body_set["settings"]["review_speech_mode"], "silent")
                self.assertGreaterEqual(len(body_set["voice_presets"]), 6)

                chosen_voice = body_set["voice_presets"][2]
                r_upd = client.post(
                    "/api/affiliate/settings",
                    json={"review_speech_mode": "spoken", "review_character_voice": chosen_voice},
                )
                self.assertEqual(r_upd.status_code, 200)
                self.assertEqual(r_upd.json()["settings"]["review_speech_mode"], "spoken")
                self.assertEqual(r_upd.json()["settings"]["review_character_voice"], chosen_voice)

                # 2. Upload garment WITH product_info -> saved in product_info.json & returned by /files
                r_up = client.post(
                    "/api/affiliate/upload",
                    data={"category": "garments", "product_info": "Đầm chữ A cổ vuông màu đen, vải lụa mát, giá 299k"},
                    files=[("files", ("dam_den.png", TINY_PNG, "image/png"))],
                )
                self.assertEqual(r_up.status_code, 200)
                self.assertTrue(r_up.json()["product_info_saved"])
                self.assertEqual(r_up.json()["saved_paths"], ["garments/dam_den.png"])

                r_files = client.get("/api/affiliate/files")
                self.assertEqual(r_files.status_code, 200)
                fdata = r_files.json()
                self.assertEqual(
                    fdata["product_info_map"].get("garments/dam_den.png"),
                    "Đầm chữ A cổ vuông màu đen, vải lụa mát, giá 299k",
                )
                self.assertEqual(fdata["garments"][0]["product_info"], "Đầm chữ A cổ vuông màu đen, vải lụa mát, giá 299k")

                # 3. Single & batch product-info upsert
                r_pi = client.post(
                    "/api/affiliate/product-info",
                    json={"rel_path": "garments/dam_den.png", "info": "Đầm đen cổ vuông bản mới, tôn eo"},
                )
                self.assertEqual(r_pi.status_code, 200)
                self.assertEqual(svc_mod.get_product_info("garments/dam_den.png"), "Đầm đen cổ vuông bản mới, tôn eo")

                # 4. AI describe garment (mock Gemini)
                captured_calls: list[dict] = []

                def fake_gemini_json(*, contents, schema, purpose):
                    captured_calls.append({"purpose": purpose, "contents": contents})
                    if "Describe" in purpose:
                        return {"info": "Váy lụa đen dáng chữ A, cổ vuông thanh lịch, tôn dáng."}
                    # Return exact number of scenes requested in prompt
                    text_parts = " ".join(c for c in contents if isinstance(c, str))
                    if "Tổng số cảnh: 3" in text_parts:
                        return {
                            "image_prompt": "Giữ nguyên mẫu, mặc đầm đen cổ vuông sang trọng.",
                            "scenes": [
                                "Cảnh 1: Mẫu bước tới mỉm cười, nói giọng Bắc chuẩn: \"Mẫu đầm lụa đen này mặc lên gọn eo lắm luôn!\"",
                                "Cảnh 2: Mẫu xoay nhẹ khoe cổ vuông và độ rủ mềm mại của vải lụa.",
                                "Cảnh 3: Mẫu dừng trước gương, giơ tay giới thiệu giỏ hàng góc trái.",
                            ],
                        }
                    return {
                        "image_prompt": "Giữ nguyên mẫu, mặc đầm đen cổ vuông không thoại.",
                        "scenes": ["Mẫu bước tự tin khoe form đầm đen, không nói chuyện, không mấp máy miệng."],
                    }

                with patch.object(svc_mod, "_call_gemini_json", side_effect=fake_gemini_json):
                    r_desc = client.post(
                        "/api/affiliate/ai/describe-product",
                        json={"garment_path": "garments/dam_den.png", "auto_save": True},
                    )
                    self.assertEqual(r_desc.status_code, 200)
                    self.assertIn("Váy lụa đen", r_desc.json()["info"])
                    self.assertIn("Váy lụa đen", svc_mod.get_product_info("garments/dam_den.png"))

                    # 5. AI generate prompts: spoken + 5s/scene x 3 scenes + auto-lookup product_info from garment_path!
                    r_gen_spoken = client.post(
                        "/api/affiliate/ai/generate-prompts",
                        json={
                            "garment_path": "garments/dam_den.png",
                            "clip_seconds": 5,
                            "scene_count": 3,
                            "speech_mode": "spoken",
                            "character_voice": chosen_voice,
                        },
                    )
                    self.assertEqual(r_gen_spoken.status_code, 200)
                    gen_sp = r_gen_spoken.json()
                    self.assertEqual(gen_sp["clip_seconds"], 5)
                    self.assertEqual(gen_sp["scene_count"], 3)
                    self.assertEqual(gen_sp["speech_mode"], "spoken")
                    self.assertEqual(gen_sp["character_voice"], chosen_voice)
                    self.assertEqual(len(gen_sp["scenes"]), 3)
                    self.assertIn("Váy lụa đen", gen_sp["used_product_info"])
                    # Verify prompt sent to Gemini includes voice & spoken instructions & saved product info
                    prompt_str = " ".join(c for c in captured_calls[-1]["contents"] if isinstance(c, str))
                    self.assertIn("REVIEW CÓ NÓI", prompt_str)
                    self.assertIn(chosen_voice, prompt_str)
                    self.assertIn("Váy lụa đen", prompt_str)
                    self.assertIn("mỗi cảnh dài ĐÚNG 5 giây", prompt_str)

                    # 6. Verify calibrated UGC word budgets across 3s..15s & auto-calibration pass
                    self.assertEqual(svc_mod._estimate_spoken_vi_word_budget(3)[:2], (13, 17))
                    self.assertEqual(svc_mod._estimate_spoken_vi_word_budget(8)[:2], (34, 40))
                    min_15, max_15, _ = svc_mod._estimate_spoken_vi_word_budget(15)
                    self.assertEqual((min_15, max_15), (64, 74))
                    self.assertIn("male voice", svc_mod._describe_voice_for_audio_block("Algenib — Nam, trầm khàn, tông thấp"))
                    self.assertNotIn("Algenib", svc_mod._describe_voice_for_audio_block("Algenib — Nam, trầm khàn, tông thấp"))

                    vi_68 = " ".join(["chất", "vải", "mềm", "mát", "tôn", "dáng", "đẹp", "lắm"] * 8 + ["bấm", "giỏ", "hàng", "nhé"])
                    expand_calls: list[str] = []

                    def fake_expand_flow(*, contents, schema, purpose):
                        expand_calls.append(purpose)
                        if "Expand" in purpose:
                            return {
                                "image_prompt": "Giữ nguyên mẫu, mặc đầm đen.",
                                "scenes": [f'Raw, unedited 15-second vertical 9:16 candid UGC video... Audio: Brisk pace. Spoken dialogue (Vietnamese): "{vi_68}"'],
                            }
                        return {
                            "image_prompt": "Giữ nguyên mẫu, mặc đầm đen.",
                            "scenes": ['Raw, unedited 15-second vertical 9:16 candid UGC video... Spoken dialogue (Vietnamese): "Mẫu đầm đen này mặc đẹp lắm."'],
                        }

                    with patch.object(svc_mod, "_call_gemini_json", side_effect=fake_expand_flow):
                        r_exp = client.post(
                            "/api/affiliate/ai/generate-prompts",
                            json={
                                "garment_path": "garments/dam_den.png",
                                "clip_seconds": 15,
                                "scene_count": 1,
                                "speech_mode": "spoken",
                                "character_voice": chosen_voice,
                            },
                        )
                        self.assertEqual(r_exp.status_code, 200)
                        self.assertEqual(expand_calls, ["Affiliate Generate Prompts", "Affiliate Expand Spoken Prompts"])
                        wc = svc_mod._count_spoken_vi_words(r_exp.json()["scenes"][0])
                        self.assertGreaterEqual(wc, min_15)
                        self.assertLessEqual(wc, max_15)

                    # 7. AI generate prompts: silent + 3s/scene x 1 scene
                    r_gen_silent = client.post(
                        "/api/affiliate/ai/generate-prompts",
                        json={
                            "garment_path": "garments/dam_den.png",
                            "clip_seconds": 3,
                            "scene_count": 1,
                            "speech_mode": "silent",
                        },
                    )
                    self.assertEqual(r_gen_silent.status_code, 200)
                    self.assertEqual(r_gen_silent.json()["speech_mode"], "silent")
                    self.assertEqual(r_gen_silent.json()["clip_seconds"], 3)
                    prompt_silent = " ".join(c for c in captured_calls[-1]["contents"] if isinstance(c, str))
                    self.assertIn("REVIEW KHÔNG NÓI", prompt_silent)

                # 7. Deleting garment removes its product_info entry cleanly
                r_del = client.delete("/api/affiliate/file/garments/dam_den.png")
                self.assertEqual(r_del.status_code, 200)
                self.assertEqual(svc_mod.get_product_info("garments/dam_den.png"), "")

    def test_local_five_features_ui(self):
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            root = Path(tmp)
            for name in ("local_affiliate_service.py", "local_affiliate_router.py", "local_affiliate_server.py", "local_ui.html"):
                shutil.copy(ROOT / name, root / name)
            config = root / "assets" / "config"
            config.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / "assets" / "config" / "flow_custom_workflow.json", config)

            sample_dir = root / "samples"
            sample_dir.mkdir()
            for fn in ("model_a.png", "dress_red.png"):
                (sample_dir / fn).write_bytes(TINY_PNG)

            with patch.dict(sys.modules), patch.object(sys, "path", [str(root), *sys.path]), patch.dict(os.environ, HOME=str(root)):
                for mod in ("local_affiliate_service", "local_affiliate_router", "local_affiliate_server"):
                    sys.modules.pop(mod, None)
                import local_affiliate_service as svc_mod
                from local_affiliate_server import app

                queue_path = Path(svc_mod.QUEUE_PATH)
                svc_mod.affiliate_queue_service.start = lambda: {"status": "started"}

                def fake_gemini_json(*, contents, schema, purpose):
                    text_parts = " ".join(c for c in contents if isinstance(c, str))
                    if "Describe" in purpose:
                        return {"info": "Váy đỏ dáng suông thanh lịch, chất vải mềm nhẹ."}
                    n = 2 if "Tổng số cảnh: 2" in text_parts else 1
                    scenes = [
                        f"AI Cảnh {i + 1}: Người mẫu giới thiệu váy đỏ nổi bật."
                        for i in range(n)
                    ]
                    return {"image_prompt": "AI Ghép mẫu mặc váy đỏ tự nhiên.", "scenes": scenes}

                with patch.object(svc_mod, "_call_gemini_json", side_effect=fake_gemini_json):
                    sock = socket.socket()
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]
                    server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
                    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
                    thread.start()

                    browser = pw.chromium.launch(channel="chromium", headless=True)
                    page = browser.new_page(viewport={"width": 1280, "height": 800})
                    errors: list[str] = []
                    page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
                    page.on(
                        "console",
                        lambda msg: errors.append(f"console.error: {msg.text} ({msg.location.get('url', '')})")
                        if msg.type == "error" and not msg.location.get("url", "").endswith("/favicon.ico")
                        else None,
                    )
                    try:
                        page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
                        page.click("#btnModeCustomMain")
                        page.click('#customMainTaskTypeGroup button[data-val="full_video"]')

                        # Upload model + upload garment WITH product info via modal
                        page.set_input_files('#dzModel input[type="file"]', str(sample_dir / "model_a.png"))
                        page.wait_for_function("document.getElementById('lblModelSelected').textContent.includes('model_a.png')")

                        # Upload garment via dropzone/input -> center popup asks for product info -> save!
                        page.set_input_files('#dzGarment input[type="file"]', str(sample_dir / "dress_red.png"))
                        page.wait_for_selector("#garmentInfoPromptDialog[open]")
                        page.fill('#garmentPromptList textarea.garment-prompt-ta', "Váy đỏ dự tiệc vải lụa cao cấp, tôn eo, giá 399k")
                        page.click("#btnSaveGarmentPromptDlg")
                        page.wait_for_selector("#garmentInfoPromptDialog", state="hidden")
                        page.wait_for_function("document.getElementById('fashionProductInfo').value.includes('399k')")
                        self.assertEqual(page.locator("#garmentImageGrid .tile-info-badge").count(), 1)

                        # Feature 3 & 4: Spoken review mode reveals character voice select
                        self.assertFalse(page.locator("#fashionVoiceWrap").is_visible())
                        page.click('#fashionSpeechModeGroup button[data-val="spoken"]')
                        self.assertTrue(page.locator("#fashionVoiceWrap").is_visible())

                        # Feature 5: Arbitrary 5s per scene -> buttons become 5s, 10s, 15s, 20s
                        page.select_option("#customMainClipSec", "5")
                        durs_5s = page.eval_on_selector_all(
                            "#fashionDurGroup button.choice-card",
                            "els => els.map(e => e.dataset.val)",
                        )
                        self.assertEqual(durs_5s, ["5s", "10s", "15s", "20s"])
                        page.click('#fashionDurGroup button[data-val="10s"]')

                        # Feature 2: Gemini Prompt Generator populates image prompt + 2 scene prompts AND renders live timeline
                        page.click("#btnFashionGenPrompts")
                        page.wait_for_function("document.getElementById('fashionImagePrompt').value.includes('AI Ghép mẫu')")
                        self.assertIn("AI Cảnh 1", page.input_value("#fashionScenePrompt_0"))
                        self.assertIn("AI Cảnh 2", page.input_value("#fashionScenePrompt_1"))
                        self.assertTrue(page.locator("#fashionAiTimeline").is_visible())
                        self.assertTrue(page.locator("#fashionAiTimeline.is-done").is_visible())
                        self.assertEqual(page.locator("#fashionAiTimelineBar").evaluate("el => el.value"), 100)
                        self.assertIn("Xong trong", page.text_content("#fashionAiTimelineTime") or "")
                        self.assertEqual(page.locator("#fashionAiTimelineSteps .ai-step.is-done").count(), 4)

                        # Switch to Tab 2 (1280x800) -> ZERO horizontal overflow!
                        page.click('button[data-tab="batch"]')
                        page.wait_for_selector("#tab-batch:not(.hidden)")
                        no_overflow_1280 = page.evaluate(
                            "() => { const w = document.getElementById('batchPreviewWrap'); return w.scrollWidth <= w.clientWidth + 1; }"
                        )
                        self.assertTrue(no_overflow_1280, "Tab 2 Sheet should fit 1280px viewport without horizontal overflow")

                        # Feature 1 in Tab 2: selecting dress_red.png auto-fills Thông tin SP!
                        row1 = page.locator("#batchPreviewBody tr[data-row-id]").first
                        row1.locator('[data-row-action="model"]').select_option("models/model_a.png")
                        row1.locator('[data-row-action="garment"]').select_option("garments/dress_red.png")
                        self.assertIn("399k", row1.locator('[data-row-action="productInfo"]').input_value())

                        # Feature 5 in Tab 2: set row clipSeconds = 6 -> duration options become 6s, 12s, 18s, 24s
                        row1.locator('[data-row-action="clipSeconds"]').select_option("6")
                        row_dur_vals = row1.locator('[data-row-action="duration"] option').evaluate_all(
                            "els => els.map(o => o.value)"
                        )
                        self.assertEqual(row_dur_vals, ["6s", "12s", "18s", "24s"])
                        row1.locator('[data-row-action="duration"]').select_option("12s")

                        # Feature 3 & 4 in Tab 2: Defaults bar speechMode=spoken + Apply -> speech pill updates
                        page.select_option("#sheetDefaultSpeechMode", "spoken")
                        page.click("#btnSheetApplyDefaults")
                        # Re-set clipSeconds=6 & 12s after apply defaults (defaults had 5s from Tab 1 settings)
                        row1.locator('[data-row-action="clipSeconds"]').select_option("6")
                        row1.locator('[data-row-action="duration"]').select_option("12s")
                        self.assertIn("Có nói", row1.locator(".sheet-speech-pill").text_content() or "")

                        # Feature 2 in Tab 2: click per-row ✨ AI Prompt button -> updates Tab 2 Gemini timeline
                        row1.locator('button[data-row-action="ai_gen_prompt"]').click()
                        page.wait_for_function(
                            "() => document.querySelector('#batchPreviewBody textarea[data-row-action=\"motionPrompt\"]').value.includes('AI Cảnh 2')"
                        )
                        self.assertTrue(page.locator("#batchAiTimeline.is-done").is_visible())
                        self.assertEqual(page.locator("#batchAiTimelineBar").evaluate("el => el.value"), 100)

                        # Submit & verify persisted queue record has all 5 new fields!
                        page.click("#btnBatchSubmitQueue")
                        page.wait_for_selector("#tab-queue:not(.hidden)")
                        persisted = json.loads(queue_path.read_text(encoding="utf-8"))
                        self.assertEqual(len(persisted), 1)
                        job = persisted[0]
                        self.assertEqual(job["flow_video_clip_seconds"], 6)
                        self.assertEqual(job["duration"], "12s")
                        self.assertEqual(job["speech_mode"], "spoken")
                        self.assertTrue(bool(job["character_voice"]))
                        self.assertIn("399k", job["product_info"])
                        self.assertEqual(len(job["video_scene_prompts"]), 2)
                        self.assertEqual(errors, [])
                    finally:
                        browser.close()
                        server.should_exit = True
                        thread.join(timeout=5)
                        sock.close()

    def test_flow_select_voice_from_add_menu_virtual_scroll(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from modules.automation import flow_custom_runner as flow

        self.assertEqual(flow.extract_flow_voice_name("Achernar — Nữ, dịu nhẹ, tông cao"), "Achernar")
        self.assertEqual(flow.extract_flow_voice_name("zephyr"), "Zephyr")
        self.assertEqual(flow.extract_flow_voice_name("__none__"), "")
        self.assertEqual(flow.extract_flow_voice_name(""), "")

        # Exact DOM structure from Google Flow's '+' add menu with virtual-scrolled 'Giọng nói' list
        voice_menu_html = """<!doctype html><html><body>
        <div class="prompt-box-content">
          <flow-base-prompt-box>
            <div class="leading-items" id="attachedChips"></div>
            <button type="button" aria-haspopup="true" class="add-menu-trigger"
                    aria-label="Thêm thành phần vào ô nhập câu lệnh" aria-expanded="false">
              <mat-icon>add</mat-icon>
            </button>
          </flow-base-prompt-box>
        </div>
        <div id="addMenuPopup" style="display:none;gap:12px;border:1px solid #ccc;padding:8px">
          <flow-add-menu-side-nav>
            <mat-nav-list role="tablist" aria-label="Di chuyển theo danh mục">
              <mat-list-item role="tab" class="side-nav-list-item side-nav-list-item-active" aria-selected="true" data-tab="all" style="cursor:pointer;display:block;padding:6px">
                <mat-icon>dashboard</mat-icon>
                <span class="side-nav-list-item-title">Tất cả</span>
              </mat-list-item>
              <mat-list-item role="tab" class="side-nav-list-item" aria-selected="false" data-tab="voice" style="cursor:pointer;display:block;padding:6px">
                <mat-icon>voice_selection</mat-icon>
                <span class="side-nav-list-item-title">Giọng nói</span>
              </mat-list-item>
            </mat-nav-list>
          </flow-add-menu-side-nav>
          <flow-add-menu-asset-list>
            <cdk-virtual-scroll-viewport role="listbox" aria-label="Danh sách thành phần"
                class="cdk-virtual-scroll-viewport asset-list-viewport" aria-multiselectable="true"
                style="display:block;height:240px;width:280px;overflow-y:auto;position:relative">
              <div class="cdk-virtual-scroll-content-wrapper" id="assetWrapper" style="position:absolute;top:0;left:0;right:0;transform:translateY(0px)"></div>
              <div class="cdk-virtual-scroll-spacer" id="assetSpacer" style="height:1440px"></div>
            </cdk-virtual-scroll-viewport>
          </flow-add-menu-asset-list>
        </div>
        <script>
          const VOICES = [
            ['Achernar', 'Female, soft, high pitch'],
            ['Achird', 'Male, friendly, mid pitch'],
            ['Algenib', 'Male, gravelly, low pitch'],
            ['Algieba', 'Male, easy-going, mid-low pitch'],
            ['Alnilam', 'Male, firm, mid-low pitch'],
            ['Aoede', 'Female, breezy, mid pitch'],
            ['Autonoe', 'Female, bright, mid pitch'],
            ['Callirrhoe', 'Female, easy-going, mid pitch'],
            ['Charon', 'Male, informative, lower pitch'],
            ['Despina', 'Female, smooth, mid pitch'],
            ['Enceladus', 'Male, breathy, lower pitch'],
            ['Erinome', 'Female, clear, mid pitch'],
            ['Fenrir', 'Male, excitable, younger pitch'],
            ['Gacrux', 'Female, mature, mid pitch'],
            ['Iapetus', 'Male, clear, mid-low pitch'],
            ['Kore', 'Female, firm, mid pitch'],
            ['Laomedeia', 'Female, upbeat, mid pitch'],
            ['Leda', 'Female, youthful, mid-high pitch'],
            ['Orus', 'Male, firm, lower pitch'],
            ['Puck', 'Male, upbeat, mid pitch'],
            ['Pulcherrima', 'Female, forward, mid pitch'],
            ['Rasalgethi', 'Male, informative, mid pitch'],
            ['Sadachbia', 'Male, lively, lower pitch'],
            ['Sadaltager', 'Male, knowledgeable, mid pitch'],
            ['Schedar', 'Male, even, mid-low pitch'],
            ['Sulafat', 'Female, warm, mid pitch'],
            ['Umbriel', 'Male, easy-going, lower pitch'],
            ['Vindemiatrix', 'Female, gentle, mid pitch'],
            ['Zephyr', 'Female, bright, high pitch'],
            ['Zubenelgenubi', 'Male, casual, mid-low pitch'],
          ];
          const popup = document.getElementById('addMenuPopup');
          const trig = document.querySelector('.add-menu-trigger');
          const vp = document.querySelector('.asset-list-viewport');
          const wrapper = document.getElementById('assetWrapper');
          const chips = document.getElementById('attachedChips');
          let activeTab = 'all';
          window.__attachedVoices = [];

          function renderSlice() {
            wrapper.innerHTML = '';
            if (activeTab !== 'voice') {
              wrapper.style.transform = 'translateY(0px)';
              wrapper.innerHTML = '<div class="asset-item-container"><button type="button" role="option" class="asset-item"><span class="asset-title">Ready_IMG_0227.jpg</span></button></div>';
              return;
            }
            // Virtual scroll (exact Angular CDK model): render 10 items around scrollTop & translateY to real offset
            const startIdx = Math.max(0, Math.min(VOICES.length - 10, Math.floor(vp.scrollTop / 48)));
            wrapper.style.transform = `translateY(${startIdx * 48}px)`;
            const slice = VOICES.slice(startIdx, startIdx + 10);
            for (const [name, desc] of slice) {
              const c = document.createElement('div');
              c.className = 'asset-item-container';
              c.style.height = '48px';
              const btn = document.createElement('button');
              btn.type = 'button';
              btn.setAttribute('role', 'option');
              btn.className = 'asset-item';
              btn.setAttribute('aria-selected', 'false');
              btn.innerHTML = `<flow-add-menu-asset-item><div class="asset-thumbnail asset-thumbnail-voice"><mat-icon class="voice-icon">voice_selection</mat-icon></div><div class="asset-text"><span class="asset-title">${name}</span><span class="asset-description">${desc}</span></div></flow-add-menu-asset-item>`;
              btn.addEventListener('dblclick', () => {
                btn.setAttribute('aria-selected', 'true');
                window.__attachedVoices.push(name);
                const chip = document.createElement('span');
                chip.className = 'voice-chip';
                chip.textContent = name;
                chips.appendChild(chip);
              });
              c.appendChild(btn);
              wrapper.appendChild(c);
            }
          }

          trig.addEventListener('click', () => {
            const open = popup.style.display === 'none';
            popup.style.display = open ? 'flex' : 'none';
            trig.setAttribute('aria-expanded', open ? 'true' : 'false');
            if (open) renderSlice();
          });
          document.querySelectorAll('flow-add-menu-side-nav mat-list-item[role="tab"]').forEach(t => {
            t.addEventListener('click', () => {
              activeTab = t.dataset.tab;
              document.querySelectorAll('flow-add-menu-side-nav mat-list-item[role="tab"]').forEach(o => {
                const on = o === t;
                o.setAttribute('aria-selected', on ? 'true' : 'false');
                o.classList.toggle('side-nav-list-item-active', on);
              });
              vp.scrollTop = 0;
              renderSlice();
            });
          });
          vp.addEventListener('scroll', renderSlice);
          document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') { popup.style.display = 'none'; trig.setAttribute('aria-expanded', 'false'); }
          });
        </script>
        </body></html>"""

        logs: list[tuple[str, str]] = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chromium", headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            try:
                page.set_content(voice_menu_html)

                # 1. Pick top-of-list voice 'Achernar' -> opens '+', clicks 'Giọng nói', double-clicks 'Achernar'
                picked1 = flow._pw_select_flow_voice(
                    page,
                    "Achernar — Nữ, dịu nhẹ, tông cao",
                    step_delay_sec=0.0,
                    timeout_sec=10.0,
                    log_progress=lambda s, m: logs.append((s, m)),
                    check_abort=lambda: None,
                )
                self.assertEqual(picked1, "Achernar")
                self.assertEqual(page.evaluate("window.__attachedVoices"), ["Achernar"])
                self.assertFalse(page.locator("#addMenuPopup").is_visible())

                # 2. Pick bottom-of-list virtual-scrolled voice 'Zephyr' -> scrolls CDK viewport & double-clicks 'Zephyr'
                picked2 = flow._pw_select_flow_voice(
                    page,
                    "Zephyr — Nữ, trong trẻo tươi sáng, tông cao",
                    step_delay_sec=0.0,
                    timeout_sec=10.0,
                    log_progress=lambda s, m: logs.append((s, m)),
                    check_abort=lambda: None,
                )
                self.assertEqual(picked2, "Zephyr")
                self.assertEqual(page.evaluate("window.__attachedVoices"), ["Achernar", "Zephyr"])

                # 3. Ensure switching back to 'Tất cả' tab works before image selection
                flow._pw_ensure_add_menu_open(page, lambda: None)
                flow._pw_ensure_all_assets_tab(page, lambda: None)
                self.assertEqual(
                    page.get_attribute('mat-list-item[data-tab="all"]', "aria-selected"),
                    "true",
                )
            finally:
                browser.close()

    def test_spoken_prompt_anti_stutter_rules_and_calibration(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import local_affiliate_service as svc

        self.assertEqual(svc._estimate_spoken_vi_word_budget(3)[2], "1 câu ngắn")
        self.assertIn("14–22", svc._estimate_spoken_vi_word_budget(8)[2])
        self.assertIn("15–22", svc._estimate_spoken_vi_word_budget(15)[2])

        runon_scene = (
            'Vertical 9:16, model smiles, touches sleeve fabric, and turns 45 degrees to show the fit. '
            'Audio: natural young Vietnamese female voice, high pitch, continuous speech, accurate lip-sync. '
            'Spoken dialogue (Vietnamese): "Chào mọi người nha, hôm nay mình sẽ giới thiệu chiếc áo thun nam màu đỏ đô '
            'với chất vải sớ gỗ cực kỳ lạ mắt và ấn tượng này nhé. Điểm cộng lớn nhất chính là chất liệu cotton cao cấp '
            'nên khi sờ vào cảm giác rất mềm mịn, thoáng mát và co giãn cực tốt luôn đó ạ. Phom áo suông vừa vặn giúp tôn dáng người mặc."'
        )
        self.assertGreater(svc._max_spoken_sentence_words(runon_scene), 26)
        sanitized = svc._sanitize_spoken_audio_phrases(runon_scene)
        self.assertNotIn("continuous speech", sanitized.lower())
        self.assertIn("brief breath pauses between sentences", sanitized.lower())

        crisp_scene = (
            'Vertical 9:16, starting directly from the reference image, the model smiles warmly and lightly brushes the chest fabric. '
            'Midway through, she turns slightly sideways to highlight the relaxed fit and clean shoulder line. '
            'She finishes facing the camera with an open gesture. '
            'Audio: natural conversational young Vietnamese female voice, clear natural pacing with brief breath pauses between sentences, no repeated words, no background music. '
            'Spoken dialogue (Vietnamese): "Chào mọi người nha, hôm nay mình lên mẫu áo thun đỏ đô cực đẹp này. '
            'Chất vải cotton sớ gỗ sờ vào mềm mịn, thoáng mát và thấm hút mồ hôi rất tốt. '
            'Độ co giãn đàn hồi nhẹ nên mặc vận động cả ngày vẫn thoải mái. '
            'Phom áo suông gọn gàng giúp tôn dáng và rất dễ phối đồ đi làm hay đi chơi."'
        )
        self.assertLessEqual(svc._max_spoken_sentence_words(crisp_scene), 22)
        self.assertTrue(64 <= svc._count_spoken_vi_words(crisp_scene) <= 74)

        calls: list[str] = []

        def fake_gemini_json(*, contents, schema, purpose):
            calls.append(purpose)
            if len(calls) == 1:
                prompt_text = "\n".join(c for c in contents if isinstance(c, str))
                self.assertIn("TUYỆT ĐỐI KHÔNG dùng cụm `continuous speech`", prompt_text)
                self.assertIn("14–22 tiếng", prompt_text)
                return {"image_prompt": "Ghép áo thun đỏ đô lên mẫu.", "scenes": [runon_scene]}
            cal_text = "\n".join(c for c in contents if isinstance(c, str))
            self.assertIn("kéo dài tới", cal_text)
            return {"image_prompt": "Ghép áo thun đỏ đô lên mẫu.", "scenes": [crisp_scene]}

        events: list[dict] = []
        with patch.object(svc, "_call_gemini_json", side_effect=fake_gemini_json):
            out = svc.generate_affiliate_prompts_with_gemini(
                product_info="Áo thun đỏ đô cotton sớ gỗ mềm mát, co giãn, phom suông",
                clip_seconds=15,
                scene_count=1,
                speech_mode="spoken",
                character_voice="Achernar — Nữ, dịu nhẹ, tông cao",
                progress_cb=lambda ev: events.append(ev),
            )
        self.assertEqual(calls, ["Affiliate Generate Prompts", "Affiliate Expand Spoken Prompts"])
        self.assertEqual(len(out["scenes"]), 1)
        self.assertNotIn("continuous speech", out["scenes"][0].lower())
        self.assertLessEqual(svc._max_spoken_sentence_words(out["scenes"][0]), 22)
        stages = [e.get("stage") for e in events]
        self.assertEqual(stages, ["prepare", "generate", "calibrate", "done"])
        self.assertEqual(events[-1]["pct"], 100)
        self.assertIn("elapsed_sec", out)
        self.assertTrue(out["calibrated"])

        # Auto-voice (`""` or `"__none__"`) must NOT fall back to Achernar female voice, and must require on-camera lip-sync
        captured_prompts: list[str] = []

        def fake_auto_voice(*, contents, schema, purpose):
            captured_prompts.append("\n".join(c for c in contents if isinstance(c, str)))
            return {"image_prompt": "Ghép áo lên mẫu.", "scenes": [crisp_scene]}

        with patch.object(svc, "_call_gemini_json", side_effect=fake_auto_voice):
            out_auto = svc.generate_affiliate_prompts_with_gemini(
                product_info="Áo thun đỏ đô cotton sớ gỗ",
                clip_seconds=15,
                scene_count=1,
                speech_mode="spoken",
                character_voice="__none__",
            )
        self.assertEqual(out_auto["character_voice"], "")
        self.assertTrue(captured_prompts)
        self.assertNotIn("Achernar", captured_prompts[0])
        self.assertIn("giới tính và độ tuổi thật của nhân vật trong Ảnh 1", captured_prompts[0])
        self.assertIn("on-camera direct speech", captured_prompts[0])
        self.assertIn("NOT silently smiling with off-screen voiceover", captured_prompts[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
