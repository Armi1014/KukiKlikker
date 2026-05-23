import unittest

from playfab_sync import build_sync_status_text, friendly_online_refresh_text


class PlayFabSyncModuleTests(unittest.TestCase):
    def test_friendly_online_refresh_text_sync_and_error_states(self):
        self.assertEqual(
            friendly_online_refresh_text(
                sync_in_progress=True,
                last_sync_error="",
                last_success_sync_ts=0.0,
                format_duration_compact=lambda _s: "0s",
                now_ts=100.0,
            ),
            "Refreshing online data...",
        )
        self.assertEqual(
            friendly_online_refresh_text(
                sync_in_progress=False,
                last_sync_error="timeout",
                last_success_sync_ts=90.0,
                format_duration_compact=lambda _s: "10s",
                now_ts=100.0,
            ),
            "Online data is temporarily unavailable.",
        )

    def test_friendly_online_refresh_text_last_update_message(self):
        message = friendly_online_refresh_text(
            sync_in_progress=False,
            last_sync_error="",
            last_success_sync_ts=90.0,
            format_duration_compact=lambda _s: "10s",
            now_ts=100.0,
        )
        self.assertEqual(message, "Last updated 10s ago.")

    def test_build_sync_status_text_contains_player_facing_flags(self):
        text = build_sync_status_text(
            "12:34:56",
            submitted=True,
            submitted_score=12345,
            live_player_count=7,
            goal_source="authoritative",
            goal_error="",
            cloud_remote_newer_available=True,
            format_cookies=lambda v: f"{int(v):,}",
        )
        self.assertIn("Submitted score: 12,345 cookies", text)
        self.assertIn("7 players are online", text)
        self.assertIn("Winner tracking is confirmed", text)
        self.assertIn("newer cloud backup is available", text)


if __name__ == "__main__":
    unittest.main()
