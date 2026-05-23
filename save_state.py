from __future__ import annotations

from typing import Any

from dimensions import normalize_dimension_state


def load_economy_state_from_payload(
    payload: Any,
    *,
    economy_engine: Any,
    player_state_cls: Any,
) -> Any:
    if not isinstance(payload, dict):
        raise ValueError("Save payload must be a dictionary.")

    raw_save_version = payload.get("save_version", 1)
    has_v2_state = isinstance(payload.get("economy_state"), dict)
    try:
        save_version = int(raw_save_version)
    except Exception:
        try:
            save_version = int(float(str(raw_save_version).strip()))
        except Exception:
            # Prefer the v2 payload when schema marker is malformed but data exists.
            save_version = 2 if has_v2_state else 1

    if save_version >= 2 and has_v2_state:
        state = player_state_cls.from_dict(
            payload["economy_state"],
            economy_engine.building_ids,
        )
    else:
        migrated = economy_engine.migrate_legacy_save(payload)
        state = player_state_cls.from_dict(migrated, economy_engine.building_ids)

    economy_engine.normalize_state(state)
    return state


def normalize_loaded_backpack(
    raw_backpack: Any,
    *,
    songs: dict[str, Any],
    skins: dict[str, Any],
    backgrounds: dict[str, Any],
    default_skin: str = "cookie",
    default_background: str = "white",
) -> dict[str, set[str]]:
    if not isinstance(raw_backpack, dict):
        raw_backpack = {}
    song_values = raw_backpack.get("songs", [])
    skin_values = raw_backpack.get("skins", [])
    background_values = raw_backpack.get("backgrounds", [])

    if not isinstance(song_values, (list, tuple, set)):
        song_values = []
    if not isinstance(skin_values, (list, tuple, set)):
        skin_values = []
    if not isinstance(background_values, (list, tuple, set)):
        background_values = []

    songs_owned = {key for key in song_values if key in songs}
    skins_owned = {key for key in skin_values if key in skins}
    backgrounds_owned = {key for key in background_values if key in backgrounds}

    if default_skin in skins:
        skins_owned.add(default_skin)
    if default_background in backgrounds:
        backgrounds_owned.add(default_background)

    return {
        "songs": songs_owned,
        "skins": skins_owned,
        "backgrounds": backgrounds_owned,
    }


def _non_negative_int(value: Any, *, default: int = 0) -> int:
    try:
        parsed = int(value)
    except Exception:
        parsed = int(default)
    return max(0, parsed)


def normalize_first_billion_state(raw_state: Any) -> dict[str, Any]:
    if not isinstance(raw_state, dict):
        return {
            "achieved": False,
            "player_id": "",
            "display_name": "",
            "score": 0,
            "updated_ts": 0,
        }

    player_id = str(raw_state.get("player_id", "")).strip()
    achieved = bool(raw_state.get("achieved", False)) and bool(player_id)
    return {
        "achieved": bool(achieved),
        "player_id": player_id if achieved else "",
        "display_name": str(raw_state.get("display_name", "")).strip(),
        "score": _non_negative_int(raw_state.get("score", 0), default=0),
        "updated_ts": _non_negative_int(raw_state.get("updated_ts", 0), default=0),
    }


def resolve_total_playtime_seconds(payload: Any) -> float:
    if not isinstance(payload, dict):
        return 0.0
    for key in ("total_playtime_seconds", "playtime_seconds"):
        if key not in payload:
            continue
        try:
            return max(0.0, float(payload.get(key, 0.0)))
        except Exception:
            continue
    return 0.0


def resolve_dimensions_state(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return normalize_dimension_state(None)
    raw_dimensions = payload.get("dimensions", {})
    if isinstance(raw_dimensions, dict) and raw_dimensions:
        return normalize_dimension_state(raw_dimensions)

    # Legacy fallback: older builds may have stored dimension keys at the top level
    # (or under "dimensions_state") before the nested "dimensions" block was finalized.
    candidate_state: dict[str, Any] = {}
    for key in ("active_dimension_id", "unlocked_dimension_ids", "opened_gate_ids"):
        if key in payload:
            candidate_state[key] = payload.get(key)
    legacy_block = payload.get("dimensions_state", {})
    if isinstance(legacy_block, dict):
        for key in ("active_dimension_id", "unlocked_dimension_ids", "opened_gate_ids"):
            if key in legacy_block and key not in candidate_state:
                candidate_state[key] = legacy_block.get(key)

    if candidate_state:
        return normalize_dimension_state(candidate_state)
    return normalize_dimension_state(None)
