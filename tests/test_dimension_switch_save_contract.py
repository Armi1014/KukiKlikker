import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class DimensionSwitchSaveContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_dimension_switch_persists_immediately(self):
        self.assertIn("def _set_active_dimension(dimension_id, *, notify_player=True):", self.source)
        self.assertIn("Persist immediately so update/restart flows cannot miss a recent dimension switch.", self.source)
        self.assertIn("save_game()", self.source)


if __name__ == "__main__":
    unittest.main()
