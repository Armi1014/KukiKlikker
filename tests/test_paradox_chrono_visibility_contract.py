import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxChronoVisibilityContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_dimension_invariant_helper_exists(self):
        self.assertIn("def _enforce_dimension_state_invariants():", self.source)
        self.assertIn("normalized = normalize_dimension_state(dimensions_state)", self.source)

    def test_chrono_ui_visibility_uses_shared_helper(self):
        self.assertIn("show_chrono_ui = _should_show_chrono_ui()", self.source)
        self.assertIn("if not _should_show_chrono_ui():", self.source)
        self.assertIn("def trigger_rift_event():", self.source)
        self.assertIn("def schedule_rift_event():", self.source)

    def test_chrono_shop_is_blocked_outside_paradox(self):
        self.assertIn("def open_chrono_shard_shop():", self.source)
        self.assertIn("if not _is_chrono_rift_unlocked():", self.source)
        self.assertIn("if not _should_show_chrono_ui():", self.source)
        self.assertIn("Chrono Shop is only available inside the Paradox Dimension.", self.source)

    def test_illuminati_stays_dimension_locked(self):
        self.assertIn("def _available_free_song_keys_for_dimension(dimension_id=None):", self.source)
        self.assertIn("if dim_id == CHRONO_RIFT_ID and _is_chrono_rift_unlocked():", self.source)
        self.assertIn("PARADOX_DEFAULT_FREE_SONG_KEYS", self.source)


if __name__ == "__main__":
    unittest.main()
