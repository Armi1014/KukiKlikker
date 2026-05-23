import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxGateRequirementsVisibilityContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_dimensions_menu_hides_gate_requirement_sections_after_unlock(self):
        self.assertIn("def _set_gate_requirement_sections_visible(visible):", self.source)
        self.assertIn("widgets = (progress_box, requirements_box)", self.source)
        self.assertIn("widget.pack_forget()", self.source)
        self.assertIn("_set_gate_requirement_sections_visible(False)", self.source)
        self.assertIn("_set_gate_requirement_sections_visible(True)", self.source)


if __name__ == "__main__":
    unittest.main()
