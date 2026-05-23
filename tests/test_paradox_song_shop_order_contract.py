import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxSongShopOrderContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_effective_song_price_helper_exists(self):
        self.assertIn("def _song_effective_base_price(song_key, base_price=None, dimension_id=None):", self.source)
        self.assertIn("if song_key_norm in _available_free_song_keys_for_dimension(dim_id):", self.source)
        self.assertIn("return 0", self.source)

    def test_song_shop_sort_uses_effective_song_price(self):
        self.assertIn("_song_effective_base_price(", self.source)
        self.assertIn("dimension_id=active_dimension_id", self.source)

    def test_song_rows_render_and_buy_with_effective_price(self):
        self.assertIn("song_price = _song_effective_base_price(", self.source)
        self.assertIn("base_price = _song_effective_base_price(", self.source)


if __name__ == "__main__":
    unittest.main()
