import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class LevelRewardAntiFarmContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_level_rewards_define_anti_farm_constants(self):
        self.assertIn("LEVEL_REWARD_XP_DAMPING = 0.22", self.source)
        self.assertIn("LEVEL_REWARD_ANTI_FARM_MIN_SCALE = 0.18", self.source)
        self.assertIn("LEVEL20_REWARD_XP_DAMPING_EXPONENT = 1.35", self.source)

    def test_cookie_and_milestone_rewards_apply_anti_farm_scaling(self):
        self.assertIn("def _level_reward_anti_farm_multiplier():", self.source)
        self.assertIn("anti_farm_scale = _level_reward_anti_farm_multiplier()", self.source)
        self.assertIn("anti_farm_scale = _level_reward_anti_farm_multiplier() ** LEVEL20_REWARD_XP_DAMPING_EXPONENT", self.source)
        self.assertIn("softened_bonus = _apply_level_reward_softcap(scaled_bonus, economy_anchor)", self.source)


if __name__ == "__main__":
    unittest.main()
