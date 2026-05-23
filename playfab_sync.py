from __future__ import annotations

import time
from typing import Any, Callable


def friendly_online_refresh_text(
    *,
    sync_in_progress: bool,
    last_sync_error: Any,
    last_success_sync_ts: float,
    format_duration_compact: Callable[[float], str],
    now_ts: float | None = None,
) -> str:
    if bool(sync_in_progress):
        return "Refreshing online data..."
    if str(last_sync_error or "").strip():
        return "Online data is temporarily unavailable."
    if float(last_success_sync_ts or 0.0) > 0.0:
        current_ts = float(time.time() if now_ts is None else now_ts)
        age = format_duration_compact(current_ts - float(last_success_sync_ts))
        return f"Last updated {age} ago."
    return "Connecting to online data..."


def build_sync_status_text(
    ts_text: str,
    *,
    submitted: bool,
    submitted_score: int,
    live_player_count: int,
    goal_source: str,
    goal_error: str,
    cloud_remote_newer_available: bool,
    format_cookies: Callable[[int], str],
) -> str:
    if bool(submitted):
        status_text = (
            f"Leaderboard updated at {str(ts_text)}. "
            f"Submitted score: {format_cookies(max(0, int(submitted_score)))} cookies."
        )
    else:
        status_text = f"Leaderboard updated at {str(ts_text)}."

    if int(live_player_count) > 0:
        status_text += f" Around {int(live_player_count)} players are online."
    if str(goal_source or "").strip() == "authoritative":
        status_text += " Winner tracking is confirmed."
    elif str(goal_error or "").strip():
        status_text += " Winner tracking is still being checked."
    if bool(cloud_remote_newer_available):
        status_text += " A newer cloud backup is available in Settings."
    return status_text
