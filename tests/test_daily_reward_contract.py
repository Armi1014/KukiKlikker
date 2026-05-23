import ast
import unittest
from datetime import date, timedelta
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
    if len(selected) != len(names):
        missing = names.difference({fn.name for fn in selected})
        raise AssertionError(f"Missing functions for test harness: {sorted(missing)}")

    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)
    namespace = {"date": date, "timedelta": timedelta}
    exec(compile(mod, "<daily_reward_helpers>", "exec"), namespace, namespace)
    return {name: namespace[name] for name in names}


class DailyRewardContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()
        cls.runtime_funcs = _load_functions(
            cls.source,
            {
                "_parse_iso_date",
                "_resolve_daily_reward_streak",
                "calculate_daily_reward_minutes",
                "calculate_daily_reward_cookies",
            },
        )
        globals_map = cls.runtime_funcs["calculate_daily_reward_minutes"].__globals__
        globals_map.update(
            {
                "DAILY_REWARD_BASE_MINUTES": 3.0,
                "DAILY_REWARD_MINUTES_STEP": 0.5,
                "DAILY_REWARD_MAX_MINUTES": 6.0,
                "DAILY_REWARD_MIN_COOKIES": 5_000,
            }
        )

    def test_minutes_scale_and_cap(self):
        calc = self.runtime_funcs["calculate_daily_reward_minutes"]
        self.assertEqual(3.0, calc(1))
        self.assertEqual(3.5, calc(2))
        self.assertEqual(6.0, calc(7))
        self.assertEqual(6.0, calc(99))

    def test_cookie_reward_formula_with_floor(self):
        calc = self.runtime_funcs["calculate_daily_reward_cookies"]
        self.assertEqual(18_000, calc(100, 1))
        self.assertEqual(5_000, calc(0, 1))
        self.assertEqual(5_000, calc(10, 7))
        self.assertEqual(36_000, calc(100, 7))

    def test_streak_resolution_cases(self):
        resolve = self.runtime_funcs["_resolve_daily_reward_streak"]
        today = date(2026, 2, 18)

        first_claim = resolve("", 0, today_date=today)
        self.assertTrue(first_claim["claim_due"])
        self.assertEqual(1, first_claim["next_streak"])

        same_day = resolve("2026-02-18", 4, today_date=today)
        self.assertFalse(same_day["claim_due"])
        self.assertEqual(4, same_day["next_streak"])

        consecutive = resolve("2026-02-17", 4, today_date=today)
        self.assertTrue(consecutive["claim_due"])
        self.assertEqual(5, consecutive["next_streak"])
        self.assertFalse(consecutive["reset"])

        gap_reset = resolve("2026-02-15", 4, today_date=today)
        self.assertTrue(gap_reset["claim_due"])
        self.assertEqual(1, gap_reset["next_streak"])
        self.assertTrue(gap_reset["reset"])

    def test_parse_iso_date_handles_invalid(self):
        parse = self.runtime_funcs["_parse_iso_date"]
        self.assertEqual(date(2026, 2, 18), parse("2026-02-18"))
        self.assertIsNone(parse("not-a-date"))


if __name__ == "__main__":
    unittest.main()
