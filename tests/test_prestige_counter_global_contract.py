import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class PrestigeCounterGlobalContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_global_prestige_resets_helper_exists(self):
        self.assertIn("def get_global_prestige_resets():", self.source)
        self.assertIn("Total prestige resets across all dimension profiles", self.source)

    def test_marathon_contribution_uses_global_resets(self):
        self.assertIn("current_resets = int(get_global_prestige_resets())", self.source)
        self.assertIn("def get_local_prestige_marathon_contribution(now_ts=None):", self.source)
        self.assertIn("def _ensure_prestige_marathon_baseline(now_ts=None):", self.source)


if __name__ == "__main__":
    unittest.main()
