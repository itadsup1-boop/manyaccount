"""Unit tests for multi-key Gemini API failover pool & Hermes .env sync."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from shared.core.gemini_keys import (
    DEFAULT_ENV_PATH,
    GeminiKeyRotatableError,
    execute_with_gemini_keys,
    get_ordered_gemini_keys,
    load_gemini_key_pool,
    parse_raw_keys_input,
    reset_gemini_key_cooldowns,
    save_gemini_key_pool,
    sync_gemini_keys_to_hermes,
)


class TestGeminiKeyPool(unittest.TestCase):
    def test_parse_raw_keys_deduplicates_and_filters_project_ids(self) -> None:
        raw = """
        FAKE.TEST_KEY_ALPHA_123456
        FAKE.TEST_KEY_BETA_654321
        FAKE.TEST_KEY_ALPHA_123456
        gen-lang-client-0000000000
        short
        """
        parsed = parse_raw_keys_input(raw)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0], "FAKE.TEST_KEY_ALPHA_123456")
        self.assertEqual(parsed[1], "FAKE.TEST_KEY_BETA_654321")

    def test_failover_rotates_on_429_and_402_and_persists_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            env_file = tmp_path / ".env"
            state_file = tmp_path / "pool_state.json"
            hermes_home = tmp_path / "hermes_home"
            hermes_home.mkdir()
            (hermes_home / ".env").write_text(
                "TERMINAL_TIMEOUT=60\nGOOGLE_API_KEY=OLD_DUP_KEY_123456\nGEMINI_API_KEY=OLD_DUP_KEY_123456\n",
                encoding="utf-8",
            )

            k1 = "KEY_ONE_1111111111111111"
            k2 = "KEY_TWO_2222222222222222"
            k3 = "KEY_THREE_33333333333333"

            real_keys = [
                s.api_key
                for s in load_gemini_key_pool(env_path=DEFAULT_ENV_PATH, include_os_environ=False)
            ]
            try:
                save_gemini_key_pool(
                    [k1, k2, k3],
                    env_path=env_file,
                    state_path=state_file,
                    sync_hermes=False,
                )
                sync_res = sync_gemini_keys_to_hermes(
                    [k1, k2, k3],
                    env_path=env_file,
                    hermes_homes=(hermes_home,),
                )
                self.assertTrue(sync_res["hermes_synced"])
                hermes_env_txt = (hermes_home / ".env").read_text(encoding="utf-8")
                self.assertNotIn("GOOGLE_API_KEY=", hermes_env_txt)
                self.assertIn(f"GEMINI_API_KEY={k1}", hermes_env_txt)
                self.assertIn(f"GEMINI_API_KEY_2={k2}", hermes_env_txt)
                self.assertIn(f"GEMINI_API_KEY_3={k3}", hermes_env_txt)

                tried: list[str] = []

                def _fake_call(api_key: str) -> str:
                    tried.append(api_key)
                    if api_key == k1:
                        raise GeminiKeyRotatableError(
                            "HTTP 429: RESOURCE_EXHAUSTED",
                            status_code=429,
                            reason="quota_exceeded",
                        )
                    if api_key == k2:
                        raise RuntimeError("HTTP 402: Your prepayment credits are depleted.")
                    return f"success_with_{api_key}"

                out = execute_with_gemini_keys(
                    _fake_call,
                    env_path=env_file,
                    state_path=state_file,
                    include_os_environ=False,
                    quiet=True,
                )
                self.assertEqual(out, f"success_with_{k3}")
                self.assertEqual(tried, [k1, k2, k3])

                ordered = get_ordered_gemini_keys(
                    env_path=env_file,
                    state_path=state_file,
                    include_os_environ=False,
                )
                self.assertEqual(ordered[0].api_key, k3)
                self.assertEqual(ordered[0].status, "active")

                slots = load_gemini_key_pool(
                    env_path=env_file,
                    state_path=state_file,
                    include_os_environ=False,
                )
                self.assertEqual(slots[0].status, "cooldown")
                self.assertEqual(slots[1].status, "cooldown")
                self.assertEqual(slots[2].status, "active")

                reset_gemini_key_cooldowns(state_path=state_file, reset_hermes_pool=False)
                slots_after = load_gemini_key_pool(
                    env_path=env_file,
                    state_path=state_file,
                    include_os_environ=False,
                )
                self.assertTrue(all(s.status == "active" for s in slots_after))
            finally:
                if real_keys:
                    save_gemini_key_pool(real_keys, env_path=DEFAULT_ENV_PATH, sync_hermes=False)


if __name__ == "__main__":
    unittest.main()
