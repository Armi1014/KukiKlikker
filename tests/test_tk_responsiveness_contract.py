import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections import deque
from pathlib import Path

from economy import load_economy_engine


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _extract_function_body(source_text: str, function_name: str, next_function_name: str) -> str:
    start_token = f"def {function_name}("
    end_token = f"\ndef {next_function_name}("
    start_idx = source_text.find(start_token)
    if start_idx < 0:
        raise AssertionError(f"Could not find function: {function_name}")
    end_idx = source_text.find(end_token, start_idx)
    if end_idx < 0:
        raise AssertionError(f"Could not find function boundary after: {function_name}")
    return source_text[start_idx:end_idx]


class QueueAndTickContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_vfx_and_toast_queues_use_deque_and_bounded_capacity(self):
        self.assertIn("effects_particles = deque()", self.source)
        self.assertIn("floating_text_effects = deque()", self.source)
        self.assertIn("MAX_ACHIEVEMENT_TOAST_QUEUE = 64", self.source)
        self.assertIn("achievement_toast_queue = deque(maxlen=MAX_ACHIEVEMENT_TOAST_QUEUE)", self.source)
        self.assertIn("MAX_LEVEL_UP_OVERLAY_QUEUE = 5", self.source)
        self.assertIn("level_up_overlay_queue = deque(maxlen=MAX_LEVEL_UP_OVERLAY_QUEUE)", self.source)
        self.assertIn("achievement = achievement_toast_queue.popleft()", self.source)
        self.assertIn("payload = dict(level_up_overlay_queue.popleft())", self.source)
        self.assertIn("stale = effects_particles.popleft()", self.source)
        self.assertIn("stale = floating_text_effects.popleft()", self.source)

    def test_50ms_tick_stays_lightweight_and_uses_aux_lanes(self):
        self.assertIn("CPS_LOGIC_TICK_INTERVAL_MS = 250", self.source)
        self.assertIn("CPS_DIRTY_FLUSH_INTERVAL_MS = 500", self.source)
        self.assertIn("CPS_STATUS_HEARTBEAT_INTERVAL_MS = 1000", self.source)
        self.assertIn("def _run_cps_logic_tick():", self.source)
        self.assertIn("def _run_cps_dirty_flush_tick():", self.source)
        self.assertIn("def _run_cps_status_heartbeat_tick():", self.source)
        self.assertIn("_mark_cps_ui_dirty(force_panel=False)", self.source)

        cps_logic_tick_body = _extract_function_body(self.source, "_run_cps_logic_tick", "_run_cps_dirty_flush_tick")
        self.assertIn("schedule_achievement_check()", cps_logic_tick_body)
        cps_tick_body = _extract_function_body(self.source, "cps_tick", "_set_merchant_widgets_visible")
        self.assertNotIn("process_timed_random_events(", cps_tick_body)
        self.assertNotIn("update_click_power_state(", cps_tick_body)

    def test_toast_and_overlay_maxlen_drop_oldest_policy(self):
        toast_match = re.search(r"MAX_ACHIEVEMENT_TOAST_QUEUE = (\d+)", self.source)
        overlay_match = re.search(r"MAX_LEVEL_UP_OVERLAY_QUEUE = (\d+)", self.source)
        self.assertIsNotNone(toast_match)
        self.assertIsNotNone(overlay_match)
        toast_cap = int(toast_match.group(1))
        overlay_cap = int(overlay_match.group(1))

        toast_queue = deque(maxlen=toast_cap)
        for item in range(toast_cap + 7):
            toast_queue.append(item)
        self.assertEqual(toast_cap, len(toast_queue))
        self.assertEqual(list(range(7, toast_cap + 7)), list(toast_queue))

        overlay_queue = deque(maxlen=overlay_cap)
        for item in range(overlay_cap + 3):
            overlay_queue.append(item)
        self.assertEqual(overlay_cap, len(overlay_queue))
        self.assertEqual(list(range(3, overlay_cap + 3)), list(overlay_queue))

    def test_update_display_uses_sectioned_dirty_flushes(self):
        self.assertIn("UI_DIRTY_SECTION_ECONOMY_LIVE = 1 << 0", self.source)
        self.assertIn("UI_DIRTY_SECTION_EVENT_VISUAL = 1 << 1", self.source)
        self.assertIn("UI_DIRTY_SECTION_BANNER = 1 << 2", self.source)
        self.assertIn("UI_DIRTY_SECTION_NOTIFICATIONS = 1 << 3", self.source)
        self.assertIn("def _update_display_economy_live_section(", self.source)
        self.assertIn("def _update_display_event_section(", self.source)
        self.assertIn("def _update_display_banner_section(", self.source)
        self.assertIn("def _update_display_notifications_section(", self.source)
        self.assertIn("update_display(force_panel_refresh=force_panel, include_timed_logic=False, dirty_sections=dirty_sections)", self.source)
        self.assertIn("sections=(UI_DIRTY_SECTION_ECONOMY_LIVE | UI_DIRTY_SECTION_EVENT_VISUAL | UI_DIRTY_SECTION_BANNER)", self.source)

    def test_xp_bar_uses_smoothed_animation_loop(self):
        self.assertIn("XP_BAR_ANIMATION_INTERVAL_MS = 24", self.source)
        self.assertIn("XP_BAR_SMOOTH_EASING = 0.11", self.source)
        self.assertIn("xp_bar_anim_job = None", self.source)
        self.assertIn("xp_display_progress_ratio = 0.0", self.source)
        self.assertIn("xp_gain_burst_until_ts = 0.0", self.source)
        self.assertIn("XP_BAR_GAIN_INDICATOR_ATTACK_PER_SEC = 9.0", self.source)
        self.assertIn("def _schedule_xp_bar_animation():", self.source)
        self.assertIn("def _xp_bar_animation_tick():", self.source)
        self.assertIn("progress_delta = float(target_progress_ratio) - float(display_progress_ratio)", self.source)
        self.assertIn("gain_progress_delta = max(0.0, float(target_progress_ratio) - float(progress_ratio))", self.source)
        self.assertIn("Strong gain trail with smooth charge/discharge, even on tiny XP increments.", self.source)
        self.assertIn("request_xp_bar_refresh(force=False)", self.source)
        self.assertIn("_schedule_xp_bar_animation()", self.source)


class TkSmokeLoopHarnessTests(unittest.TestCase):
    @staticmethod
    def _run_smoke(repo_root: Path, temp_data: str, extra_env: dict[str, str] | None = None, timeout: int = 35):
        env = os.environ.copy()
        env.update(
            {
                "COOKIE_SMOKE_LOOP_TICKS": "40",
                "COOKIE_SMOKE_LOOP_TIMEOUT_MS": "15000",
                "COOKIE_DEV_HEADLESS": "1",
                "COOKIE_DISABLE_AUDIO": "1",
                "COOKIE_UPDATE_ENABLED": "0",
                "XDG_DATA_HOME": temp_data,
                "PYTHONUNBUFFERED": "1",
            }
        )
        if extra_env:
            env.update(extra_env)
        completed = subprocess.run(
            [sys.executable, "main.py"],
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return completed, f"{completed.stdout}\n{completed.stderr}"

    @staticmethod
    def _write_passive_save(temp_data: str):
        app_dir = Path(temp_data) / "KukiKlikker"
        app_dir.mkdir(parents=True, exist_ok=True)
        engine = load_economy_engine()
        state = engine.default_player_state()
        state.cookies = 50_000.0
        state.lifetime_cookies = 50_000.0
        state.buildings["cursor"] = 15
        payload = {
            "save_version": 2,
            "economy_state": state.to_dict(),
        }
        (app_dir / "savegame.json").write_text(json.dumps(payload), encoding="utf-8")

    def test_headless_smoke_loop_runs_without_traceback(self):
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("DISPLAY is required for Tk smoke loop in this environment.")

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix="cookie_smoke_data_") as temp_data:
            completed, combined = self._run_smoke(repo_root, temp_data)
            self.assertEqual(
                0,
                completed.returncode,
                msg=f"Smoke loop process failed:\n{combined[-2500:]}",
            )
            self.assertIn("Smoke loop exiting (tick-target)", combined)
            self.assertIn("cps_avg=", combined)
            self.assertIn("UI health summary", combined)
            self.assertNotIn("Traceback (most recent call last)", combined)

    def test_dirty_flag_flush_reflects_state_changes_after_lane_ticks(self):
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("DISPLAY is required for Tk smoke loop in this environment.")

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix="cookie_smoke_dirty_") as temp_data:
            self._write_passive_save(temp_data)
            completed, combined = self._run_smoke(
                repo_root,
                temp_data,
                extra_env={
                    "COOKIE_SMOKE_LOOP_TICKS": "120",
                    "COOKIE_SMOKE_LOOP_TIMEOUT_MS": "25000",
                },
                timeout=45,
            )
            self.assertEqual(
                0,
                completed.returncode,
                msg=f"Smoke loop process failed:\n{combined[-2500:]}",
            )
            summary_match = re.search(
                r"UI health summary .* lanes\{50ms=(\d+) 250ms=(\d+) 500ms=(\d+) 1s=(\d+)\} "
                r"dirty\{marks=(\d+) flushes=(\d+) hits=(\d+) misses=(\d+) hit_rate=([0-9.]+)\}",
                combined,
            )
            self.assertIsNotNone(summary_match, msg=f"Missing UI health summary in output:\n{combined[-2500:]}")
            lane_50, lane_250, lane_500, lane_1000, dirty_marks, flushes, hits, misses, hit_rate = summary_match.groups()
            self.assertGreater(int(lane_50), 0)
            self.assertGreater(int(lane_250), 0)
            self.assertGreater(int(lane_500), 0)
            self.assertGreater(int(lane_1000), 0)
            self.assertGreater(int(dirty_marks), 0)
            self.assertGreater(int(flushes), 0)
            self.assertGreater(int(hits), 0)
            self.assertGreaterEqual(float(hit_rate), 0.0)
            self.assertNotIn("Traceback (most recent call last)", combined)


if __name__ == "__main__":
    unittest.main()
