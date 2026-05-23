import math
import time
from dataclasses import dataclass


@dataclass
class SyncHealthModel:
    state: str
    pill_text: str
    pill_bg: str
    pill_fg: str
    status_text: str
    last_success_text: str
    next_sync_text: str
    countdown_seconds: int
    can_retry: bool


def _format_clock(ts_value: float) -> str:
    try:
        return time.strftime("%H:%M:%S", time.localtime(float(ts_value)))
    except Exception:
        return "-"


def _format_age(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"{sec}s ago"
    minutes = sec // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    return f"{hours}h ago"


def derive_sync_health(
    *,
    sync_in_progress: bool,
    last_sync_error: str,
    last_sync_status: str,
    last_success_sync_ts: float,
    last_leaderboard_sync_ts: float,
    next_sync_due_ts: float,
    auto_sync_interval_ms: int,
    now: float | None = None,
) -> SyncHealthModel:
    current_ts = float(time.time() if now is None else now)
    interval_sec = max(1.0, float(auto_sync_interval_ms) / 1000.0)
    stale_after_sec = max(75.0, interval_sec * 2.5)
    last_success_ts = max(float(last_success_sync_ts or 0.0), float(last_leaderboard_sync_ts or 0.0))
    age_sec = max(0.0, current_ts - last_success_ts) if last_success_ts > 0 else math.inf

    if bool(sync_in_progress):
        state = "SYNCING"
        pill_text = "UPDATING"
        pill_bg = "#dbeafe"
        pill_fg = "#1d4ed8"
    elif str(last_sync_error or "").strip():
        state = "ERROR"
        pill_text = "ISSUE"
        pill_bg = "#fee2e2"
        pill_fg = "#b91c1c"
    elif last_success_ts <= 0.0:
        state = "STALE"
        pill_text = "WAITING"
        pill_bg = "#fef3c7"
        pill_fg = "#92400e"
    elif age_sec > stale_after_sec:
        state = "STALE"
        pill_text = "DELAYED"
        pill_bg = "#fef3c7"
        pill_fg = "#92400e"
    else:
        state = "LIVE"
        pill_text = "LIVE"
        pill_bg = "#dcfce7"
        pill_fg = "#166534"

    status_text = str(last_sync_status or "").strip() or "Connecting to leaderboard..."
    if state == "SYNCING":
        status_text = "Refreshing leaderboard..."
    elif state == "ERROR":
        status_text = f"Could not refresh leaderboard: {str(last_sync_error).strip()}"
    elif state == "STALE" and last_success_ts > 0:
        status_text = f"Leaderboard may be out of date ({int(round(age_sec))}s since last update)."
    elif state == "STALE":
        status_text = "Connecting to leaderboard..."

    if last_success_ts > 0:
        last_success_text = f"Last update: {_format_clock(last_success_ts)} ({_format_age(age_sec)})"
    else:
        last_success_text = "Last update: -"

    if sync_in_progress:
        countdown_seconds = 0
        next_sync_text = "Refresh in progress..."
    else:
        due_ts = float(next_sync_due_ts or 0.0)
        if due_ts <= 0:
            countdown_seconds = 0
            next_sync_text = "Next refresh: soon."
        else:
            countdown_seconds = max(0, int(math.ceil(due_ts - current_ts)))
            if countdown_seconds <= 0:
                next_sync_text = "Next refresh: now."
            else:
                next_sync_text = f"Next refresh in {countdown_seconds}s"

    return SyncHealthModel(
        state=state,
        pill_text=pill_text,
        pill_bg=pill_bg,
        pill_fg=pill_fg,
        status_text=status_text,
        last_success_text=last_success_text,
        next_sync_text=next_sync_text,
        countdown_seconds=countdown_seconds,
        can_retry=not bool(sync_in_progress),
    )
