import math
from typing import Any, Dict, Optional, Tuple


def format_click_feedback_text(cookie_gain: int, is_crit: bool) -> tuple[str, str | None]:
    amount = max(0, int(cookie_gain))
    value_text = f"+{amount:,}"
    if is_crit:
        return value_text, "CRIT!"
    return value_text, None


def _pick_lane(
    lane_last_used: list[int],
    preferred_index: int,
    tick: int,
    cooldown_ticks: int,
) -> int:
    lane_count = len(lane_last_used)
    candidates = []
    for idx in range(lane_count):
        last_used = lane_last_used[idx]
        cooldown_penalty = 1 if (tick - last_used) < cooldown_ticks else 0
        cycle_distance = (idx - preferred_index) % lane_count
        candidates.append((cooldown_penalty, cycle_distance, last_used, idx))
    candidates.sort()
    return int(candidates[0][3])


def compute_floating_text_layout(
    *,
    is_crit: bool,
    side_hint: Optional[int],
    origin: Optional[Tuple[float, float]],
    canvas_width: float,
    canvas_height: float,
    center_x: float,
    center_y: float,
    button_half_width: float,
    button_half_height: float,
    text_length: int,
    state: Dict[str, Any],
) -> dict[str, Any]:
    width = max(1.0, float(canvas_width))
    height = max(1.0, float(canvas_height))
    text_len = max(1, int(text_length))

    lane_offsets = (-198.0, -166.0, -134.0, -102.0, -70.0, 70.0, 102.0, 134.0, 166.0, 198.0)
    lane_count = len(lane_offsets)

    tick = int(state.get("tick", 0))
    side_toggle = int(state.get("side_toggle", 1))
    lane_cycle = int(state.get("lane_cycle", 0))
    top_last_used = list(state.get("top_lane_last_used", [-9999] * lane_count))
    if len(top_last_used) != lane_count:
        top_last_used = [-9999] * lane_count

    preferred_index = lane_cycle % lane_count
    cooldown_ticks = 6
    lane_index = _pick_lane(top_last_used, preferred_index, tick, cooldown_ticks)
    top_last_used[lane_index] = tick
    lane_cycle += 1
    tick += 1

    lane_offset = lane_offsets[lane_index]
    cookie_top = center_y - button_half_height
    base_y = cookie_top - (18.0 if is_crit else 13.0)
    x = center_x + lane_offset
    y = base_y

    if is_crit and side_hint is not None:
        side_sign = -1 if int(side_hint) < 0 else 1
    else:
        side_toggle *= -1
        side_sign = side_toggle
    x += side_sign * (18.0 if is_crit else 14.0)

    if origin is not None:
        try:
            pointer_bias_x = float(origin[0]) - float(center_x)
            pointer_bias_y = float(origin[1]) - float(center_y)
            x += pointer_bias_x * 0.16
            y += pointer_bias_y * 0.06
        except Exception:
            pass

    y = min(height - 24.0, max(24.0, y))

    if abs(x - center_x) < 2.5:
        x += side_sign * 12.0
    if is_crit and side_hint is not None and abs(x - center_x) < 4.0:
        x += 16.0 * side_sign

    anchor = "s"
    font_size = 32 if is_crit else 24
    approx_text_width = max(62.0, text_len * (font_size * 0.58))
    edge_padding = 22.0
    min_x = (approx_text_width * 0.52) + edge_padding
    max_x = width - ((approx_text_width * 0.52) + edge_padding)
    if min_x > max_x:
        x = width * 0.5
    else:
        x = max(min_x, min(max_x, x))
    x = max(0.0, min(width, x))

    result = {
        "x": float(x),
        "y": float(y),
        "anchor": anchor,
        "side_sign": int(side_sign),
        "lane_index": int(lane_index),
        "font_size": int(font_size),
        "vx": (0.42 if is_crit else 0.32) * float(side_sign),
        "vy": -1.56 if is_crit else -1.18,
        "sway": 0.07 if is_crit else 0.05,
        "phase": float((lane_index * 0.65) % (2.0 * math.pi)),
        "phase_speed": 0.21 if is_crit else 0.17,
        "life": 58 if is_crit else 46,
        "arc_amp": 34.0 if is_crit else 24.0,
        "arc_freq": 1.0,
        "scale_in_frames": 8 if is_crit else 6,
        "spawn_scale": 0.74 if is_crit else 0.82,
        "primary_colors": (
            ["#fffce8", "#fde68a", "#fbbf24", "#f59e0b", "#ef4444"]
            if is_crit
            else ["#fff7ed", "#fed7aa", "#fdba74", "#fb923c", "#f97316"]
        ),
        "shadow_colors": (
            ["#1f2937", "#111827", "#020617", "#111827", "#020617"]
            if is_crit
            else ["#7c2d12", "#7c2d12", "#431407", "#1c1917", "#0f172a"]
        ),
        "state_updates": {
            "tick": int(tick),
            "side_toggle": int(side_toggle),
            "lane_cycle": int(lane_cycle),
            "top_lane_last_used": top_last_used,
        },
    }
    return result
