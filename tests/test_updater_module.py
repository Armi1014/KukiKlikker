import json
import os
import tempfile
import unittest

from updater import (
    check_for_updates_async_controller,
    download_and_install_update_async_controller,
    download_update_binary,
    forced_update_backoff_info,
    load_update_runtime_state,
    normalize_update_manifest,
    run_auto_update_flow_controller,
)


class _FakeResponse:
    def __init__(self, *, status_code=200, headers=None, content=b"", json_payload=None, json_error=None, chunks=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.content = content
        self._json_payload = json_payload
        self._json_error = json_error
        self._chunks = chunks or []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._json_payload

    def iter_content(self, chunk_size=8192):
        del chunk_size
        for chunk in self._chunks:
            yield chunk


class UpdaterModuleTests(unittest.TestCase):
    @staticmethod
    def _state_accessors(initial_state):
        state = dict(initial_state)

        def state_get(key, default=None):
            return state.get(key, default)

        def state_set(key, value):
            state[key] = value
            return value

        return state, state_get, state_set

    def test_normalize_update_manifest_rejects_non_https_url(self):
        with self.assertRaises(RuntimeError):
            normalize_update_manifest(
                {
                    "version": "1.2.3",
                    "exe_url": "http://example.com/game.exe",
                    "sha256": "a" * 64,
                }
            )

    def test_load_update_runtime_state_prunes_stale_and_invalid_attempts(self):
        payload = {
            "forced_attempts": {
                "1.0.0": {"attempts": 2, "last_ts": 980.0},
                "1.0.1": {"attempts": 5, "last_ts": 100.0},
                "": {"attempts": 2, "last_ts": 980.0},
                "1.0.2": {"attempts": 0, "last_ts": 980.0},
            }
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            state_path = os.path.join(temp_dir, "update_state.json")
            with open(state_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)

            result = load_update_runtime_state(
                state_path,
                now_ts=1_000.0,
                stale_after_sec=300.0,
            )

        self.assertIn("1.0.0", result["forced_attempts"])
        self.assertNotIn("1.0.1", result["forced_attempts"])
        self.assertNotIn("1.0.2", result["forced_attempts"])

    def test_forced_update_backoff_info_blocks_after_limit(self):
        state = {"forced_attempts": {"2.0.0": {"attempts": 3, "last_ts": 950.0}}}

        blocked = forced_update_backoff_info(
            state,
            "2.0.0",
            max_attempts=3,
            cooldown_sec=120,
            now_ts=1_000.0,
        )
        self.assertTrue(blocked["blocked"])
        self.assertEqual(blocked["attempts"], 3)
        self.assertEqual(blocked["remaining_sec"], 70)

        unblocked = forced_update_backoff_info(
            state,
            "2.0.0",
            max_attempts=3,
            cooldown_sec=120,
            now_ts=1_080.0,
        )
        self.assertFalse(unblocked["blocked"])
        self.assertEqual(unblocked["remaining_sec"], 0)

    def test_download_update_binary_detects_checksum_mismatch_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest = {
                "version": "1.9.0",
                "exe_url": "https://example.com/game.exe",
                "sha256": "0" * 64,
            }

            def fake_get(*_args, **_kwargs):
                return _FakeResponse(
                    status_code=200,
                    headers={"Content-Length": "3"},
                    chunks=[b"abc"],
                )

            staged_path = os.path.join(temp_dir, "game_1.9.0.exe")

            with self.assertRaises(RuntimeError):
                download_update_binary(
                    manifest,
                    update_cache_dir=temp_dir,
                    app_id="Game",
                    check_timeout_sec=5,
                    download_timeout_sec=5,
                    max_file_bytes=10_000,
                    chunk_bytes=1024,
                    requests_get=fake_get,
                    staged_update_path_resolver=lambda _version: staged_path,
                )

            self.assertFalse(os.path.exists(staged_path))
            self.assertFalse(os.path.exists(staged_path + ".part"))

    def test_download_update_binary_rejects_declared_oversized_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest = {
                "version": "2.0.0",
                "exe_url": "https://example.com/game.exe",
                "sha256": "a" * 64,
            }

            def fake_get(*_args, **_kwargs):
                return _FakeResponse(
                    status_code=200,
                    headers={"Content-Length": "5000"},
                    chunks=[b"x" * 8],
                )

            with self.assertRaises(RuntimeError) as ctx:
                download_update_binary(
                    manifest,
                    update_cache_dir=temp_dir,
                    app_id="Game",
                    check_timeout_sec=5,
                    download_timeout_sec=5,
                    max_file_bytes=1024,
                    chunk_bytes=256,
                    requests_get=fake_get,
                    staged_update_path_resolver=lambda _version: os.path.join(temp_dir, "game.exe"),
                )

            self.assertIn("too large", str(ctx.exception).lower())

    def test_run_auto_update_flow_controller_source_mode_shows_info_instead_of_install(self):
        notifications = []
        statuses = []
        dialogs = []
        downloads = []

        run_auto_update_flow_controller(
            parent=None,
            startup=False,
            auto_update_enabled=True,
            state_get=lambda key, default=None: {
                "auto_update_check_in_progress": False,
                "auto_update_download_in_progress": False,
            }.get(key, default),
            set_status_fn=lambda text: statuses.append(str(text)),
            notify_fn=lambda text: notifications.append(str(text)),
            check_for_updates_async_fn=lambda **kwargs: kwargs["on_complete"](
                {
                    "ok": True,
                    "available": True,
                    "manifest": {"version": "2.0.0"},
                }
            ),
            show_themed_info_fn=lambda **kwargs: dialogs.append(dict(kwargs)),
            download_and_install_update_async_fn=lambda **kwargs: downloads.append(dict(kwargs)),
            friendly_update_error_message_fn=lambda error: str(error),
            is_frozen=False,
        )

        self.assertTrue(statuses)
        self.assertIn("Automatic install works in the packaged game build.", statuses[-1])
        self.assertEqual(len(dialogs), 1)
        self.assertEqual(downloads, [])
        self.assertEqual(notifications, [])

    def test_check_for_updates_async_controller_returns_cached_result_inside_interval(self):
        state, state_get, state_set = self._state_accessors(
            {
                "auto_update_check_in_progress": False,
                "auto_update_last_check_ts": 1_000.0,
                "auto_update_available": True,
                "auto_update_remote_manifest": {"version": "3.1.0"},
            }
        )
        callbacks = []
        async_calls = []
        statuses = []

        check_for_updates_async_controller(
            force=False,
            silent=True,
            on_complete=lambda payload: callbacks.append(dict(payload)),
            auto_update_enabled=True,
            state_get=state_get,
            state_set=state_set,
            auto_update_min_check_interval_sec=120,
            current_time_fn=lambda: 1_050.0,
            current_app_version_fn=lambda: "3.0.0",
            fetch_manifest_fn=lambda: {"version": "3.2.0"},
            compare_versions_fn=lambda *_args: 1,
            staged_update_path_for_version_fn=lambda _version: "",
            compute_sha256_file_fn=lambda _path: "",
            set_status_fn=lambda text: statuses.append(str(text)),
            notify_fn=lambda _text: None,
            clear_forced_update_attempt_fn=lambda _version: None,
            run_async_task_fn=lambda *args, **kwargs: async_calls.append((args, kwargs)),
        )

        self.assertEqual(async_calls, [])
        self.assertEqual(len(callbacks), 1)
        self.assertTrue(callbacks[0]["ok"])
        self.assertTrue(callbacks[0]["available"])
        self.assertEqual(callbacks[0]["manifest"]["version"], "3.1.0")
        self.assertEqual(statuses, [])
        self.assertFalse(state["auto_update_check_in_progress"])

    def test_check_for_updates_async_controller_sets_ready_path_when_staged_hash_matches(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            staged_path = os.path.join(temp_dir, "Game_2.0.0.exe")
            with open(staged_path, "wb") as handle:
                handle.write(b"ready")

            state, state_get, state_set = self._state_accessors(
                {
                    "auto_update_check_in_progress": False,
                    "auto_update_last_check_ts": 0.0,
                    "auto_update_available": False,
                    "auto_update_remote_manifest": {},
                    "auto_update_last_notified_version": "",
                    "auto_update_ready_path": "",
                    "auto_update_ready_version": "",
                }
            )
            notifications = []
            statuses = []
            completions = []

            def run_async_task(task, on_success=None, on_error=None):
                del on_error
                result = task()
                if callable(on_success):
                    on_success(result)

            check_for_updates_async_controller(
                force=True,
                silent=False,
                on_complete=lambda payload: completions.append(dict(payload)),
                auto_update_enabled=True,
                state_get=state_get,
                state_set=state_set,
                auto_update_min_check_interval_sec=120,
                current_time_fn=lambda: 2_000.0,
                current_app_version_fn=lambda: "1.9.0",
                fetch_manifest_fn=lambda: {
                    "version": "2.0.0",
                    "sha256": "b" * 64,
                    "exe_url": "https://example.com/game.exe",
                },
                compare_versions_fn=lambda _remote, _local: 1,
                staged_update_path_for_version_fn=lambda _version: staged_path,
                compute_sha256_file_fn=lambda _path: "b" * 64,
                set_status_fn=lambda text: statuses.append(str(text)),
                notify_fn=lambda text: notifications.append(str(text)),
                clear_forced_update_attempt_fn=lambda _version: None,
                run_async_task_fn=run_async_task,
            )

            self.assertFalse(state["auto_update_check_in_progress"])
            self.assertTrue(state["auto_update_available"])
            self.assertEqual(state["auto_update_ready_path"], staged_path)
            self.assertEqual(state["auto_update_ready_version"], "2.0.0")
            self.assertIn("ready to install", statuses[-1])
            self.assertEqual(state["auto_update_last_notified_version"], "2.0.0")
            self.assertEqual(len(notifications), 1)
            self.assertTrue(completions and completions[-1]["ok"])

    def test_download_and_install_controller_records_forced_attempt_and_installs(self):
        state, state_get, state_set = self._state_accessors(
            {
                "auto_update_download_in_progress": False,
                "auto_update_check_in_progress": False,
                "auto_update_ready_path": "",
                "auto_update_ready_version": "",
                "auto_update_last_error": "",
                "auto_update_available": True,
                "auto_update_remote_manifest": {
                    "version": "2.1.0",
                    "sha256": "c" * 64,
                    "exe_url": "https://example.com/game.exe",
                },
            }
        )
        statuses = []
        notifications = []
        forced_attempts = []
        installs = []
        async_calls = []

        def run_async_task(task, on_success=None, on_error=None):
            del on_error
            async_calls.append("run")
            result = task()
            if callable(on_success):
                on_success(result)

        download_and_install_update_async_controller(
            parent=None,
            force_no_prompt=True,
            silent=False,
            startup_forced=True,
            auto_update_enabled=True,
            is_frozen=True,
            state_get=state_get,
            state_set=state_set,
            set_status_fn=lambda text: statuses.append(str(text)),
            notify_fn=lambda text: notifications.append(str(text)),
            ask_yes_no_fn=lambda *_args, **_kwargs: True,
            install_ready_update_fn=lambda **kwargs: installs.append(dict(kwargs)),
            check_for_updates_async_fn=lambda **_kwargs: None,
            record_forced_update_attempt_fn=lambda version: forced_attempts.append(str(version)),
            download_update_binary_fn=lambda _manifest: "/tmp/update.exe",
            is_manifest_payload_same_as_running_binary_fn=lambda _manifest: False,
            current_app_version_fn=lambda: "2.0.0",
            run_async_task_fn=run_async_task,
            friendly_update_error_message_fn=lambda error: str(error),
        )

        self.assertEqual(async_calls, ["run"])
        self.assertEqual(forced_attempts, ["2.1.0"])
        self.assertFalse(state["auto_update_download_in_progress"])
        self.assertEqual(state["auto_update_ready_path"], "/tmp/update.exe")
        self.assertEqual(state["auto_update_ready_version"], "2.1.0")
        self.assertTrue(installs)
        self.assertTrue(installs[-1]["skip_confirm"])
        self.assertEqual(notifications, ["Update v2.1.0 downloaded successfully."])
        self.assertIn("ready. Closing game to install", statuses[-1])

    def test_download_and_install_controller_sets_friendly_error(self):
        state, state_get, state_set = self._state_accessors(
            {
                "auto_update_download_in_progress": False,
                "auto_update_check_in_progress": False,
                "auto_update_ready_path": "",
                "auto_update_ready_version": "",
                "auto_update_last_error": "",
                "auto_update_available": True,
                "auto_update_remote_manifest": {
                    "version": "2.2.0",
                    "sha256": "d" * 64,
                    "exe_url": "https://example.com/game.exe",
                },
            }
        )
        statuses = []
        notifications = []

        def run_async_task(task, on_success=None, on_error=None):
            del on_success
            try:
                task()
            except Exception as exc:
                if callable(on_error):
                    on_error(exc)

        def fail_download(_manifest):
            raise RuntimeError("timeout")

        download_and_install_update_async_controller(
            parent=None,
            force_no_prompt=True,
            silent=False,
            startup_forced=False,
            auto_update_enabled=True,
            is_frozen=True,
            state_get=state_get,
            state_set=state_set,
            set_status_fn=lambda text: statuses.append(str(text)),
            notify_fn=lambda text: notifications.append(str(text)),
            ask_yes_no_fn=lambda *_args, **_kwargs: True,
            install_ready_update_fn=lambda **_kwargs: None,
            check_for_updates_async_fn=lambda **_kwargs: None,
            record_forced_update_attempt_fn=lambda _version: None,
            download_update_binary_fn=fail_download,
            is_manifest_payload_same_as_running_binary_fn=lambda _manifest: False,
            current_app_version_fn=lambda: "2.1.0",
            run_async_task_fn=run_async_task,
            friendly_update_error_message_fn=lambda _error: "friendly timeout",
        )

        self.assertFalse(state["auto_update_download_in_progress"])
        self.assertEqual(state["auto_update_last_error"], "friendly timeout")
        self.assertIn("friendly timeout", statuses[-1])
        self.assertEqual(notifications[-1], "Update download failed: friendly timeout")


if __name__ == "__main__":
    unittest.main()
