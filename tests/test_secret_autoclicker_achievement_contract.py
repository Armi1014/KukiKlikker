import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _function_body(source_text: str, fn_name: str) -> str:
    match = re.search(rf"def {re.escape(fn_name)}\([^\)]*\):(?P<body>.*?)(?:\n\ndef |\Z)", source_text, re.DOTALL)
    if not match:
        raise AssertionError(f"Missing function: {fn_name}")
    return match.group("body")


class SecretAutoclickerAchievementContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_secret_achievement_definition_exists(self):
        self.assertIn('"definitely_not_autoclicker"', self.source)
        self.assertIn('"name": "Definitely Not an AutoClicker"', self.source)
        self.assertIn('"description": "Click faster than 20 clicks per second"', self.source)
        self.assertIn('"hidden": True', self.source)

    def test_increment_clicks_unlocks_secret_on_high_click_rate(self):
        body = _function_body(self.source, "increment_clicks")
        self.assertIn("click_rate_now = get_recent_click_rate()", body)
        self.assertIn("click_rate_now > float(SECRET_AUTOCLICKER_THRESHOLD_CPS)", body)
        self.assertIn('unlock_achievement("definitely_not_autoclicker")', body)

    def test_achievements_menu_excludes_hidden_from_main_counts(self):
        body = _function_body(self.source, "open_achievements")
        self.assertIn("tracked_rows = [row for row in all_rows if not is_hidden_achievement(row[0], row[1])]", body)
        self.assertIn('"all": len(tracked_rows)', body)
        self.assertIn("secret_unlocked_rows = [row for row in all_rows if is_hidden_achievement(row[0], row[1]) and row[2]]", body)
        self.assertIn('"secret": len(secret_unlocked_rows)', body)
        self.assertIn('if mode == "secret"', body)
        self.assertIn('visible_rows = sorted(secret_unlocked_rows', body)
        self.assertIn('filter_labels = {"all": "All", "unlocked": "Unlocked", "locked": "Locked", "secret": "Secret"}', body)
        self.assertIn('"secret": secret_btn', body)
        self.assertIn("if secret_button is not None:", body)
        self.assertIn("visible_rows = sorted(\n                tracked_rows,", body)


if __name__ == "__main__":
    unittest.main()
