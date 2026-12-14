"""Integration tests for username/password auth, public customer registration, RBAC, and multi-tenant channel isolation."""

from __future__ import annotations

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from adsup_central_hub.backend.core import auth_service
from adsup_central_hub.backend.main import app


class TestAuthAndMultiTenancy(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get("HUB_USERS_DB_PATH")
        self._old_secret = os.environ.get("HUB_AUTH_SECRET_PATH")
        self._old_admin_user = os.environ.get("ADMIN_USERNAME")
        self._old_admin_pwd = os.environ.get("ADMIN_PASSWORD")

        os.environ["HUB_USERS_DB_PATH"] = os.path.join(self._tmp.name, "hub_users.json")
        os.environ["HUB_AUTH_SECRET_PATH"] = os.path.join(self._tmp.name, ".hub_auth_secret")
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "admin123"
        auth_service.ensure_auth_store()
        self.client = TestClient(app)

    def tearDown(self):
        for key, old in (
            ("HUB_USERS_DB_PATH", self._old_db),
            ("HUB_AUTH_SECRET_PATH", self._old_secret),
            ("ADMIN_USERNAME", self._old_admin_user),
            ("ADMIN_PASSWORD", self._old_admin_pwd),
        ):
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self._tmp.cleanup()

    def _login(self, username: str, password: str) -> tuple[str, dict]:
        resp = self.client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        return body["token"], body["user"]

    def _register(self, username: str, name: str, password: str) -> tuple[str, dict]:
        resp = self.client.post(
            "/api/auth/register",
            json={"username": username, "name": name, "password": password},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        body = resp.json()
        return body["token"], body["user"]

    def test_unauthenticated_blocked_and_google_disabled(self):
        self.assertEqual(self.client.get("/api/channels/registered").status_code, 401)
        self.assertEqual(self.client.get("/api/stats/production").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        google_resp = self.client.post("/api/auth/google", json={"email": "admin@adsup.vn"})
        self.assertEqual(google_resp.status_code, 403)

    def test_admin_default_login_and_full_access(self):
        # Wrong password rejected
        bad = self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "wrongpassword"},
        )
        self.assertEqual(bad.status_code, 401)

        token, user = self._login("admin", "admin123")
        self.assertEqual(user["username"], "admin")
        self.assertEqual(user["role"], "admin")

        headers = {"Authorization": f"Bearer {token}"}
        # Admin can view all system channels, system health, users list, and config of Adsupnews
        reg = self.client.get("/api/channels/registered", headers=headers)
        self.assertEqual(reg.status_code, 200)
        self.assertGreaterEqual(reg.json()["total"], 6)

        cfg = self.client.get("/api/article/config/Adsupnews", headers=headers)
        self.assertEqual(cfg.status_code, 200)

        users = self.client.get("/api/auth/users", headers=headers)
        self.assertEqual(users.status_code, 200)
        self.assertIn("all_channels", users.json())

        health = self.client.get("/api/system/storage/health", headers=headers)
        self.assertEqual(health.status_code, 200)

    def test_customer_self_registration_isolation_and_rbac(self):
        # Customer 1 self-registers
        c1_token, c1_user = self._register("khach1", "Khách Hàng 1", "secret123")
        self.assertEqual(c1_user["username"], "khach1")
        self.assertEqual(c1_user["role"], "user")
        self.assertEqual(c1_user["owned_channels"], [])

        # Duplicate username rejected with 409
        dup = self.client.post(
            "/api/auth/register",
            json={"username": "khach1", "name": "Dup", "password": "secret123"},
        )
        self.assertEqual(dup.status_code, 409)

        c1_headers = {"Authorization": f"Bearer {c1_token}"}

        # Customer cannot access Admin-only routes
        for admin_path in (
            "/api/system/storage/health",
            "/api/system/prompts/article",
            "/api/auth/users",
            "/api/affiliate/files",
            "/api/vnego/config",
            "/api/workflow/live-stats",
            "/api/learning/system-readiness",
            "/api/tiktok/logs",
        ):
            r = self.client.get(admin_path, headers=c1_headers)
            self.assertEqual(r.status_code, 403, f"{admin_path} returned {r.status_code}")

        # Customer with 0 channels sees 0 registered channels & zeroed production stats
        reg = self.client.get("/api/channels/registered", headers=c1_headers)
        self.assertEqual(reg.status_code, 200)
        self.assertEqual(reg.json()["total"], 0)

        stats = self.client.get("/api/stats/production", headers=c1_headers)
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.json()["channels"], [])
        self.assertEqual(stats.json()["all_time"]["total"], 0)

        # Customer cannot read or edit Admin's Adsupnews config or hijack it
        self.assertEqual(
            self.client.get("/api/article/config/Adsupnews", headers=c1_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/article/config/Adsupnews",
                json={"text_size": 99},
                headers=c1_headers,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/channels/register",
                json={"channel_id": "Adsupnews"},
                headers=c1_headers,
            ).status_code,
            403,
        )

        # Customer cannot run Article pipeline before owning a channel
        start_no_ch = self.client.post("/api/article/start_once", headers=c1_headers)
        self.assertEqual(start_no_ch.status_code, 200)
        self.assertEqual(start_no_ch.json().get("status"), "error")

        # Customer updates their own profile (Drive Folder ID + Sheet ID)
        prof = self.client.put(
            "/api/auth/profile",
            json={
                "name": "Khách Hàng Một",
                "drive_folder_id": "drive_folder_khach1",
                "sheet_id": "sheet_khach1",
            },
            headers=c1_headers,
        )
        self.assertEqual(prof.status_code, 200)
        self.assertEqual(prof.json()["user"]["drive_folder_id"], "drive_folder_khach1")
        self.assertEqual(prof.json()["user"]["sheet_id"], "sheet_khach1")

        # Customer changes password -> old token invalidated, new token works
        chg = self.client.post(
            "/api/auth/change-password",
            json={"current_password": "secret123", "new_password": "newpassword456"},
            headers=c1_headers,
        )
        self.assertEqual(chg.status_code, 200)
        new_c1_token = chg.json()["token"]
        self.assertEqual(self.client.get("/api/auth/me", headers=c1_headers).status_code, 401)
        self.assertEqual(
            self.client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {new_c1_token}"},
            ).status_code,
            200,
        )

    def test_admin_assigns_channel_and_isolates_between_two_customers(self):
        admin_token, _ = self._login("admin", "admin123")
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        c1_token, _ = self._register("khach_a", "Khách A", "pass1234")
        c2_token, _ = self._register("khach_b", "Khách B", "pass1234")
        c1_headers = {"Authorization": f"Bearer {c1_token}"}
        c2_headers = {"Authorization": f"Bearer {c2_token}"}

        # Assign synthetic channels to khach_a and khach_b
        auth_service.claim_channel_ownership("kenh_khach_a", "khach_a")
        auth_service.claim_channel_ownership("kenh_khach_b", "khach_b")

        # khach_a can access kenh_khach_a config, NOT kenh_khach_b or Adsupnews
        self.assertEqual(
            self.client.get("/api/article/config/kenh_khach_a", headers=c1_headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/article/config/kenh_khach_b", headers=c1_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/article/config/Adsupnews", headers=c1_headers).status_code,
            403,
        )

        # khach_b can access kenh_khach_b config, NOT kenh_khach_a
        self.assertEqual(
            self.client.get("/api/article/config/kenh_khach_b", headers=c2_headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/article/config/kenh_khach_a", headers=c2_headers).status_code,
            403,
        )

        # Admin can lock khach_b -> khach_b token immediately rejected (401)
        lock_resp = self.client.put(
            "/api/auth/users/khach_b",
            json={"is_active": False},
            headers=admin_headers,
        )
        self.assertEqual(lock_resp.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", headers=c2_headers).status_code, 401)

        # Admin deletes khach_b -> kenh_khach_b ownership automatically reverts to admin
        del_resp = self.client.delete("/api/auth/users/khach_b", headers=admin_headers)
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(auth_service.get_channel_owner("kenh_khach_b"), "admin")

    def test_cookie_session_authentication(self):
        # Fresh TestClient keeps cookies like a real browser (covers <img>, <video>, raw fetch)
        browser = TestClient(app)
        login_resp = browser.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        self.assertEqual(login_resp.status_code, 200)
        self.assertIn(auth_service.SESSION_COOKIE_NAME, login_resp.cookies)

        me = browser.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["username"], "admin")

        browser.post("/api/auth/logout")
        self.assertEqual(browser.get("/api/auth/me").status_code, 401)

    def test_initial_frames_logos_presets_and_voices_belong_exclusively_to_admin(self):
        admin_token, _ = self._login("admin", "admin123")
        cust_token, _ = self._register("khach_clean", "Khách Mới", "pass1234")
        admin_headers = {"Authorization": f"Bearer {admin_token}"}
        cust_headers = {"Authorization": f"Bearer {cust_token}"}

        # 1) Onboarding options: Admin gets all initial channels/frames/logos/presets/voice IDs;
        #    Customer gets completely clean slate (empty channels, presets, frames, logos, voice IDs)
        adm_opt = self.client.get("/api/channels/onboarding/options", headers=admin_headers)
        self.assertEqual(adm_opt.status_code, 200)
        adm_data = adm_opt.json()
        self.assertGreaterEqual(len(adm_data["existing_channels"]), 6)
        self.assertGreater(len(adm_data["available_frames"]), 0)
        self.assertTrue(any(adm_data["default_voice_config"].values()))

        cust_opt = self.client.get("/api/channels/onboarding/options", headers=cust_headers)
        self.assertEqual(cust_opt.status_code, 200)
        cust_data = cust_opt.json()
        self.assertEqual(cust_data["existing_channels"], [])
        self.assertEqual(cust_data["channel_presets"], {})
        self.assertEqual(cust_data["available_frames"], [])
        self.assertEqual(cust_data["available_logos"], [])
        self.assertFalse(any(cust_data["default_voice_config"].values()))
        self.assertEqual(cust_data["vnego_sources"], [])

        # 2) Article library (frames & logos): Admin sees all initial assets; Customer starts empty
        adm_lib = self.client.get("/api/article/library", headers=admin_headers).json()
        cust_lib = self.client.get("/api/article/library", headers=cust_headers).json()
        self.assertGreater(len(adm_lib["frames"]), 0)
        self.assertEqual(cust_lib["frames"], [])
        self.assertEqual(cust_lib["logos"], [])

        # 3) TikTok frame preview image: Admin can load Admin frame; Customer gets 404
        sample_frame = adm_lib["frames"][0]
        self.assertEqual(
            self.client.get(f"/api/tiktok/frame-image/{sample_frame}", headers=admin_headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/tiktok/frame-image/{sample_frame}", headers=cust_headers).status_code,
            404,
        )

        # 4) Facebook voice settings: Customer does NOT see Admin's Voicebox IDs
        cust_voice = self.client.get("/api/facebook/voice", headers=cust_headers)
        self.assertEqual(cust_voice.status_code, 200)
        self.assertFalse(any(cust_voice.json().values()))

        # 5) Customer cannot clone Admin's template_channel on register
        clone_attempt = self.client.post(
            "/api/channels/register",
            json={"channel_id": "khach_clone_test", "template_channel": "Adsupnews"},
            headers=cust_headers,
        )
        self.assertEqual(clone_attempt.status_code, 403)

        # 6) Channel config exposes default_edit_mode for Edit Studio
        adm_cfg = self.client.get("/api/article/config/Adsupnews", headers=admin_headers)
        self.assertEqual(adm_cfg.status_code, 200)
        self.assertIn("default_edit_mode", adm_cfg.json())


if __name__ == "__main__":
    unittest.main()
