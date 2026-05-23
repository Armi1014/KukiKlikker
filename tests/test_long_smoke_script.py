import json
import subprocess
import sys
import unittest
from pathlib import Path


class LongSmokeScriptTests(unittest.TestCase):
    def test_script_runs_or_skips_cleanly(self):
        repo_root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [
                sys.executable,
                "scripts/run_long_smoke.py",
                "--ticks",
                "40",
                "--sample-sec",
                "0.2",
                "--allow-no-display",
            ],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        self.assertEqual(0, completed.returncode, msg=f"Script failed:\n{completed.stdout}\n{completed.stderr}")
        stdout = completed.stdout.strip()
        if stdout.startswith("SKIP:"):
            return
        summary = json.loads(stdout)
        self.assertEqual(0, int(summary.get("return_code", -1)))
        self.assertIsNotNone(summary.get("smoke_metrics"))
        self.assertIsNotNone(summary.get("ui_health_metrics"))
        self.assertIsNotNone(summary.get("lane_linearity"))
        self.assertIsNotNone(summary.get("regression_checks"))
        self.assertIsNotNone(summary.get("queue_limits"))
        self.assertIn("rss_sample_pid", summary)
        self.assertIn("rss_source_counts", summary)
        self.assertIn("rss_warmup_sec", summary)
        self.assertIn("rss_steady_drift_kb", summary)
        self.assertIn("rss_slope_kb_per_sec", summary)

        checks = dict(summary.get("regression_checks") or {})
        self.assertIn("lane_ok", checks)
        self.assertIn("gating_ok", checks)
        self.assertIn("queue_ok", checks)
        self.assertIn("rss_slope_ok", checks)
        self.assertIn("rss_slope_skipped", checks)
        if int(summary.get("rss_samples", 0)) == 0:
            self.assertTrue(bool(checks.get("rss_slope_skipped", False)))
            self.assertTrue(bool(checks.get("rss_slope_ok", False)))

    def test_script_strict_mode_passes_with_relaxed_thresholds(self):
        repo_root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [
                sys.executable,
                "scripts/run_long_smoke.py",
                "--ticks",
                "40",
                "--sample-sec",
                "0.2",
                "--rss-warmup-sec",
                "0",
                "--max-lane-error",
                "0.60",
                "--min-gating-skip-rate",
                "0.00",
                "--max-rss-slope-kb-sec",
                "100000",
                "--strict",
                "--allow-no-display",
            ],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        self.assertEqual(0, completed.returncode, msg=f"Strict script failed:\n{completed.stdout}\n{completed.stderr}")
        stdout = completed.stdout.strip()
        if stdout.startswith("SKIP:"):
            return
        summary = json.loads(stdout)
        checks = dict(summary.get("regression_checks") or {})
        self.assertTrue(bool(checks.get("all_passed", False)))
        if int(summary.get("rss_samples", 0)) == 0:
            self.assertTrue(bool(checks.get("rss_slope_skipped", False)))


if __name__ == "__main__":
    unittest.main()
