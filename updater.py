from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Callable, Mapping


def split_version_tokens(value: Any) -> list[Any]:
    cleaned = str(value or "").strip().lstrip("vV")
    if not cleaned:
        return []
    tokens: list[Any] = []
    buffer: list[str] = []
    is_digit = None

    def flush() -> None:
        nonlocal buffer, is_digit
        if not buffer:
            is_digit = None
            return
        chunk = "".join(buffer)
        if is_digit:
            try:
                tokens.append(int(chunk))
            except Exception:
                tokens.append(0)
        else:
            tokens.append(chunk.lower())
        buffer = []
        is_digit = None

    for char in cleaned:
        if char.isdigit():
            char_is_digit = True
        elif char.isalpha():
            char_is_digit = False
        else:
            flush()
            continue
        if is_digit is None:
            is_digit = char_is_digit
        elif is_digit != char_is_digit:
            flush()
            is_digit = char_is_digit
        buffer.append(char)
    flush()
    return tokens


def compare_versions(left: Any, right: Any) -> int:
    left_tokens = split_version_tokens(left)
    right_tokens = split_version_tokens(right)
    max_len = max(len(left_tokens), len(right_tokens))

    for idx in range(max_len):
        left_exists = idx < len(left_tokens)
        right_exists = idx < len(right_tokens)
        if not left_exists and not right_exists:
            continue
        if not left_exists:
            rv = right_tokens[idx]
            if isinstance(rv, int):
                if rv > 0:
                    return -1
                continue
            return 1
        if not right_exists:
            lv = left_tokens[idx]
            if isinstance(lv, int):
                if lv > 0:
                    return 1
                continue
            return -1

        lv = left_tokens[idx]
        rv = right_tokens[idx]
        if isinstance(lv, int) and isinstance(rv, int):
            if lv > rv:
                return 1
            if lv < rv:
                return -1
            continue
        if isinstance(lv, int) and isinstance(rv, str):
            return 1
        if isinstance(lv, str) and isinstance(rv, int):
            return -1
        if str(lv) > str(rv):
            return 1
        if str(lv) < str(rv):
            return -1
    return 0


def format_bytes_compact(size_bytes: Any) -> str:
    amount = max(0, int(size_bytes))
    if amount < 1024:
        return f"{amount} B"
    kb = amount / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024.0:
        return f"{mb:.1f} MB"
    gb = mb / 1024.0
    return f"{gb:.2f} GB"


def normalize_update_manifest(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise RuntimeError("Update manifest must be a JSON object.")

    version = str(payload.get("version", "") or "").strip().lstrip("vV")
    if not version:
        raise RuntimeError("Update manifest is missing 'version'.")

    exe_url = str(payload.get("exe_url", "") or "").strip()
    if not exe_url:
        raise RuntimeError("Update manifest is missing 'exe_url'.")
    if not exe_url.lower().startswith("https://"):
        raise RuntimeError("Update manifest exe_url must be HTTPS.")
    if "/OWNER/UPDATE_REPO/" in exe_url:
        raise RuntimeError(
            "Update manifest still has template URL OWNER/UPDATE_REPO. "
            "Upload the real release asset URL in update_manifest.json."
        )

    checksum = str(payload.get("sha256", "") or "").strip().lower()
    if len(checksum) != 64 or any(ch not in "0123456789abcdef" for ch in checksum):
        raise RuntimeError("Update manifest has invalid sha256 checksum.")

    try:
        size_bytes = int(payload.get("size_bytes", 0) or 0)
    except Exception:
        size_bytes = 0
    if size_bytes < 0:
        size_bytes = 0

    min_version = str(payload.get("min_version", "") or "").strip().lstrip("vV")
    notes_url = str(payload.get("notes_url", "") or "").strip()
    release_page = str(payload.get("release_page", "") or "").strip()

    return {
        "version": version,
        "exe_url": exe_url,
        "sha256": checksum,
        "size_bytes": size_bytes,
        "min_version": min_version,
        "notes_url": notes_url,
        "release_page": release_page,
    }


def staged_update_path_for_version(version: Any, *, update_cache_dir: str, app_id: str) -> str:
    safe_version = "".join(ch for ch in str(version or "") if ch.isalnum() or ch in ("-", "_", "."))
    safe_version = safe_version or "latest"
    return os.path.join(str(update_cache_dir), f"{str(app_id)}_{safe_version}.exe")


def compute_sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


def current_exe_path(*, is_frozen: bool, executable_path: Any) -> str:
    if not bool(is_frozen):
        return ""
    try:
        path = os.path.abspath(str(executable_path or "")).strip()
    except Exception:
        path = ""
    if path and os.path.exists(path):
        return path
    return ""


def is_manifest_payload_same_as_running_binary(
    manifest: Any,
    *,
    current_exe_resolver: Callable[[], str],
    hash_file: Callable[[str], str],
) -> bool:
    if not isinstance(manifest, dict):
        return False
    expected_hash = str(manifest.get("sha256", "") or "").strip().lower()
    if len(expected_hash) != 64:
        return False
    exe_path = str(current_exe_resolver() or "").strip()
    if not exe_path:
        return False
    try:
        local_hash = hash_file(exe_path)
    except Exception:
        return False
    return bool(local_hash and local_hash == expected_hash)


def fetch_update_manifest(
    manifest_url: str,
    *,
    requests_get: Callable[..., Any],
    app_id: str,
    check_timeout_sec: float,
    normalize_manifest: Callable[[Any], dict[str, Any]] = normalize_update_manifest,
) -> dict[str, Any]:
    headers = {
        "Accept": "application/json",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "User-Agent": f"{str(app_id)}-Updater/1.0",
    }
    timeout = (float(check_timeout_sec), float(check_timeout_sec))

    with requests_get(str(manifest_url), headers=headers, timeout=timeout) as response:
        status = int(getattr(response, "status_code", 0) or 0)
        if status != 200:
            raise RuntimeError(f"Manifest request failed with HTTP {status}.")
        raw_bytes = response.content or b""
        if len(raw_bytes) > (256 * 1024):
            raise RuntimeError("Manifest payload is unexpectedly large.")
        try:
            payload = response.json()
        except Exception as exc:
            raise RuntimeError(f"Manifest is not valid JSON: {exc}") from exc
    return normalize_manifest(payload)


def _normalize_attempts_payload(
    raw_attempts: Any,
    *,
    now_ts: float,
    stale_after_sec: float,
) -> dict[str, dict[str, float | int]]:
    normalized_attempts: dict[str, dict[str, float | int]] = {}
    if not isinstance(raw_attempts, dict):
        return normalized_attempts

    for raw_version, raw_meta in raw_attempts.items():
        version = str(raw_version or "").strip().lstrip("vV")
        if not version or not isinstance(raw_meta, dict):
            continue
        try:
            attempts = int(raw_meta.get("attempts", 0))
        except Exception:
            attempts = 0
        try:
            last_ts = float(raw_meta.get("last_ts", 0.0))
        except Exception:
            last_ts = 0.0
        if attempts <= 0:
            continue
        if last_ts > 0 and (now_ts - last_ts) > float(stale_after_sec):
            continue
        normalized_attempts[version] = {
            "attempts": max(1, attempts),
            "last_ts": max(0.0, last_ts),
        }
    return normalized_attempts


def load_update_runtime_state(
    state_file: str,
    *,
    now_ts: float | None = None,
    stale_after_sec: float = 7 * 24 * 3600,
) -> dict[str, dict[str, dict[str, float | int]]]:
    default_state = {"forced_attempts": {}}
    if not os.path.exists(state_file):
        return default_state
    try:
        with open(state_file, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return default_state

    if not isinstance(payload, dict):
        return default_state
    clean_now_ts = float(time.time() if now_ts is None else now_ts)
    normalized_attempts = _normalize_attempts_payload(
        payload.get("forced_attempts", {}),
        now_ts=clean_now_ts,
        stale_after_sec=float(stale_after_sec),
    )
    return {"forced_attempts": normalized_attempts}


def save_update_runtime_state(
    state_file: str,
    state: Any,
    *,
    atomic_write_json_fn: Callable[[str, Any], None],
) -> None:
    safe_state = state if isinstance(state, dict) else {"forced_attempts": {}}
    atomic_write_json_fn(state_file, safe_state)


def record_forced_update_attempt(
    state: Any,
    version: Any,
    *,
    now_ts: float | None = None,
) -> dict[str, dict[str, dict[str, float | int]]]:
    clean_version = str(version or "").strip().lstrip("vV")
    safe_state = state if isinstance(state, dict) else {"forced_attempts": {}}
    attempts_map = safe_state.get("forced_attempts", {})
    if not isinstance(attempts_map, dict):
        attempts_map = {}

    if clean_version:
        meta = attempts_map.get(clean_version, {})
        if not isinstance(meta, dict):
            meta = {}
        try:
            previous = int(meta.get("attempts", 0))
        except Exception:
            previous = 0
        attempts_map[clean_version] = {
            "attempts": max(0, previous) + 1,
            "last_ts": float(time.time() if now_ts is None else now_ts),
        }
    return {"forced_attempts": attempts_map}


def clear_forced_update_attempt(
    state: Any,
    version: Any,
) -> dict[str, dict[str, dict[str, float | int]]]:
    clean_version = str(version or "").strip().lstrip("vV")
    safe_state = state if isinstance(state, dict) else {"forced_attempts": {}}
    attempts_map = safe_state.get("forced_attempts", {})
    if not isinstance(attempts_map, dict):
        attempts_map = {}
    if clean_version and clean_version in attempts_map:
        attempts_map.pop(clean_version, None)
    return {"forced_attempts": attempts_map}


def forced_update_backoff_info(
    state: Any,
    version: Any,
    *,
    max_attempts: int,
    cooldown_sec: int,
    now_ts: float | None = None,
) -> dict[str, int | bool]:
    clean_version = str(version or "").strip().lstrip("vV")
    if not clean_version:
        return {"blocked": False, "attempts": 0, "remaining_sec": 0}

    safe_state = state if isinstance(state, dict) else {"forced_attempts": {}}
    attempts_map = safe_state.get("forced_attempts", {})
    if not isinstance(attempts_map, dict):
        attempts_map = {}
    meta = attempts_map.get(clean_version, {})
    if not isinstance(meta, dict):
        meta = {}
    try:
        attempts = int(meta.get("attempts", 0))
    except Exception:
        attempts = 0
    try:
        last_ts = float(meta.get("last_ts", 0.0))
    except Exception:
        last_ts = 0.0

    if attempts < int(max_attempts):
        return {"blocked": False, "attempts": max(0, attempts), "remaining_sec": 0}

    current_ts = float(time.time() if now_ts is None else now_ts)
    elapsed = max(0.0, current_ts - last_ts) if last_ts > 0 else float(cooldown_sec)
    remaining = max(0, int(int(cooldown_sec) - elapsed))
    return {"blocked": remaining > 0, "attempts": max(0, attempts), "remaining_sec": remaining}


def friendly_update_error_message(error: Any) -> str:
    raw = str(error or "").strip()
    if not raw:
        return "Could not check for updates right now. Please try again."

    lowered = raw.lower()
    if "checksum mismatch" in lowered:
        return "The downloaded update failed integrity verification. Your current version was kept."
    if "manifest request failed" in lowered or "manifest is not valid json" in lowered:
        return "Could not reach update information. Check your internet connection and try again."
    if "update manifest is missing" in lowered or "update manifest" in lowered:
        return "Update information is incomplete right now. Please try again later."
    if "download failed with http" in lowered:
        return "Could not download the update. Check your internet connection and try again."
    if "timed out" in lowered or "timeout" in lowered:
        return "Update request timed out. Please check your connection and try again."
    if "too large" in lowered or "exceeded maximum allowed size" in lowered:
        return "The update package looks invalid. Installation was canceled."
    if "missing update manifest payload" in lowered:
        return "Update check did not return valid data. Please try again."
    if "packaged exe build" in lowered:
        return "Automatic install works in the packaged game build."
    if "disabled" in lowered:
        return "Automatic updates are currently disabled."
    return raw


def update_status_summary_text(
    state: Mapping[str, Any],
    *,
    auto_update_enabled: bool,
    format_bytes_compact_fn: Callable[[Any], str] = format_bytes_compact,
) -> str:
    if not bool(auto_update_enabled):
        return "Automatic updates are off."
    if bool(state.get("auto_update_download_in_progress", False)):
        done = max(0, int(state.get("auto_update_download_bytes", 0)))
        total = max(0, int(state.get("auto_update_download_total_bytes", 0)))
        version = str(state.get("auto_update_download_version", "") or "")
        if total > 0:
            ratio = min(1.0, done / float(total))
            return (
                f"Downloading update {version} "
                f"({ratio * 100:.1f}% | {format_bytes_compact_fn(done)} / {format_bytes_compact_fn(total)})"
            ).strip()
        return f"Downloading update {version} ({format_bytes_compact_fn(done)}).".strip()
    if bool(state.get("auto_update_check_in_progress", False)):
        return "Checking for updates..."
    return str(state.get("auto_update_status", "Updater: idle.") or "Updater: idle.")


def update_detail_summary_text(
    state: Mapping[str, Any],
    *,
    auto_update_enabled: bool,
    current_version: str,
    format_duration_compact_fn: Callable[[float], str],
    now_ts: float | None = None,
) -> str:
    if not bool(auto_update_enabled):
        return "Enable automatic updates to check for new versions."
    details = [f"Current version: {str(current_version or '').strip() or '0.0.0'}"]

    if bool(state.get("auto_update_available", False)):
        manifest = state.get("auto_update_remote_manifest", {})
        if isinstance(manifest, dict):
            remote_version = str(manifest.get("version", "")).strip()
            if remote_version:
                details.append(f"Latest version: {remote_version}")

    last_check_ts = float(state.get("auto_update_last_check_ts", 0.0) or 0.0)
    if last_check_ts > 0:
        current_ts = float(time.time() if now_ts is None else now_ts)
        details.append(f"Last check: {format_duration_compact_fn(current_ts - last_check_ts)} ago")
    else:
        details.append("Last check: never")

    last_error = str(state.get("auto_update_last_error", "") or "").strip()
    if last_error:
        details.append(f"Last error: {last_error}")
    return " | ".join(details)


def run_auto_update_flow_controller(
    *,
    parent: Any = None,
    startup: bool = False,
    auto_update_enabled: bool,
    state_get: Callable[[str, Any], Any],
    set_status_fn: Callable[[str], None],
    notify_fn: Callable[[str], None],
    check_for_updates_async_fn: Callable[..., None],
    show_themed_info_fn: Callable[..., None],
    download_and_install_update_async_fn: Callable[..., None],
    friendly_update_error_message_fn: Callable[[Any], str],
    is_frozen: bool,
) -> None:
    if not bool(auto_update_enabled):
        if not startup:
            notify_fn("Automatic updates are currently disabled.")
        return

    if bool(state_get("auto_update_check_in_progress", False)) or bool(
        state_get("auto_update_download_in_progress", False)
    ):
        if not startup:
            notify_fn("Update check is already in progress.")
        return

    set_status_fn("Checking for updates...")

    def after_check(result: Any) -> None:
        result_obj = result if isinstance(result, dict) else {}
        if not bool(result_obj.get("ok", False)):
            reason = friendly_update_error_message_fn(result_obj.get("reason", ""))
            set_status_fn(f"Update check failed: {reason}")
            notify_fn(f"Update check failed: {reason}")
            return

        if not bool(result_obj.get("available", False)):
            set_status_fn("Up to date.")
            if not startup:
                notify_fn("No updates available.")
            return

        manifest_obj = result_obj.get("manifest", {})
        if not isinstance(manifest_obj, dict):
            manifest_obj = {}
        remote_version = str(manifest_obj.get("version", "")).strip() or "?"

        if not bool(is_frozen):
            source_notice = "Update found. Automatic install works in the packaged game build."
            set_status_fn(source_notice)
            show_themed_info_fn(
                title="Frissítés elérhető",
                message=(
                    f"Új verzió érhető el (v{remote_version}).\n\n"
                    "Forráskódból futtatod a játékot, ezért az automatikus telepítés itt nem indul el.\n"
                    "A csomagolt EXE kiadásban ez automatikusan működik."
                ),
                parent=parent,
                ok_text="Rendben",
                icon="⬆️",
                accent="#0ea5e9",
            )
            return
        set_status_fn("Update found. Downloading now...")
        show_themed_info_fn(
            title="Frissítés elérhető",
            message=(
                f"Új verzió érhető el (v{remote_version}).\n\n"
                "A frissítés letöltése most elindul. Amikor elkészült, a játék bezáródik a telepítéshez.\n"
                "Ezután nyisd meg újra a játékot."
            ),
            parent=parent,
            ok_text="Értem",
            icon="⬇️",
            accent="#0ea5e9",
        )
        download_and_install_update_async_fn(
            parent=parent,
            force_no_prompt=True,
            silent=False,
            startup_forced=False,
        )

    check_for_updates_async_fn(force=True, silent=True, on_complete=after_check)


def check_for_updates_async_controller(
    *,
    force: bool = False,
    silent: bool = False,
    on_complete: Callable[[dict[str, Any]], None] | None = None,
    auto_update_enabled: bool,
    state_get: Callable[[str, Any], Any],
    state_set: Callable[[str, Any], None],
    auto_update_min_check_interval_sec: int,
    current_time_fn: Callable[[], float],
    current_app_version_fn: Callable[[], str],
    fetch_manifest_fn: Callable[[], dict[str, Any]],
    compare_versions_fn: Callable[[Any, Any], int],
    staged_update_path_for_version_fn: Callable[[Any], str],
    compute_sha256_file_fn: Callable[[str], str],
    set_status_fn: Callable[[str], None],
    notify_fn: Callable[[str], None],
    clear_forced_update_attempt_fn: Callable[[Any], None],
    run_async_task_fn: Callable[..., None],
) -> None:
    if not bool(auto_update_enabled):
        set_status_fn("Automatic updates are off.")
        if callable(on_complete):
            try:
                on_complete({"ok": False, "available": False, "manifest": {}, "reason": "disabled"})
            except Exception:
                pass
        return

    if bool(state_get("auto_update_check_in_progress", False)):
        return

    now_ts = float(current_time_fn())
    last_check_ts = float(state_get("auto_update_last_check_ts", 0.0) or 0.0)
    if (not force) and last_check_ts > 0 and (now_ts - last_check_ts) < int(auto_update_min_check_interval_sec):
        if callable(on_complete):
            try:
                manifest = state_get("auto_update_remote_manifest", {})
                on_complete(
                    {
                        "ok": True,
                        "available": bool(state_get("auto_update_available", False)),
                        "manifest": dict(manifest) if isinstance(manifest, dict) else {},
                    }
                )
            except Exception:
                pass
        return

    state_set("auto_update_check_in_progress", True)
    state_set("auto_update_last_error", "")
    set_status_fn("Updater: checking for updates...")

    def task() -> dict[str, Any]:
        manifest = fetch_manifest_fn()
        local_version = current_app_version_fn()
        available = compare_versions_fn(manifest.get("version", "0.0.0"), local_version) > 0
        staged_ok = False
        staged_path = staged_update_path_for_version_fn(manifest.get("version", "latest"))
        if available and os.path.exists(staged_path):
            try:
                staged_ok = compute_sha256_file_fn(staged_path) == str(manifest.get("sha256", "")).lower()
            except Exception:
                staged_ok = False
            if not staged_ok:
                try:
                    os.remove(staged_path)
                except Exception:
                    pass
        return {
            "manifest": manifest,
            "available": available,
            "local_version": local_version,
            "staged_ok": staged_ok,
            "staged_path": staged_path,
        }

    def on_success(result: Any) -> None:
        state_set("auto_update_check_in_progress", False)
        state_set("auto_update_last_check_ts", float(current_time_fn()))
        manifest = result.get("manifest") if isinstance(result, dict) else {}
        if not isinstance(manifest, dict):
            manifest = {}
        state_set("auto_update_remote_manifest", dict(manifest))
        available = bool(result.get("available", False))
        state_set("auto_update_available", available)

        if available:
            remote_version = str(manifest.get("version", "")).strip() or "?"
            local_version = str(result.get("local_version", current_app_version_fn())).strip() or "?"
            if bool(result.get("staged_ok", False)):
                state_set("auto_update_ready_path", str(result.get("staged_path", "")).strip())
                state_set("auto_update_ready_version", remote_version)
                set_status_fn(f"Update {remote_version} is ready to install (current {local_version}).")
            else:
                state_set("auto_update_ready_path", "")
                state_set("auto_update_ready_version", "")
                set_status_fn(f"Update {remote_version} is available (current {local_version}).")
            if (not silent) and remote_version and state_get("auto_update_last_notified_version", "") != remote_version:
                notify_fn(f"Update available: v{remote_version}. Open Settings -> Auto Update to install.")
                state_set("auto_update_last_notified_version", remote_version)
        else:
            state_set("auto_update_ready_path", "")
            state_set("auto_update_ready_version", "")
            set_status_fn("Up to date.")
            clear_forced_update_attempt_fn(str(result.get("local_version", current_app_version_fn())))
            if not silent:
                notify_fn("You already have the latest version.")

        if callable(on_complete):
            try:
                final_manifest = state_get("auto_update_remote_manifest", {})
                on_complete(
                    {
                        "ok": True,
                        "available": bool(state_get("auto_update_available", False)),
                        "manifest": dict(final_manifest) if isinstance(final_manifest, dict) else {},
                    }
                )
            except Exception:
                pass

    def on_error(exc: Any) -> None:
        state_set("auto_update_check_in_progress", False)
        state_set("auto_update_last_check_ts", float(current_time_fn()))
        error_text = str(exc or "unknown error")
        state_set("auto_update_last_error", error_text)
        set_status_fn(f"Update check failed: {error_text}")
        if not silent:
            notify_fn(f"Update check failed: {error_text}")
        if callable(on_complete):
            try:
                on_complete({"ok": False, "available": False, "manifest": {}, "reason": error_text})
            except Exception:
                pass

    run_async_task_fn(task, on_success=on_success, on_error=on_error)


def download_and_install_update_async_controller(
    *,
    parent: Any = None,
    force_no_prompt: bool = False,
    silent: bool = False,
    startup_forced: bool = False,
    auto_update_enabled: bool,
    is_frozen: bool,
    state_get: Callable[[str, Any], Any],
    state_set: Callable[[str, Any], None],
    set_status_fn: Callable[[str], None],
    notify_fn: Callable[[str], None],
    ask_yes_no_fn: Callable[..., Any],
    install_ready_update_fn: Callable[..., Any],
    check_for_updates_async_fn: Callable[..., None],
    record_forced_update_attempt_fn: Callable[[Any], None],
    download_update_binary_fn: Callable[[dict[str, Any]], str],
    is_manifest_payload_same_as_running_binary_fn: Callable[[dict[str, Any]], bool],
    current_app_version_fn: Callable[[], str],
    run_async_task_fn: Callable[..., None],
    friendly_update_error_message_fn: Callable[[Any], str],
) -> None:
    if not bool(auto_update_enabled):
        if not silent:
            notify_fn("Automatic updates are off.")
        return
    if not bool(is_frozen):
        if not silent:
            notify_fn("Auto-install works in the packaged EXE build. You are running source mode.")
        return
    if bool(state_get("auto_update_download_in_progress", False)):
        if not silent:
            notify_fn("Update download is already in progress.")
        return
    if bool(state_get("auto_update_check_in_progress", False)):
        if not silent:
            notify_fn("Please wait for the current update check to finish.")
        return
    ready_path = str(state_get("auto_update_ready_path", "") or "").strip()
    if ready_path and os.path.exists(ready_path):
        set_status_fn("Update already downloaded. Closing game to install...")
        install_ready_update_fn(parent=parent, skip_confirm=bool(force_no_prompt), silent=bool(silent))
        return

    manifest = state_get("auto_update_remote_manifest", {})
    if not isinstance(manifest, dict):
        manifest = {}
    if not manifest or not bool(state_get("auto_update_available", False)):
        if not silent:
            notify_fn("Checking for updates first...")

        def after_check(result: Any) -> None:
            if not isinstance(result, dict) or not bool(result.get("ok", False)):
                return
            if not bool(result.get("available", False)):
                return
            download_and_install_update_async_controller(
                parent=parent,
                force_no_prompt=force_no_prompt,
                silent=silent,
                startup_forced=startup_forced,
                auto_update_enabled=auto_update_enabled,
                is_frozen=is_frozen,
                state_get=state_get,
                state_set=state_set,
                set_status_fn=set_status_fn,
                notify_fn=notify_fn,
                ask_yes_no_fn=ask_yes_no_fn,
                install_ready_update_fn=install_ready_update_fn,
                check_for_updates_async_fn=check_for_updates_async_fn,
                record_forced_update_attempt_fn=record_forced_update_attempt_fn,
                download_update_binary_fn=download_update_binary_fn,
                is_manifest_payload_same_as_running_binary_fn=is_manifest_payload_same_as_running_binary_fn,
                current_app_version_fn=current_app_version_fn,
                run_async_task_fn=run_async_task_fn,
                friendly_update_error_message_fn=friendly_update_error_message_fn,
            )

        check_for_updates_async_fn(force=True, silent=silent, on_complete=after_check)
        return

    remote_version = str(manifest.get("version", "")).strip() or "?"
    current_version = current_app_version_fn()
    if not force_no_prompt:
        try:
            approved = bool(
                ask_yes_no_fn(
                    "Download Update",
                    f"Download and install v{remote_version}?\n\nCurrent version: {current_version}\n"
                    "The game will verify checksum before installing.",
                    parent=parent,
                    yes_text="Download",
                    no_text="Cancel",
                    icon="⬇️",
                    accent="#0ea5e9",
                )
            )
        except Exception:
            approved = False
        if not approved:
            return

    state_set("auto_update_download_in_progress", True)
    state_set("auto_update_last_error", "")
    state_set("auto_update_ready_path", "")
    state_set("auto_update_ready_version", "")
    if startup_forced and force_no_prompt:
        record_forced_update_attempt_fn(remote_version)
    set_status_fn(f"Downloading update v{remote_version}...")

    def task() -> str:
        return download_update_binary_fn(manifest)

    def on_success(path: Any) -> None:
        state_set("auto_update_download_in_progress", False)
        state_set("auto_update_ready_path", str(path or ""))
        state_set("auto_update_ready_version", remote_version)
        if is_manifest_payload_same_as_running_binary_fn(manifest):
            set_status_fn(f"v{remote_version} package equals current EXE. Publish a new build before updating.")
            if not silent:
                notify_fn(
                    "Update package is identical to your current EXE. "
                    "Rebuild with updated build_info version, then upload EXE + manifest."
                )
            return
        set_status_fn(f"Update v{remote_version} downloaded and verified.")
        if not silent:
            notify_fn(f"Update v{remote_version} downloaded successfully.")

        if force_no_prompt:
            set_status_fn(f"Update v{remote_version} ready. Closing game to install...")
            install_ready_update_fn(parent=parent, skip_confirm=True, silent=silent)
            return

        try:
            restart_now = bool(
                ask_yes_no_fn(
                    "Update Ready",
                    f"v{remote_version} is ready.\nRestart now to install?",
                    parent=parent,
                    yes_text="Restart Now",
                    no_text="Later",
                    icon="✅",
                    accent="#16a34a",
                )
            )
        except Exception:
            restart_now = False
        if restart_now:
            install_ready_update_fn(parent=parent, skip_confirm=True, silent=silent)

    def on_error(exc: Any) -> None:
        state_set("auto_update_download_in_progress", False)
        friendly = friendly_update_error_message_fn(exc)
        state_set("auto_update_last_error", friendly)
        set_status_fn(f"Update download failed: {friendly}")
        if not silent:
            notify_fn(f"Update download failed: {friendly}")

    run_async_task_fn(task, on_success=on_success, on_error=on_error)


def download_update_binary(
    manifest: Any,
    *,
    update_cache_dir: str,
    app_id: str,
    check_timeout_sec: float,
    download_timeout_sec: float,
    max_file_bytes: int,
    chunk_bytes: int,
    requests_get: Callable[..., Any],
    progress_callback: Callable[[int, int, str], None] | None = None,
    compute_sha256_file_fn: Callable[[str], str] = compute_sha256_file,
    staged_update_path_resolver: Callable[[str], str] | None = None,
    format_bytes_compact_fn: Callable[[Any], str] = format_bytes_compact,
) -> str:
    if not isinstance(manifest, dict):
        raise RuntimeError("Missing update manifest payload.")
    exe_url = str(manifest.get("exe_url", "")).strip()
    expected_sha256 = str(manifest.get("sha256", "")).strip().lower()
    version = str(manifest.get("version", "")).strip() or "latest"
    if not exe_url:
        raise RuntimeError("Update manifest has no exe_url.")
    if len(expected_sha256) != 64:
        raise RuntimeError("Update manifest has invalid checksum.")

    os.makedirs(update_cache_dir, exist_ok=True)
    if callable(staged_update_path_resolver):
        final_path = str(staged_update_path_resolver(version))
    else:
        final_path = staged_update_path_for_version(
            version,
            update_cache_dir=update_cache_dir,
            app_id=app_id,
        )
    part_path = f"{final_path}.part"

    if os.path.exists(final_path):
        current_hash = compute_sha256_file_fn(final_path)
        if current_hash == expected_sha256:
            if callable(progress_callback):
                size_now = int(os.path.getsize(final_path))
                progress_callback(size_now, size_now, version)
            return final_path
        try:
            os.remove(final_path)
        except Exception:
            pass

    if os.path.exists(part_path):
        try:
            os.remove(part_path)
        except Exception:
            pass

    timeout = (float(check_timeout_sec), float(download_timeout_sec))
    headers = {
        "User-Agent": f"{str(app_id)}-Updater/1.0",
        "Cache-Control": "no-cache",
    }
    digest = hashlib.sha256()
    downloaded = 0
    declared_size = 0

    try:
        with requests_get(exe_url, stream=True, headers=headers, timeout=timeout) as response:
            status = int(getattr(response, "status_code", 0) or 0)
            if status != 200:
                raise RuntimeError(f"Update download failed with HTTP {status} ({exe_url}).")
            try:
                declared_size = int(response.headers.get("Content-Length", "0") or 0)
            except Exception:
                declared_size = 0
            if declared_size > 0:
                if declared_size > int(max_file_bytes):
                    raise RuntimeError(
                        f"Update file is too large ({format_bytes_compact_fn(declared_size)})."
                    )
                if callable(progress_callback):
                    progress_callback(downloaded, declared_size, version)

            with open(part_path, "wb") as output_handle:
                for chunk in response.iter_content(chunk_size=int(chunk_bytes)):
                    if not chunk:
                        continue
                    output_handle.write(chunk)
                    digest.update(chunk)
                    downloaded += len(chunk)
                    if callable(progress_callback):
                        progress_callback(downloaded, declared_size, version)
                    if downloaded > int(max_file_bytes):
                        raise RuntimeError("Update file exceeded maximum allowed size.")

        if downloaded <= 0:
            raise RuntimeError("Downloaded update file is empty.")

        actual_sha256 = digest.hexdigest().lower()
        if actual_sha256 != expected_sha256:
            raise RuntimeError("Update checksum mismatch. Download was aborted.")

        os.replace(part_path, final_path)
        return final_path
    except Exception:
        try:
            if os.path.exists(part_path):
                os.remove(part_path)
        except Exception:
            pass
        raise
