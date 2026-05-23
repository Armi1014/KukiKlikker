import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class AutoUpdateSchedulerThrottleContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_in_game_interval_and_rate_limit_backoff_constants_exist(self):
        self.assertIn("AUTO_UPDATE_IN_GAME_CHECK_INTERVAL_SEC", self.source)
        self.assertIn("COOKIE_UPDATE_IN_GAME_CHECK_INTERVAL_SEC", self.source)
        self.assertIn("AUTO_UPDATE_RATE_LIMIT_BACKOFF_SEC", self.source)
        self.assertIn("COOKIE_UPDATE_RATE_LIMIT_BACKOFF_SEC", self.source)

    def test_scheduler_uses_callback_and_dynamic_backoff(self):
        self.assertIn("def schedule_auto_update_check(delay_ms=None):", self.source)
        self.assertIn("def _normal_interval_ms():", self.source)
        self.assertIn("def _rate_limit_interval_ms():", self.source)
        self.assertIn("def _is_rate_limit_error(reason_text):", self.source)
        self.assertIn("check_for_updates_async(force=False, silent=True, on_complete=_after_check)", self.source)
        self.assertIn("if _is_rate_limit_error(reason):", self.source)


if __name__ == "__main__":
    unittest.main()
