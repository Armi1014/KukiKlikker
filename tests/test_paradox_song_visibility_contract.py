import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxSongVisibilityContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_dimension_locked_song_helper_exists(self):
        self.assertIn("def _dimension_locked_song_keys(dimension_id=None):", self.source)
        self.assertIn("if dim_id == CHRONO_RIFT_ID:", self.source)
        self.assertIn("PARADOX_DEFAULT_FREE_SONG_KEYS", self.source)

    def test_visible_song_items_filters_dimension_locked_songs(self):
        self.assertIn("hidden_keys = _dimension_locked_song_keys(active_dimension_id)", self.source)
        self.assertIn("if song_key not in hidden_keys", self.source)

    def test_dimension_normalization_strips_locked_song_outside_paradox(self):
        self.assertIn("for locked_song in _dimension_locked_song_keys(dimension_id):", self.source)
        self.assertIn("if raw_song and raw_song in locked_song_keys:", self.source)

    def test_play_song_blocks_dimension_locked_song(self):
        self.assertIn("if str(song_key or \"\").strip() in _dimension_locked_song_keys(_active_dimension_id()):", self.source)
        self.assertIn("This song can only be used in the Paradox Dimension.", self.source)


if __name__ == "__main__":
    unittest.main()
