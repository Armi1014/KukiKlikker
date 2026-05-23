import time
import unittest
from pathlib import Path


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


class NotificationDedupeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = _main_source()
        normalize_fn = _extract_function_body(source, "_normalize_notification_dedupe_key", "_prune_notification_dedupe_state")
        prune_fn = _extract_function_body(source, "_prune_notification_dedupe_state", "_notification_should_emit")
        should_emit_fn = _extract_function_body(source, "_notification_should_emit", "_render_notifications_text")

        cls.namespace = {
            "time": time,
            "NOTIFICATION_DEDUPE_TTL_SEC": 6.0,
            "NOTIFICATION_DEDUPE_MAX_KEYS": 512,
            "notification_dedupe_timestamps": {},
        }
        exec("\n\n".join([normalize_fn, prune_fn, should_emit_fn]), cls.namespace)

    def setUp(self):
        self.namespace["notification_dedupe_timestamps"].clear()

    @property
    def namespace(self):
        return self.__class__.namespace

    def test_blocks_duplicate_within_ttl(self):
        should_emit = self.namespace["_notification_should_emit"]
        self.assertTrue(should_emit("Upgrade purchased", now_ts=100.0, ttl_sec=5.0))
        self.assertFalse(should_emit("Upgrade purchased", now_ts=103.0, ttl_sec=5.0))
        self.assertTrue(should_emit("Upgrade purchased", now_ts=106.0, ttl_sec=5.0))

    def test_critical_messages_bypass_dedupe(self):
        should_emit = self.namespace["_notification_should_emit"]
        self.assertTrue(should_emit("Low disk space", now_ts=200.0, ttl_sec=30.0))
        self.assertTrue(should_emit("Low disk space", now_ts=201.0, ttl_sec=30.0, critical=True))

    def test_dedupe_key_overrides_message_text(self):
        should_emit = self.namespace["_notification_should_emit"]
        self.assertTrue(should_emit("A", dedupe_key="same-key", now_ts=300.0, ttl_sec=10.0))
        self.assertFalse(should_emit("B", dedupe_key="same-key", now_ts=305.0, ttl_sec=10.0))
        self.assertTrue(should_emit("B", dedupe_key="same-key", now_ts=311.0, ttl_sec=10.0))


if __name__ == "__main__":
    unittest.main()
