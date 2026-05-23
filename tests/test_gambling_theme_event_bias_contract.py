import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class GamblingThemeEventBiasContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_gambling_theme_constants_exist(self):
        self.assertIn('GAMBLING_THEME_REQUIRED_SONG = "euro"', self.source)
        self.assertIn('GAMBLING_THEME_REQUIRED_SKIN = "gambling"', self.source)
        self.assertIn('GAMBLING_THEME_REQUIRED_BACKGROUND = "gambling"', self.source)
        self.assertIn("GAMBLING_THEME_EVENT_WEIGHT_MULTIPLIER = 5", self.source)

    def test_gambling_theme_helper_checks_song_skin_and_background(self):
        self.assertIn("def has_gambling_theme_set_equipped():", self.source)
        self.assertIn("current_song", self.source)
        self.assertIn("current_skin", self.source)
        self.assertIn("current_background", self.source)

    def test_random_event_weighting_boosts_gamble_when_theme_equipped(self):
        self.assertIn("gambling_theme_equipped = has_gambling_theme_set_equipped()", self.source)
        self.assertIn('if event_name == "gamble" and gambling_theme_equipped:', self.source)
        self.assertIn("weight * GAMBLING_THEME_EVENT_WEIGHT_MULTIPLIER", self.source)


if __name__ == "__main__":
    unittest.main()
