from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from apps.creator_youtube import config as yt_cfg
from apps.creator_youtube.youtube_crawler import crawl_youtube_shorts


class YouTubeShortsConfigAndCrawlerTests(unittest.TestCase):
    def test_normalize_youtube_shorts_url_handles_all_channel_formats(self):
        self.assertEqual(
            yt_cfg.normalize_youtube_shorts_url("@KenhTest"),
            ("https://www.youtube.com/@KenhTest/shorts", "@KenhTest"),
        )
        self.assertEqual(
            yt_cfg.normalize_youtube_shorts_url("https://youtube.com/@KenhTest/videos?sub_confirmation=1"),
            ("https://www.youtube.com/@KenhTest/shorts", "@KenhTest"),
        )
        self.assertEqual(
            yt_cfg.normalize_youtube_shorts_url("https://www.youtube.com/channel/UC1234567890"),
            ("https://www.youtube.com/channel/UC1234567890/shorts", "UC1234567890"),
        )
        self.assertEqual(
            yt_cfg.normalize_youtube_shorts_url("youtube.com/c/TinTuc24h/shorts"),
            ("https://www.youtube.com/c/TinTuc24h/shorts", "TinTuc24h"),
        )
        with self.assertRaises(ValueError):
            yt_cfg.normalize_youtube_shorts_url("https://www.youtube.com/watch?v=abc123")
        with self.assertRaises(ValueError):
            yt_cfg.normalize_youtube_shorts_url("https://facebook.com/vtv24")

    def test_crawl_youtube_shorts_filters_six_month_window_and_stops_early(self):
        now = datetime.now(yt_cfg.VN_TZ)
        d_recent = (now - timedelta(days=15)).strftime("%Y%m%d")
        d_mid = (now - timedelta(days=140)).strftime("%Y%m%d")
        d_old = (now - timedelta(days=220)).strftime("%Y%m%d")

        fake_entries = [
            {"id": "vid_1", "title": "Short mới 15 ngày", "duration": 32},
            {"id": "vid_2", "title": "Short 140 ngày", "duration": 45},
            {"id": "vid_priv", "title": "[Private video]", "duration": 20},
            {"id": "vid_old_1", "title": "Cũ 1", "duration": 30},
            {"id": "vid_old_2", "title": "Cũ 2", "duration": 30},
            {"id": "vid_old_3", "title": "Cũ 3", "duration": 30},
            {"id": "vid_never_probed", "title": "Không cần quét tới", "duration": 30},
        ]
        probed_urls: list[str] = []

        def fake_flat(_url, _max_scan):
            return {"channel": "Kenh Demo Shorts", "entries": fake_entries}

        def fake_probe(url):
            probed_urls.append(url)
            if "vid_1" in url:
                return {"upload_date": d_recent, "duration": 32, "description": "Mô tả 1"}
            if "vid_2" in url:
                return {"upload_date": d_mid, "duration": 45, "description": "Mô tả 2"}
            return {"upload_date": d_old, "duration": 30}

        res = crawl_youtube_shorts(
            "https://www.youtube.com/@DemoShorts",
            lookback_days=180,
            flat_extract_fn=fake_flat,
            probe_fn=fake_probe,
        )
        self.assertEqual(res["channel_name"], "Kenh Demo Shorts")
        self.assertEqual([it["video_id"] for it in res["items"]], ["vid_1", "vid_2"])
        # Stopped after 3 consecutive Shorts older than 180 days
        self.assertFalse(any("vid_never_probed" in u for u in probed_urls))

        # Skipping already-processed IDs avoids probing them altogether
        probed_urls.clear()
        res_skip = crawl_youtube_shorts(
            "https://www.youtube.com/@DemoShorts",
            lookback_days=180,
            skip_video_ids={"vid_1"},
            flat_extract_fn=fake_flat,
            probe_fn=fake_probe,
        )
        self.assertEqual([it["video_id"] for it in res_skip["items"]], ["vid_2"])
        self.assertFalse(any("vid_1" in u for u in probed_urls))

    def test_parse_html_short_meta_extracts_date_and_duration_fast(self):
        from apps.creator_youtube.youtube_crawler import _parse_html_short_meta

        sample_html = (
            '<html><head>'
            '<meta name="title" content="Tin nóng 3 phút &amp; bản tin">'
            '<meta name="description" content="Mô tả ngắn">'
            '<meta itemprop="duration" content="PT1M12S">'
            '</head><body>'
            '{"publishDate":"2026-12-05","lengthSeconds":"72","viewCount":"12500"}'
            '</body></html>'
        )
        meta = _parse_html_short_meta(sample_html)
        self.assertEqual(meta["upload_date"], "20261205")
        self.assertEqual(meta["duration"], 72.0)
        self.assertEqual(meta["title"], "Tin nóng 3 phút & bản tin")
        self.assertEqual(meta["view_count"], 12500)

    def test_count_based_batch_skips_10_old_and_takes_next_20_without_duplicates(self):
        # Simulate channel with 40 Shorts: first 10 already done yesterday, today user requests 20 NEW ones
        fake_entries = [
            {"id": f"vid_{i:02d}", "title": f"Short #{i}", "duration": 35}
            for i in range(1, 41)
        ]
        old_history = [
            {"video_id": f"vid_{i:02d}", "target_channel": "Adsupnews", "status": "done"}
            for i in range(1, 11)
        ]
        skip_ids = yt_cfg.collect_processed_youtube_video_ids(
            distribution_mode="round_robin",
            history=old_history,
            ledger_path="/nonexistent/ledger.jsonl",
        )
        self.assertEqual(len(skip_ids), 10)

        probed_ids: list[str] = []

        def fake_flat(_url, _max_scan):
            return {"channel": "Tin nhanh 3 phut", "entries": fake_entries}

        def fake_probe(url):
            vid = url.rsplit("/", 1)[-1]
            probed_ids.append(vid)
            # Even very old Shorts (> 1 year) are included when lookback_days == 0 (count-only mode)
            return {"upload_date": "20240115", "duration": 35}

        res = crawl_youtube_shorts(
            "https://www.youtube.com/@TINNHANH3PHUT/shorts",
            lookback_days=0,
            max_scan=60,
            max_items=20,
            skip_video_ids=skip_ids,
            flat_extract_fn=fake_flat,
            probe_fn=fake_probe,
        )
        got_ids = [it["video_id"] for it in res["items"]]
        self.assertEqual(res["skipped_known_count"], 10)
        self.assertEqual(len(got_ids), 20)
        self.assertEqual(got_ids[0], "vid_11")
        self.assertEqual(got_ids[-1], "vid_30")
        # Zero old videos (vid_01..vid_10) were ever probed or returned!
        self.assertTrue(all(v not in skip_ids for v in got_ids))
        self.assertTrue(all(v not in skip_ids for v in probed_ids))

    def test_round_robin_distributes_evenly_across_all_channels(self):
        channels = ["Adsupnews", "adsup_sport", "gbn.car.24h"]
        counts: dict[str, int] = {}
        cursor = 0
        assigned: list[str] = []
        for _ in range(12):
            ch, cursor = yt_cfg.select_next_round_robin_channel(channels, cursor, counts)
            assigned.append(ch)
            counts[ch.lower()] = counts.get(ch.lower(), 0) + 1
        self.assertEqual(counts["adsupnews"], 4)
        self.assertEqual(counts["adsup_sport"], 4)
        self.assertEqual(counts["gbn.car.24h"], 4)

    def test_history_dedup_differs_for_round_robin_vs_broadcast(self):
        history = [
            {"video_id": "v100", "target_channel": "Adsupnews", "status": "done"},
            {"video_id": "v200", "target_channel": "Adsupnews", "status": "failed"},
        ]
        # round_robin: v100 done anywhere -> skipped for all channels
        self.assertTrue(
            yt_cfg.is_youtube_video_processed("v100", "gbn.car.24h", distribution_mode="round_robin", history=history)
        )
        # broadcast: v100 done on Adsupnews, still ready on gbn.car.24h!
        self.assertTrue(
            yt_cfg.is_youtube_video_processed("v100", "Adsupnews", distribution_mode="broadcast", history=history)
        )
        self.assertFalse(
            yt_cfg.is_youtube_video_processed("v100", "gbn.car.24h", distribution_mode="broadcast", history=history)
        )
        # failed entries can be retried
        self.assertFalse(
            yt_cfg.is_youtube_video_processed("v200", "Adsupnews", distribution_mode="round_robin", history=history)
        )

    def test_plan_balanced_source_quotas_and_interleave_even_distribution(self):
        from apps.creator_youtube.youtube_pipeline import (
            interleave_source_batches,
            plan_balanced_source_quotas,
        )

        # 2 sources with total_limit=20 -> fair 10+10, strictly interleaved S1, S2, S1, S2...
        goal, shares, caps = plan_balanced_source_quotas(
            [{"id": "s1", "max_videos_per_run": 50}, {"id": "s2", "max_videos_per_run": 50}],
            total_limit=20,
        )
        self.assertEqual(goal, 20)
        self.assertEqual(shares, {"s1": 10, "s2": 10})
        self.assertEqual(caps, {"s1": 20, "s2": 20})

        items_map = {
            "s1": [{"video_id": f"a_{i}"} for i in range(15)],
            "s2": [{"video_id": f"b_{i}"} for i in range(15)],
        }
        batch = interleave_source_batches(items_map, ["s1", "s2"], total_limit=20)
        self.assertEqual(len(batch), 20)
        self.assertEqual([sid for sid, _ in batch[:6]], ["s1", "s2", "s1", "s2", "s1", "s2"])
        self.assertEqual(sum(1 for sid, _ in batch if sid == "s1"), 10)
        self.assertEqual(sum(1 for sid, _ in batch if sid == "s2"), 10)

        # 3 sources with total_limit=10 -> 4, 3, 3 interleaved round-robin
        items_3 = {
            "s1": [{"video_id": f"a_{i}"} for i in range(6)],
            "s2": [{"video_id": f"b_{i}"} for i in range(6)],
            "s3": [{"video_id": f"c_{i}"} for i in range(6)],
        }
        batch_3 = interleave_source_batches(items_3, ["s1", "s2", "s3"], total_limit=10)
        self.assertEqual(
            [sid for sid, _ in batch_3],
            ["s1", "s2", "s3", "s1", "s2", "s3", "s1", "s2", "s3", "s1"],
        )

        # Spillover + cross-source video_id dedup: s1 only has 2 unique items, s2 fills remainder to 6
        items_spill = {
            "s1": [{"video_id": "shared_1"}, {"video_id": "a_2"}],
            "s2": [{"video_id": "shared_1"}, {"video_id": "b_1"}, {"video_id": "b_2"}, {"video_id": "b_3"}, {"video_id": "b_4"}],
        }
        batch_spill = interleave_source_batches(items_spill, ["s1", "s2"], total_limit=6)
        self.assertEqual(len(batch_spill), 6)
        self.assertEqual([it["video_id"] for _, it in batch_spill], ["shared_1", "b_1", "a_2", "b_2", "b_3", "b_4"])
        self.assertEqual(sum(1 for sid, _ in batch_spill if sid == "s1"), 2)
        self.assertEqual(sum(1 for sid, _ in batch_spill if sid == "s2"), 4)

    def test_run_youtube_once_multi_source_interleaves_and_recovers_on_skip(self):
        from apps.creator_facebook import fb_pipeline as fb_mod
        from apps.creator_youtube import youtube_pipeline as yt_pipe

        with tempfile.TemporaryDirectory() as tmp:
            sources_path = os.path.join(tmp, "youtube_sources.json")
            history_path = os.path.join(tmp, "youtube_history.json")
            temp_dir = os.path.join(tmp, "temp")

            sources_data = [
                {
                    "id": "yt_s1",
                    "name": "Tin nhanh 3 phut",
                    "channel_url": "https://www.youtube.com/@TINNHANH3PHUT/shorts",
                    "distribution_mode": "round_robin",
                    "target_channels": [],
                    "lookback_days": 0,
                    "max_videos_per_run": 50,
                    "edit_mode": "hook_then_original",
                    "round_robin_cursor": 0,
                    "is_active": True,
                    "owner": "admin",
                },
                {
                    "id": "yt_s2",
                    "name": "Tin nhanh",
                    "channel_url": "https://www.youtube.com/@TINNHANH.OFFICIAL/shorts",
                    "distribution_mode": "round_robin",
                    "target_channels": [],
                    "lookback_days": 0,
                    "max_videos_per_run": 50,
                    "edit_mode": "hook_then_original",
                    "round_robin_cursor": 0,
                    "is_active": True,
                    "owner": "admin",
                },
            ]
            with open(sources_path, "w", encoding="utf-8") as fh:
                json.dump(sources_data, fh)

            crawled_urls: list[str] = []
            rendered_events: list[tuple[str, str, str]] = []

            def fake_crawl(url, **_kwargs):
                crawled_urls.append(url)
                if "TINNHANH3PHUT" in url:
                    return {
                        "channel_name": "Tin nhanh 3 phut",
                        "shorts_url": url,
                        "scanned_total": 5,
                        "skipped_known_count": 0,
                        "items": [
                            {"video_id": "s1_v1", "url": "https://www.youtube.com/shorts/s1_v1", "title": "S1 #1", "duration": 30},
                            {"video_id": "s1_dup", "url": "https://www.youtube.com/shorts/s1_dup", "title": "S1 dup", "duration": 30},
                            {"video_id": "s1_v2", "url": "https://www.youtube.com/shorts/s1_v2", "title": "S1 #2", "duration": 30},
                        ],
                    }
                return {
                    "channel_name": "Tin nhanh",
                    "shorts_url": url,
                    "scanned_total": 5,
                    "skipped_known_count": 0,
                    "items": [
                        {"video_id": "s2_v1", "url": "https://www.youtube.com/shorts/s2_v1", "title": "S2 #1", "duration": 30},
                        {"video_id": "s2_v2", "url": "https://www.youtube.com/shorts/s2_v2", "title": "S2 #2", "duration": 30},
                        {"video_id": "s2_v3", "url": "https://www.youtube.com/shorts/s2_v3", "title": "S2 #3", "duration": 30},
                    ],
                }

            def fake_dl(item, dl_dir):
                os.makedirs(dl_dir, exist_ok=True)
                p = os.path.join(dl_dir, f"{item['video_id']}.mp4")
                with open(p, "wb") as fh:
                    fh.write(b"00")
                return {"path": p, "title": item["title"], "hash": item["video_id"]}

            class FakeFBEngine:
                def _process_one_video(self, *, video, source, on_success=None):
                    vid = video["video_id"]
                    if vid == "s1_dup":
                        return "duplicate"
                    rendered_events.append((source["id"], vid, source["id_tiktok"]))
                    if on_success:
                        on_success(f"https://drive.google.com/{vid}", f"/tmp/{vid}.mp4", 1)
                    return True

            with (
                patch.object(yt_cfg, "SOURCES_PATH", sources_path),
                patch.object(yt_cfg, "HISTORY_PATH", history_path),
                patch.object(yt_pipe, "TEMP_DIR", temp_dir),
                patch.object(yt_pipe, "crawl_youtube_shorts", side_effect=fake_crawl),
                patch.object(yt_pipe, "download_youtube_short", side_effect=fake_dl),
                patch.object(yt_pipe, "extract_transcript_from_media", return_value="loi thoai"),
                patch.object(fb_mod, "FBNewsPipeline", FakeFBEngine),
            ):
                stats = yt_pipe.run_youtube_once(
                    source_ids=["yt_s1", "yt_s2"],
                    limit_override=4,
                    target_channels_override=["Adsupnews", "adsup_sport"],
                )

            self.assertEqual(len(crawled_urls), 2)
            self.assertEqual(stats["success"], 4)
            self.assertEqual(stats["skipped"], 1)
            self.assertEqual(stats["by_source"], {"yt_s1": 2, "yt_s2": 2})
            # Verify interleaved execution and even split across both TikTok target channels
            self.assertEqual(rendered_events[0][0], "yt_s1")
            self.assertEqual(rendered_events[1][0], "yt_s2")
            self.assertEqual(sum(1 for _, _, ch in rendered_events if ch == "Adsupnews"), 2)
            self.assertEqual(sum(1 for _, _, ch in rendered_events if ch == "adsup_sport"), 2)

    def test_cross_process_channel_lease_spreads_parallel_workers_and_blocks_duplicate_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            history_path = os.path.join(tmp, "youtube_history.json")
            channels = ["Adsupnews", "adsup_sport", "gbn.car.24h"]
            with (
                patch.object(yt_cfg, "HISTORY_PATH", history_path),
                patch.object(yt_cfg, "_is_pid_alive", return_value=True),
            ):
                # Worker 1 (pid 1001) claims vid_1 -> gets Adsupnews
                st1, chs1, _ = yt_cfg.claim_youtube_processing_slot(
                    source_id="s1", video_id="vid_1", target_channels=channels, cursor=0, pid=1001
                )
                self.assertEqual((st1, chs1), ("claimed", ["Adsupnews"]))

                # Worker 2 (pid 1002) tries same vid_1 -> blocked as duplicate immediately
                st_dup, chs_dup, _ = yt_cfg.claim_youtube_processing_slot(
                    source_id="s2", video_id="vid_1", target_channels=channels, cursor=0, pid=1002
                )
                self.assertEqual((st_dup, chs_dup), ("duplicate", []))

                # Worker 2 claims vid_2 -> skips busy Adsupnews, immediately gets adsup_sport!
                st2, chs2, _ = yt_cfg.claim_youtube_processing_slot(
                    source_id="s2", video_id="vid_2", target_channels=channels, cursor=0, pid=1002
                )
                self.assertEqual((st2, chs2), ("claimed", ["adsup_sport"]))

                # Worker 3 (pid 1003) claims vid_3 -> skips Adsupnews & adsup_sport, gets gbn.car.24h!
                st3, chs3, _ = yt_cfg.claim_youtube_processing_slot(
                    source_id="s3", video_id="vid_3", target_channels=channels, cursor=0, pid=1003
                )
                self.assertEqual((st3, chs3), ("claimed", ["gbn.car.24h"]))

                # Worker 1 releases vid_1 -> Adsupnews is idle again and chosen first for Worker 4!
                yt_cfg.release_youtube_processing_slot(video_id="vid_1", channels=chs1, pid=1001)
                st4, chs4, _ = yt_cfg.claim_youtube_processing_slot(
                    source_id="s4", video_id="vid_4", target_channels=channels, cursor=0, pid=1004
                )
                self.assertEqual((st4, chs4), ("claimed", ["Adsupnews"]))


class YouTubeShortsApiAndStudioSyncTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from adsup_central_hub.backend.core import auth_service
        from adsup_central_hub.backend.main import app

        self._tmp = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get("HUB_USERS_DB_PATH")
        self._old_secret = os.environ.get("HUB_AUTH_SECRET_PATH")
        os.environ["HUB_USERS_DB_PATH"] = os.path.join(self._tmp.name, "hub_users.json")
        os.environ["HUB_AUTH_SECRET_PATH"] = os.path.join(self._tmp.name, ".hub_auth_secret")
        self._sources_path = os.path.join(self._tmp.name, "youtube_sources.json")
        self._history_path = os.path.join(self._tmp.name, "youtube_history.json")
        self._patches = [
            patch.object(yt_cfg, "SOURCES_PATH", self._sources_path),
            patch.object(yt_cfg, "HISTORY_PATH", self._history_path),
        ]
        for p in self._patches:
            p.start()
        auth_service.ensure_auth_store()
        self.client = TestClient(app)

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        for key, old in (
            ("HUB_USERS_DB_PATH", self._old_db),
            ("HUB_AUTH_SECRET_PATH", self._old_secret),
        ):
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self._tmp.cleanup()

    def test_youtube_crud_distribution_and_edit_studio_sync(self):
        from adsup_central_hub.backend.routers import article as article_router
        from apps.creator_facebook.facebook_pipeline import config as fb_cfg

        login = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        # 1) Create YouTube source targeting ALL channels (default 6 months = 180 days, round_robin, hook_then_original)
        r_create = self.client.post(
            "/api/youtube/sources",
            headers=headers,
            json={
                "channel_url": "https://www.youtube.com/@NguonYTBHay",
                "distribution_mode": "round_robin",
                "target_channels": [],
                "lookback_days": 180,
                "max_videos_per_run": 12,
            },
        )
        self.assertEqual(r_create.status_code, 200, r_create.text)
        src = r_create.json()["source"]
        sid = src["id"]
        self.assertEqual(src["channel_url"], "https://www.youtube.com/@NguonYTBHay/shorts")
        self.assertEqual(src["lookback_days"], 180)
        self.assertEqual(src["edit_mode"], "hook_then_original")
        self.assertEqual(src["target_channels"], [])

        # 2) Verify it immediately appears inside CapCut Edit Studio as hook_then_original and can still be overridden per channel!
        with (
            patch.object(article_router, "PROJECT_ROOT", self._tmp.name),
            patch.object(article_router, "supabase_client", None),
        ):
            r_usage = self.client.get("/api/article/edit-mode-usage/Adsupnews", headers=headers)
            self.assertEqual(r_usage.status_code, 200, r_usage.text)
            yt_tool = next(t for t in r_usage.json()["by_tool"] if t["tool_id"] == "youtube")
            self.assertEqual(yt_tool["count"], 1)
            self.assertIn("@NguonYTBHay", yt_tool["sources"][0]["name"])
            self.assertEqual(yt_tool["sources"][0]["mode_id"], "hook_then_original")

            r_assign = self.client.post(
                "/api/article/apply-edit-mode/Adsupnews",
                headers=headers,
                json={"mode_id": "full_ai_voiceover", "targets": [{"tool_id": "youtube", "source_id": sid}]},
            )
            self.assertEqual(r_assign.status_code, 200, r_assign.text)
            yt_tool_after = next(t for t in r_assign.json()["usage"]["by_tool"] if t["tool_id"] == "youtube")
            self.assertEqual(yt_tool_after["sources"][0]["mode_id"], "full_ai_voiceover")

        # 3) Verify real FFmpeg resolver honors both default (hook_then_original) and Studio per-channel override
        with patch.object(fb_cfg, "PROJECT_ROOT", self._tmp.name):
            resolved_overridden = fb_cfg.resolve_channel_edit_mode(
                {"id": sid, "source_type": "youtube", "edit_mode": "hook_then_original"},
                "Adsupnews",
            )
            resolved_default = fb_cfg.resolve_channel_edit_mode(
                {"id": sid, "source_type": "youtube", "edit_mode": ""},
                "OtherChannel",
            )
        self.assertEqual(resolved_overridden["mode_id"], "full_ai_voiceover")
        self.assertEqual(resolved_default["mode_id"], "hook_then_original")

        # 4) Later, split this YouTube source to only 1 specific channel (`gbn.car.24h`)
        r_put = self.client.put(
            f"/api/youtube/sources/{sid}",
            headers=headers,
            json={"target_channels": ["gbn.car.24h"], "distribution_mode": "broadcast"},
        )
        self.assertEqual(r_put.status_code, 200, r_put.text)
        self.assertEqual(r_put.json()["source"]["target_channels"], ["gbn.car.24h"])
        self.assertEqual(r_put.json()["source"]["distribution_mode"], "broadcast")

        # 5) Delete source
        r_del = self.client.delete(f"/api/youtube/sources/{sid}", headers=headers)
        self.assertEqual(r_del.status_code, 200)
        r_list = self.client.get("/api/youtube/sources", headers=headers)
        self.assertEqual(r_list.json()["total"], 0)

    def test_youtube_start_once_and_start_loop_multi_source_api_and_tenant_guard(self):
        from adsup_central_hub.backend.core import auth_service
        from adsup_central_hub.backend.routers import youtube as yt_router

        login_admin = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        self.assertEqual(login_admin.status_code, 200)
        admin_headers = {"Authorization": f"Bearer {login_admin.json()['token']}"}

        # Create 3 admin sources
        r1 = self.client.post(
            "/api/youtube/sources",
            headers=admin_headers,
            json={"channel_url": "https://www.youtube.com/@NguonMot", "name": "Nguồn Một", "max_videos_per_run": 10},
        )
        r2 = self.client.post(
            "/api/youtube/sources",
            headers=admin_headers,
            json={"channel_url": "https://www.youtube.com/@NguonHai", "name": "Nguồn Hai", "max_videos_per_run": 50},
        )
        r3 = self.client.post(
            "/api/youtube/sources",
            headers=admin_headers,
            json={"channel_url": "https://www.youtube.com/@NguonBa", "name": "Nguồn Ba", "max_videos_per_run": 15},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r3.status_code, 200)
        sid1 = r1.json()["source"]["id"]
        sid2 = r2.json()["source"]["id"]
        sid3 = r3.json()["source"]["id"]

        captured_cmds: list[list[str]] = []
        procs: list[Any] = []
        next_pid = [50000]

        class DummyLiveProc:
            def __init__(self, pid: int):
                import subprocess as _sp
                import threading as _th

                self._sp = _sp
                self._done = _th.Event()
                self.pid = pid
                self.stdout = self._pipe()
                self._rc: int | None = None

            def _pipe(self):
                self._done.wait(timeout=5)
                return
                yield  # pragma: no cover

            def poll(self):
                return self._rc

            def terminate(self):
                self._rc = -15
                self._done.set()

            def kill(self):
                self._rc = -9
                self._done.set()

            def wait(self, timeout=None):
                if self._rc is None and not self._done.wait(timeout=timeout):
                    raise self._sp.TimeoutExpired(cmd="dummy", timeout=timeout or 0)
                return self._rc

        def fake_popen(cmd, **_kwargs):
            captured_cmds.append(list(cmd))
            next_pid[0] += 1
            p = DummyLiveProc(next_pid[0])
            procs.append(p)
            return p

        with (
            patch.object(yt_router, "youtube_process", None),
            patch.object(yt_router, "youtube_workers", {}),
            patch.object(yt_router.subprocess, "Popen", side_effect=fake_popen),
            patch.object(yt_router, "register_process", lambda *_a, **_k: None),
            patch.object(yt_router, "stop_process_tree", lambda p, *_a, **_k: p.terminate()),
        ):
            # 1) Launch 2 selected sources concurrently -> spawns 2 SEPARATE processes (--source-id each, split 10 + 10)
            r_once = self.client.post(
                "/api/youtube/start_once",
                headers=admin_headers,
                json={"source_ids": [sid1, sid2], "limit": 20, "limit_mode": "total", "target_channels": []},
            )
            self.assertEqual(r_once.status_code, 200, r_once.text)
            body_once = r_once.json()
            self.assertEqual(body_once["status"], "success")
            self.assertEqual(body_once["started_count"], 2)
            self.assertEqual(len(captured_cmds), 2)
            cmd1, cmd2 = captured_cmds[0], captured_cmds[1]
            self.assertEqual(cmd1[cmd1.index("--source-id") + 1], sid1)
            self.assertEqual(cmd1[cmd1.index("--limit") + 1], "10")
            self.assertEqual(cmd1[cmd1.index("--channels") + 1], "ALL")
            self.assertEqual(cmd2[cmd2.index("--source-id") + 1], sid2)
            self.assertEqual(cmd2[cmd2.index("--limit") + 1], "10")

            # 2) While sid1 & sid2 are STILL RUNNING, launch sid3 independently!
            r_third = self.client.post(
                "/api/youtube/start_once",
                headers=admin_headers,
                json={"source_id": sid3, "limit": 15, "limit_mode": "per_source"},
            )
            self.assertEqual(r_third.status_code, 200, r_third.text)
            self.assertEqual(r_third.json()["started_count"], 1)

            # Status reports all 3 independent running streams
            r_st = self.client.get("/api/youtube/status", headers=admin_headers)
            self.assertEqual(r_st.status_code, 200)
            st_data = r_st.json()
            self.assertTrue(st_data["is_running"])
            self.assertEqual(st_data["running_count"], 3)
            self.assertEqual(len(st_data["workers"]), 3)

            # 3) Stop ONLY sid1 -> sid2 and sid3 KEEP RUNNING!
            r_stop1 = self.client.post("/api/youtube/stop", headers=admin_headers, json={"source_id": sid1})
            self.assertEqual(r_stop1.status_code, 200)
            self.assertEqual(r_stop1.json()["stopped_ids"], [sid1])

            r_st_after1 = self.client.get("/api/youtube/status", headers=admin_headers).json()
            self.assertEqual(r_st_after1["running_count"], 2)

            # 4) Stop ALL remaining workers
            r_stop_all = self.client.post("/api/youtube/stop", headers=admin_headers, json={})
            self.assertEqual(r_stop_all.status_code, 200)
            self.assertEqual(r_stop_all.json()["stopped_count"], 2)
            self.assertEqual(self.client.get("/api/youtube/status", headers=admin_headers).json()["running_count"], 0)

            # 5) Loop mode spawns separate --loop processes with per_source limit
            r_loop = self.client.post(
                "/api/youtube/start",
                headers=admin_headers,
                json={"source_ids": [sid1, sid2], "interval_minutes": 45, "limit": 16, "limit_mode": "per_source"},
            )
            self.assertEqual(r_loop.status_code, 200, r_loop.text)
            self.assertEqual(r_loop.json()["started_count"], 2)
            cmd_loop_last = captured_cmds[-1]
            self.assertIn("--loop", cmd_loop_last)
            self.assertEqual(cmd_loop_last[cmd_loop_last.index("--source-id") + 1], sid2)
            self.assertEqual(cmd_loop_last[cmd_loop_last.index("--limit") + 1], "16")
            self.assertEqual(cmd_loop_last[cmd_loop_last.index("--interval") + 1], "45")

            # Nonexistent source_id -> 404
            r_missing = self.client.post(
                "/api/youtube/start_once",
                headers=admin_headers,
                json={"source_ids": [sid1, "yt_missing"]},
            )
            self.assertEqual(r_missing.status_code, 404)

            # Create customer user `alice` and verify she cannot start OR stop admin's sources
            auth_service.create_user_by_admin("alice", "Alice", "alice123", role="user", channels=["gbn.car.24h"])
            login_alice = self.client.post("/api/auth/login", json={"username": "alice", "password": "alice123"})
            self.assertEqual(login_alice.status_code, 200)
            alice_headers = {"Authorization": f"Bearer {login_alice.json()['token']}"}

            r_alice_src = self.client.post(
                "/api/youtube/sources",
                headers=alice_headers,
                json={"channel_url": "https://www.youtube.com/@AliceShorts", "target_channels": ["gbn.car.24h"]},
            )
            self.assertEqual(r_alice_src.status_code, 200, r_alice_src.text)
            alice_sid = r_alice_src.json()["source"]["id"]

            r_forbidden_once = self.client.post(
                "/api/youtube/start_once",
                headers=alice_headers,
                json={"source_ids": [alice_sid, sid1]},
            )
            self.assertEqual(r_forbidden_once.status_code, 403)

            r_forbidden_loop = self.client.post(
                "/api/youtube/start",
                headers=alice_headers,
                json={"source_ids": [alice_sid, sid2]},
            )
            self.assertEqual(r_forbidden_loop.status_code, 403)

            r_forbidden_stop = self.client.post(
                "/api/youtube/stop",
                headers=alice_headers,
                json={"source_id": sid1},
            )
            self.assertEqual(r_forbidden_stop.status_code, 403)

    def test_auto_route_distribution_mode_end_to_end(self):
        from apps.creator_youtube import config as yt_cfg
        from apps.creator_youtube import youtube_pipeline as yt_pipe

        all_chs = [
            "Adsupnews",
            "adsup_sport",
            "gbn.car.24h",
            "showbiz124h",
            "taichinh24444h",
            "tintucthammy24h",
        ]

        # 1) Config sanitization accepts `auto_route`
        sanitized = yt_cfg.sanitize_youtube_source(
            {
                "channel_url": "https://www.youtube.com/@TINNHANH3PHUT",
                "distribution_mode": "auto_route",
                "target_channels": all_chs,
            }
        )
        self.assertEqual(sanitized["distribution_mode"], "auto_route")

        # 2) Topic router maps each domestic Vietnam Short to its matching niche channel (everyday life -> Adsupnews)
        cases = [
            ("Porsche GT3 giá 10 tỷ đồng gây tranh luận trên thị trường ô tô", "gbn.car.24h"),
            ("Đội tuyển bóng đá nữ Việt Nam phối hợp ghi bàn đẹp mắt tại sân Mỹ Đình", "adsup_sport"),
            ("Giá vàng SJC và lãi suất ngân hàng biến động mạnh cuối tuần", "taichinh24444h"),
            ("Bác sĩ da liễu cảnh báo biến chứng tiêm filler nâng mũi tại spa chui", "tintucthammy24h"),
            ("Ca sĩ Sơn Tùng M-TP tung MV mới lập kỷ lục âm nhạc", "showbiz124h"),
            ("Một gia đình ở Huế đi chợ với 150.000 đồng nấu bữa cơm đủ 4 món", "Adsupnews"),
        ]
        for title, expected_ch in cases:
            chosen, reason, should_skip = yt_pipe.resolve_auto_route_channel(
                {"title": title, "description": ""},
                all_chs,
                use_ai=False,
            )
            self.assertFalse(should_skip, title)
            self.assertEqual(chosen, expected_ch, f"{title} -> {chosen} ({reason})")

        # P0 Domestic Life Scope: foreign leagues & criminal arrests MUST be skipped globally
        for oos_title in (
            "Real Madrid phối hợp ghi bàn đẹp mắt vào lưới Barcelona tại Champions League",
            "Bắt tạm giam 2 hiệu trưởng trường tiểu học ở Huế vì sai phạm",
        ):
            _ch, _reason, oos_skip = yt_pipe.resolve_auto_route_channel(
                {"title": oos_title, "description": ""},
                all_chs,
                use_ai=False,
            )
            self.assertTrue(oos_skip, f"P0 must block OOS Short: {oos_title}")

        # 3) Cross-process slot claim respects `preferred_channel` in `auto_route` and blocks duplicate video_id
        with patch.object(yt_cfg, "_is_pid_alive", return_value=True):
            status1, chs1, _ = yt_cfg.claim_youtube_processing_slot(
                source_id="src_ar",
                video_id="vid_ar_1",
                target_channels=all_chs,
                distribution_mode="auto_route",
                preferred_channel="gbn.car.24h",
                pid=99001,
            )
            self.assertEqual(status1, "claimed")
            self.assertEqual(chs1, ["gbn.car.24h"])

            status_dup, chs_dup, _ = yt_cfg.claim_youtube_processing_slot(
                source_id="src_ar",
                video_id="vid_ar_1",
                target_channels=all_chs,
                distribution_mode="auto_route",
                preferred_channel="gbn.car.24h",
                pid=99002,
            )
            self.assertEqual(status_dup, "duplicate")
            self.assertEqual(chs_dup, [])

            yt_cfg.release_youtube_processing_slot(
                video_id="vid_ar_1",
                channels=chs1,
                distribution_mode="auto_route",
                pid=99001,
            )

        # 4) Preview in `auto_route` mode assigns planned_channels per video topic
        fake_crawl = {
            "channel_name": "Tin Nhanh 3 Phút",
            "shorts_url": "https://www.youtube.com/@TINNHANH3PHUT/shorts",
            "scanned_total": 2,
            "skipped_known_count": 0,
            "items": [
                {
                    "video_id": "ar_car",
                    "url": "https://www.youtube.com/shorts/ar_car",
                    "title": "Đánh giá xe điện VinFast VF 7 và giá lăn bánh mới nhất",
                    "description": "",
                    "duration": 45,
                    "upload_date": "2026-12-09",
                    "age_days": 1,
                    "view_count": 12000,
                    "thumbnail": "",
                    "channel_name": "Tin Nhanh 3 Phút",
                },
                {
                    "video_id": "ar_news",
                    "url": "https://www.youtube.com/shorts/ar_news",
                    "title": "Quán cơm 0 đồng trước cổng bệnh viện ở Hà Nội ấm lòng người bệnh",
                    "description": "",
                    "duration": 50,
                    "upload_date": "2026-12-09",
                    "age_days": 1,
                    "view_count": 15000,
                    "thumbnail": "",
                    "channel_name": "Tin Nhanh 3 Phút",
                },
                {
                    "video_id": "ar_oos_crime",
                    "url": "https://www.youtube.com/shorts/ar_oos_crime",
                    "title": "Công an khởi tố vụ lừa đảo qua mạng chiếm đoạt hàng tỷ đồng",
                    "description": "",
                    "duration": 50,
                    "upload_date": "2026-12-09",
                    "age_days": 1,
                    "view_count": 20000,
                    "thumbnail": "",
                    "channel_name": "Tin Nhanh 3 Phút",
                },
            ],
        }
        with patch.object(yt_pipe, "crawl_youtube_shorts", return_value=fake_crawl):
            prev = yt_pipe.preview_youtube_source(sanitized, max_items=5)
        self.assertEqual(prev["distribution_mode"], "auto_route")
        self.assertEqual(prev["items"][0]["planned_channels"], ["gbn.car.24h"])
        self.assertEqual(prev["items"][1]["planned_channels"], ["Adsupnews"])
        self.assertEqual(prev["items"][2]["planned_channels"], [])
        self.assertEqual(prev["items"][2]["scope_decision"]["decision"], "REJECT")

        # 5) API persists `distribution_mode="auto_route"`
        login_admin = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        self.assertEqual(login_admin.status_code, 200)
        headers = {"Authorization": f"Bearer {login_admin.json()['token']}"}
        r_post = self.client.post(
            "/api/youtube/sources",
            headers=headers,
            json={
                "channel_url": "https://www.youtube.com/@AutoRouteChannel",
                "distribution_mode": "auto_route",
                "target_channels": all_chs,
            },
        )
        self.assertEqual(r_post.status_code, 200, r_post.text)
        self.assertEqual(r_post.json()["source"]["distribution_mode"], "auto_route")

    def test_youtube_cookies_json_netscape_and_pure_quantity_skips_probe(self):
        from apps.creator_youtube import config as yt_cfg
        from apps.creator_youtube import youtube_crawler as yt_crawl

        cookies_file = os.path.join(self._tmp.name, "youtube_cookies.txt")
        with patch.object(yt_cfg, "COOKIES_PATH", cookies_file):
            # 1) Save Cookie-Editor JSON -> Netscape file with domain filtering + auth detection
            raw_json = json.dumps(
                [
                    {
                        "domain": ".youtube.com",
                        "name": "SAPISID",
                        "value": "fake_sapisid_value",
                        "path": "/",
                        "secure": True,
                        "expirationDate": 1900000000.5,
                    },
                    {
                        "domain": ".youtube.com",
                        "name": "VISITOR_INFO1_LIVE",
                        "value": "visitor123",
                        "path": "/",
                        "secure": True,
                        "expirationDate": 0,
                    },
                    {
                        "domain": ".unrelated.example.com",
                        "name": "IGNORE_ME",
                        "value": "nope",
                    },
                ]
            )
            saved = yt_cfg.save_youtube_cookies(raw_json, cookies_path=cookies_file)
            self.assertTrue(saved["has_cookies"])
            self.assertEqual(saved["cookie_count"], 2)
            self.assertTrue(saved["has_auth_cookie"])
            self.assertEqual(saved["source_format"], "json")

            with open(cookies_file, "r", encoding="utf-8") as cookie_handle:
                txt_content = cookie_handle.read()
            self.assertIn("# Netscape HTTP Cookie File", txt_content)
            self.assertIn(".youtube.com\tTRUE\t/\tTRUE\t1900000000\tSAPISID\tfake_sapisid_value", txt_content)
            self.assertNotIn("IGNORE_ME", txt_content)

            # 2) Auth opts pick up cookiefile automatically
            auth_opts = yt_crawl._build_ytdlp_auth_opts(use_cookies=True)
            self.assertEqual(auth_opts.get("cookiefile"), cookies_file)
            self.assertEqual(auth_opts.get("js_runtimes"), {"node": {}})
            self.assertEqual(auth_opts.get("remote_components"), ["ejs:github"])

            # 3) API status + POST + DELETE
            login_admin = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
            headers = {"Authorization": f"Bearer {login_admin.json()['token']}"}

            r_st = self.client.get("/api/youtube/cookies/status", headers=headers)
            self.assertEqual(r_st.status_code, 200)
            self.assertTrue(r_st.json()["has_cookies"])
            self.assertEqual(r_st.json()["cookie_count"], 2)

            r_del = self.client.delete("/api/youtube/cookies", headers=headers)
            self.assertEqual(r_del.status_code, 200)
            self.assertTrue(r_del.json()["removed"])
            self.assertFalse(self.client.get("/api/youtube/cookies/status", headers=headers).json()["has_cookies"])

            # 4) Pure quantity crawl (`lookback_days=0`) skips per-video network probing completely
            probe_calls = {"n": 0}

            def fail_if_called(_url: str):
                probe_calls["n"] += 1
                raise AssertionError("Should not probe metadata when lookback_days == 0")

            with patch.object(yt_crawl, "_probe_single_short_meta", side_effect=fail_if_called):
                res = yt_crawl.crawl_youtube_shorts(
                    "https://www.youtube.com/@TINNHANH.OFFICIAL",
                    lookback_days=0,
                    max_items=2,
                    flat_extract_fn=lambda _u, _m: {
                        "channel": "Tin nhanh",
                        "entries": [
                            {"id": "vid_q1", "title": "Short 1"},
                            {"id": "vid_q2", "title": "Short 2"},
                        ],
                    },
                )
            self.assertEqual(probe_calls["n"], 0)
            self.assertEqual(len(res["items"]), 2)


if __name__ == "__main__":
    unittest.main()
