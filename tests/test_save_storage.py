import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import save_storage
from save_storage import atomic_write_json


class SaveStorageTests(unittest.TestCase):
    def test_atomic_write_json_concurrent_writers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            save_path = Path(temp_dir) / "savegame.json"
            failures = []
            start_barrier = threading.Barrier(8)

            def worker(worker_id):
                try:
                    start_barrier.wait(timeout=5)
                    for sequence in range(40):
                        atomic_write_json(
                            str(save_path),
                            {"worker": int(worker_id), "sequence": int(sequence)},
                        )
                except Exception as exc:  # pragma: no cover - only hit on failure
                    failures.append(exc)

            threads = [
                threading.Thread(target=worker, args=(index,), daemon=True)
                for index in range(8)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)

            self.assertEqual(failures, [])
            with open(save_path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            self.assertIsInstance(payload, dict)
            self.assertIn("worker", payload)
            self.assertIn("sequence", payload)

    def test_atomic_write_json_retries_transient_replace_permission_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            save_path = Path(temp_dir) / "savegame.json"
            call_count = {"count": 0}
            real_replace = save_storage.os.replace

            def flaky_replace(src, dst):
                call_count["count"] += 1
                if call_count["count"] < 4:
                    raise PermissionError(13, "Access denied", str(dst))
                return real_replace(src, dst)

            with mock.patch("save_storage.os.replace", side_effect=flaky_replace):
                atomic_write_json(str(save_path), {"worker": 1, "sequence": 99})

            self.assertGreaterEqual(call_count["count"], 4)
            with open(save_path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            self.assertEqual(payload.get("sequence"), 99)


if __name__ == "__main__":
    unittest.main()
