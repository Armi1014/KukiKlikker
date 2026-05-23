import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class LevelRewardScalingContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_cookie_bonus_uses_economy_anchor(self):
        self.assertIn("def _level_reward_economy_anchor()", self.source)
        self.assertIn("def calculate_level_cookie_bonus(level_num):", self.source)
        self.assertIn("economy_anchor = _level_reward_economy_anchor()", self.source)
        self.assertRegex(
            self.source,
            r"stash_bonus = int\(max\(0\.0, float\(economy_state\.cookies\)\) \* min\(0\.02, 0\.004 \+ \(int\(level_num\) \* 0\.00012\)\)\)",
        )

    def test_level5_building_reward_scales_quantity(self):
        self.assertIn("def _scale_level_building_reward(level_num):", self.source)
        self.assertIn("max_grant = min(24, max(1, int(level_num) // 5))", self.source)
        self.assertIn("reward_tier, reward_qty, reward_nominal_value = _scale_level_building_reward(level)", self.source)
        self.assertIn("Building bonus: +{int(reward_qty)}x", self.source)

    def test_milestone_click_reward_can_grant_multiple_levels(self):
        self.assertIn("def calculate_milestone_click_upgrade_levels(level_num):", self.source)
        self.assertIn("scaled_levels = min(10, 2 + (max(0, int(level_num)) // 20))", self.source)
        self.assertIn("apply_click_upgrade_scaling(levels=click_upgrade_levels)", self.source)
        self.assertRegex(self.source, r"Free Click Upgrade \(\+\{click_upgrade_levels\} levels")


if __name__ == "__main__":
    unittest.main()
