from __future__ import annotations

from typing import Any, Callable


def _safe_int(value: Any, *, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return int(default)


def _safe_float(value: Any, *, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def build_event_window_view(
    snapshot: dict[str, Any],
    *,
    event_name: str,
    time_left_text: str,
    refresh_text: str,
    live_count: int,
    format_cookies: Callable[[int], str],
) -> dict[str, Any]:
    achieved = bool(snapshot.get("achieved", False))
    progress = max(0.0, min(1.0, _safe_float(snapshot.get("progress", 0.0), default=0.0)))
    target = max(1, _safe_int(snapshot.get("target", 0), default=1))
    total_progress = max(0, _safe_int(snapshot.get("total_progress", 0), default=0))
    event_title = str(snapshot.get("event_title", "")).strip() or "Community Champion"

    if achieved:
        winner_name = str(snapshot.get("winner_name", "")).strip() or "Unknown"
        winner_score = max(0, _safe_int(snapshot.get("winner_score", 0), default=0))
        title_text = f"🏁 Goal Complete: {winner_name} won '{event_title}'"
        subtitle_text = (
            f"The community reached {format_cookies(target)} resets. "
            f"Winning contribution: {format_cookies(winner_score)} resets."
        )
        if bool(snapshot.get("is_local_winner", False)):
            subtitle_text += " You currently hold this title."
        percent_text = "100.0%"
        colors = {
            "card_bg": "#422006",
            "border_color": "#f59e0b",
            "title_fg": "#fef3c7",
            "subtitle_fg": "#fde68a",
            "footer_fg": "#fcd34d",
            "track_bg": "#2d1b06",
            "track_border": "#f59e0b",
            "fill_color": "#f59e0b",
        }
    else:
        top_score = max(0, _safe_int(snapshot.get("top_score", 0), default=0))
        remaining = max(0, _safe_int(snapshot.get("remaining", 0), default=0))
        leader_name = str(snapshot.get("leader_name", "")).strip() or "No leader yet"
        title_text = f"🏁 {event_name}: {format_cookies(total_progress)}/{format_cookies(target)} resets"
        if top_score > 0:
            subtitle_text = (
                f"{leader_name} is leading with {format_cookies(top_score)} resets • "
                f"{format_cookies(remaining)} left • {time_left_text} remaining"
            )
        else:
            subtitle_text = (
                f"No leader yet. Community goal: {format_cookies(target)} resets in 7 days • "
                f"{time_left_text} remaining"
            )
        percent_text = f"{(progress * 100.0):.1f}%"
        colors = {
            "card_bg": "#1e1b4b",
            "border_color": "#4338ca",
            "title_fg": "#e0e7ff",
            "subtitle_fg": "#c7d2fe",
            "footer_fg": "#a5b4fc",
            "track_bg": "#111827",
            "track_border": "#4f46e5",
            "fill_color": "#6366f1",
        }

    footer_text = str(refresh_text or "").strip()
    if int(live_count) > 0:
        footer_text = f"{footer_text} Around {int(live_count)} players are online right now."

    return {
        "title_text": title_text,
        "subtitle_text": subtitle_text,
        "footer_text": footer_text,
        "percent_text": percent_text,
        "progress": progress,
        **colors,
    }


def build_community_goal_banner_view(
    snapshot: dict[str, Any],
    *,
    event_name: str,
    event_title: str,
    time_left_text: str,
    start_text: str,
    format_cookies: Callable[[int], str],
) -> dict[str, Any]:
    achieved = bool(snapshot.get("achieved", False))
    progress = max(0.0, min(1.0, _safe_float(snapshot.get("progress", 0.0), default=0.0)))
    target = max(1, _safe_int(snapshot.get("target", 0), default=1))
    total_progress = max(0, _safe_int(snapshot.get("total_progress", 0), default=0))
    winner_name = str(snapshot.get("winner_name", "")).strip() or "Unknown"
    winner_score = max(0, _safe_int(snapshot.get("winner_score", 0), default=0))
    leader_name = str(snapshot.get("leader_name", "")).strip() or "No leader yet"
    top_score = max(0, _safe_int(snapshot.get("top_score", 0), default=0))
    remaining = max(0, _safe_int(snapshot.get("remaining", 0), default=0))
    window_upcoming = bool(snapshot.get("window_upcoming", False))
    window_active = bool(snapshot.get("window_active", False))
    window_ended = bool(snapshot.get("window_ended", False))

    if achieved:
        title_text = f"🏁 Community Event Complete: {winner_name} won '{event_title}'"
        detail_text = (
            f"The community reached {format_cookies(target)} resets. "
            f"Winning contribution: {format_cookies(winner_score)} resets."
        )
        if window_active:
            detail_text += f" Finished early with {time_left_text} left."
        elif window_ended:
            detail_text += " The event window has closed."
        if bool(snapshot.get("is_local_winner", False)):
            detail_text += " You currently hold this title."
        percent_text = "100.0%"
        colors = {
            "card_bg": "#422006",
            "border_color": "#f59e0b",
            "title_fg": "#fef3c7",
            "detail_fg": "#fde68a",
            "progress_track_bg": "#2d1b06",
            "progress_track_border": "#f59e0b",
            "progress_fill_color": "#f59e0b",
            "button_bg": "#fde68a",
            "button_fg": "#78350f",
        }
    else:
        title_text = f"🏁 Community Event: {event_name}"
        if window_upcoming:
            detail_text = (
                f"Starts at {start_text}. Goal: {format_cookies(target)} total resets in 7 days."
            )
        elif window_ended:
            detail_text = (
                f"Event ended at {format_cookies(total_progress)}/{format_cookies(target)} resets."
            )
        elif top_score > 0:
            detail_text = (
                f"{leader_name} is leading with {format_cookies(top_score)} resets. "
                f"{format_cookies(remaining)} resets left • {time_left_text} remaining."
            )
        else:
            detail_text = (
                f"No leader yet. Goal: {format_cookies(target)} resets in 7 days • "
                f"{time_left_text} remaining."
            )
        percent_text = f"{(progress * 100.0):.1f}%"
        colors = {
            "card_bg": "#1e1b4b",
            "border_color": "#4338ca",
            "title_fg": "#e0e7ff",
            "detail_fg": "#c7d2fe",
            "progress_track_bg": "#111827",
            "progress_track_border": "#4f46e5",
            "progress_fill_color": "#6366f1",
            "button_bg": "#c7d2fe",
            "button_fg": "#312e81",
        }

    return {
        "title_text": title_text,
        "detail_text": detail_text,
        "percent_text": percent_text,
        "progress": progress,
        **colors,
    }
