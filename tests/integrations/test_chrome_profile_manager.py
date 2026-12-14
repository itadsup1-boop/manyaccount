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


if __name__ == "__main__":
    unittest.main()
