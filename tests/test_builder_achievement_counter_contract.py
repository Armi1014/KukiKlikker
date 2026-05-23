import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class BuilderAchievementCounterContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_builder_milestone_table_exists(self):
        self.assertIn("BUILDER_ACHIEVEMENT_MILESTONES =", self.source)
        self.assertIn("(25, \"builder_25\")", self.source)
        self.assertIn("(600, \"builder_600\")", self.source)

    def test_stats_counter_shows_total_buildings_only(self):
        self.assertIn("stats_buildings_var = tk.StringVar(value=\"Buildings: 0\")", self.source)
        self.assertRegex(
            self.source,
            r"stats_buildings_var\.set\(f\"Buildings: \{int\(get_total_buildings_owned\(\)\):,\}\"\)",
        )


if __name__ == "__main__":
    unittest.main()
