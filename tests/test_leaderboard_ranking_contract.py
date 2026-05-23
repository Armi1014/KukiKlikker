import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class LeaderboardRankingContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_rank_uses_reconstructed_score_order(self):
        self.assertIn("def _apply_reconstructed_score_ranks(rows):", self.source)
        self.assertRegex(
            self.source,
            r"_apply_reconstructed_score_ranks\(rows\)",
        )
        self.assertIn('"server_rank": server_rank', self.source)

    def test_me_rank_prefers_reconstructed_rank_map(self):
        self.assertRegex(
            self.source,
            r"ranks_by_player\s*=\s*\{",
        )
        self.assertRegex(
            self.source,
            r"if me_id and me_id in ranks_by_player:\s*\n\s*rank = int\(ranks_by_player.get\(me_id, rank\)\)",
        )


if __name__ == "__main__":
    unittest.main()
