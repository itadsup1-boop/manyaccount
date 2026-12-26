from pathlib import Path
import tempfile
import unittest

from adsup_central_hub.backend.services.chrome_profile_manager import ChromeProfileManager


def _profile(root: Path, name: str) -> Path:
    profile = root / "data" / "chrome_profiles" / "chatgpt" / name
    (profile / "Default" / "Network").mkdir(parents=True)
    (profile / "Default" / "Network" / "Cookies").write_bytes(b"session")
    (profile / "Default" / "Preferences").write_text("{}", encoding="utf-8")
    return profile


class ChromeProfileManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_list_clone_and_delete_profile(self):
        source = _profile(self.root, "chrome_chatgpt_source")
        (source / "Default" / "Cache").mkdir()
        (source / "Default" / "Cache" / "large.bin").write_bytes(b"cache")
        manager = ChromeProfileManager(self.root)

        inventory = manager.list_profiles()
        self.assertEqual(inventory["profiles"][0]["status"], "ready")
        self.assertEqual(inventory["profiles"][0]["channel"], "source")

        result = manager.clone_profile("chatgpt_general", source.name, "target.channel", "admin")
        target = source.parent / result["profile_name"]
        self.assertTrue(target.is_dir())
        self.assertFalse((target / "Default" / "Cache").exists())

        with self.assertRaisesRegex(ValueError, "xác nhận"):
            manager.delete_profile("chatgpt_general", target.name, "wrong", "admin")
        self.assertTrue(target.exists())

        manager.delete_profile("chatgpt_general", target.name, target.name, "admin")
        self.assertFalse(target.exists())

    def test_rejects_traversal_and_cross_source_names(self):
        manager = ChromeProfileManager(self.root)
        with self.assertRaises(ValueError):
            manager.clone_profile("chatgpt_general", "../../outside", "channel", "admin")
        with self.assertRaises(ValueError):
            manager.clone_profile("chatgpt_general", "chrome_article_chatgpt_channel", "target", "admin")

    def test_shared_profile_cannot_be_deleted_while_children_exist(self):
        _profile(self.root, "chrome_chatgpt")
        _profile(self.root, "chrome_chatgpt_child")
        manager = ChromeProfileManager(self.root)
        with self.assertRaisesRegex(RuntimeError, "profile dùng chung"):
            manager.delete_profile("chatgpt_general", "chrome_chatgpt", "chrome_chatgpt", "admin")

    def test_sync_to_targets_overwrites_existing_and_supports_cross_chatgpt_tools(self):
        src = _profile(self.root, "chrome_chatgpt_Adsupnews")
        (src / "Default" / "Network" / "Cookies").write_bytes(b"fresh_logged_in_cookie")
        stale_video = _profile(self.root, "chrome_chatgpt_gbn.car.24h")
        (stale_video / "Default" / "Network" / "Cookies").write_bytes(b"expired")
        stale_article = _profile(self.root, "chrome_article_chatgpt_Adsupnews")
        (stale_article / "Default" / "Network" / "Cookies").write_bytes(b"expired_article")

        manager = ChromeProfileManager(self.root)
        res = manager.sync_to_targets(
            "chatgpt_general",
            "chrome_chatgpt_Adsupnews",
            [
                "chatgpt_general:chrome_chatgpt_gbn.car.24h",
                "chatgpt_article:chrome_article_chatgpt_Adsupnews",
            ],
            "admin",
            new_channels=["showbiz124h"],
        )
        self.assertEqual(res["cloned_count"], 3)
        self.assertEqual(
            (stale_video / "Default" / "Network" / "Cookies").read_bytes(),
            b"fresh_logged_in_cookie",
        )
        self.assertEqual(
            (stale_article / "Default" / "Network" / "Cookies").read_bytes(),
            b"fresh_logged_in_cookie",
        )
        created_new = self.root / "data" / "chrome_profiles" / "chatgpt" / "chrome_chatgpt_showbiz124h"
        self.assertEqual(
            (created_new / "Default" / "Network" / "Cookies").read_bytes(),
            b"fresh_logged_in_cookie",
        )



if __name__ == "__main__":
    unittest.main()
