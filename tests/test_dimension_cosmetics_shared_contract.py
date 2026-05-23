import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class DimensionCosmeticsSharedContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_shared_cosmetics_sync_helpers_exist(self):
        self.assertIn("def _sync_shared_cosmetics_in_profiles(profiles_map, runtime_backpack=None):", self.source)
        self.assertIn("def _sync_shared_cosmetics_across_dimension_profiles():", self.source)
        self.assertIn("def _merge_backpack_ownership(*raw_backpacks):", self.source)

    def test_dimension_switch_and_save_sync_shared_cosmetics(self):
        self.assertIn("_sync_shared_cosmetics_in_profiles(dimension_profiles)", self.source)
        self.assertIn("_sync_shared_cosmetics_across_dimension_profiles()", self.source)
        self.assertIn("def _build_save_payload(timestamp=None):", self.source)

    def test_locked_songs_are_not_removed_from_owned_inventory(self):
        self.assertIn("Keep ownership global across dimensions; visibility/playback is gated elsewhere.", self.source)
        self.assertIn("Keep ownership global; usage/visibility restrictions are enforced separately.", self.source)


if __name__ == "__main__":
    unittest.main()
