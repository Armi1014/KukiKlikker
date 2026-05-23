import ast
import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _load_functions(source_text: str, names: set[str]) -> dict:
    tree = ast.parse(source_text)
    selected = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            selected.append(node)
    selected_names = {fn.name for fn in selected}
    missing = names.difference(selected_names)
    if missing:
        raise AssertionError(f"Missing functions for test harness: {sorted(missing)}")
    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)
    namespace = {
        "PLAYFAB_STAT_INT_MAX": 2_147_483_647,
        "PLAYFAB_SCORE_SPLIT_BASE": 2_147_483_648,
    }
    exec(compile(mod, "<leaderboard_score_extension>", "exec"), namespace, namespace)
    return namespace


class LeaderboardScoreExtensionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()
        cls.runtime = _load_functions(
            cls.source,
            {
                "_sanitize_playfab_stat_name",
                "_clamp_playfab_stat_value",
                "_non_negative_int",
                "_split_playfab_score_value",
                "_resolve_playfab_entry_score",
                "_build_playfab_statistics_payload",
            },
        )
        cls.runtime.update(
            {
                "PLAYFAB_STAT_INT_MAX": 2_147_483_647,
                "PLAYFAB_SCORE_SPLIT_BASE": 2_147_483_648,
                "playfab_stat_name": "HighScore",
                "playfab_score_hi_stat_name": "HighScoreHi",
                "playfab_score_lo_stat_name": "HighScoreLo",
                "playfab_cps_stat_name": "CurrentCPS",
                "playfab_level_stat_name": "PlayerLevel",
                "playfab_prestige_stat_name": "PrestigeResets",
                "playfab_updated_stat_name": "LastUpdatedTs",
            }
        )

    def test_payload_splits_large_score_into_hi_lo_stats(self):
        build_payload = self.runtime["_build_playfab_statistics_payload"]
        payload = build_payload(3_000_000_000, 250, 12, 4, 1_700_000_000)
        values = payload["values"]

        self.assertEqual(2_147_483_647, values["score"])
        self.assertEqual(1, values["score_hi"])
        self.assertEqual(852_516_352, values["score_lo"])
        self.assertTrue(payload["score_capped"])

        stats_by_name = {
            row["StatisticName"]: row["Value"]
            for row in payload["statistics"]
        }
        self.assertEqual(2_147_483_647, stats_by_name["HighScore"])
        self.assertEqual(1, stats_by_name["HighScoreHi"])
        self.assertEqual(852_516_352, stats_by_name["HighScoreLo"])

    def test_resolve_entry_score_reconstructs_full_value(self):
        resolve = self.runtime["_resolve_playfab_entry_score"]
        entry = {"PlayFabId": "ABC123", "StatValue": 2_147_483_647}
        score = resolve(
            entry,
            score_hi_map={"ABC123": 1},
            score_lo_map={"ABC123": 852_516_352},
        )
        self.assertEqual(3_000_000_000, score)

    def test_resolve_entry_score_uses_hi_part_when_lo_missing(self):
        resolve = self.runtime["_resolve_playfab_entry_score"]
        entry = {"PlayFabId": "ABC123", "StatValue": 2_147_483_647}
        self.assertEqual(2_147_483_648, resolve(entry, score_hi_map={"ABC123": 1}, score_lo_map={}))
        self.assertEqual(2_147_483_647, resolve(entry, score_hi_map={}, score_lo_map={}))

    def test_submit_path_checks_hi_lo_deltas(self):
        self.assertRegex(self.source, r"score_hi_value\s*!=\s*int\(playfab_last_submitted_score_hi\)")
        self.assertRegex(self.source, r"score_lo_value\s*!=\s*int\(playfab_last_submitted_score_lo\)")


if __name__ == "__main__":
    unittest.main()
