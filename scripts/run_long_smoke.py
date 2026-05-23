#!/usr/bin/env python3
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from economy import load_economy_engine


def _read_rss_kb_proc_status(pid: int):
    status_path = Path(f"/proc/{pid}/status")
    if not status_path.exists():
        return None
    try:
        text = status_path.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r"^VmRSS:\s*(\d+)\s*kB$", text, flags=re.MULTILINE)
        if match:
            value = int(match.group(1))
            if value > 0:
                return value
    except Exception:
        return None
    return None


def _read_rss_kb_ps(pid: int):
    try:
        completed = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=1,
            check=False,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    for line in completed.stdout.splitlines():
        token = line.strip()
        if not token:
            continue
        try:
            value = int(token)
        except Exception:
            continue
        if value > 0:
            return value
    return None


def _sample_rss_kb(pid: int, retries: int = 2, retry_sleep_sec: float = 0.03):
    for attempt in range(max(0, int(retries)) + 1):
        rss_proc = _read_rss_kb_proc_status(pid)
        if rss_proc is not None and rss_proc > 0:
            return int(rss_proc), "proc_status"
        rss_ps = _read_rss_kb_ps(pid)
        if rss_ps is not None and rss_ps > 0:
            return int(rss_ps), "ps"
        if attempt < int(retries):
            time.sleep(max(0.0, float(retry_sleep_sec)))
    return None, "missing"


def _median(values):
    if not values:
        return None
    return float(statistics.median(values))


def _linear_slope_kb_per_sec(samples):
    if len(samples) < 2:
        return None
    count = float(len(samples))
    mean_x = sum(float(t) for t, _ in samples) / count
    mean_y = sum(float(v) for _, v in samples) / count
    var_x = sum((float(t) - mean_x) ** 2 for t, _ in samples)
    if var_x <= 1e-9:
        return None
    cov_xy = sum((float(t) - mean_x) * (float(v) - mean_y) for t, v in samples)
    return float(cov_xy / var_x)


def _extract_int_constant(source_text: str, name: str, default: int):
    match = re.search(rf"^{re.escape(name)}\s*=\s*(\d+)\s*$", source_text, flags=re.MULTILINE)
    if not match:
        return int(default)
    try:
        return int(match.group(1))
    except Exception:
        return int(default)


def _load_queue_limits(repo_root: Path):
    source = (repo_root / "main.py").read_text(encoding="utf-8-sig", errors="ignore")
    return {
        "notifications_max": _extract_int_constant(source, "MAX_NOTIFICATIONS", 240),
        "toast_max": _extract_int_constant(source, "MAX_ACHIEVEMENT_TOAST_QUEUE", 64),
        "overlay_max": _extract_int_constant(source, "MAX_LEVEL_UP_OVERLAY_QUEUE", 5),
    }


def _seed_passive_save(xdg_data_home: Path):
    app_dir = xdg_data_home / "KukiKlikker"
    app_dir.mkdir(parents=True, exist_ok=True)
    engine = load_economy_engine()
    state = engine.default_player_state()
    state.cookies = 100_000.0
    state.lifetime_cookies = 100_000.0
    state.buildings["cursor"] = 30
    payload = {
        "save_version": 2,
        "economy_state": state.to_dict(),
    }
    (app_dir / "savegame.json").write_text(json.dumps(payload), encoding="utf-8")


def _parse_smoke_metrics(log_text: str):
    smoke_match = re.search(
        r"Smoke loop exiting \(([^)]+)\): ticks=(\d+)/(\d+) cps_avg=([0-9.]+)ms "
        r"display_timed_avg=([0-9.]+)ms display_light_avg=([0-9.]+)ms logic_ticks=(\d+) dirty_flush=(\d+) heartbeat=(\d+)",
        log_text,
    )
    ui_line = ""
    for line in log_text.splitlines():
        if "UI health summary" in line:
            ui_line = line.strip()
    return smoke_match, ui_line


def _lane_linear_report(ticks_target: int, lane_250: int, lane_500: int, lane_1s: int):
    expected_250 = float(ticks_target) / 5.0
    expected_500 = float(ticks_target) / 10.0
    expected_1s = float(ticks_target) / 20.0

    def _err(actual, expected):
        return abs(float(actual) - expected) / max(1.0, expected)

    return {
        "expected": {
            "lane_250": expected_250,
            "lane_500": expected_500,
            "lane_1s": expected_1s,
        },
        "actual": {
            "lane_250": int(lane_250),
            "lane_500": int(lane_500),
            "lane_1s": int(lane_1s),
        },
        "error_ratio": {
            "lane_250": _err(lane_250, expected_250),
            "lane_500": _err(lane_500, expected_500),
            "lane_1s": _err(lane_1s, expected_1s),
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Run a long headless smoke loop and emit stability metrics.")
    parser.add_argument("--ticks", type=int, default=7200, help="Smoke loop ticks (7200 ~= 6 minutes at 50ms).")
    parser.add_argument("--timeout-ms", type=int, default=0, help="Override smoke timeout in milliseconds.")
    parser.add_argument("--sample-sec", type=float, default=1.0, help="RSS sampling interval in seconds.")
    parser.add_argument(
        "--rss-warmup-sec",
        type=float,
        default=15.0,
        help="Seconds to ignore before RSS drift/slope calculations.",
    )
    parser.add_argument(
        "--rss-window-sec",
        type=float,
        default=60.0,
        help="Window size in seconds for steady-state RSS medians.",
    )
    parser.add_argument(
        "--max-lane-error",
        type=float,
        default=0.05,
        help="Maximum allowed lane error ratio when --strict is enabled.",
    )
    parser.add_argument(
        "--min-gating-skip-rate",
        type=float,
        default=0.20,
        help="Minimum var-skip rate when gating is enabled and --strict is set.",
    )
    parser.add_argument(
        "--max-rss-slope-kb-sec",
        type=float,
        default=128.0,
        help="Maximum absolute post-warmup RSS slope (kB/sec) for --strict.",
    )
    parser.add_argument("--strict", action="store_true", help="Fail if metrics are missing or lane linearity drifts too far.")
    parser.add_argument("--disable-ui-gating", action="store_true", help="Run with COOKIE_DISABLE_UI_GATING=1 for baseline comparison.")
    parser.add_argument(
        "--log-file",
        default="",
        help="Output log path. Defaults to artifacts/long_smoke_<timestamp>.log",
    )
    parser.add_argument(
        "--allow-no-display",
        action="store_true",
        help="Skip with exit code 0 if DISPLAY is unavailable on non-Windows systems.",
    )
    args = parser.parse_args()

    if os.name != "nt" and not os.environ.get("DISPLAY"):
        if args.allow_no_display:
            print("SKIP: DISPLAY is unavailable; long smoke not run.")
            return 0
        print("ERROR: DISPLAY is unavailable.")
        return 2

    repo_root = Path(__file__).resolve().parents[1]
    artifacts_dir = repo_root / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    queue_limits = _load_queue_limits(repo_root)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_file = Path(args.log_file) if args.log_file else artifacts_dir / f"long_smoke_{ts}.log"

    ticks_target = max(1, int(args.ticks))
    timeout_ms = int(args.timeout_ms) if args.timeout_ms > 0 else max(120000, int((ticks_target * 65) + 25000))

    with tempfile.TemporaryDirectory(prefix="cookie_long_smoke_data_") as temp_data:
        temp_data_path = Path(temp_data)
        _seed_passive_save(temp_data_path)
        env = os.environ.copy()
        env.update(
            {
                "COOKIE_SMOKE_LOOP_TICKS": str(ticks_target),
                "COOKIE_SMOKE_LOOP_TIMEOUT_MS": str(timeout_ms),
                "COOKIE_DEV_HEADLESS": "1",
                "COOKIE_DISABLE_AUDIO": "1",
                "COOKIE_UPDATE_ENABLED": "0",
                "COOKIE_LOG_UI_HEALTH": "1",
                "XDG_DATA_HOME": temp_data,
                "PYTHONUNBUFFERED": "1",
            }
        )
        if args.disable_ui_gating:
            env["COOKIE_DISABLE_UI_GATING"] = "1"

        proc = subprocess.Popen(
            [sys.executable, "main.py"],
            cwd=str(repo_root),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        lines = []
        reader_done = {"value": False}

        def _reader():
            if proc.stdout is None:
                reader_done["value"] = True
                return
            for line in proc.stdout:
                lines.append(line)
            reader_done["value"] = True

        reader_thread = threading.Thread(target=_reader, daemon=True)
        reader_thread.start()

        rss_samples = []
        rss_source_counts = {
            "proc_status": 0,
            "ps": 0,
            "missing": 0,
        }
        sample_start_perf = time.perf_counter()
        while proc.poll() is None:
            elapsed_sec = max(0.0, float(time.perf_counter() - sample_start_perf))
            rss_value, rss_source = _sample_rss_kb(proc.pid)
            rss_source_counts[rss_source] = int(rss_source_counts.get(rss_source, 0)) + 1
            if rss_value is not None and int(rss_value) > 0:
                rss_samples.append((elapsed_sec, int(rss_value)))
            time.sleep(max(0.05, float(args.sample_sec)))

        reader_thread.join(timeout=5)
        return_code = int(proc.returncode or 0)
        log_text = "".join(lines)
        log_file.write_text(log_text, encoding="utf-8")

    smoke_match, ui_line = _parse_smoke_metrics(log_text)

    warmup_sec = max(0.0, float(args.rss_warmup_sec))
    window_sec = max(5.0, float(args.rss_window_sec))
    rss_values = [int(value) for _, value in rss_samples]
    rss_raw_start_kb = int(rss_values[0]) if rss_values else None
    rss_raw_end_kb = int(rss_values[-1]) if rss_values else None
    rss_raw_drift_kb = None
    if rss_raw_start_kb is not None and rss_raw_end_kb is not None:
        rss_raw_drift_kb = int(rss_raw_end_kb - rss_raw_start_kb)

    effective_warmup_sec = warmup_sec
    post_warmup_samples = [(float(ts), int(value)) for ts, value in rss_samples if float(ts) >= warmup_sec]
    if rss_samples and not post_warmup_samples:
        post_warmup_samples = [(float(ts), int(value)) for ts, value in rss_samples]
        effective_warmup_sec = 0.0

    first_window_values = []
    last_window_values = []
    if post_warmup_samples:
        first_window_end = effective_warmup_sec + window_sec
        first_window_values = [int(value) for ts, value in post_warmup_samples if float(ts) <= first_window_end]
        if not first_window_values:
            first_window_values = [int(value) for _, value in post_warmup_samples[: min(12, len(post_warmup_samples))]]

        last_ts = float(post_warmup_samples[-1][0])
        last_window_start = max(effective_warmup_sec, last_ts - window_sec)
        last_window_values = [int(value) for ts, value in post_warmup_samples if float(ts) >= last_window_start]
        if not last_window_values:
            last_window_values = [int(value) for _, value in post_warmup_samples[-min(12, len(post_warmup_samples)) :]]

    rss_steady_start_median = _median(first_window_values)
    rss_steady_end_median = _median(last_window_values)
    rss_steady_drift_kb = None
    if rss_steady_start_median is not None and rss_steady_end_median is not None:
        rss_steady_drift_kb = float(rss_steady_end_median - rss_steady_start_median)
    rss_slope_kb_per_sec = _linear_slope_kb_per_sec(post_warmup_samples)

    summary = {
        "return_code": return_code,
        "ticks_target": ticks_target,
        "timeout_ms": timeout_ms,
        "log_file": str(log_file),
        "rss_sample_pid": int(proc.pid),
        "rss_sample_source": "proc_status+ps_fallback",
        "rss_source_counts": rss_source_counts,
        "rss_samples": int(len(rss_samples)),
        "rss_samples_post_warmup": int(len(post_warmup_samples)),
        "rss_warmup_sec": float(warmup_sec),
        "rss_warmup_effective_sec": float(effective_warmup_sec),
        "rss_window_sec": float(window_sec),
        "rss_raw_start_kb": rss_raw_start_kb,
        "rss_raw_end_kb": rss_raw_end_kb,
        "rss_raw_drift_kb": rss_raw_drift_kb,
        "rss_start_kb": int(round(rss_steady_start_median)) if rss_steady_start_median is not None else rss_raw_start_kb,
        "rss_end_kb": int(round(rss_steady_end_median)) if rss_steady_end_median is not None else rss_raw_end_kb,
        "rss_max_kb": int(max(rss_values)) if rss_values else None,
        "rss_drift_kb": int(round(rss_steady_drift_kb)) if rss_steady_drift_kb is not None else rss_raw_drift_kb,
        "rss_steady_start_median_kb": rss_steady_start_median,
        "rss_steady_end_median_kb": rss_steady_end_median,
        "rss_steady_drift_kb": rss_steady_drift_kb,
        "rss_slope_kb_per_sec": rss_slope_kb_per_sec,
        "smoke_metrics": None,
        "ui_health_metrics": None,
        "lane_linearity": None,
        "queue_limits": queue_limits,
        "regression_checks": None,
    }

    if smoke_match:
        (
            reason,
            ticks_actual,
            ticks_total,
            cps_avg_ms,
            display_timed_avg_ms,
            display_light_avg_ms,
            logic_ticks,
            dirty_flush_ticks,
            heartbeat_ticks,
        ) = smoke_match.groups()
        summary["smoke_metrics"] = {
            "reason": reason,
            "ticks_actual": int(ticks_actual),
            "ticks_total": int(ticks_total),
            "cps_avg_ms": float(cps_avg_ms),
            "display_timed_avg_ms": float(display_timed_avg_ms),
            "display_light_avg_ms": float(display_light_avg_ms),
            "logic_ticks": int(logic_ticks),
            "dirty_flush_ticks": int(dirty_flush_ticks),
            "heartbeat_ticks": int(heartbeat_ticks),
        }

    if ui_line:
        lanes_match = re.search(
            r"lanes\{50ms=(\d+) 250ms=(\d+) 500ms=(\d+) 1s=(\d+)\}",
            ui_line,
        )
        dirty_match = re.search(
            r"dirty\{marks=(\d+) flushes=(\d+) hits=(\d+) misses=(\d+) hit_rate=([0-9.]+)\}",
            ui_line,
        )
        display_match = re.search(
            r"display\{timed_calls=(\d+) light_calls=(\d+) var_sets=(\d+) var_skips=(\d+) widget_sets=(\d+) widget_skips=(\d+) gating_disabled=(True|False)\}",
            ui_line,
        )
        queues_match = re.search(
            r"queues\{notifications_max=(\d+) toast_max=(\d+) overlay_max=(\d+) particles_max=(\d+) floating_max=(\d+)\}",
            ui_line,
        )
        if not (lanes_match and dirty_match and display_match and queues_match):
            lanes_match = None
        if lanes_match:
            lane_50, lane_250, lane_500, lane_1s = lanes_match.groups()
            dirty_marks, dirty_flushes, dirty_hits, dirty_misses, dirty_hit_rate = dirty_match.groups()
            timed_calls, light_calls, var_sets, var_skips, widget_sets, widget_skips, gating_disabled = display_match.groups()
            notifications_max, toast_max, overlay_max, particles_max, floating_max = queues_match.groups()
            summary["ui_health_metrics"] = {
                "lane_50": int(lane_50),
                "lane_250": int(lane_250),
                "lane_500": int(lane_500),
                "lane_1s": int(lane_1s),
                "dirty_marks": int(dirty_marks),
                "dirty_flushes": int(dirty_flushes),
                "dirty_hits": int(dirty_hits),
                "dirty_misses": int(dirty_misses),
                "dirty_hit_rate": float(dirty_hit_rate),
                "timed_calls": int(timed_calls),
                "light_calls": int(light_calls),
                "var_sets": int(var_sets),
                "var_skips": int(var_skips),
                "widget_sets": int(widget_sets),
                "widget_skips": int(widget_skips),
                "gating_disabled": gating_disabled == "True",
                "notifications_max": int(notifications_max),
                "toast_max": int(toast_max),
                "overlay_max": int(overlay_max),
                "particles_max": int(particles_max),
                "floating_max": int(floating_max),
            }
            summary["lane_linearity"] = _lane_linear_report(
                ticks_target=ticks_target,
                lane_250=int(lane_250),
                lane_500=int(lane_500),
                lane_1s=int(lane_1s),
            )

    lane_errors = None
    lane_max_error = None
    lane_ok = False
    if summary["lane_linearity"] is not None:
        lane_errors = summary["lane_linearity"].get("error_ratio", {})
        lane_values = [
            float(lane_errors.get("lane_250", 0.0)),
            float(lane_errors.get("lane_500", 0.0)),
            float(lane_errors.get("lane_1s", 0.0)),
        ]
        lane_max_error = max(lane_values) if lane_values else None
        lane_ok = lane_max_error is not None and lane_max_error <= float(args.max_lane_error)

    gating_skip_rate = None
    gating_ok = False
    queue_ok = False
    queue_violation = []
    if summary["ui_health_metrics"] is not None:
        ui_metrics = dict(summary["ui_health_metrics"])
        total_var_ops = int(ui_metrics.get("var_sets", 0)) + int(ui_metrics.get("var_skips", 0))
        if total_var_ops > 0:
            gating_skip_rate = float(ui_metrics.get("var_skips", 0)) / float(total_var_ops)
        else:
            gating_skip_rate = 0.0
        if bool(ui_metrics.get("gating_disabled", False)):
            gating_ok = True
        else:
            gating_ok = gating_skip_rate >= float(args.min_gating_skip_rate)

        for key, limit in queue_limits.items():
            value = int(ui_metrics.get(key, 0))
            if value > int(limit):
                queue_violation.append({"key": str(key), "value": int(value), "limit": int(limit)})
        queue_ok = len(queue_violation) == 0

    rss_slope_skipped = rss_slope_kb_per_sec is None
    if rss_slope_skipped:
        # Some environments (notably native Windows without /proc and without ps)
        # cannot provide RSS samples reliably. Treat unavailable slope as skipped
        # so strict mode remains meaningful for the other regression checks.
        slope_ok = True
    else:
        slope_ok = abs(float(rss_slope_kb_per_sec)) <= float(args.max_rss_slope_kb_sec)
    summary["regression_checks"] = {
        "thresholds": {
            "max_lane_error_ratio": float(args.max_lane_error),
            "min_gating_skip_rate": float(args.min_gating_skip_rate),
            "max_rss_slope_kb_per_sec": float(args.max_rss_slope_kb_sec),
        },
        "lane_max_error_ratio": lane_max_error,
        "lane_ok": bool(lane_ok),
        "gating_skip_rate": gating_skip_rate,
        "gating_ok": bool(gating_ok),
        "queue_ok": bool(queue_ok),
        "queue_violations": queue_violation,
        "rss_slope_kb_per_sec": rss_slope_kb_per_sec,
        "rss_slope_skipped": bool(rss_slope_skipped),
        "rss_slope_ok": bool(slope_ok),
        "all_passed": bool(lane_ok and gating_ok and queue_ok and slope_ok),
    }

    print(json.dumps(summary, indent=2, sort_keys=True))

    if return_code != 0:
        return 1
    if args.strict:
        if (
            summary["smoke_metrics"] is None
            or summary["ui_health_metrics"] is None
            or summary["lane_linearity"] is None
            or summary["regression_checks"] is None
        ):
            return 1
        if not bool(summary["regression_checks"].get("all_passed", False)):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
