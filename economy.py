import json
import math
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class EconomyConfig:
    raw: Dict[str, Any]

    @property
    def buildings(self) -> List[Dict[str, Any]]:
        return self.raw.get("buildings", [])

    @property
    def upgrades(self) -> Dict[str, Dict[str, Any]]:
        return self.raw.get("upgrades", {})


@dataclass
class PlayerEconomyState:
    cookies: float = 0.0
    lifetime_cookies: float = 0.0
    buildings: Dict[str, int] = field(default_factory=dict)
    click_upgrade_level: int = 0
    crit_chance_level: int = 0
    crit_power_level: int = 0
    xp_boost_level: int = 0
    prestige_points: int = 0
    prestige_resets: int = 0
    prestige_spent_points: int = 0
    prestige_shop_levels: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cookies": int(self.cookies),
            "lifetime_cookies": int(self.lifetime_cookies),
            "buildings": {k: int(v) for k, v in self.buildings.items()},
            "click_upgrade_level": int(self.click_upgrade_level),
            "crit_chance_level": int(self.crit_chance_level),
            "crit_power_level": int(self.crit_power_level),
            "xp_boost_level": int(self.xp_boost_level),
            "prestige_points": int(self.prestige_points),
            "prestige_resets": int(self.prestige_resets),
            "prestige_spent_points": int(self.prestige_spent_points),
            "prestige_shop_levels": {k: int(v) for k, v in self.prestige_shop_levels.items()},
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, Any], building_ids: List[str]) -> "PlayerEconomyState":
        state = cls()
        state.cookies = float(payload.get("cookies", 0))
        state.lifetime_cookies = float(payload.get("lifetime_cookies", state.cookies))
        raw_buildings = payload.get("buildings", {}) or {}
        state.buildings = {}
        for b_id in building_ids:
            state.buildings[b_id] = max(0, int(raw_buildings.get(b_id, 0)))
        state.click_upgrade_level = max(0, int(payload.get("click_upgrade_level", 0)))
        state.crit_chance_level = max(0, int(payload.get("crit_chance_level", 0)))
        state.crit_power_level = max(0, int(payload.get("crit_power_level", 0)))
        state.xp_boost_level = max(0, int(payload.get("xp_boost_level", 0)))
        state.prestige_points = max(0, int(payload.get("prestige_points", 0)))
        state.prestige_resets = max(0, int(payload.get("prestige_resets", 0)))
        state.prestige_spent_points = max(0, int(payload.get("prestige_spent_points", 0)))
        raw_shop_levels = payload.get("prestige_shop_levels", {}) or {}
        if isinstance(raw_shop_levels, dict):
            state.prestige_shop_levels = {
                str(k): max(0, int(v))
                for k, v in raw_shop_levels.items()
            }
        else:
            state.prestige_shop_levels = {}
        state.prestige_spent_points = min(state.prestige_spent_points, state.prestige_points)
        state.lifetime_cookies = max(state.lifetime_cookies, state.cookies)
        return state


class EconomyEngine:
    def __init__(self, config: EconomyConfig):
        self.config = config
        self._building_by_id = {item["id"]: item for item in self.config.buildings}
        self._building_ids = [item["id"] for item in self.config.buildings]

    @property
    def building_ids(self) -> List[str]:
        return list(self._building_ids)

    def default_player_state(self) -> PlayerEconomyState:
        state = PlayerEconomyState()
        state.buildings = {b_id: 0 for b_id in self._building_ids}
        return state

    def normalize_state(self, state: PlayerEconomyState) -> PlayerEconomyState:
        if not state.buildings:
            state.buildings = {b_id: 0 for b_id in self._building_ids}
        else:
            for b_id in self._building_ids:
                state.buildings.setdefault(b_id, 0)
                normalized_owned = max(0, int(state.buildings.get(b_id, 0)))
                max_owned = self.building_max_owned(b_id)
                if max_owned is not None:
                    normalized_owned = min(normalized_owned, max_owned)
                state.buildings[b_id] = normalized_owned
        return state

    def building_unlocked(self, state: PlayerEconomyState, tier_id: str) -> bool:
        tier = self._building_by_id[tier_id]
        return float(state.lifetime_cookies) >= float(tier.get("unlock_lifetime", 0))

    def building_definition(self, tier_id: str) -> Dict[str, Any] | None:
        return self._building_by_id.get(tier_id)

    def building_max_owned(self, tier_id: str) -> int | None:
        tier = self._building_by_id.get(tier_id)
        if tier is None:
            return None
        raw_value = tier.get("max_owned", None)
        if raw_value is None:
            return None
        try:
            parsed = int(raw_value)
        except Exception:
            return None
        return max(0, parsed)

    def building_remaining_capacity(self, state: PlayerEconomyState, tier_id: str) -> int | None:
        max_owned = self.building_max_owned(tier_id)
        if max_owned is None:
            return None
        owned = max(0, int(getattr(state, "buildings", {}).get(tier_id, 0)))
        return max(0, int(max_owned) - owned)

    def next_building_cost(self, tier_id: str, owned: int) -> int:
        tier = self._building_by_id[tier_id]
        base = float(tier["base_cost"])
        growth = float(tier["growth"])
        return int(math.floor(base * (growth ** int(max(0, owned)))))

    def _milestone_multiplier_for_owned(self, owned: int) -> float:
        milestones = self.config.raw.get("building_milestones", {})
        thresholds = milestones.get("thresholds", [10, 25, 50])
        each = float(milestones.get("multiplier_each", 2.0))
        count = sum(1 for t in thresholds if int(owned) >= int(t))
        return each ** count

    def building_output(self, state: PlayerEconomyState, tier_id: str) -> float:
        tier = self._building_by_id[tier_id]
        owned = int(max(0, state.buildings.get(tier_id, 0)))
        if owned <= 0:
            return 0.0
        milestone_mult = self._milestone_multiplier_for_owned(owned)
        return owned * float(tier["base_cps"]) * milestone_mult

    def prestige_points_from_lifetime(self, lifetime_cookies: float) -> int:
        prestige_cfg = self.config.raw.get("prestige", {})
        p0 = float(prestige_cfg.get("p0", 250000.0))
        alpha = float(prestige_cfg.get("alpha", 0.55))
        if lifetime_cookies <= 0 or p0 <= 0:
            return 0
        return max(0, int(math.floor((float(lifetime_cookies) / p0) ** alpha)))

    def prestige_multiplier(self, prestige_points: int) -> float:
        prestige_cfg = self.config.raw.get("prestige", {})
        k = float(prestige_cfg.get("k", 0.08))
        divisor = float(prestige_cfg.get("divisor", 75.0))
        curve_exponent = float(prestige_cfg.get("curve_exponent", 1.0))
        curve_exponent = max(0.05, curve_exponent)
        pp = max(0.0, float(prestige_points))
        scaled_pp = pp / max(1.0, divisor)
        return 1.0 + ((k * pp) / (1.0 + (scaled_pp ** curve_exponent)))

    def projected_prestige_gain(self, state: PlayerEconomyState) -> Dict[str, Any]:
        target_total = self.prestige_points_from_lifetime(state.lifetime_cookies)
        gain = max(0, target_total - int(state.prestige_points))
        current_mult = self.prestige_multiplier(state.prestige_points)
        post_mult = self.prestige_multiplier(target_total)
        gain_factor = post_mult / max(1e-9, current_mult)
        p_cfg = self.config.raw.get("prestige", {})
        rec_min = float(p_cfg.get("recommend_min_gain_factor", 1.5))
        rec_max = float(p_cfg.get("recommend_max_gain_factor", 3.0))
        return {
            "current_points": int(state.prestige_points),
            "total_points_after_reset": int(target_total),
            "gain_points": int(gain),
            "current_multiplier": float(current_mult),
            "post_reset_multiplier": float(post_mult),
            "gain_factor": float(gain_factor),
            "gain_percent": float((gain_factor - 1.0) * 100.0),
            "recommended_now": bool(gain > 0 and rec_min <= gain_factor <= rec_max),
        }

    def apply_prestige_reset(self, state: PlayerEconomyState) -> PlayerEconomyState:
        projection = self.projected_prestige_gain(state)
        next_state = self.default_player_state()
        next_state.prestige_points = int(projection["total_points_after_reset"])
        next_state.prestige_resets = int(state.prestige_resets) + 1
        next_state.prestige_spent_points = min(
            max(0, int(state.prestige_spent_points)),
            max(0, int(next_state.prestige_points)),
        )
        if isinstance(state.prestige_shop_levels, dict):
            next_state.prestige_shop_levels = {
                str(k): max(0, int(v))
                for k, v in state.prestige_shop_levels.items()
            }
        else:
            next_state.prestige_shop_levels = {}
        next_state.lifetime_cookies = float(state.lifetime_cookies)
        return next_state

    def _apply_passive_softcap(self, cps_value: float) -> float:
        softcap_cfg = self.config.raw.get("softcaps", {})
        start = float(softcap_cfg.get("passive_cps_start", 3000000.0))
        exponent = float(softcap_cfg.get("passive_cps_exponent", 0.82))
        if cps_value <= start:
            return cps_value
        return start * ((cps_value / start) ** exponent)

    def total_passive_cps(self, state: PlayerEconomyState) -> float:
        raw = 0.0
        for b_id in self._building_ids:
            if not self.building_unlocked(state, b_id):
                continue
            raw += self.building_output(state, b_id)
        with_prestige = raw * self.prestige_multiplier(state.prestige_points)
        return self._apply_passive_softcap(with_prestige)

    def click_upgrade_multiplier(self, level: int) -> float:
        cfg = self.config.raw.get("click", {})
        base = float(cfg.get("base_value", 1.0))
        step = float(cfg.get("upgrade_step", 1.18))
        return base * (step ** max(0, int(level)))

    def click_value(self, state: PlayerEconomyState) -> float:
        return self.click_upgrade_multiplier(state.click_upgrade_level) * self.prestige_multiplier(state.prestige_points)

    def crit_chance(self, state: PlayerEconomyState) -> float:
        cfg = self.config.upgrades.get("crit_chance", {})
        base = float(cfg.get("base", 0.07))
        step = float(cfg.get("step", 0.005))
        cap = float(cfg.get("cap", 0.35))
        chance = base + (max(0, state.crit_chance_level) * step)
        return min(cap, chance)

    def crit_multiplier(self, state: PlayerEconomyState) -> float:
        cfg = self.config.upgrades.get("crit_power", {})
        base = float(cfg.get("base", 2.0))
        step = float(cfg.get("step", 0.1))
        softcap_start = float(cfg.get("softcap_start", 5.0))
        softcap_rate = float(cfg.get("softcap_rate", 0.45))
        raw = base + (max(0, state.crit_power_level) * step)
        if raw <= softcap_start:
            return raw
        overflow = raw - softcap_start
        return softcap_start + (overflow * softcap_rate)

    def expected_click_value(self, state: PlayerEconomyState) -> float:
        base_click = self.click_value(state)
        chance = self.crit_chance(state)
        crit_mult = self.crit_multiplier(state)
        return base_click * (1.0 + (chance * (crit_mult - 1.0)))

    def xp_gain_multiplier(self, state: PlayerEconomyState) -> float:
        cfg = self.config.upgrades.get("xp_boost", {})
        step = float(cfg.get("step", 0.06))
        return 1.0 + (max(0, state.xp_boost_level) * step)

    def next_upgrade_cost(self, upgrade_id: str, level: int) -> int:
        up = self.config.upgrades[upgrade_id]
        return int(math.floor(float(up["base_cost"]) * (float(up["growth"]) ** max(0, int(level)))))

    def upgrade_max_level(self, upgrade_id: str) -> int:
        up = self.config.upgrades[upgrade_id]
        return int(up.get("max_level", 0))

    def building_delta_cps(self, state: PlayerEconomyState, tier_id: str) -> float:
        current = self.total_passive_cps(state)
        buildings = getattr(state, "buildings", None)
        if not isinstance(buildings, dict):
            return 0.0

        had_key = tier_id in buildings
        owned = int(max(0, buildings.get(tier_id, 0)))
        buildings[tier_id] = owned + 1
        try:
            upgraded = self.total_passive_cps(state)
        finally:
            if had_key:
                buildings[tier_id] = owned
            else:
                buildings.pop(tier_id, None)
        return max(0.0, upgraded - current)

    def total_equivalent_cps(self, state: PlayerEconomyState, clicks_per_second: float = 6.0) -> float:
        return self.total_passive_cps(state) + (self.expected_click_value(state) * max(0.0, clicks_per_second))

    def upgrade_delta_cps_equivalent(
        self,
        state: PlayerEconomyState,
        upgrade_id: str,
        clicks_per_second: float = 6.0,
    ) -> float:
        current = self.total_equivalent_cps(state, clicks_per_second=clicks_per_second)
        level_attr_name = None
        if upgrade_id == "click_power":
            level_attr_name = "click_upgrade_level"
        elif upgrade_id == "crit_chance":
            level_attr_name = "crit_chance_level"
        elif upgrade_id == "crit_power":
            level_attr_name = "crit_power_level"
        elif upgrade_id == "xp_boost":
            level_attr_name = "xp_boost_level"
        if level_attr_name is None:
            return 0.0

        original_level = int(max(0, getattr(state, level_attr_name, 0)))
        setattr(state, level_attr_name, original_level + 1)
        try:
            upgraded = self.total_equivalent_cps(state, clicks_per_second=clicks_per_second)
        finally:
            setattr(state, level_attr_name, original_level)
        return max(0.0, upgraded - current)

    @staticmethod
    def payback_seconds(cost: float, delta_cps: float) -> float:
        if delta_cps <= 0:
            return float("inf")
        return float(cost) / float(delta_cps)

    def migrate_legacy_save(self, legacy_dict: Dict[str, Any]) -> Dict[str, Any]:
        state = self.default_player_state()
        state.cookies = float(legacy_dict.get("clicks", 0))
        state.lifetime_cookies = max(
            state.cookies,
            float(legacy_dict.get("lifetime_cookies", legacy_dict.get("clicks", 0))),
        )

        click_level = 0
        old_click_multiplier = float(legacy_dict.get("click_multiplier", 1.0))
        click_cfg = self.config.raw.get("click", {})
        base_value = float(click_cfg.get("base_value", 1.0))
        click_step = float(click_cfg.get("upgrade_step", 1.18))
        if old_click_multiplier > base_value and click_step > 1.0:
            try:
                click_level = int(round(math.log(old_click_multiplier / base_value, click_step)))
            except Exception:
                click_level = 0
        click_level = max(0, min(click_level, self.upgrade_max_level("click_power")))
        state.click_upgrade_level = click_level

        state.crit_chance_level = max(
            0,
            min(
                int(legacy_dict.get("crit_chance_level", 0)),
                self.upgrade_max_level("crit_chance"),
            ),
        )
        state.crit_power_level = max(
            0,
            min(
                int(legacy_dict.get("crit_power_level", 0)),
                self.upgrade_max_level("crit_power"),
            ),
        )
        state.xp_boost_level = max(
            0,
            min(
                int(legacy_dict.get("xp_boost_level", 0)),
                self.upgrade_max_level("xp_boost"),
            ),
        )

        offline_level = int(legacy_dict.get("offline_level", 0))
        offline_enabled = bool(legacy_dict.get("offline_upgrade_purchased", offline_level > 0))
        if offline_enabled and offline_level > 0:
            if "assistant" in state.buildings:
                state.buildings["assistant"] = max(state.buildings["assistant"], offline_level)
            elif "cursor" in state.buildings:
                state.buildings["cursor"] = max(state.buildings["cursor"], offline_level * 10)

        state.prestige_points = max(0, int(legacy_dict.get("prestige_points", 0)))
        state.prestige_resets = max(0, int(legacy_dict.get("prestige_resets", 0)))
        state.prestige_spent_points = max(0, int(legacy_dict.get("prestige_spent_points", 0)))
        raw_shop_levels = legacy_dict.get("prestige_shop_levels", {}) or {}
        if isinstance(raw_shop_levels, dict):
            state.prestige_shop_levels = {
                str(k): max(0, int(v))
                for k, v in raw_shop_levels.items()
            }
        else:
            state.prestige_shop_levels = {}
        state.prestige_spent_points = min(state.prestige_spent_points, state.prestige_points)

        self.normalize_state(state)
        return state.to_dict()


def load_economy_engine(config_path: str | None = None) -> EconomyEngine:
    if not config_path:
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "economy_config.json")
    with open(config_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    return EconomyEngine(EconomyConfig(raw=raw))
