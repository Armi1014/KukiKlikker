import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class ParadoxFreeSongContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_paradox_default_free_song_constant_is_present(self):
        self.assertIn('PARADOX_DEFAULT_FREE_SONG_KEYS = ("illuminati",)', self.source)

    def test_dimension_free_song_helper_includes_paradox_song(self):
        self.assertIn("def _available_free_song_keys_for_dimension(dimension_id=None):", self.source)
        self.assertIn("if dim_id == CHRONO_RIFT_ID:", self.source)
        self.assertIn("for paradox_key in PARADOX_DEFAULT_FREE_SONG_KEYS:", self.source)

    def test_dimension_profile_defaults_use_dimension_free_song_list(self):
        self.assertIn("def _default_dimension_profile_payload(dimension_id=DEFAULT_DIMENSION_ID):", self.source)
        self.assertIn("starter_songs = _available_free_song_keys_for_dimension(dimension_id)", self.source)
        self.assertIn("_ensure_default_free_songs_owned(dimension_id=normalized_dimension_id)", self.source)


if __name__ == "__main__":
    unittest.main()
