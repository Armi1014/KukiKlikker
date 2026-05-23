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


class WrongButtonAchievementContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_achievement_exists(self):
        self.assertIn('"wrong_button": {"name": "Wrong Button"', self.source)
        self.assertIn('"description": "Right-click the cookie once"', self.source)

    def test_right_click_handler_unlocks_achievement(self):
        body = _function_body(self.source, "on_cookie_right_click")
        self.assertIn('unlock_achievement("wrong_button")', body)
        self.assertIn('return "break"', body)

    def test_cookie_button_binds_right_click(self):
        self.assertIn('button.bind("<Button-3>", on_cookie_right_click, add="+")', self.source)


if __name__ == "__main__":
    unittest.main()
