import unittest
from unittest import mock

from economy import PlayerEconomyState, load_economy_engine


class EconomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_economy_engine()

    def test_building_cost_is_monotonic(self):
        for building in self.engine.config.buildings:
            b_id = building["id"]
            costs = [self.engine.next_building_cost(b_id, owned=i) for i in range(20)]
            for idx in range(1, len(costs)):
                self.assertGreater(costs[idx], costs[idx - 1], f"{b_id} cost should strictly increase")

    def test_building_delta_cps_positive(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 10**9
        for b in self.engine.config.buildings:
            b_id = b["id"]
            delta = self.engine.building_delta_cps(state, b_id)
            self.assertGreater(delta, 0.0, f"{b_id} should increase CPS")

    def test_prestige_is_sublinear(self):
        low = self.engine.prestige_points_from_lifetime(10_000_000)
        high = self.engine.prestige_points_from_lifetime(100_000_000)
        self.assertGreater(high, low)
        self.assertLess(high, low * 10, "Prestige should scale sublinearly vs lifetime cookies")

    def test_projected_prestige_gain_fields(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 5_000_000
        projection = self.engine.projected_prestige_gain(state)
        self.assertIn("gain_points", projection)
        self.assertIn("gain_factor", projection)
        self.assertGreaterEqual(projection["gain_factor"], 1.0)

    def test_high_prestige_points_still_increase_meaningfully(self):
        current = self.engine.prestige_multiplier(1_578)
        after_reset = self.engine.prestige_multiplier(3_446)
        self.assertGreater(after_reset, current)
        self.assertGreater(after_reset / current, 1.08)

    def test_legacy_migration_preserves_progress(self):
        legacy = {
            "clicks": 12345,
            "click_multiplier": 10.125,
            "offline_level": 12,
            "offline_upgrade_purchased": True,
            "crit_chance_level": 4,
            "crit_power_level": 3,
            "xp_boost_level": 2,
        }
        migrated = self.engine.migrate_legacy_save(legacy)
        state = PlayerEconomyState.from_dict(migrated, self.engine.building_ids)

        self.assertGreaterEqual(state.cookies, 12345)
        self.assertGreaterEqual(state.lifetime_cookies, state.cookies)
        self.assertEqual(state.crit_chance_level, 4)
        self.assertEqual(state.crit_power_level, 3)
        self.assertEqual(state.xp_boost_level, 2)
        self.assertTrue(any(v > 0 for v in state.buildings.values()))

    def test_time_lab_has_one_time_max_owned(self):
        self.assertEqual(1, self.engine.building_max_owned("time_lab"))
        self.assertIsNone(self.engine.building_max_owned("reactor"))
        self.assertIsNone(self.engine.building_max_owned("cursor"))

    def test_remaining_capacity_hits_zero_at_cap(self):
        state = self.engine.default_player_state()
        state.buildings["time_lab"] = 1
        self.engine.normalize_state(state)
        self.assertEqual(0, self.engine.building_remaining_capacity(state, "time_lab"))

    def test_building_delta_cps_does_not_mutate_state(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 10**9
        state.buildings["cursor"] = 5
        before = state.to_dict()

        delta = self.engine.building_delta_cps(state, "cursor")

        self.assertGreater(delta, 0.0)
        self.assertEqual(before, state.to_dict())

    def test_upgrade_delta_cps_equivalent_does_not_mutate_state(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 10**9
        state.buildings["cursor"] = 100
        state.buildings["assistant"] = 20
        state.click_upgrade_level = 4
        state.crit_chance_level = 3
        state.crit_power_level = 2
        state.xp_boost_level = 1
        before = state.to_dict()

        for upgrade_id in ("click_power", "crit_chance", "crit_power", "xp_boost"):
            delta = self.engine.upgrade_delta_cps_equivalent(
                state,
                upgrade_id,
                clicks_per_second=12.0,
            )
            self.assertGreaterEqual(delta, 0.0)

        self.assertEqual(before, state.to_dict())

    def test_building_delta_cps_restores_state_on_exception(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 10**9
        state.buildings["cursor"] = 7
        before = state.to_dict()

        with mock.patch.object(
            self.engine,
            "total_passive_cps",
            side_effect=[123.0, RuntimeError("forced-total-passive-cps-failure")],
        ):
            with self.assertRaises(RuntimeError):
                self.engine.building_delta_cps(state, "cursor")

        self.assertEqual(before, state.to_dict())

    def test_upgrade_delta_cps_equivalent_restores_state_on_exception(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 10**9
        state.click_upgrade_level = 3
        before = state.to_dict()

        with mock.patch.object(
            self.engine,
            "total_equivalent_cps",
            side_effect=[55.0, RuntimeError("forced-total-equivalent-cps-failure")],
        ):
            with self.assertRaises(RuntimeError):
                self.engine.upgrade_delta_cps_equivalent(state, "click_power", clicks_per_second=10.0)

        self.assertEqual(before, state.to_dict())


if __name__ == "__main__":
    unittest.main()
