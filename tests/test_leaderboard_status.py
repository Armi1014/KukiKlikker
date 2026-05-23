import unittest

from leaderboard_status import derive_sync_health


class LeaderboardStatusTests(unittest.TestCase):
    def test_live_state_under_interval(self):
        now = 1_700_000_000.0
        model = derive_sync_health(
            sync_in_progress=False,
            last_sync_error="",
            last_sync_status="Connected.",
            last_success_sync_ts=now - 8.0,
            last_leaderboard_sync_ts=now - 8.0,
            next_sync_due_ts=now + 20.0,
            auto_sync_interval_ms=30_000,
            now=now,
        )
        self.assertEqual(model.state, "LIVE")
        self.assertIn("Next refresh in", model.next_sync_text)

    def test_stale_state_after_threshold(self):
        now = 1_700_000_000.0
        model = derive_sync_health(
            sync_in_progress=False,
            last_sync_error="",
            last_sync_status="Connected.",
            last_success_sync_ts=now - 200.0,
            last_leaderboard_sync_ts=now - 200.0,
            next_sync_due_ts=now + 10.0,
            auto_sync_interval_ms=30_000,
            now=now,
        )
        self.assertEqual(model.state, "STALE")

    def test_syncing_precedence(self):
        now = 1_700_000_000.0
        model = derive_sync_health(
            sync_in_progress=True,
            last_sync_error="hard failure",
            last_sync_status="status text",
            last_success_sync_ts=now - 1.0,
            last_leaderboard_sync_ts=now - 1.0,
            next_sync_due_ts=now + 10.0,
            auto_sync_interval_ms=30_000,
            now=now,
        )
        self.assertEqual(model.state, "SYNCING")
        self.assertFalse(model.can_retry)

    def test_error_precedence_over_live(self):
        now = 1_700_000_000.0
        model = derive_sync_health(
            sync_in_progress=False,
            last_sync_error="timeout",
            last_sync_status="Connected.",
            last_success_sync_ts=now - 3.0,
            last_leaderboard_sync_ts=now - 3.0,
            next_sync_due_ts=now + 10.0,
            auto_sync_interval_ms=30_000,
            now=now,
        )
        self.assertEqual(model.state, "ERROR")
        self.assertIn("Could not refresh leaderboard", model.status_text)

    def test_countdown_edge_case_due_now(self):
        now = 1_700_000_000.0
        model = derive_sync_health(
            sync_in_progress=False,
            last_sync_error="",
            last_sync_status="Connected.",
            last_success_sync_ts=now - 3.0,
            last_leaderboard_sync_ts=now - 3.0,
            next_sync_due_ts=now - 1.0,
            auto_sync_interval_ms=30_000,
            now=now,
        )
        self.assertEqual(model.countdown_seconds, 0)
        self.assertIn("Next refresh: now", model.next_sync_text)


if __name__ == "__main__":
    unittest.main()
