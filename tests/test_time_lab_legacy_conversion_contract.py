import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class TimeLabLegacyConversionContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_legacy_time_lab_conversion_is_automatic_without_prompt(self):
        self.assertIn("def _resolve_legacy_time_lab_ownership():", self.source)
        self.assertIn("Legacy saves with unconfirmed free Time Lab ownership are auto-converted.", self.source)
        self.assertNotIn("Did you buy your Time Lab manually?", self.source)
        self.assertIn("notify(\"Legacy free Time Lab converted to +1 Portal.\")", self.source)


if __name__ == "__main__":
    unittest.main()
