import unittest

from economy import load_economy_engine
from economy_view_models import build_purchase_row_models, build_stats_hint_text


def _format_cookies(amount):
    return f"{int(amount):,}"


class EconomyViewModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_economy_engine()
        cls.crit_cfg = cls.engine.config.upgrades["crit_chance"]
        cls.xp_cfg = cls.engine.config.upgrades["xp_boost"]

    def _build_models(self, state, current_cookies):
        return build_purchase_row_models(
            engine=self.engine,
            state=state,
            current_cookies=current_cookies,
            apply_purchase_price_modifiers=lambda base_cost: int(base_cost),
            format_cookies=_format_cookies,
            upgrade_name=lambda up_id: self.engine.config.upgrades[up_id].get("name", up_id),
            crit_chance_cap=float(self.crit_cfg.get("cap", 0.35)),
            crit_click_chance_base=float(self.crit_cfg.get("base", 0.07)),
            crit_chance_step=float(self.crit_cfg.get("step", 0.005)),
            xp_boost_step=float(self.xp_cfg.get("step", 0.06)),
        )

    def test_locked_and_unlocked_rows(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 0
        models = self._build_models(state, current_cookies=0)

        cursor_row = next(m for m in models if m.item_type == "building" and m.item_id == "cursor")
        assistant_row = next(m for m in models if m.item_type == "building" and m.item_id == "assistant")

        self.assertTrue(cursor_row.actionable)
        self.assertIn("Owned:", cursor_row.info_text)
        self.assertIn("Next:", cursor_row.info_text)
        self.assertFalse(assistant_row.actionable)
        self.assertIn("Unlock at", assistant_row.info_text)

    def test_building_cost_rendered_without_payback(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 10_000_000
        models = self._build_models(state, current_cookies=1_000_000)
        oven_row = next(m for m in models if m.item_type == "building" and m.item_id == "oven")
        self.assertIn("Cost:", oven_row.info_text)
        self.assertNotIn("Payback:", oven_row.info_text)

    def test_time_lab_row_non_actionable_when_owned_at_cap(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 2_000_000_000
        state.buildings["time_lab"] = 1
        models = self._build_models(state, current_cookies=9_999_999_999)
        row = next(m for m in models if m.item_type == "building" and m.item_id == "time_lab")
        self.assertFalse(row.actionable)
        self.assertFalse(row.enabled)
        self.assertIn("Built:", row.info_text)
        self.assertIn("MAXED", row.info_text)

    def test_time_lab_row_mentions_one_time_build_when_available(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 2_000_000_000
        state.buildings["time_lab"] = 0
        models = self._build_models(state, current_cookies=9_999_999_999)
        row = next(m for m in models if m.item_type == "building" and m.item_id == "time_lab")
        self.assertTrue(row.actionable)
        self.assertIn("One-time build", row.info_text)

    def test_stats_hint_no_recommendation_mode(self):
        state = self.engine.default_player_state()
        state.lifetime_cookies = 10_000
        models = self._build_models(state, current_cookies=10_000)
        hint, ready = build_stats_hint_text(models, format_cookies=_format_cookies)
        self.assertTrue(ready)
        self.assertTrue(hint.startswith("Purchase ready") or hint.startswith("Purchases ready"))

        models_low = self._build_models(state, current_cookies=0)
        hint_low, ready_low = build_stats_hint_text(models_low, format_cookies=_format_cookies)
        self.assertFalse(ready_low)
        self.assertTrue(hint_low.startswith("Next ") or hint_low.startswith("No unlocked purchases"))


if __name__ == "__main__":
    unittest.main()
