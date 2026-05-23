from __future__ import annotations

import copy
from typing import Any


DEFAULT_DIMENSION_ID = "default"
CHRONO_RIFT_ID = "chrono_rift"

MODIFIER_KEYS = (
    "passive_cps_multiplier",
    "xp_gain_multiplier",
    "click_value_multiplier",
    "purchase_cost_multiplier",
)

_DIMENSION_ORDER = (
    DEFAULT_DIMENSION_ID,
    CHRONO_RIFT_ID,
)

_DIMENSIONS_BY_ID: dict[str, dict[str, Any]] = {
    DEFAULT_DIMENSION_ID: {
        "id": DEFAULT_DIMENSION_ID,
        "name": "Default Dimension",
        "subtitle": "Home Bakery",
        "description": "Your normal bakery timeline.",
        "gate_cost_pp": 0,
        "requirements": {},
        "modifiers": {
            "passive_cps_multiplier": 1.0,
            "xp_gain_multiplier": 1.0,
            "click_value_multiplier": 1.0,
            "purchase_cost_multiplier": 1.0,
        },
    },
    CHRONO_RIFT_ID: {
        "id": CHRONO_RIFT_ID,
        "name": "Paradoxon Dimenzió",
        "subtitle": "Distorted Timeline",
        "description": "A fractured timeline where time boosts factories but weakens clicks.",
        "gate_cost_pp": 50,
        "requirements": {
            "portals": 25,
            "time_lab": 1,
            "prestige_resets": 1,
        },
        "modifiers": {
            "passive_cps_multiplier": 1.30,
            "xp_gain_multiplier": 1.20,
            "click_value_multiplier": 0.90,
            "purchase_cost_multiplier": 1.05,
        },
    },
}


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        try:
            return int(float(str(value).strip()))
        except Exception:
            return int(default)


def _safe_float(value: Any, default: float = 1.0) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def _coerce_dimension_id(value: Any) -> str:
    return str(value or "").strip().lower()


def _ordered_dimension_ids(raw_ids: set[str]) -> list[str]:
    ordered: list[str] = []
    for dim_id in _DIMENSION_ORDER:
        if dim_id in raw_ids:
            ordered.append(dim_id)
    for dim_id in sorted(raw_ids):
        if dim_id in ordered:
            continue
        if dim_id in _DIMENSIONS_BY_ID:
            ordered.append(dim_id)
    return ordered


def _normalize_modifier_block(raw_modifiers: Any) -> dict[str, float]:
    if not isinstance(raw_modifiers, dict):
        raw_modifiers = {}
    normalized: dict[str, float] = {}
    for key in MODIFIER_KEYS:
        value = max(0.0, _safe_float(raw_modifiers.get(key, 1.0), default=1.0))
        normalized[key] = float(value)
    return normalized


def list_dimensions() -> list[dict[str, Any]]:
    return [copy.deepcopy(_DIMENSIONS_BY_ID[dim_id]) for dim_id in _DIMENSION_ORDER]


def get_dimension_definition(dimension_id: str) -> dict[str, Any] | None:
    key = _coerce_dimension_id(dimension_id)
    payload = _DIMENSIONS_BY_ID.get(key)
    if payload is None:
        return None
    return copy.deepcopy(payload)


def normalize_dimension_state(raw_state: Any) -> dict[str, Any]:
    normalized = {
        "active_dimension_id": DEFAULT_DIMENSION_ID,
        "unlocked_dimension_ids": [DEFAULT_DIMENSION_ID],
        "opened_gate_ids": [],
    }
    if not isinstance(raw_state, dict):
        return normalized

    unlocked_ids = {DEFAULT_DIMENSION_ID}
    opened_gate_ids = set()

    for raw_id in raw_state.get("unlocked_dimension_ids", []):
        dim_id = _coerce_dimension_id(raw_id)
        if dim_id in _DIMENSIONS_BY_ID:
            unlocked_ids.add(dim_id)

    for raw_id in raw_state.get("opened_gate_ids", []):
        dim_id = _coerce_dimension_id(raw_id)
        if dim_id in _DIMENSIONS_BY_ID and dim_id != DEFAULT_DIMENSION_ID:
            opened_gate_ids.add(dim_id)

    # Opened gates imply unlocked dimensions.
    unlocked_ids.update(opened_gate_ids)

    active_dimension_id = _coerce_dimension_id(raw_state.get("active_dimension_id", DEFAULT_DIMENSION_ID))
    if active_dimension_id not in unlocked_ids:
        active_dimension_id = DEFAULT_DIMENSION_ID

    return {
        "active_dimension_id": active_dimension_id,
        "unlocked_dimension_ids": _ordered_dimension_ids(unlocked_ids),
        "opened_gate_ids": _ordered_dimension_ids(opened_gate_ids),
    }


def get_active_dimension_definition(state: Any) -> dict[str, Any]:
    normalized = normalize_dimension_state(state)
    definition = _DIMENSIONS_BY_ID.get(normalized["active_dimension_id"], _DIMENSIONS_BY_ID[DEFAULT_DIMENSION_ID])
    return copy.deepcopy(definition)


def get_active_dimension_modifiers(state: Any) -> dict[str, float]:
    definition = get_active_dimension_definition(state)
    return _normalize_modifier_block(definition.get("modifiers", {}))


def evaluate_dimension_gate_requirements(
    dimension_id: str,
    *,
    buildings: dict[str, Any] | None,
    prestige_resets: int,
    available_pp: int,
) -> dict[str, Any]:
    dim_id = _coerce_dimension_id(dimension_id)
    definition = _DIMENSIONS_BY_ID.get(dim_id)
    if definition is None:
        return {
            "dimension_id": dim_id,
            "exists": False,
            "gate_cost_pp": 0,
            "checks": [],
            "all_met": False,
        }

    gate_cost_pp = max(0, _safe_int(definition.get("gate_cost_pp", 0), default=0))
    if dim_id == DEFAULT_DIMENSION_ID:
        return {
            "dimension_id": dim_id,
            "exists": True,
            "gate_cost_pp": gate_cost_pp,
            "checks": [],
            "all_met": True,
        }

    raw_buildings = buildings if isinstance(buildings, dict) else {}
    required = definition.get("requirements", {}) if isinstance(definition.get("requirements", {}), dict) else {}

    portal_required = max(0, _safe_int(required.get("portals", 0), default=0))
    time_lab_required = max(0, _safe_int(required.get("time_lab", 0), default=0))
    prestige_required = max(0, _safe_int(required.get("prestige_resets", 0), default=0))

    portal_owned = max(0, _safe_int(raw_buildings.get("portal", 0), default=0))
    time_lab_owned = max(0, _safe_int(raw_buildings.get("time_lab", 0), default=0))
    reset_count = max(0, _safe_int(prestige_resets, default=0))
    pp_available = max(0, _safe_int(available_pp, default=0))

    checks = [
        {
            "key": "portals",
            "label": "Portals",
            "current": portal_owned,
            "required": portal_required,
            "met": portal_owned >= portal_required,
        },
        {
            "key": "time_lab",
            "label": "Time Lab",
            "current": time_lab_owned,
            "required": time_lab_required,
            "met": time_lab_owned >= time_lab_required,
        },
        {
            "key": "prestige_resets",
            "label": "Prestige Resets",
            "current": reset_count,
            "required": prestige_required,
            "met": reset_count >= prestige_required,
        },
        {
            "key": "available_pp",
            "label": "Available PP",
            "current": pp_available,
            "required": gate_cost_pp,
            "met": pp_available >= gate_cost_pp,
        },
    ]

    return {
        "dimension_id": dim_id,
        "exists": True,
        "gate_cost_pp": gate_cost_pp,
        "checks": checks,
        "all_met": all(bool(item.get("met", False)) for item in checks),
    }
