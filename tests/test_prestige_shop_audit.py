import ast
import re
import unittest
from pathlib import Path

from economy import PlayerEconomyState, load_economy_engine


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _extract_prestige_shop_upgrades(source_text: str) -> dict:
    tree = ast.parse(source_text)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "PRESTIGE_SHOP_UPGRADES":
                value = ast.literal_eval(node.value)
                if isinstance(value, dict):
                    return value
    raise AssertionError("Could not locate PRESTIGE_SHOP_UPGRADES in main.py")


def _assert_function_contains(test_case: unittest.TestCase, source_text: str, fn_name: str, expected_fragment: str):
    pattern = rf"def {re.escape(fn_name)}\([^\)]*\):(?P<body>.*?)(?:\n\ndef |\Z)"
    match = re.search(pattern, source_text, re.DOTALL)
    test_case.assertIsNotNone(match, f"Missing function: {fn_name}")
    test_case.assertIn(expected_fragment, match.group("body"), f"{fn_name} should contain: {expected_fragment}")


class PrestigeShopAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()
        cls.upgrades = _extract_prestige_shop_upgrades(cls.source)
        cls.engine = load_economy_engine()

    def test_prestige_upgrade_catalog_is_complete(self):
        expected_ids = {
            "offline_multiplier",
            "upgrade_level_cap",
            "xp_boost_prestige",
            "global_discount",
            "prestige_gain_bonus",
            "friendship_upgrade",
        }
        self.assertEqual(expected_ids, set(self.upgrades.keys()))
        required_fields = {"name", "desc", "kind", "base_cost", "cost_step", "cost_step_every", "max_level"}
        for upgrade_id, cfg in self.upgrades.items():
            self.assertTrue(required_fields.issubset(cfg.keys()), f"{upgrade_id} missing required fields")

    def test_prestige_upgrade_cost_curve_is_monotonic(self):
        for upgrade_id, cfg in self.upgrades.items():
            base_cost = int(cfg.get("base_cost", 1))
            step_cost = int(cfg.get("cost_step", 1))
            step_every = max(1, int(cfg.get("cost_step_every", 1)))
            max_level = max(0, int(cfg.get("max_level", 0)))
            costs = [
                int(base_cost + ((level // step_every) * step_cost))
                for level in range(max_level)
            ]
            for idx in range(1, len(costs)):
                self.assertGreaterEqual(
                    costs[idx],
                    costs[idx - 1],
                    f"{upgrade_id} cost should not decrease",
                )

    def test_each_prestige_upgrade_has_runtime_effect_hook(self):
        _assert_function_contains(
            self,
            self.source,
            "get_offline_earnings_multiplier",
            'get_prestige_shop_level("offline_multiplier")',
        )
        _assert_function_contains(
            self,
            self.source,
            "get_upgrade_level_cap",
            "get_prestige_upgrade_level_cap_bonus()",
        )
        _assert_function_contains(
            self,
            self.source,
            "get_xp_gain_multiplier",
            'get_prestige_shop_multiplier("xp_boost_prestige")',
        )
        _assert_function_contains(
            self,
            self.source,
            "get_purchase_cost_multiplier",
            "get_prestige_discount_multiplier()",
        )
        _assert_function_contains(
            self,
            self.source,
            "get_projected_prestige_gain_with_shop_bonus",
            "get_prestige_points_gain_multiplier()",
        )
        _assert_function_contains(
            self,
            self.source,
            "get_merchant_win_chance",
            'get_prestige_shop_level("friendship_upgrade")',
        )
        _assert_function_contains(
            self,
            self.source,
            "spawn_merchant_event",
            "get_merchant_win_chance()",
        )
        _assert_function_contains(
            self,
            self.source,
            "merchant_double_or_nothing",
            "get_merchant_win_chance()",
        )

    def test_global_discount_does_not_apply_to_cosmetics(self):
        cosmetic_purchase_calls = re.findall(
            r"apply_purchase_price_modifiers\(\s*base_price\s*,\s*include_prestige_discount=False\s*\)",
            self.source,
        )
        self.assertEqual(3, len(cosmetic_purchase_calls))

        cosmetic_display_calls = re.findall(
            r"format_price_with_modifiers\(\s*[a-z_]+_price,\s*include_prestige_discount=False,\s*\)",
            self.source,
        )
        self.assertEqual(3, len(cosmetic_display_calls))

        self.assertRegex(
            self.source,
            r"(?s)def buy_building\(.*?apply_purchase_price_modifiers\(base_cost\)",
            "Building purchases should still include prestige discount.",
        )
        self.assertRegex(
            self.source,
            r"(?s)def buy_upgrade_by_id\(.*?apply_purchase_price_modifiers\(base_cost\)",
            "Upgrade purchases should still include prestige discount.",
        )

    def test_prestige_state_round_trip_preserves_shop_levels(self):
        payload = {
            "cookies": 12345,
            "lifetime_cookies": 987654,
            "buildings": {b_id: 1 for b_id in self.engine.building_ids},
            "prestige_points": 80,
            "prestige_resets": 2,
            "prestige_spent_points": 14,
            "prestige_shop_levels": {
                "offline_multiplier": 2,
                "upgrade_level_cap": 1,
                "xp_boost_prestige": 3,
                "global_discount": 4,
                "prestige_gain_bonus": 2,
                "friendship_upgrade": 1,
            },
        }
        state = PlayerEconomyState.from_dict(payload, self.engine.building_ids)
        restored = PlayerEconomyState.from_dict(state.to_dict(), self.engine.building_ids)
        self.assertEqual(state.prestige_points, restored.prestige_points)
        self.assertEqual(state.prestige_resets, restored.prestige_resets)
        self.assertEqual(state.prestige_spent_points, restored.prestige_spent_points)
        self.assertEqual(state.prestige_shop_levels, restored.prestige_shop_levels)

    def test_prestige_reset_keeps_shop_progress(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 500_000_000
        state.prestige_points = 20
        state.prestige_spent_points = 7
        state.prestige_resets = 1
        state.prestige_shop_levels = {
            "offline_multiplier": 2,
            "global_discount": 5,
            "xp_boost_prestige": 3,
            "friendship_upgrade": 4,
        }

        next_state = self.engine.apply_prestige_reset(state)
        self.assertEqual(2, next_state.prestige_resets)
        self.assertEqual(state.prestige_shop_levels, next_state.prestige_shop_levels)
        self.assertEqual(
            min(state.prestige_spent_points, next_state.prestige_points),
            next_state.prestige_spent_points,
        )
        self.assertGreaterEqual(next_state.prestige_points, state.prestige_points)


if __name__ == "__main__":
    unittest.main()
