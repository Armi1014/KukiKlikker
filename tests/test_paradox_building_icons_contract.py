import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxBuildingIconsContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_paradox_icon_builder_exists(self):
        self.assertIn("def _create_paradox_building_icon_image(building_id, size=24):", self.source)
        self.assertIn("if building_id == \"cursor\":", self.source)
        self.assertIn("elif building_id == \"time_lab\":", self.source)

    def test_building_icons_are_built_for_both_dimensions(self):
        self.assertIn("building_icons_by_dimension = {", self.source)
        self.assertIn("DEFAULT_DIMENSION_ID: icons_default", self.source)
        self.assertIn("CHRONO_RIFT_ID: icons_paradox", self.source)

    def test_building_buttons_use_active_dimension_icon_map(self):
        self.assertIn("def _active_building_icon_map():", self.source)
        self.assertIn("icon = _active_building_icon_map().get(building_id)", self.source)
        self.assertIn("apply_building_button_icon(button_widget, model.item_id)", self.source)


if __name__ == "__main__":
    unittest.main()
