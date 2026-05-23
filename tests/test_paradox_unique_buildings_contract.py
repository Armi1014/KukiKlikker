import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxUniqueBuildingsContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_paradox_building_name_overrides_cover_all_tiers(self):
        self.assertIn("PARADOX_BUILDING_NAME_OVERRIDES = {", self.source)
        for tier_id in (
            "cursor",
            "assistant",
            "oven",
            "bakery",
            "factory",
            "mine",
            "portal",
            "reactor",
            "time_lab",
        ):
            self.assertIn(f'"{tier_id}":', self.source)

    def test_building_display_name_helper_is_dimension_aware(self):
        self.assertIn("def get_building_display_name(tier_id, fallback_name=None, dimension_id=None):", self.source)
        self.assertIn("if dim_id == CHRONO_RIFT_ID:", self.source)
        self.assertIn("PARADOX_BUILDING_NAME_OVERRIDES.get(tier_key, \"\")", self.source)

    def test_shop_models_and_purchase_notifies_use_display_name_helper(self):
        self.assertIn("building_name=_building_name_for_dimension", self.source)
        self.assertIn("building_name = get_building_display_name(", self.source)
        self.assertIn("reward_building_name = get_building_display_name(", self.source)


if __name__ == "__main__":
    unittest.main()
