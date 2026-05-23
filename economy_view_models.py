import copy
from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass
class PurchaseRowModel:
    item_type: str
    item_id: str
    name: str
    info_text: str
    button_text: str
    enabled: bool
    actionable: bool
    cost: Optional[int] = None
    needed_cookies: Optional[int] = None


def _format_cost_text(cost: int, base_cost: int, format_cookies: Callable[[float], str]) -> str:
    text = f"{format_cookies(cost)}"
    if int(cost) != int(base_cost):
        text += " (discounted)"
    return text


def _format_cps_text(value: float) -> str:
    amount = max(0.0, float(value))
    if amount >= 100_000:
        return f"{amount:,.0f}"
    if amount >= 10_000:
        return f"{amount:,.1f}"
    return f"{amount:,.2f}"


def build_purchase_row_models(
    *,
    engine: Any,
    state: Any,
    current_cookies: int,
    apply_purchase_price_modifiers: Callable[[int], int],
    format_cookies: Callable[[float], str],
    upgrade_name: Callable[[str], str],
    crit_chance_cap: float,
    crit_click_chance_base: float,
    crit_chance_step: float,
    xp_boost_step: float,
    building_name: Optional[Callable[[str, dict[str, Any]], str]] = None,
    upgrade_max_level_resolver: Optional[Callable[[str], int]] = None,
    xp_gain_multiplier_resolver: Optional[Callable[[Any], float]] = None,
) -> list[PurchaseRowModel]:
    models: list[PurchaseRowModel] = []
    cookies_now = max(0, int(current_cookies))

    for building in engine.config.buildings:
        b_id = building["id"]
        b_name = str(building["name"])
        if callable(building_name):
            try:
                candidate_name = str(building_name(b_id, building)).strip()
            except Exception:
                candidate_name = ""
            if candidate_name:
                b_name = candidate_name
        owned = int(state.buildings.get(b_id, 0))
        unlocked = bool(engine.building_unlocked(state, b_id) or owned > 0)
        max_owned = None
        remaining_capacity = None
        if hasattr(engine, "building_max_owned"):
            try:
                max_owned = engine.building_max_owned(b_id)
            except Exception:
                max_owned = None
        if hasattr(engine, "building_remaining_capacity"):
            try:
                remaining_capacity = engine.building_remaining_capacity(state, b_id)
            except Exception:
                remaining_capacity = None
        if unlocked:
            current_output = float(engine.building_output(state, b_id))
            if max_owned is not None and remaining_capacity is not None and remaining_capacity <= 0:
                info_text = "\n".join(
                    (
                        f"{b_name} | Built: {owned}/{max_owned} | {_format_cps_text(current_output)} CPS",
                        "Status: MAXED",
                    )
                )
                models.append(
                    PurchaseRowModel(
                        item_type="building",
                        item_id=b_id,
                        name=b_name,
                        info_text=info_text,
                        button_text=f"{b_name} Built",
                        enabled=False,
                        actionable=False,
                    )
                )
            else:
                base_cost = int(engine.next_building_cost(b_id, owned))
                cost = int(apply_purchase_price_modifiers(base_cost))
                cost_text = _format_cost_text(cost, base_cost, format_cookies)
                delta = float(engine.building_delta_cps(state, b_id))
                if max_owned is not None:
                    info_text = "\n".join(
                        (
                            f"{b_name} | Unique: {owned}/{max_owned} | {_format_cps_text(current_output)} CPS",
                            f"One-time build | Next: +{_format_cps_text(delta)} CPS | Cost: {cost_text}",
                        )
                    )
                else:
                    info_text = "\n".join(
                        (
                            f"{b_name} | Owned: {owned} | {_format_cps_text(current_output)} CPS",
                            f"Next: +{_format_cps_text(delta)} CPS | Cost: {cost_text}",
                        )
                    )
                needed = max(0, int(cost - cookies_now))
                models.append(
                    PurchaseRowModel(
                        item_type="building",
                        item_id=b_id,
                        name=b_name,
                        info_text=info_text,
                        button_text=f"Buy {b_name} ({format_cookies(cost)})",
                        enabled=bool(cookies_now >= cost),
                        actionable=True,
                        cost=cost,
                        needed_cookies=needed,
                    )
                )
        else:
            unlock_need = max(0, int(building.get("unlock_lifetime", 0)))
            progress = min(max(0, int(state.lifetime_cookies)), unlock_need)
            if max_owned is not None:
                info_text = "\n".join(
                    (
                        f"{b_name} | Unique building | Locked",
                        f"Unlock at {format_cookies(unlock_need)} lifetime ({format_cookies(progress)}/{format_cookies(unlock_need)})",
                    )
                )
            else:
                info_text = "\n".join(
                    (
                        f"{b_name} | Locked",
                        f"Unlock at {format_cookies(unlock_need)} lifetime ({format_cookies(progress)}/{format_cookies(unlock_need)})",
                    )
                )
            models.append(
                PurchaseRowModel(
                    item_type="building",
                    item_id=b_id,
                    name=b_name,
                    info_text=info_text,
                    button_text=f"{b_name} Locked",
                    enabled=False,
                    actionable=False,
                )
            )

    upgrade_levels = {
        "click_power": int(state.click_upgrade_level),
        "crit_chance": int(state.crit_chance_level),
        "crit_power": int(state.crit_power_level),
        "xp_boost": int(state.xp_boost_level),
    }
    for up_id, level in upgrade_levels.items():
        up_name = str(upgrade_name(up_id))
        if callable(upgrade_max_level_resolver):
            try:
                max_level = int(upgrade_max_level_resolver(up_id))
            except Exception:
                max_level = int(engine.upgrade_max_level(up_id))
        else:
            max_level = int(engine.upgrade_max_level(up_id))
        if level >= max_level:
            info_text = f"{up_name} | Lv {level}/{max_level} | MAX"
            models.append(
                PurchaseRowModel(
                    item_type="upgrade",
                    item_id=up_id,
                    name=up_name,
                    info_text=info_text,
                    button_text=f"{up_name} Maxed",
                    enabled=False,
                    actionable=False,
                )
            )
            continue

        base_cost = int(engine.next_upgrade_cost(up_id, level))
        cost = int(apply_purchase_price_modifiers(base_cost))
        cost_text = _format_cost_text(cost, base_cost, format_cookies)

        line_1 = f"{up_name} | Lv {level}/{max_level}"
        line_2 = ""
        if up_id == "click_power":
            next_value = float(engine.click_upgrade_multiplier(level + 1))
            line_2 = f"Next: x{next_value:.2f} click | Cost: {cost_text}"
        elif up_id == "crit_chance":
            next_chance = float(
                min(
                    crit_chance_cap,
                    crit_click_chance_base + ((level + 1) * crit_chance_step),
                )
                * 100.0
            )
            line_2 = f"Next: {next_chance:.1f}% crit | Cost: {cost_text}"
        elif up_id == "crit_power":
            clone_state = copy.deepcopy(state)
            clone_state.crit_power_level = int(clone_state.crit_power_level) + 1
            next_mult = float(engine.crit_multiplier(clone_state))
            line_2 = f"Next: x{next_mult:.2f} crit | Cost: {cost_text}"
        else:
            if callable(xp_gain_multiplier_resolver):
                clone_state = copy.deepcopy(state)
                clone_state.xp_boost_level = int(clone_state.xp_boost_level) + 1
                next_xp = float(xp_gain_multiplier_resolver(clone_state))
            else:
                next_xp = float(1.0 + ((level + 1) * xp_boost_step))
            line_2 = f"Next: x{next_xp:.2f} XP | Cost: {cost_text}"

        needed = max(0, int(cost - cookies_now))
        models.append(
            PurchaseRowModel(
                item_type="upgrade",
                item_id=up_id,
                name=up_name,
                info_text="\n".join((line_1, line_2)),
                button_text=f"Buy {up_name} ({format_cookies(cost)})",
                enabled=bool(cookies_now >= cost),
                actionable=True,
                cost=cost,
                needed_cookies=needed,
            )
        )

    return models


def build_stats_hint_text(
    models: list[PurchaseRowModel],
    *,
    format_cookies: Callable[[float], str],
    max_preview: int = 2,
) -> tuple[str, bool]:
    affordable = [
        model
        for model in models
        if model.actionable and model.cost is not None and int(model.needed_cookies or 0) <= 0
    ]
    affordable.sort(key=lambda model: (int(model.cost or 0), model.name.lower()))
    if affordable:
        labels = [
            f"{model.name} ({format_cookies(int(model.cost or 0))})"
            for model in affordable
        ]
        if len(labels) == 1:
            return f"Purchase ready! {labels[0]}", True
        if len(labels) > max_preview:
            extra = len(labels) - max_preview
            preview = " | ".join(labels[:max_preview])
            return f"Purchases ready! {preview} | +{extra} more", True
        return f"Purchases ready! {' | '.join(labels)}", True

    upcoming = [
        model
        for model in models
        if model.actionable and model.cost is not None and model.needed_cookies is not None
    ]
    if not upcoming:
        return "No unlocked purchases available yet.", False
    upcoming.sort(
        key=lambda model: (
            int(model.needed_cookies or 0),
            int(model.cost or 0),
            model.name.lower(),
        )
    )
    next_model = upcoming[0]
    needed = max(0, int(next_model.needed_cookies or 0))
    return f"Next {next_model.name} in {format_cookies(needed)} cookies", False
