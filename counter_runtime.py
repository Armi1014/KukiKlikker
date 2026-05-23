from collections import deque
import time


class ClickRateTracker:
    """Sliding-window click rate sampler."""

    def __init__(self, window_sec=1.2):
        self.window_sec = max(0.2, float(window_sec))
        self.samples = deque()

    def reset(self):
        self.samples.clear()

    def trim(self, now_ts=None):
        if now_ts is None:
            now_ts = time.time()
        cutoff = float(now_ts) - self.window_sec
        while self.samples and self.samples[0] < cutoff:
            self.samples.popleft()

    def record(self, now_ts=None):
        if now_ts is None:
            now_ts = time.time()
        now_val = float(now_ts)
        self.samples.append(now_val)
        self.trim(now_val)

    def rate(self, now_ts=None):
        if not self.samples:
            return 0.0
        if now_ts is None:
            now_ts = time.time()
        now_val = float(now_ts)
        self.trim(now_val)
        if not self.samples:
            return 0.0
        oldest = float(self.samples[0])
        span = max(0.08, now_val - oldest)
        return float(len(self.samples)) / span


class PassiveIncomeAccumulator:
    """Delta-time passive CPS accumulator for smooth high-CPS updates."""

    def __init__(self):
        self.fractional_buffer = 0.0
        self.last_step_ts = None

    def reset(self, now_ts=None):
        self.fractional_buffer = 0.0
        self.last_step_ts = float(time.perf_counter() if now_ts is None else now_ts)

    def set_fractional_buffer(self, value):
        self.fractional_buffer = max(0.0, float(value))

    def step(self, cps_value, now_ts=None):
        now = float(time.perf_counter() if now_ts is None else now_ts)
        if self.last_step_ts is None:
            self.last_step_ts = now
            return 0

        dt = max(0.0, now - float(self.last_step_ts))
        self.last_step_ts = now

        cps = max(0.0, float(cps_value))
        if cps <= 0.0 or dt <= 0.0:
            return 0

        self.fractional_buffer += cps * dt
        gain = int(self.fractional_buffer)
        if gain > 0:
            self.fractional_buffer -= gain
        return gain
