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


class ScrollSafetyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_mousewheel_helper_exists(self):
        self.assertIn("def _mousewheel_steps_from_event(event):", self.source)
        self.assertIn("def _safe_int(value, default=0):", self.source)

    def test_achievements_use_safe_mousewheel_parser(self):
        achievements_body = _function_body(self.source, "open_achievements")
        self.assertIn("_mousewheel_steps_from_event(event)", achievements_body)
        self.assertNotIn('int(getattr(event, "num"', achievements_body)
        self.assertNotIn('int(getattr(event, "delta"', achievements_body)


if __name__ == "__main__":
    unittest.main()
