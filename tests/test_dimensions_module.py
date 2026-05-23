import unittest

from dimensions import (
    CHRONO_RIFT_ID,
    DEFAULT_DIMENSION_ID,
    evaluate_dimension_gate_requirements,
    get_active_dimension_modifiers,
    normalize_dimension_state,
)


class DimensionsModuleTests(unittest.TestCase):
    def test_normalize_dimension_state_defaults_when_missing(self):
        state = normalize_dimension_state(None)
        self.assertEqual(DEFAULT_DIMENSION_ID, state["active_dimension_id"])
        self.assertEqual([DEFAULT_DIMENSION_ID], state["unlocked_dimension_ids"])
        self.assertEqual([], state["opened_gate_ids"])

    def test_chrono_rift_requirement_checks_fail_and_pass(self):
        failing = evaluate_dimension_gate_requirements(
            CHRONO_RIFT_ID,
            buildings={"portal": 10, "time_lab": 0},
            prestige_resets=0,
            available_pp=8,
        )
        self.assertFalse(failing["all_met"])

        passing = evaluate_dimension_gate_requirements(
            CHRONO_RIFT_ID,
            buildings={"portal": 25, "time_lab": 1},
            prestige_resets=1,
            available_pp=50,
        )
        self.assertTrue(passing["all_met"])
        self.assertEqual(50, int(passing["gate_cost_pp"]))

    def test_active_dimension_modifiers_default_and_chrono(self):
        default_modifiers = get_active_dimension_modifiers(
            normalize_dimension_state(None)
        )
        self.assertAlmostEqual(1.0, default_modifiers["passive_cps_multiplier"], places=6)
        self.assertAlmostEqual(1.0, default_modifiers["xp_gain_multiplier"], places=6)
        self.assertAlmostEqual(1.0, default_modifiers["click_value_multiplier"], places=6)
        self.assertAlmostEqual(1.0, default_modifiers["purchase_cost_multiplier"], places=6)

        chrono_state = normalize_dimension_state(
            {
                "active_dimension_id": CHRONO_RIFT_ID,
                "unlocked_dimension_ids": [DEFAULT_DIMENSION_ID, CHRONO_RIFT_ID],
                "opened_gate_ids": [CHRONO_RIFT_ID],
            }
        )
        chrono_modifiers = get_active_dimension_modifiers(chrono_state)
        self.assertAlmostEqual(1.30, chrono_modifiers["passive_cps_multiplier"], places=6)
        self.assertAlmostEqual(1.20, chrono_modifiers["xp_gain_multiplier"], places=6)
        self.assertAlmostEqual(0.90, chrono_modifiers["click_value_multiplier"], places=6)
        self.assertAlmostEqual(1.05, chrono_modifiers["purchase_cost_multiplier"], places=6)


if __name__ == "__main__":
    unittest.main()
