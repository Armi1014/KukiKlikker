import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class DimensionProfileMigrationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_load_game_seeds_legacy_level_xp_before_profile_build(self):
        marker = "before dimensions.profiles existed."
        build_call = "dimension_profiles = _build_dimension_profiles_from_payload(data)"
        self.assertIn(marker, self.source)
        self.assertIn(build_call, self.source)
        self.assertLess(self.source.find(marker), self.source.find(build_call))

    def test_legacy_level_xp_fields_are_read(self):
        self.assertIn("level = max(1, int(data.get(\"level\", level)))", self.source)
        self.assertIn(
            "xp_for_next_level = max(1, int(data.get(\"xp_for_next_level\", calculate_xp_for_level(level))))",
            self.source,
        )
        self.assertIn("current_xp = max(0, int(data.get(\"current_xp\", 0)))", self.source)


if __name__ == "__main__":
    unittest.main()
