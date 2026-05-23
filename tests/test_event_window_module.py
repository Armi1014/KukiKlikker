import unittest

from event_window import build_community_goal_banner_view, build_event_window_view


def _fmt(value):
    return f"{int(value):,}"


class EventWindowModuleTests(unittest.TestCase):
    def test_event_window_view_ongoing_shows_leader_and_progress(self):
        snapshot = {
            "achieved": False,
            "progress": 0.42,
            "target": 70,
            "total_progress": 29,
            "top_score": 12,
            "remaining": 41,
            "leader_name": "Alice",
            "event_title": "Champion",
        }
        view = build_event_window_view(
            snapshot,
            event_name="Prestige Marathon",
            time_left_text="2h 10m",
            refresh_text="Last updated 5s ago.",
            live_count=9,
            format_cookies=_fmt,
        )
        self.assertIn("Alice is leading", view["subtitle_text"])
        self.assertEqual(view["percent_text"], "42.0%")
        self.assertIn("players are online right now", view["footer_text"])

    def test_banner_view_upcoming_uses_start_text(self):
        snapshot = {
            "achieved": False,
            "progress": 0.0,
            "target": 70,
            "total_progress": 0,
            "top_score": 0,
            "remaining": 70,
            "leader_name": "No leader yet",
            "window_upcoming": True,
            "window_active": False,
            "window_ended": False,
            "is_local_winner": False,
        }
        view = build_community_goal_banner_view(
            snapshot,
            event_name="Prestige Marathon",
            event_title="Steady Climber",
            time_left_text="7d",
            start_text="12:00:00",
            format_cookies=_fmt,
        )
        self.assertIn("Starts at 12:00:00", view["detail_text"])
        self.assertEqual(view["percent_text"], "0.0%")

    def test_banner_view_achieved_has_100_percent(self):
        snapshot = {
            "achieved": True,
            "progress": 1.0,
            "target": 70,
            "winner_name": "Bob",
            "winner_score": 22,
            "window_upcoming": False,
            "window_active": False,
            "window_ended": True,
            "is_local_winner": True,
            "leader_name": "Bob",
            "top_score": 22,
            "remaining": 0,
        }
        view = build_community_goal_banner_view(
            snapshot,
            event_name="Prestige Marathon",
            event_title="Steady Climber",
            time_left_text="0s",
            start_text="",
            format_cookies=_fmt,
        )
        self.assertIn("Community Event Complete", view["title_text"])
        self.assertEqual(view["percent_text"], "100.0%")
        self.assertIn("You currently hold this title", view["detail_text"])


if __name__ == "__main__":
    unittest.main()
