import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class LeaderboardPlaytimeMetricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_default_playtime_stat_name_exists(self):
        self.assertIn(
            'playfab_playtime_stat_name = os.getenv("PLAYFAB_PLAYTIME_STAT_NAME", "TotalPlaytimeSec")',
            self.source,
        )

    def test_submit_uses_total_playtime_seconds(self):
        self.assertRegex(
            self.source,
            r"raw_playtime_value\s*=\s*int\(max\(0,\s*round\(float\(_get_total_playtime_seconds\(\)\)\)\)\)",
        )

    def test_snapshot_and_board_include_playtime(self):
        self.assertIn("playtime_map = _playfab_get_stat_lookup(playfab_playtime_stat_name", self.source)
        self.assertIn('"playtime": "Playtime"', self.source)
        self.assertRegex(
            self.source,
            r"tree_columns\s*=\s*\([\s\S]*\"playtime\"[\s\S]*\)",
        )


if __name__ == "__main__":
    unittest.main()
