import json
import logging
import os
import tempfile
import time

COOKIE_DEBUG = os.getenv("COOKIE_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}
logger = logging.getLogger("cookie_clicker.save_storage")
logger.setLevel(logging.DEBUG if COOKIE_DEBUG else logging.INFO)


def _is_transient_replace_error(exc):
    if not isinstance(exc, PermissionError):
        return False
    winerror = int(getattr(exc, "winerror", 0) or 0)
    # Windows file-sharing contention while another writer/indexer/AV touches the target.
    return winerror in (0, 5, 32)


def atomic_write_json(path, payload):
    """Write JSON safely to avoid partial/truncated save files."""
    directory = os.path.dirname(path)
    target_dir = directory or "."
    os.makedirs(target_dir, exist_ok=True)
    prefix = f".{os.path.basename(path) or 'save'}."
    temp_fd, temp_path = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=target_dir)

    try:
        with os.fdopen(temp_fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except Exception:
                pass
        replace_delay = 0.004
        max_attempts = 8
        for attempt in range(max_attempts):
            try:
                os.replace(temp_path, path)
                break
            except PermissionError as exc:
                if (not _is_transient_replace_error(exc)) or attempt >= (max_attempts - 1):
                    raise
                time.sleep(replace_delay)
                replace_delay = min(0.05, replace_delay * 1.7)
    except Exception:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass
        raise


def archive_corrupt_save(path, archive_prefix="savegame.corrupt"):
    if not os.path.exists(path):
        return None
    try:
        ts = time.strftime("%Y%m%d_%H%M%S")
        base_dir = os.path.dirname(path) or "."
        archive_name = f"{archive_prefix}.{ts}.json"
        archive_path = os.path.join(base_dir, archive_name)
        os.replace(path, archive_path)
        return archive_path
    except Exception:
        return None


def load_json_with_recovery(save_file, backup_file, archive_prefix="savegame.corrupt"):
    """Load primary JSON; if corrupt, archive and recover from backup."""
    if not os.path.exists(save_file):
        return None

    try:
        with open(save_file, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            return data
        raise ValueError("Save file root must be a JSON object.")
    except Exception as main_exc:
        archived_path = archive_corrupt_save(save_file, archive_prefix=archive_prefix)
        if archived_path:
            logger.warning("Corrupt save archived to: %s", archived_path)
        else:
            logger.warning("Could not archive corrupt save file.")
        logger.warning("Save load error: %s", main_exc)
        if COOKIE_DEBUG:
            logger.debug("Save load exception details", exc_info=True)

    if not os.path.exists(backup_file):
        return None

    try:
        with open(backup_file, "r", encoding="utf-8") as handle:
            backup_data = json.load(handle)
        if not isinstance(backup_data, dict):
            raise ValueError("Backup save root must be a JSON object.")
        atomic_write_json(save_file, backup_data)
        logger.info("Recovered save data from backup file.")
        return backup_data
    except Exception as backup_exc:
        logger.warning("Could not recover from backup save: %s", backup_exc)
        if COOKIE_DEBUG:
            logger.debug("Backup recovery exception details", exc_info=True)
        return None
