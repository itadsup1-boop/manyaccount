"""Tests for Hermes self-learning prompt before-vs-after impact comparison."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from shared.core.learning.hermes_prompt_impact import (
    _CACHE,
    get_hermes_prompt_impact,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class TestHermesPromptImpact(unittest.TestCase):
    def setUp(self) -> None:
        _CACHE.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        data_dir = self.root / "data"
        data_dir.mkdir(parents=True, exist_ok=True)

        # Playbook versions:
        # v1 (Nov 27): initial Hermes lessons
        # v2 (Dec 04 04:00Z): changed prompt lessons -> real content change
        # v3 (Dec 07 11:00Z): renewal with identical lessons -> content_changed=False
        _write_json(
            data_dir / "ai_learning_playbooks.json",
            {
                "Adsupnews": {
                    "channel_id": "Adsupnews",
                    "enabled": True,
                    "mode": "semi_auto",
                    "active_version": 3,
                    "versions": [
                        {
                            "version": 1,
                            "created_at": "2026-11-27T08:00:00+00:00",
                            "approved_at": "2026-11-27T08:00:00+00:00",
                            "model_used": "gemini-3-flash-preview",
                            "sample_size": 50,
                            "prompt_lessons": ["Hook dưới 15 từ."],
                            "do_rules": ["Đăng vào khung giờ 17h."],
                            "avoid_rules": ["Tránh mở đầu lan man."],
                        },
                        {
                            "version": 2,
                            "created_at": "2026-12-04T04:00:00+00:00",
                            "approved_at": "2026-12-04T04:00:00+00:00",
                            "model_used": "gemini-3.5-flash-lite",
                            "sample_size": 120,
                            "prompt_lessons": [
                                "Hook dưới 15 từ.",
                                "Mở đầu bằng xung đột mạnh ngay 3 giây đầu.",
                            ],
                            "do_rules": [
                                "Đăng vào khung giờ 17h.",
                                "Mở bằng tình huống kịch tính 3 giây đầu.",
                            ],
                            "avoid_rules": [
                                "Tránh mở đầu lan man.",
                                "Không dùng số liệu quy hoạch khô khan.",
                            ],
                        },
                        {
                            "version": 3,
                            "created_at": "2026-12-07T11:00:00+00:00",
                            "approved_at": "2026-12-07T11:00:00+00:00",
                            "model_used": "statistical_fallback",
                            "sample_size": 180,
                            "prompt_lessons": [
                                "Hook dưới 15 từ.",
                                "Mở đầu bằng xung đột mạnh ngay 3 giây đầu.",
                            ],
                            "do_rules": [
                                "Đăng vào khung giờ 17h.",
                                "Mở bằng tình huống kịch tính 3 giây đầu.",
                            ],
                            "avoid_rules": [
                                "Tránh mở đầu lan man.",
                                "Không dùng số liệu quy hoạch khô khan.",
                            ],
                        },
                    ],
                },
                "showbiz124h": {
                    "channel_id": "showbiz124h",
                    "enabled": True,
                    "mode": "full_auto",
                    "active_version": 1,
                    "versions": [
                        {
                            "version": 1,
                            "created_at": "2026-12-04T04:00:00+00:00",
                            "approved_at": "2026-12-04T04:00:00+00:00",
                            "model_used": "hermes-agent",
                            "sample_size": 40,
                            "prompt_lessons": ["Giữ giọng kể đời thường."],
                        }
                    ],
                },
            },
        )

        # Prompt directive approved on Dec 05 for showbiz124h
        _write_json(
            data_dir / "ai_prompt_directives.json",
            {
                "showbiz124h": {
                    "channel_id": "showbiz124h",
                    "active_version": 1,
                    "active_directive": "- Ưu tiên động từ mạnh\n- Cắt mở bài dài dòng",
                    "active_updated_at": "2026-12-05T10:00:00+07:00",
                    "history": [],
                }
            },
        )

        # Production ledger entries across sources before & after Dec 04 04:00Z
        _write_jsonl(
            data_dir / "production_ledger.jsonl",
            [
                # Adsupnews BEFORE Dec 04 (3 items in 3d window)
                {"content_id": "a1", "channel_id": "Adsupnews", "source_type": "article", "created_at": "2026-12-02T05:00:00+00:00"},
                {"content_id": "a2", "channel_id": "Adsupnews", "source_type": "tiktok", "created_at": "2026-12-03T06:00:00+00:00"},
                {"content_id": "a3", "channel_id": "Adsupnews", "source_type": "facebook_page", "created_at": "2026-12-03T18:00:00+00:00"},
                # Adsupnews AFTER Dec 04 (6 items in 3d window -> +100% rate!)
                {"content_id": "a4", "channel_id": "Adsupnews", "source_type": "article", "created_at": "2026-12-04T08:00:00+00:00"},
                {"content_id": "a5", "channel_id": "Adsupnews", "source_type": "article", "created_at": "2026-12-05T08:00:00+00:00"},
                {"content_id": "a6", "channel_id": "Adsupnews", "source_type": "tiktok", "created_at": "2026-12-05T12:00:00+00:00"},
                {"content_id": "a7", "channel_id": "Adsupnews", "source_type": "vnego", "created_at": "2026-12-06T08:00:00+00:00"},
                {"content_id": "a8", "channel_id": "Adsupnews", "source_type": "youtube", "created_at": "2026-12-06T15:00:00+00:00"},
                {"content_id": "a9", "channel_id": "Adsupnews", "source_type": "facebook_group", "created_at": "2026-12-07T01:00:00+00:00"},
                # showbiz124h
                {"content_id": "s1", "channel_id": "showbiz124h", "source_type": "tiktok", "created_at": "2026-12-03T08:00:00+00:00"},
                {"content_id": "s2", "channel_id": "showbiz124h", "source_type": "tiktok", "created_at": "2026-12-06T08:00:00+00:00"},
            ],
        )

        # Pre-ledger TikTok history (Nov 25, before v1 on Nov 27)
        _write_jsonl(
            data_dir / "quality_log.jsonl",
            [
                {"pl": "tiktok_matrix", "st": "uploaded", "src": "Adsupnews", "ts": "2026-11-25T10:00:00+07:00"},
                {"pl": "tiktok_matrix", "st": "uploaded", "src": "Adsupnews", "ts": "2026-11-26T10:00:00+07:00"},
            ],
        )

        # Synced TikTok analytics snapshots
        _write_json(
            data_dir / "analytics_synced_snapshots.json",
            {
                "synced_at": "2026-12-07T06:50:00+00:00",
                "channels": {
                    "Adsupnews": {
                        "channel_id": "Adsupnews",
                        "followers": 8650,
                        "growth24h_followers": 45,
                        "daily_metrics": [
                            {"date": "2026-12-01", "videos_posted": 10, "views": 1800, "likes": 60, "comments": 4, "shares": 2, "followers_gained": 10},
                            {"date": "2026-12-02", "videos_posted": 10, "views": 2000, "likes": 70, "comments": 5, "shares": 3, "followers_gained": 12},
                            {"date": "2026-12-03", "videos_posted": 10, "views": 2200, "likes": 80, "comments": 6, "shares": 4, "followers_gained": 8},
                            {"date": "2026-12-04", "videos_posted": 12, "views": 4800, "likes": 220, "comments": 18, "shares": 14, "followers_gained": 25},
                            {"date": "2026-12-05", "videos_posted": 12, "views": 5400, "likes": 260, "comments": 20, "shares": 18, "followers_gained": 30},
                            {"date": "2026-12-06", "videos_posted": 15, "views": 7500, "likes": 360, "comments": 30, "shares": 25, "followers_gained": 40},
                            {"date": "2026-12-07", "videos_posted": 8, "views": 4800, "likes": 240, "comments": 20, "shares": 15, "followers_gained": 20},
                        ],
                        "videos": [
                            # Before Dec 04: median views = 200, median score = 20
                            {"title": "B1", "posted_at": "2026-12-01T12:00:00Z", "views": 150, "likes": 5, "comments": 1, "shares": 0, "performance_score": 18.0},
                            {"title": "B2", "posted_at": "2026-12-02T12:00:00Z", "views": 200, "likes": 8, "comments": 1, "shares": 1, "performance_score": 20.0},
                            {"title": "B3", "posted_at": "2026-12-03T12:00:00Z", "views": 250, "likes": 10, "comments": 2, "shares": 1, "performance_score": 22.0},
                            # After Dec 04: median views = 500 (+150%), median score = 32 (+60%)
                            {"title": "A1", "posted_at": "2026-12-04T12:00:00Z", "views": 400, "likes": 20, "comments": 4, "shares": 3, "performance_score": 28.0},
                            {"title": "A2", "posted_at": "2026-12-05T12:00:00Z", "views": 500, "likes": 30, "comments": 5, "shares": 5, "performance_score": 32.0},
                            {"title": "A3", "posted_at": "2026-12-06T12:00:00Z", "views": 1200, "likes": 90, "comments": 12, "shares": 18, "performance_score": 45.0},
                        ],
                    },
                    "showbiz124h": {
                        "channel_id": "showbiz124h",
                        "videos": [
                            {"title": "SB1", "posted_at": "2026-12-03T10:00:00Z", "views": 400, "likes": 15, "comments": 2, "shares": 1, "performance_score": 25.0},
                            {"title": "SB2", "posted_at": "2026-12-04T02:00:00Z", "views": 420, "likes": 16, "comments": 2, "shares": 1, "performance_score": 26.0},
                            {"title": "SB3", "posted_at": "2026-12-04T12:00:00Z", "views": 380, "likes": 14, "comments": 1, "shares": 1, "performance_score": 24.0},
                            {"title": "SA1", "posted_at": "2026-12-05T12:00:00Z", "views": 200, "likes": 5, "comments": 0, "shares": 0, "performance_score": 16.0},
                            {"title": "SA2", "posted_at": "2026-12-06T08:00:00Z", "views": 180, "likes": 4, "comments": 0, "shares": 0, "performance_score": 15.0},
                            {"title": "SA3", "posted_at": "2026-12-06T18:00:00Z", "views": 220, "likes": 6, "comments": 1, "shares": 0, "performance_score": 17.0},
                        ],
                    },
                },
            },
        )
        self.now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self._tmp.cleanup()
        _CACHE.clear()

    def test_last_content_change_skips_identical_renewal_and_computes_deltas(self) -> None:
        res = get_hermes_prompt_impact(
            str(self.root),
            mode="last_content_change",
            window="3d",
            channel_id="Adsupnews",
            now_utc=self.now,
        )
        self.assertEqual(len(res["channels"]), 1)
        ch = res["channels"][0]
        m = ch["selected_milestone"]
        # v3 was identical to v2 -> default picks v2!
        self.assertEqual(m["version"], 2)
        self.assertTrue(m["content_changed"])
        self.assertEqual(m["diff"]["added"], ["Mở đầu bằng xung đột mạnh ngay 3 giây đầu."])
        self.assertEqual(m["diff"]["kept"], ["Hook dưới 15 từ."])
        self.assertEqual(m["diff"]["removed"], [])

        self.assertEqual(ch["before"]["produced"]["total"], 3)
        self.assertEqual(ch["after"]["produced"]["total"], 6)
        self.assertEqual(ch["after"]["produced"]["by_source"]["youtube"], 1)
        self.assertEqual(ch["after"]["produced"]["by_source"]["vnego"], 1)
        self.assertEqual(ch["delta"]["produced_per_day_pct"], 100.0)

        self.assertEqual(ch["before"]["tiktok"]["median_views"], 200.0)
        self.assertEqual(ch["after"]["tiktok"]["median_views"], 500.0)
        self.assertEqual(ch["delta"]["median_views_pct"], 150.0)
        self.assertEqual(ch["after"]["tiktok"]["views_1k_plus_count"], 1)
        self.assertEqual(ch["verdict"], "improved_strong")

        # Full Like / Comment / Follow / Do & Avoid rule diffs
        self.assertGreater(ch["delta"]["avg_likes_pct"], 0)
        self.assertGreater(ch["delta"]["avg_comments_pct"], 0)
        self.assertEqual(ch["before"]["tiktok"]["followers_gained"], 30)
        self.assertEqual(ch["after"]["tiktok"]["followers_gained"], 115)
        self.assertGreater(ch["delta"]["followers_per_day_pct"], 100.0)
        self.assertEqual(
            m["diff"]["do_rules"]["added"],
            ["Mở bằng tình huống kịch tính 3 giây đầu."],
        )
        self.assertEqual(
            m["diff"]["avoid_rules"]["added"],
            ["Không dùng số liệu quy hoạch khô khan."],
        )

        # Daily timeline & Today vs Yesterday vs Prev 7d Avg comparison
        self.assertTrue(res["has_daily_api_series"])
        self.assertEqual(len(ch["daily_timeline"]), 14)
        dc = ch["daily_comparison"]
        self.assertEqual(dc["today"]["date"], "2026-12-07")
        self.assertEqual(dc["yesterday"]["date"], "2026-12-06")
        self.assertEqual(dc["yesterday"]["followers_gained"], 40)
        self.assertGreater(dc["yesterday_vs_prev7d_pct"]["views"], 0)
        self.assertGreater(dc["yesterday_vs_prev7d_pct"]["followers_gained"], 0)
        self.assertEqual(len(dc["today"]["do_rules"]), 2)
        self.assertEqual(len(dc["today"]["avoid_rules"]), 2)

    def test_record_production_item_auto_tags_active_hermes_versions(self) -> None:
        from shared.core.runtime.production_ledger import record_production_item

        # Add active_playbook on Adsupnews so auto-tag detects it
        pb_path = self.root / "data" / "ai_learning_playbooks.json"
        pb_data = json.loads(pb_path.read_text(encoding="utf-8"))
        pb_data["Adsupnews"]["active_playbook"] = pb_data["Adsupnews"]["versions"][-1]
        pb_path.write_text(json.dumps(pb_data, ensure_ascii=False), encoding="utf-8")

        entry = record_production_item(
            channel_id="Adsupnews",
            source_type="youtube",
            title_tiktok="Video test auto version",
            path=self.root / "data" / "production_ledger.jsonl",
        )
        self.assertEqual(entry["playbook_version"], 3)
        self.assertTrue(entry["hermes_prompt_active"])

        # Directive version auto-tagged on showbiz124h
        pb_data["showbiz124h"]["active_playbook"] = pb_data["showbiz124h"]["versions"][-1]
        pb_path.write_text(json.dumps(pb_data, ensure_ascii=False), encoding="utf-8")
        sb_entry = record_production_item(
            channel_id="showbiz124h",
            source_type="article",
            title_tiktok="Showbiz test directive tag",
            path=self.root / "data" / "production_ledger.jsonl",
        )
        self.assertEqual(sb_entry["playbook_version"], 1)
        self.assertEqual(sb_entry["prompt_directive_version"], 1)

    def test_latest_approval_picks_v3_and_handles_waiting_after(self) -> None:
        res = get_hermes_prompt_impact(
            str(self.root),
            mode="latest_approval",
            window="3d",
            channel_id="Adsupnews",
            now_utc=self.now,
        )
        ch = res["channels"][0]
        self.assertEqual(ch["selected_milestone"]["version"], 3)
        self.assertFalse(ch["selected_milestone"]["content_changed"])
        self.assertEqual(ch["after"]["produced"]["total"], 0)
        self.assertEqual(ch["after"]["tiktok"]["videos_count"], 0)
        self.assertEqual(ch["verdict"], "waiting_after")
        self.assertTrue(ch["after_window_incomplete"])

    def test_first_hermes_uses_pre_ledger_history_and_includes_directive_milestones(self) -> None:
        res_v1 = get_hermes_prompt_impact(
            str(self.root),
            mode="first_hermes",
            window="all",
            channel_id="Adsupnews",
            now_utc=self.now,
        )
        ch = res_v1["channels"][0]
        self.assertEqual(ch["selected_milestone"]["version"], 1)
        # Supplemented from quality_log.jsonl (2 uploads on Nov 25 & Nov 26)
        self.assertEqual(ch["before"]["produced"]["total"], 2)
        self.assertEqual(ch["before"]["produced"]["by_source"]["tiktok"], 2)
        self.assertEqual(ch["after"]["produced"]["total"], 9)

        # Directive milestone merged for showbiz124h
        res_sb = get_hermes_prompt_impact(
            str(self.root),
            mode="last_content_change",
            window="3d",
            channel_id="showbiz124h",
            now_utc=self.now,
        )
        sb = res_sb["channels"][0]
        self.assertEqual(sb["selected_milestone"]["kind"], "directive")
        self.assertEqual(sb["verdict"], "declined")
        self.assertEqual(len(sb["milestones"]), 2)

    def test_override_milestone_and_api_multitenancy(self) -> None:
        from adsup_central_hub.backend.core import auth_service
        from adsup_central_hub.backend.main import app
        from adsup_central_hub.backend.routers import dashboard as dashboard_router

        users_path = self.root / "hub_users.json"
        secret_path = self.root / ".hub_auth_secret"
        with (
            patch.dict(
                os.environ,
                {
                    "HUB_USERS_DB_PATH": str(users_path),
                    "HUB_AUTH_SECRET_PATH": str(secret_path),
                },
            ),
            patch.object(dashboard_router, "PROJECT_ROOT", str(self.root)),
        ):
            auth_service.ensure_auth_store()
            auth_service.create_user_by_admin(
                username="cust_sb",
                name="Customer SB",
                password="secret-password-123",
                role="user",
                channels=["showbiz124h"],
            )
            client = TestClient(app)
            login_resp = client.post(
                "/api/auth/login",
                json={"username": "cust_sb", "password": "secret-password-123"},
            )
            self.assertEqual(login_resp.status_code, 200)

            # Customer only sees showbiz124h
            resp = client.get("/api/stats/hermes-prompt-impact?mode=last_content_change&window=3d")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual([c["channel_id"] for c in body["channels"]], ["showbiz124h"])

            # Customer blocked from Adsupnews
            denied = client.get("/api/stats/hermes-prompt-impact?channel_id=Adsupnews")
            self.assertEqual(denied.status_code, 403)

            # Override works on allowed channel
            playbook_cid = next(
                m["change_id"] for m in body["channels"][0]["milestones"] if m["kind"] == "playbook"
            )
            ov_resp = client.get(
                f"/api/stats/hermes-prompt-impact?overrides=showbiz124h={playbook_cid}"
            )
            self.assertEqual(ov_resp.status_code, 200)
            self.assertEqual(
                ov_resp.json()["channels"][0]["selected_milestone"]["change_id"],
                playbook_cid,
            )


if __name__ == "__main__":
    unittest.main()
