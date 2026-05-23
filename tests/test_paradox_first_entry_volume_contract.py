import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxFirstEntryVolumeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_first_entry_to_paradox_sets_music_volume_to_five_percent(self):
        self.assertIn("if first_time_entry:", self.source)
        self.assertIn("if dim_id == CHRONO_RIFT_ID:", self.source)
        self.assertIn("change_volume(5.0)", self.source)


if __name__ == "__main__":
    unittest.main()
