import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class LeaderboardPrestigeMetricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_default_prestige_stat_name_is_resets(self):
        self.assertIn(
            'playfab_prestige_stat_name = os.getenv("PLAYFAB_PRESTIGE_STAT_NAME", "PrestigeResets")',
            self.source,
        )

    def test_submit_uses_prestige_resets_not_points(self):
        self.assertRegex(
            self.source,
            r"raw_prestige_value\s*=\s*int\(max\(0,\s*int\(get_global_prestige_resets\(\)\)\)\)",
        )
        self.assertNotRegex(
            self.source,
            r"raw_prestige_value\s*=\s*int\(max\(0,\s*int\(economy_state\.prestige_points\)\)\)",
        )

    def test_leaderboard_column_is_named_resets(self):
        self.assertIn('"prestige": "Resets"', self.source)


if __name__ == "__main__":
    unittest.main()
