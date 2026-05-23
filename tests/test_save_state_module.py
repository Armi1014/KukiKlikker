import unittest

from economy import PlayerEconomyState, load_economy_engine
from save_state import (
    load_economy_state_from_payload,
    normalize_first_billion_state,
    normalize_loaded_backpack,
    resolve_dimensions_state,
    resolve_total_playtime_seconds,
)


class SaveStateModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_economy_engine()

    def test_load_economy_state_from_payload_uses_v2_state_directly(self):
        state = self.engine.default_player_state()
        state.cookies = 12_345.0
        state.lifetime_cookies = 54_321.0
        state.buildings["cursor"] = 7
        payload = {
            "save_version": 2,
            "economy_state": state.to_dict(),
        }

        loaded = load_economy_state_from_payload(
            payload,
            economy_engine=self.engine,
            player_state_cls=PlayerEconomyState,
        )

        self.assertEqual(int(loaded.cookies), 12_345)
        self.assertEqual(int(loaded.lifetime_cookies), 54_321)
        self.assertEqual(int(loaded.buildings.get("cursor", 0)), 7)

    def test_load_economy_state_from_payload_rejects_non_dict_payload(self):
        with self.assertRaises(ValueError):
            load_economy_state_from_payload(
                None,
                economy_engine=self.engine,
                player_state_cls=PlayerEconomyState,
            )

    def test_load_economy_state_from_payload_migrates_legacy_schema(self):
        payload = {
            "save_version": 1,
            "clicks": 2_500,
            "lifetime_cookies": 4_000,
            "click_multiplier": 1.18,
            "crit_chance_level": 2,
            "crit_power_level": 1,
            "xp_boost_level": 1,
            "offline_level": 3,
            "offline_upgrade_purchased": True,
        }

        loaded = load_economy_state_from_payload(
            payload,
            economy_engine=self.engine,
            player_state_cls=PlayerEconomyState,
        )

        self.assertEqual(int(loaded.cookies), 2_500)
        self.assertGreaterEqual(int(loaded.lifetime_cookies), 4_000)
        self.assertGreaterEqual(max(int(v) for v in loaded.buildings.values()), 3)
        self.assertGreaterEqual(int(loaded.crit_chance_level), 0)

    def test_load_economy_state_from_payload_tolerates_non_numeric_save_version(self):
        state = self.engine.default_player_state()
        state.cookies = 111
        payload = {
            "save_version": "2x",
            "economy_state": state.to_dict(),
        }

        loaded = load_economy_state_from_payload(
            payload,
            economy_engine=self.engine,
            player_state_cls=PlayerEconomyState,
        )

        self.assertEqual(int(loaded.cookies), 111)

    def test_normalize_loaded_backpack_filters_invalid_and_keeps_defaults(self):
        result = normalize_loaded_backpack(
            {
                "songs": ["song_a", "unknown_song"],
                "skins": ["gold"],
                "backgrounds": ["bad_bg"],
            },
            songs={"song_a": {}, "song_b": {}},
            skins={"cookie": {}, "gold": {}},
            backgrounds={"white": {}, "sunset": {}},
            default_skin="cookie",
            default_background="white",
        )

        self.assertEqual(result["songs"], {"song_a"})
        self.assertEqual(result["skins"], {"gold", "cookie"})
        self.assertEqual(result["backgrounds"], {"white"})

    def test_normalize_loaded_backpack_handles_malformed_collection_types(self):
        result = normalize_loaded_backpack(
            {
                "songs": 123,
                "skins": "gold",
                "backgrounds": None,
            },
            songs={"song_a": {}},
            skins={"cookie": {}, "gold": {}},
            backgrounds={"white": {}},
            default_skin="cookie",
            default_background="white",
        )

        self.assertEqual(result["songs"], set())
        self.assertEqual(result["skins"], {"cookie"})
        self.assertEqual(result["backgrounds"], {"white"})

    def test_normalize_first_billion_state_requires_valid_winner_id(self):
        no_winner = normalize_first_billion_state(
            {
                "achieved": True,
                "player_id": "",
                "display_name": "Nobody",
                "score": 10,
                "updated_ts": 20,
            }
        )
        self.assertFalse(no_winner["achieved"])
        self.assertEqual(no_winner["player_id"], "")

        valid_winner = normalize_first_billion_state(
            {
                "achieved": True,
                "player_id": "ABCD1234",
                "display_name": "Winner",
                "score": "101",
                "updated_ts": "202",
            }
        )
        self.assertTrue(valid_winner["achieved"])
        self.assertEqual(valid_winner["player_id"], "ABCD1234")
        self.assertEqual(valid_winner["score"], 101)
        self.assertEqual(valid_winner["updated_ts"], 202)

    def test_resolve_total_playtime_seconds_prefers_total_and_fallback(self):
        self.assertEqual(
            resolve_total_playtime_seconds({"total_playtime_seconds": "123.5", "playtime_seconds": "5"}),
            123.5,
        )
        self.assertEqual(
            resolve_total_playtime_seconds({"playtime_seconds": "42"}),
            42.0,
        )
        self.assertEqual(
            resolve_total_playtime_seconds({"playtime_seconds": "bad"}),
            0.0,
        )
        self.assertEqual(
            resolve_total_playtime_seconds({"total_playtime_seconds": "-10"}),
            0.0,
        )

    def test_resolve_dimensions_state_defaults_when_missing(self):
        state = resolve_dimensions_state({"save_version": 2})
        self.assertEqual("default", state["active_dimension_id"])
        self.assertEqual(["default"], state["unlocked_dimension_ids"])
        self.assertEqual([], state["opened_gate_ids"])

    def test_resolve_dimensions_state_round_trip(self):
        payload = {
            "dimensions": {
                "active_dimension_id": "chrono_rift",
                "unlocked_dimension_ids": ["default", "chrono_rift"],
                "opened_gate_ids": ["chrono_rift"],
            }
        }
        normalized = resolve_dimensions_state(payload)
        self.assertEqual("chrono_rift", normalized["active_dimension_id"])
        self.assertEqual(["default", "chrono_rift"], normalized["unlocked_dimension_ids"])
        self.assertEqual(["chrono_rift"], normalized["opened_gate_ids"])

        round_trip = resolve_dimensions_state({"dimensions": normalized})
        self.assertEqual(normalized, round_trip)

    def test_resolve_dimensions_state_supports_legacy_top_level_keys(self):
        legacy_payload = {
            "active_dimension_id": "chrono_rift",
            "unlocked_dimension_ids": ["default", "chrono_rift"],
            "opened_gate_ids": ["chrono_rift"],
        }
        resolved = resolve_dimensions_state(legacy_payload)
        self.assertEqual("chrono_rift", resolved["active_dimension_id"])
        self.assertEqual(["default", "chrono_rift"], resolved["unlocked_dimension_ids"])
        self.assertEqual(["chrono_rift"], resolved["opened_gate_ids"])

    def test_resolve_dimensions_state_supports_legacy_dimensions_state_block(self):
        legacy_payload = {
            "dimensions": {},
            "dimensions_state": {
                "active_dimension_id": "chrono_rift",
                "unlocked_dimension_ids": ["default", "chrono_rift"],
                "opened_gate_ids": ["chrono_rift"],
            },
        }
        resolved = resolve_dimensions_state(legacy_payload)
        self.assertEqual("chrono_rift", resolved["active_dimension_id"])
        self.assertEqual(["default", "chrono_rift"], resolved["unlocked_dimension_ids"])
        self.assertEqual(["chrono_rift"], resolved["opened_gate_ids"])


if __name__ == "__main__":
    unittest.main()
