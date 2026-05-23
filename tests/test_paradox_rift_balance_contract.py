import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxRiftBalanceContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_conservative_rift_reward_constants_exist(self):
        self.assertIn("RIFT_REWARD_COOKIE_BASE_MIN = 700", self.source)
        self.assertIn("RIFT_REWARD_COOKIE_LEVEL_SCALE = 0.14", self.source)
        self.assertIn("RIFT_REWARD_COOKIE_ANCHOR_SCALE = 0.035", self.source)
        self.assertIn("RIFT_REWARD_LOG_BUMP_CAP = 0.25", self.source)
        self.assertIn("RIFT_REWARD_SHARD_BASE_MAX = 6", self.source)

    def test_reward_profile_uses_level_and_economy_anchor(self):
        self.assertIn("def _calculate_rift_event_reward_profile():", self.source)
        self.assertIn("level_cookie_bonus * RIFT_REWARD_COOKIE_LEVEL_SCALE", self.source)
        self.assertIn("economy_anchor * RIFT_REWARD_COOKIE_ANCHOR_SCALE", self.source)
        self.assertIn("cookie_log_bump = min(RIFT_REWARD_LOG_BUMP_CAP", self.source)
        self.assertIn("math.log10(level_now + 9.0) * RIFT_REWARD_LOG_BUMP_SCALE", self.source)
        self.assertIn("math.log10(level_now + 9.0) * RIFT_REWARD_SHARD_LOG_SCALE", self.source)

    def test_offer_generation_applies_hard_caps(self):
        self.assertIn("cookie_hard_cap = max(cookie_unit, int(cookie_unit * RIFT_EVENT_COOKIE_HARD_CAP_MULTIPLIER))", self.source)
        self.assertIn("shard_hard_cap = calculate_chrono_shard_reward(shard_base + RIFT_EVENT_SHARD_HARD_CAP_EXTRA)", self.source)
        self.assertIn("cache_shards = min(", self.source)
        self.assertIn("cache_cookies = min(", self.source)
        self.assertIn("toll_shards = min(", self.source)
        self.assertIn("debris_cookies = min(", self.source)


if __name__ == "__main__":
    unittest.main()
