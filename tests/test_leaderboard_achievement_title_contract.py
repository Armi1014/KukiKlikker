import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class LeaderboardAchievementTitleContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_default_achievements_stat_name_exists(self):
        self.assertIn(
            'playfab_achievements_stat_name = os.getenv("PLAYFAB_ACHIEVEMENTS_STAT_NAME", "AchievementsCount")',
            self.source,
        )

    def test_submit_tracks_achievement_count(self):
        self.assertRegex(
            self.source,
            r"raw_achievements_value\s*=\s*int\(max\(0,\s*int\(get_tracked_achievement_counts\(\)\.get\(\"unlocked\",\s*0\)\)\)\)",
        )
        self.assertRegex(
            self.source,
            r"achievements_value\s*!=\s*int\(playfab_last_submitted_achievements\)",
        )

    def test_leaderboard_includes_achievements_column_and_completionist_title(self):
        self.assertIn('"achievements": "Achv"', self.source)
        self.assertIn("PLAYFAB_ACHIEVEMENT_MASTER_TITLE = \"Completionist\"", self.source)
        self.assertIn("achievements_map=playfab_cached_achievements_by_player", self.source)
        self.assertRegex(
            self.source,
            r"and\s+int\(achievements_value\)\s*>=\s*int\(achievement_total_tracked\)",
        )


if __name__ == "__main__":
    unittest.main()
