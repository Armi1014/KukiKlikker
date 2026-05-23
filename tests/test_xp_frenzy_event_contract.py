import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class XpFrenzyEventContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_xp_frenzy_constants_and_weight_exist(self):
        self.assertIn("XP_FRENZY_DURATION_SEC = 45", self.source)
        self.assertIn("XP_FRENZY_GAIN_MULTIPLIER = 2.0", self.source)
        self.assertIn('"xp_frenzy": 2', self.source)

    def test_xp_gain_multiplier_applies_event_bonus(self):
        self.assertIn("def get_xp_gain_multiplier():", self.source)
        self.assertIn("event_xp = XP_FRENZY_GAIN_MULTIPLIER if is_xp_frenzy_active() else 1.0", self.source)
        self.assertIn("return max(0.0, base_xp * prestige_xp * event_xp)", self.source)

    def test_random_event_pool_and_dispatch_include_xp_frenzy(self):
        self.assertIn("if not is_xp_frenzy_active(now_ts):", self.source)
        self.assertIn('event_choices.append("xp_frenzy")', self.source)
        self.assertIn('elif chosen_event == "xp_frenzy":', self.source)
        self.assertIn("trigger_xp_frenzy_event()", self.source)

    def test_xp_frenzy_is_saved_loaded_and_expires(self):
        self.assertIn('"xp_frenzy_until_ts": float(xp_frenzy_until_ts)', self.source)
        self.assertIn('"xp_frenzy_until_ts",', self.source)
        self.assertIn("if xp_frenzy_until_ts > 0 and now_ts >= xp_frenzy_until_ts:", self.source)
        self.assertIn('"XP Frenzy Ended"', self.source)


if __name__ == "__main__":
    unittest.main()
